"""Progress that reflects what actually happened.

Every counter is incremented from a real task outcome: a task that has not
finished is not counted as complete, and a transport failure is counted as
failed rather than successful. The tracker holds no database session and no
lock; it lives inside one event loop, is mutated only by the scheduler, and is
read by the progress endpoint and the event bus.
"""

from __future__ import annotations

from typing import Mapping

from app.engine.models import ProgressSnapshot, TaskOutcome, utcnow


class ProgressTracker:
    """Mutable counters behind one :class:`ProgressSnapshot`."""

    def __init__(
        self,
        *,
        investigation_id: str,
        total_tasks: int,
        skipped_pairs: int = 0,
        not_asked_targets: int = 0,
    ) -> None:
        self._snapshot = ProgressSnapshot(
            investigation_id=investigation_id,
            status="pending",
            total_tasks=total_tasks,
            skipped_pairs=skipped_pairs,
            not_asked_targets=not_asked_targets,
            started_at=utcnow(),
        )
        self._reconciled = True
        self._unreconciled_reason: str | None = None

    def started(self, source: str) -> ProgressSnapshot:
        """Record that a task against ``source`` is now running."""
        self._snapshot.status = "running"
        self._snapshot.current_source = source
        self._snapshot.last_update = utcnow()
        return self.snapshot()

    @property
    def reconciled(self) -> bool:
        """Whether the counters are known to match the persisted task rows.

        True while every counter came from a real outcome in this process. It
        turns False when a reconciliation read fails, because at that moment
        nobody has proved that memory and the rows agree, and it turns True again
        on the next successful :meth:`reconcile`.
        """
        return self._reconciled

    @property
    def unreconciled_reason(self) -> str | None:
        """Why the counters stopped being trustworthy, when they did."""
        return self._unreconciled_reason

    def mark_unreconciled(self, *, reason: str) -> None:
        """Record that a reconciliation attempt failed."""
        self._reconciled = False
        self._unreconciled_reason = reason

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

    def reconcile(self, counts: Mapping[str, int]) -> ProgressSnapshot:
        """Set every counter from the persisted task rows.

        A run that is stopped can be interrupted between persisting a task row
        and recording its outcome here, so at that moment the in-memory counters
        are not authoritative. The persisted rows are: this copies them in, so
        each task contributes to exactly one terminal state and the progress
        numbers equal the database. ``completed_tasks`` stays the terminal total
        (successful + failed + cancelled + interrupted), which is not the same
        thing as the database's ``completed`` status.
        """
        successful = int(counts.get("completed", 0))
        failed = int(counts.get("failed", 0))
        cancelled = int(counts.get("cancelled", 0))
        interrupted = int(counts.get("interrupted", 0))
        self._snapshot.successful_tasks = successful
        self._snapshot.failed_tasks = failed
        self._snapshot.cancelled_tasks = cancelled
        self._snapshot.interrupted_tasks = interrupted
        self._snapshot.completed_tasks = successful + failed + cancelled + interrupted
        self._snapshot.last_update = utcnow()
        self._reconciled = True
        self._unreconciled_reason = None
        return self.snapshot()

    def cancelled_remaining(self) -> ProgressSnapshot:
        """Count every task this tracker has not seen finish, as cancelled.

        Superseded by :meth:`reconcile` for the cancellation path: this can only
        guess which tasks never ran, and a task that persisted its row just
        before a stop would be counted here as cancelled while the database holds
        it as completed. It is kept for callers that hold no database counts.
        """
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
            skipped_pairs=self._snapshot.skipped_pairs,
            not_asked_targets=self._snapshot.not_asked_targets,
            current_source=self._snapshot.current_source,
            started_at=self._snapshot.started_at,
            last_update=self._snapshot.last_update,
        )
