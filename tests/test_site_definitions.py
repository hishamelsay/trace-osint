"""Site definitions read from JSON: what loads, and what is refused.

The module this covers was added without a test, and its promise is a safety promise:
a definition that cannot be read is skipped, never repaired, and nothing is inherited
from another platform. Each test below holds one of those promises, including the two
that used to fail silently - a field inherited from the first Python entry, and a typo
that was warned about and then ignored.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.collectors.models import Platform
from app.collectors.site_definitions import DEFAULT_DEFINITIONS, ENV, load, parse

#: Every field the dataclass declares no default for. A definition has to spell these
#: out, because there is no safe value this module could invent for them.
REQUIRED = {
    "name": "example",
    "category": "community",
    "api_template": "https://example.com/api/users/{value}",
    "profile_template": "https://example.com/{value}",
    "detection": "json_object",
    "identifier_field": "username",
    "policy_url": "https://example.com/terms",
    "policy_note": "Public endpoint, no key, ordinary requests allowed.",
    "rate_limit_note": "Not published.",
    "base_url": "https://example.com",
}


def entry(**overrides: Any) -> dict[str, Any]:
    return {**REQUIRED, **overrides}


def names(platforms: tuple[Platform, ...]) -> list[str]:
    return [platform.name for platform in platforms]


class TestLoad:
    def test_no_variable_reads_the_shipped_catalog(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A clean checkout reads the reviewed catalog without any setup step."""
        monkeypatch.delenv(ENV, raising=False)

        loaded = load()

        assert loaded, "the shipped catalog must load with no variable set"
        assert loaded == load(str(DEFAULT_DEFINITIONS))

    def test_an_empty_variable_means_no_imported_platforms(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An operator can still ask for the built-ins alone, and that is explicit."""
        monkeypatch.setenv(ENV, "")

        assert load() == ()

    def test_an_unreadable_file_adds_nothing(self, tmp_path: Path) -> None:
        assert load(str(tmp_path / "absent.json")) == ()

    def test_a_payload_that_is_not_a_list_adds_nothing(self, tmp_path: Path) -> None:
        target = tmp_path / "definitions.json"
        target.write_text(json.dumps({"platforms": "nope"}), encoding="utf-8")

        assert load(str(target)) == ()

    def test_an_object_with_a_platforms_list_is_read(self, tmp_path: Path) -> None:
        target = tmp_path / "definitions.json"
        target.write_text(json.dumps({"platforms": [entry()]}), encoding="utf-8")

        assert names(load(str(target))) == ["example"]

    def test_the_variable_names_the_file(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        target = tmp_path / "definitions.json"
        target.write_text(json.dumps([entry()]), encoding="utf-8")
        monkeypatch.setenv(ENV, str(target))

        assert names(load()) == ["example"]


class TestOneDefinition:
    def test_a_complete_entry_loads(self) -> None:
        (platform,) = parse([entry()])

        assert platform.name == "example"
        assert platform.api_template == "https://example.com/api/users/{value}"
        assert platform.identifier_field == "username"
        assert platform.detection == "json_object"

    def test_a_definition_from_a_file_is_never_enabled_by_default(self) -> None:
        (platform,) = parse([entry()])

        assert platform.enabled_by_default is False

    def test_a_list_becomes_the_tuple_the_dataclass_declares(self) -> None:
        (platform,) = parse([entry(target_kinds=["username", "email"])])

        assert platform.target_kinds == ("username", "email")

    def test_a_nested_list_becomes_a_tuple_of_tuples(self) -> None:
        (platform,) = parse(
            [entry(absent_body_fields=[["status", "not found"]])]
        )

        assert platform.absent_body_fields == (("status", "not found"),)


class TestRefusals:
    def test_a_missing_required_field_refuses_the_entry(self) -> None:
        incomplete = entry()
        del incomplete["policy_url"]

        assert parse([incomplete]) == ()

    def test_a_field_this_build_does_not_read_refuses_the_entry(self) -> None:
        assert parse([entry(found_if="username")]) == ()

    def test_a_field_is_not_inherited_from_the_first_platform(self) -> None:
        """The failure this module was written to avoid.

        `identifier_field` has no default in the dataclass, so an entry that leaves it
        out has nothing to inherit: it is refused, not given github's value.
        """
        incomplete = entry()
        del incomplete["identifier_field"]

        assert parse([incomplete]) == ()

    def test_html_status_is_refused_without_its_own_capture(self) -> None:
        """github's capture is not this platform's evidence."""
        refused = parse([entry(detection="html_status")])

        assert refused == ()

    def test_html_status_loads_once_it_carries_its_own_capture(self) -> None:
        capture = "Captured 2026-12-06: /u/example answered 200 and /u/zz9x8q7w6v5u4t3s answered 404."
        (platform,) = parse(
            [entry(detection="html_status", status_discriminator_capture=capture)]
        )

        assert platform.status_discriminator_capture == capture

    def test_an_entry_asking_to_be_enabled_is_refused(self) -> None:
        assert parse([entry(enabled_by_default=True)]) == ()

    def test_an_unsupported_detection_is_refused(self) -> None:
        assert parse([entry(detection="page")]) == ()

    def test_a_value_of_the_wrong_shape_is_refused(self) -> None:
        assert parse([entry(target_kinds="username")]) == ()

    def test_one_bad_entry_does_not_take_the_others_with_it(self) -> None:
        good = entry(name="good")
        bad = entry(name="bad", detection="page")

        assert names(parse([good, bad])) == ["good"]

    def test_a_non_object_entry_is_skipped(self) -> None:
        assert names(parse([entry(), "nope", 7])) == ["example"]


def test_a_status_only_definition_may_leave_the_identifier_field_empty() -> None:
    """The status-only shape reads the status, so it has no identifier field to name."""
    entry = {
        "name": "example",
        "category": "other",
        "api_template": "https://example.test/{value}",
        "profile_template": "https://example.test/{value}",
        "base_url": "https://example.test",
        "detection": "html_status",
        "identifier_field": "",
        "status_discriminator_capture": "captured 2026-12-06: a handle that exists answered 200 and one that cannot answered 404",
        "absent_http_statuses": [404],
        "policy_url": "https://example.test/robots.txt",
        "policy_note": "robots.txt permits this path",
        "rate_limit_note": "one request per handle",
        "enabled_by_default": False,
        "disabled_reason": "terms not reviewed",
    }

    platforms = parse([entry])

    assert [platform.name for platform in platforms] == ["example"]
    assert platforms[0].identifier_field == ""
