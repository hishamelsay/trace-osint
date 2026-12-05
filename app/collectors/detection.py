"""Turn one HTTP response into a finding, without guessing.

The rules below are the whole detection policy. They are deliberately blunt
about what a response *cannot* prove:

* a 200 with the platform's own account record naming this handle is a
  **confirmed** match: the platform says the account exists;
* a 404, an empty list, or a null identifier field is a **confirmed absence** at
  that moment - the account may have existed before or may be created later;
* anything else - a challenge page, a redirect to a login, a rate limit, a
  server error, an unparseable body - is **inconclusive**. It is never turned
  into a negative finding, because the platform did not say the account is
  absent; it said nothing usable.

None of these states is a statement that the account belongs to the person
behind the identifier. Confidence describes the quality of the evidence for
existence only.
"""

from __future__ import annotations

import json
from typing import Any, Mapping

from app.collectors.models import Detection, Platform
from app.core.states import FindingState, VerificationStatus
from app.engine.models import FetchResult

# The confidence values are evidence-strength scores on a fixed, documented
# scale. They are NOT calibrated probabilities: no labelled dataset exists that
# would let anyone say "0.95 means 95% of such records are true", and claiming
# that would be fabricated precision. What they encode is the class of evidence
# behind the record, so a reader can tell a platform's own statement from a
# page-level hint.

#: Confidence for a record the platform itself returned and named for us.
CONFIDENCE_CONFIRMED = 0.95
#: Confidence for a clean "no such account" answer from the platform.
CONFIDENCE_ABSENT = 0.9
#: Confidence for a page that shows a profile but cannot confirm ownership.
CONFIDENCE_INDICATOR = 0.5
#: Confidence for a page that shows a not-found marker but could be a soft 404.
CONFIDENCE_SOFT_ABSENCE = 0.6


def interpret(platform: Platform, handle: str, result: FetchResult) -> Detection:
    """Classify one fetch result for one handle on one platform."""
    public_url = profile_url(platform, handle)

    if result.status is None:
        return _transport_failure(platform, result, public_url)

    status = result.status
    if status == 429 or (status == 403 and _rate_limited(result.headers)):
        return Detection(
            state=FindingState.RATE_LIMITED,
            verification=VerificationStatus.INCONCLUSIVE,
            confidence=None,
            evidence=(
                f"{platform.name} rate limited the check (HTTP {status}). "
                "This is a statement about the request, not about the account."
            ),
            public_url=public_url,
            http_status=status,
        )
    if status in (401, 403):
        return Detection(
            state=FindingState.ERROR,
            verification=VerificationStatus.INCONCLUSIVE,
            confidence=None,
            evidence=(
                f"{platform.name} refused the request (HTTP {status}). The platform did not "
                "answer whether the account exists, so no conclusion is recorded."
            ),
            public_url=public_url,
            http_status=status,
        )
    if status >= 500:
        return Detection(
            state=FindingState.ERROR,
            verification=VerificationStatus.INCONCLUSIVE,
            confidence=None,
            evidence=(
                f"{platform.name} answered HTTP {status}. A server-side failure says nothing "
                "about the account."
            ),
            public_url=public_url,
            http_status=status,
        )
    if status == 404:
        return Detection(
            state=FindingState.NOT_FOUND,
            verification=VerificationStatus.VERIFIED,
            confidence=CONFIDENCE_ABSENT,
            evidence=(
                f"{platform.name} answered HTTP 404 for this handle. The account does not exist "
                "there at the time of the check; it may have existed before or be created later."
            ),
            public_url=public_url,
            http_status=status,
        )
    if status != 200:
        return Detection(
            state=FindingState.UNKNOWN,
            verification=VerificationStatus.INCONCLUSIVE,
            confidence=None,
            evidence=(
                f"{platform.name} answered HTTP {status}, which the collector does not treat as "
                "an existence signal."
            ),
            public_url=public_url,
            http_status=status,
        )

    if platform.detection == "page":
        return _interpret_page(platform, handle, result, public_url)
    return _interpret_json(platform, handle, result, public_url)


