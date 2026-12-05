"""Bounded task scheduling and its measurements (Phase 2.1, Task 3).

The scheduler must keep three numbers bounded no matter how large the task list
is: the number of consumer coroutines, the queue depth, and (through the request
manager) the number of requests in flight. These tests measure each one instead
of asserting that a queue object exists.

The unit tests drive the scheduler with a stub worker so the numbers are about
scheduling alone. The last test runs real HTTP through the real worker, so the
queue depth and the request concurrency are measured against a server that
counts requests in flight.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import AsyncIterator, Sequence

import pytest
import pytest_asyncio

from app.core.config import Settings
from app.core.states import FindingState, InvestigationStatus, TargetKind, VerificationStatus
from app.db.migrations import upgrade_to_head
from app.db.repositories.engine_tasks import EngineTaskRepository
from app.db.repositories.findings import FindingRepository, SourceRepository
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.models import SourceSpec, TargetView, TaskOutcome, TaskSpec, TaskStatus
from app.engine.progress import ProgressTracker
from app.engine.scheduler import TaskScheduler
from app.engine.worker import SourceWorker
from tests.engine_support import LocalServer, build_test_manager

SOURCE = SourceSpec(
    name="example", host="example.com", url_template="https://example.com/{value}", category="test"
)


def make_tasks(count: int, *, source: SourceSpec = SOURCE) -> list[TaskSpec]:
    """A large synthetic task collection."""
    return [
        TaskSpec(
            index=index,
            target=TargetView(id=index + 1, kind="username", value=f"target{index}"),
            source=source,
        )
        for index in range(count)
    ]


class StubWorker:
    """A worker with no I/O, so the numbers are about scheduling only."""

    def __init__(self, *, delay: float = 0.0, fail_on: set[int] | None = None) -> None:
        self.delay = delay
        self.fail_on = fail_on or set()
        self.started: list[str] = []
        self.active = 0
        self.peak = 0
        self.peak_tasks = 0

    async def execute(
        self, task: TaskSpec, *, investigation_id: str, operator: str = "unattributed"
    ) -> TaskOutcome:
        self.started.append(task.key)
        self.active += 1
        self.peak = max(self.peak, self.active)
        self.peak_tasks = max(self.peak_tasks, len(asyncio.all_tasks()))
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            if task.index in self.fail_on:
                raise RuntimeError("scripted failure")
            return TaskOutcome(task=task, status=TaskStatus.COMPLETED, state=FindingState.UNKNOWN)
        finally:
            self.active -= 1


def scheduler_for(
    worker: StubWorker,
    *,
    concurrency: int = 4,
    queue_size: int = 8,
    collect_outcomes: bool = True,
) -> TaskScheduler:
    """A scheduler over a stub worker; outcomes are kept so tests can inspect them."""
    return TaskScheduler(  # type: ignore[arg-type]
        worker=worker,
        concurrency=concurrency,
        queue_size=queue_size,
        collect_outcomes=collect_outcomes,
    )


async def test_a_large_task_collection_stays_bounded() -> None:
    worker = StubWorker(delay=0.001)
    scheduler = scheduler_for(worker, concurrency=4, queue_size=8)
    tasks = make_tasks(500)
    tracker = ProgressTracker(investigation_id="inv", total_tasks=len(tasks))

    outcomes = await scheduler.run(investigation_id="inv", tasks=tasks, tracker=tracker)
    stats = scheduler.stats

    assert stats is not None
    assert stats.tasks_total == 500
    assert stats.outcomes == 500
    assert stats.abandoned == 0
    assert stats.dispatched == 500
    assert stats.consumers == 4  # fixed, not one per unit of work
    assert stats.max_queue_depth <= 8  # the bound held
    assert worker.peak <= 4  # the consumer count bounds concurrent work
    assert len({outcome.task.key for outcome in outcomes}) == 500  # exactly once each
    assert tracker.snapshot().completed_tasks == 500


async def test_outcomes_are_counted_but_not_kept_by_default() -> None:
    """Phase 2.1.1: the run path counts outcomes instead of holding them.

    A 50,000-task investigation must not accumulate 50,000 outcome objects, so
    collection is off unless a caller asks for it. The counts are unchanged.
    """
    worker = StubWorker(fail_on={3})
    scheduler = scheduler_for(worker, concurrency=2, queue_size=4, collect_outcomes=False)

    outcomes = await scheduler.run(
        investigation_id="inv", tasks=make_tasks(10), tracker=ProgressTracker(investigation_id="inv", total_tasks=10)
    )

    assert outcomes == []
    stats = scheduler.stats
    assert stats is not None
    assert stats.outcomes == 10
    assert stats.successful == 9
    assert stats.failed == 1
    assert scheduler.collect_outcomes is False


async def test_no_asyncio_task_is_created_per_unit_of_work() -> None:
    worker = StubWorker(delay=0.001)
    scheduler = scheduler_for(worker, concurrency=3, queue_size=5)

    await scheduler.run(investigation_id="inv", tasks=make_tasks(300), tracker=ProgressTracker(investigation_id="inv", total_tasks=300))

    # One producer, three consumers, plus the test's own task and the event loop's.
    assert worker.peak_tasks <= 10


async def test_a_raising_task_does_not_stop_the_run() -> None:
    worker = StubWorker(fail_on={7})
    scheduler = scheduler_for(worker, concurrency=2, queue_size=4)
    tasks = make_tasks(20)

    outcomes = await scheduler.run(
        investigation_id="inv", tasks=tasks, tracker=ProgressTracker(investigation_id="inv", total_tasks=20)
    )

    assert len(outcomes) == 20
    failed = [outcome for outcome in outcomes if outcome.status is TaskStatus.FAILED]
    assert len(failed) == 1
    assert failed[0].task.index == 7


async def test_cancellation_leaves_no_blocked_producer_or_consumer() -> None:
    worker = StubWorker(delay=0.01)
    scheduler = scheduler_for(worker, concurrency=2, queue_size=4)
    tasks = make_tasks(200)
    tracker = ProgressTracker(investigation_id="inv", total_tasks=200)

    run = asyncio.create_task(scheduler.run(investigation_id="inv", tasks=tasks, tracker=tracker))
    await asyncio.sleep(0.05)
    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run

    stats = scheduler.stats
    assert stats is not None
    assert stats.cancelled is True
    # Every task is accounted for exactly once: an outcome, or abandoned.
    assert stats.outcomes + stats.abandoned == 200
    # Nothing from the run is still alive: no producer blocked on a full queue.
    leftovers = [task for task in asyncio.all_tasks() if task.get_name().startswith("trace-")]
    assert leftovers == []


async def test_progress_accounting_matches_the_outcomes() -> None:
    worker = StubWorker(fail_on={1, 2})
    scheduler = scheduler_for(worker, concurrency=2, queue_size=3)
    tracker = ProgressTracker(investigation_id="inv", total_tasks=10)

    outcomes = await scheduler.run(investigation_id="inv", tasks=make_tasks(10), tracker=tracker)

    snapshot = tracker.snapshot()
    assert snapshot.completed_tasks == len(outcomes) == 10
    assert snapshot.successful_tasks == 8
    assert snapshot.failed_tasks == 2
    assert snapshot.progress_percent == 100


# ------------------------------------------------------------------- real HTTP
@pytest_asyncio.fixture
async def env(settings: Settings) -> AsyncIterator[SimpleNamespace]:
    await upgrade_to_head(settings.database_url)
    database = Database(settings.database_url)
    async with LocalServer() as server:
        yield SimpleNamespace(settings=settings, database=database, server=server)
    await database.dispose()


async def test_real_requests_stay_bounded_under_a_large_task_list(env: SimpleNamespace) -> None:
    """100 real requests: queue depth, consumers and requests in flight are bounded."""
    target_count, source_count = 20, 5
    async with env.database.transaction() as session:
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(kind=TargetKind.USERNAME, value=f"user{index}") for index in range(target_count)]
        )
        investigation_id = investigation.id
        target_ids = [target.id for target in investigation.targets]

    port = env.server.port
    sources = [
        SourceSpec(
            name=f"src{index}",
            host="127.0.0.1",
            url_template=f"http://127.0.0.1:{port}/ok?s={index}&u={{value}}",
            category="test",
        )
        for index in range(source_count)
    ]
    tasks = [
        TaskSpec(
            index=position,
            target=TargetView(id=target_id, kind="username", value=f"user{position % target_count}"),
            source=source,
        )
        for position, (target_id, source) in enumerate(
            (target_id, source) for target_id in target_ids for source in sources
        )
    ]
    assert len(tasks) == target_count * source_count

    manager = build_test_manager(
        settings=env.settings, hosts=("127.0.0.1",), max_concurrent=4, per_host=4, max_attempts=0
    )
    worker = SourceWorker(request_manager=manager, database=env.database)
    scheduler = TaskScheduler(worker=worker, concurrency=4, queue_size=8, collect_outcomes=True)
    tracker = ProgressTracker(investigation_id=investigation_id, total_tasks=len(tasks))
    try:
        async with env.database.transaction() as session:
            await InvestigationRepository(session).set_status(
                investigation_id, InvestigationStatus.RUNNING
            )
        outcomes = await scheduler.run(
            investigation_id=investigation_id, tasks=tasks, tracker=tracker
        )
    finally:
        await manager.aclose()

    stats = scheduler.stats
    assert stats is not None
    assert stats.outcomes == 100
    assert stats.max_queue_depth <= 8
    assert stats.consumers == 4
    assert env.server.max_in_flight <= 4  # measured at the server, not inferred
    assert all(outcome.status is TaskStatus.COMPLETED for outcome in outcomes)

    async with env.database.transaction() as session:
        rows = await EngineTaskRepository(session).list_for_investigation(investigation_id)
        findings = await FindingRepository(session).list_for_investigation(investigation_id)
        sources_rows = await SourceRepository(session).list()
    assert len(rows) == 100
    assert len(findings) == 100
    assert len(sources_rows) == source_count
    assert {row.status for row in rows} == {"completed"}
    assert {finding.state for finding in findings} == {"UNKNOWN"}
    assert {finding.verification_status for finding in findings} == {VerificationStatus.INCONCLUSIVE.value}
