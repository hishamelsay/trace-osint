"""Cross-investigation deduplication: one canonical answer, changes kept."""

from __future__ import annotations

import pytest

from app.core.states import FindingState, TargetKind, VerificationStatus
from app.db.repositories import (
    FindingRepository,
    InvestigationRepository,
    ObservationRepository,
    SourceRepository,
    TargetSpec,
)

pytestmark = pytest.mark.integration


async def _new_investigation(session, handle: str):  # type: ignore[no-untyped-def]
    investigation = await InvestigationRepository(session).create(
        [TargetSpec(TargetKind.USERNAME, handle)]
    )
    return investigation, investigation.targets[0]


async def _source(session, name: str = "github"):  # type: ignore[no-untyped-def]
    return await SourceRepository(session).get_or_create(name, category="code_hosting")


async def _probe(  # type: ignore[no-untyped-def]
    session,
    *,
    investigation,
    target,
    source,
    state: FindingState,
    confidence: float | None,
    verification: VerificationStatus = VerificationStatus.VERIFIED,
    evidence: str = "The platform answered, recorded as evidence.",
):
    return await FindingRepository(session).upsert_with_observation(
        investigation_id=investigation.id,
        target_id=target.id,
        source=source,
        state=state,
        verification_status=verification,
        evidence_summary=evidence,
        confidence=confidence,
        public_url=f"https://github.com/{target.value}",
    )


async def test_two_investigations_share_one_observation(session) -> None:  # type: ignore[no-untyped-def]
    """The same handle on the same source is one stored answer, not two."""
    source = await _source(session)
    first, first_target = await _new_investigation(session, "alice")
    second, second_target = await _new_investigation(session, "alice")

    finding_a, observation_a, change_a, created_a = await _probe(
        session,
        investigation=first,
        target=first_target,
        source=source,
        state=FindingState.FOUND,
        confidence=0.95,
    )
    finding_b, observation_b, change_b, created_b = await _probe(
        session,
        investigation=second,
        target=second_target,
        source=source,
        state=FindingState.FOUND,
        confidence=0.95,
    )

    assert created_a is True and created_b is False
    assert observation_a is not None and observation_b is not None
    assert observation_a.id == observation_b.id
    assert change_a is None and change_b is None
    assert observation_b.observation_count == 2
    # Two runs, two findings - and both point at the one canonical answer.
    assert finding_a.id != finding_b.id
    assert finding_a.observation_id == finding_b.observation_id == observation_a.id


async def test_a_different_answer_is_a_change_with_both_sides(session) -> None:  # type: ignore[no-untyped-def]
    """A re-probe that disagrees is recorded, not written over the earlier answer."""
    source = await _source(session)
    first, first_target = await _new_investigation(session, "alice")
    second, second_target = await _new_investigation(session, "alice")

    _finding, observation, _change, _created = await _probe(
        session,
        investigation=first,
        target=first_target,
        source=source,
        state=FindingState.NOT_FOUND,
        confidence=0.9,
    )
    _finding2, same_observation, change, _created2 = await _probe(
        session,
        investigation=second,
        target=second_target,
        source=source,
        state=FindingState.FOUND,
        confidence=0.95,
    )

    assert change is not None
    assert change.previous_state == FindingState.NOT_FOUND.value
    assert change.previous_confidence == 0.9
    assert change.new_state == FindingState.FOUND.value
    assert change.new_confidence == 0.95
    assert change.investigation_id == second.id
    # The canonical row moves forward, and the history keeps what it used to say.
    assert same_observation.id == observation.id
    assert same_observation.state == FindingState.FOUND.value
    changes = await ObservationRepository(session).changes_for(observation.id)
    assert len(changes) == 1


async def test_a_confidence_shift_alone_is_a_change(session) -> None:  # type: ignore[no-untyped-def]
    """A stored result's explanation must not change under a reader unrecorded."""
    source = await _source(session)
    first, first_target = await _new_investigation(session, "alice")
    second, second_target = await _new_investigation(session, "alice")

    await _probe(
        session,
        investigation=first,
        target=first_target,
        source=source,
        state=FindingState.FOUND,
        confidence=0.95,
        verification=VerificationStatus.VERIFIED,
    )
    _f, _o, change, _c = await _probe(
        session,
        investigation=second,
        target=second_target,
        source=source,
        state=FindingState.FOUND,
        confidence=0.5,
        verification=VerificationStatus.INDICATOR,
    )

    assert change is not None
    assert change.previous_confidence == 0.95
    assert change.new_confidence == 0.5


