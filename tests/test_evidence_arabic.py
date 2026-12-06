"""The report's evidence reads in Arabic, from the row's own fields."""

from __future__ import annotations

from app.results.evidence_ar import arabic_evidence


def test_a_verified_finding_says_the_platform_returned_its_own_record() -> None:
    text = arabic_evidence(
        {"state": "FOUND", "verification": "verified", "platform": "github", "identifier": "octocat"}
    )
    assert text is not None
    assert "github" in text and "octocat" in text
    assert "سجل حسابها" in text


def test_an_indicator_finding_does_not_claim_a_verified_account() -> None:
    text = arabic_evidence(
        {"state": "FOUND", "verification": "indicator", "platform": "devto", "identifier": "x"}
    )
    assert text is not None
    assert "إشارة" in text and "مش حساب متحقّق" in text


def test_every_state_that_can_appear_has_an_arabic_sentence() -> None:
    for state in ("FOUND", "NOT_FOUND", "UNKNOWN", "RATE_LIMITED", "ERROR"):
        for verification in ("verified", "indicator", ""):
            assert arabic_evidence(
                {"state": state, "verification": verification, "platform": "p", "identifier": "i"}
            ), f"{state}/{verification} has no sentence"
