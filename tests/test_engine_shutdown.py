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
from contextlib import suppress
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
from app.engine.events import EventBus, Subscription
from app.engine.exceptions import EngineShutdown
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

    async def execute(
        self, task: TaskSpec, *, investigation_id: str, operator: str = "unattributed"
    ) -> TaskOutcome:
        outcome = await super().execute(task, investigation_id=investigation_id)
        self.committed.set()
        await self.release.wait()
        return outcome


class StubbornWorker(SourceWorker):
    """The real worker, blocked past both shutdown windows, then allowed to finish.

    It models a run whose work does not reach a cancellation point for a while: the
    gate swallows the first cancellations, exactly as a blocking section would, and
    the real task then runs to completion and persists its own result.
    """

    def __init__(self, *, request_manager, database: Database) -> None:
        super().__init__(request_manager=request_manager, database=database)
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.cancellations = 0

    async def execute(
        self, task: TaskSpec, *, investigation_id: str, operator: str = "unattributed"
    ) -> TaskOutcome:
        self.entered.set()
        while not self.release.is_set():
            try:
                await asyncio.wait_for(self.release.wait(), timeout=0.02)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                self.cancellations += 1
                continue
        return await super().execute(task, investigation_id=investigation_id)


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
        operator: str = "unattributed",
    ) -> None:
        self.entered.set()
        await self.release.wait()
        await super()._persist(task, investigation_id, outcome, result, operator)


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
    entered = asyncio.Event()

    async def stubborn(run, plan) -> None:  # type: ignore[no-untyped-def]
        try:
            await engine._set_status(run.investigation_id, InvestigationStatus.RUNNING)
            entered.set()  # inside the loop, where cancellations are swallowed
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
        run = engine._runs[investigation_id]
        await wait_for(entered)  # the run is inside its loop, not merely scheduled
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
        await asyncio.wait({run.task}, timeout=5)  # its own task, awaited, not polled
        assert engine.active_runs == 0
        # A shutdown that left a run alive is not final: a second call finishes the
        # cleanup, and it does not close the transport twice.
        await engine.shutdown()
        assert closed["count"] == 1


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

    # The transport is closed once, and nothing unrelated is alive at that moment:
    # the only engine tasks left are the close itself and the run whose final
    # bookkeeping triggered it. Any other run task, producer, consumer or worker
    # still alive here would break the subset check below.
    assert len(seen) == 1
    alive = set(seen[0])
    assert "trace-transport-close" in alive, alive
    assert alive <= {"trace-transport-close", f"trace-run-{investigation_id}"}, alive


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


