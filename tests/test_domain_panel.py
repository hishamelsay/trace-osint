"""The domain panel asks one registry question and reports the answer as it came (2026-12-05).

Held here: the only URL the panel can build comes from the IANA bootstrap, a TLD the
bootstrap does not name is refused without any request, a redirect is reported and not
followed, and no answer is dressed up as a claim about who owns the domain.
"""

from __future__ import annotations

import json

import pytest
from httpx import AsyncClient

from app.results.domain import (
    DISCLAIMER,
    STATE_FOUND,
    STATE_NOT_FOUND,
    STATE_UNKNOWN,
    bootstrap_publication,
    build_url,
    check_domain,
    parse_record,
    rdap_base,
    split_domain,
)

EXAMPLE_RECORD = {
    "objectClassName": "domain",
    "handle": "2336799_DOMAIN_COM-VRSN",
    "ldhName": "EXAMPLE.COM",
    "status": ["client delete prohibited", "client transfer prohibited"],
    "events": [
        {"eventAction": "registration", "eventDate": "1995-08-14T04:00:00Z"},
        {"eventAction": "expiration", "eventDate": "2026-08-13T04:00:00Z"},
    ],
    "nameservers": [{"ldhName": "A.IANA-SERVERS.NET"}, {"ldhName": "B.IANA-SERVERS.NET"}],
    "entities": [
        {
            "handle": "376",
            "roles": ["registrar"],
            "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "IANA"]]],
        }
    ],
}


class Recorder:
    """A fetch that answers from a script and remembers the URL it was asked for."""

    def __init__(self, status: int = 200, body: object = None, error: Exception | None = None) -> None:
        self.status = status
        self.body = body
        self.error = error
        self.urls: list[str] = []

    async def __call__(self, url: str) -> tuple[int, str]:
        self.urls.append(url)
        if self.error is not None:
            raise self.error
        return self.status, self.body if isinstance(self.body, str) else json.dumps(self.body)


def test_the_base_url_for_a_com_name_comes_from_the_bootstrap() -> None:
    """The .com base is the registry's own https service, not a redirector."""
    assert rdap_base("com") == "https://rdap.verisign.com/com/v1"
    assert build_url(rdap_base("com") or "", "example.com") == (
        "https://rdap.verisign.com/com/v1/domain/example.com"
    )


@pytest.mark.parametrize("text", ["not a domain", "localhost", "user@example.com", "", "a..b"])
def test_something_that_is_not_a_domain_is_not_asked_about(text: str) -> None:
    """A malformed name is refused by shape, before any registry is involved."""
    assert split_domain(text) is None


async def test_an_existing_domain_keeps_the_record_the_registry_published() -> None:
    """200 keeps the handle, statuses, dates, nameservers and registrar, as published."""
    recorder = Recorder(status=200, body=EXAMPLE_RECORD)

    check = await check_domain("example.com", fetch=recorder)

    assert check.state == STATE_FOUND
    assert recorder.urls == ["https://rdap.verisign.com/com/v1/domain/example.com"]
    assert check.http_status == 200
    assert check.record is not None
    assert check.record["handle"] == "2336799_DOMAIN_COM-VRSN"
    assert check.record["statuses"] == ["client delete prohibited", "client transfer prohibited"]
    assert check.record["dates"]["registration"] == "1995-08-14T04:00:00Z"
    assert check.record["nameservers"] == ["a.iana-servers.net", "b.iana-servers.net"]
    assert check.record["registrar"] == "IANA"
    assert "answered 200" in check.sentence
    assert "rdap.verisign.com" in check.sentence


async def test_an_absent_domain_is_the_registry_saying_it_holds_no_record() -> None:
    """404 is a not_found answer with a sentence, not an error and not a guess."""
    check = await check_domain("trace-nonexistent-9f3a2b.com", fetch=Recorder(status=404, body={}))

    assert check.state == STATE_NOT_FOUND
    assert check.http_status == 404
    assert check.record is None
    assert "answered 404" in check.sentence
    assert "no record of that name" in check.sentence


