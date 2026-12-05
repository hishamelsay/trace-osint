"""The route control: does a bogus URL answer the way a missing account does?

The wave-2 rule is the existing path plus a bogus segment with the query dropped.
The recorded probes did not all follow it - most packs renamed a path segment
instead, which answers a different question - so the control was re-captured for
the platforms whose recorded probe did not conform, beside a fresh absent answer.

These tests pin the comparison itself, and pin that a re-captured control wins over
the value a pack recorded.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_wave_verdicts.py"


def _script():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("build_wave_verdicts_routes", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def capture(*, route_status, route_type, route_body, absent_status, absent_type, absent_body,
            absent_url="https://api.example.com/users/zq7xk3vw9trp2mhd") -> dict[str, Any]:
    return {
        "route_url": "https://api.example.com/users/alice/zz-no-such-route-48129",
        "absent_url": absent_url,
        "route": {"status": route_status, "content_type": route_type, "body": route_body},
        "absent": {"status": absent_status, "content_type": absent_type, "body": absent_body},
    }


def row(**overrides: Any) -> dict[str, Any]:
    base = {
        "platform": "example",
        "distinguishes": True,
        "route_matches_absent": False,
        "absent_shape": {
            "content_type_family": "application/json",
            "http_status": 404,
            "leaf_paths": {"$.message": "no such user"},
        },
        "existing_probe": {"url": "https://api.example.com/users/alice", "status": 200,
                           "content_type": "application/json"},
        "absent_probe": {"url": "https://api.example.com/users/zq7xk3vw9trp2mhd", "status": 404,
                         "content_type": "application/json"},
        "route_probe": {"url": "https://api.example.com/userz/zq7xk3vw9trp2mhd"},
    }
    base.update(overrides)
    return base


def test_an_identical_json_answer_on_the_bogus_route_matches_the_absence() -> None:
    module = _script()
    entry = capture(route_status=404, route_type="application/json",
                    route_body='{"error": "Not Found"}',
                    absent_status=404, absent_type="application/json",
                    absent_body='{"error": "Not Found"}')

    assert module.route_matches_absent(entry) is True


def test_a_different_json_answer_on_the_bogus_route_is_a_usable_control() -> None:
    module = _script()
    entry = capture(route_status=404, route_type="application/json",
                    route_body='{"error": "no such endpoint"}',
                    absent_status=404, absent_type="application/json",
                    absent_body='{"error": "no such user"}')

    assert module.route_matches_absent(entry) is False


def test_two_pages_of_the_same_status_are_the_same_answer() -> None:
    """A page is not a shape: two 404s of the same type cannot be told apart."""
    module = _script()
    entry = capture(route_status=404, route_type="text/html; charset=utf-8",
                    route_body="<html>not found</html>",
                    absent_status=404, absent_type="text/html; charset=utf-8",
                    absent_body="<html>page not found</html>")

    assert module.route_matches_absent(entry) is True


def test_a_different_status_on_the_bogus_route_is_a_usable_control() -> None:
    module = _script()
    entry = capture(route_status=400, route_type="application/json",
                    route_body='{"error": "bad method"}',
                    absent_status=200, absent_type="application/json",
                    absent_body='{"items": []}')

    assert module.route_matches_absent(entry) is False


def test_the_identifier_echoed_in_the_body_does_not_make_two_answers_differ() -> None:
    """Bitbucket names the identifier it could not find; that is the same answer."""
    module = _script()
    entry = capture(route_status=404, route_type="application/json",
                    route_body='{"error": "No workspace with identifier \'zz-no-such-route-48129\'."}',
                    absent_status=404, absent_type="application/json",
                    absent_body='{"error": "No workspace with identifier \'zq7xk3vw9trp2mhd\'."}')

    assert module.route_matches_absent(entry) is True


def test_a_recaptured_control_wins_over_the_pack_value() -> None:
    """The pack said the route matched; the documented construction says it does not."""
    module = _script()
    routes = {"example": capture(route_status=404, route_type="application/json",
                                 route_body='{"error": "no such endpoint"}',
                                 absent_status=404, absent_type="application/json",
                                 absent_body='{"error": "no such user"}')}
    candidate = row(route_matches_absent=True)

    matches, construction = module.route_control(candidate, routes)

    assert matches is False
    assert "documented construction" in construction
    tier, reason = module.classify(candidate, {"example": {"body": '{"username": "alice"}'}}, routes)
    assert tier == "A", reason


def test_without_a_recapture_the_pack_value_stands_and_says_so() -> None:
    module = _script()
    matches, construction = module.route_control(row(route_matches_absent=True), {})

    assert matches is True
    assert "renamed a path segment" in construction
