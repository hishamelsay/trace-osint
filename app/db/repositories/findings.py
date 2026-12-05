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
from app.db.models import Finding, Source, Target


class SourceRepository:
    """Look up or register the public sources a finding refers to."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_name(self, name: str) -> Source | None:
        """Return a source by its unique name."""
        return await self._session.scalar(select(Source).where(Source.name == name))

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
        finding = Finding(
            investigation_id=investigation_id,
            target_id=target_id,
            source_id=source.id,
            state=state.value,
            verification_status=verification_status.value,
            evidence_summary=evidence_summary,
            confidence=confidence,
            public_url=public_url,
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
        existing = await self._session.scalar(
            select(Finding).where(
                Finding.target_id == target_id, Finding.source_id == source.id
            )
        )
        if existing is None:
            return await self.add(
                investigation_id=investigation_id,
                target_id=target_id,
                source=source,
                state=state,
                verification_status=verification_status,
                evidence_summary=evidence_summary,
                confidence=confidence,
                public_url=public_url,
            )
        if confidence is not None and not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")
        if is_definitive_finding(state) and not (evidence_summary or "").strip():
            raise ValueError(f"a {state.value} finding requires an evidence summary")
        existing.state = state.value
        existing.verification_status = verification_status.value
        existing.evidence_summary = evidence_summary
        existing.confidence = confidence
        existing.public_url = public_url
        existing.collected_at = utcnow()
        await self._session.flush()
        return existing

    async def list_for_investigation(self, investigation_id: str) -> Sequence[Finding]:
        """Findings of one investigation with their source and target loaded."""
        statement = (
            select(Finding)
            .where(Finding.investigation_id == investigation_id)
            .options(selectinload(Finding.source), selectinload(Finding.target))
            .order_by(Finding.id)
        )
        result = await self._session.scalars(statement)
        return result.all()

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
