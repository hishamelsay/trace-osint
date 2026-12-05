"""Repository behaviour: eager loading, evidence rules and cascade deletes."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, InvalidRequestError

from app.core.states import FindingState, TargetKind, VerificationStatus
from app.db.models import Finding, Investigation, Target
from app.db.repositories import FindingRepository, InvestigationRepository, SourceRepository, TargetSpec

pytestmark = pytest.mark.integration


async def test_repository_returns_fully_loaded_aggregate(session) -> None:  # type: ignore[no-untyped-def]
    repository = InvestigationRepository(session)
    investigation = await repository.create(
        [TargetSpec(TargetKind.USERNAME, "torvalds"), TargetSpec(TargetKind.EMAIL, "person@example.com")],
        label="eager-loading",
    )

    # These attribute reads would raise MissingGreenlet if the relationship
    # had been left lazily loaded.
    assert len(investigation.targets) == 2
    assert investigation.findings == []
    loaded = await repository.get(investigation.id)
    assert loaded is not None and len(loaded.targets) == 2


async def test_lazy_access_raises_instead_of_missing_greenlet(session) -> None:  # type: ignore[no-untyped-def]
    repository = InvestigationRepository(session)
    investigation = await repository.create([TargetSpec(TargetKind.USERNAME, "torvalds")])

    # Load through a plain session.get, which applies no loader options, then
    # drop the relationship so the lazy strategy has to answer.
    fresh = await session.get(Investigation, investigation.id)

    assert fresh is not None
    session.expire(fresh, ["targets"])
    with pytest.raises(InvalidRequestError, match="lazy='raise'"):
        _ = fresh.targets


async def test_findings_require_evidence_and_bounded_confidence(session) -> None:  # type: ignore[no-untyped-def]
    investigations = InvestigationRepository(session)
    sources = SourceRepository(session)
    findings = FindingRepository(session)

    investigation = await investigations.create([TargetSpec(TargetKind.USERNAME, "torvalds")])
    target = investigation.targets[0]
    source = await sources.get_or_create("GitHub", category="developer", base_url="https://github.com")

    with pytest.raises(ValueError):
        await findings.add(
            investigation_id=investigation.id,
            target_id=target.id,
            source=source,
            state=FindingState.FOUND,
            evidence_summary="   ",
        )
    with pytest.raises(ValueError):
        await findings.add(
            investigation_id=investigation.id,
            target_id=target.id,
            source=source,
            state=FindingState.UNKNOWN,
            confidence=1.5,
        )

    stored = await findings.add(
        investigation_id=investigation.id,
        target_id=target.id,
        source=source,
        state=FindingState.UNKNOWN,
        verification_status=VerificationStatus.INCONCLUSIVE,
        evidence_summary="Login wall returned for both existing and missing handles.",
        confidence=0.2,
        public_url="https://github.com/torvalds",
    )
    assert stored.id is not None

    counts = await findings.count_by_state(investigation.id)
    assert counts == {"UNKNOWN": 1}

    loaded = await findings.list_for_investigation(investigation.id)
    assert loaded[0].source.name == "GitHub"


async def test_duplicate_finding_is_rejected_by_the_database(session) -> None:  # type: ignore[no-untyped-def]
    investigations = InvestigationRepository(session)
    sources = SourceRepository(session)
    findings = FindingRepository(session)

    investigation = await investigations.create([TargetSpec(TargetKind.USERNAME, "torvalds")])
    target = investigation.targets[0]
    source = await sources.get_or_create("GitHub")

    await findings.add(
        investigation_id=investigation.id,
        target_id=target.id,
        source=source,
        state=FindingState.NOT_FOUND,
        evidence_summary="404 with a not-found marker.",
    )
    with pytest.raises(IntegrityError):
        await findings.add(
            investigation_id=investigation.id,
            target_id=target.id,
            source=source,
            state=FindingState.NOT_FOUND,
            evidence_summary="404 with a not-found marker.",
        )
    await session.rollback()


async def test_deleting_an_investigation_cascades_to_targets_and_findings(session) -> None:  # type: ignore[no-untyped-def]
    investigations = InvestigationRepository(session)
    sources = SourceRepository(session)
    findings = FindingRepository(session)

    investigation = await investigations.create([TargetSpec(TargetKind.USERNAME, "torvalds")])
    source = await sources.get_or_create("GitHub")
    await findings.add(
        investigation_id=investigation.id,
        target_id=investigation.targets[0].id,
        source=source,
        state=FindingState.UNKNOWN,
        evidence_summary="Ambiguous response.",
    )

    loaded = await investigations.get(investigation.id)
    assert loaded is not None
    await session.delete(loaded)
    await session.flush()

    assert await session.scalar(select(func.count()).select_from(Target)) == 0
    assert await session.scalar(select(func.count()).select_from(Finding)) == 0
