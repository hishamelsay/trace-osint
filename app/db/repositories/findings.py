"""Queries for sources and findings.

The rules encoded here are the ones that keep the data honest:

* a definitive finding (``FOUND`` / ``NOT_FOUND``) must carry evidence text,
* confidence, when present, must be a fraction between 0 and 1,
* an infrastructure failure may be stored, but never as a negative result.
"""

from __future__ import annotations

from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.states import FindingState, VerificationStatus, is_definitive_finding
from app.db.base import utcnow
from app.db.models import Finding, FindingChange, FindingObservation, Source, Target
from app.db.repositories.observations import ObservationRepository


class SourceRepository:
    """Look up or register the public sources a finding refers to."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_name(self, name: str) -> Source | None:
        """Return a source by its unique name."""
        return await self._session.scalar(select(Source).where(Source.name == name))

    async def get_by_id(self, source_id: int) -> Source | None:
        """Return a source by primary key."""
        return await self._session.get(Source, source_id)

    async def get_or_create(
        self,
        name: str,
        *,
        category: str = "other",
        base_url: str | None = None,
        notes: str | None = None,
    ) -> Source:
        """Return the named source, creating it the first time it is used."""
        existing = await self.get_by_name(name)
        if existing is not None:
            return existing
        source = Source(name=name, category=category, base_url=base_url, notes=notes)
        try:
            # Two workers can reach this line at once. The savepoint keeps a
            # duplicate-key failure from poisoning the caller's transaction, and
            # the loser of the race simply reads the winner's row.
            async with self._session.begin_nested():
                self._session.add(source)
                await self._session.flush()
        except IntegrityError:
            existing = await self.get_by_name(name)
            if existing is None:  # pragma: no cover - defensive
                raise
            return existing
        return source

    async def list(self) -> Sequence[Source]:
        """All registered sources."""
        result = await self._session.scalars(select(Source).order_by(Source.name))
        return result.all()


class FindingRepository:
    """Record and read findings."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        *,
        investigation_id: str,
        target_id: int,
        source: Source,
        state: FindingState,
        verification_status: VerificationStatus = VerificationStatus.INCONCLUSIVE,
        evidence_summary: str | None = None,
        confidence: float | None = None,
        public_url: str | None = None,
    ) -> Finding:
        """Persist one finding, enforcing the evidence rules above."""
        if confidence is not None and not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")
        if is_definitive_finding(state) and not (evidence_summary or "").strip():
            raise ValueError(f"a {state.value} finding requires an evidence summary")
        observation = await self._record_observation(
            investigation_id=investigation_id,
            target_id=target_id,
            source=source,
            state=state,
            verification_status=verification_status,
            confidence=confidence,
            evidence_summary=evidence_summary,
            public_url=public_url,
        )
        finding = Finding(
            investigation_id=investigation_id,
            target_id=target_id,
            source_id=source.id,
            state=state.value,
            verification_status=verification_status.value,
            evidence_summary=evidence_summary,
            confidence=confidence,
            public_url=public_url,
            observation_id=observation.id if observation is not None else None,
        )
        self._session.add(finding)
        await self._session.flush()
        return finding

    async def upsert(
        self,
        *,
        investigation_id: str,
        target_id: int,
        source: Source,
        state: FindingState,
        verification_status: VerificationStatus = VerificationStatus.INCONCLUSIVE,
        evidence_summary: str | None = None,
        confidence: float | None = None,
        public_url: str | None = None,
    ) -> Finding:
        """Record a finding, replacing an earlier row for the same target and source.

        A second run of the same investigation must not fail on the unique
        constraint and must not duplicate evidence, so the existing row is
        updated in place with the newest observation.
        """
        finding, _observation, _change, _created = await self.upsert_with_observation(
            investigation_id=investigation_id,
            target_id=target_id,
            source=source,
            state=state,
            verification_status=verification_status,
            evidence_summary=evidence_summary,
            confidence=confidence,
            public_url=public_url,
        )
        return finding

    async def upsert_with_observation(
        self,
        *,
        investigation_id: str,
        target_id: int,
        source: Source,
        state: FindingState,
        verification_status: VerificationStatus = VerificationStatus.INCONCLUSIVE,
        evidence_summary: str | None = None,
        confidence: float | None = None,
        public_url: str | None = None,
    ) -> tuple[Finding, FindingObservation | None, FindingChange | None, bool]:
        """Record a finding and the canonical observation behind it.

        Returns the finding, the observation it now reports, the change record
        when this answer differs from the stored one (``None`` when it agrees),
        and whether the observation was created by this call.
        """
        if confidence is not None and not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")
        if is_definitive_finding(state) and not (evidence_summary or "").strip():
            raise ValueError(f"a {state.value} finding requires an evidence summary")
        observation, change, created = await self._record_observation_with_history(
            investigation_id=investigation_id,
            target_id=target_id,
            source=source,
            state=state,
            verification_status=verification_status,
            confidence=confidence,
            evidence_summary=evidence_summary,
            public_url=public_url,
        )
        existing = await self._session.scalar(
            select(Finding).where(
                Finding.target_id == target_id, Finding.source_id == source.id
            )
        )
        if existing is None:
            finding = Finding(
                investigation_id=investigation_id,
                target_id=target_id,
                source_id=source.id,
                state=state.value,
                verification_status=verification_status.value,
                evidence_summary=evidence_summary,
                confidence=confidence,
                public_url=public_url,
                observation_id=observation.id if observation is not None else None,
            )
            self._session.add(finding)
            await self._session.flush()
            return finding, observation, change, created
        existing.state = state.value
        existing.verification_status = verification_status.value
        existing.evidence_summary = evidence_summary
        existing.confidence = confidence
        existing.public_url = public_url
        existing.collected_at = utcnow()
        if observation is not None:
            existing.observation_id = observation.id
        await self._session.flush()
        return existing, observation, change, created

    async def _record_observation(
        self,
        *,
        investigation_id: str,
        target_id: int,
        source: Source,
        state: FindingState,
        verification_status: VerificationStatus,
        confidence: float | None,
        evidence_summary: str | None,
        public_url: str | None,
    ) -> FindingObservation | None:
        """Record the canonical observation behind a finding, when the target is known."""
        observation, _change, _created = await self._record_observation_with_history(
            investigation_id=investigation_id,
            target_id=target_id,
            source=source,
            state=state,
            verification_status=verification_status,
            confidence=confidence,
            evidence_summary=evidence_summary,
            public_url=public_url,
        )
        return observation

    async def _record_observation_with_history(
        self,
        *,
        investigation_id: str,
        target_id: int,
        source: Source,
        state: FindingState,
        verification_status: VerificationStatus,
        confidence: float | None,
        evidence_summary: str | None,
        public_url: str | None,
    ) -> tuple[FindingObservation | None, FindingChange | None, bool]:
        """Write the canonical observation for the finding's (source, target) pair."""
        target = await self._session.get(Target, target_id)
        if target is None:
            raise LookupError(f"no target with id {target_id}")
        return await ObservationRepository(self._session).record(
            source=source,
            target_kind=target.kind,
            target_value=target.value,
            state=state,
            verification_status=verification_status,
            confidence=confidence,
            evidence_summary=evidence_summary,
            public_url=public_url,
            investigation_id=investigation_id,
        )

    async def list_for_investigation(self, investigation_id: str) -> Sequence[Finding]:
        """Findings of one investigation with their source and target loaded."""
        statement = (
            select(Finding)
            .where(Finding.investigation_id == investigation_id)
            .options(
                selectinload(Finding.source),
                selectinload(Finding.target),
                selectinload(Finding.observation),
            )
            .order_by(Finding.id)
        )
        result = await self._session.scalars(statement)
        return result.all()

    async def snapshot_for_investigation(
        self, investigation_id: str
    ) -> dict[tuple[str, str, int], dict[str, object]]:
        """Every finding of one run, keyed by (target kind, target value, source id).

        This is the shape a diff needs: one row per (identifier, platform), with the
        fields that can be compared. The evidence text is left out on purpose - it
        carries durations and attempt counts, so comparing it would mark every row
        as changed.
        """
        statement = (
            select(
                Target.kind,
                Target.value,
                Source.id,
                Source.name,
                Finding.state,
                Finding.verification_status,
                Finding.confidence,
                Finding.public_url,
                Finding.collected_at,
                Finding.id,
            )
            .join(Target, Target.id == Finding.target_id)
            .join(Source, Source.id == Finding.source_id)
            .where(Finding.investigation_id == investigation_id)
        )
        rows = await self._session.execute(statement)
        snapshot: dict[tuple[str, str, int], dict[str, object]] = {}
        for (
            kind,
            value,
            source_id,
            source_name,
            state,
            verification_status,
            confidence,
            public_url,
            collected_at,
            finding_id,
        ) in rows.all():
            snapshot[(kind, value, source_id)] = {
                "kind": kind,
                "value": value,
                "source_id": source_id,
                "source_name": source_name,
                "state": state,
                "verification_status": verification_status,
                "confidence": confidence,
                "public_url": public_url,
                "collected_at": collected_at,
                "finding_id": finding_id,
            }
        return snapshot

    async def count_states(self) -> dict[str, int]:
        """How many findings this instance holds, per state, across every stored run."""
        rows = await self._session.execute(
            select(Finding.state, func.count()).group_by(Finding.state)
        )
        return {str(state): int(count) for state, count in rows.all()}

    async def confidence_counts(self) -> list[tuple[float | None, int]]:
        """The confidence value on each found result, counted by value, ascending."""
        rows = await self._session.execute(
            select(Finding.confidence, func.count())
            .where(Finding.state == FindingState.FOUND.value)
            .group_by(Finding.confidence)
            .order_by(Finding.confidence)
        )
        return [(confidence, int(count)) for confidence, count in rows.all()]

    async def count_by_state(self, investigation_id: str) -> dict[str, int]:
        """Count findings per state, for progress reporting in later phases."""
        statement = (
            select(Finding.state, func.count())
            .where(Finding.investigation_id == investigation_id)
            .group_by(Finding.state)
        )
        rows = await self._session.execute(statement)
        return {state: int(count) for state, count in rows.all()}

    async def get_target(self, target_id: int) -> Target | None:
        """Return a target by primary key."""
        return await self._session.get(Target, target_id)
