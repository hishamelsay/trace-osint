"""The three numbers a reader sees mean three different things.

"Enabled" was one number doing two jobs: the home page printed it under "sites that
work" and it counted every platform the self-check had verified, while a run contacts
far fewer, because the engine plans only against enabled source rows and startup
registers only the platforms the catalog ships enabled. A page that promises more than
it does is the same kind of wrong number as one that undercounts its catalog, so the
strip now prints the catalog total, the platforms a run actually asks, and the verified
count separately, each counted from the code that decides it.
"""

from __future__ import annotations

import html as html_module
import re

import pytest
from httpx import AsyncClient
from types import SimpleNamespace

from app.collectors.bootstrap import registrable_platforms
from app.collectors.registry import ALL_PLATFORMS
from app.web.i18n import catalogue
from app.web.pages import _catalog

USERNAME = [platform for platform in ALL_PLATFORMS if "username" in platform.target_kinds]
STRIP_ITEM = re.compile(r'<div role="listitem"><b>(.*?)</b><span>([^<]*)</span></div>')


def _strip(html: str) -> list[tuple[int, str]]:
    block = html.split('class="strip', 1)[1].split("<hr", 1)[0]
    return [
        (html_module.unescape(number).strip(), html_module.unescape(label))
        for number, label in STRIP_ITEM.findall(block)
    ]


def _shown(value: int | None) -> str:
    """What the strip prints for a count: the number, or a dash when it is unknown."""
    return "—" if value is None else str(value)


def test_the_strip_separates_the_catalog_the_scan_and_the_verification():
    """Three numbers, three names, and the old shared label is gone."""
    home = open("app/web/templates/home.html", encoding="utf-8").read()
    block = home.split('class="strip', 1)[1].split("<hr", 1)[0]
    for source in (
        "catalog.username_contactable",
        "catalog.username_verified",
        "catalog.username_catalog",
    ):
        assert source in block, f"{source} is not one of the three numbers"
    assert "username_enabled" not in block, "the strip still prints the shared enabled count"
    assert "stat_working" not in home


def test_the_contactable_count_is_what_startup_registers(settings):
    """The number a run asks is the rows startup makes: shipped, plus what activation adds."""
    from app.collectors.activation import activation_plan, read_classes, read_robots
    from app.collectors.selfcheck import verdict_map

    catalog = _catalog([], settings)
    shipped = {
        platform.name
        for platform in registrable_platforms(ALL_PLATFORMS)
        if "username" in platform.target_kinds
    }
    plan = activation_plan(
        [platform for platform in ALL_PLATFORMS if "username" in platform.target_kinds],
        verdict_map(settings.selfcheck_report_path),
        read_classes(),
        read_robots(),
    )
    expected = shipped | {platform.name for platform in plan["added"]}
    assert catalog["username_contactable"] == len(expected)


def test_a_run_never_promises_more_than_the_catalog_holds(settings):
    catalog = _catalog([], settings)
    if catalog["username_verified"] is not None:
        assert catalog["username_verified"] <= catalog["username_catalog"]
    assert catalog["username_contactable"] <= catalog["username_catalog"]


@pytest.mark.asyncio
async def test_the_home_page_prints_the_numbers_the_code_computes(client: AsyncClient, settings):
    """What is on screen is what the code returns, not a number typed into a template."""
    catalog = _catalog([], settings)
    page = await client.get("/")
    assert page.status_code == 200
    numbers = [number for number, _ in _strip(page.text)]
    # Asked first, then verified, then the catalog: the strip answers "what does a scan
    # contact", then "what has been proved", then "how big is the file".
    assert numbers == [
        _shown(catalog["username_contactable"]),
        _shown(catalog["username_verified"]),
        _shown(catalog["username_catalog"]),
    ]


def test_the_statistics_line_prints_the_same_three_numbers_in_both_languages(settings):
    catalog = _catalog([], settings)
    for language in ("ar", "en"):
        line = catalogue(language)["strings"]["stats_catalog_line"]
        rendered = line.format(
            sites=catalog["username_catalog"],
            categories=catalog["categories"],
            queried=catalog["username_contactable"],
            verified=_shown(catalog["username_verified"]),
        )
        for number in (
            catalog["username_catalog"],
            catalog["username_contactable"],
            catalog["username_verified"],
        ):
            assert _shown(number) in rendered


def test_no_page_calls_the_verified_count_working():
    """The word is gone from both catalogues: the verified count is not a working count."""
    for language in ("ar", "en"):
        strings = catalogue(language)["strings"]
        assert "stat_working" not in strings
        assert "stat_scans_now" in strings and "stat_verified" in strings


def test_without_a_report_the_verified_count_is_unknown_not_zero(tmp_path):
    """A missing measurement is not a measurement of zero."""
    absent = SimpleNamespace(selfcheck_report_path=str(tmp_path / "absent.json"))
    catalog = _catalog([], absent)
    assert catalog["username_verified"] is None
    # What a run asks is still known: registration does not depend on the report.
    assert catalog["username_contactable"] >= 1
