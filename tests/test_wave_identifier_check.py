"""The tier-A identifier check: a pinned shape must be tied to a named account.

Criterion 2 and the Phase 3.2 rule both require that the existing record names the
identifier that was probed. Without it a pinnable absent body proves only that the
platform has a JSON error shape, not that a missing account produces it.

The check is decided from the full existing body in ``existing-bodies.json``. These
tests pin both directions: a record that names the identifier admits the platform,
and a record that does not - or one that was never captured - excludes it, whatever
else it passes.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_wave_verdicts.py"


def _script():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("build_wave_verdicts", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def row(*, url: str, platform: str = "example") -> dict[str, Any]:
    """One candidate row with everything a pinnable shape needs."""
    return {
        "platform": platform,
        "distinguishes": True,
        "route_matches_absent": False,
        "absent_shape": {
            "content_type_family": "application/json",
            "http_status": 404,
            "leaf_paths": {"$.message": "no such user"},
        },
        "existing_probe": {"url": url, "status": 200, "content_type": "application/json"},
        "absent_probe": {"url": url + "zz", "status": 404, "content_type": "application/json"},
    }


def test_a_record_that_names_the_identifier_is_tier_a() -> None:
    module = _script()
    bodies = {"example": {"body": '{"id": 7, "username": "alice"}'}}

    tier, reason = module.classify(row(url="https://api.example.com/users/alice"), bodies)

    assert tier == "A"
    assert "$.username" in reason


def test_a_record_that_names_nobody_is_not_tier_a() -> None:
    """The shape is pinned and the route differs; only the identifier is missing."""
    module = _script()
    bodies = {"example": {"body": '{"id": 7, "username": "someone-else"}'}}

    tier, reason = module.classify(row(url="https://api.example.com/users/alice"), bodies)

    assert tier == "excluded"
    assert "cannot be shown to name the identifier" in reason
    assert "'alice'" in reason


def test_a_platform_with_no_captured_body_is_not_tier_a() -> None:
    """An unanswered question is not a pass: the snippet in candidates.json is truncated."""
    module = _script()

    tier, reason = module.classify(row(url="https://api.example.com/users/alice"), {})

    assert tier == "excluded"
    assert "no full existing body was captured" in reason


def test_a_numeric_identifier_is_matched_as_a_number() -> None:
    """A platform keyed by an id answers with the id as a number, not a string."""
    module = _script()
    bodies = {"example": {"body": '{"items": [{"account_id": 3, "display_name": "Jarrod"}]}'}}

    tier, reason = module.classify(row(url="https://api.example.com/users/3"), bodies)

    assert tier == "A"
    assert "$.items[0].account_id" in reason


def test_the_catalog_evidence_admits_every_platform_it_claims() -> None:
    """Run the real check over the real evidence: nothing is admitted on a guess."""
    module = _script()
    import json

    payload = json.loads((ROOT / "phase3-evidence/phase35/candidates.json").read_text())
    bodies = module.load_bodies()
    assert bodies, "existing-bodies.json is missing, so no tier A can be granted"

    for candidate in payload["rows"]:
        tier, reason = module.classify(candidate, bodies)
        if tier != "A":
            continue
        identifier, _source = module._probed_identifier(candidate["existing_probe"]["url"])
        names, path = module._names_identifier(bodies[candidate["platform"]]["body"], identifier)
        assert names, f"{candidate['platform']} was admitted without naming its identifier"
        assert path in reason, candidate["platform"]


def test_an_unanswered_earlier_objection_holds_a_platform() -> None:
    """bitbucket's probes look clean; the objection behind it was never answered."""
    module = _script()
    bodies = {"bitbucket": {"body": '{"type": "workspace", "name": "atlassian", "slug": "atlassian"}'}}
    candidate = {
        "platform": "bitbucket",
        "distinguishes": True,
        "route_matches_absent": False,
        "absent_shape": {
            "content_type_family": "application/json",
            "http_status": 404,
            "leaf_paths": {"$.type": "error"},
        },
        "existing_probe": {"url": "https://api.bitbucket.org/2.0/workspaces/atlassian", "status": 200,
                           "content_type": "application/json"},
        "absent_probe": {"url": "https://api.bitbucket.org/2.0/workspaces/zq7xk3vw9trp2mhd",
                         "status": 404, "content_type": "application/json"},
        "route_probe": {"url": "https://api.bitbucket.org/2.0/workspaces/atlassian/zz"},
    }

    tier, reason = module.classify(candidate, bodies, {})

    assert tier == "excluded"
    assert "workspaces endpoint" in reason
