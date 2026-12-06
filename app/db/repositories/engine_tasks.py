"""Persistence for engine task rows.

The engine writes here at two moments per task - start and finish - and reads
the rows back to answer progress questions about a run that is no longer in
memory. Each call takes the session it is given, so the caller decides the
transaction boundary; the worker uses one short transaction per write and never
holds one across a request.
"""

from __future__ import annotations

from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.core.states import InvestigationStatus
from app.db.models import EngineTask, Investigation, Source, Target
from app.engine.models import TaskStatus

#: The columns the unique constraint covers; a duplicate insert is ignored.
UNIQUE_COLUMNS = ("investigation_id", "target_id", "source_id")


class EngineTaskRepository:
    """Create, update and read engine task rows."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_or_create(
        self, *, investigation_id: str, target_id: int, source_id: int
    ) -> EngineTask:
        """Return the task row for this pair, creating it as ``pending``."""
        existing = await self._session.scalar(
            select(EngineTask).where(
                EngineTask.investigation_id == investigation_id,
                EngineTask.target_id == target_id,
                EngineTask.source_id == source_id,
            )
        )
        if existing is not None:
            return existing
        row = EngineTask(
            investigation_id=investigation_id,
            target_id=target_id,
            source_id=source_id,
            status=TaskStatus.PENDING.value,
        )
        self._session.add(row)
        await self._session.flush()
        return row

    async def mark_running(self, row: EngineTask) -> EngineTask:
        """Record that the task started."""
        row.status = TaskStatus.RUNNING.value
        row.started_at = utcnow()
        row.error = None
        await self._session.flush()
        return row

    async def mark_finished(
        self,
        row: EngineTask,
        *,
        status: TaskStatus,
        finding_state: str | None,
        attempts: int,
        http_status: int | None,
        error: str | None,
    ) -> EngineTask:
        """Record how the task ended."""
        row.status = status.value
        row.finding_state = getattr(finding_state, "value", finding_state)
        row.attempts = attempts
        row.http_status = http_status
        row.error = error
        row.finished_at = utcnow()
        await self._session.flush()
        return row

    async def cancel_unfinished(self, investigation_id: str) -> int:
        """Mark every task that never reached a terminal state as cancelled."""
        result = await self._session.scalars(
            select(EngineTask).where(
                EngineTask.investigation_id == investigation_id,
                EngineTask.status.in_(
                    [TaskStatus.PENDING.value, TaskStatus.RUNNING.value]
                ),
            )
        )
        rows = result.all()
        for row in rows:
            row.status = TaskStatus.CANCELLED.value
            row.finished_at = utcnow()
        await self._session.flush()
        return len(rows)

    async def never_started_counts(self) -> dict[str, int]:
        """Per investigation, the pairs whose row was written and never started.

        A row with no ``started_at`` is a pair the plan queued and nothing was ever
        sent for: not an absence and not a failure, a question that was never put. Two
        conditions keep this to the pairs a reader can find on the run's own page: the
        row ended cancelled or interrupted, and its run stopped - cancelled or failed.
        A run still in flight is not skipped while it works, and a completed run's
        leftovers are not counted here, because its page does not show them as
        cancelled and a page that disagrees with the run it counts is worse than no
        number at all.
        """
        rows = await self._session.execute(
            select(EngineTask.investigation_id, func.count())
            .where(
                EngineTask.status.in_(
                    [TaskStatus.CANCELLED.value, TaskStatus.INTERRUPTED.value]
                ),
                EngineTask.started_at.is_(None),
                EngineTask.investigation_id.in_(
                    select(Investigation.id).where(
                        Investigation.status.in_(
                            [InvestigationStatus.CANCELLED.value, InvestigationStatus.FAILED.value]
                        )
                    )
                ),
            )
            .group_by(EngineTask.investigation_id)
        )
        return {str(investigation_id): int(count) for investigation_id, count in rows.all()}

    async def count_by_status(self, investigation_id: str) -> dict[str, int]:
        """Count the investigation's task rows per status."""
        rows = await self._session.execute(
            select(EngineTask.status, func.count())
            .where(EngineTask.investigation_id == investigation_id)
            .group_by(EngineTask.status)
        )
        return {status: int(count) for status, count in rows.all()}

    async def list_for_investigation(self, investigation_id: str) -> Sequence[EngineTask]:
        """Every task row of one investigation, oldest first."""
        result = await self._session.scalars(
            select(EngineTask)
            .where(EngineTask.investigation_id == investigation_id)
            .order_by(EngineTask.id)
        )
        return result.all()

    async def plan_rows(self, investigation_id: str) -> list[tuple[str, str, str, str]]:
        """(target kind, target value, source name, task status) for the planned pairs.

        The diff reads this to explain a pair one run has no finding for: a row
        here proves the check was planned, and its status says how it ended.
        """
        rows = await self._session.execute(
            select(Target.kind, Target.value, Source.name, EngineTask.status)
            .join(Target, Target.id == EngineTask.target_id)
            .join(Source, Source.id == EngineTask.source_id)
            .where(EngineTask.investigation_id == investigation_id)
            .order_by(EngineTask.id)
        )
        return [(kind, value, name, status) for kind, value, name, status in rows.all()]

    async def list_with_names(self, investigation_id: str) -> list[dict[str, object]]:
        """Every task row of one run, with the target and platform named.

        A page can then say which platform failed instead of only how many did:
        the counts in the progress snapshot are the right numbers for a summary and
        the wrong ones for a reader asking what happened.
        """
        rows = await self._session.execute(
            select(
                Target.kind,
                Target.value,
                Source.name,
                Source.category,
                EngineTask.status,
                EngineTask.http_status,
                EngineTask.error,
                EngineTask.finding_state,
                EngineTask.attempts,
            )
            .join(Target, Target.id == EngineTask.target_id)
            .join(Source, Source.id == EngineTask.source_id)
            .where(EngineTask.investigation_id == investigation_id)
            .order_by(EngineTask.id)
        )
        return [
            {
                "target": {"kind": kind, "value": value},
                "source": name,
                "category": category,
                "status": status,
                "http_status": http_status,
                "error": error,
                "finding_state": finding_state,
                "attempts": attempts,
            }
            for kind, value, name, category, status, http_status, error, finding_state, attempts
            in rows.all()
        ]

    async def insert_pending(
        self, investigation_id: str, rows: Sequence[dict[str, object]]
    ) -> int:
        """Insert pending task rows in one statement, ignoring duplicates.

        This is the batched preparation path: one multi-row insert per batch, no
        ORM object per row, and ``ON CONFLICT DO NOTHING`` against the unique
        constraint on (investigation, target, source), so preparing a plan that
        is already stored adds nothing and re-running is safe.

        Returns the number of rows actually created, counted around the insert
        rather than read from the driver's row count, which differs between
        dialects for an ``executemany``.
        """
        if not rows:
            return 0
        bind = self._session.get_bind()
        dialect = bind.dialect.name if bind is not None else "sqlite"
        if dialect == "sqlite":
            statement = sqlite_insert(EngineTask).on_conflict_do_nothing(
                index_elements=list(UNIQUE_COLUMNS)
            )
        elif dialect == "postgresql":
            statement = pg_insert(EngineTask).on_conflict_do_nothing(
                index_elements=list(UNIQUE_COLUMNS)
            )
        else:  # pragma: no cover - Settings only allows sqlite and postgresql
            for row in rows:
                await self.get_or_create(
                    investigation_id=investigation_id,
                    target_id=int(row["target_id"]),  # type: ignore[arg-type]
                    source_id=int(row["source_id"]),  # type: ignore[arg-type]
                )
            return len(rows)
        before = await self._count(investigation_id)
        await self._session.execute(statement, [dict(row) for row in rows])
        after = await self._count(investigation_id)
        return after - before

    async def _count(self, investigation_id: str) -> int:
        """How many task rows the investigation has right now."""
        return int(
            await self._session.scalar(
                select(func.count())
                .select_from(EngineTask)
                .where(EngineTask.investigation_id == investigation_id)
            )
            or 0
        )

    async def list_unfinished(self, investigation_id: str) -> Sequence[EngineTask]:
        """Task rows that never reached a terminal state."""
        result = await self._session.scalars(
            select(EngineTask)
            .where(
                EngineTask.investigation_id == investigation_id,
                EngineTask.status.in_([TaskStatus.PENDING.value, TaskStatus.RUNNING.value]),
            )
            .order_by(EngineTask.id)
        )
        return result.all()

    async def mark_interrupted(self, row: EngineTask, *, reason: str) -> EngineTask:
        """Close a row left unfinished by a process that stopped.

        Only the status, the reason and the finish time change. The attempts and
        the HTTP status recorded before the crash are kept, and no finding is
        touched, so a recovery never invents or discards evidence.
        """
        row.status = TaskStatus.INTERRUPTED.value
        row.error = reason
        row.finished_at = utcnow()
        await self._session.flush()
        return row

    async def interrupt_unfinished(self, investigation_id: str, *, reason: str) -> int:
        """Mark every unfinished row of one investigation as interrupted."""
        rows = await self.list_unfinished(investigation_id)
        for row in rows:
            await self.mark_interrupted(row, reason=reason)
        return len(rows)
