"""The confidence explanation: which evidence, and what it does not cover.

The reviewer's finding behind Phase 3.4: an explanation was produced from the
score alone, so a GitHub absence at 0.50 was explained as "a page mentioned the
identifier" and a confirmed hit at 0.90 as "the platform answered with its
documented absence signal". A confident sentence that contradicts the row is
worse than no explanation, so these tests pin the sentence to the stored fields
and refuse to explain a result that has no evidence sentence at all.
"""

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

#: An evidence sentence in the collector's own voice, as it is stored on a row.
ABSENT_EVIDENCE = (
    "github answered HTTP 404 for 'alice' with the same body it returns for a route that "
    "does not exist, so the platform has no account under that handle at the time of the "
    "check, but that body is also what a wrong URL produces."
)
FOUND_EVIDENCE = (
    "github answered with the platform's own account record and it names the identifier "
    "that was asked for; that is not evidence that it belongs to any particular person."
)


@pytest.mark.parametrize(
    ("state", "verification", "confidence", "evidence", "expected_basis_fragment"),
    [
        (
            FindingState.FOUND,
            VerificationStatus.VERIFIED,
            CONFIDENCE_CONFIRMED,
            FOUND_EVIDENCE,
            "own account record",
        ),
        (
            FindingState.NOT_FOUND,
            VerificationStatus.VERIFIED,
            CONFIDENCE_ABSENT,
            "github answered HTTP 404 for 'alice' with the platform's own absent-account response.",
            "documented absence signal",
        ),
        (
            FindingState.FOUND,
            VerificationStatus.INDICATOR,
            CONFIDENCE_INDICATOR,
            "a page mentioned the identifier and no record named it.",
            "indicator",
        ),
        (
            FindingState.NOT_FOUND,
            VerificationStatus.INDICATOR,
            CONFIDENCE_INDICATOR,
            ABSENT_EVIDENCE,
            "route that does not exist",
        ),
        (
            FindingState.NOT_FOUND,
            VerificationStatus.INDICATOR,
            CONFIDENCE_SOFT_ABSENCE,
            "the page showed a not-found marker.",
            "soft 404",
        ),
    ],
)
def test_each_documented_combination_names_the_evidence_behind_it(  # type: ignore[no-untyped-def]
    state, verification, confidence, evidence, expected_basis_fragment
) -> None:
    """A reader can tell a platform's own record from a page-level hint."""
    explanation = explain(
        state=state,
        verification=verification,
        confidence=confidence,
        evidence_summary=evidence,
    )

    assert explanation.score == confidence
    assert expected_basis_fragment in explanation.basis
    assert explanation.missing
    assert str(confidence)[:4] in explanation.summary
    assert explanation.evidence == evidence
    assert evidence in explanation.summary


def test_a_shared_shape_absence_is_not_explained_as_a_page_mention() -> None:
    """The reviewer's first reproduction: GitHub's 0.50 absence.

    The old code explained every 0.50 as "a page mentioned the identifier", which
    is the opposite of what a shared-shape absence means.
    """
    explanation = explain(
        state=FindingState.NOT_FOUND,
        verification=VerificationStatus.INDICATOR,
        confidence=CONFIDENCE_INDICATOR,
        evidence_summary=ABSENT_EVIDENCE,
        platform="github",
    )

    assert "mentioned the identifier" not in explanation.basis
    assert "route that does not exist" in explanation.basis
    assert "github" in explanation.summary
    assert ABSENT_EVIDENCE in explanation.summary


def test_a_confirmed_hit_is_not_explained_as_an_absence() -> None:
    """The reviewer's second reproduction: a FOUND result at 0.90."""
    explanation = explain(
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=CONFIDENCE_ABSENT,
        evidence_summary=FOUND_EVIDENCE,
        platform="github",
    )

    assert "absence" not in explanation.basis
    assert "unrecognised score" in explanation.basis
    assert "0.95" in explanation.basis


def test_a_missing_evidence_sentence_is_reported_as_missing() -> None:
    """A row with no evidence sentence gets no confident explanation."""
    for missing_evidence in (None, "", "   "):
        explanation = explain(
            state=FindingState.NOT_FOUND,
            verification=VerificationStatus.INDICATOR,
            confidence=CONFIDENCE_INDICATOR,
            evidence_summary=missing_evidence,
        )

        assert explanation.evidence is None
        assert "no evidence sentence was stored" in explanation.basis
        assert "evidence sentence is missing" in explanation.summary
        assert "documented absence signal" not in explanation.summary


