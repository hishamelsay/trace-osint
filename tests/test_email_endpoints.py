"""The platform-level email catalog, and the rules that keep it honest.

The catalog exists because a platform endpoint would cover thousands of sites with one
request. Nothing in it but Gravatar turned out to answer, so most of what these tests
hold is that the refusals stay refused: a path the publisher's robots.txt disallows is
never asked, an address that cannot exist is never reported as an account, and an entry
that is switched off carries the answer it gave rather than a silence.

The record in ``docs/email-platform-endpoints.json`` is the measurement itself. The
catalog and the record are compared here, so an entry cannot be edited into looking
better than what was observed without this file failing.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.collectors.email_endpoints import (
    EMAIL_ENDPOINTS,
    MEASURED_ON,
    VERDICTS,
    by_name,
    enabled_endpoints,
    summary,
)

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "docs" / "email-platform-endpoints.json"

#: The families this round was asked for. Every one of them is in the catalog with the
#: answer it gave, which is the point of measuring: an excluded family is a recorded
#: decision, not a gap.
FAMILIES = ("wordpress.com", "discourse", "ghost", "substack")


def _record() -> dict:
    return json.loads(RECORD.read_text(encoding="utf-8"))


def test_the_four_families_asked_for_are_all_in_the_catalog() -> None:
    present = {endpoint.family for endpoint in EMAIL_ENDPOINTS}
    for family in FAMILIES:
        assert family in present, f"{family} was asked for and is not recorded"


def test_every_entry_states_what_exists_and_what_does_not() -> None:
    for endpoint in EMAIL_ENDPOINTS:
        assert endpoint.exists_state.strip(), endpoint.name
        assert endpoint.absent_state.strip(), endpoint.name
        assert endpoint.exists_state != endpoint.absent_state, endpoint.name


def test_every_entry_is_a_get_on_a_named_placeholder() -> None:
    for endpoint in EMAIL_ENDPOINTS:
        assert endpoint.request.startswith("https://"), endpoint.name
        assert any(
            placeholder in endpoint.request
            for placeholder in ("{address}", "{md5}", "{sha256}")
        ), endpoint.name
        if endpoint.family in ("discourse", "ghost"):
            assert "{forum}" in endpoint.request or "{site}" in endpoint.request, endpoint.name


def test_every_entry_records_the_robots_line_a_reviewer_can_check() -> None:
    for endpoint in EMAIL_ENDPOINTS:
        assert "robots.txt" in endpoint.robots, endpoint.name


def test_a_path_the_publisher_disallows_is_never_asked() -> None:
    for endpoint in EMAIL_ENDPOINTS:
        if not endpoint.robots_allows:
            assert not endpoint.enabled, (
                f"{endpoint.name} is enabled although its robots.txt line disallows it"
            )


def test_an_address_is_never_put_on_the_wire_in_clear_by_an_enabled_endpoint() -> None:
    for endpoint in enabled_endpoints():
        assert "{address}" not in endpoint.request, endpoint.name
        assert "in clear" not in endpoint.sends, endpoint.name


def test_only_an_endpoint_that_distinguishes_may_be_enabled() -> None:
    for endpoint in EMAIL_ENDPOINTS:
        assert endpoint.verdict in VERDICTS, endpoint.name
        if endpoint.enabled:
            assert endpoint.verdict == "distinguishes", endpoint.name


def test_the_enabled_set_is_the_gravatar_avatar_path_alone() -> None:
    # Measured 2026-12-06: every other endpoint in this catalog answered the same way
    # for a published mailbox and for an address that cannot exist. A change here has
    # to come with a new measurement, not with an opinion about one.
    assert [endpoint.name for endpoint in enabled_endpoints()] == ["gravatar_avatar"]


def test_a_switched_off_entry_says_what_it_answered() -> None:
    for endpoint in EMAIL_ENDPOINTS:
        if endpoint.enabled:
            continue
        assert endpoint.reason.strip(), endpoint.name
        assert "Measured 2026-12-06" in endpoint.reason or "disallows" in endpoint.reason, (
            f"{endpoint.name} is switched off without saying what was observed"
        )


def test_every_entry_names_a_policy_and_a_coverage_source() -> None:
    for endpoint in EMAIL_ENDPOINTS:
        assert endpoint.policy_url.startswith("https://"), endpoint.name
        if endpoint.coverage_sites is not None:
            assert endpoint.coverage_sites > 0, endpoint.name
            assert any(
                source in endpoint.coverage_note
                for source in ("w3techs.com", "webatla.com", "synapsmedia.com", "meta.discourse.org", "featured.com")
            ), endpoint.name


def test_the_catalog_and_the_measurement_record_agree() -> None:
    record = _record()
    recorded = {entry["name"]: entry for entry in record["platforms"]}
    assert set(recorded) == {endpoint.name for endpoint in EMAIL_ENDPOINTS}
    for endpoint in EMAIL_ENDPOINTS:
        entry = recorded[endpoint.name]
        assert entry["request"] == endpoint.request, endpoint.name
        assert entry["verdict"] == endpoint.verdict, endpoint.name
        assert entry["exists_state"] == endpoint.exists_state, endpoint.name
        assert entry["absent_state"] == endpoint.absent_state, endpoint.name


def test_the_record_is_dated_and_says_what_it_probed() -> None:
    record = _record()
    assert MEASURED_ON in record["_licence"]
    assert "cannot exist" in record["probes"]["ghost"]
    assert record["probes"]["live"].strip()
    for rule in record["rules"]:
        assert rule.strip()


def test_every_platform_asked_has_the_answers_it_got() -> None:
    record = _record()
    for entry in record["platforms"]:
        assert entry["answers"], entry["name"]
        statuses = [answer.get("status") for answer in entry["answers"]]
        if entry["verdict"] == "distinguishes":
            assert len(set(statuses)) > 1, entry["name"]
        else:
            assert len(set(statuses)) == 1, (
                f"{entry['name']} is recorded as no_signal although two answers differ"
            )


def test_summary_counts_every_entry_once() -> None:
    counted = summary()
    assert counted["measured"] == len(EMAIL_ENDPOINTS)
    assert counted["enabled"] == len(enabled_endpoints())
    assert (
        counted["distinguishes"]
        + counted["no_route"]
        + counted["unproven"]
        + counted["unreachable"]
        == counted["measured"]
    )


def test_sites_covered_counts_only_what_is_enabled() -> None:
    counted = summary()
    expected = sum(
        endpoint.coverage_sites or 0 for endpoint in enabled_endpoints()
    )
    assert counted["sites_covered"] == (expected or None)
    every = sum(endpoint.coverage_sites or 0 for endpoint in EMAIL_ENDPOINTS)
    assert every > expected, "a disabled endpoint must not add to the coverage claim"


def test_a_reviewed_verdict_keeps_the_observation_beside_it() -> None:
    # The verdict vocabulary separates "the route does not exist" from "we could not
    # tell", and both from "the answers differed". A verdict a reviewer set is only
    # usable if the observation it was set on stays in the record, so the review can be
    # argued with rather than trusted.
    record = _record()
    reviewed = {entry["name"]: entry for entry in record["platforms"] if entry["verdict"] != entry["observed"]}
    assert set(reviewed) == {
        "wordpress_com_email",
        "discourse_check_email",
        "ghost_member_lookup",
        "substack_email_rank",
    }
    for name, entry in reviewed.items():
        assert entry["observed"] == "no_signal", name
    assert reviewed["wordpress_com_email"]["verdict"] == "no_route"
    assert reviewed["substack_email_rank"]["verdict"] == "no_route"
    assert reviewed["discourse_check_email"]["verdict"] == "unproven"
    assert reviewed["ghost_member_lookup"]["verdict"] == "unproven"


def test_a_missing_route_is_not_recorded_as_a_verdict_about_an_address() -> None:
    record = _record()
    for entry in record["platforms"]:
        if entry["verdict"] != "no_route":
            continue
        statuses = {answer.get("status") for answer in entry["answers"]}
        assert statuses == {404}, entry["name"]


def test_by_name_is_exact_and_raises_on_an_unknown_name() -> None:
    assert by_name("discourse_check_email").family == "discourse"
    with pytest.raises(KeyError):
        by_name("discourse")
