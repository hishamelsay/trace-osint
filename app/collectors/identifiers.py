"""Collectors for identifiers that are not usernames: an email address and a phone number.

Three platforms, all of them shipped **disabled**, because none of them can make the
claim the username catalog makes. The rule they follow is the one this project already
holds for a 404 that is not the platform's own absent shape: **absence is never
reported as NOT_FOUND here.** A source that cannot say "this address does not exist"
must not be heard saying it, so every outcome other than a positive record is
UNKNOWN, with the reason in the evidence sentence.

What each one can actually say:

* ``gravatar`` - a 200 from the avatar endpoint means a Gravatar profile exists for
  the md5 of that address. That is an existence signal about a profile, not a record
  naming the address, so it is FOUND at ``indicator`` strength. A 404 is *not* an
  absence: Gravatar answers the same 404 for an address with no profile and for a
  hash it has never seen, and the response is an edge page rather than Gravatar's own
  absent shape.
* ``haveibeenpwned`` - needs an API key. With a key present it is still deferred:
  Decision AA records that breach data raises a legal question the project has not
  answered, so this build reports that plainly instead of requesting breach records.
* ``twilio_lookup`` - needs an account SID and auth token. A 200 that says the number
  is valid is the platform's own record that the number is allocated, with its line
  type and carrier. Anything else, including its not-found status, is UNKNOWN.

The credentials are read from the environment when a collector is built, and can be
passed explicitly, which is how the tests exercise the enabled path without a key.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from dataclasses import dataclass, field
from typing import Mapping

from app.collectors.base import Fetcher, UsernameCollector
from app.collectors.models import Detection, Platform
from app.core.states import FindingState, VerificationStatus
from app.engine.models import FetchResult

#: What a platform's catalog entry says about whether it can run in this build.
STATUS_ENABLED = "enabled"
STATUS_NO_KEY = "disabled_no_key"
STATUS_DEFERRED = "deferred"

#: An email address, conservatively: one @, no whitespace, a dot in the domain.
EMAIL_PATTERN = r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$"
#: E.164, which is what every phone source expects: a plus, then 7 to 15 digits.
PHONE_PATTERN = r"^\+[1-9][0-9]{6,14}$"


@dataclass(frozen=True)
class Credentials:
    """The credentials a keyed platform needs, empty when the build has none."""

    hibp_api_key: str = field(default_factory=lambda: os.environ.get("HIBP_API_KEY", ""))
    twilio_account_sid: str = field(
        default_factory=lambda: os.environ.get("TWILIO_ACCOUNT_SID", "")
    )
    twilio_auth_token: str = field(
        default_factory=lambda: os.environ.get("TWILIO_AUTH_TOKEN", "")
    )
    breach_api_key: str = field(
        default_factory=lambda: os.environ.get("BREACH_API_KEY", "")
    )

    @property
    def has_hibp(self) -> bool:
        return bool(self.hibp_api_key.strip())

    @property
    def has_twilio(self) -> bool:
        return bool(self.twilio_account_sid.strip() and self.twilio_auth_token.strip())

    @property
    def has_breach(self) -> bool:
        return bool(self.breach_api_key.strip())


def _unknown(platform: str, reason: str, *, public_url: str | None = None) -> Detection:
    """A check that produced no usable answer, with the reason in plain words."""
    return Detection(
        state=FindingState.UNKNOWN,
        verification=VerificationStatus.INCONCLUSIVE,
        confidence=None,
        evidence=reason,
        public_url=public_url,
    )


class IdentifierCollector(UsernameCollector):
    """A collector for a platform that answers for something other than a username."""

    def status(self) -> str:
        """The catalog status this build reports for the platform."""
        return STATUS_ENABLED

    def unavailable_detection(self, handle: str) -> Detection:
        """A check this build cannot make: the reason, and nothing sent."""
        return _unknown(self.name, self.status_reason())

    def __init__(self, platform: Platform, credentials: Credentials | None = None) -> None:
        super().__init__(platform)
        self.credentials = credentials or Credentials()

    def status_reason(self) -> str:
        """Why the platform is in this status, in one sentence."""
        return ""

    def public_status(self) -> dict[str, str]:
        """What a catalog page prints for this platform.

        A platform that ships disabled reports that first: the key gate is a second
        reason on top of a decision already made, and a reader needs to see the
        decision.
        """
        enabled = self._platform.enabled_by_default
        return {
            "name": self.name,
            "kinds": ", ".join(self.supported_target_kinds),
            "status": self.status() if enabled else "disabled",
            "reason": self.status_reason() if enabled else self._platform.disabled_reason,
        }


class GravatarCollector(IdentifierCollector):
    """Whether an email address has a Gravatar profile.

    Free, public and unauthenticated: the lookup is Gravatar's own documented md5 of
    the trimmed, lowercased address. It can confirm a profile and can never deny an
    address, so a miss is UNKNOWN.
    """

    def status_reason(self) -> str:
        return (
            "Free and unauthenticated. Confirms a profile exists for an address and never "
            "reports one as absent. The request carries the MD5 hash of the address, not "
            "the address itself."
        )

    def hash_for(self, address: str) -> str:
        """Gravatar's documented hash: md5 of the trimmed, lowercased address."""
        return hashlib.md5(address.strip().lower().encode("utf-8")).hexdigest()

    def url_for(self, address: str) -> str:  # type: ignore[override]
        return self._platform.api_template.replace("{value}", self.hash_for(address))

    def interpret(self, address: str, result: FetchResult) -> Detection:  # type: ignore[override]
        url = self.url_for(address)
        if result.status == 200:
            return Detection(
                state=FindingState.FOUND,
                verification=VerificationStatus.INDICATOR,
                confidence=0.5,
                evidence=(
                    "Gravatar returned a profile image for the hash of this address, which "
                    "means a Gravatar profile exists for it. The image does not name the "
                    "address, so this is an indicator and not a record of the address itself."
                ),
                public_url=url,
            )
        return _unknown(
            self.name,
            (
                f"Gravatar did not return a profile image (HTTP {result.status}). That is "
                "not evidence the address has no account: Gravatar answers the same "
                "response for an address with no profile and for a hash it has never "
                "seen, so nothing can be concluded either way."
            ),
            public_url=url,
        )