# ------------------------------------- the lifecycle after a partial shutdown
async def test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle(
    env: SimpleNamespace,
) -> None:
    """A run left alive by shutdown finishes later and closes everything it owns."""
    env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 0.05})
    engine = await make_engine(env, [source(env, "/ok")], concurrency=1)
    worker = StubbornWorker(request_manager=engine._requests, database=env.database)  # type: ignore[arg-type]
    use_worker(engine, worker)
    closed: list[list[str]] = []
    original = engine._requests.aclose  # type: ignore[union-attr]

    async def record_close() -> None:
        closed.append([task.get_name() for task in trace_tasks()])
        await original()

    engine._requests.aclose = record_close  # type: ignore[union-attr,method-assign]
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    await wait_for(worker.entered)
    await wait_until_running(engine, investigation_id)
    subscription = await engine.subscribe(investigation_id)

    await engine.shutdown()

    # 3-4: shutdown returned, the run is still registered, nothing was reconciled
    # for it and the transport is still open.
    assert engine.active_runs == 1
    assert closed == []
    assert await read_status(env, investigation_id) == InvestigationStatus.RUNNING.value
    assert worker.cancellations >= 2

    # 5: the run is allowed to finish.
    run = engine._runs[investigation_id]
    worker.release.set()
    await asyncio.wait({run.task}, timeout=10)  # its own task, awaited, not polled
    # A cancelled run starts the shared close without parking on it, so the close
    # is awaited here, by the only party that is still running.
    close_task = engine._transport_close_task
    if close_task is not None:
        await asyncio.wait({close_task}, timeout=5)

    # 6-10: a well-defined final state, with exactly one terminal event, the
    # counters equal to the rows, the registry empty and the transport closed by
    # the run that was its last user.
    assert engine.active_runs == 0
    # The task finished and persisted itself after shutdown returned; the run that
    # carried it was still stopped, so the investigation is cancelled and the one
    # row is completed. Both views agree, and neither is invented.
    assert await counts_by_status(env, investigation_id) == {"completed": 1}
    snapshot = await engine.progress(investigation_id)
    assert snapshot.status == InvestigationStatus.CANCELLED.value
    assert (snapshot.successful_tasks, snapshot.cancelled_tasks) == (1, 0)
    assert snapshot.completed_tasks == snapshot.total_tasks == 1
    events = await drain(subscription)
    terminal = [event for event in events if event["event"] == "done"]
    assert len(terminal) == 1
    assert events[-1]["data"]["status"] == "cancelled"
    assert len(closed) == 1
    # The close runs in its own task, and the only other engine task alive is the
    # run whose finalization asked for it: no producer, consumer or worker.
    assert "trace-transport-close" in closed[0], closed[0]
    assert set(closed[0]) <= {"trace-transport-close", f"trace-run-{investigation_id}"}, closed[0]

    # A second shutdown finds nothing to do and does not close the transport again.
    await engine.shutdown()
    assert len(closed) == 1
    assert trace_tasks() == []


