"""Per-host rate limiting.

The limiter spaces requests to the same host by a configured minimum interval.
A slot is reserved under a lock and the waiting happens outside it, so a burst
of tasks queues in order instead of all waking at once. ``defer`` pushes a
host's next slot forward when the host asks for it through ``Retry-After``.
"""

from __future__ import annotations

import asyncio
import time
from typing import Callable


class HostRateLimiter:
    """Minimum spacing between requests to the same host."""

    def __init__(
        self,
        *,
        min_interval_seconds: float = 0.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], "asyncio.Future[None] | object"] = asyncio.sleep,
    ) -> None:
        self._interval = max(0.0, float(min_interval_seconds))
        self._clock = clock
        self._sleep = sleep
        self._next_slot: dict[str, float] = {}
        self._lock = asyncio.Lock()
        self._waits = 0
        self._total_wait = 0.0

    @property
    def min_interval_seconds(self) -> float:
        """Configured spacing."""
        return self._interval

    async def acquire(self, host: str) -> float:
        """Reserve a slot for ``host`` and wait for it. Returns seconds waited."""
        if self._interval <= 0.0:
            return 0.0
        async with self._lock:
            now = self._clock()
            slot = max(now, self._next_slot.get(host, now))
            self._next_slot[host] = slot + self._interval
        delay = slot - self._clock()
        if delay > 0.0:
            self._waits += 1
            self._total_wait += delay
            await self._sleep(delay)
            return delay
        return 0.0

    def defer(self, host: str, seconds: float) -> None:
        """Push the host's next slot forward by ``seconds`` (``Retry-After``)."""
        if seconds <= 0.0:
            return
        target = self._clock() + seconds
        self._next_slot[host] = max(self._next_slot.get(host, 0.0), target)

    def snapshot(self) -> dict[str, object]:
        """Counters for the report."""
        return {
            "min_interval_seconds": self._interval,
            "hosts": len(self._next_slot),
            "waits": self._waits,
            "total_wait_seconds": round(self._total_wait, 3),
        }
