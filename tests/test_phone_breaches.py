"""The phone panel's breach line: BreachDirectory on RapidAPI, and its limits.

Held here: the check is not made without a key and says so instead of saying "clean",
the answer carries breach names and never a password or a hash, a 429 and a used-up
allowance are "could not check" rather than a failure, an unreadable body is not an
absence, and the panel and the document print the same line in both languages.
"""

from __future__ import annotations

import json

import pytest
from httpx import AsyncClient

from app.collectors.identifiers import BreachDirectoryCollector, Credentials
from app.collectors.identifier_platforms import IDENTIFIER_PLATFORMS
from app.engine.models import FetchResult
from app.results.phone_breaches import (
    FOUND,
    NOT_FOUND,
    REASON_KEY_REFUSED,
    REASON_LIMIT,
    REASON_MALFORMED,
    REASON_NEED_KEY,
    UNKNOWN,
    PhoneBreachChecker,
    parse_answer,
)

NUMBER = "+201000000000"

#: One body in the shape the source answers with, including the password and hash a
#: panel must never print.
FOUND_BODY = json.dumps(
    {
        "success": True,
        "found": 2,
        "result": [
            {"password": "hunter2", "sha1": "f3bbbd66a63d4bf1747940578ec3d0103530e21d", "sources": ["LinkedIn"]},
            {"password": "letmein", "sha1": "6e4f1d0f0e0f0d0c0b0a09f8e7d6c5b4a3928170", "sources": ["Canva", "LinkedIn"]},
        ],
    }
)


def _fetch(status: int, body: str):
    calls: list[str] = []

    async def fetch(url: str, key: str) -> tuple[int, str]:
        calls.append(url)
        return status, body

    fetch.calls = calls  # type: ignore[attr-defined]
    return fetch


def _checker(**kwargs) -> PhoneBreachChecker:
    kwargs.setdefault("key", lambda: "test-key")
    return PhoneBreachChecker(**kwargs)


def _platform():
    return next(p for p in IDENTIFIER_PLATFORMS if p.name == "breachdirectory")


def _result(status: int, body: str = "") -> FetchResult:
    return FetchResult(
        url="https://breachdirectory.p.rapidapi.com/?func=auto&term=x",
        status=status,
        body=body.encode("utf-8"),
        headers={},
        attempts=1,
        elapsed_seconds=0.1,
    )


# ------------------------------------------------------------------ the check itself


async def test_without_a_key_the_check_is_not_made_and_is_not_clean() -> None:
    """No key: no request, and the answer is "could not check", never "no breaches"."""
    fetch = _fetch(200, json.dumps({"found": 0}))
    answer = await _checker(fetch=fetch, key=lambda: "").check(NUMBER)

    assert answer["state"] == UNKNOWN
    assert answer["reason_key"] == REASON_NEED_KEY
    assert answer["source"] == "BreachDirectory"
    assert fetch.calls == []


async def test_a_found_answer_carries_the_breach_names_and_no_credential() -> None:
    fetch = _fetch(200, FOUND_BODY)
    answer = await _checker(fetch=fetch).check(NUMBER)

    assert answer["state"] == FOUND
    assert [item["name"] for item in answer["items"]] == ["LinkedIn", "Canva"]
    # The source returned passwords and hashes; none of them may reach a page.
    flat = json.dumps(answer)
    assert "hunter2" not in flat and "letmein" not in flat
    assert "f3bbbd66" not in flat and "sha1" not in flat
    assert len(fetch.calls) == 1
    assert "%2B201000000000" in fetch.calls[0], "the number is sent quoted"


async def test_the_sources_own_zero_is_no_known_breaches() -> None:
    answer = await _checker(fetch=_fetch(200, json.dumps({"success": True, "found": 0}))).check(NUMBER)

    assert answer["state"] == NOT_FOUND
    assert answer["items"] == []


async def test_a_rate_limit_is_could_not_check_and_names_the_allowance() -> None:
    """The free plan allows ten requests a month: a 429 is not a clean answer."""
    answer = await _checker(fetch=_fetch(429, '{"message":"Too many requests"}')).check(NUMBER)

    assert answer["state"] == UNKNOWN
    assert answer["reason_key"] == REASON_LIMIT
    assert "phone_breach_limit" == answer["reason_key"]


async def test_a_refused_key_is_could_not_check() -> None:
    answer = await _checker(fetch=_fetch(403, "forbidden")).check(NUMBER)

    assert answer["state"] == UNKNOWN
    assert answer["reason_key"] == REASON_KEY_REFUSED


@pytest.mark.parametrize("body", ["", "not json", "[]", '{"success": true}', '{"found": "two"}'])
async def test_a_body_that_cannot_be_read_is_not_an_absence(body: str) -> None:
    answer = await _checker(fetch=_fetch(200, body)).check(NUMBER)

    assert answer["state"] == UNKNOWN
    assert answer["reason_key"] == REASON_MALFORMED


async def test_records_with_no_breach_name_are_not_read_as_found_or_clean() -> None:
    """`found` above zero with nothing nameable is neither a list nor an absence."""
    body = json.dumps({"found": 1, "result": [{"password": "x", "sha1": "y"}]})
    assert parse_answer(200, body)["state"] == UNKNOWN


async def test_the_same_number_is_asked_once() -> None:
    """Every call costs a tenth of the month's allowance, so an answer is kept."""
    fetch = _fetch(200, FOUND_BODY)
    checker = _checker(fetch=fetch)
    first = await checker.check(NUMBER)
    second = await checker.check(NUMBER)

    assert first == second
    assert len(fetch.calls) == 1


