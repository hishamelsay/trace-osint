"""The confidence explanation exists in Arabic, from the same fields as the English one."""

from __future__ import annotations

from app.results.explain_ar import explain_arabic


def test_a_scored_finding_explains_the_score_and_names_the_platform() -> None:
    out = explain_arabic(
        state="FOUND", verification="verified", confidence=0.95, evidence="x", platform="github"
    )
    assert "0.95" in out["summary"] and "github" in out["summary"]
    assert "درجة الثقة" in out["summary"]


def test_a_finding_without_a_score_says_so_rather_than_printing_zero() -> None:
    out = explain_arabic(state="UNKNOWN", verification="", confidence=None, evidence=None)
    assert "مفيش درجة ثقة مسجّلة" in out["summary"]
    assert "0.00" not in out["summary"]


def test_the_uncovered_list_is_the_catalogues_own_arabic_table() -> None:
    out = explain_arabic(state="FOUND", verification="verified", confidence=0.9, evidence="x")
    assert out["missing"], "a verified finding still has things it does not cover"
    assert all(any("\u0600" <= ch <= "\u06ff" for ch in item) for item in out["missing"])


def test_every_state_has_an_arabic_explanation() -> None:
    for state in ("FOUND", "NOT_FOUND", "UNKNOWN", "RATE_LIMITED", "ERROR"):
        out = explain_arabic(state=state, verification="verified", confidence=0.5, evidence="e")
        assert out["summary"].strip(), f"{state} has no Arabic explanation"
