"""Email to linked accounts: the one public chain that clears the policy bar.

An email address resolves to whatever public identity it publishes. Gravatar is the
documented, free, public way to do that: the SHA-256 of the trimmed, lowercased address
is a public profile identifier, and a profile lists the accounts its owner chose to
link and show. Each linked account that matches a catalog platform becomes a *handle
the owner claims*, which the ordinary username check can then confirm or fail to.

This module is deliberately not registered in the catalog. It is not in
``IDENTIFIER_PLATFORMS``, so the census numbers do not move, and nothing here makes a
request: the functions read a response that a caller fetched. It goes live when the
capture committed beside it is repeated by a reviewer and the engine wiring is
admitted, not before.

Evidence rules, the same as the username path:

* A 200 whose body echoes the requested hash is a FOUND record. Anything else is
  UNKNOWN.
* A 404 is never NOT_FOUND. Gravatar answers the same 404 for an address with no
  profile, for a profile the owner has not made public, and for a hash it never saw.
* A linked account the owner marked hidden is not read at all.
* A linked account is the owner's own claim about themselves. It is reported as a
  claim with its source, never as a platform's confirmation.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping
from urllib.parse import unquote, urlsplit

from app.collectors.base import Fetcher  # noqa: F401  (kept for the wiring step)
from app.collectors.models import Detection
from app.collectors.platforms import PLATFORMS
from app.core.states import FindingState, VerificationStatus

PROFILE_API = "https://api.gravatar.com/v3/profiles/{value}"
POLICY_URL = "https://docs.gravatar.com/rest/api-data-specifications/"
POLICY_NOTE = (
    "Free public Profiles API. Documented rate limits apply per hour; the unauthenticated "
    "limit observed on 2026-12-06 was 100 requests, reported in X-RateLimit-* headers. "
    "The avatar endpoint does not count against them. One request per address per run."
)

#: Lookups that do not clear the bar, with the reason. Not in EXCLUDED_PLATFORMS: that
#: tuple is the username catalog's count and this one must not change it.
EXCLUDED_IDENTIFIER_LOOKUPS: tuple[tuple[str, str], ...] = (
    (
        "registration_probe",
        "Asking a site's sign-up or login form whether an address is registered. It "
        "answers the question by design, but terms generally forbid automated use of "
        "those forms, it is the shape of account enumeration, and sites defend against "
        "it with challenges, so a block cannot be told from an answer. Not implemented.",
    ),
    (
        "password_reset_probe",
        "Same as registration_probe, through the reset form. It also sends an email to "
        "the person being looked up. Not implemented.",
    ),
    (
        "breach_search",
        "Breach records about an address (haveibeenpwned). Deferred by Decision AA.",
    ),
    (
        "phone_to_account",
        "No public, documented, policy-clean service answers whether a phone number is "
        "registered on a platform. Contact-sync and recovery flows do, but they need a "
        "logged-in account or are registration probes. Phone stays offline reference "
        "data (Decision B) and, with credentials, Twilio's allocation check.",
    ),
)


def profile_hash(address: str) -> str:
    """Gravatar's identifier for an address: SHA-256 of the trimmed, lowercased text."""
    return hashlib.sha256(address.strip().lower().encode("utf-8")).hexdigest()


def profile_url(address: str) -> str:
    return PROFILE_API.replace("{value}", profile_hash(address))


def _unknown(reason: str, url: str, status: int | None) -> Detection:
    return Detection(
        state=FindingState.UNKNOWN,
        verification=VerificationStatus.INCONCLUSIVE,
        confidence=None,
        evidence=reason,
        public_url=url,
        http_status=status,
    )


