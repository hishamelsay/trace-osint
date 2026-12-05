"""Progress that reflects what actually happened.

Every counter is incremented from a real task outcome: a task that has not
finished is not counted as complete, and a transport failure is counted as
failed rather than successful. The tracker holds no database session and no
lock; it lives inside one event loop, is mutated only by the scheduler, and is
read by the progress endpoint and the event bus.
"""

from __future__ import annotations

from app.engine.models import ProgressSnapshot, TaskOutcome, utcnow


class ProgressTracker:
    """Mutable counters behind one :class:`ProgressSnapshot`."""

    def __init__(self, *, investigation_id: str, total_tasks: int) -> None:
        self._snapshot = ProgressSnapshot(
            investigation_id=investigation_id,
            status="pending",
            total_tasks=total_tasks,
            started_at=utcnow(),
        )

    def started(self, source: str) -> ProgressSnapshot:
        """Record that a task against ``source`` is now running."""
        self._snapshot.status = "running"
        self._snapshot.current_source = source
        self._snapshot.last_update = utcnow()
        return self.snapshot()

    def finished(self, outcome: TaskOutcome) -> ProgressSnapshot:
        """Record one finished task and return the updated snapshot."""
        self._snapshot.completed_tasks += 1
        if outcome.status.value == "cancelled":
            self._snapshot.cancelled_tasks += 1
        elif outcome.succeeded:
            self._snapshot.successful_tasks += 1
        else:
            self._snapshot.failed_tasks += 1
        self._snapshot.current_source = outcome.task.source.name
        self._snapshot.last_update = utcnow()
        return self.snapshot()

    def cancelled_remaining(self) -> ProgressSnapshot:
        """Count every task that never ran, when a run is cancelled."""
        remaining = self._snapshot.total_tasks - self._snapshot.completed_tasks
        if remaining > 0:
            self._snapshot.cancelled_tasks += remaining
            self._snapshot.completed_tasks += remaining
        self._snapshot.last_update = utcnow()
        return self.snapshot()

    def finish(self, status: str) -> ProgressSnapshot:
        """Set the terminal status of the run."""
        self._snapshot.status = status
        self._snapshot.current_source = None
        self._snapshot.last_update = utcnow()
        return self.snapshot()

    def snapshot(self) -> ProgressSnapshot:
        """A copy of the current numbers."""
        return ProgressSnapshot(
            investigation_id=self._snapshot.investigation_id,
            status=self._snapshot.status,
            total_tasks=self._snapshot.total_tasks,
            completed_tasks=self._snapshot.completed_tasks,
            successful_tasks=self._snapshot.successful_tasks,
            failed_tasks=self._snapshot.failed_tasks,
            cancelled_tasks=self._snapshot.cancelled_tasks,
            interrupted_tasks=self._snapshot.interrupted_tasks,
            current_source=self._snapshot.current_source,
            started_at=self._snapshot.started_at,
            last_update=self._snapshot.last_update,
        )
