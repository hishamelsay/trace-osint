"""Queries for investigations and their targets.

Every method that returns an ORM object eager-loads the relationships the
caller will touch. Because the models declare ``lazy="raise"``, a missing
option fails loudly in the repository instead of raising ``MissingGreenlet``
somewhere in the API layer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.states import FindingState, InvestigationStatus, TargetKind, VerificationStatus
from app.db.base import utcnow
from app.db.models import (
    UNATTRIBUTED_OPERATOR,
    EngineTask,
    Finding,
    FindingChange,
    FindingObservation,
    Investigation,
    Target,
)


@dataclass(frozen=True, slots=True)
class DeletionSummary:
    """What a deletion removed, and what it deliberately left behind."""

    investigation_id: str
    findings_deleted: int
    targets_deleted: int
    engine_tasks_deleted: int
    observations_removed: int
    observations_kept: int
    change_rows_scrubbed: int
    change_rows_deleted: int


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
        operator: str | None = None,
        consent_declared: bool | None = None,
    ) -> Investigation:
        """Persist a new investigation with its targets and return it fully loaded.

        ``selected_sources`` is the validated list of source names the caller
        asked for. ``None`` keeps the historical meaning: every source the
        engine can contact.
        """
        investigation = Investigation(
            label=label,
            operator=operator or UNATTRIBUTED_OPERATOR,
            status=InvestigationStatus.PENDING.value,
            selected_sources=list(selected_sources) if selected_sources is not None else None,
            consent_declared=consent_declared,
            consent_declared_at=utcnow() if consent_declared else None,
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
                selectinload(Investigation.findings).selectinload(Finding.observation),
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
                selectinload(Investigation.findings).selectinload(Finding.observation),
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

    async def count_by_status(self) -> dict[str, int]:
        """How many runs this instance holds, per lifecycle status."""
        rows = await self._session.execute(
            select(Investigation.status, func.count()).group_by(Investigation.status)
        )
        return {str(status): int(count) for status, count in rows.all()}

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

    async def delete(self, investigation_id: str) -> DeletionSummary:
        """Delete an investigation and everything derived from it.

        Derived rows go with it: its targets, its findings and its engine tasks.
        A canonical observation is *shared*, so it is removed only when no other
        investigation still reports it; otherwise it stays, because deleting one
        run must not rewrite what another run recorded. The audit log is not
        touched here - the caller redacts it and appends the tombstone in the
        same transaction.
        """
        # Read the rows rather than the relationship: the caller may have added a
        # finding earlier in this session, and a collection loaded before that
        # would under-report what has to go.
        investigation = await self._session.get(Investigation, investigation_id)
        if investigation is None:
            raise LookupError(investigation_id)

        observation_rows = await self._session.execute(
            select(Finding.observation_id).where(
                Finding.investigation_id == investigation_id,
                Finding.observation_id.is_not(None),
            )
        )
        observation_ids = {row[0] for row in observation_rows}
        targets_deleted = int(
            await self._session.scalar(
                select(func.count())
                .select_from(Target)
                .where(Target.investigation_id == investigation_id)
            )
            or 0
        )

        # What the deleted run saw must not survive in a change row that belongs
        # to a run which still exists. Two kinds of row carry it:
        #   * a surviving row whose ``previous_*`` side came from this run - the
        #     earlier answer, its URL and its timestamp are cleared;
        #   * this run's own change row - the whole row is this run's record of a
        #     change, so it goes with the run.
        scrubbed = await self._session.execute(
            update(FindingChange)
            .where(
                FindingChange.previous_investigation_id == investigation_id,
                FindingChange.previous_redacted_at.is_(None),
            )
            .values(
                previous_state=FindingState.UNKNOWN.value,
                previous_verification_status=VerificationStatus.INCONCLUSIVE.value,
                previous_confidence=None,
                previous_evidence_summary=None,
                previous_public_url=None,
                previous_observed_at=None,
                previous_investigation_id=None,
                previous_redacted_at=utcnow(),
            )
        )
        change_rows_deleted = int(
            (
                await self._session.execute(
                    delete(FindingChange).where(FindingChange.investigation_id == investigation_id)
                )
            ).rowcount
            or 0
        )
        await self._session.execute(
            update(FindingObservation)
            .where(FindingObservation.last_investigation_id == investigation_id)
            .values(last_investigation_id=None)
        )

        tasks = await self._session.execute(
            delete(EngineTask).where(EngineTask.investigation_id == investigation_id)
        )
        findings = await self._session.execute(
            delete(Finding).where(Finding.investigation_id == investigation_id)
        )
        await self._session.execute(
            delete(Target).where(Target.investigation_id == investigation_id)
        )
        await self._session.execute(
            delete(Investigation).where(Investigation.id == investigation_id)
        )
        await self._session.flush()

        removed = 0
        kept = 0
        for observation_id in sorted(observation_ids):
            still_reported = int(
                await self._session.scalar(
                    select(func.count())
                    .select_from(Finding)
                    .where(Finding.observation_id == observation_id)
                )
                or 0
            )
            if still_reported:
                # The observation stays, so every field of it must describe what the
                # runs that are left actually saw. The deleted run may have been the
                # last writer, and its answer is not evidence any more: the canonical
                # answer becomes the most recent surviving finding, which is the same
                # rule a re-probe uses.
                latest = (
                    await self._session.execute(
                        select(Finding)
                        .where(Finding.observation_id == observation_id)
                        .order_by(Finding.collected_at.desc(), Finding.id.desc())
                        .limit(1)
                    )
                ).scalar_one()
                counts = (
                    await self._session.execute(
                        select(func.count(), func.min(Finding.collected_at)).where(
                            Finding.observation_id == observation_id
                        )
                    )
                ).one()
                count, earliest = int(counts[0] or 0), counts[1]
                await self._session.execute(
                    update(FindingObservation)
                    .where(FindingObservation.id == observation_id)
                    .values(
                        state=latest.state,
                        verification_status=latest.verification_status,
                        confidence=latest.confidence,
                        evidence_summary=latest.evidence_summary,
                        public_url=latest.public_url,
                        observation_count=max(count, 1),
                        first_observed_at=earliest or utcnow(),
                        last_observed_at=latest.collected_at,
                        last_investigation_id=latest.investigation_id,
                    )
                )
                kept += 1
                continue
            await self._session.execute(
                delete(FindingObservation).where(FindingObservation.id == observation_id)
            )
            removed += 1
        await self._session.flush()
        return DeletionSummary(
            investigation_id=investigation_id,
            findings_deleted=int(findings.rowcount or 0),
            targets_deleted=targets_deleted,
            engine_tasks_deleted=int(tasks.rowcount or 0),
            observations_removed=removed,
            observations_kept=kept,
            change_rows_scrubbed=int(scrubbed.rowcount or 0),
            change_rows_deleted=change_rows_deleted,
        )