async def test_no_new_run_is_accepted_after_shutdown(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/ok")])
    investigation_id = await make_investigation(env, ("alice",))
    await engine.shutdown()

    with pytest.raises(EngineShutdown):
        await engine.submit(investigation_id)


async def test_a_finished_investigation_keeps_its_status_across_shutdown(
    env: SimpleNamespace,
) -> None:
    engine = await make_engine(env, [source(env, "/ok")])
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    final = await engine.wait(investigation_id, timeout=5)

    await engine.shutdown()

    assert final.status == "completed"
    assert await read_status(env, investigation_id) == InvestigationStatus.COMPLETED.value
    assert await counts_by_status(env, investigation_id) == {"completed": 1}


async def test_a_settled_run_is_not_relabelled_by_shutdown(env: SimpleNamespace) -> None:
    """A run that recorded its own ending is never re-persisted as cancelled.

    The state pinned here is the one a narrow race produces: ``shutdown()`` takes
    its snapshot of the registry, the run finishes on its own before the wait
    returns, and shutdown then walks a list that still holds it. Rather than race
    into it, the finished run is kept registered by replacing one attribute on one
    engine instance (the seam this file documents), which is exactly the shape the
    snapshot sees.
    """
    engine = await make_engine(env, [source(env, "/ok")])
    investigation_id = await make_investigation(env, ("alice",))
    forget = engine._forget
    engine._forget = lambda *args, **kwargs: None  # keep the finished run registered
    try:
        await engine.submit(investigation_id)
        final = await engine.wait(investigation_id, timeout=5)
    finally:
        engine._forget = forget

    assert final.status == "completed"
    assert investigation_id in engine._runs, "the settled run must still be registered"

    await engine.shutdown()

    assert await read_status(env, investigation_id) == InvestigationStatus.COMPLETED.value
    assert await counts_by_status(env, investigation_id) == {"completed": 1}
    assert investigation_id not in engine._runs


async def test_a_closed_stream_ends_even_when_its_queue_is_full(env: SimpleNamespace) -> None:
    """The close sentinel is not the item a full queue throws away."""
    bus = EventBus(queue_size=2, heartbeat_seconds=0.05, max_subscribers=4)
    subscription = bus.subscribe("investigation-1", initial={"status": "running"})
    bus.publish("investigation-1", {"event": "progress", "data": {"status": "running"}})
    bus.publish("investigation-1", {"event": "done", "data": {"status": "cancelled"}})

    bus.close("investigation-1")

    events = await drain(subscription, timeout=2.0)
    assert [event["event"] for event in events][-1] == "done"
    assert subscription.dropped >= 1
    assert bus.stats()["subscribers"] == 0


# ------------------------------------- the adversarial audit's own edge cases
async def settle(*, passes: int = 3) -> None:
    """Let every ready task run one step. A scheduling yield, not a delay."""
    for _ in range(passes):
        await asyncio.sleep(0)


async def spin_until(
    predicate, *, attempts: int = 5000, label: str = "condition"
) -> None:  # type: ignore[no-untyped-def]
    """Yield until a predicate holds: bounded attempts, no wall-clock delay."""
    for _ in range(attempts):
        if predicate():
            return
        await asyncio.sleep(0)
    raise AssertionError(f"the {label} never held")


class FailingDoneBus(EventBus):
    """A bus whose terminal fan-out raises, to pin the cleanup that must still run."""

    def publish(self, investigation_id: str, event: dict) -> None:  # type: ignore[override]
        if event.get("event") == "done":
            raise RuntimeError("the terminal fan-out failed")
        super().publish(investigation_id, event)


async def test_a_run_settles_even_when_its_terminal_event_cannot_be_published(
    env: SimpleNamespace,
) -> None:
    """A failed fan-out is not a run that never ends.

    The terminal event is best effort; the registry, the counters and the task rows
    are the record. A publish that raises must not skip the bookkeeping that leaves
    the engine consistent, and it must not turn a finished run into a leaked one.
    """
    engine = await make_engine(env, [source(env, "/ok")])
    engine._bus = FailingDoneBus(queue_size=8, heartbeat_seconds=0.05, max_subscribers=4)
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    run = engine._runs[investigation_id]

    with suppress(Exception):
        await asyncio.wait_for(asyncio.shield(run.task), timeout=5)

    assert run.settled is True
    assert engine.active_runs == 0
    assert engine._completed_runs == 1
    assert await counts_by_status(env, investigation_id) == {"completed": 1}


async def test_a_failed_terminal_publish_still_ends_the_stream(env: SimpleNamespace) -> None:
    """Every path that publishes the terminal event also closes the stream."""
    engine = await make_engine(env, [source(env, "/ok")])
    bus = FailingDoneBus(queue_size=8, heartbeat_seconds=0.05, max_subscribers=4)
    engine._bus = bus
    subscription = bus.subscribe("investigation-1", initial={"status": "running"})
    run = SimpleNamespace(investigation_id="investigation-1", done_published=False)
    snapshot = SimpleNamespace(to_dict=lambda: {"status": "cancelled"})

    with suppress(RuntimeError):
        engine._publish_done(run, snapshot)

    events = await drain(subscription, timeout=2.0)
    assert [event["event"] for event in events] == ["snapshot"]
    assert bus.stats()["subscribers"] == 0


async def test_a_run_submitted_while_shutdown_starts_is_still_stopped(
    env: SimpleNamespace,
) -> None:
    """Registration is atomic with respect to shutdown.

    A submit that is already preparing its plan when shutdown begins must not be
    able to register a run afterwards: that run would start on an engine whose
    transport is closed, and no shutdown would ever cancel it.
    """
    env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 2.0})
    engine = await make_engine(env, [source(env, "/never")])
    entered = asyncio.Event()
    release = asyncio.Event()
    original = engine._prepare_plan

    async def gated(investigation_id: str, plan):  # type: ignore[no-untyped-def]
        entered.set()
        await release.wait()
        return await original(investigation_id, plan)

    engine._prepare_plan = gated  # type: ignore[method-assign]
    investigation_id = await make_investigation(env, ("alice",))
    submit = asyncio.create_task(engine.submit(investigation_id))
    await wait_for(entered)
    shutdown = asyncio.create_task(engine.shutdown())
    await settle()  # let shutdown reach its first suspension point
    release.set()
    await asyncio.gather(submit, shutdown)

    assert engine.active_runs == 0
    assert await read_status(env, investigation_id) == InvestigationStatus.CANCELLED.value
    assert await counts_by_status(env, investigation_id) == {"cancelled": 1}


