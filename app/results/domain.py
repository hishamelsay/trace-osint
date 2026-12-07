"""The domain panel: one RDAP question about the domain of an email address.

What this answers, and what it does not. RDAP tells you what a registry publishes
about a registration: a handle, status codes, dates, nameservers and, where the
registry includes it, the registrar's name. It does not tell you who owns the domain,
and nothing here says so. Each answer is the record of one question asked at one
moment - not a score, and not a finding about the person who registered the name.

The only URL this module can build is ``<base>/domain/<name>``, where ``<base>`` comes
from the IANA bootstrap file checked in beside it (``app/data/rdap_bootstrap.json``,
fetched from https://data.iana.org/rdap/dns.json and kept with its publication date).
A caller cannot point this module anywhere else, and it does not follow redirects:
rdap.org answers a 302 for a .com name, and following that hop would mean trusting a
destination the bootstrap never named.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

BOOTSTRAP_PATH = Path(__file__).resolve().parent.parent / "data" / "rdap_bootstrap.json"

#: What an RDAP record is, in one sentence, printed beside every answer.
DISCLAIMER = (
    "RDAP is the registration data a registry publishes. It does not say who owns a "
    "domain, and a record here is not a finding about the person who registered it."
)
#: The same sentence as a catalogue key, so a page can print it in its own language.
DISCLAIMER_KEY = "rdap_disclaimer"

#: (status, body) for one GET, without following redirects.
Fetch = Callable[[str], Awaitable[tuple[int, str]]]

STATE_FOUND = "found"
STATE_NOT_FOUND = "not_found"
STATE_UNKNOWN = "unknown"


@dataclass(frozen=True)
class DomainCheck:
    """One question asked about one domain, and what came back."""

    domain: str
    tld: str
    state: str
    sentence: str
    url: str | None = None
    http_status: int | None = None
    record: dict[str, Any] | None = None
    bootstrap_publication: str | None = None
    sentence_key: str | None = None
    sentence_vars: dict[str, Any] | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """The shape the scan screen renders: a result row plus the record."""
        return {
            "name": "rdap",
            "cat": "domain",
            "status": self.state,
            "url": self.url,
            "note": self.sentence,
            "origin": "email",
            "level": {STATE_FOUND: "ok", STATE_NOT_FOUND: "info"}.get(self.state, "warn"),
            "domain": self.domain,
            "http_status": self.http_status,
            "record": self.record,
            "disclaimer": DISCLAIMER,
            "disclaimer_key": DISCLAIMER_KEY,
            "note_key": self.sentence_key,
            "note_vars": self.sentence_vars,
            "bootstrap_publication": self.bootstrap_publication,
            "notes": list(self.notes),
        }


def _load_bootstrap(path: Path = BOOTSTRAP_PATH) -> tuple[str | None, dict[str, str], dict[str, str]]:
    """Publication date, https bases by TLD, and the TLDs that only publish http."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    bases: dict[str, str] = {}
    http_only: dict[str, str] = {}
    for tlds, urls in payload.get("services", []):
        https = [url for url in urls if url.lower().startswith("https://")]
        plain = [url for url in urls if url.lower().startswith("http://")]
        for tld in tlds:
            key = tld.lower().lstrip(".")
            if https:
                bases[key] = https[0].rstrip("/")
            elif plain:
                http_only[key] = plain[0]
    return payload.get("publication"), bases, http_only


_PUBLICATION, _BASES, _HTTP_ONLY = _load_bootstrap()


def bootstrap_publication() -> str | None:
    """The date IANA published the bootstrap snapshot this build carries."""
    return _PUBLICATION


def rdap_base(tld: str) -> str | None:
    """The https RDAP base for a TLD, or None when the bootstrap names none."""
    return _BASES.get(tld.lower().lstrip("."))


def split_domain(text: str) -> tuple[str, str] | None:
    """The name and TLD of a domain, or None when it is not one this build can ask about."""
    candidate = text.strip().strip(".").lower()
    if not candidate or "@" in candidate or "/" in candidate or " " in candidate:
        return None
    try:
        candidate = candidate.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    labels = candidate.split(".")
    if len(labels) < 2 or any(not label for label in labels):
        return None
    return candidate, labels[-1]


def build_url(base: str, domain: str) -> str:
    """The one URL shape this module is allowed to request."""
    return "%s/domain/%s" % (base.rstrip("/"), domain)


def _vcard_name(entity: dict[str, Any]) -> str | None:
    """The formatted name out of an RDAP vCard, when the registry sends one."""
    for item in entity.get("vcardArray", [[], []])[1]:
        if isinstance(item, list) and len(item) >= 4 and item[0] == "fn":
            return str(item[3])
    return None


def parse_record(payload: dict[str, Any]) -> dict[str, Any]:
    """The fields worth showing, taken as the registry publishes them."""
    dates: dict[str, str] = {}
    for event in payload.get("events", []) or []:
        action = str(event.get("eventAction", "")).lower()
        when = event.get("eventDate")
        if action and when:
            dates[action] = str(when)
    # A registry publishes nameservers as objects with an ldhName. A bare string is not
    # what the spec says, but it costs nothing to read one: a panel must not fail on a
    # record a registry chose to send in a simpler shape.
    nameservers = [
        str(server.get("ldhName") if isinstance(server, dict) else server).lower()
        for server in payload.get("nameservers", []) or []
        if (server.get("ldhName") if isinstance(server, dict) else server)
    ]
    registrar = None
    for entity in payload.get("entities", []) or []:
        if not isinstance(entity, dict):
            continue
        if "registrar" in (entity.get("roles") or []):
            registrar = _vcard_name(entity) or entity.get("handle")
            break
    return {
        "handle": payload.get("handle"),
        "ldhName": payload.get("ldhName"),
        "statuses": [str(item) for item in payload.get("status", []) or []],
        "dates": dates,
        "nameservers": nameservers,
        "registrar": registrar,
        "objectClassName": payload.get("objectClassName"),
    }