# --------------------------------------------------------------------- shapes
def _interpret_json(
    platform: Platform, handle: str, result: FetchResult, public_url: str
) -> Detection:
    """Classify a JSON API response."""
    try:
        payload: Any = json.loads(result.body.decode("utf-8", errors="replace"))
    except (ValueError, UnicodeDecodeError):
        return Detection(
            state=FindingState.UNKNOWN,
            verification=VerificationStatus.INCONCLUSIVE,
            confidence=None,
            evidence=(
                f"{platform.name} answered HTTP 200 with a body that is not JSON. That is "
                "usually a challenge or error page, so the check is inconclusive."
            ),
            public_url=public_url,
            http_status=200,
        )

    if platform.detection == "json_array":
        if not isinstance(payload, list):
            return _unexpected_shape(platform, public_url, "a JSON array", payload)
        if not payload:
            return Detection(
                state=FindingState.NOT_FOUND,
                verification=VerificationStatus.VERIFIED,
                confidence=CONFIDENCE_ABSENT,
                evidence=(
                    f"{platform.name} returned an empty result set for this handle. The account "
                    "does not exist there at the time of the check."
                ),
                public_url=public_url,
                http_status=200,
            )
        return _match_identifier(platform, handle, payload[0], public_url, 200)

    if platform.detection == "json_null_field":
        # Two documented absences: the whole body is null (Hacker News answers
        # ``null`` for an unknown user), or the record is present with a null
        # identifier (Keybase answers ``them: null``).
        if payload is None:
            return _null_absence(platform, public_url)
        if not isinstance(payload, Mapping):
            return _unexpected_shape(platform, public_url, "a JSON object", payload)
        value = _dig(payload, platform.identifier_path + (platform.identifier_field or "",))
        if value is None or value == []:
            return _null_absence(platform, public_url)
        return _match_identifier(platform, handle, payload, public_url, 200)

    if not isinstance(payload, Mapping):
        return _unexpected_shape(platform, public_url, "a JSON object", payload)
    return _match_identifier(platform, handle, payload, public_url, 200)


def _match_identifier(
    platform: Platform,
    handle: str,
    payload: Mapping[str, Any],
    public_url: str,
    status: int,
) -> Detection:
    """Confirm a match only when the platform names this exact handle."""
    field = platform.identifier_field or ""
    value = _dig(payload, platform.identifier_path + (field,))
    if not isinstance(value, str):
        return Detection(
            state=FindingState.UNKNOWN,
            verification=VerificationStatus.INCONCLUSIVE,
            confidence=None,
            evidence=(
                f"{platform.name} returned a record without a usable '{field}' field, so the "
                "collector cannot confirm which account it describes."
            ),
            public_url=public_url,
            http_status=status,
        )
    if value.casefold() != handle.casefold():
        return Detection(
            state=FindingState.UNKNOWN,
            verification=VerificationStatus.INCONCLUSIVE,
            confidence=None,
            evidence=(
                f"{platform.name} returned the record for '{value}' when asked about "
                f"'{handle}'. A rename or redirect is not a match, so the check is inconclusive."
            ),
            public_url=public_url,
            http_status=status,
            detail={"returned_identifier": value},
        )
    return Detection(
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=CONFIDENCE_CONFIRMED,
        evidence=(
            f"{platform.name} returned its own account record for '{value}' (HTTP {status}). "
            "The account exists; this is not evidence that it belongs to any particular person."
        ),
        public_url=public_url,
        http_status=status,
    )


