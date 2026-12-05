"""The confidence explanation: which evidence, and what it does not cover."""

from __future__ import annotations

import pytest

from app.collectors.detection import (
    CONFIDENCE_ABSENT,
    CONFIDENCE_CONFIRMED,
    CONFIDENCE_INDICATOR,
    CONFIDENCE_SOFT_ABSENCE,
)
from app.core.states import CONFIDENCE_SEMANTICS, FindingState, VerificationStatus
from app.results.explain import EVIDENCE_CLASSES, explain

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ("state", "verification", "confidence", "expected_basis_fragment"),
    [
        (FindingState.FOUND, VerificationStatus.VERIFIED, CONFIDENCE_CONFIRMED, "own account record"),
        (FindingState.NOT_FOUND, VerificationStatus.VERIFIED, CONFIDENCE_ABSENT, "absence signal"),
        (FindingState.FOUND, VerificationStatus.INDICATOR, CONFIDENCE_INDICATOR, "indicator"),
        (FindingState.NOT_FOUND, VerificationStatus.INDICATOR, CONFIDENCE_SOFT_ABSENCE, "soft 404"),
    ],
)
def test_each_documented_score_names_the_evidence_behind_it(  # type: ignore[no-untyped-def]
    state, verification, confidence, expected_basis_fragment
) -> None:
    """A reader can tell a platform's own record from a page-level hint."""
    explanation = explain(state=state, verification=verification, confidence=confidence)

    assert explanation.score == confidence
    assert expected_basis_fragment in explanation.basis
    assert explanation.missing
    assert str(confidence)[:4] in explanation.summary


@pytest.mark.parametrize(
    ("state", "verification"),
    [
        (FindingState.UNKNOWN, VerificationStatus.INCONCLUSIVE),
        (FindingState.RATE_LIMITED, VerificationStatus.INCONCLUSIVE),
        (FindingState.ERROR, VerificationStatus.INCONCLUSIVE),
    ],
)
def test_an_inconclusive_result_says_what_was_missing(  # type: ignore[no-untyped-def]
    state, verification
) -> None:
    """No score is explained too: the check produced no evidence, and why."""
    explanation = explain(state=state, verification=verification, confidence=None)

    assert explanation.score is None
    assert "no evidence about the account" in explanation.basis
    assert explanation.missing
    assert "no confidence score was recorded" in explanation.summary.casefold()


def test_the_explanation_never_claims_identity() -> None:
    """The sentence carries the project's confidence rule with it."""
    explanation = explain(
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=CONFIDENCE_CONFIRMED,
    )

    assert CONFIDENCE_SEMANTICS in explanation.summary
    assert "not a probability" in explanation.summary


def test_an_undocumented_score_is_reported_not_explained() -> None:
    """A score nobody documented is flagged rather than given a plausible story."""
    explanation = explain(
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=0.73,
    )

    assert "unrecognised score" in explanation.basis
    assert explanation.score == 0.73


def test_the_documented_classes_are_the_ones_the_collector_emits() -> None:
    """The table cannot drift from the scores the interpreter actually produces."""
    documented = {score for score, _description in EVIDENCE_CLASSES}
    assert documented == {
        CONFIDENCE_CONFIRMED,
        CONFIDENCE_ABSENT,
        CONFIDENCE_INDICATOR,
        CONFIDENCE_SOFT_ABSENCE,
    }


async def test_a_stored_result_carries_its_explanation(client, db) -> None:  # type: ignore[no-untyped-def]
    """The explanation is derived on read, so it cannot go stale in a column."""
    from app.core.states import TargetKind
    from app.db.repositories import FindingRepository, InvestigationRepository, SourceRepository, TargetSpec

    created = (
        await client.post(
            "/api/investigations",
            json={"targets": [{"kind": "username", "value": "torvalds"}]},
        )
    ).json()
    async with db.transaction() as session:
        source = await SourceRepository(session).get_or_create("github", category="code_hosting")
        investigation = await InvestigationRepository(session).get(created["id"])
        assert investigation is not None
        target = investigation.targets[0]
        await FindingRepository(session).upsert_with_observation(
            investigation_id=created["id"],
            target_id=target.id,
            source=source,
            state=FindingState.FOUND,
            verification_status=VerificationStatus.VERIFIED,
            evidence_summary="The platform returned its own record.",
            confidence=CONFIDENCE_CONFIRMED,
        )

    detail = (await client.get(f"/api/investigations/{created['id']}")).json()
    explanation = detail["findings"][0]["confidence_explanation"]

    assert explanation["score"] == CONFIDENCE_CONFIRMED
    assert "own account record" in explanation["basis"]
    assert explanation["missing"]
    assert CONFIDENCE_SEMANTICS in explanation["summary"]
