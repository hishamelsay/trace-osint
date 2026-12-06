"""The catalog the engine loads: every candidate, and robots.txt deciding who is eligible."""

from __future__ import annotations

from typing import Any

from scripts.build_catalog import build


def candidate(name: str = "Example") -> dict[str, Any]:
    return {
        "name": name,
        "category": "other",
        "api_template": "https://example.test/{value}",
        "profile_template": "https://example.test/{value}",
        "base_url": "https://example.test",
        "detection": "html_status",
        "identifier_field": "",
        "status_discriminator_capture": "captured 2026-12-06: 200 for a handle that exists, 404 for one that cannot",
        "absent_http_statuses": [404],
        "policy_url": "",
        "policy_note": "",
        "rate_limit_note": "",
        "enabled_by_default": False,
    }


def verdict(name: str, kind: str, reason: str = "rule") -> dict[str, Any]:
    return {"name": name, "verdict": kind, "reason": reason, "robots": f"https://{name.lower()}.test/robots.txt"}


class TestEligibility:
    def test_a_permitted_site_is_marked_eligible_but_not_enabled(self) -> None:
        entry = build([candidate()], {"example": verdict("Example", "allow")})["platforms"][0]

        assert entry["enabled_by_default"] is False
        assert "robots.txt permits" in entry["disabled_reason"]
        assert "self-check" in entry["disabled_reason"]

    def test_a_disallowed_site_carries_the_rule(self) -> None:
        entry = build([candidate()], {"example": verdict("Example", "deny", "Disallow: /u/")})["platforms"][0]

        assert entry["enabled_by_default"] is False
        assert "Disallow: /u/" in entry["disabled_reason"]

    def test_an_unreadable_robots_file_keeps_the_site_off(self) -> None:
        entry = build([candidate()], {"example": verdict("Example", "unknown", "robots.txt answered 503")})["platforms"][0]

        assert "503" in entry["disabled_reason"]

    def test_every_entry_cites_the_page_it_was_checked_against(self) -> None:
        entry = build([candidate()], {"example": verdict("Example", "allow")})["platforms"][0]

        assert entry["policy_url"].endswith("/robots.txt")
        assert "not reviewed" in entry["policy_note"]

    def test_a_name_appears_once(self) -> None:
        payload = build([candidate(), candidate()], {"example": verdict("Example", "allow")})

        assert len(payload["platforms"]) == 1

    def test_the_licence_travels_with_the_catalog(self) -> None:
        payload = build([candidate()], {"example": verdict("Example", "allow")})

        assert "CC BY-SA 4.0" in payload["_license"]
