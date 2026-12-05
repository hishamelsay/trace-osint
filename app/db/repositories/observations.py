"""The canonical observation of one (source, identifier) pair, and its history.

Two investigations that check the same handle are asking the same question, so
they must not end up with two different stored answers. This module owns the one
row that answers it, and the change log that keeps every earlier answer instead
of replacing it.

What counts as a change is a decision, and it is stated here rather than left to
each caller: the state, the verification status and the confidence. Evidence
*text* is not compared, because two runs of the same check legitimately phrase
the same observation slightly differently (a duration, an attempt count), and
treating that as a change would fill the history with noise. A confidence shift
alone *is* a change, because the stored result's explanation would otherwise
change under a reader without any record of why.
"""

from __future__ import annotations

from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.states import FindingState, VerificationStatus
from app.db.base import utcnow
from app.db.models import FindingChange, FindingObservation, Source


class ObservationRepository:
    """Record and read the canonical observation for a source and identifier."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(
        self, *, source_id: int, target_kind: str, target_value: str
    ) -> FindingObservation | None:
        """Return the stored observation for one pair, if it has been checked."""
        return await self._session.scalar(
            select(FindingObservation).where(
                FindingObservation.source_id == source_id,
                FindingObservation.target_kind == target_kind,
                FindingObservation.target_value == target_value,
            )
        )

    async def get_by_id(self, observation_id: int) -> FindingObservation | None:
        """Return one observation by primary key."""
        return await self._session.get(FindingObservation, observation_id)

    async def record(
        self,
        *,
        source: Source,
        target_kind: str,
        target_value: str,
        state: FindingState,
        verification_status: VerificationStatus,
        confidence: float | None,
        evidence_summary: str | None,
        public_url: str | None,
        investigation_id: str | None = None,
    ) -> tuple[FindingObservation, FindingChange | None, bool]:
        """Record one observation.

        Returns the canonical row, the change row when the new answer differs
        from the stored one (``None`` when it agrees), and whether this call
        created the row.
        """
        if confidence is not None and not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")

        existing = await self.get(
            source_id=source.id, target_kind=target_kind, target_value=target_value
        )
        if existing is None:
            observation = FindingObservation(
                source_id=source.id,
                target_kind=target_kind,
                target_value=target_value,
                state=state.value,
                verification_status=verification_status.value,
                confidence=confidence,
                evidence_summary=evidence_summary,
                public_url=public_url,
                first_observed_at=utcnow(),
                last_observed_at=utcnow(),
                observation_count=1,
                last_investigation_id=investigation_id,
            )
            self._session.add(observation)
            await self._session.flush()
            return observation, None, True

        change: FindingChange | None = None
        if self._differs(existing, state, verification_status, confidence):
            change = FindingChange(
                observation_id=existing.id,
                investigation_id=investigation_id,
                previous_state=existing.state,
                previous_verification_status=existing.verification_status,
                previous_confidence=existing.confidence,
                previous_evidence_summary=existing.evidence_summary,
                previous_public_url=existing.public_url,
                previous_observed_at=existing.last_observed_at,
                previous_investigation_id=existing.last_investigation_id,
                new_state=state.value,
                new_verification_status=verification_status.value,
                new_confidence=confidence,
                new_evidence_summary=evidence_summary,
                new_public_url=public_url,
                detected_at=utcnow(),
            )
            self._session.add(change)

        existing.state = state.value
        existing.verification_status = verification_status.value
        existing.confidence = confidence
        existing.evidence_summary = evidence_summary
        existing.public_url = public_url
        existing.last_observed_at = utcnow()
        existing.observation_count = (existing.observation_count or 1) + 1
        existing.last_investigation_id = investigation_id
        await self._session.flush()
        return existing, change, False

    async def list_for_target(
        self, *, target_kind: str, target_value: str
    ) -> Sequence[FindingObservation]:
        """Every stored observation of one identifier, across sources.

        This is the way into the history without already holding a finding: a
        reader asks what the sources have said about a handle, not which run
        happened to see it first.
        """
        result = await self._session.scalars(
            select(FindingObservation)
            .where(
                FindingObservation.target_kind == target_kind,
                FindingObservation.target_value == target_value,
            )
            .order_by(FindingObservation.source_id)
        )
        return result.all()

    async def change_counts(self, observation_ids: Sequence[int]) -> dict[int, int]:
        """How many change rows each observation has, in one query."""
        if not observation_ids:
            return {}
        result = await self._session.execute(
            select(FindingChange.observation_id, func.count(FindingChange.id))
            .where(FindingChange.observation_id.in_(list(observation_ids)))
            .group_by(FindingChange.observation_id)
        )
        return {observation_id: count for observation_id, count in result.all()}

    async def changes_for(self, observation_id: int) -> Sequence[FindingChange]:
        """Every recorded change of one observation, oldest first."""
        result = await self._session.scalars(
            select(FindingChange)
            .where(FindingChange.observation_id == observation_id)
            .order_by(FindingChange.detected_at, FindingChange.id)
        )
        return result.all()

    @staticmethod
    def _differs(
        existing: FindingObservation,
        state: FindingState,
        verification_status: VerificationStatus,
        confidence: float | None,
    ) -> bool:
        """Whether a new answer differs from the stored one in a recorded way."""
        if existing.state != state.value:
            return True
        if existing.verification_status != verification_status.value:
            return True
        if existing.confidence is None and confidence is None:
            return False
        if existing.confidence is None or confidence is None:
            return True
        return abs(existing.confidence - confidence) > 1e-9
