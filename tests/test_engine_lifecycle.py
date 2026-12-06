"""Investigation lifecycle, persistence and live progress.

Each test builds a real engine against a temporary migrated database and a real
local HTTP server. Nothing is mocked except the source's behaviour: the engine
starts, sends requests, persists task rows and findings, and publishes events
exactly as it does in production.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import AsyncIterator, Sequence

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.states import InvestigationStatus, TargetKind
from app.db.migrations import upgrade_to_head
from app.db.repositories.engine_tasks import EngineTaskRepository
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.concurrency import ConcurrencyController
from app.engine.events import EventBus
from app.engine.exceptions import (
    InvestigationAlreadyRunning,
    InvestigationNotFound,
    SubscriberLimitReached,
)
from app.engine.manager import InvestigationEngine
from app.engine.models import SourceRegistry, SourceSpec
from app.engine.network import NetworkPolicy
from app.engine.rate_limiter import HostRateLimiter
from app.engine.request_manager import AiohttpTransport, HttpRequestManager
from app.engine.retry import RetryPolicy
from app.engine.timeout import Timeouts
from app.main import create_app
from tests.engine_support import LocalServer


@pytest_asyncio.fixture
async def env(settings: Settings) -> AsyncIterator[SimpleNamespace]:
    """A migrated database and a local server, shared by the tests below."""
    await upgrade_to_head(settings.database_url)
    database = Database(settings.database_url)
    async with LocalServer(slow_seconds=0.05) as server:
        yield SimpleNamespace(settings=settings, database=database, server=server)
    await database.dispose()


def source(env: SimpleNamespace, path: str = "/ok", name: str = "local") -> SourceSpec:
    """An approved source pointing at the local server."""
    return SourceSpec(name=name, host="127.0.0.1", url_template=env.server.url(path), category="test")


async def make_engine(
    env: SimpleNamespace,
    sources: Sequence[SourceSpec],
    *,
    total_timeout: float = 2.0,
    concurrency: int = 4,
    bus: EventBus | None = None,
) -> InvestigationEngine:
    """Build and start an engine wired to the local server."""
    registry = SourceRegistry(sources=tuple(sources))
    policy = NetworkPolicy(allowed_hosts=registry.hosts, allow_loopback=True)
    timeouts = Timeouts(connect_seconds=1.0, total_seconds=total_timeout)
    manager = HttpRequestManager(
        transport=AiohttpTransport(
            policy=policy,
            timeouts=timeouts,
            user_agent="trace-test",
            max_connections=concurrency,
            max_connections_per_host=concurrency,
            max_bytes=65536,
        ),
        policy=policy,
        retry_policy=RetryPolicy(max_attempts=0, base_backoff_seconds=0.01, max_backoff_seconds=0.02),
        limiter=HostRateLimiter(),
        controller=ConcurrencyController(
            max_concurrent_requests=concurrency, per_host_max_concurrent=concurrency
        ),
        timeouts=timeouts,
        max_bytes=65536,
        user_agent="trace-test",
    )
    engine = InvestigationEngine(
        settings=env.settings,
        database=env.database,
        registry=registry,
        request_manager=manager,
        bus=bus,
    )
    await engine.start()
    return engine


async def make_investigation(env: SimpleNamespace, values: Sequence[str] = ("alice",)) -> str:
    """Store an investigation with one target per value."""
    async with env.database.transaction() as session:
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(kind=TargetKind.USERNAME, value=value) for value in values]
        )
        return investigation.id


async def read_status(env: SimpleNamespace, investigation_id: str) -> str:
    """The persisted status of one investigation."""
    async with env.database.transaction() as session:
        investigation = await InvestigationRepository(session).get(investigation_id)
        assert investigation is not None
        return investigation.status


async def read_tasks(env: SimpleNamespace, investigation_id: str):
    """The persisted task rows of one investigation."""
    async with env.database.transaction() as session:
        return list(await EngineTaskRepository(session).list_for_investigation(investigation_id))


async def read_findings(env: SimpleNamespace, investigation_id: str):
    """The persisted findings of one investigation."""
    from app.db.repositories.findings import FindingRepository

    async with env.database.transaction() as session:
        return list(await FindingRepository(session).list_for_investigation(investigation_id))


async def test_a_run_completes_and_persists_progress_and_findings(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env)])
    try:
        investigation_id = await make_investigation(env, ("alice", "bob"))
        initial = await engine.submit(investigation_id)
        assert initial.total_tasks == 2
        assert initial.status == "pending"
        final = await engine.wait(investigation_id, timeout=5)
    finally:
        await engine.shutdown()

    assert final.status == "completed"
    assert final.completed_tasks == 2
    assert final.successful_tasks == 2
    assert final.failed_tasks == 0
    assert final.progress_percent == 100
    assert await read_status(env, investigation_id) == InvestigationStatus.COMPLETED.value
    tasks = await read_tasks(env, investigation_id)
    assert [task.status for task in tasks] == ["completed", "completed"]
    findings = await read_findings(env, investigation_id)
    assert len(findings) == 2
    # A 200 from a transport is not proof that an account exists; the state says so.
    assert {finding.state for finding in findings} == {"UNKNOWN"}
    assert all("not an account verdict" in (finding.evidence_summary or "") for finding in findings)


async def test_a_second_run_of_the_same_investigation_is_refused(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/slow")])
    try:
        investigation_id = await make_investigation(env)
        await engine.submit(investigation_id)
        with pytest.raises(InvestigationAlreadyRunning):
            await engine.submit(investigation_id)
        await engine.wait(investigation_id, timeout=5)
        # Once finished, the same investigation may be run again; findings are
        # updated in place rather than duplicated.
        await engine.submit(investigation_id)
        await engine.wait(investigation_id, timeout=5)
        findings = await read_findings(env, investigation_id)
    finally:
        await engine.shutdown()
    assert len(findings) == 1


async def test_an_unknown_investigation_is_reported(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env)])
    try:
        with pytest.raises(InvestigationNotFound):
            await engine.submit("does-not-exist")
        with pytest.raises(InvestigationNotFound):
            await engine.progress("does-not-exist")
    finally:
        await engine.shutdown()


async def test_cancellation_stops_the_run_and_persists_it(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/never")])
    try:
        investigation_id = await make_investigation(env, ("alice", "bob", "carol"))
        await engine.submit(investigation_id)
        for _ in range(200):
            if (await engine.progress(investigation_id)).status == "running":
                break
            await asyncio.sleep(0.01)
        snapshot = await engine.cancel(investigation_id)
        assert engine.active_runs == 0
    finally:
        await engine.shutdown()

    assert snapshot.status == "cancelled"
    assert snapshot.cancelled_tasks == 3
    assert await read_status(env, investigation_id) == InvestigationStatus.CANCELLED.value
    tasks = await read_tasks(env, investigation_id)
    assert {task.status for task in tasks} == {"cancelled"}


async def test_partial_findings_survive_a_failing_task(env: SimpleNamespace) -> None:
    failing = SourceSpec(name="slow", host="127.0.0.1", url_template=env.server.url("/slow"), category="test")
    engine = await make_engine(env, [source(env), failing], total_timeout=0.05)
    try:
        investigation_id = await make_investigation(env)
        await engine.submit(investigation_id)
        final = await engine.wait(investigation_id, timeout=5)
    finally:
        await engine.shutdown()

    assert final.total_tasks == 2
    assert final.completed_tasks == 2
    assert final.successful_tasks == 1
    assert final.failed_tasks == 1
    # The successful check is kept, and the failure is recorded as a failure
    # rather than as a negative finding about the target.
    findings = await read_findings(env, investigation_id)
    assert len(findings) == 2
    assert {finding.state for finding in findings} == {"UNKNOWN", "ERROR"}
    tasks = await read_tasks(env, investigation_id)
    statuses = {task.status for task in tasks}
    assert statuses == {"completed", "failed"}
    failed = next(task for task in tasks if task.status == "failed")
    assert failed.finding_state == "ERROR"
    assert await read_status(env, investigation_id) == InvestigationStatus.COMPLETED.value


async def test_two_investigations_run_at_the_same_time(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/slow")])
    try:
        first = await make_investigation(env, ("alice",))
        second = await make_investigation(env, ("bob",))
        await engine.submit(first)
        await engine.submit(second)
        assert engine.active_runs == 2
        await engine.wait(first, timeout=5)
        await engine.wait(second, timeout=5)
    finally:
        await engine.shutdown()

    assert len(await read_findings(env, first)) == 1
    assert len(await read_findings(env, second)) == 1


async def test_shutdown_cancels_active_runs_and_records_them(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/never")])
    investigation_id = await make_investigation(env, ("alice",))
    await engine.submit(investigation_id)
    for _ in range(200):
        if (await engine.progress(investigation_id)).status == "running":
            break
        await asyncio.sleep(0.01)
    await engine.shutdown()
    assert engine.active_runs == 0
    assert await read_status(env, investigation_id) == InvestigationStatus.CANCELLED.value
    tasks = await read_tasks(env, investigation_id)
    assert {task.status for task in tasks} == {"cancelled"}


async def test_progress_of_a_finished_run_is_rebuilt_from_the_database(
    env: SimpleNamespace,
) -> None:
    engine = await make_engine(env, [source(env)])
    investigation_id = await make_investigation(env, ("alice", "bob"))
    await engine.submit(investigation_id)
    await engine.wait(investigation_id, timeout=5)
    await engine.shutdown()

    fresh = await make_engine(env, [source(env)])
    try:
        snapshot = await fresh.progress(investigation_id)
    finally:
        await fresh.shutdown()
    assert snapshot.status == "completed"
    assert snapshot.total_tasks == 2
    assert snapshot.completed_tasks == 2
    assert snapshot.successful_tasks == 2


async def test_the_progress_endpoint_serves_an_unstarted_investigation(
    env: SimpleNamespace,
) -> None:
    engine = await make_engine(env, [source(env)])
    application = create_app(env.settings)
    try:
        async with application.router.lifespan_context(application):
            application.state.engine = engine
            investigation_id = await make_investigation(env)
            transport = ASGITransport(app=application)
            async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
                progress = await client.get(f"/api/investigations/{investigation_id}/progress")
                missing = await client.get("/api/investigations/nope/progress")
                unknown_run = await client.post("/api/investigations/nope/run")
    finally:
        await engine.shutdown()

    assert progress.status_code == 200
    body = progress.json()
    assert body["status"] == "pending"
    assert body["total_tasks"] == 0
    assert body["progress_percent"] == 0
    assert missing.status_code == 404
    assert unknown_run.status_code == 404


async def test_the_run_endpoint_is_idempotent_while_running(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/hold")])
    application = create_app(env.settings)
    try:
        async with application.router.lifespan_context(application):
            application.state.engine = engine
            investigation_id = await make_investigation(env)
            transport = ASGITransport(app=application)
            async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
                accepted = await client.post(f"/api/investigations/{investigation_id}/run")
                conflict = await client.post(f"/api/investigations/{investigation_id}/run")
                cancelled = await client.post(f"/api/investigations/{investigation_id}/cancel")
            await engine.wait(investigation_id, timeout=5)
    finally:
        await engine.shutdown()

    assert accepted.status_code == 202
    assert accepted.json()["total_tasks"] == 1
    # A second call is not a conflict: it answers with the run already going, so a client
    # that posts both calls cannot start the work twice or fail on the second.
    assert conflict.status_code == 202
    assert conflict.json()["total_tasks"] == 1
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"


async def test_a_scan_posted_to_the_adapter_alone_finishes(env: SimpleNamespace) -> None:
    """One call to the frontend's create route is enough: the run starts and completes.

    This is the shape a caller that is not the web page uses. Before the route submitted
    the run, this scan stayed at pending with no task rows and nothing said why.
    """
    engine = await make_engine(env, [source(env, "/ok")])
    application = create_app(env.settings)
    try:
        async with application.router.lifespan_context(application):
            application.state.engine = engine
            transport = ASGITransport(app=application)
            async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
                started = await client.post(
                    "/api/scan", json={"target": "octocat", "consent": True}
                )
                assert started.status_code == 202, started.text
                scan_id = started.json()["id"]
                await engine.wait(scan_id, timeout=5)
                finished = await client.get("/api/scan/%s" % scan_id)
    finally:
        await engine.shutdown()

    assert finished.status_code == 200, finished.text
    body = finished.json()
    assert body["state"] == "done"
    assert body["total"] == 1
    assert body["done"] == 1


async def test_the_events_endpoint_streams_real_progress(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/hold")])
    application = create_app(env.settings)
    try:
        async with application.router.lifespan_context(application):
            application.state.engine = engine
            investigation_id = await make_investigation(env)
            await engine.submit(investigation_id)
            transport = ASGITransport(app=application)
            async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
                response = await client.get(
                    f"/api/investigations/{investigation_id}/events", timeout=10
                )
            await engine.wait(investigation_id, timeout=5)
    finally:
        await engine.shutdown()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    body = response.text
    assert "event: snapshot" in body
    assert "event: progress" in body
    assert "event: done" in body
    assert '"progress_percent"' in body
    # The subscriber was removed when the stream ended.
    assert engine.bus.stats()["subscribers"] == 0


async def test_the_events_endpoint_ends_for_a_finished_investigation(
    env: SimpleNamespace,
) -> None:
    engine = await make_engine(env, [source(env)])
    application = create_app(env.settings)
    try:
        async with application.router.lifespan_context(application):
            application.state.engine = engine
            investigation_id = await make_investigation(env)
            await engine.submit(investigation_id)
            await engine.wait(investigation_id, timeout=5)
            transport = ASGITransport(app=application)
            async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
                response = await client.get(
                    f"/api/investigations/{investigation_id}/events", timeout=10
                )
    finally:
        await engine.shutdown()

    assert response.status_code == 200
    assert "event: snapshot" in response.text
    assert "event: done" in response.text


async def test_a_subscriber_gets_the_snapshot_first_and_heartbeats_after(
    env: SimpleNamespace,
) -> None:
    bus = EventBus(queue_size=4, heartbeat_seconds=0.05, max_subscribers=2)
    engine = await make_engine(env, [source(env, "/hold")], bus=bus)
    try:
        investigation_id = await make_investigation(env)
        await engine.submit(investigation_id)
        subscription = await engine.subscribe(investigation_id)
        stream = subscription.stream()
        first = await anext(stream)
        heartbeat = {"event": "none"}
        for _ in range(10):
            event = await anext(stream)
            if event["event"] == "heartbeat":
                heartbeat = event
                break
        await stream.aclose()
    finally:
        await engine.shutdown()

    assert first["event"] == "snapshot"
    assert first["data"]["investigation_id"] == investigation_id
    assert heartbeat["event"] == "heartbeat"


async def test_a_slow_subscriber_cannot_grow_its_queue_without_limit(
    env: SimpleNamespace,
) -> None:
    bus = EventBus(queue_size=2, heartbeat_seconds=5.0, max_subscribers=2)
    engine = await make_engine(env, [source(env, "/hold")], bus=bus)
    try:
        investigation_id = await make_investigation(env)
        await engine.submit(investigation_id)
        subscription = await engine.subscribe(investigation_id)
        for _ in range(10):
            bus.publish(investigation_id, {"event": "progress", "data": {"n": 1}})
        stats = bus.stats()
        await subscription.stream().aclose()
    finally:
        await engine.shutdown()

    assert subscription.dropped >= 8  # bounded queue, oldest dropped
    assert stats["queue_size"] == 2
    assert stats["dropped"] >= 8


async def test_the_subscriber_limit_is_enforced(env: SimpleNamespace) -> None:
    bus = EventBus(queue_size=2, heartbeat_seconds=5.0, max_subscribers=1)
    engine = await make_engine(env, [source(env, "/hold")], bus=bus)
    try:
        investigation_id = await make_investigation(env)
        await engine.submit(investigation_id)
        subscription = await engine.subscribe(investigation_id)
        with pytest.raises(SubscriberLimitReached):
            bus.subscribe(investigation_id, initial={})
        subscription.close()
        assert bus.stats()["subscribers"] == 0
    finally:
        await engine.shutdown()


async def test_a_disconnected_subscriber_is_cleaned_up(env: SimpleNamespace) -> None:
    bus = EventBus(queue_size=4, heartbeat_seconds=5.0, max_subscribers=2)
    engine = await make_engine(env, [source(env, "/hold")], bus=bus)
    try:
        investigation_id = await make_investigation(env)
        await engine.submit(investigation_id)
        subscription = await engine.subscribe(investigation_id)
        assert bus.stats()["subscribers"] == 1
        stream = subscription.stream()
        await anext(stream)  # the snapshot
        await stream.aclose()  # the client went away
        assert bus.stats()["subscribers"] == 0
        # A new subscriber is accepted immediately, so nothing was left behind.
        replacement = await engine.subscribe(investigation_id)
        assert bus.stats()["subscribers"] == 1
        replacement.close()
    finally:
        await engine.shutdown()


# ------------------------------------------ lazy planning and batching (2.1.1)
async def test_preparation_writes_the_plan_in_bounded_batches(env: SimpleNamespace) -> None:
    """Nine tasks prepared two at a time: five short transactions, nine rows."""
    env.settings = env.settings.model_copy(update={"task_prepare_batch_size": 2})
    engine = await make_engine(env, [source(env, name=f"src{index}") for index in range(3)])
    try:
        investigation_id = await make_investigation(env, ("alice", "bob", "carol"))
        await engine.submit(investigation_id)
        await engine.wait(investigation_id, timeout=5)

        stats = engine.last_prepare_stats
        assert stats is not None
        assert stats["planned"] == 9
        assert stats["batches"] == 5
        assert stats["batch_size"] == 2
        assert stats["rows_inserted"] == 9

        rows = await read_tasks(env, investigation_id)
        assert len(rows) == 9

        # Preparing the same plan again inserts nothing: the unique constraint holds.
        async with env.database.transaction() as session:
            investigation = await InvestigationRepository(session).get(investigation_id)
        again = await engine._prepare_plan(
            investigation_id, engine._plan(investigation, engine._registry)
        )
        assert again["rows_inserted"] == 0
        assert again["batches"] == 5
        assert len(await read_tasks(env, investigation_id)) == 9
    finally:
        await engine.shutdown()


async def test_a_failed_preparation_batch_keeps_the_committed_batches(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A batch that fails rolls back alone; earlier batches stay durable."""
    env.settings = env.settings.model_copy(update={"task_prepare_batch_size": 2})
    engine = await make_engine(env, [source(env, name="local")])
    try:
        investigation_id = await make_investigation(env, ("alice", "bob", "carol", "dave", "erin"))
        async with env.database.transaction() as session:
            investigation = await InvestigationRepository(session).get(investigation_id)

        original = EngineTaskRepository.insert_pending
        calls = {"count": 0}

        async def flaky(self, investigation_id: str, rows) -> int:
            calls["count"] += 1
            if calls["count"] == 2:
                raise RuntimeError("scripted preparation failure")
            return await original(self, investigation_id, rows)

        monkeypatch.setattr(EngineTaskRepository, "insert_pending", flaky)
        with pytest.raises(RuntimeError):
            await engine._prepare_plan(
                investigation_id, engine._plan(investigation, engine._registry)
            )

        assert calls["count"] == 2
        rows = await read_tasks(env, investigation_id)
        assert len(rows) == 2  # the first batch is durable; the failed one left nothing
    finally:
        await engine.shutdown()


