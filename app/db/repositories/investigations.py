"""Queries for investigations and their targets.

Every method that returns an ORM object eager-loads the relationships the
caller will touch. Because the models declare ``lazy="raise"``, a missing
option fails loudly in the repository instead of raising ``MissingGreenlet``
somewhere in the API layer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.states import InvestigationStatus, TargetKind
from app.db.base import utcnow
from app.db.models import Finding, Investigation, Target


@dataclass(frozen=True, slots=True)
class TargetSpec:
    """A validated identifier ready to be stored."""

    kind: TargetKind
    value: str


class InvestigationRepository:
    """Create, read and update investigations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        targets: Sequence[TargetSpec],
        label: str | None = None,
        selected_sources: Sequence[str] | None = None,
    ) -> Investigation:
        """Persist a new investigation with its targets and return it fully loaded.

        ``selected_sources`` is the validated list of source names the caller
        asked for. ``None`` keeps the historical meaning: every source the
        engine can contact.
        """
        investigation = Investigation(
            label=label,
            status=InvestigationStatus.PENDING.value,
            selected_sources=list(selected_sources) if selected_sources is not None else None,
            targets=[Target(kind=spec.kind.value, value=spec.value) for spec in targets],
        )
        self._session.add(investigation)
        await self._session.flush()
        await self._session.refresh(investigation, attribute_names=["targets", "findings"])
        return investigation

    async def get(self, investigation_id: str) -> Investigation | None:
        """Return one investigation with targets, findings and finding sources."""
        statement = (
            select(Investigation)
            .where(Investigation.id == investigation_id)
            .options(
                selectinload(Investigation.targets),
                selectinload(Investigation.findings).selectinload(Finding.source),
                selectinload(Investigation.findings).selectinload(Finding.target),
            )
        )
        return await self._session.scalar(statement)

    async def list(self, *, limit: int = 50, offset: int = 0) -> Sequence[Investigation]:
        """Return investigations newest first, with targets and findings loaded."""
        statement = (
            select(Investigation)
            .options(
                selectinload(Investigation.targets),
                selectinload(Investigation.findings).selectinload(Finding.source),
            )
            .order_by(Investigation.created_at.desc(), Investigation.id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.scalars(statement)
        return result.all()

    async def count(self) -> int:
        """Total number of stored investigations."""
        return int(await self._session.scalar(select(func.count()).select_from(Investigation)) or 0)

    async def list_by_status(self, status: InvestigationStatus) -> Sequence[Investigation]:
        """Investigations currently in one lifecycle state, oldest first.

        Used by startup recovery to find runs a previous process left marked as
        running. Targets are not loaded: recovery only needs the identifiers.
        """
        result = await self._session.scalars(
            select(Investigation)
            .where(Investigation.status == status.value)
            .order_by(Investigation.created_at, Investigation.id)
        )
        return result.all()

    async def set_status(self, investigation_id: str, status: InvestigationStatus) -> Investigation:
        """Move an investigation to a new lifecycle state."""
        investigation = await self.get(investigation_id)
        if investigation is None:
            raise LookupError(investigation_id)
        investigation.status = status.value
        if status is InvestigationStatus.RUNNING and investigation.started_at is None:
            investigation.started_at = utcnow()
        if investigation.is_terminal:
            investigation.completed_at = utcnow()
        await self._session.flush()
        return investigation
