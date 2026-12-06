"""The converter that turns tracehound's JSON rules into TRACE platforms.

Its value is what it refuses. Each test below holds one refusal: a rule with no
equivalent shape, a rule that needs a primitive TRACE does not have, and the three
policy facts this catalog never recorded.
"""

from __future__ import annotations

from typing import Any

from scripts.convert_site_definitions import (
    CONVERTED,
    NEEDS_CAPTURE,
    NEEDS_PRIMITIVE,
    REFUSED,
    build,
    classify,
)


def site(rules: dict[str, Any] | None, *, name: str = "Example") -> dict[str, Any]:
    definition: dict[str, Any] = {
        "name": name,
        "cat": "Code",
        "url": "https://example.com/{u}",
    }
    if rules is not None:
        definition["api"] = {"url": "https://example.com/api/{u}", **rules}
    return definition


class TestConverted:
    def test_a_field_rule_becomes_an_identifier(self) -> None:
        outcome = classify(site({"found_if": "login"}))

        assert outcome.status == CONVERTED
        assert outcome.definition is not None
        assert outcome.definition["identifier_field"] == "login"
        assert outcome.definition["identifier_path"] == []
        assert outcome.definition["detection"] == "json_object"

    def test_a_nested_field_rule_becomes_a_path(self) -> None:
        outcome = classify(site({"found_if": "user.login"}))

        assert outcome.definition is not None
        assert outcome.definition["identifier_path"] == ["user"]
        assert outcome.definition["identifier_field"] == "login"

    def test_a_single_record_match_becomes_a_json_object(self) -> None:
        outcome = classify(site({"match_field": "handle", "items_path": ""}))

        assert outcome.status == CONVERTED
        assert outcome.definition is not None
        assert outcome.definition["detection"] == "json_object"
        assert outcome.definition["identifier_field"] == "handle"

    def test_the_template_is_rewritten_to_the_value_placeholder(self) -> None:
        outcome = classify(site({"found_if": "login"}))

        assert outcome.definition is not None
        assert outcome.definition["api_template"] == "https://example.com/api/{value}"
        assert "{u}" not in outcome.definition["profile_template"]

    def test_the_absent_statuses_travel_with_the_rule(self) -> None:
        outcome = classify(site({"found_if": "login", "not_found_status": [400, 404]}))

        assert outcome.definition is not None
        assert outcome.definition["absent_http_statuses"] == [400, 404]

    def test_a_converted_entry_is_never_enabled_by_default(self) -> None:
        outcome = classify(site({"found_if": "login"}))

        assert outcome.definition is not None
        assert outcome.definition["enabled_by_default"] is False

    def test_the_policy_fields_are_left_empty_rather_than_invented(self) -> None:
        outcome = classify(site({"found_if": "login"}))

        assert outcome.definition is not None
        assert outcome.definition["policy_url"] == ""
        assert outcome.definition["policy_note"] == ""
        assert outcome.definition["rate_limit_note"] == ""


class TestRefusals:
    def test_any_200_means_found_is_refused(self) -> None:
        outcome = classify(site({}))

        assert outcome.status == REFUSED
        assert outcome.definition is None

    def test_a_list_index_in_the_path_needs_a_primitive(self) -> None:
        outcome = classify(site({"found_if": "result.0.handle"}))

        assert outcome.status == NEEDS_PRIMITIVE
        assert outcome.missing == ["list indices in identifier_path"]

    def test_a_wrapped_list_needs_a_primitive(self) -> None:
        outcome = classify(site({"match_field": "display_name", "items_path": "items"}))

        assert outcome.status == NEEDS_PRIMITIVE
        assert outcome.missing == ["record_wrapper for arrays"]

    def test_found_if_absent_needs_a_primitive(self) -> None:
        outcome = classify(site({"found_if_absent": "query.users.0.missing"}))

        assert outcome.status == NEEDS_PRIMITIVE

    def test_status_only_needs_a_capture(self) -> None:
        outcome = classify(site({"status_only": True}))

        assert outcome.status == NEEDS_CAPTURE
        assert outcome.missing == ["status_discriminator_capture"]

    def test_a_whole_body_test_is_refused(self) -> None:
        outcome = classify(site({"found_if": ""}))

        assert outcome.status == REFUSED

    def test_a_not_found_status_alone_is_refused(self) -> None:
        outcome = classify(site({"not_found_status": [400, 404]}))

        assert outcome.status == REFUSED


class TestBuild:
    def test_html_definitions_are_counted_apart(self) -> None:
        outcomes, payload, html = build([site(None, name="page"), site({"found_if": "login"})])

        assert html == 1
        assert [outcome.name for outcome in outcomes] == ["Example"]
        assert [entry["name"] for entry in payload["platforms"]] == ["Example"]

    def test_the_payload_says_its_entries_are_candidates(self) -> None:
        _outcomes, payload, _html = build([site({"found_if": "login"})])

        assert "candidate" in payload["_comment"]
        assert payload["_comment"].count("policy") >= 1