async def test_a_tld_the_bootstrap_does_not_name_is_refused_without_a_request() -> None:
    """No service is recorded for the TLD, so nobody is asked and the sentence says why."""
    recorder = Recorder(status=200, body=EXAMPLE_RECORD)

    check = await check_domain("example.zzz", fetch=recorder)

    assert check.state == STATE_UNKNOWN
    assert recorder.urls == []
    assert "lists no RDAP service for .zzz" in check.sentence
    assert bootstrap_publication() in check.sentence


async def test_a_redirect_is_reported_and_not_followed() -> None:
    """A 302 is where rdap.org sends a .com name; following it would trust an unnamed hop."""
    check = await check_domain("example.com", fetch=Recorder(status=302, body=""))

    assert check.state == STATE_UNKNOWN
    assert check.http_status == 302
    assert "does not follow redirects" in check.sentence


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_a_service_that_will_not_answer_is_unknown_with_its_status(status: int) -> None:
    """A rate limit or a server error is unknown, and the status travels with it."""
    check = await check_domain("example.com", fetch=Recorder(status=status, body=""))

    assert check.state == STATE_UNKNOWN
    assert check.http_status == status
    assert str(status) in check.sentence


async def test_a_body_that_is_not_json_is_unknown_rather_than_empty() -> None:
    """A 200 whose body will not parse reads as nothing read, not as a record."""
    check = await check_domain("example.com", fetch=Recorder(status=200, body="<html>nope</html>"))

    assert check.state == STATE_UNKNOWN
    assert check.record is None
    assert "not JSON" in check.sentence


async def test_a_transport_failure_names_the_failure_and_shows_no_record() -> None:
    """A connection that never opened is an answer of its own."""
    check = await check_domain("example.com", fetch=Recorder(error=ConnectionError("refused")))

    assert check.state == STATE_UNKNOWN
    assert "could not be reached" in check.sentence
    assert "ConnectionError" in check.sentence


def test_the_record_is_read_as_published_and_says_nothing_about_ownership() -> None:
    """The parse keeps what the registry sent; the disclaimer states what it is not."""
    record = parse_record(EXAMPLE_RECORD)

    assert set(record) == {
        "handle",
        "ldhName",
        "statuses",
        "dates",
        "nameservers",
        "registrar",
        "objectClassName",
    }
    assert "owner" not in json.dumps(record).lower()
    assert "does not say who owns" in DISCLAIMER


async def test_the_panel_answers_for_an_email_scan(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An email scan's domain is what the panel asks about, in the scan's own row shape."""
    asked: list[str] = []

    async def fake_fetch(url: str, *, timeout: float, user_agent: str) -> tuple[int, str]:
        asked.append(url)
        assert timeout > 0
        assert user_agent
        return 200, json.dumps(EXAMPLE_RECORD)

    monkeypatch.setattr("app.api.routers.scan.fetch_rdap", fake_fetch)
    created = await client.post("/api/scan", json={"target": "octocat@example.com", "consent": True})
    assert created.status_code == 202, created.text

    response = await client.get("/api/scan/%s/domain" % created.json()["id"])

    body = response.json()
    assert response.status_code == 200, response.text
    assert asked == ["https://rdap.verisign.com/com/v1/domain/example.com"]
    assert body["name"] == "rdap"
    assert body["cat"] == "domain"
    assert body["status"] == "found"
    assert body["domain"] == "example.com"
    assert body["record"]["handle"] == "2336799_DOMAIN_COM-VRSN"
    assert body["disclaimer"] == DISCLAIMER
    assert "answered 200" in body["note"]


async def test_the_panel_refuses_a_scan_whose_target_is_not_an_email(client: AsyncClient) -> None:
    """A username has no domain, and the refusal says so instead of inventing one."""
    created = await client.post("/api/scan", json={"target": "octocat", "consent": True})

    response = await client.get("/api/scan/%s/domain" % created.json()["id"])

    assert response.status_code == 400
    assert "not an email address" in response.json()["error"]


async def test_the_panel_refuses_an_unknown_scan(client: AsyncClient) -> None:
    """No scan, no panel."""
    response = await client.get("/api/scan/inv_nope/domain")

    assert response.status_code == 404
    assert "does not exist" in response.json()["error"]