def test_the_explanation_cannot_be_produced_without_an_evidence_summary() -> None:
    """Omitting the evidence is a TypeError, not a plausible paragraph."""
    with pytest.raises(TypeError):
        explain(  # type: ignore[call-arg]
            state=FindingState.FOUND,
            verification=VerificationStatus.VERIFIED,
            confidence=CONFIDENCE_CONFIRMED,
        )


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
    explanation = explain(
        state=state,
        verification=verification,
        confidence=None,
        evidence_summary="the answer was inconclusive and proves nothing either way",
    )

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
        evidence_summary=FOUND_EVIDENCE,
    )

    assert CONFIDENCE_SEMANTICS in explanation.summary
    assert "not a probability" in explanation.summary


def test_an_undocumented_score_is_reported_not_explained() -> None:
    """A score nobody documented is flagged rather than given a plausible story."""
    explanation = explain(
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=0.73,
        evidence_summary=FOUND_EVIDENCE,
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
    assert explanation["evidence"] == "The platform returned its own record."
    assert "The platform returned its own record." in explanation["summary"]
    assert explanation["missing"]
    assert CONFIDENCE_SEMANTICS in explanation["summary"]


def test_evidence_that_contradicts_the_state_is_reported_not_smoothed_over() -> None:
    """A FOUND row whose evidence says the account does not exist."""
    explanation = explain(
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=CONFIDENCE_CONFIRMED,
        evidence_summary=ABSENT_EVIDENCE,
        platform="github",
    )

    assert "opposite of the recorded state" in explanation.basis
    assert "appears to contradict the recorded state FOUND" in explanation.summary
    assert "keyword check" in explanation.summary
    assert "own account record" not in explanation.basis


def test_evidence_that_claims_a_record_on_an_absence_is_reported() -> None:
    """The same check in the other direction: NOT_FOUND with a record sentence."""
    explanation = explain(
        state=FindingState.NOT_FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=CONFIDENCE_ABSENT,
        evidence_summary=FOUND_EVIDENCE,
    )

    assert "opposite of the recorded state" in explanation.basis
    assert "documented absence signal" not in explanation.summary


def test_a_quote_in_the_evidence_cannot_close_the_quote() -> None:
    """The evidence is our own sentence, but it is quoted safely anyway."""
    explanation = explain(
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=CONFIDENCE_CONFIRMED,
        evidence_summary='the record says "alice" and names the identifier',
    )

    assert '"alice"' not in explanation.summary
    assert "'alice'" in explanation.summary


# ------------------------------------------------- the four contradictions it misses
#
# The check between the stored evidence and the recorded state is a keyword list,
# not a reading of the sentence. These four sentences say the opposite of the state
# and carry none of the listed words, so the check does not flag them. Each test
# pins the miss, and pins the mitigation: the sentence is still quoted verbatim in
# the explanation, so a reader sees the contradiction the check could not.

MISSED_BY_THE_KEYWORD_CHECK: tuple[tuple[FindingState, VerificationStatus, float, str], ...] = (
    (
        FindingState.FOUND,
        VerificationStatus.VERIFIED,
        CONFIDENCE_CONFIRMED,
        "The profile was empty and the page showed nothing for 'alice'.",
    ),
    (
        FindingState.FOUND,
        VerificationStatus.INDICATOR,
        CONFIDENCE_INDICATOR,
        "The platform redirected to its sign-up form, which is what it does for a handle "
        "nobody holds.",
    ),
    (
        FindingState.NOT_FOUND,
        VerificationStatus.VERIFIED,
        CONFIDENCE_ABSENT,
        "The page listed alice, with a follower count and a join date.",
    ),
    (
        FindingState.NOT_FOUND,
        VerificationStatus.INDICATOR,
        CONFIDENCE_INDICATOR,
        "The account page rendered with a bio and a profile picture.",
    ),
)


@pytest.mark.parametrize(
    ("state", "verification", "confidence", "evidence"),
    MISSED_BY_THE_KEYWORD_CHECK,
)
def test_a_contradiction_the_keyword_check_cannot_see_is_still_quoted(
    state: FindingState, verification: VerificationStatus, confidence: float, evidence: str
) -> None:
    """The check misses wording it does not know, so the sentence is shown as it is."""
    explanation = explain(
        state=state,
        verification=verification,
        confidence=confidence,
        evidence_summary=evidence,
    )

    assert "opposite of the recorded state" not in explanation.basis
    assert explanation.evidence == evidence
    assert evidence in explanation.summary
    assert explanation.score == confidence


def test_the_contradiction_check_says_it_is_a_heuristic() -> None:
    """The name and the docstring must not claim a check the code does not do."""
    import importlib
    import inspect

    explain_module = importlib.import_module("app.results.explain")

    doc = inspect.getdoc(explain_module._evidence_may_contradict) or ""
    assert "keyword heuristic, not verification" in doc
    assert "misses" in doc
    assert not hasattr(explain_module, "_evidence_conflicts")
