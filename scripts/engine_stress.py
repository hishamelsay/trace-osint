"""Stress measurements for the bounded scheduler (Phase 2.1, Task 3).

What this prints is what the tests assert, measured at a size the test suite does
not run: a large synthetic task list, a real HTTP workload against a local
server, and a cancellation in the middle of a long run.

    ./.venv/bin/python scripts/engine_stress.py

Nothing here contacts a real website. The HTTP part talks to a local aiohttp
server that counts requests in flight, so the concurrency figure is measured at
the server rather than inferred from the configuration.
"""

from __future__ import annotations

import asyncio
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiohttp import web
from aiohttp.test_utils import TestServer

from app.core.states import FindingState
from app.engine.concurrency import ConcurrencyController
from app.engine.models import SourceSpec, TargetView, TaskOutcome, TaskSpec, TaskStatus
from app.engine.network import NetworkPolicy
from app.engine.progress import ProgressTracker
from app.engine.rate_limiter import HostRateLimiter
from app.engine.request_manager import AiohttpTransport, HttpRequestManager
from app.engine.retry import RetryPolicy
from app.engine.scheduler import TaskScheduler
from app.engine.timeout import Timeouts

STUB_TASKS = 5000
STUB_QUEUE = 16
STUB_CONSUMERS = 8
HTTP_TASKS = 200
HTTP_QUEUE = 16
HTTP_CONCURRENCY = 8
HTTP_DELAY = 0.02
CANCEL_TASKS = 5000


class CountingServer:
    """A local server that records how many requests were in flight at once."""

    def __init__(self) -> None:
        self.in_flight = 0
        self.max_in_flight = 0
        self.requests = 0
        self._server: TestServer | None = None

    async def __aenter__(self) -> "CountingServer":
        application = web.Application()
        application.router.add_route("*", "/{tail:.*}", self._handle)
        self._server = TestServer(application)
        await self._server.start_server()
        return self

    async def __aexit__(self, *exc: object) -> None:
        assert self._server is not None
        await self._server.close()

    @property
    def port(self) -> int:
        assert self._server is not None
        return int(self._server.port)

    async def _handle(self, request: web.Request) -> web.Response:
        self.requests += 1
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(HTTP_DELAY)
            return web.Response(text="ok")
        finally:
            self.in_flight -= 1


class StubWorker:
    """A worker that does no I/O, for measuring the scheduler alone."""

    def __init__(self, *, delay: float = 0.0) -> None:
        self.delay = delay
        self.peak = 0
        self.active = 0

    async def execute(self, task: TaskSpec, *, investigation_id: str) -> TaskOutcome:
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            return TaskOutcome(task=task, status=TaskStatus.COMPLETED, state=FindingState.UNKNOWN)
        finally:
            self.active -= 1


class HttpWorker:
    """A worker that performs a real request through the request manager."""

    def __init__(self, manager: HttpRequestManager) -> None:
        self._manager = manager

    async def execute(self, task: TaskSpec, *, investigation_id: str) -> TaskOutcome:
        result = await self._manager.fetch(task.source.url_for(task.target.value))
        return TaskOutcome(
            task=task,
            status=TaskStatus.COMPLETED if result.status else TaskStatus.FAILED,
            state=FindingState.UNKNOWN if result.status else FindingState.ERROR,
            attempts=result.attempts,
            http_status=result.status,
        )


def tasks(count: int, url_template: str = "https://example.com/{value}") -> list[TaskSpec]:
    source = SourceSpec(name="example", host="example.com", url_template=url_template, category="test")
    return [
        TaskSpec(
            index=index,
            target=TargetView(id=index + 1, kind="username", value=f"target{index}"),
            source=source,
        )
        for index in range(count)
    ]


def mib(value: int) -> str:
    return f"{value / (1024 * 1024):.2f} MiB"


async def measure_stub_run() -> None:
    worker = StubWorker(delay=0.0005)
    scheduler = TaskScheduler(worker=worker, concurrency=STUB_CONSUMERS, queue_size=STUB_QUEUE)  # type: ignore[arg-type]
    collection = tasks(STUB_TASKS)
    tracker = ProgressTracker(investigation_id="stress", total_tasks=len(collection))

    tracemalloc.start()
    started = time.perf_counter()
    outcomes = await scheduler.run(investigation_id="stress", tasks=collection, tracker=tracker)
    wall = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    stats = scheduler.stats
    assert stats is not None
    print(f"stub worker: {STUB_TASKS} tasks, queue {STUB_QUEUE}, consumers {STUB_CONSUMERS}")
    print(f"  consumers (coroutines)        {stats.consumers}")
    print(f"  max queue depth               {stats.max_queue_depth} (bound {stats.queue_size})")
    print(f"  tasks with an outcome         {stats.outcomes}")
    print(f"  abandoned                     {stats.abandoned}")
    print(f"  peak concurrent executions    {worker.peak}")
    print(f"  peak traced memory            {mib(peak)}")
    print(f"  wall                          {wall:.3f} s")
    assert len(outcomes) == STUB_TASKS
    print()