async def test_the_monthly_allowance_stops_the_requests_and_says_so() -> None:
    fetch = _fetch(200, json.dumps({"found": 0}))
    checker = _checker(fetch=fetch, monthly_cap=2)

    await checker.check("+201000000001")
    await checker.check("+201000000002")
    third = await checker.check("+201000000003")

    assert len(fetch.calls) == 2
    assert third["state"] == UNKNOWN
    assert third["reason_key"] == REASON_LIMIT


async def test_a_refused_call_is_not_cached_as_the_numbers_answer() -> None:
    """One refusal must not become thirty days of it."""
    calls: list[int] = []

    async def fetch(url: str, key: str) -> tuple[int, str]:
        calls.append(1)
        return (429, "") if len(calls) == 1 else (200, json.dumps({"found": 0}))

    checker = _checker(fetch=fetch)
    first = await checker.check(NUMBER)
    second = await checker.check(NUMBER)

    assert first["state"] == UNKNOWN
    assert second["state"] == NOT_FOUND
    assert len(calls) == 2


# ------------------------------------------------------------------ the catalog entry


def test_the_catalog_lists_the_source_as_off_without_a_key() -> None:
    collector = BreachDirectoryCollector(_platform(), Credentials())
    status = collector.public_status()

    assert status["status"] == "disabled"
    assert "BREACH_API_KEY" in status["reason"]
    assert _platform().target_kinds == ("phone",)
    assert collector.available() is False


def test_the_check_sends_the_key_and_the_host_the_source_expects() -> None:
    collector = BreachDirectoryCollector(_platform(), Credentials(breach_api_key="abc123"))
    headers = collector.request_headers()

    assert headers == {
        "X-RapidAPI-Key": "abc123",
        "X-RapidAPI-Host": "breachdirectory.p.rapidapi.com",
    }
    assert collector.url_for(NUMBER).endswith("term=%2B201000000000")


def test_the_collector_reports_a_found_list_and_the_sources_own_zero() -> None:
    collector = BreachDirectoryCollector(_platform(), Credentials(breach_api_key="abc123"))

    found = collector.interpret(NUMBER, _result(200, FOUND_BODY))
    assert found.state.value == "FOUND"
    assert "LinkedIn" in found.evidence and "hunter2" not in found.evidence

    clean = collector.interpret(NUMBER, _result(200, json.dumps({"found": 0})))
    assert clean.state.value == "NOT_FOUND"

    limited = collector.interpret(NUMBER, _result(429))
    assert limited.state.value == "UNKNOWN"


def test_without_a_key_the_collector_answers_unknown() -> None:
    collector = BreachDirectoryCollector(_platform(), Credentials())
    answer = collector.interpret(NUMBER, _result(200, FOUND_BODY))

    assert answer.state.value == "UNKNOWN"
    assert "BREACH_API_KEY" in answer.evidence


# ------------------------------------------------------------------ the page and the file


@pytest.fixture()
def found_checker(monkeypatch):  # type: ignore[no-untyped-def]
    """The panel's breach check, answered as a found list, without touching the network."""
    from app.results import panels as panels_module

    class _Found:
        async def check(self, number: str) -> dict:
            return {
                "state": FOUND,
                "items": [{"name": "LinkedIn"}, {"name": "Canva"}],
                "reason_key": None,
                "source": "BreachDirectory",
            }

    monkeypatch.setattr(panels_module, "default_phone_checker", _Found)
    return _Found


async def _phone_page(client: AsyncClient, lang: str = "en") -> str:
    created = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "phone", "value": NUMBER}]},
    )
    assert created.status_code == 201, created.text
    page = await client.get(f"/investigations/{created.json()['id']}?lang={lang}")
    assert page.status_code == 200, page.text
    return page.text


async def test_the_panel_says_it_could_not_check_when_no_key_is_set(client, db, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("BREACH_API_KEY", raising=False)
    body = await _phone_page(client)

    assert "Breaches" in body
    assert "Could not check" in body
    assert "no key for the breach source" in body
    # and it is not read as a clean number
    assert "No known breaches" not in body


async def test_the_panel_lists_the_breaches_a_number_appears_in(client, db, found_checker) -> None:  # type: ignore[no-untyped-def]
    body = await _phone_page(client)

    assert "In known breaches" in body
    assert "LinkedIn" in body and "Canva" in body
    assert "Source: BreachDirectory" in body


async def test_the_breach_line_is_arabic_on_the_arabic_page(client, db, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("BREACH_API_KEY", raising=False)
    body = await _phone_page(client, "ar")

    assert "التسريبات" in body
    assert "مش قادر أتحقق" in body
    assert "النسخة دي مفيهاش مفتاح لمصدر التسريبات" in body
    for english in ("Could not check", "no key for the breach source", "No known breaches"):
        assert english not in body, english


def test_the_document_prints_the_same_breach_line() -> None:
    from app.results.report_view import _phone_rows

    rows = _phone_rows(
        {"normalized": NUMBER, "breaches": {"state": UNKNOWN, "items": [], "reason_key": REASON_NEED_KEY}}
    )
    breach = [row for row in rows if row["label_key"] == "phone_breaches"][0]
    assert breach["state_key"] == "phone_breach_unknown"
    assert breach["value_key"] == REASON_NEED_KEY

    found = _phone_rows(
        {"normalized": NUMBER, "breaches": {"state": FOUND, "items": [{"name": "LinkedIn"}]}}
    )
    row = [r for r in found if r["label_key"] == "phone_breaches"][0]
    assert row["state_key"] == "phone_breach_found"
    assert row["extra"] == ["LinkedIn"]
