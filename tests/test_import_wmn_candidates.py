"""The WhatsMyName import keeps only what a measurement supports.

A WhatsMyName entry is a claim about a body string. The import replaces that claim with
two answers actually received, and drops everything that did not answer both halves -
including a site that answered 403, which says nothing about the account.
"""

from __future__ import annotations

from typing import Any

from scripts.import_wmn_candidates import ATTRIBUTION, build, capture


def row(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "name": "Example",
        "cat": "Social Site",
        "url": "https://example.test/{account}",
        "known_used": "someone",
        "existing": {"status": 200, "m": False, "e": False},
        "impossible": {"status": 404, "m": False, "e": False},
        "verdict": "status signal only",
    }
    base.update(overrides)
    return base


class TestWhatGetsImported:
    def test_a_site_that_answered_both_halves_is_imported(self) -> None:
        payload = build([row()], terms_reviewed=False)

        assert [entry["name"] for entry in payload["platforms"]] == ["Example"]

    def test_the_capture_is_the_measurement_itself(self) -> None:
        payload = build([row()], terms_reviewed=False)
        sentence = payload["platforms"][0]["status_discriminator_capture"]

        assert "https://example.test/someone answered 200" in sentence
        assert "answered 404" in sentence
        assert "2026-12-06" in sentence

    def test_a_blocked_site_is_dropped(self) -> None:
        payload = build([row(verdict="could not verify (403)")], terms_reviewed=False)

        assert payload["platforms"] == []

    def test_a_site_with_no_clean_signal_is_dropped(self) -> None:
        payload = build([row(verdict="no clean signal")], terms_reviewed=False)

        assert payload["platforms"] == []

    def test_the_entry_is_a_candidate_and_never_enabled(self) -> None:
        entry = build([row()], terms_reviewed=False)["platforms"][0]

        assert entry["enabled_by_default"] is False
        assert entry["detection"] == "html_status"
        assert entry["absent_http_statuses"] == [404]


class TestTerms:
    def test_without_a_decision_the_policy_fields_stay_empty(self) -> None:
        entry = build([row()], terms_reviewed=False)["platforms"][0]

        assert entry["policy_url"] == ""
        assert entry["policy_note"] == ""

    def test_the_decision_records_the_source_and_says_terms_were_not_reviewed(self) -> None:
        entry = build([row()], terms_reviewed=True)["platforms"][0]

        assert entry["policy_url"] == "https://github.com/WebBreacher/WhatsMyName"
        assert "not reviewed" in entry["policy_note"]

    def test_the_licence_travels_with_the_file(self) -> None:
        payload = build([row()], terms_reviewed=False)

        assert payload["_license"] == ATTRIBUTION
        assert "CC BY-SA 4.0" in payload["_license"]
        assert "Micah Hoffman" in payload["_license"]


def test_a_profile_address_that_uses_another_placeholder_still_imports() -> None:
    entry = build([row(url="https://example.test/people/{u}")], terms_reviewed=False)["platforms"][0]

    assert entry["api_template"] == "https://example.test/people/{value}"
    assert entry["base_url"] == "https://example.test"
    assert "https://example.test/people/someone answered 200" in entry["status_discriminator_capture"]


def test_the_capture_names_the_handle_that_was_used() -> None:
    sentence = capture(row(known_used="octocat"))

    assert "https://example.test/octocat" in sentence
