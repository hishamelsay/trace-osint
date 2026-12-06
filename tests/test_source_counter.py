"""The picker and the strip count the same sources, and the line names the difference.

The home page listed "all 113" sources while the strip said a scan asks 112. Both were
true: the picker lists every enabled source, and one of them, Gravatar, answers an email
address rather than a handle. Two numbers for one idea on one page is what a reader sees
as a contradiction, so the line now names both, and this test holds each number to the
code that computes it: the picker's count to the enabled rows the page is given, the
scan's count to the same catalog the strip prints, and the gap to the sources that do
not answer a username.
"""

from __future__ import annotations

import re

import pytest
from httpx import AsyncClient

from app.collectors.registry import ALL_PLATFORMS
from app.web.i18n import catalogue
from app.web.pages import _catalog

USERNAME = [platform for platform in ALL_PLATFORMS if "username" in platform.target_kinds]
SUMMARY = re.compile(r"<summary>(.*?)</summary>", re.S)


def _picker(html: str) -> str:
    """The summary block that holds the platform counter, not the first summary on the page."""
    for block in SUMMARY.findall(html):
        if "plats-count" in block:
            return block
    raise AssertionError("the page has no platform counter")
COUNTS = re.compile(r"all (\d+).*?(\d+) of them answer a username", re.S)
AR_COUNTS = re.compile(r"الكل \((\d+)\).*?(\d+) بيجاوبوا على يوزرنيم", re.S)


@pytest.mark.asyncio
async def test_the_picker_count_and_the_scan_count_come_from_the_code(client: AsyncClient, app):
    """The picker counts the enabled rows; the scan count is the catalog's own."""
    catalog = _catalog([], app.state.settings)
    page = await client.get("/?lang=en")
    summary = _picker(page.text)

    match = COUNTS.search(summary)
    assert match, f"the summary does not name both numbers: {summary!r}"
    listed, asked = int(match.group(1)), int(match.group(2))

    async with app.state.db.transaction() as session:
        from app.db.repositories import SourceRepository

        enabled = [row for row in await SourceRepository(session).list() if row.enabled]

    assert listed == len(enabled), "the picker must count the sources it lists"
    assert asked == catalog["username_contactable"], (
        "the scan count must be the number the strip prints"
    )
    assert listed - asked == len([row for row in enabled if row.name not in _username_names()])


@pytest.mark.asyncio
async def test_the_arabic_line_names_the_same_two_numbers(client: AsyncClient, app):
    catalog = _catalog([], app.state.settings)
    page = await client.get("/?lang=ar")
    summary = _picker(page.text)
    match = AR_COUNTS.search(summary)
    assert match, f"the Arabic summary does not name both numbers: {summary!r}"
    assert int(match.group(2)) == catalog["username_contactable"]


def test_both_labels_say_what_the_second_number_counts():
    for language, word in (("ar", "يوزرنيم"), ("en", "username")):
        label = catalogue(language)["strings"]["home_platforms_sel_html"]
        assert "{count}" in label and "{asked}" in label
        assert word in label, f"{language} does not say which sources the second number counts"


def _username_names() -> set[str]:
    return {platform.name for platform in USERNAME}
