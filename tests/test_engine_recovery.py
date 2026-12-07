"""Startup recovery for interrupted investigations (Phase 2.1, Task 4).

A process that stops mid-run leaves an investigation marked ``running`` and task
rows marked ``running`` or ``pending``. Nothing in the database will ever finish
them, so the next process closes them out at startup.

The tests here build that exact state by hand, then start a fresh engine against
the same database and check what changed. What must *not* change matters as much
as what must: finished task rows keep their status, findings are never rewritten
or duplicated, and a second recovery pass is a no-op.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import AsyncIterator, Sequence

import pytest_asyncio

from app.core.config import Settings
from app.core.states import FindingState, InvestigationStatus, TargetKind, VerificationStatus
from app.db.migrations import upgrade_to_head
from app.db.repositories.engine_tasks import EngineTaskRepository
from app.db.repositories.findings import FindingRepository, SourceRepository
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.manager import InvestigationEngine
from app.engine.models import SourceRegistry, TaskStatus


@pytest_asyncio.fixture
async def env(settings: Settings) -> AsyncIterator[SimpleNamespace]:
    await upgrade_to_head(settings.database_url)
    database = Database(settings.database_url)
    yield SimpleNamespace(settings=settings, database=database)
    await database.dispose()


def engine_for(env: SimpleNamespace) -> InvestigationEngine:
    return InvestigationEngine(
        settings=env.settings, database=env.database, registry=SourceRegistry(sources=())
    )


async def crash_mid_run(env: SimpleNamespace, values: Sequence[str] = ("alice", "bob", "carol")):
    """Build the database state a process crash leaves behind.

    One task finished (with its finding), one was running, one never started, and
    the investigation itself is still marked running.
    """
    async with env.database.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value=value) for value in values]
        )
        investigation_id = investigation.id
        target_ids = [target.id for target in investigation.targets]

        source = await SourceRepository(session).get_or_create(
            "example", category="test", base_url="https://example.com"
        )
        tasks = EngineTaskRepository(session)
        done = await tasks.get_or_create(
            investigation_id=investigation_id, target_id=target_ids[0], source_id=source.id
        )
        await tasks.mark_running(done)
        await tasks.mark_finished(
            done,
            status=TaskStatus.COMPLETED,
            finding_state=FindingState.UNKNOWN.value,
            attempts=1,
            http_status=200,
            error=None,
        )
        running = await tasks.get_or_create(
            investigation_id=investigation_id, target_id=target_ids[1], source_id=source.id
        )
        await tasks.mark_running(running)
        await tasks.get_or_create(
            investigation_id=investigation_id, target_id=target_ids[2], source_id=source.id
        )
        await FindingRepository(session).upsert(
            investigation_id=investigation_id,
            target_id=target_ids[0],
            source=source,
            state=FindingState.UNKNOWN,
            verification_status=VerificationStatus.INCONCLUSIVE,
            evidence_summary="HTTP 200 from example in 0.010s, 2 bytes, 1 attempt(s). Recorded before the crash.",
            public_url="https://example.com/alice",
        )
        await investigations.set_status(investigation_id, InvestigationStatus.RUNNING)
    return investigation_id


async def read_state(env: SimpleNamespace, investigation_id: str) -> dict[str, object]:
    """Everything recovery could have changed, in one comparable snapshot."""
    async with env.database.transaction() as session:
        investigation = await InvestigationRepository(session).get(investigation_id)
        assert investigation is not None
        rows = await EngineTaskRepository(session).list_for_investigation(investigation_id)
        findings = await FindingRepository(session).list_for_investigation(investigation_id)
        return {
            "status": investigation.status,
            "tasks": sorted((row.target_id, row.status, row.error) for row in rows),
            "findings": sorted(
                (finding.target_id, finding.state, finding.evidence_summary) for finding in findings
            ),
        }


async def test_startup_recovery_closes_an_interrupted_investigation(env: SimpleNamespace) -> None:
    investigation_id = await crash_mid_run(env)
    before = await read_state(env, investigation_id)

    engine = engine_for(env)
    await engine.start(schema_verified_revision="0003_engine_tasks")
    report = engine.recovery
    after = await read_state(env, investigation_id)
    snapshot = await engine.progress(investigation_id)
    await engine.shutdown()

    assert report is not None
    assert report.investigations_recovered == 1
    assert report.tasks_interrupted == 2
    assert report.findings_preserved == 1

    assert before["status"] == "running"
    assert after["status"] == "failed"  # the investigation is no longer stuck
    statuses = {status for _, status, _ in after["tasks"]}  # type: ignore[misc]
    assert statuses == {"completed", "interrupted"}
    interrupted = [row for row in after["tasks"] if row[1] == "interrupted"]  # type: ignore[index]
    assert len(interrupted) == 2
    assert all("interrupted" in (row[2] or "") for row in interrupted)

    # The finding recorded before the crash is untouched, and not duplicated.
    assert after["findings"] == before["findings"]
    assert len(after["findings"]) == 1  # type: ignore[arg-type]

    # Progress reports the interrupted rows instead of hiding them.
    assert snapshot.total_tasks == 3
    assert snapshot.completed_tasks == 3
    assert snapshot.successful_tasks == 1
    assert snapshot.interrupted_tasks == 2


async def test_recovery_is_idempotent(env: SimpleNamespace) -> None:
    investigation_id = await crash_mid_run(env)

    first = engine_for(env)
    await first.start(schema_verified_revision="0003_engine_tasks")
    await first.shutdown()
    after_first = await read_state(env, investigation_id)

    second = engine_for(env)
    await second.start(schema_verified_revision="0003_engine_tasks")
    report = second.recovery
    after_second = await read_state(env, investigation_id)
    await second.shutdown()

    assert report is not None
    assert report.investigations_recovered == 0
    assert report.tasks_interrupted == 0
    assert after_second == after_first


async def test_recovery_does_not_run_without_a_verified_schema_revision(
    env: SimpleNamespace,
) -> None:
    investigation_id = await crash_mid_run(env)
    before = await read_state(env, investigation_id)

    engine = engine_for(env)
    await engine.start()  # no verified revision: recovery is refused, not guessed
    report = engine.recovery
    after = await read_state(env, investigation_id)
    await engine.shutdown()

    assert report is None
    assert after == before


async def test_recovery_leaves_a_finished_investigation_alone(env: SimpleNamespace) -> None:
    investigation_id = await crash_mid_run(env)
    async with env.database.transaction() as session:
        await InvestigationRepository(session).set_status(
            investigation_id, InvestigationStatus.COMPLETED
        )
    before = await read_state(env, investigation_id)

    engine = engine_for(env)
    await engine.start(schema_verified_revision="0003_engine_tasks")
    report = engine.recovery
    after = await read_state(env, investigation_id)
    await engine.shutdown()

    assert report is not None
    assert report.investigations_recovered == 0
    assert after == before


def test_the_task_repository_imports_without_the_engine_facade() -> None:
    """Importing a repository must not drag the engine facade in.

    The task rows store a task status, so the repository imports
    ``app.engine.models``. If the engine package re-exported the facade eagerly,
    that import would load the manager, which imports the repository back, and
    the two would fail on a partially initialised module. Recovery is the first
    code path that imports the repository before the facade, which is how the
    cycle surfaced.
    """
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [sys.executable, "-c", "import app.db.repositories.engine_tasks as m; print(m.EngineTaskRepository.__name__)"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "EngineTaskRepository" in result.stdout


async def test_recovery_closes_a_run_that_finished_its_tasks_but_is_still_marked_running(
    env: SimpleNamespace,
) -> None:
    """The state a deploy leaves: every task done, the run itself still 'running'.

    A run interrupted by a restart can have finished every task it had while the
    investigation row was never closed. It reads as 100% and running forever, which is
    the worst of both: nothing will finish it and nothing says it is over. Startup
    recovery closes it and records that it was interrupted.
    """
    async with env.database.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value="alice")]
        )
        investigation_id = investigation.id
        target_id = investigation.targets[0].id
        source = await SourceRepository(session).get_or_create(
            "example", category="test", base_url="https://example.com"
        )
        tasks = EngineTaskRepository(session)
        row = await tasks.get_or_create(
            investigation_id=investigation_id, target_id=target_id, source_id=source.id
        )
        await tasks.mark_running(row)
        await tasks.mark_finished(
            row,
            status=TaskStatus.COMPLETED,
            finding_state=FindingState.UNKNOWN.value,
            attempts=1,
            http_status=200,
            error=None,
        )
        await investigations.set_status(investigation_id, InvestigationStatus.RUNNING)

    engine = engine_for(env)
    await engine.start(schema_verified_revision="0003_engine_tasks")
    report = engine.recovery
    snapshot = await engine.progress(investigation_id)
    after = await read_state(env, investigation_id)
    await engine.shutdown()

    assert report is not None
    assert report.investigations_recovered == 1
    assert report.tasks_interrupted == 0  # nothing was left unfinished
    assert after["status"] == "failed"  # closed, not left running at 100%
    assert snapshot.status == "failed"
    assert snapshot.total_tasks == 1
    assert snapshot.completed_tasks == 1
