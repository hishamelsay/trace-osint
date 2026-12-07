"""Global and per-host concurrency control.

Two limits apply to every request: a global cap (``max_concurrent_requests``)
and an independent cap for each host (``per_host_max_concurrent``). Permits are
released in ``finally`` blocks, so a success, a failure, a timeout and a
cancellation all return their capacity. A cancelled waiter that already holds
the global permit releases it before the exception propagates, which is what
keeps a cancelled investigation from starving the next one.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator


class ConcurrencyController:
    """Enforce the global and per-host limits, with observable counters."""

    def __init__(self, *, max_concurrent_requests: int, per_host_max_concurrent: int) -> None:
        if max_concurrent_requests < 1:
            raise ValueError("max_concurrent_requests must be at least 1")
        if per_host_max_concurrent < 1:
            raise ValueError("per_host_max_concurrent must be at least 1")
        self._max_total = max_concurrent_requests
        self._per_host = per_host_max_concurrent
        self._global = asyncio.Semaphore(max_concurrent_requests)
        self._hosts: dict[str, asyncio.Semaphore] = {}
        self._active = 0
        self._active_per_host: dict[str, int] = {}
        self._peak = 0
        self._peak_per_host: dict[str, int] = {}
        self._waiting = 0
        self._granted = 0

    @property
    def max_concurrent_requests(self) -> int:
        """The global cap."""
        return self._max_total

    @property
    def per_host_max_concurrent(self) -> int:
        """The cap for one host."""
        return self._per_host

    def _host_semaphore(self, host: str) -> asyncio.Semaphore:
        semaphore = self._hosts.get(host)
        if semaphore is None:
            semaphore = asyncio.Semaphore(self._per_host)
            self._hosts[host] = semaphore
        return semaphore

    async def acquire(self, host: str) -> None:
        """Take one global and one host permit.

        Separate from :meth:`permit` so a caller can bound the wait with its own
        deadline: a task that waits forever for its turn holds the whole run open and
        never reaches the code that would record a failure for it.
        """
        self._waiting += 1
        try:
            await self._global.acquire()
        finally:
            self._waiting -= 1
        host_semaphore = self._host_semaphore(host)
        self._waiting += 1
        try:
            await host_semaphore.acquire()
        except BaseException:
            # Cancelled while waiting for the host: the global permit must go back.
            self._global.release()
            raise
        finally:
            self._waiting -= 1
        self._active += 1
        self._granted += 1
        self._active_per_host[host] = self._active_per_host.get(host, 0) + 1
        self._peak = max(self._peak, self._active)
        self._peak_per_host[host] = max(self._peak_per_host.get(host, 0), self._active_per_host[host])

    def release(self, host: str) -> None:
        """Return the two permits :meth:`acquire` took."""
        self._active -= 1
        self._active_per_host[host] -= 1
        self._host_semaphore(host).release()
        self._global.release()

    @asynccontextmanager
    async def permit(self, host: str) -> AsyncIterator[None]:
        """Hold one global and one host permit for the duration of the block."""
        await self.acquire(host)
        try:
            yield
        finally:
            self.release(host)

    def snapshot(self) -> dict[str, object]:
        """Current and peak usage, for the progress payload and the report."""
        return {
            "max_concurrent_requests": self._max_total,
            "per_host_max_concurrent": self._per_host,
            "active": self._active,
            "waiting": self._waiting,
            "granted": self._granted,
            "peak_active": self._peak,
            "active_per_host": dict(self._active_per_host),
            "peak_per_host": dict(self._peak_per_host),
        }