async def measure_http_run() -> None:
    async with CountingServer() as server:
        template = f"http://127.0.0.1:{server.port}/ok?u={{value}}"
        collection = tasks(HTTP_TASKS, template)
        policy = NetworkPolicy(allowed_hosts={"127.0.0.1"}, allow_loopback=True)
        timeouts = Timeouts(connect_seconds=2.0, total_seconds=5.0)
        manager = HttpRequestManager(
            transport=AiohttpTransport(
                policy=policy,
                timeouts=timeouts,
                user_agent="trace-stress",
                max_connections=HTTP_CONCURRENCY,
                max_connections_per_host=HTTP_CONCURRENCY,
                max_bytes=65536,
            ),
            policy=policy,
            retry_policy=RetryPolicy(max_attempts=0, base_backoff_seconds=0.01, max_backoff_seconds=0.02),
            limiter=HostRateLimiter(),
            controller=ConcurrencyController(
                max_concurrent_requests=HTTP_CONCURRENCY,
                per_host_max_concurrent=HTTP_CONCURRENCY,
            ),
            timeouts=timeouts,
            max_bytes=65536,
            user_agent="trace-stress",
        )
        scheduler = TaskScheduler(
            worker=HttpWorker(manager),  # type: ignore[arg-type]
            concurrency=HTTP_CONCURRENCY,
            queue_size=HTTP_QUEUE,
        )
        tracker = ProgressTracker(investigation_id="stress", total_tasks=len(collection))
        tracemalloc.start()
        started = time.perf_counter()
        outcomes = await scheduler.run(
            investigation_id="stress", tasks=collection, tracker=tracker
        )
        wall = time.perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        await manager.aclose()

    stats = scheduler.stats
    assert stats is not None
    print(
        f"real HTTP: {HTTP_TASKS} requests, global {HTTP_CONCURRENCY}, "
        f"per-host {HTTP_CONCURRENCY}, queue {HTTP_QUEUE}, {HTTP_DELAY * 1000:.0f} ms delay"
    )
    print(f"  requests the server saw       {server.requests}")
    print(f"  max in flight at the server   {server.max_in_flight} (limit {HTTP_CONCURRENCY})")
    print(f"  max queue depth               {stats.max_queue_depth} (bound {stats.queue_size})")
    print(f"  consumers (coroutines)        {stats.consumers}")
    print(f"  tasks with an outcome         {stats.outcomes}")
    print(f"  peak traced memory            {mib(peak)}")
    print(f"  wall                          {wall:.3f} s")
    print(f"  throughput                    {HTTP_TASKS / wall:.1f} req/s")
    assert len(outcomes) == HTTP_TASKS
    assert server.max_in_flight <= HTTP_CONCURRENCY
    print()


async def measure_cancellation() -> None:
    worker = StubWorker(delay=0.002)
    scheduler = TaskScheduler(worker=worker, concurrency=STUB_CONSUMERS, queue_size=STUB_QUEUE)  # type: ignore[arg-type]
    collection = tasks(CANCEL_TASKS)
    tracker = ProgressTracker(investigation_id="stress", total_tasks=len(collection))

    tracemalloc.start()
    run = asyncio.create_task(
        scheduler.run(investigation_id="stress", tasks=collection, tracker=tracker)
    )
    await asyncio.sleep(0.1)
    run.cancel()
    try:
        await run
    except asyncio.CancelledError:
        pass
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    stats = scheduler.stats
    assert stats is not None
    leftovers = [task for task in asyncio.all_tasks() if task.get_name().startswith("trace-")]
    print(f"cancellation: {CANCEL_TASKS} tasks, cancelled after 0.1 s")
    print(f"  tasks with an outcome         {stats.outcomes}")
    print(f"  abandoned (no outcome)        {stats.abandoned}")
    print(f"  outcomes + abandoned          {stats.outcomes + stats.abandoned}")
    print(f"  leftover engine coroutines    {len(leftovers)}")
    print(f"  peak traced memory            {mib(peak)}")
    assert stats.outcomes + stats.abandoned == CANCEL_TASKS
    assert leftovers == []
    print()


async def main() -> None:
    print("engine stress - bounded dispatch, measured")
    print("=" * 60)
    print()
    await measure_stub_run()
    await measure_http_run()
    await measure_cancellation()


if __name__ == "__main__":
    asyncio.run(main())