def _host(url: str) -> str:
    return url.split("//", 1)[-1].split("/", 1)[0]


async def check_domain(domain: str, *, fetch: Fetch) -> DomainCheck:
    """Ask the registry's RDAP service about one domain and record the answer."""
    parts = split_domain(domain)
    if parts is None:
        return DomainCheck(
            domain=domain,
            tld="",
            state=STATE_UNKNOWN,
            sentence="That is not a domain name this build can ask a registry about.",
            sentence_key="rdap_not_a_domain",
            bootstrap_publication=_PUBLICATION,
        )
    name, tld = parts
    base = rdap_base(tld)
    if base is None:
        if tld in _HTTP_ONLY:
            sentence = (
                "The IANA bootstrap file published %s lists only a plain-http RDAP "
                "service for .%s, and this build does not ask over plain http, so "
                "nobody was asked." % (_PUBLICATION, tld)
            )
        else:
            sentence = (
                "The IANA bootstrap file published %s lists no RDAP service for .%s, so "
                "nobody was asked." % (_PUBLICATION, tld)
            )
        return DomainCheck(
            domain=name,
            tld=tld,
            state=STATE_UNKNOWN,
            sentence=sentence,
            sentence_key="rdap_http_only" if tld in _HTTP_ONLY else "rdap_no_service",
            sentence_vars={"publication": _PUBLICATION, "tld": tld},
            bootstrap_publication=_PUBLICATION,
        )

    url = build_url(base, name)
    host = _host(url)
    try:
        status, body = await fetch(url)
    except Exception as error:  # noqa: BLE001 - a failed question is an answer of its own
        return DomainCheck(
            domain=name,
            tld=tld,
            state=STATE_UNKNOWN,
            url=url,
            sentence="The RDAP service at %s could not be reached (%s), so this build "
            "has no record to show." % (host, type(error).__name__),
            sentence_key="rdap_unreachable",
            sentence_vars={"host": host, "error": type(error).__name__},
            bootstrap_publication=_PUBLICATION,
        )

    if status == 200:
        try:
            payload = json.loads(body)
        except (TypeError, ValueError):
            return DomainCheck(
                domain=name,
                tld=tld,
                state=STATE_UNKNOWN,
                url=url,
                http_status=status,
                sentence="The RDAP service at %s answered 200 for %s, but the body was "
                "not JSON, so nothing was read." % (host, name),
                sentence_key="rdap_not_json",
                sentence_vars={"host": host, "name": name},
                bootstrap_publication=_PUBLICATION,
            )
        return DomainCheck(
            domain=name,
            tld=tld,
            state=STATE_FOUND,
            url=url,
            http_status=status,
            record=parse_record(payload if isinstance(payload, dict) else {}),
            sentence="The RDAP service at %s answered 200 for %s. The record it returned "
            "is shown as the registry publishes it." % (host, name),
            sentence_key="rdap_found",
            sentence_vars={"host": host, "name": name},
            bootstrap_publication=_PUBLICATION,
        )

    if status == 404:
        return DomainCheck(
            domain=name,
            tld=tld,
            state=STATE_NOT_FOUND,
            url=url,
            http_status=status,
            sentence="The RDAP service at %s answered 404 for %s, which is the registry "
            "saying it holds no record of that name." % (host, name),
            sentence_key="rdap_not_found",
            sentence_vars={"host": host, "name": name},
            bootstrap_publication=_PUBLICATION,
        )

    if 300 <= status < 400:
        return DomainCheck(
            domain=name,
            tld=tld,
            state=STATE_UNKNOWN,
            url=url,
            http_status=status,
            sentence="The RDAP service at %s answered %d for %s, and this build does not "
            "follow redirects, so nothing was read." % (host, status, name),
            sentence_key="rdap_redirect",
            sentence_vars={"host": host, "status": status, "name": name},
            bootstrap_publication=_PUBLICATION,
        )

    return DomainCheck(
        domain=name,
        tld=tld,
        state=STATE_UNKNOWN,
        url=url,
        http_status=status,
        sentence="The RDAP service at %s answered %d for %s, so this build has no record "
        "to show." % (host, status, name),
        sentence_key="rdap_other",
        sentence_vars={"host": host, "status": status, "name": name},
        bootstrap_publication=_PUBLICATION,
    )


async def fetch_rdap(url: str, *, timeout: float, user_agent: str) -> tuple[int, str]:
    """One GET, no redirects, the project's own User-Agent. The only network call here."""
    import aiohttp

    client_timeout = aiohttp.ClientTimeout(total=timeout)
    headers = {"User-Agent": user_agent, "Accept": "application/rdap+json, application/json"}
    async with aiohttp.ClientSession(timeout=client_timeout) as session:
        async with session.get(url, allow_redirects=False, headers=headers) as response:
            return response.status, await response.text()
