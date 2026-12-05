"""Concurrency, rate limiting and permit hygiene, measured on a local server.

The server records how many requests were in flight at the same moment, so the
assertions below are measurements rather than inferences from sleeping.
"""

from __future__ import annotations

import asyncio

import pytest

from app.core.config import Settings
from app.engine.concurrency import ConcurrencyController
from tests.engine_support import LocalServer, build_test_manager


def loopback_resolver(address: str = "127.0.0.1"):
    """Resolve every name to one loopback address, so tests never touch DNS."""

    async def resolver(host: str, port: int) -> tuple[str, ...]:
        return (address,)

    return resolver


async def test_the_global_limit_is_measured(settings: Settings) -> None:
    async with LocalServer() as server:
        manager = build_test_manager(settings=settings, max_concurrent=3, per_host=3)
        try:
            await asyncio.gather(
                *(manager.fetch(server.url(f"/concurrency?i={index}")) for index in range(9))
            )
            snapshot = manager.controller.snapshot()
        finally:
            await manager.aclose()
    assert len(server.requests) == 9
    assert server.max_in_flight == 3
    assert snapshot["peak_active"] == 3


async def test_per_host_limits_are_independent(settings: Settings) -> None:
    async with LocalServer() as server:
        manager = build_test_manager(
            settings=settings,
            hosts=("127.0.0.1", "localhost"),
            max_concurrent=4,
            per_host=2,
            resolver=loopback_resolver(),
        )
        try:
            await asyncio.gather(
                *(
                    manager.fetch(server.url(f"/concurrency?i={index}", host=host))
                    for host in ("127.0.0.1", "localhost")
                    for index in range(4)
                )
            )
            snapshot = manager.controller.snapshot()
        finally:
            await manager.aclose()
    assert len(server.requests) == 8
    assert server.max_in_flight_per_host["127.0.0.1"] == 2
    assert server.max_in_flight_per_host["localhost"] == 2
    assert server.max_in_flight == 4  # the two hosts fill the global limit together
    assert snapshot["peak_per_host"]["127.0.0.1"] == 2


async def test_the_rate_limiter_spaces_requests_to_one_host(settings: Settings) -> None:
    async with LocalServer() as server:
        manager = build_test_manager(settings=settings, min_interval=0.05)
        try:
            for _ in range(3):
                await manager.fetch(server.url("/ok"))
        finally:
            await manager.aclose()
    gaps = [later - earlier for earlier, later in zip(server.arrivals, server.arrivals[1:])]
    assert len(gaps) == 2
    assert all(gap >= 0.045 for gap in gaps), gaps


async def test_cancelling_a_request_releases_its_permits(settings: Settings) -> None:
    async with LocalServer() as server:
        manager = build_test_manager(settings=settings, max_concurrent=1, per_host=1)
        try:
            task = asyncio.create_task(manager.fetch(server.url("/never")))
            for _ in range(100):
                if manager.controller.snapshot()["active"] == 1:
                    break
                await asyncio.sleep(0.01)
            assert manager.controller.snapshot()["active"] == 1
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert manager.controller.snapshot()["active"] == 0
            # The capacity is usable again, which is what proves the release.
            recovered = await manager.fetch(server.url("/ok"))
        finally:
            await manager.aclose()
    assert recovered.status == 200


async def test_a_cancelled_waiter_does_not_hold_the_global_permit() -> None:
    controller = ConcurrencyController(max_concurrent_requests=1, per_host_max_concurrent=1)
    holder_ready = asyncio.Event()
    release_holder = asyncio.Event()

    async def holder() -> None:
        async with controller.permit("host-a"):
            holder_ready.set()
            await release_holder.wait()

    async def waiter() -> None:
        async with controller.permit("host-b"):
            pass

    holder_task = asyncio.create_task(holder())
    await holder_ready.wait()
    waiting = asyncio.create_task(waiter())
    await asyncio.sleep(0.05)
    assert controller.snapshot()["waiting"] >= 1
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    release_holder.set()
    await holder_task
    assert controller.snapshot()["active"] == 0
    # A fresh permit is granted immediately, so nothing leaked.
    async with controller.permit("host-c"):
        assert controller.snapshot()["active"] == 1