# ------------------------------------------ cancellation accounting (2.1.1r)
async def assert_cancelled_accounting(env: SimpleNamespace, investigation_id: str, snapshot) -> None:
    """One terminal state per task, and every counter equal to the rows.

    Every status is compared, not just the cancelled one: ``interrupted`` has its
    own counter, and a row left ``pending`` or ``running`` after a stop would be a
    state nobody accounted for.
    """
    rows = await read_tasks(env, investigation_id)
    by_status: dict[str, int] = {}
    for row in rows:
        by_status[row.status] = by_status.get(row.status, 0) + 1

    assert sum(by_status.values()) == snapshot.total_tasks
    assert snapshot.status == "cancelled"
    assert snapshot.successful_tasks == by_status.get("completed", 0)
    assert snapshot.failed_tasks == by_status.get("failed", 0)
    assert snapshot.cancelled_tasks == by_status.get("cancelled", 0)
    assert snapshot.interrupted_tasks == by_status.get("interrupted", 0)
    assert by_status.get("pending", 0) == 0
    assert by_status.get("running", 0) == 0
    # completed_tasks is the terminal total, not the database's "completed" status.
    assert snapshot.completed_tasks == snapshot.total_tasks
    assert snapshot.completed_tasks == (
        snapshot.successful_tasks
        + snapshot.failed_tasks
        + snapshot.cancelled_tasks
        + snapshot.interrupted_tasks
    )
    assert await read_status(env, investigation_id) == "cancelled"
    leftovers = [task for task in asyncio.all_tasks() if task.get_name().startswith("trace-")]
    assert leftovers == []


