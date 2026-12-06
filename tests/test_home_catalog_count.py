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


def test_a_verified_platform_is_enabled_and_its_restriction_is_counted(monkeypatch, tmp_path):
    """The user enabled every verified site; the ones whose terms said no are counted."""
    shipped = sum(1 for platform in USERNAME if platform.enabled_by_default)
    imported = next(platform for platform in USERNAME if not platform.enabled_by_default)
    report = _report(tmp_path, {imported.name: "verified"})

    for klass, warned in (("deny", 1), ("unknown", 1), ("allow", 0)):
        monkeypatch.setattr(pages_module, "_policy_classes", lambda k=klass: {imported.name.lower(): k})
        catalog = _catalog([], report)
        assert catalog["username_enabled"] == shipped + 1
        assert catalog["username_policy_warned"] == warned


def test_the_counts_line_prints_the_numbers_the_code_computes(tmp_path):
    """The muted line above the headline is counted from the catalog, never typed in."""
    page = open("app/web/templates/home.html", encoding="utf-8").read()
    line = page.split('class="strip', 1)[1].split("</div>\n  </div>", 1)[0]
    for source in ("catalog.username_contactable", "catalog.username_verified", "catalog.username_catalog"):
        assert source in line, f"{source} is not what the counts line prints"


def test_the_landing_page_is_sparse_and_the_method_page_holds_the_rest(tmp_path):
    """A landing page that reads like documentation is not a landing page."""
    home = open("app/web/templates/home.html", encoding="utf-8").read()
    method = open("app/web/templates/method.html", encoding="utf-8").read()
    # The landing page keeps a four-card "how it works" strip; the method page holds the
    # explanations, the state definitions, the census and the ethics section.
    for moved in ('id="method"', 'id="ethics"', "home_census_note", "home_lead"):
        assert moved not in home, f"{moved} still on the landing page"
    for kept in ('id="how"', 'id="ethics"', "home_census_note"):
        assert kept in method, f"{kept} did not move to the method page"
    # Four how-it-works cards, one field, one counts line: nothing else competes.
    assert home.count("<div><svg") == 4
    assert home.count('class="strip strip-3"') == 1
