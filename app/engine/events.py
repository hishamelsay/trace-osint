"""In-process event bus for live progress (Server-Sent Events).

Each subscriber owns a bounded queue. When a subscriber is slower than the
engine, the oldest queued event is dropped and a counter records it: the queue
never grows without limit, and a stalled client cannot slow the investigation
down. A heartbeat is produced by the stream itself when no event arrives in
time, so an idle but healthy connection stays open and a dead one is noticed.

The bus is per process. Two uvicorn workers do not share it, so a subscriber
connected to worker A sees only the runs executed by worker A. That limitation
is documented in ``docs/engine.md`` and is the reason the engine is specified
for a single worker in this phase.
"""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator

from app.engine.exceptions import SubscriberLimitReached


class _Close:
    """Sentinel pushed to a subscriber's queue when the run is over."""


_CLOSE = _Close()


class Subscription:
    """One subscriber's bounded view of an investigation's events."""

    def __init__(
        self,
        *,
        bus: "EventBus",
        investigation_id: str,
        queue: asyncio.Queue,
        heartbeat_seconds: float,
    ) -> None:
        self._bus = bus
        self._investigation_id = investigation_id
        self._queue = queue
        self._heartbeat = heartbeat_seconds
        self._closed = False
        self.dropped = 0

    @property
    def investigation_id(self) -> str:
        """The investigation this subscription follows."""
        return self._investigation_id

    def _push(self, event: dict[str, Any]) -> None:
        """Queue an event, dropping the oldest one when the queue is full."""
        if self._closed:
            return
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:  # pragma: no cover - defensive
                pass
            self.dropped += 1
            self._queue.put_nowait(event)

    def close(self) -> None:
        """Stop the stream and detach from the bus."""
        if self._closed:
            return
        self._closed = True
        self._bus._detach(self)
        try:
            self._queue.put_nowait(_CLOSE)
        except asyncio.QueueFull:  # pragma: no cover - defensive
            pass

    async def stream(self) -> AsyncIterator[dict[str, Any]]:
        """Yield events, with a heartbeat whenever the run is quiet."""
        try:
            while True:
                try:
                    event = await asyncio.wait_for(self._queue.get(), timeout=self._heartbeat)
                except asyncio.TimeoutError:
                    yield {"event": "heartbeat", "data": {"investigation_id": self._investigation_id}}
                    continue
                if isinstance(event, _Close):
                    return
                yield event
        finally:
            self.close()


class EventBus:
    """Fan-out of investigation events to bounded subscriber queues."""

    def __init__(
        self,
        *,
        queue_size: int = 64,
        heartbeat_seconds: float = 15.0,
        max_subscribers: int = 8,
    ) -> None:
        if queue_size < 1:
            raise ValueError("queue_size must be at least 1")
        self._queue_size = queue_size
        self._heartbeat = heartbeat_seconds
        self._max_subscribers = max_subscribers
        self._subscribers: dict[str, set[Subscription]] = {}
        self._published = 0
        self._dropped = 0

    def subscribe(self, investigation_id: str, *, initial: dict[str, Any]) -> Subscription:
        """Attach a subscriber and deliver the current state as its first event."""
        existing = self._subscribers.setdefault(investigation_id, set())
        if len(existing) >= self._max_subscribers:
            raise SubscriberLimitReached(
                f"{investigation_id} already has {self._max_subscribers} subscribers"
            )
        queue: asyncio.Queue = asyncio.Queue(maxsize=self._queue_size)
        subscription = Subscription(
            bus=self,
            investigation_id=investigation_id,
            queue=queue,
            heartbeat_seconds=self._heartbeat,
        )
        existing.add(subscription)
        subscription._push({"event": "snapshot", "data": initial})
        return subscription

    def publish(self, investigation_id: str, event: dict[str, Any]) -> None:
        """Send an event to every subscriber of one investigation."""
        self._published += 1
        for subscription in list(self._subscribers.get(investigation_id, ())):
            subscription._push(event)
            self._dropped += subscription.dropped - getattr(subscription, "_counted", 0)
            subscription._counted = subscription.dropped  # type: ignore[attr-defined]

    def close(self, investigation_id: str) -> None:
        """End every subscription for one investigation."""
        for subscription in list(self._subscribers.get(investigation_id, ())):
            subscription.close()

    def _detach(self, subscription: Subscription) -> None:
        subscribers = self._subscribers.get(subscription.investigation_id)
        if not subscribers:
            return
        subscribers.discard(subscription)
        if not subscribers:
            self._subscribers.pop(subscription.investigation_id, None)

    def stats(self) -> dict[str, object]:
        """Counters for the report and the health of the bus."""
        return {
            "investigations": len(self._subscribers),
            "subscribers": sum(len(items) for items in self._subscribers.values()),
            "max_subscribers": self._max_subscribers,
            "queue_size": self._queue_size,
            "published": self._published,
            "dropped": self._dropped,
        }