async def test_cancel_before_task_generation_completes(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/hold")], concurrency=2)
    try:
        investigation_id = await make_investigation(env, tuple(f"user{index}" for index in range(20)))
        await engine.submit(investigation_id)
        snapshot = await engine.cancel(investigation_id)
        await assert_cancelled_accounting(env, investigation_id, snapshot)
    finally:
        await engine.shutdown()


async def test_cancel_while_tasks_are_being_dispatched(env: SimpleNamespace) -> None:
    env.settings = env.settings.model_copy(update={"task_queue_size": 1})
    engine = await make_engine(env, [source(env, "/slow")], concurrency=2)
    try:
        investigation_id = await make_investigation(env, tuple(f"user{index}" for index in range(40)))
        await engine.submit(investigation_id)
        await asyncio.sleep(0.02)
        snapshot = await engine.cancel(investigation_id)
        await assert_cancelled_accounting(env, investigation_id, snapshot)
    finally:
        await engine.shutdown()


async def test_cancel_while_workers_are_executing(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/slow")], concurrency=2)
    try:
        investigation_id = await make_investigation(env, tuple(f"user{index}" for index in range(12)))
        await engine.submit(investigation_id)
        # Wait for the first answer to land rather than sleeping a fixed 120 ms. The sleep
        # expired before any worker had committed whenever the machine was busy, and the
        # test then failed for the machine's speed rather than for the engine's behaviour.
        for _ in range(500):
            rows = await read_tasks(env, investigation_id)
            if any(row.status == "completed" for row in rows):
                break
            await asyncio.sleep(0.01)
        snapshot = await engine.cancel(investigation_id)
        await assert_cancelled_accounting(env, investigation_id, snapshot)
        assert snapshot.successful_tasks >= 1  # some work had landed before the stop
    finally:
        await engine.shutdown()


# The timing-based version of the "persisted just before the cancellation" case
# lived here. It slept for 10 ms and then cancelled, which never proved that the
# window was reached. The deterministic replacement - a worker paused after its
# commit and before the scheduler records the outcome - is
# tests/test_engine_shutdown.py::test_the_race_window_is_reached_and_the_counters_follow_the_rows.


async def test_cancel_with_a_partially_filled_queue(env: SimpleNamespace) -> None:
    env.settings = env.settings.model_copy(update={"task_queue_size": 2})
    engine = await make_engine(env, [source(env, "/hold")], concurrency=2)
    try:
        investigation_id = await make_investigation(env, tuple(f"user{index}" for index in range(16)))
        await engine.submit(investigation_id)
        await asyncio.sleep(0.05)
        snapshot = await engine.cancel(investigation_id)
        await assert_cancelled_accounting(env, investigation_id, snapshot)
    finally:
        await engine.shutdown()


async def test_cancel_after_some_tasks_have_completed(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/ok")], concurrency=1)
    try:
        investigation_id = await make_investigation(env, tuple(f"user{index}" for index in range(30)))
        await engine.submit(investigation_id)
        for _ in range(200):
            rows = await read_tasks(env, investigation_id)
            if sum(1 for row in rows if row.status == "completed") >= 2:
                break
            await asyncio.sleep(0.01)
        snapshot = await engine.cancel(investigation_id)
        await assert_cancelled_accounting(env, investigation_id, snapshot)
        assert snapshot.successful_tasks >= 2
    finally:
        await engine.shutdown()


async def test_cancel_with_multiple_consumers(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/slow")], concurrency=4)
    try:
        investigation_id = await make_investigation(env, tuple(f"user{index}" for index in range(24)))
        await engine.submit(investigation_id)
        await asyncio.sleep(0.08)
        snapshot = await engine.cancel(investigation_id)
        await assert_cancelled_accounting(env, investigation_id, snapshot)
    finally:
        await engine.shutdown()


async def test_repeated_cancellation_returns_the_persisted_state(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/hold")], concurrency=2)
    try:
        investigation_id = await make_investigation(env, tuple(f"user{index}" for index in range(10)))
        await engine.submit(investigation_id)
        first = await engine.cancel(investigation_id)
        second = await engine.cancel(investigation_id)
        await assert_cancelled_accounting(env, investigation_id, second)
        assert second.status == first.status == "cancelled"
        assert second.total_tasks == first.total_tasks == 10
        assert second.cancelled_tasks == first.cancelled_tasks
    finally:
        await engine.shutdown()


# ------------------------------------- investigation status semantics (2.1.1r)
async def test_status_is_completed_when_every_task_succeeds(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/ok")], concurrency=2)
    try:
        investigation_id = await make_investigation(env, ("alice", "bob"))
        await engine.submit(investigation_id)
        final = await engine.wait(investigation_id, timeout=5)
        assert final.status == "completed"
        assert (final.successful_tasks, final.failed_tasks) == (2, 0)
        assert await read_status(env, investigation_id) == "completed"
    finally:
        await engine.shutdown()


async def test_status_is_completed_with_partial_results_and_counts_show_the_failures(
    env: SimpleNamespace,
) -> None:
    """COMPLETED means the run finished; the failed count says it was not clean."""
    refused = SourceSpec(
        name="refused",
        host="127.0.0.1",
        url_template="http://127.0.0.1:1/{value}",
        category="test",
    )
    engine = await make_engine(env, [source(env, "/ok", name="good"), refused], concurrency=2)
    try:
        investigation_id = await make_investigation(env, ("alice",))
        await engine.submit(investigation_id)
        final = await engine.wait(investigation_id, timeout=5)
        assert final.status == "completed"
        assert (final.successful_tasks, final.failed_tasks) == (1, 1)
        rows = await read_tasks(env, investigation_id)
        assert sorted(row.status for row in rows) == ["completed", "failed"]
    finally:
        await engine.shutdown()


async def test_status_is_failed_when_every_task_fails(env: SimpleNamespace) -> None:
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
        assert final.status == "failed"
        assert (final.successful_tasks, final.failed_tasks) == (0, 2)
        assert await read_status(env, investigation_id) == "failed"
    finally:
        await engine.shutdown()


async def test_status_is_cancelled_and_partial_results_stay_readable(env: SimpleNamespace) -> None:
    engine = await make_engine(env, [source(env, "/slow")], concurrency=1)
    try:
        investigation_id = await make_investigation(env, tuple(f"user{index}" for index in range(10)))
        await engine.submit(investigation_id)
        await asyncio.sleep(0.12)
        snapshot = await engine.cancel(investigation_id)
        assert snapshot.status == "cancelled"
        findings = await read_findings(env, investigation_id)
        assert len(findings) == snapshot.successful_tasks
    finally:
        await engine.shutdown()