async def test_a_cancelled_run_does_not_wait_for_the_transport_close(
    env: SimpleNamespace,
) -> None:
    """A run stopped by shutdown starts the close and settles; it does not park on it.

    The run is cancelled while the close is held open. A cancelled run that awaits
    the close cannot finish cancelling until the close is released, so a close that
    never completes turns a failed assertion into a hung session (NR-02). The run's
    own task has to settle while the close is still pending, and shutdown alone then
    waits for the single close.
    """
    engine = await make_engine(env, [source(env, "/never")])
    gate = asyncio.Event()
    entered = asyncio.Event()
    closed: list[str] = []
    original = engine._requests.aclose  # type: ignore[union-attr]

    async def gated_close() -> None:
        closed.append("close")
        entered.set()
        await gate.wait()
        await original()

    engine._requests.aclose = gated_close  # type: ignore[union-attr,method-assign]
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    await wait_until_running(engine, investigation_id)
    run = engine._runs[investigation_id]

    shutdown = asyncio.create_task(engine.shutdown())
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        # The close is open and the run is cancelled: it must not wait for the close.
        await asyncio.wait({run.task}, timeout=2)
        assert run.task.done() is True, "the cancelled run is still waiting for the close"
        assert run.settled is True
        assert closed == ["close"], f"the transport was closed {len(closed)} times"

        gate.set()
        await asyncio.wait_for(shutdown, timeout=5)
    finally:
        gate.set()
        close_task = getattr(engine, "_transport_close_task", None)
        for pending in (shutdown, run.task, close_task):
            if pending is not None and not pending.done():
                pending.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await pending

    assert closed == ["close"], f"the transport was closed {len(closed)} times"
    assert engine._transport_closed is True
    assert engine._shutdown_complete is True
    assert engine.active_runs == 0


async def test_concurrent_shutdown_calls_close_the_transport_once(env: SimpleNamespace) -> None:
    """Two shutdowns at the same time are serialised, and the transport closes once."""
    engine = await make_engine(env, [source(env, "/ok")])
    gate = asyncio.Event()
    closed: list[int] = []
    original = engine._requests.aclose  # type: ignore[union-attr]

    async def record() -> None:
        closed.append(1)
        await gate.wait()
        await original()

    engine._requests.aclose = record  # type: ignore[union-attr,method-assign]
    first = asyncio.create_task(engine.shutdown())
    await spin_until(lambda: len(closed) == 1, label="first transport close")
    second = asyncio.create_task(engine.shutdown())
    await settle()
    gate.set()
    await asyncio.gather(first, second)

    assert len(closed) == 1


async def test_a_terminal_event_survives_a_full_single_slot_queue(env: SimpleNamespace) -> None:
    """The last event of a stream is never the item a full queue throws away."""
    bus = EventBus(queue_size=1, heartbeat_seconds=0.05, max_subscribers=4)
    subscription = bus.subscribe("investigation-1", initial={"status": "running"})
    bus.publish("investigation-1", {"event": "progress", "data": {"status": "running"}})
    bus.publish("investigation-1", {"event": "done", "data": {"status": "cancelled"}})

    bus.close("investigation-1")

    events = await drain(subscription, timeout=2.0)
    assert [event["event"] for event in events] == ["done"]
    assert subscription.dropped == 2
    assert bus.stats()["subscribers"] == 0