def _load(body: bytes | str) -> dict[str, Any] | None:
    try:
        data = json.loads(body if isinstance(body, str) else body.decode("utf-8", "replace"))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def interpret_profile(address: str, status: int, body: bytes | str) -> Detection:
    """One profile response, read under the evidence rules above."""
    url = profile_url(address)
    if status == 200:
        data = _load(body)
        if data is not None and data.get("hash") == profile_hash(address):
            return Detection(
                state=FindingState.FOUND,
                verification=VerificationStatus.VERIFIED,
                confidence=0.9,
                evidence=(
                    "Gravatar returned a public profile record whose hash is the SHA-256 "
                    "of this address. It is the platform's own record for that hash; it "
                    "does not say who holds the address."
                ),
                public_url=data.get("profile_url") or url,
                http_status=200,
            )
        return _unknown(
            "Gravatar answered 200 but the body was not a profile record carrying the "
            "requested hash, so it is not read as one.",
            url,
            200,
        )
    if status == 404:
        return _unknown(
            "Gravatar answered 404. It gives the same answer for an address with no "
            "profile, a profile that is not public and a hash it has never seen, so "
            "nothing can be concluded either way.",
            url,
            404,
        )
    if status == 429:
        return _unknown("Gravatar rate limited the request (HTTP 429).", url, 429)
    return _unknown(f"Gravatar did not return a profile (HTTP {status}).", url, status)


@dataclass(frozen=True, slots=True)
class LinkedAccount:
    """An account the profile owner chose to publish, as a claim with its source."""

    service: str
    url: str
    platform: str | None  # catalog platform name, or None when the catalog has no rule for it
    handle: str | None


def _template_regex(template: str) -> tuple[str, re.Pattern[str]]:
    parts = urlsplit(template)
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    pattern = re.escape(path).replace(re.escape("{value}"), r"(?P<h>[^/?#&]+)")
    return parts.netloc.lower(), re.compile(r"^" + pattern + r"/?$")


_RULES: tuple[tuple[str, str, re.Pattern[str], re.Pattern[str]], ...] = tuple(
    (p.name, *_template_regex(p.profile_template), re.compile(p.handle_pattern))
    for p in PLATFORMS
    if "username" in p.target_kinds and p.profile_template
)
# _RULES entries: (name, host, path regex, handle regex)


