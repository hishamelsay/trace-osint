"""The email chain: what a profile response may and may not be read as."""

from __future__ import annotations

import json

from app.collectors.email_chain import (
    EXCLUDED_IDENTIFIER_LOOKUPS,
    interpret_profile,
    linked_accounts,
    match_catalog,
    profile_hash,
    profile_url,
)
from app.collectors.identifier_platforms import IDENTIFIER_PLATFORMS
from app.collectors.registry import ALL_PLATFORMS
from app.core.states import FindingState, VerificationStatus

ADDRESS = "Example-User-0000@Example.org "


def _record(address: str, accounts: list[dict]) -> bytes:
    return json.dumps({"hash": profile_hash(address), "verified_accounts": accounts}).encode()


def test_the_hash_is_sha256_of_the_trimmed_lowercased_address() -> None:
    assert profile_hash(ADDRESS) == profile_hash("example-user-0000@example.org")
    assert len(profile_hash(ADDRESS)) == 64
    assert profile_url(ADDRESS).startswith("https://api.gravatar.com/v3/profiles/")


def test_a_record_echoing_the_hash_is_found() -> None:
    result = interpret_profile(ADDRESS, 200, _record(ADDRESS, []))
    assert result.state is FindingState.FOUND
    assert result.verification is VerificationStatus.VERIFIED


def test_a_200_for_another_hash_or_a_non_record_is_unknown() -> None:
    other = _record("someone-else@example.org", [])
    for body in (other, b"<html>edge page</html>", b"[]"):
        assert interpret_profile(ADDRESS, 200, body).state is FindingState.UNKNOWN


def test_a_404_is_never_not_found() -> None:
    result = interpret_profile(ADDRESS, 404, b'{"error":"Profile not found"}')
    assert result.state is FindingState.UNKNOWN
    assert result.state is not FindingState.NOT_FOUND


def test_other_statuses_are_unknown() -> None:
    for status in (403, 429, 500, 503):
        assert interpret_profile(ADDRESS, status, b"").state is FindingState.UNKNOWN


def test_linked_accounts_map_only_on_an_exact_catalog_template() -> None:
    body = _record(
        ADDRESS,
        [
            {"service_type": "github", "url": "https://github.com/octocat", "is_hidden": False},
            {"service_type": "github", "url": "https://github.com.evil.test/octocat"},
            {"service_type": "github", "url": "http://github.com/octocat"},
            {"service_type": "instagram", "url": "https://instagram.com/someone"},
            {"service_type": "github", "url": "https://github.com/hidden-one", "is_hidden": True},
        ],
    )
    accounts = linked_accounts(body)
    mapped = [(a.platform, a.handle) for a in accounts if a.platform]
    assert mapped == [("github", "octocat")]
    # The unmapped ones are kept as claims, the hidden one is not read, the http one is dropped.
    assert [a.url for a in accounts if not a.platform] == [
        "https://github.com.evil.test/octocat",
        "https://instagram.com/someone",
    ]
    assert all("hidden-one" not in a.url for a in accounts)


def test_a_path_that_is_not_a_profile_is_not_mapped() -> None:
    assert match_catalog("https://github.com/octocat/repo") is None
    assert match_catalog("https://github.com/") is None
    assert match_catalog("https://gitlab.com/group") == ("gitlab", "group")


def test_the_census_does_not_move() -> None:
    # This module is not registered, so the identifier catalog is still the four the
    # catalog ships: the three identifier sources plus the phone breach source, all of
    # them keyed or deferred and none of them registered by a new installation.
    assert [p.name for p in IDENTIFIER_PLATFORMS] == [
        "gravatar",
        "haveibeenpwned",
        "twilio_lookup",
        "breachdirectory",
    ]
    assert not any(p.enabled_by_default for p in IDENTIFIER_PLATFORMS if p.name == "breachdirectory")
    assert not any(p.name.startswith("gravatar_") for p in ALL_PLATFORMS)


def test_every_excluded_lookup_carries_a_reason() -> None:
    assert len(EXCLUDED_IDENTIFIER_LOOKUPS) == 4
    assert all(reason.strip() for _, reason in EXCLUDED_IDENTIFIER_LOOKUPS)


def test_the_budget_refuses_before_the_limit_and_recovers_after_an_hour() -> None:
    from app.collectors.email_chain import HourlyBudget

    now = [0.0]
    budget = HourlyBudget(limit=5, reserve=2, clock=lambda: now[0])
    assert [budget.try_spend() for _ in range(4)] == [True, True, True, False]
    assert budget.remaining == 0
    now[0] = 3601.0
    assert budget.try_spend() is True


def test_default_budget_holds_back_a_reserve_of_the_observed_limit() -> None:
    from app.collectors.email_chain import HourlyBudget

    budget = HourlyBudget(clock=lambda: 0.0)
    assert sum(budget.try_spend() for _ in range(200)) == 80


def test_a_claim_and_a_platform_confirmation_are_different_rows() -> None:
    from app.collectors.email_chain import (
        OWNER_CLAIM, PLATFORM_FOUND, PLATFORM_UNKNOWN, UNCHECKED_CLAIM, build_rows,
        budget_exhausted_detection,
    )

    accounts = linked_accounts(
        _record(
            ADDRESS,
            [
                {"service_type": "github", "url": "https://github.com/octocat"},
                {"service_type": "gitlab", "url": "https://gitlab.com/octo"},
                {"service_type": "linkedin", "url": "https://www.linkedin.com/in/x"},
            ],
        )
    )
    rows = build_rows(accounts, {"github": FindingState.FOUND, "gitlab": FindingState.UNKNOWN})
    kinds = [(r.kind, r.platform) for r in rows]
    assert kinds == [
        (OWNER_CLAIM, "github"), (PLATFORM_FOUND, "github"),
        (OWNER_CLAIM, "gitlab"), (PLATFORM_UNKNOWN, "gitlab"),
        (UNCHECKED_CLAIM, None),
    ]
    # Only a platform row can say an account exists; the claim row never does.
    assert "confirms" not in next(r for r in rows if r.kind == OWNER_CLAIM).note
    assert budget_exhausted_detection(ADDRESS).state is FindingState.UNKNOWN


def test_without_a_platform_result_a_mapped_account_stays_a_claim() -> None:
    from app.collectors.email_chain import OWNER_CLAIM, build_rows

    accounts = linked_accounts(_record(ADDRESS, [{"service_type": "github", "url": "https://github.com/octocat"}]))
    assert [r.kind for r in build_rows(accounts)] == [OWNER_CLAIM]
