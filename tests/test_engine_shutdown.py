"""Shutdown, cancellation windows and terminal accounting, deterministically.

The tests in this file do not rely on sleeps to hit a race. Two seams are used
instead, both of them test-only:

* a worker that pauses at a chosen point in its own execution - after the task
  row and the finding are committed, or before they are written at all;
* a run task replaced on the engine instance, for the case where a run refuses to
  stop inside the shutdown window.

Production code has no flag, hook or branch for either of them: the pause lives
in a subclass here, and the replacement is one attribute on one engine instance
in one test.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from typing import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.states import InvestigationStatus, TargetKind
from app.db.migrations import upgrade_to_head
from app.db.models import Finding, Investigation
from app.db.repositories.engine_tasks import EngineTaskRepository
from app.db.repositories.findings import SourceRepository
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.events import Subscription
from app.engine.manager import InvestigationEngine
from app.engine.models import FetchResult, SourceSpec, TaskOutcome, TaskSpec
from app.engine.worker import SourceWorker
from tests.engine_support import LocalServer
from tests.test_engine_lifecycle import (
    make_engine,
    make_investigation,
    read_findings,
    read_status,
    read_tasks,
    source,
)


@pytest_asyncio.fixture
async def env(settings: Settings) -> AsyncIterator[SimpleNamespace]:
    """A migrated database and a local server, shared by the tests below."""
    await upgrade_to_head(settings.database_url)
    database = Database(settings.database_url)
    async with LocalServer(slow_seconds=0.05) as server:
        yield SimpleNamespace(settings=settings, database=database, server=server)
    await database.dispose()


# --------------------------------------------------------------- test seams
class GatedWorker(SourceWorker):
    """The real worker, paused after its write and before the scheduler sees it.

    ``super().execute()`` returns only once the task row and the finding are
    committed, so ``committed`` fires at exactly the boundary the cancellation
    window lives in: the database has the terminal row, the tracker does not have
    the outcome.
    """

    def __init__(self, *, request_manager, database: Database) -> None:
        super().__init__(request_manager=request_manager, database=database)
        self.committed = asyncio.Event()
        self.release = asyncio.Event()

    async def execute(self, task: TaskSpec, *, investigation_id: str) -> TaskOutcome:
        outcome = await super().execute(task, investigation_id=investigation_id)
        self.committed.set()
        await self.release.wait()
        return outcome


class GatedPersistWorker(SourceWorker):
    """The real worker, paused inside its persistence step before the write."""

    def __init__(self, *, request_manager, database: Database) -> None:
        super().__init__(request_manager=request_manager, database=database)
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def _persist(
        self,
        task: TaskSpec,
        investigation_id: str,
        outcome: TaskOutcome,
        result: FetchResult | None,
    ) -> None:
        self.entered.set()
        await self.release.wait()
        await super()._persist(task, investigation_id, outcome, result)


def use_worker(engine: InvestigationEngine, worker: SourceWorker) -> None:
    """Install a worker on one engine instance, the way the stress harness does."""
    engine._worker = lambda: worker  # type: ignore[method-assign]


async def wait_until_running(engine: InvestigationEngine, investigation_id: str) -> None:
    """Wait for the run to have started, without a fixed sleep."""
    for _ in range(500):
        if (await engine.progress(investigation_id)).status == "running":
            return
        await asyncio.sleep(0.005)
    raise AssertionError("the run never reached the running state")


async def wait_for(event: asyncio.Event, *, timeout: float = 5.0) -> None:
    """Wait for a test gate, failing loudly instead of hanging."""
    await asyncio.wait_for(event.wait(), timeout=timeout)


async def drain(subscription: Subscription, *, timeout: float = 5.0) -> list[dict]:
    """Collect every event a subscriber receives until its stream ends."""
    events: list[dict] = []

    async def collect() -> None:
        async for event in subscription.stream():
            events.append(event)

    await asyncio.wait_for(collect(), timeout=timeout)
    return events


async def counts_by_status(env: SimpleNamespace, investigation_id: str) -> dict[str, int]:
    """Task rows of one investigation counted by status."""
    counts: dict[str, int] = {}
    for row in await read_tasks(env, investigation_id):
        counts[row.status] = counts.get(row.status, 0) + 1
    return counts


def trace_tasks() -> list[asyncio.Task]:
    """Every engine task still alive in this loop."""
    return [task for task in asyncio.all_tasks() if task.get_name().startswith("trace-")]


# -------------------------------------------------- shutdown inside the grace
async def test_shutdown_stops_a_run_inside_the_grace_window(env: SimpleNamespace) -> None:
    env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 2.0})
    engine = await make_engine(env, [source(env, "/never")])
    investigation_id = await make_investigation(env, ("alice", "bob"))
    await engine.submit(investigation_id)
    await wait_until_running(engine, investigation_id)
    subscription = await engine.subscribe(investigation_id)

    await engine.shutdown()

    assert engine.active_runs == 0
    assert await read_status(env, investigation_id) == InvestigationStatus.CANCELLED.value
    assert await counts_by_status(env, investigation_id) == {"cancelled": 2}
    events = await drain(subscription)
    terminal = [event for event in events if event["event"] == "done"]
    assert len(terminal) == 1
    assert events[-1]["event"] == "done"
    assert terminal[0]["data"]["status"] == "cancelled"
    assert trace_tasks() == []


async def test_shutdown_reports_a_run_that_ignores_the_grace_window(env: SimpleNamespace) -> None:
    """A run that will not stop is left alone, not reconciled behind its back."""
    env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 0.05})
    engine = await make_engine(env, [source(env, "/never")])
    release = asyncio.Event()

    async def stubborn(run, plan) -> None:  # type: ignore[no-untyped-def]
        try:
            await engine._set_status(run.investigation_id, InvestigationStatus.RUNNING)
            while not release.is_set():
                try:
                    await asyncio.wait_for(release.wait(), timeout=0.01)
                except (asyncio.CancelledError, asyncio.TimeoutError):
                    continue
        finally:
            engine._forget(run.investigation_id, run)

    engine._execute = stubborn  # type: ignore[method-assign]
    closed = {"count": 0}
    original = engine._requests.aclose  # type: ignore[union-attr]

    async def record_close() -> None:
        closed["count"] += 1
        await original()

    engine._requests.aclose = record_close  # type: ignore[union-attr,method-assign]
    investigation_id = await make_investigation(env, ("alice",))
    try:
        await engine.submit(investigation_id)
        await asyncio.sleep(0.02)  # let the run task enter its loop
        assert engine.active_runs == 1

        started = time.perf_counter()
        await engine.shutdown()
        elapsed = time.perf_counter() - started

        assert elapsed < 2.0  # two bounded windows, not an unbounded wait
        assert engine.active_runs == 1
        # The run was not reconciled, so nothing claims it is cancelled or consistent.
        assert await read_status(env, investigation_id) == InvestigationStatus.RUNNING.value
        assert await counts_by_status(env, investigation_id) == {"pending": 1}
        # The transport stays open because a worker may still be using it.
        assert closed["count"] == 0
    finally:
        release.set()
        for _ in range(100):
            if engine.active_runs == 0:
                break
            await asyncio.sleep(0.01)
        if engine._requests is not None and closed["count"] == 0:
            await engine._requests.aclose()
    assert engine.active_runs == 0


async def test_a_task_persisted_before_the_shutdown_cancellation_is_counted_once(
    env: SimpleNamespace,
) -> None:
    env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 2.0})
    engine = await make_engine(env, [source(env, "/ok")], concurrency=1)
    worker = GatedWorker(request_manager=engine._requests, database=env.database)  # type: ignore[arg-type]
    use_worker(engine, worker)
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    await wait_for(worker.committed)

    # The row is committed, the counters have not seen it: the window is open.
    assert await counts_by_status(env, investigation_id) == {"completed": 1}
    assert (await engine.progress(investigation_id)).completed_tasks == 0

    await engine.shutdown()

    counts = await counts_by_status(env, investigation_id)
    assert counts == {"completed": 1}
    snapshot = await engine.progress(investigation_id)
    assert (snapshot.successful_tasks, snapshot.cancelled_tasks) == (1, 0)
    assert snapshot.completed_tasks == snapshot.total_tasks == 1
    assert trace_tasks() == []


# ------------------------------------------------ cancellation during writes
async def test_cancellation_inside_a_transaction_rolls_back(env: SimpleNamespace) -> None:
    async def write_then_cancel() -> None:
        async with env.database.transaction() as session:
            await InvestigationRepository(session).create(
                [TargetSpec(kind=TargetKind.USERNAME, value="rollback")]
            )
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await write_then_cancel()

    async with env.database.transaction() as session:
        remaining = await session.scalar(select(func.count()).select_from(Investigation))
    assert remaining == 0


async def test_a_worker_cancelled_before_its_write_leaves_no_partial_state(
    env: SimpleNamespace,
) -> None:
    engine = await make_engine(env, [source(env, "/ok")], concurrency=1)
    worker = GatedPersistWorker(request_manager=engine._requests, database=env.database)  # type: ignore[arg-type]
    use_worker(engine, worker)
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    await wait_for(worker.entered)

    # Started but not finished: the row exists, nothing claims a result.
    assert await counts_by_status(env, investigation_id) == {"running": 1}
    assert await read_findings(env, investigation_id) == []

    snapshot = await engine.cancel(investigation_id)

    assert snapshot.cancelled_tasks == 1
    assert snapshot.successful_tasks == 0
    assert await counts_by_status(env, investigation_id) == {"cancelled": 1}
    assert await read_findings(env, investigation_id) == []


async def test_no_task_row_changes_after_shutdown_returns(env: SimpleNamespace) -> None:
    env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 2.0})
    engine = await make_engine(env, [source(env, "/ok")], concurrency=1)
    worker = GatedWorker(request_manager=engine._requests, database=env.database)  # type: ignore[arg-type]
    use_worker(engine, worker)
    investigation_id = await make_investigation(env, ("alice", "bob"))
    await engine.submit(investigation_id)
    await wait_for(worker.committed)

    await engine.shutdown()
    before = await counts_by_status(env, investigation_id)
    await asyncio.sleep(0.05)
    after = await counts_by_status(env, investigation_id)

    assert before == after
    assert before == {"cancelled": 1, "completed": 1}
    assert trace_tasks() == []


async def test_the_transport_is_closed_only_after_every_run_has_stopped(
    env: SimpleNamespace,
) -> None:
    env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 2.0})
    engine = await make_engine(env, [source(env, "/never")])
    seen: list[list[str]] = []
    original = engine._requests.aclose  # type: ignore[union-attr]

    async def record_close() -> None:
        seen.append([task.get_name() for task in trace_tasks()])
        await original()

    engine._requests.aclose = record_close  # type: ignore[union-attr,method-assign]
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    await wait_until_running(engine, investigation_id)

    await engine.shutdown()

    assert seen == [[]]  # nothing of the engine was alive when the transport closed


async def test_shutdown_stops_every_active_investigation(env: SimpleNamespace) -> None:
    env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 2.0})
    engine = await make_engine(env, [source(env, "/never")])
    first = await make_investigation(env, ("alice",))
    second = await make_investigation(env, ("bob", "carol"))
    await engine.submit(first)
    await engine.submit(second)
    assert engine.active_runs == 2

    await engine.shutdown()

    assert engine.active_runs == 0
    assert await counts_by_status(env, first) == {"cancelled": 1}
    assert await counts_by_status(env, second) == {"cancelled": 2}
    assert await read_status(env, first) == InvestigationStatus.CANCELLED.value
    assert await read_status(env, second) == InvestigationStatus.CANCELLED.value
    assert trace_tasks() == []


# ------------------------------------------------------- terminal event once
async def test_one_cancellation_publishes_one_terminal_event(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/never")], concurrency=1)
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    await wait_until_running(engine, investigation_id)
    subscription = await engine.subscribe(investigation_id)

    await engine.cancel(investigation_id)
    events = await drain(subscription)

    names = [event["event"] for event in events]
    assert names[0] == "snapshot"
    assert names.count("done") == 1
    assert names[-1] == "done"
    assert events[-1]["data"]["status"] == "cancelled"


# ------------------------------------------- reconciliation failure reporting
async def test_a_failed_reconciliation_is_marked_and_the_api_serves_the_rows(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = await make_engine(env, [source(env, "/never")], concurrency=1)
    original = EngineTaskRepository.count_by_status
    calls = {"count": 0}

    async def flaky(self, investigation_id: str) -> dict[str, int]:  # type: ignore[no-untyped-def]
        calls["count"] += 1
        if calls["count"] <= 2:
            raise RuntimeError("the count query failed")
        return await original(self, investigation_id)

    monkeypatch.setattr(EngineTaskRepository, "count_by_status", flaky)
    investigation_id = await make_investigation(env, ("alice", "bob"))
    await engine.submit(investigation_id)
    await wait_until_running(engine, investigation_id)
    tracker = engine._runs[investigation_id].tracker

    snapshot = await engine.cancel(investigation_id)

    assert tracker.reconciled is False
    assert tracker.unreconciled_reason is not None
    # The API does not present unverified counters: it reads the rows.
    persisted = await engine.progress(investigation_id)
    assert persisted.status == "cancelled"
    assert (persisted.successful_tasks, persisted.cancelled_tasks) == (0, 2)
    assert persisted.completed_tasks == 2
    # The terminal event still reports the stop, with the in-memory numbers.
    assert snapshot.status == "cancelled"
    assert await counts_by_status(env, investigation_id) == {"cancelled": 2}


# ------------------------------------------------ the race, deterministically
async def test_the_race_window_is_reached_and_the_counters_follow_the_rows(
    env: SimpleNamespace,
) -> None:
    """A row committed before the cancellation is never counted as cancelled."""
    engine = await make_engine(env, [source(env, "/ok")], concurrency=1)
    worker = GatedWorker(request_manager=engine._requests, database=env.database)  # type: ignore[arg-type]
    use_worker(engine, worker)
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    await wait_for(worker.committed)

    # 1-3: the worker persisted a terminal row and is paused before the scheduler
    # records the outcome, and the database agrees the commit landed.
    async with env.database.transaction() as session:
        rows = list(
            await EngineTaskRepository(session).list_for_investigation(investigation_id)
        )
    assert [row.status for row in rows] == ["completed"]
    assert (await engine.progress(investigation_id)).completed_tasks == 0

    # 4-5: cancellation completes while the worker is still paused.
    snapshot = await engine.cancel(investigation_id)

    # 6: both views agree, and the task is counted exactly once.
    assert await counts_by_status(env, investigation_id) == {"completed": 1}
    assert snapshot.successful_tasks == 1
    assert snapshot.cancelled_tasks == 0
    assert snapshot.completed_tasks == snapshot.total_tasks == 1
    assert await read_status(env, investigation_id) == InvestigationStatus.CANCELLED.value
    assert trace_tasks() == []


# ------------------------------------------------- interrupted state accounting
async def test_startup_recovery_marks_unfinished_rows_interrupted(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env)], concurrency=1)
    investigation_id = await make_investigation(env, ("alice", "bob"))
    async with env.database.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.get(investigation_id)
        assert investigation is not None
        await investigations.set_status(investigation_id, InvestigationStatus.RUNNING)
        source_row = await SourceRepository(session).get_or_create("local", category="test")
        tasks = EngineTaskRepository(session)
        pending = await tasks.get_or_create(
            investigation_id=investigation_id,
            target_id=investigation.targets[0].id,
            source_id=source_row.id,
        )
        running = await tasks.get_or_create(
            investigation_id=investigation_id,
            target_id=investigation.targets[1].id,
            source_id=source_row.id,
        )
        await tasks.mark_running(running)
        assert pending.status == "pending"

    report = await engine.recover_interrupted(revision="0003_engine_tasks")

    assert report.tasks_interrupted == 2
    snapshot = await engine.progress(investigation_id)
    assert snapshot.interrupted_tasks == 2
    assert snapshot.successful_tasks == 0
    assert snapshot.completed_tasks == 2
    assert snapshot.status == InvestigationStatus.FAILED.value
    assert await counts_by_status(env, investigation_id) == {"interrupted": 2}


async def test_every_task_state_has_its_own_counter(env: SimpleNamespace) -> None:
    """Five states, four terminal counters, and one row still pending."""
    engine = await make_engine(env, [source(env)], concurrency=1)
    investigation_id = await make_investigation(
        env, ("alice", "bob", "carol", "dave", "erin")
    )
    async with env.database.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.get(investigation_id)
        assert investigation is not None
        await investigations.set_status(investigation_id, InvestigationStatus.COMPLETED)
        source_row = await SourceRepository(session).get_or_create("local", category="test")
        tasks = EngineTaskRepository(session)
        for target, status in zip(
            investigation.targets,
            ["completed", "failed", "cancelled", "interrupted", "pending"],
        ):
            row = await tasks.get_or_create(
                investigation_id=investigation_id,
                target_id=target.id,
                source_id=source_row.id,
            )
            if status == "pending":
                continue
            if status == "interrupted":
                await tasks.mark_interrupted(row, reason="process stopped")
            elif status == "cancelled":
                row.status = "cancelled"
            else:
                row.status = status

    snapshot = await engine.progress(investigation_id)

    assert snapshot.total_tasks == 5
    assert snapshot.successful_tasks == 1
    assert snapshot.failed_tasks == 1
    assert snapshot.cancelled_tasks == 1
    assert snapshot.interrupted_tasks == 1
    assert snapshot.completed_tasks == 4
    assert snapshot.completed_tasks == (
        snapshot.successful_tasks
        + snapshot.failed_tasks
        + snapshot.cancelled_tasks
        + snapshot.interrupted_tasks
    )


# --------------------------------------------- findings of a failed task set
async def test_all_tasks_failed_leaves_error_findings_and_no_successful_result(
    env: SimpleNamespace,
) -> None:
    refused = SourceSpec(
        name="refused",
        host="127.0.0.1",
        url_template="http://127.0.0.1:1/{value}",
        category="test",
    )
    engine = await make_engine(env, [refused], concurrency=2)
    try:
        investigation_id = await make_investigation(env, ("alice", "bob"))
        await engine.submit(investigation_id)
        final = await engine.wait(investigation_id, timeout=5)
    finally:
        await engine.shutdown()

    assert final.status == "failed"
    assert (final.successful_tasks, final.failed_tasks) == (0, 2)
    findings = await read_findings(env, investigation_id)
    assert len(findings) == 2
    assert {finding.state for finding in findings} == {"ERROR"}
    assert all(finding.evidence_summary for finding in findings)
    async with env.database.transaction() as session:
        states = await session.execute(
            select(Finding.state, func.count())
            .where(Finding.investigation_id == investigation_id)
            .group_by(Finding.state)
        )
    assert dict(states.all()) == {"ERROR": 2}