def match_catalog(url: str) -> tuple[str, str] | None:
    """A catalog (platform, handle) for a profile URL, only on an exact template match."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme != "https":
        return None
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    for name, rule_host, path_re, handle_re in _RULES:
        if host != rule_host.removeprefix("www."):
            continue
        found = path_re.match(path)
        if found:
            handle = unquote(found.group("h"))
            if handle_re.match(handle):
                return name, handle
    return None


def linked_accounts(body: bytes | str) -> list[LinkedAccount]:
    """The visible linked accounts of a profile record, mapped where the catalog can."""
    data = _load(body)
    if data is None:
        return []
    out: list[LinkedAccount] = []
    for item in data.get("verified_accounts") or []:
        if not isinstance(item, dict) or item.get("is_hidden"):
            continue
        url = item.get("url")
        if not isinstance(url, str) or not url.startswith("https://"):
            continue
        matched = match_catalog(url)
        out.append(
            LinkedAccount(
                service=str(item.get("service_type") or ""),
                url=url,
                platform=matched[0] if matched else None,
                handle=matched[1] if matched else None,
            )
        )
    return out


# ---------------------------------------------------------------------------
# What a scan of a real person costs, and the budget that keeps it inside the limit
# ---------------------------------------------------------------------------
#
# One email address costs ONE request against Gravatar's counted limit (the profile
# call). The handle checks that follow go to the platforms the handles belong to, not
# to Gravatar, so they spend those hosts' own limits through the engine's existing
# per-host controls. The worst case for one address is therefore 1 counted Gravatar
# request plus at most one check per catalog username platform that a linked account
# maps to, each on its own host, and ``MAX_HANDLE_CHECKS`` caps that fan-out.
#
# Unauthenticated, Gravatar allowed 100 profile requests an hour when observed on
# 2026-12-06. A scan of 80 addresses in an hour is the ceiling this budget allows; the
# remaining 20 are held back so a second operator or a retry cannot push it over. When
# the budget is spent the lookup is not sent and the answer is UNKNOWN with that
# reason, rather than a 429 arriving in the middle of a report.

GRAVATAR_HOURLY_LIMIT = 100
GRAVATAR_RESERVE = 20
MAX_HANDLE_CHECKS = 13


class HourlyBudget:
    """A sliding one-hour allowance for a counted host. Process-local and thread-safe."""

    def __init__(
        self,
        limit: int = GRAVATAR_HOURLY_LIMIT,
        reserve: int = GRAVATAR_RESERVE,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._allowed = max(0, limit - reserve)
        self._clock = clock
        self._spent: list[float] = []
        self._lock = threading.Lock()

    def try_spend(self) -> bool:
        """Take one request from the allowance, or refuse without taking anything."""
        with self._lock:
            now = self._clock()
            self._spent = [t for t in self._spent if now - t < 3600.0]
            if len(self._spent) >= self._allowed:
                return False
            self._spent.append(now)
            return True

    @property
    def remaining(self) -> int:
        with self._lock:
            now = self._clock()
            return max(0, self._allowed - sum(1 for t in self._spent if now - t < 3600.0))


def budget_exhausted_detection(address: str) -> Detection:
    """The answer when the allowance is spent: nothing was sent, nothing is claimed."""
    return _unknown(
        "The hourly allowance for Gravatar profile lookups is spent, so no request was "
        "sent. Nothing is claimed about this address.",
        profile_url(address),
        None,
    )


# ---------------------------------------------------------------------------
# Two strengths of evidence, kept as two kinds of row
# ---------------------------------------------------------------------------

OWNER_CLAIM = "owner_claim"
PLATFORM_FOUND = "platform_confirmed"
PLATFORM_UNKNOWN = "platform_unknown"
PLATFORM_NOT_FOUND = "platform_not_found"
UNCHECKED_CLAIM = "unchecked_claim"


@dataclass(frozen=True, slots=True)
class ChainRow:
    """One line of the chain, with who said it.

    ``owner_claim`` and ``unchecked_claim`` are the profile owner's own statement,
    sourced to the Gravatar record. ``platform_*`` rows are what a platform answered
    when asked about the handle, and are the only rows that can say an account exists.
    A claim that maps to no catalog platform stays ``unchecked_claim`` with its URL.
    """

    kind: str
    service: str
    url: str
    handle: str | None
    platform: str | None
    source: str
    note: str


def build_rows(
    accounts: Iterable[LinkedAccount],
    platform_results: Mapping[str, FindingState] | None = None,
    *,
    profile_source: str = "Gravatar profile (owner-published)",
) -> list[ChainRow]:
    """Claims and confirmations, as separate rows.

    ``platform_results`` maps a catalog platform name to the state the username check
    returned for the mapped handle. A mapped account with no result is reported as the
    claim it is. A platform FOUND is added as its own row beside the claim, never in
    place of it.
    """
    results = platform_results or {}
    rows: list[ChainRow] = []
    for account in accounts[:] if isinstance(accounts, list) else list(accounts):
        if account.platform is None or account.handle is None:
            rows.append(
                ChainRow(
                    UNCHECKED_CLAIM, account.service, account.url, None, None, profile_source,
                    "Published by the owner. This catalog has no rule for it, so it was not checked.",
                )
            )
            continue
        rows.append(
            ChainRow(
                OWNER_CLAIM, account.service, account.url, account.handle, account.platform,
                profile_source, "Published by the owner. Not confirmed by the platform.",
            )
        )
        state = results.get(account.platform)
        if state is None:
            continue
        kind = {
            FindingState.FOUND: PLATFORM_FOUND,
            FindingState.NOT_FOUND: PLATFORM_NOT_FOUND,
        }.get(state, PLATFORM_UNKNOWN)
        note = {
            PLATFORM_FOUND: "The platform's own response confirms an account with this handle.",
            PLATFORM_NOT_FOUND: "The platform's own absence answer, verified against a control. "
            "The owner's claim does not match what the platform says.",
            PLATFORM_UNKNOWN: "The platform's answer could not decide.",
        }[kind]
        rows.append(
            ChainRow(kind, account.service, account.url, account.handle, account.platform,
                     account.platform, note)
        )
    return rows
