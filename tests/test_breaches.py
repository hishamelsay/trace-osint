"""XposedOrNot breach lookup: malformed refused first, the body decides, the cache holds."""

from __future__ import annotations

import json

import pytest

from app.results.breaches import (
    FOUND,
    NOT_FOUND,
    UNKNOWN,
    BreachChecker,
    is_valid_email,
    parse_check_body,
)
from app.results.email import email_panel
from app.results.report_view import _email_rows
from app.web.i18n import catalogue

CLEAN = json.dumps({"Error": "Not found", "email": None})
HIT = json.dumps({"breaches": [["Adobe", "Trello"]], "email": "a@b.co"})
LIST = json.dumps(
    {
        "status": "success",
        "exposedBreaches": [
            {"breachID": "Adobe", "breachedDate": "2013-10-04T00:00:00+00:00"},
            {"breachID": "Trello", "breachedDate": "2024-01-16T00:00:00+00:00"},
        ],
    }
)


class Recorder:
    def __init__(self, check=(200, CLEAN), catalog=(200, LIST)):
        self.urls: list[str] = []
        self.check, self.catalog = check, catalog

    async def __call__(self, url: str):
        self.urls.append(url)
        return self.catalog if url.endswith("/v1/breaches") else self.check


async def _nosleep(_):
    return None


def checker(rec, **kw):
    return BreachChecker(rec, sleep=_nosleep, **kw)


@pytest.mark.parametrize("bad", ["", "nope", "a@b", "a b@c.com", "a@@c.com", "a..b@c.com", "@c.com", "a@c.", "x" * 70 + "@c.com"])
@pytest.mark.asyncio
async def test_malformed_is_refused_before_any_call(bad):
    rec = Recorder()
    block = await checker(rec).check(bad)
    assert block["state"] == UNKNOWN and rec.urls == []
    assert not is_valid_email(bad)


def test_clean_body_with_status_200_is_not_found_and_a_list_is_found():
    assert parse_check_body(200, CLEAN) == (NOT_FOUND, [])
    assert parse_check_body(200, HIT) == (FOUND, ["Adobe", "Trello"])
    assert parse_check_body(404, CLEAN)[0] == NOT_FOUND
    for status, body in ((429, CLEAN), (503, ""), (200, "<html>"), (200, "{}"), (200, '{"breaches": []}')):
        assert parse_check_body(status, body)[0] == UNKNOWN


@pytest.mark.asyncio
async def test_found_has_names_and_dates_and_not_found_says_so():
    hit = await checker(Recorder(check=(200, HIT))).check("A@B.co")
    assert hit["state"] == FOUND and hit["count"] == 2
    assert [(i["name"], i["date"]) for i in hit["items"]] == [("Adobe", "2013-10-04"), ("Trello", "2024-01-16")]
    clean = await checker(Recorder()).check("a@b.co")
    assert clean["state"] == NOT_FOUND and clean["count"] is None
    for language in ("ar", "en"):
        assert catalogue(language)["strings"]["email_breach_not_found"]
    assert catalogue("ar")["strings"]["email_breach_not_found"] == "مفيش تسريبات معروفة"


@pytest.mark.asyncio
async def test_cache_means_one_request_per_address_and_no_retry_on_failure():
    rec = Recorder()
    c = checker(rec)
    await c.check("a@b.co")
    await c.check("A@B.CO")
    assert len([u for u in rec.urls if "check-email" in u]) == 1
    bad = Recorder(check=(429, ""))
    c2 = checker(bad)
    assert (await c2.check("z@b.co"))["state"] == UNKNOWN
    assert len(bad.urls) == 1


@pytest.mark.asyncio
async def test_session_cap_stops_asking_and_reports_could_not_check():
    rec = Recorder()
    c = checker(rec, hour_cap=2)
    for n in range(5):
        block = await c.check(f"u{n}@b.co")
    assert len(rec.urls) == 2 and block["state"] == UNKNOWN


@pytest.mark.asyncio
async def test_panel_and_report_rows_carry_the_section():
    panel = await email_panel(
        "a@b.co",
        resolve=_mx,
        resolve_text=_txt,
        fetch=_rdap,
        breach_check=checker(Recorder(check=(200, HIT))).check,
    )
    rows = [r for r in _email_rows(panel) if r["label_key"] == "email_breaches"]
    assert rows and rows[0]["state_key"] == "email_breach_found" and rows[0]["value"] == "2"
    assert "Adobe (2013-10-04)" in rows[0]["extra"]


async def _mx(domain):
    return []


async def _txt(name):
    return []


async def _rdap(url):
    return 404, ""