async def test_evidence_wording_alone_is_not_a_change(session) -> None:  # type: ignore[no-untyped-def]
    """Two runs phrase the same observation differently; that is not a new answer."""
    source = await _source(session)
    first, first_target = await _new_investigation(session, "alice")
    second, second_target = await _new_investigation(session, "alice")

    await _probe(
        session,
        investigation=first,
        target=first_target,
        source=source,
        state=FindingState.FOUND,
        confidence=0.95,
        evidence="HTTP 200 in 0.120s, 812 bytes, 1 attempt(s).",
    )
    _f, observation, change, _c = await _probe(
        session,
        investigation=second,
        target=second_target,
        source=source,
        state=FindingState.FOUND,
        confidence=0.95,
        evidence="HTTP 200 in 0.180s, 812 bytes, 1 attempt(s).",
    )

    assert change is None
    assert observation.observation_count == 2
    assert await ObservationRepository(session).changes_for(observation.id) == []


async def test_a_different_handle_is_a_different_observation(session) -> None:  # type: ignore[no-untyped-def]
    """Deduplication is per identifier, never per source alone."""
    source = await _source(session)
    first, first_target = await _new_investigation(session, "alice")
    second, second_target = await _new_investigation(session, "bob")

    _f, observation_a, _c, _x = await _probe(
        session,
        investigation=first,
        target=first_target,
        source=source,
        state=FindingState.FOUND,
        confidence=0.95,
    )
    _f2, observation_b, _c2, _x2 = await _probe(
        session,
        investigation=second,
        target=second_target,
        source=source,
        state=FindingState.FOUND,
        confidence=0.95,
    )

    assert observation_a is not None and observation_b is not None
    assert observation_a.id != observation_b.id


async def test_the_api_reports_the_shared_observation_and_its_history(client, db) -> None:  # type: ignore[no-untyped-def]
    """A reader can see one finding's canonical answer and what it used to say."""
    created = (
        await client.post(
            "/api/investigations",
            json={"targets": [{"kind": "username", "value": "torvalds"}]},
        )
    ).json()

    from app.db.repositories import FindingRepository as Repo
    from app.db.repositories import SourceRepository as Sources

    # Two runs recorded directly, so the test does not touch the network.
    async with db.transaction() as session:
        source = await Sources(session).get_or_create("github", category="code_hosting")
        investigation = await InvestigationRepository(session).get(created["id"])
        assert investigation is not None
        target = investigation.targets[0]
        await Repo(session).upsert_with_observation(
            investigation_id=created["id"],
            target_id=target.id,
            source=source,
            state=FindingState.NOT_FOUND,
            verification_status=VerificationStatus.VERIFIED,
            evidence_summary="First observation.",
            confidence=0.9,
        )
        _f, observation, change, _c = await Repo(session).upsert_with_observation(
            investigation_id=created["id"],
            target_id=target.id,
            source=source,
            state=FindingState.FOUND,
            verification_status=VerificationStatus.VERIFIED,
            evidence_summary="Second observation.",
            confidence=0.95,
        )
        assert observation is not None and change is not None
        observation_id = observation.id

    detail = (await client.get(f"/api/investigations/{created['id']}")).json()
    finding = detail["findings"][0]
    assert finding["observation_id"] == observation_id
    assert finding["observation_count"] == 2

    response = await client.get(f"/api/observations/{observation_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "FOUND"
    assert body["observation_count"] == 2
    assert len(body["changes"]) == 1
    assert body["changes"][0]["previous_state"] == "NOT_FOUND"
    assert body["changes"][0]["new_state"] == "FOUND"


async def test_an_unknown_observation_is_not_found(client) -> None:  # type: ignore[no-untyped-def]
    """An unknown id is a 404, not an empty record."""
    response = await client.get("/api/observations/999999")

    assert response.status_code == 404
