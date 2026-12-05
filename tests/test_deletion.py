"""Deletion: one investigation and everything derived from it, with a tombstone."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.audit import record_deletion
from app.core.states import FindingState, TargetKind, VerificationStatus
from app.db.models import Finding, FindingObservation
from app.db.repositories import (
    AuditRepository,
    FindingRepository,
    InvestigationRepository,
    ObservationRepository,
    SourceRepository,
    TargetSpec,
)

pytestmark = pytest.mark.integration


async def _prepare(session, handle: str):  # type: ignore[no-untyped-def]
    """Create an investigation with one recorded finding, and return the pieces."""
    source = await SourceRepository(session).get_or_create("github", category="code_hosting")
    investigation = await InvestigationRepository(session).create(
        [TargetSpec(TargetKind.USERNAME, handle)]
    )
    target = investigation.targets[0]
    _finding, observation, _change, _created = await FindingRepository(
        session
    ).upsert_with_observation(
        investigation_id=investigation.id,
        target_id=target.id,
        source=source,
        state=FindingState.FOUND,
        verification_status=VerificationStatus.VERIFIED,
        evidence_summary="The platform returned its own record.",
        confidence=0.95,
    )
    assert observation is not None
    await AuditRepository(session).append(
        actor="tester",
        action="investigation.created",
        investigation_id=investigation.id,
        subject=f"username '{handle}'",
        summary=f"Created investigation for username '{handle}'.",
        detail={"targets": [{"kind": "username", "value": handle}]},
    )
    return investigation, observation


async def test_deleting_removes_the_investigation_and_its_derived_rows(session) -> None:  # type: ignore[no-untyped-def]
    """The investigation, its targets, its findings and its observation all go."""
    investigation, observation = await _prepare(session, "alice")
    investigations = InvestigationRepository(session)
    observations = ObservationRepository(session)

    summary = await investigations.delete(investigation.id)

    assert summary.findings_deleted == 1
    assert summary.targets_deleted == 1
    assert summary.observations_removed == 1
    assert summary.observations_kept == 0
    assert await investigations.get(investigation.id) is None
    assert await observations.get_by_id(observation.id) is None


async def test_deleting_redacts_the_audit_entries_and_appends_a_tombstone(session) -> None:  # type: ignore[no-untyped-def]
    """The log keeps that the actions happened and loses what they contained."""
    investigation, _observation = await _prepare(session, "alice")
    audit = AuditRepository(session)

    await InvestigationRepository(session).delete(investigation.id)
    await record_deletion(
        audit,
        investigation_id=investigation.id,
        findings_deleted=1,
        observations_removed=1,
        observations_kept=0,
        audit_entries_redacted=1,
    )
    redacted = await audit.redact_for_investigation(investigation.id)
    entries = await audit.list_for_investigation(investigation.id)

    assert redacted == 1
    # Two rows now: the tombstone, and the record that the investigation was deleted.
    # The deletion record is the one row of the investigation that keeps its counts,
    # because it is the last account of what the deletion removed.
    assert len(entries) == 2
    by_action = {stored.action: stored for stored in entries}
    entry = by_action["investigation.created"]
    assert entry.is_tombstone
    assert entry.subject is None
    assert entry.detail is None
    assert "alice" not in entry.summary
    assert entry.action == "investigation.created"
    deletion = by_action["investigation.deleted"]
    assert deletion.redacted_at is None
    assert deletion.detail is not None
    assert deletion.detail["findings_deleted"] == 1


async def test_a_shared_observation_survives_a_deletion(session) -> None:  # type: ignore[no-untyped-def]
    """Deleting one run must not rewrite what another run still reports."""
    investigations = InvestigationRepository(session)
    findings = FindingRepository(session)
    source = await SourceRepository(session).get_or_create("github", category="code_hosting")

    first, first_observation = await _prepare(session, "alice")
    second = await investigations.create([TargetSpec(TargetKind.USERNAME, "alice")])
    await findings.upsert_with_observation(
        investigation_id=second.id,
        target_id=second.targets[0].id,
        source=source,
        state=FindingState.FOUND,
        verification_status=VerificationStatus.VERIFIED,
        evidence_summary="The platform returned its own record.",
        confidence=0.95,
    )

    summary = await investigations.delete(first.id)

    assert summary.observations_kept == 1
    assert summary.observations_removed == 0
    still_there = await ObservationRepository(session).get_by_id(first_observation.id)
    assert still_there is not None
    # The surviving investigation still has its finding, pointing at it. The
    # relationship on a previously loaded investigation is stale after an upsert,
    # so the rows are read directly: this asserts the record, not a cache.
    survivor = await investigations.get(second.id)
    assert survivor is not None
    survivor_findings = (
        await session.scalars(select(Finding).where(Finding.investigation_id == second.id))
    ).all()
    assert len(survivor_findings) == 1
    assert survivor_findings[0].observation_id == first_observation.id


async def test_deleting_an_unknown_investigation_raises(session) -> None:  # type: ignore[no-untyped-def]
    """The repository states the miss; the API turns it into a 404."""
    with pytest.raises(LookupError):
        await InvestigationRepository(session).delete("f" * 32)


async def test_the_api_deletes_and_reports_what_it_removed(client) -> None:  # type: ignore[no-untyped-def]
    """One call removes the run, redacts its log and records the deletion."""
    created = (
        await client.post(
            "/api/investigations",
            json={"targets": [{"kind": "username", "value": "torvalds"}]},
        )
    ).json()

    response = await client.delete(f"/api/investigations/{created['id']}")

    assert response.status_code == 200
    body = response.json()
    assert body["investigation_id"] == created["id"]
    assert body["targets_deleted"] == 1
    assert body["audit_entries_redacted"] == 1

    assert (await client.get(f"/api/investigations/{created['id']}")).status_code == 404

    # The log of a deleted investigation keeps the actions and the deletion, and
    # nothing that names the identifier.
    audit = (await client.get(f"/api/investigations/{created['id']}/audit")).json()
    actions = [item["action"] for item in audit["items"]]
    assert actions == ["investigation.created", "investigation.deleted"]
    for item in audit["items"]:
        assert "torvalds" not in (item["summary"] or "")
        assert item["detail"] is None or "targets" not in item["detail"]
    assert audit["items"][0]["redacted_at"] is not None
    assert audit["items"][1]["redacted_at"] is None


async def test_the_api_returns_404_for_an_unknown_deletion(client) -> None:  # type: ignore[no-untyped-def]
    """Deleting something that is not there is a 404, not a silent success."""
    response = await client.delete("/api/investigations/" + "0" * 32)

    assert response.status_code == 404


async def test_a_kept_observation_describes_only_the_runs_that_remain(session) -> None:  # type: ignore[no-untyped-def]
    """The reviewer's hole from round 4: a shared observation kept the dead run's count.

    Two investigations report the same handle, so they share one observation row with
    a count of two and the first run's first-seen time. Delete the first run: the row
    survives for the second, so its count and its first-seen time must be the second
    run's, not a total that includes a run that no longer exists.
    """
    source = await SourceRepository(session).get_or_create("github", category="code_hosting")
    findings = FindingRepository(session)

    first = await InvestigationRepository(session).create(
        [TargetSpec(TargetKind.USERNAME, "alice")]
    )
    _f1, observation, _c1, _created = await findings.upsert_with_observation(
        investigation_id=first.id,
        target_id=first.targets[0].id,
        source=source,
        state=FindingState.FOUND,
        verification_status=VerificationStatus.VERIFIED,
        evidence_summary="The platform's own record named alice.",
        confidence=0.95,
    )
    second = await InvestigationRepository(session).create(
        [TargetSpec(TargetKind.USERNAME, "alice")]
    )
    second_finding, shared, _c2, _created2 = await findings.upsert_with_observation(
        investigation_id=second.id,
        target_id=second.targets[0].id,
        source=source,
        state=FindingState.FOUND,
        verification_status=VerificationStatus.VERIFIED,
        evidence_summary="The platform's own record named alice.",
        confidence=0.95,
    )
    assert shared.id == observation.id
    assert shared.observation_count == 2

    summary = await InvestigationRepository(session).delete(first.id)
    assert summary.observations_kept == 1

    kept = (
        await session.execute(
            select(FindingObservation)
            .where(FindingObservation.id == observation.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert kept.observation_count == 1
    assert kept.first_observed_at.replace(tzinfo=None) == second_finding.collected_at.replace(
        tzinfo=None
    )


async def test_the_shared_observation_takes_the_surviving_runs_answer(session) -> None:  # type: ignore[no-untyped-def]
    """The reviewer's case: A found it, B found nothing, B was deleted last.

    Every field of the shared observation is B's answer until B goes, because B was the
    last writer. Once B is deleted that answer is not evidence any more, so the
    observation must read A: A's state, A's evidence, A's URL and A's time.
    """
    source = await SourceRepository(session).get_or_create("github", category="code_hosting")
    findings = FindingRepository(session)

    first = await InvestigationRepository(session).create(
        [TargetSpec(TargetKind.USERNAME, "alice")]
    )
    a_finding, observation, _c1, _created = await findings.upsert_with_observation(
        investigation_id=first.id,
        target_id=first.targets[0].id,
        source=source,
        state=FindingState.FOUND,
        verification_status=VerificationStatus.VERIFIED,
        evidence_summary="The platform's own record named alice.",
        confidence=0.95,
        public_url="https://github.com/alice",
    )
    second = await InvestigationRepository(session).create(
        [TargetSpec(TargetKind.USERNAME, "alice")]
    )
    await findings.upsert_with_observation(
        investigation_id=second.id,
        target_id=second.targets[0].id,
        source=source,
        state=FindingState.NOT_FOUND,
        verification_status=VerificationStatus.VERIFIED,
        evidence_summary="The platform answered with its documented absence signal.",
        confidence=0.9,
        public_url="https://github.com/zq7xk3vw9trp2mhd",
    )

    shared = (
        await session.execute(
            select(FindingObservation)
            .where(FindingObservation.id == observation.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert shared.state == FindingState.NOT_FOUND.value
    assert shared.confidence == 0.9

    await InvestigationRepository(session).delete(second.id)
    await session.flush()

    kept = (
        await session.execute(
            select(FindingObservation)
            .where(FindingObservation.id == observation.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert kept.state == FindingState.FOUND.value
    assert kept.verification_status == VerificationStatus.VERIFIED.value
    assert kept.confidence == 0.95
    assert kept.evidence_summary == "The platform's own record named alice."
    assert kept.public_url == "https://github.com/alice"
    assert kept.last_observed_at.replace(tzinfo=None) == a_finding.collected_at.replace(
        tzinfo=None
    )
    assert kept.observation_count == 1
    assert kept.last_investigation_id == first.id
