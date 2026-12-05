"""Retry-After deferral across concurrent requests (Phase 2.1, Task 2).

A ``Retry-After`` is a deadline for the *host*, not a pause for the one task that
happened to receive the 429. These tests pin down four properties:

* the deadline applies even when ``per_host_min_interval_seconds`` is zero;
* a second request to the same host cannot slip past the deadline;
* another host is unaffected;
* a task cancelled while waiting leaves the limiter exactly as it found it.

Most tests drive the limiter with a fake clock so the assertions are exact. The
last two run a real request through the request manager against the local test
server, so the wiring between a 429 response and the deferral is exercised too.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from app.core.config import Settings
from app.engine.rate_limiter import HostRateLimiter
from tests.engine_support import LocalServer, build_test_manager


class FakeClock:
    """A monotonic clock that only moves when something sleeps."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)


def limiter_with_clock(**kwargs: object) -> tuple[HostRateLimiter, FakeClock]:
    """A limiter driven by a fake clock, with a configurable minimum interval."""
    clock = FakeClock()
    limiter = HostRateLimiter(clock=clock, sleep=clock.sleep, **kwargs)  # type: ignore[arg-type]
    return limiter, clock


async def test_a_deferral_is_respected_when_the_minimum_interval_is_zero() -> None:
    limiter, clock = limiter_with_clock(min_interval_seconds=0.0)
    limiter.defer("example.com", 2.0)

    waited = await limiter.acquire("example.com")

    assert waited == pytest.approx(2.0)
    assert clock.now == pytest.approx(1002.0)


async def test_a_second_concurrent_request_cannot_pass_the_deadline() -> None:
    limiter, clock = limiter_with_clock(min_interval_seconds=0.0)
    limiter.defer("example.com", 1.0)

    async def acquire_and_stamp() -> tuple[float, float]:
        waited = await limiter.acquire("example.com")
        return waited, clock.now

    results = await asyncio.gather(acquire_and_stamp(), acquire_and_stamp())

    # Neither request returned before the deadline the host asked for.
    assert [stamp for _, stamp in results] == [pytest.approx(1001.0)] * 2
    assert limiter.snapshot()["deferrals"] == 1


async def test_another_host_is_not_delayed_by_a_deferral() -> None:
    limiter, clock = limiter_with_clock(min_interval_seconds=0.0)
    limiter.defer("example.com", 5.0)

    waited = await limiter.acquire("other.example")

    assert waited == 0.0
    assert clock.now == pytest.approx(1000.0)


async def test_two_deferrals_keep_the_later_deadline() -> None:
    limiter, _ = limiter_with_clock()
    limiter.defer("example.com", 1.0)
    limiter.defer("example.com", 4.0)

    assert limiter.deferred_until("example.com") == pytest.approx(1004.0)


async def test_the_configured_spacing_still_applies_after_a_deferral() -> None:
    limiter, clock = limiter_with_clock(min_interval_seconds=0.5)
    limiter.defer("example.com", 1.0)

    first = await limiter.acquire("example.com")
    second = await limiter.acquire("example.com")

    assert first == pytest.approx(1.0)
    assert second == pytest.approx(0.5)
    assert clock.now == pytest.approx(1001.5)


async def test_cancellation_during_a_rate_limit_wait_does_not_corrupt_the_limiter() -> None:
    # Real sleeps here: the point is that a task really is mid-wait when it is
    # cancelled, which a clock that jumps forward cannot show.
    limiter = HostRateLimiter(min_interval_seconds=0.0)
    limiter.defer("example.com", 5.0)

    task = asyncio.create_task(limiter.acquire("example.com"))
    await asyncio.sleep(0.05)
    assert not task.done()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    # The deadline survived the cancellation, and nothing was reserved for it.
    assert limiter.snapshot()["cancellations"] == 1
    assert limiter.deferred_until("example.com") is not None

    # The next request still has to wait out the rest of the deferral.
    probe = asyncio.create_task(limiter.acquire("example.com"))
    await asyncio.sleep(0.05)
    assert not probe.done()
    probe.cancel()
    with pytest.raises(asyncio.CancelledError):
        await probe
    assert limiter.snapshot()["cancellations"] == 2


async def test_a_429_defers_the_host_through_the_request_manager(settings: Settings) -> None:
    async with LocalServer(retry_after="1") as server:
        port = server.port
        manager = build_test_manager(
            settings=settings,
            hosts=("127.0.0.1", "localhost"),
            max_attempts=0,
            min_interval=0.0,
        )
        try:
            limited = await manager.fetch(f"http://127.0.0.1:{port}/rate")
            assert limited.status == 429
            assert manager.limiter.deferred_until("127.0.0.1") is not None

            started = time.perf_counter()
            after = await manager.fetch(f"http://127.0.0.1:{port}/ok")
            waited_same_host = time.perf_counter() - started

            started = time.perf_counter()
            other = await manager.fetch(f"http://localhost:{port}/ok")
            waited_other_host = time.perf_counter() - started
        finally:
            await manager.aclose()

    assert after.status == 200
    assert other.status == 200
    assert waited_same_host >= 0.9  # the deferral was honoured
    assert waited_other_host < 0.5  # a different host was not held back


async def test_a_503_with_retry_after_also_defers_the_host(settings: Settings) -> None:
    async with LocalServer(retry_after="1") as server:
        port = server.port
        manager = build_test_manager(settings=settings, hosts=("127.0.0.1",), max_attempts=0)
        try:
            response = await manager.fetch(f"http://127.0.0.1:{port}/unavailable")
        finally:
            await manager.aclose()

    assert response.status == 503
    assert manager.limiter.deferred_until("127.0.0.1") is not None


async def test_a_response_without_retry_after_does_not_defer(settings: Settings) -> None:
    async with LocalServer() as server:
        port = server.port
        manager = build_test_manager(settings=settings, hosts=("127.0.0.1",), max_attempts=0)
        try:
            response = await manager.fetch(f"http://127.0.0.1:{port}/bad")
        finally:
            await manager.aclose()

    assert response.status == 400
    assert manager.limiter.deferred_until("127.0.0.1") is None
