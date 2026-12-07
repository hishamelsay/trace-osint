"""Per-host rate limiting and ``Retry-After`` deferral.

Two different waits are enforced here, and they are deliberately independent:

* the configured minimum interval between requests to the same host
  (``per_host_min_interval_seconds``), which is spacing the operator chose;
* a deferral the *host* asked for through ``Retry-After``, which is a deadline
  every later request to that host must respect.

The deferral is enforced even when the configured interval is zero. That case
used to return immediately, which meant a 429 could be answered by another
request from a concurrent task while the host was still asking for quiet.

All internal deadlines are monotonic, so a wall-clock adjustment cannot shorten
or extend a wait. A slot is reserved only when ``acquire`` is about to return,
so a task cancelled while waiting leaves no reservation behind and cannot
corrupt the limiter's state for the requests that follow.
"""

from __future__ import annotations

import asyncio
import time
from typing import Callable


class HostRateLimiter:
    """Minimum spacing plus ``Retry-After`` deferral, per host."""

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
        self._deferred_until: dict[str, float] = {}
        self._lock = asyncio.Lock()
        self._waits = 0
        self._total_wait = 0.0
        self._deferrals = 0
        self._cancellations = 0

    @property
    def min_interval_seconds(self) -> float:
        """Configured spacing between requests to one host."""
        return self._interval

    def deferred_until(self, host: str) -> float | None:
        """The monotonic deadline a ``Retry-After`` set for this host, if any."""
        return self._deferred_until.get(host)

    async def acquire(self, host: str) -> float:
        """Wait until ``host`` may be contacted, then reserve the next slot.

        Returns the seconds spent waiting. The wait happens outside the lock, so
        concurrent tasks queue instead of blocking each other, and the loop
        re-checks the deadline after every sleep so a deferral that arrives while
        a task is already waiting is still honoured.
        """
        waited = 0.0
        while True:
            async with self._lock:
                now = self._clock()
                ready_at = max(
                    self._next_slot.get(host, now),
                    self._deferred_until.get(host, now),
                )
                if ready_at <= now:
                    # Reserve before returning, so the next task measures from here.
                    self._next_slot[host] = now + self._interval
                    return waited
                delay = ready_at - now
            self._waits += 1
            self._total_wait += delay
            try:
                await self._sleep(delay)
            except asyncio.CancelledError:
                # No reservation was taken, so a cancelled waiter leaves the host
                # exactly as it found it: the deadline still applies to everyone else.
                self._cancellations += 1
                raise
            waited += delay

    def defer(self, host: str, seconds: float) -> float | None:
        """Hold every request to ``host`` for ``seconds`` (``Retry-After``).

        The deadline is the later of the current one and the new one, so two
        concurrent deferrals cannot shorten each other. Returns the deadline.
        """
        if seconds <= 0.0:
            return None
        target = self._clock() + float(seconds)
        self._deferred_until[host] = max(self._deferred_until.get(host, 0.0), target)
        self._deferrals += 1
        return self._deferred_until[host]

    def reset(self) -> None:
        """Forget every host's deadline, for a run that is about to start.

        A ``Retry-After`` is a statement about a host at one moment, and the manager
        that holds this limiter outlives the run that met it. Carrying the deadline
        into the next run made a host that asked for quiet during one scan hold up a
        different scan minutes later, with its tasks waiting and nothing recorded.
        """
        self._next_slot.clear()
        self._deferred_until.clear()

    def snapshot(self) -> dict[str, object]:
        """Counters for the report."""
        return {
            "min_interval_seconds": self._interval,
            "hosts": len(self._next_slot),
            "deferred_hosts": len(self._deferred_until),
            "waits": self._waits,
            "deferrals": self._deferrals,
            "cancellations": self._cancellations,
            "total_wait_seconds": round(self._total_wait, 3),
        }