async def test_a_publish_with_no_subscriber_is_counted_as_unrouted(env: SimpleNamespace) -> None:
    """An event nobody receives is counted, not silently forgotten."""
    bus = EventBus(queue_size=4, heartbeat_seconds=0.05, max_subscribers=4)
    bus.publish("investigation-1", {"event": "progress", "data": {}})
    subscription = bus.subscribe("investigation-1", initial={"status": "running"})
    subscription.close()
    bus.publish("investigation-1", {"event": "progress", "data": {}})

    stats = bus.stats()
    assert stats["unrouted"] == 2
    assert stats["published"] == 2
    assert stats["dropped"] == 0


async def test_a_failed_transport_close_is_retried_by_a_later_shutdown(env: SimpleNamespace) -> None:
    """A close that raises leaves the engine retryable instead of half shut down."""
    engine = await make_engine(env, [source(env, "/ok")])
    attempts: list[int] = []
    original = engine._requests.aclose  # type: ignore[union-attr]

    async def flaky() -> None:
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("the transport refused to close")
        await original()

    engine._requests.aclose = flaky  # type: ignore[union-attr,method-assign]
    with pytest.raises(RuntimeError):
        await engine.shutdown()

    # The failure is not recorded as success: nothing claims the transport is gone.
    assert engine._transport_closed is False
    assert engine._shutdown_complete is False

    await engine.shutdown()

    assert len(attempts) == 2
    assert engine._transport_closed is True
    assert engine._shutdown_complete is True


# ------------------------------------- the run-versus-shutdown release race (R-04)
async def test_a_run_and_a_shutdown_race_release_the_transport_once(
    env: SimpleNamespace,
) -> None:
    """One close when the run's finalization and shutdown both reach the release.

    The run is stopped by shutdown, so its own ``finally`` reaches the transport
    release while shutdown is still inside its grace windows. The gate below
    holds the close open for a moment so both callers are in that window at once.

    The second cancellation this test used to depend on is what the *previous*
    implementation did: it aborted the run's ``aclose()``, the closed flag was
    never set, and shutdown then closed the transport again. On the corrected
    code the run settles inside the first grace window, so shutdown never issues
    a second cancellation at all, and the transport is released exactly once.
    The delay is therefore inert against the corrected code; it exists to
    reproduce the old race, which is finding F-01 in
    ``reports/PHASE_2_1_1R_FINAL_INDEPENDENT_REVIEW_2.md``.
    """
    env.settings = env.settings.model_copy(update={"engine_shutdown_grace_seconds": 0.05})
    engine = await make_engine(env, [source(env, "/never")])
    gate = asyncio.Event()
    entered = asyncio.Event()
    closed: list[str] = []
    original = engine._requests.aclose  # type: ignore[union-attr]

    async def gated_close() -> None:
        closed.append("close")
        entered.set()
        await gate.wait()
        await original()

    engine._requests.aclose = gated_close  # type: ignore[union-attr,method-assign]
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    await wait_until_running(engine, investigation_id)
    run = engine._runs[investigation_id]

    shutdown = asyncio.create_task(engine.shutdown())
    try:
        # The run's own finalization is inside the close, and shutdown is waiting.
        # The wait is on the close itself, not on a budget of loop iterations: the
        # path runs a real database write first, so only the event bounds it.
        await asyncio.wait_for(entered.wait(), timeout=5)
        await asyncio.sleep(0.12)  # both grace windows of 0.05 s elapse

        gate.set()
        await asyncio.wait_for(shutdown, timeout=5)
        await asyncio.wait({run.task}, timeout=5)
    finally:
        # A failing assertion has to report, not park the runner: release the gate
        # and settle every task this test started, whatever happened above.
        gate.set()
        close_task = getattr(engine, "_transport_close_task", None)
        for pending in (shutdown, run.task, close_task):
            if pending is not None and not pending.done():
                pending.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await pending

    assert closed == ["close"], f"the transport was closed {len(closed)} times"
    assert engine._transport_closed is True
    assert engine._shutdown_complete is True
    assert engine.active_runs == 0
    assert run.settled is True
    assert await read_status(env, investigation_id) == InvestigationStatus.CANCELLED.value
    assert await counts_by_status(env, investigation_id) == {"cancelled": 1}
