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
from dataclasses import dataclass
from typing import Any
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
