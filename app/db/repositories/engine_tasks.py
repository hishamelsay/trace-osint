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
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.db.models import EngineTask
from app.engine.models import TaskStatus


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