def _interpret_page(
    platform: Platform, handle: str, result: FetchResult, public_url: str
) -> Detection:
    """Classify an HTML profile page, for platforms with no public API.

    No catalog platform uses this today: a page that returns 200 for both an
    existing and a missing account cannot support a definitive finding, and the
    two markers below are the minimum that makes one usable at all.
    """
    body = result.body.decode("utf-8", errors="replace").casefold()
    absent_markers = ("page not found", "user not found", "no such user", "404")
    if any(marker in body for marker in absent_markers):
        return Detection(
            state=FindingState.NOT_FOUND,
            verification=VerificationStatus.INDICATOR,
            confidence=CONFIDENCE_SOFT_ABSENCE,
            evidence=(
                f"{platform.name} served a page containing a not-found marker for this handle. "
                "Page-based checks cannot distinguish a soft 404 from a real one, so this is an "
                "indicator, not a confirmed absence."
            ),
            public_url=public_url,
            http_status=200,
        )
    if handle.casefold() in body:
        return Detection(
            state=FindingState.FOUND,
            verification=VerificationStatus.INDICATOR,
            confidence=CONFIDENCE_INDICATOR,
            evidence=(
                f"{platform.name} served a page that mentions this handle. A page mentioning a "
                "handle is an indicator, not confirmation that the account exists."
            ),
            public_url=public_url,
            http_status=200,
        )
    return Detection(
        state=FindingState.UNKNOWN,
        verification=VerificationStatus.INCONCLUSIVE,
        confidence=None,
        evidence=(
            f"{platform.name} served a page that neither confirms nor denies this handle."
        ),
        public_url=public_url,
        http_status=200,
    )


# -------------------------------------------------------------------- helpers
def _transport_failure(platform: Platform, result: FetchResult, public_url: str) -> Detection:
    """Classify a request that never produced a response."""
    state = (
        FindingState.RATE_LIMITED if result.error_type == "status" else FindingState.ERROR
    )
    reason = result.error or "no response"
    return Detection(
        state=state,
        verification=VerificationStatus.INCONCLUSIVE,
        confidence=None,
        evidence=(
            f"No response from {platform.name} after {result.attempts} attempt(s): {reason}. "
            "This is a transport outcome, not a statement about whether the account exists."
        ),
        public_url=public_url,
        http_status=None,
    )


def _null_absence(platform: Platform, public_url: str) -> Detection:
    """The platform returned its documented "no such account" record."""
    return Detection(
        state=FindingState.NOT_FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=CONFIDENCE_ABSENT,
        evidence=(
            f"{platform.name} returned a null record for this handle. The account does "
            "not exist there at the time of the check."
        ),
        public_url=public_url,
        http_status=200,
    )


def _unexpected_shape(platform: Platform, public_url: str, expected: str, payload: Any) -> Detection:
    """A 200 whose body is not the documented shape."""
    kind = type(payload).__name__
    return Detection(
        state=FindingState.UNKNOWN,
        verification=VerificationStatus.INCONCLUSIVE,
        confidence=None,
        evidence=(
            f"{platform.name} answered HTTP 200 with {kind} where {expected} was expected. The "
            "check is inconclusive rather than negative."
        ),
        public_url=public_url,
        http_status=200,
    )


def _rate_limited(headers: Mapping[str, str]) -> bool:
    """Whether a 403 is really a rate limit, per the platform's own headers."""
    lowered = {key.lower(): value for key, value in headers.items()}
    remaining = lowered.get("x-ratelimit-remaining")
    retry_after = lowered.get("retry-after")
    return remaining == "0" or retry_after is not None


def _dig(payload: Any, path: tuple[str, ...]) -> Any:
    """Follow a key path, descending into a list's first element, else None.

    A platform may nest the account record (Keybase answers under ``them``) and
    may hand back a list where an object is expected, so a path has to be able
    to step through either. An empty list means the platform had nothing to
    return, which is the same as a missing key.
    """
    current: Any = payload
    for key in path:
        if not key:
            continue
        if isinstance(current, list):
            current = current[0] if current else None
        if not isinstance(current, Mapping) or key not in current:
            return None
        current = current[key]
    return current


def profile_url(platform: Platform, handle: str) -> str:
    """The public profile URL for a handle, quoted so it cannot alter the path."""
    from urllib.parse import quote

    return platform.profile_template.replace("{value}", quote(handle, safe=""))