class HaveIBeenPwnedCollector(IdentifierCollector):
    """Breach records for an email address. Deferred by Decision AA.

    The key gate is implemented so the platform is visible in the catalog and answers
    honestly; the breach request itself is not made, because Decision AA records that
    holding and displaying breach records about people who did not ask to be in them
    is an unanswered legal question. Removing this needs a decision record, not a
    code change.
    """

    def available(self) -> bool:
        # Deferred by Decision AA whether or not a key is present.
        return False

    def status(self) -> str:
        return STATUS_DEFERRED

    def status_reason(self) -> str:
        if not self.credentials.has_hibp:
            return (
                "Needs an API key (HIBP_API_KEY), which this build does not have, and "
                "breach data is deferred by Decision AA."
            )
        return (
            "A key is configured, but breach data is deferred by Decision AA: the project "
            "has not answered whether it may hold and display breach records about people "
            "who did not ask to be in them. No request is made."
        )

    def interpret(self, address: str, result: FetchResult) -> Detection:  # type: ignore[override]
        return _unknown(self.name, self.status_reason())


class TwilioLookupCollector(IdentifierCollector):
    """Whether a phone number is allocated, from Twilio's Lookup API.

    Keyed: an account SID and auth token. A 200 that reports the number valid is the
    platform's own record, with the line type and carrier it holds. Its not-found
    answer is not reported as NOT_FOUND, because a number that a carrier lookup does
    not resolve is not a number that does not exist.
    """

    def available(self) -> bool:
        return self.credentials.has_twilio

    def status(self) -> str:
        return STATUS_ENABLED if self.credentials.has_twilio else STATUS_NO_KEY

    def status_reason(self) -> str:
        if not self.credentials.has_twilio:
            return (
                "Needs TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN, which this build does "
                "not have. Without them the check is not made and the answer is UNKNOWN."
            )
        return "Credentials configured. Reports allocation and line type; never absence."

    def url_for(self, number: str) -> str:  # type: ignore[override]
        return self._platform.api_template.replace("{value}", number.strip())

    def request_headers(self) -> Mapping[str, str] | None:
        if not self.credentials.has_twilio:
            return None
        return self.auth_headers()

    def auth_headers(self) -> Mapping[str, str]:
        raw = f"{self.credentials.twilio_account_sid}:{self.credentials.twilio_auth_token}"
        token = base64.b64encode(raw.encode("utf-8")).decode("ascii")
        return {"Authorization": f"Basic {token}"}

    def interpret(self, number: str, result: FetchResult) -> Detection:  # type: ignore[override]
        url = self.url_for(number)
        if not self.credentials.has_twilio:
            return _unknown(self.name, self.status_reason(), public_url=url)
        if result.status == 200:
            try:
                payload = json.loads(result.body.decode("utf-8", "replace"))
            except ValueError:
                payload = {}
            if payload.get("valid") is True:
                carrier = (payload.get("carrier") or {}).get("name") or "unknown carrier"
                line_type = payload.get("line_type") or payload.get("type") or "unknown type"
                return Detection(
                    state=FindingState.FOUND,
                    verification=VerificationStatus.VERIFIED,
                    confidence=0.9,
                    evidence=(
                        f"Twilio Lookup reports the number as valid, {line_type} on "
                        f"{carrier}. That is the carrier's own record that the number is "
                        "allocated; it says nothing about who holds it."
                    ),
                    public_url=url,
                )
        return _unknown(
            self.name,
            (
                f"Twilio Lookup did not confirm the number (HTTP {result.status}). A number "
                "a carrier lookup does not resolve is not a number that does not exist, so "
                "nothing can be concluded either way."
            ),
            public_url=url,
        )


