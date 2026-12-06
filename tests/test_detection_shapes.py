"""Two shapes the catalog could not express before, and one path rule.

Three documented platform answers had no declaration in this collector:

* a search endpoint that nests its records under a wrapper (``{"items": [...]}``),
  which is how the thirteen Stack Exchange sites answer;
* a documented path that names a list position (``result.0.handle``), which is how
  Codeforces, GitLab, Duolingo and npm write theirs;
* a record that names the handle either way and adds a marker only when there is
  no such account (Wikipedia's ``query.users.0.missing``).

Each is declared here and read the same way as the shapes beside it: the platform's
own marker or list decides an absence, and a record has to name the requested handle
before anything is reported as existing.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.collectors import UsernameCollector
from app.collectors.models import Platform
from app.core.states import FindingState
from tests.collectors_shared import json_response

HANDLE = "alice"


def platform(**overrides: Any) -> Platform:
    """A declaration with every required field filled, so a test names only its shape."""
    fields: dict[str, Any] = {
        "name": "example",
        "category": "other",
        "api_template": "https://example.test/api/{value}",
        "profile_template": "https://example.test/{value}",
        "detection": "json_object",
        "identifier_field": "login",
        "policy_url": "https://example.test/terms",
        "policy_note": "test fixture",
        "rate_limit_note": "test fixture",
        "base_url": "https://example.test",
    }
    fields.update(overrides)
    return Platform(**fields)


def read(declaration: Platform, payload: Any, handle: str = HANDLE):
    return UsernameCollector(declaration).interpret(handle, json_response(payload))


# ------------------------------------------------------- a wrapped record list


WRAPPED = platform(
    detection="json_array",
    record_wrapper=("items",),
    identifier_field="display_name",
    scan_all_records=True,
)


class TestWrappedRecordList:
    def test_a_matching_record_inside_the_wrapper_is_found(self) -> None:
        detection = read(WRAPPED, {"items": [{"display_name": "alice"}]})

        assert detection.state is FindingState.FOUND

    def test_a_match_after_a_non_matching_record_is_still_found(self) -> None:
        detection = read(
            WRAPPED,
            {"items": [{"display_name": "bob"}, {"display_name": "alice"}]},
        )

        assert detection.state is FindingState.FOUND

    def test_an_empty_list_under_the_wrapper_is_a_documented_absence(self) -> None:
        detection = read(WRAPPED, {"items": []})

        assert detection.state is FindingState.NOT_FOUND
        assert detection.detail["absence"] == "empty_array"

    def test_a_missing_wrapper_is_unknown_not_an_absence(self) -> None:
        detection = read(WRAPPED, {"other": []})

        assert detection.state is FindingState.UNKNOWN
        assert detection.detail["error_class"] == "shape_mismatch"

    def test_a_wrapper_holding_something_other_than_a_list_is_unknown(self) -> None:
        detection = read(WRAPPED, {"items": {"display_name": "alice"}})

        assert detection.state is FindingState.UNKNOWN
        assert detection.detail["error_class"] == "shape_mismatch"

    def test_a_wrapped_list_naming_only_other_accounts_is_not_a_hit(self) -> None:
        detection = read(WRAPPED, {"items": [{"display_name": "bob"}]})

        assert detection.state is FindingState.UNKNOWN
        assert detection.detail["identifier_matched"] is False


# ------------------------------------------------------- a path with a position


INDEXED = platform(identifier_path=("result", "0"), identifier_field="handle")


class TestListIndexInPath:
    def test_a_position_in_the_path_is_followed(self) -> None:
        detection = read(INDEXED, {"result": [{"handle": "alice"}]})

        assert detection.state is FindingState.FOUND

    def test_a_position_past_the_end_is_a_missing_field(self) -> None:
        detection = read(INDEXED, {"result": []})

        assert detection.state is FindingState.UNKNOWN
        assert detection.detail["error_class"] == "missing_identifier"

    def test_a_non_ascii_digit_segment_is_a_key_and_not_a_position(self) -> None:
        declaration = platform(identifier_path=("\u0661",), identifier_field="handle")

        detection = read(declaration, [{"handle": "alice"}])

        assert detection.state is FindingState.UNKNOWN

    def test_the_wrapper_path_can_carry_a_position_too(self) -> None:
        declaration = platform(
            detection="json_array",
            record_wrapper=("data", "0", "users"),
            identifier_field="login",
        )

        detection = read(declaration, {"data": [{"users": [{"login": "alice"}]}]})

        assert detection.state is FindingState.FOUND


# ----------------------------------------------------- a record with an absence marker


MARKED = platform(
    detection="json_absent_marker",
    identifier_path=("query", "users", "0"),
    identifier_field="name",
    absent_marker_path=("query", "users", "0", "missing"),
)


class TestAbsentMarker:
    def test_the_platforms_own_marker_is_a_documented_absence(self) -> None:
        detection = read(MARKED, {"query": {"users": [{"name": "alice", "missing": ""}]}})

        assert detection.state is FindingState.NOT_FOUND
        assert detection.detail["absence"] == "absent_marker_present"

    def test_no_marker_and_a_matching_name_is_found(self) -> None:
        detection = read(MARKED, {"query": {"users": [{"name": "alice", "userid": 7}]}})

        assert detection.state is FindingState.FOUND

    def test_no_marker_and_another_name_is_not_a_hit(self) -> None:
        detection = read(MARKED, {"query": {"users": [{"name": "bob"}]}})

        assert detection.state is FindingState.UNKNOWN
        assert detection.detail["identifier_matched"] is False

    def test_no_record_at_all_is_unknown(self) -> None:
        detection = read(MARKED, {"query": {}})

        assert detection.state is FindingState.UNKNOWN
        assert detection.detail["error_class"] == "missing_identifier"

    def test_a_body_that_is_not_an_object_is_unknown(self) -> None:
        detection = read(MARKED, ["alice"])

        assert detection.state is FindingState.UNKNOWN
        assert detection.detail["error_class"] == "shape_mismatch"


# ------------------------------------------------------------- the declaration


class TestDeclaration:
    def test_the_marker_shape_needs_a_path(self) -> None:
        with pytest.raises(ValueError, match="absent_marker_path"):
            platform(detection="json_absent_marker", identifier_field="name")

    def test_the_marker_shape_needs_an_identifier_field(self) -> None:
        with pytest.raises(ValueError, match="identifier_field"):
            platform(
                detection="json_absent_marker",
                identifier_field=None,
                absent_marker_path=("missing",),
            )

    def test_another_shape_cannot_carry_a_marker_path(self) -> None:
        with pytest.raises(ValueError, match="only 'json_absent_marker'"):
            platform(absent_marker_path=("missing",))

    def test_the_marker_path_is_part_of_the_rule_fingerprint(self) -> None:
        other = platform(
            detection="json_absent_marker",
            identifier_field="name",
            absent_marker_path=("gone",),
        )

        assert other.rule_fingerprint != MARKED.rule_fingerprint
