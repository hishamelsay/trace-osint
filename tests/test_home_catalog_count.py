"""The home page counts the catalog it can actually contact.

The counter used to read ``PLATFORMS``, the fourteen built-in username platforms, while
the engine held the imported definitions too. A page that undercounts its own catalog is
the same kind of wrong number as one that overcounts it, so the count is taken from the
catalog objects and the enabled number from the last self-check as well as from what ships
enabled.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from app.collectors.registry import ALL_PLATFORMS
from app.web import pages as pages_module
from app.web.pages import _catalog

USERNAME = [platform for platform in ALL_PLATFORMS if "username" in platform.target_kinds]


def _report(tmp_path, verdicts: dict[str, str]):
    path = tmp_path / "selfcheck.json"
    path.write_text(
        json.dumps(
            {
                "health": {},
                "platforms": [
                    {"platform": name, "verdict": verdict} for name, verdict in verdicts.items()
                ],
            }
        ),
        encoding="utf-8",
    )
    return SimpleNamespace(selfcheck_report_path=str(path))


def test_the_catalog_count_is_the_whole_catalog_not_the_built_ins(tmp_path):
    catalog = _catalog([], _report(tmp_path, {}))
    assert catalog["username_catalog"] == len(USERNAME)
    assert catalog["username_catalog"] >= 14


def test_a_verified_and_allowed_platform_is_counted_as_enabled(tmp_path, monkeypatch):
    shipped = sum(1 for platform in USERNAME if platform.enabled_by_default)
    imported = next(platform for platform in USERNAME if not platform.enabled_by_default)
    monkeypatch.setattr(pages_module, "_policy_classes", lambda: {imported.name.lower(): "allow"})

    without = _catalog([], _report(tmp_path, {}))
    assert without["username_enabled"] == shipped

    with_one = _catalog([], _report(tmp_path, {imported.name: "verified"}))
    assert with_one["username_enabled"] == shipped + 1


def test_a_platform_the_check_rejected_is_not_counted_as_enabled(tmp_path):
    shipped = sum(1 for platform in USERNAME if platform.enabled_by_default)
    imported = next(platform for platform in USERNAME if not platform.enabled_by_default)
    for verdict in ("failed", "blocked", "no_fixture"):
        catalog = _catalog([], _report(tmp_path, {imported.name: verdict}))
        assert catalog["username_enabled"] == shipped


def test_without_a_report_the_page_still_counts_what_ships_enabled():
    catalog = _catalog([], None)
    assert catalog["username_enabled"] == sum(
        1 for platform in USERNAME if platform.enabled_by_default
    )


def test_a_verified_platform_whose_terms_say_no_stays_off(monkeypatch, tmp_path):
    """The self-check is one gate; the platform's own terms are the other."""
    shipped = sum(1 for platform in USERNAME if platform.enabled_by_default)
    imported = next(platform for platform in USERNAME if not platform.enabled_by_default)
    report = _report(tmp_path, {imported.name: "verified"})

    monkeypatch.setattr(pages_module, "_policy_classes", lambda: {imported.name.lower(): "deny"})
    assert _catalog([], report)["username_enabled"] == shipped

    monkeypatch.setattr(pages_module, "_policy_classes", lambda: {imported.name.lower(): "unknown"})
    assert _catalog([], report)["username_enabled"] == shipped

    monkeypatch.setattr(pages_module, "_policy_classes", lambda: {imported.name.lower(): "allow"})
    assert _catalog([], report)["username_enabled"] == shipped + 1