class BreachDirectoryCollector(IdentifierCollector):
    """The breaches a phone number appears in, from BreachDirectory on RapidAPI.

    Keyed, and metered by the plan rather than by the request: the free plan allows ten
    requests a month. A key is the whole gate, so without one the check is not made and
    the answer is UNKNOWN - never "no breaches".

    Its own zero is the one absence this build reads: the source answers a successful
    body with ``found`` at 0 for a term it holds no record for, which is the source's own
    absent shape and not a 404 that a proxy could have produced. Only the breach names
    are read from the body: the records also carry passwords and hashes, and a credential
    on a page is not something this build will print.
    """

    def available(self) -> bool:
        return self.credentials.has_breach

    def status(self) -> str:
        return STATUS_ENABLED if self.credentials.has_breach else STATUS_NO_KEY

    def status_reason(self) -> str:
        if not self.credentials.has_breach:
            return (
                "Needs BREACH_API_KEY, which this build does not have. Without it the check "
                "is not made and the answer is UNKNOWN, never 'no breaches'."
            )
        return (
            "Key configured. Reports the breaches a number appears in, by name, and the "
            "source's own zero when it holds no record. The free plan allows ten requests "
            "a month."
        )

    def url_for(self, number: str) -> str:  # type: ignore[override]
        from urllib.parse import quote

        return self._platform.api_template.replace("{value}", quote(number.strip(), safe=""))

    def request_headers(self) -> Mapping[str, str] | None:
        if not self.credentials.has_breach:
            return None
        from app.results.phone_breaches import API_HOST

        return {
            "X-RapidAPI-Key": self.credentials.breach_api_key.strip(),
            "X-RapidAPI-Host": API_HOST,
        }

    def interpret(self, number: str, result: FetchResult) -> Detection:  # type: ignore[override]
        from app.results.phone_breaches import FOUND as BREACH_FOUND
        from app.results.phone_breaches import NOT_FOUND as BREACH_NONE
        from app.results.phone_breaches import parse_answer

        url = self.url_for(number)
        if not self.credentials.has_breach:
            return _unknown(self.name, self.status_reason(), public_url=url)
        answer = parse_answer(result.status, result.body.decode("utf-8", "replace"))
        if answer["state"] == BREACH_FOUND:
            names = ", ".join(item["name"] for item in answer["items"])
            return Detection(
                state=FindingState.FOUND,
                verification=VerificationStatus.INDICATOR,
                confidence=0.6,
                evidence=(
                    f"BreachDirectory holds a record for this number in: {names}. That is "
                    "the source's list of known breaches, not a statement about the person "
                    "holding the number, and this build does not print the passwords or "
                    "hashes the source returned."
                ),
                public_url=url,
            )
        if answer["state"] == BREACH_NONE:
            return Detection(
                state=FindingState.NOT_FOUND,
                verification=VerificationStatus.VERIFIED,
                confidence=0.7,
                evidence=(
                    "BreachDirectory answered that it holds no record for this number. That "
                    "is this one source's zero, not a statement that the number was never in "
                    "a breach."
                ),
                public_url=url,
            )
        return _unknown(
            self.name,
            (
                f"BreachDirectory could not be read for this number (HTTP {result.status}). "
                "A refused, limited or unreadable answer is not a clean one, so nothing can "
                "be concluded either way. The free plan allows ten requests a month."
            ),
            public_url=url,
        )
