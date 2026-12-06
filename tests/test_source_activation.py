"""Activation is the intersection of two questions, and neither one alone is enough.

The self-check says whether a platform's detection works. It says nothing about whether
that platform's own terms allow automated fetching. The terms review answers the second
question per site, so a verified platform whose terms say no, say nothing, or were never
read stays out. These tests hold that line, and hold the page's number to what the
registration actually adds.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.collectors.activation import activation_plan
from app.collectors.bootstrap import activate_verified_sources
from app.collectors.models import Platform
from app.db.repositories import SourceRepository
from app.db.session import Database


def platform(name: str, *, enabled: bool = False) -> Platform:
    return Platform(
        name=name,
        category="code",
        api_template=f"https://{name}.example/api/{{value}}",
        profile_template=f"https://{name}.example/{{value}}",
        detection="json_object",
        identifier_field="login",
        policy_url=f"https://{name}.example/terms",
        policy_note="reviewed for the test",
        rate_limit_note="no published limit",
        base_url=f"https://{name}.example",
        target_kinds=("username",),
        enabled_by_default=enabled,
    )


SHIPPED = platform("shipped", enabled=True)
ALLOWED = platform("allowed")
DENIED = platform("denied")
UNKNOWN = platform("unknown")
UNREVIEWED = platform("unreviewed")
UNVERIFIED = platform("unverified")

PLATFORMS = (SHIPPED, ALLOWED, DENIED, UNKNOWN, UNREVIEWED, UNVERIFIED)
VERDICTS = {
    "shipped": "verified",
    "allowed": "verified",
    "denied": "verified",
    "unknown": "verified",
    "unreviewed": "verified",
    "unverified": "failed",
}
CLASSES = {"shipped": "allow", "allowed": "allow", "denied": "deny", "unknown": "unknown"}
#: Every platform's robots.txt permits the path, so this dict isolates the terms question.
ROBOTS = {platform.name: "allowed" for platform in PLATFORMS}


def test_only_verified_and_allowed_platforms_activate():
    plan = activation_plan(PLATFORMS, VERDICTS, CLASSES, ROBOTS)
    assert [p.name for p in plan["added"]] == ["allowed"]
    assert plan["total"] == 2


def test_a_denied_platform_stays_out_although_its_detection_works():
    plan = activation_plan(PLATFORMS, VERDICTS, CLASSES, ROBOTS)
    assert "denied" in plan["reasons"]["deny"]
    assert "denied" not in [p.name for p in plan["activate"]]


def test_an_unknown_class_stays_out():
    """'Nobody read the terms' is not permission."""
    plan = activation_plan(PLATFORMS, VERDICTS, CLASSES, ROBOTS)
    assert "unknown" in plan["reasons"]["unknown"]


def test_a_platform_nobody_reviewed_stays_out():
    plan = activation_plan(PLATFORMS, VERDICTS, CLASSES, ROBOTS)
    assert "unreviewed" in plan["reasons"]["unreviewed"]


def test_a_platform_the_check_did_not_verify_stays_out_even_when_allowed():
    plan = activation_plan(
        PLATFORMS, {**VERDICTS, "unverified": "verified"}, {**CLASSES, "unverified": "allow"}, ROBOTS
    )
    assert "unverified" in [p.name for p in plan["added"]]
    plan = activation_plan(PLATFORMS, VERDICTS, {**CLASSES, "unverified": "allow"}, ROBOTS)
    assert "unverified" in plan["reasons"]["unverified"]


def test_every_platform_that_stays_out_is_counted_with_its_reason():
    plan = activation_plan(PLATFORMS, VERDICTS, CLASSES, ROBOTS)
    counts = plan["counts"]
    # Six platforms: one ships enabled, one is added, four stay out for four reasons.
    assert counts["deny"] + counts["unknown"] + counts["unreviewed"] + counts["unverified"] == 4
    assert counts["added"] == 1


@pytest.mark.asyncio
async def test_activation_registers_only_the_allowed_rows_and_is_idempotent(db: Database):
    first = await activate_verified_sources(
        db, platforms=PLATFORMS, verdicts=VERDICTS, classes=CLASSES, robots=ROBOTS
    )
    second = await activate_verified_sources(
        db, platforms=PLATFORMS, verdicts=VERDICTS, classes=CLASSES, robots=ROBOTS
    )
    assert first == ("allowed",)
    assert second == ("allowed",)
    async with db.transaction() as session:
        repository = SourceRepository(session)
        names = {row.name for row in await repository.list()}
    assert "allowed" in names
    for name in ("denied", "unknown", "unreviewed", "unverified"):
        assert name not in names


@pytest.mark.asyncio
async def test_without_a_report_nothing_is_activated(db: Database):
    assert (
        await activate_verified_sources(
            db, platforms=PLATFORMS, verdicts={}, classes=CLASSES, robots=ROBOTS
        )
        == ()
    )


def test_the_page_count_is_the_registration_count(monkeypatch):
    """The number on the strip is what startup would register, not a second guess."""
    from app.web import pages as pages_module

    monkeypatch.setattr(pages_module, "registrable_platforms", lambda platforms: (SHIPPED,))
    monkeypatch.setattr(pages_module, "ALL_PLATFORMS", PLATFORMS)
    monkeypatch.setattr(pages_module, "activation_plan", activation_plan)
    monkeypatch.setattr(pages_module, "verdict_map", lambda path: VERDICTS)
    monkeypatch.setattr(pages_module, "_policy_classes", lambda: CLASSES)
    monkeypatch.setattr(pages_module, "read_robots", lambda: ROBOTS)

    on = pages_module._catalog([], SimpleNamespace(selfcheck_report_path="x", activate_verified_sources=True))
    off = pages_module._catalog([], SimpleNamespace(selfcheck_report_path="x", activate_verified_sources=False))
    assert on["username_contactable"] == 2
    assert off["username_contactable"] == 1


def test_a_path_robots_disallows_stays_out_however_allowed_the_terms_are():
    """A verified platform whose robots.txt forbids the path is not requested."""
    robots = dict(ROBOTS)
    robots["allowed"] = "disallowed"
    plan = activation_plan(PLATFORMS, VERDICTS, CLASSES, robots)
    assert "allowed" not in [platform.name for platform in plan["added"]]
    assert "allowed" in plan["reasons"]["robots"]


def test_a_platform_robots_never_answered_for_stays_out():
    """No robots answer is not permission: the site was never asked."""
    robots = dict(ROBOTS)
    robots.pop("allowed")
    plan = activation_plan(PLATFORMS, VERDICTS, CLASSES, robots)
    assert "allowed" in plan["reasons"]["robots_unreviewed"]
    assert "allowed" not in [platform.name for platform in plan["added"]]
