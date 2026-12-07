"""One ceiling for a whole task, so no single check can hold a run open.

A live run reached 175 of 176 and stayed there: one task sat inside ``fetch`` for
minutes while the permit wait and the request each had their own bound. Neither bound
owned the thing it was waiting on. This is the ceiling that does: a task that has not
finished within permit wait + request timeout + five seconds is recorded as a failed
check and the run moves on, so the run always closes.

The rule the failure keeps: a check that never got an answer is ERROR. It is never
NOT_FOUND, and a run with failures still finishes rather than being cancelled.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from typing import AsyncIterator

import pytest_asyncio

from app.core.config import Settings
from app.core.states import FindingState, InvestigationStatus, TargetKind
from app.db.migrations import upgrade_to_head
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.models import SourceSpec, TaskSpec, TaskStatus, TargetView
from app.engine.progress import ProgressTracker
from app.engine.scheduler import TaskScheduler
from app.engine.worker import SourceWorker
from tests.engine_support import LocalServer, build_test_manager

DEADLINE = 0.3


class HangingManager:
    """A request manager whose request never comes back."""

    def __init__(self) -> None:
        self.calls = 0

    async def fetch(self, url: str, *, label: str = "", headers=None):  # noqa: ANN001
        self.calls += 1
        await asyncio.sleep(3600)
        raise AssertionError("unreachable")


@pytest_asyncio.fixture
async def env(settings: Settings) -> AsyncIterator[SimpleNamespace]:
    await upgrade_to_head(settings.database_url)
    database = Database(settings.database_url)
    async with LocalServer() as server:
        yield SimpleNamespace(settings=settings, database=database, server=server)
    await database.dispose()


async def one_task(env: SimpleNamespace, investigation_id: str) -> TaskSpec:
    async with env.database.transaction() as session:
        investigation = await InvestigationRepository(session).get(investigation_id)
        assert investigation is not None
        target = investigation.targets[0]
    return TaskSpec(
        index=0,
        target=TargetView(id=target.id, kind="username", value="alice"),
        source=SourceSpec(
            name="example",
            host="127.0.0.1",
            url_template="http://127.0.0.1/check?u={value}",
            category="test",
        ),
    )


async def make_investigation(env: SimpleNamespace, values=("alice",)) -> str:
    async with env.database.transaction() as session:
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(kind=TargetKind.USERNAME, value=value) for value in values]
        )
        await InvestigationRepository(session).set_status(
            investigation.id, InvestigationStatus.RUNNING
        )
    return investigation.id


async def test_a_task_that_never_returns_is_recorded_as_a_failed_check(
    env: SimpleNamespace,
) -> None:
    investigation_id = await make_investigation(env)
    manager = HangingManager()
    worker = SourceWorker(
        request_manager=manager,  # type: ignore[arg-type]
        database=env.database,
        task_deadline_seconds=DEADLINE,
    )
    task = await one_task(env, investigation_id)

    started = time.perf_counter()
    outcome = await worker.execute(task, investigation_id=investigation_id)
    elapsed = time.perf_counter() - started

    assert elapsed < 5.0  # the ceiling, not the hour the request would have taken
    assert outcome.status is TaskStatus.FAILED
    assert outcome.state is FindingState.ERROR
    assert outcome.state is not FindingState.NOT_FOUND
    assert "deadline" in outcome.error
    assert "not a statement about whether the account exists" in outcome.error
    assert manager.calls == 1


async def test_the_task_row_is_left_finished_and_not_still_running(
    env: SimpleNamespace,
) -> None:
    from app.db.repositories.engine_tasks import EngineTaskRepository

    investigation_id = await make_investigation(env)
    worker = SourceWorker(
        request_manager=HangingManager(),  # type: ignore[arg-type]
        database=env.database,
        task_deadline_seconds=DEADLINE,
    )
    task = await one_task(env, investigation_id)
    await worker.execute(task, investigation_id=investigation_id)

    async with env.database.transaction() as session:
        rows = await EngineTaskRepository(session).list_for_investigation(investigation_id)
    assert [row.status for row in rows] == ["failed"]


async def test_a_run_with_a_hanging_task_still_finishes(env: SimpleNamespace) -> None:
    """The scheduler drains: one task hangs, one answers, and the run ends."""
    investigation_id = await make_investigation(env, values=("alice", "bob"))
    port = env.server.port
    manager = build_test_manager(
        settings=env.settings, hosts=("127.0.0.1",), max_concurrent=4, per_host=4, max_attempts=0
    )
    worker = SourceWorker(
        request_manager=manager,
        database=env.database,
        task_deadline_seconds=DEADLINE,
    )

    async with env.database.transaction() as session:
        investigation = await InvestigationRepository(session).get(investigation_id)
        assert investigation is not None
        target_ids = [target.id for target in investigation.targets]

    tasks = [
        TaskSpec(
            index=0,
            target=TargetView(id=target_ids[0], kind="username", value="alice"),
            source=SourceSpec(
                name="hang", host="127.0.0.1", url_template="http://127.0.0.1:1/x?u={value}",
                category="test",
            ),
        ),
        TaskSpec(
            index=1,
            target=TargetView(id=target_ids[1], kind="username", value="bob"),
            source=SourceSpec(
                name="answer",
                host="127.0.0.1",
                url_template=f"http://127.0.0.1:{port}/ok?u={{value}}",
                category="test",
            ),
        ),
    ]
    tracker = ProgressTracker(investigation_id=investigation_id, total_tasks=len(tasks))
    scheduler = TaskScheduler(worker=worker, concurrency=2, queue_size=4, collect_outcomes=True)
    try:
        outcomes = await scheduler.run(
            investigation_id=investigation_id, tasks=tasks, tracker=tracker
        )
    finally:
        await manager.aclose()

    assert len(outcomes) == 2  # nothing was left in flight
    assert tracker.snapshot().completed_tasks == 2
    states = sorted(outcome.state.value for outcome in outcomes)
    assert "ERROR" in states


def test_the_ceiling_is_the_two_bounds_plus_five_seconds() -> None:
    from app.core.config import Settings as AppSettings

    settings = AppSettings()

    assert (
        settings.host_permit_timeout_seconds + settings.request_timeout_seconds + 5.0
        == 33.0
    )


def test_the_engine_gives_the_worker_the_ceiling_from_its_own_settings(settings: Settings) -> None:
    """The bound is read where the request manager reads its bounds, not typed twice."""
    from app.engine.manager import InvestigationEngine
    from app.engine.models import SourceRegistry

    engine = InvestigationEngine(
        settings=settings, database=None, registry=SourceRegistry(sources=())  # type: ignore[arg-type]
    )
    engine._requests = object()  # type: ignore[assignment]  # only "not None" is read

    worker = engine._worker()

    assert worker._task_deadline == (
        settings.host_permit_timeout_seconds + settings.request_timeout_seconds + 5.0
    )
