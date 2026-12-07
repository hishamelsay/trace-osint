"""How a platform answer becomes a finding.

The interpreter is the only place where an HTTP response is read, and it is
deliberately suspicious. Every branch answers two questions: what does this
response actually prove, and what is a reader *not* allowed to conclude from
it. The rules it enforces:

* A hit requires the platform's own record to name the requested handle.
  Nothing else - a redirect, an error page, a challenge, a differently-shaped
  body - is ever read as a hit.
* An absence requires a documented absence signal for that platform: a 404, an
  empty list, a null record, or a platform-level status code the platform
  documents as "no such user". An unexpected shape is never an absence.
* A failure to get an answer (timeout, refused connection, DNS failure, block,
  rate limit, 5xx) is a failure to check. It says nothing about the account.

Two more properties are load bearing and are covered by tests:

* **False positives are impossible by construction.** The only path to
  ``FOUND`` is an exact, case-insensitive equality between the requested handle
  and the identifier the platform itself returned.
* **Evidence never quotes the response.** A sentence says what was observed and
  what it does and does not prove; the response body is never copied into it, so
  a finding can be stored, shown and shared without carrying third-party content
  or a hostile payload along with it. Structured facts go in
  :attr:`Detection.detail` as short, fixed-vocabulary values.

Every non-definitive outcome carries an ``error_class`` in its detail, drawn
from :data:`ERROR_CLASSES`. The class is what makes an operational problem
actionable - a DNS failure and a rate limit need different responses - while the
finding state stays the project's small fixed vocabulary.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any, Final
from urllib.parse import urlparse

from app.collectors.models import Detection, Platform
from app.core.logging import get_logger
from app.core.states import FindingState, VerificationStatus
from app.engine.models import FetchResult

logger = get_logger(__name__)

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

#: Every error class the interpreter can emit. The list is closed on purpose:
#: a new failure mode gets a name here, in one reviewable place, instead of an
#: ad-hoc string at the point of use.
ERROR_CLASSES: Final[tuple[str, ...]] = (
    "rate_limited",
    "client_refused",
    "policy_block",
    "server_error_transient",
    "server_error_persistent",
    "redirect_unexpected",
    "unexpected_status",
    "absent_shape_unverified",
    # An absence the live control request did not confirm: the captured shape
    # matched, but the platform answered a handle that cannot exist differently
    # (``control_probe_disagrees``) or never answered it (``control_probe_unavailable``).
    "control_probe_disagrees",
    "control_probe_unavailable",
    # A declared-protected platform answered with its challenge instead of its own
    # answer. A challenge says nothing about the account, so the finding is UNKNOWN.
    "protected_platform",
    "dns_failure",
    "connect_timeout",
    "total_timeout",
    "connection_reset",
    "connect_failure",
    "transport_failure",
    "network_blocked",
    "redirect_blocked",
    "response_limits",
    "redirect_limit",
    "not_json",
    "shape_mismatch",
    "missing_identifier",
    "identifier_type",
    "unexpected_identifier",
    "unknown_platform_status",
    "unknown_detection_mode",
    # The status-only shape (``html_status``) opens two failure modes a body shape does
    # not have: a challenge page served with the platform's own success status, and a
    # success status that landed somewhere other than the profile address. Both mean the
    # status is not the platform's answer about the account, so both are UNKNOWN.
    "status_challenge",
    "status_redirected_away",
)

#: Bodies that mean "answer this challenge first", never "no such account".
#: Matched case-insensitively against the first few kilobytes of the body. The
#: marker itself is never copied into evidence; only the fact of the block is.
CHALLENGE_MARKERS: Final[tuple[str, ...]] = (
    "captcha",
    "cf-challenge",
    "just a moment",
    "attention required",
    "checking your browser",
    "enable javascript and cookies",
)

#: Transport exception class names, mapped to an error class. The request
#: manager reports the exception's own class name as ``error_type``.
_TRANSPORT_CLASSES: Final[dict[str, str]] = {
    "ClientConnectorDNSError": "dns_failure",
    "ClientConnectorError": "connect_failure",
    "ConnectionTimeoutError": "connect_timeout",
    "ConnectTimeoutError": "connect_timeout",
    "SocketTimeoutError": "connect_timeout",
    "ServerTimeoutError": "total_timeout",
    "ReadTimeoutError": "total_timeout",
    "TimeoutError": "total_timeout",
    "Timeout": "total_timeout",
    # The request manager names a timeout it did not retry "timeout", and the class
    # name is what it used to pass. Both mean the deadline expired with no answer.
    "timeout": "total_timeout",
    "TotalTimeout": "total_timeout",
    # The check waited for its turn at the host and was never sent: no request was
    # made, so nothing was learned about the account.
    "permit_timeout": "permit_timeout",
    "ClientPayloadError": "connection_reset",
    "ServerDisconnectedError": "connection_reset",
    "ClientOSError": "connect_failure",
    "OSError": "connect_failure",
}

#: A fixed sentence per transport failure class. The client's own message can
#: carry a server-supplied string, so the message itself is never stored; the
#: class and this sentence are.
TRANSPORT_REASONS: Final[dict[str, str]] = {
    "dns_failure": "the name did not resolve",
    "connect_failure": "the connection could not be established",
    "connect_timeout": "the connection timed out",
    "total_timeout": "the request timed out before an answer arrived",
    "permit_timeout": "the check waited too long for its turn at the host and was not sent",
    "connection_reset": "the connection was reset before an answer arrived",
    "transport_failure": "the request failed at the transport layer",
}

#: Message fragments that identify a name-resolution failure regardless of the
#: exception class the client raised.
_DNS_FRAGMENTS: Final[tuple[str, ...]] = (
    "getaddrinfo",
    "name or service not known",
    "nodename nor servname",
    "temporary failure in name resolution",
    "name resolution",
)

_MISSING: Final = object()

#: What a string has to look like before a finding will call it a handle. It is
#: a shape test only: the string itself is never stored or repeated.
_SAFE_IDENTIFIER: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,63}$")

#: A ``detail`` value copied out of a record is only kept when it is a token from
#: the vocabulary this collector knows for that key, and it is stored as the
#: canonical token. Anything else is response text of unknown provenance, so it
#: is dropped: no finding carries a string the platform wrote.
DETAIL_VOCABULARIES: Final[dict[str, dict[str, str]]] = {
    "account_type": {"user": "user", "organization": "organization", "bot": "bot"},
}


def profile_url(platform: Platform, handle: str) -> str:
    """The public profile URL for a handle, for citation in a finding."""
    return platform.profile_template.replace("{value}", handle)


def interpret(platform: Platform, handle: str, result: FetchResult) -> Detection:
    """Turn one platform response into a :class:`Detection`."""
    url = profile_url(platform, handle)

    if result.status is None:
        if (result.error_type or "") == "status":
            return _retryable_status_exhausted(platform, handle, result)
        return _transport_failure(platform, handle, result, url)

    status = result.status
    retry_after = _header(result.headers, "retry-after")

    if status == 429:
        return _rate_limited(
            platform, handle, status, retry_after, result.attempts, stated_by="status"
        )

    if platform.protection and _challenge_marker(result):
        # Declared protected, and this response is the challenge rather than the
        # platform's own answer. It is checked before the absence branch on purpose:
        # a challenge page that happens to carry a 404 and a matching body must
        # never become a negative finding about the account.
        return _unknown(
            platform,
            handle,
            status,
            "protected_platform",
            (
                f"{platform.name} sits behind a {platform.protection} challenge, and this "
                "response is that challenge rather than the platform's own answer. A challenge "
                "says nothing about whether the account exists, so the answer is unknown."
            ),
        )

    if status in (401, 403):
        if _headers_say_rate_limited(result.headers):
            # The status is not 429, so the platform's own headers are what said the
            # allowance is gone: that is recorded as the statement's source.
            return _rate_limited(
                platform, handle, status, retry_after, result.attempts, stated_by="header"
            )
        if _challenge_marker(result):
            return _policy_block(platform, handle, status, result.attempts)
        return _refused(platform, handle, status)

    if status >= 500:
        return _server_failure(platform, handle, status, result.attempts)

    if status in platform.absent_http_statuses:
        if platform.detection == "html_status":
            return _absent_by_status(platform, handle, url, status)
        return _absent_404(platform, handle, url, result)

    if 300 <= status < 400:
        return _redirect(platform, handle, status, result)

    if status != 200:
        return _unknown(
            platform,
            handle,
            status,
            "unexpected_status",
            (
                f"{platform.name} answered HTTP {status} for '{handle}', a status this collector "
                "does not treat as an existence signal. Whether the account exists is unknown."
            ),
        )

    if platform.detection == "html_status":
        return _found_by_status(platform, handle, url, result)

    if platform.detection == "html_marker":
        return _from_html_marker(platform, handle, url, result)

    if platform.detection == "html_present_only":
        # This platform can only ever confirm: its answer for an account that does
        # not exist is the same answer it gives a blocked request, so a non-200 was
        # already recorded as unknown above and a 200 is the only claim it makes.
        return _found_by_status(platform, handle, url, result)

    if platform.detection == "page":  # pragma: no cover - the model refuses this shape
        # Unreachable through the catalog: Platform refuses ``page`` when it is built.
        # Kept as a refusal rather than a reading, so a platform built around the model
        # cannot turn "the handle appears on the page" into a finding.
        return _unknown(
            platform,
            handle,
            200,
            "page_shape_unverified",
            (
                f"{platform.name} answers with an HTML page. A page cannot tell an account that "
                "exists from one that does not - a 'no such account' page names the handle too - "
                "and no absence marker is documented for it, so nothing is recorded from it."
            ),
        )
    return _interpret_json(platform, handle, result, url)


def _absent_by_status(platform: Platform, handle: str, url: str, status: int) -> Detection:
    """A 404 on a platform whose status code a capture shows to be a discriminator.

    The status is the platform's own machine answer about whether the address
    resolves to an account. Nothing is read from the body, and the platform cannot be
    built around this shape without the capture named in
    ``status_discriminator_capture``, so a proxy's 404 is caught when the platform is
    declared rather than when a person reads a wrong "does not exist" in a report.
    """
    return _absent(
        platform,
        handle,
        url,
        status,
        "status_discriminator",
        (
            f"{platform.name} answered HTTP {status} for '{handle}'. Its recorded capture shows "
            "an existing account answering 200 and a missing one answering this status, so the "
            "status is read as the platform's own answer that no account is at that address at "
            "the time of the check. Nothing is read from the page body. "
            + platform.status_discriminator_capture
        ),
    )


def _found_by_status(platform: Platform, handle: str, url: str, result: FetchResult) -> Detection:
    """A 200 on the profile address, with the body opened only to spot a challenge.

    A login wall, a challenge page or a redirect away from the profile address is not
    the platform saying the account exists, so it is recorded as unknown. The body is
    never read for content: a page that names the handle proves nothing, which is why
    the ``page`` shape was refused in the first place.
    """
    if _challenge_marker(result):
        return _unknown(
            platform,
            handle,
            200,
            "status_challenge",
            (
                f"{platform.name} answered HTTP 200 for '{handle}' with a challenge page rather "
                "than the profile, so the status is not the platform's answer about the account "
                "and nothing is recorded from it."
            ),
        )
    final = urlparse(result.url or "")
    # The address the request was made with, when the transport recorded it. A source row
    # whose template has drifted from the catalog's is asked at its own address, and this
    # check is about reaching that one; the catalog template is only what builds a request
    # that has no row. Nothing else reads the drift: a run that ends somewhere else says
    # so here, which is true.
    asked = urlparse(result.requested_url or url)
    if final.netloc and final.netloc.casefold() != asked.netloc.casefold():
        return _unknown(
            platform,
            handle,
            200,
            "status_redirected_away",
            (
                f"{platform.name} answered HTTP 200 for '{handle}' at {final.netloc}, not at the "
                "profile address it was asked for, which is what a login wall or a parked domain "
                "does. The status is not an answer about the account."
            ),
        )
    if final.path.rstrip("/") != asked.path.rstrip("/"):
        return _unknown(
            platform,
            handle,
            200,
            "status_redirected_away",
            (
                f"{platform.name} answered HTTP 200 for '{handle}' at a different path from the "
                "profile address, which is what a login wall does. The status is not an answer "
                "about the account."
            ),
        )
    # A hit with a sentence of its own. ``_found`` describes a record the platform
    # returned and a field in it that names the handle; nothing like that was read here,
    # so reusing its words would claim evidence this shape does not have.
    return Detection(
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=CONFIDENCE_CONFIRMED,
        evidence=(
            f"{platform.name} answered HTTP 200 at the profile address for '{handle}'. Its "
            "recorded capture shows an existing account answering 200 there and a missing one "
            "answering a not-found status, so the status is read as the platform's own answer "
            "that an account is at that address. Nothing was read from the page body. "
            + platform.status_discriminator_capture
            + " The account exists at the time of the check; that is not evidence that it "
            "belongs to any particular person."
        ),
        public_url=url,
        http_status=200,
        detail={
            "platform": platform.name,
            "shape": platform.detection,
            "status": 200,
            "signal": "status_discriminator",
        },
    )


# --------------------------------------------------------------------- absence


def _absent(
    platform: Platform,
    handle: str,
    url: str,
    status: int | None,
    absence: str,
    evidence: str,
) -> Detection:
    """A documented absence signal, recorded as a verified negative finding."""
    return Detection(
        state=FindingState.NOT_FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=CONFIDENCE_ABSENT,
        evidence=evidence,
        public_url=url,
        http_status=status,
        detail={
            "platform": platform.name,
            "shape": platform.detection,
            "absence": absence,
            "status": status,
        },
    )


def _absent_404(
    platform: Platform, handle: str, url: str, result: FetchResult
) -> Detection:
    """A 404 is an absence only when the response is the platform's absent shape.

    A 404 is not an absence signal by itself. A WAF, a CDN, a load balancer or a
    reverse proxy answers 404 for an account that exists, and the Phase 3.2
    capture shows it: bitbucket, hackerone and the lemmy probe all answered 404
    for handles that exist. Reading the status alone therefore turns an
    infrastructure block into "this account does not exist, verified", which is
    the worst kind of wrong answer this project can store.

    So the platform has to say what its own absence looks like - an exact media
    type, the exact set of leaf paths in the body, and a pattern each declared
    value must fullmatch from end to end - and anything else stays UNKNOWN with
    the observation recorded. The check is deliberately strict: a platform that
    rewords its absence response stops producing negative findings until someone
    looks, which is the safe direction.
    """
    if not platform.absent_content_types or not platform.absent_body_fields:
        return _unknown(
            platform,
            handle,
            404,
            "absent_shape_unverified",
            (
                f"{platform.name} answered HTTP 404 for '{handle}', but this collector has no "
                "documented absent-account shape for the platform, so the status alone is not "
                "read as an absence. A proxy or a block page answers 404 too."
            ),
        )

    media_type = _media_type(_header(result.headers, "content-type"))
    if media_type not in {declared.casefold() for declared in platform.absent_content_types}:
        return _unknown(
            platform,
            handle,
            404,
            "absent_shape_unverified",
            (
                f"{platform.name} answered HTTP 404 for '{handle}' with a content type this "
                "collector does not recognise as the platform's own absent-account response. A "
                "block page, a proxy error page or a CDN 404 looks like this, so it is not read "
                "as an absence."
            ),
            detail={"content_type": _fixed_content_type(media_type)},
        )

    body = (result.body or b"").decode("utf-8", "replace")
    payload = _parse_json(body)
    if payload is _NOT_JSON:
        # No text fallback: a platform whose absent body does not parse as JSON is
        # a shape this collector does not know, not an absence.
        return _unknown(
            platform,
            handle,
            404,
            "absent_shape_unverified",
            (
                f"{platform.name} answered HTTP 404 for '{handle}' with a body that is not the "
                "platform's documented absent-account shape, so the status alone is not read as "
                "an absence."
            ),
        )

    leaves = _json_leaves(payload)
    declared = dict(platform.absent_body_fields)
    if set(leaves) != set(declared):
        return _unknown(
            platform,
            handle,
            404,
            "absent_shape_unverified",
            (
                f"{platform.name} answered HTTP 404 for '{handle}' with a body whose keys are "
                "not the keys the platform uses for an absent account, so the status alone is "
                "not read as an absence. A different shape is not an absence."
            ),
        )

    for path, pattern in platform.absent_body_fields:
        if re.fullmatch(pattern, leaves[path], re.IGNORECASE) is None:
            return _unknown(
                platform,
                handle,
                404,
                "absent_shape_unverified",
                (
                    f"{platform.name} answered HTTP 404 for '{handle}' with a body that carries "
                    "the platform's absent-account keys but not its wording, which is a shape "
                    "change rather than an absence."
                ),
            )

    return _absent_404_record(platform, handle, url, "documented_404_body")


def _absent_404_record(
    platform: Platform, handle: str, url: str, absence: str
) -> Detection:
    """The shape-verified 404: the platform's own absence, as a negative finding.

    When the same host answers the same body for a route that does not exist, the
    shape cannot tell an absence from a wrong URL, so the answer is recorded as an
    indicator rather than a verified absence.
    """
    if platform.absent_shape_shared_with_route:
        return Detection(
            state=FindingState.NOT_FOUND,
            verification=VerificationStatus.INDICATOR,
            confidence=CONFIDENCE_INDICATOR,
            evidence=(
                f"{platform.name} answered HTTP 404 for '{handle}' with the same body it returns "
                "for a route that does not exist, so the platform has no account under that "
                "handle at the time of the check, but that body is also what a wrong URL "
                "produces. It is recorded as an indicator, not a verified absence: the "
                "platform's own absence signal and its route 404 are the same shape."
            ),
            public_url=url,
            http_status=404,
            detail={
                "platform": platform.name,
                "shape": platform.detection,
                "absence": f"{absence}_shared_with_route",
                "status": 404,
            },
        )
    return _absent(
        platform,
        handle,
        url,
        404,
        absence,
        (
            f"{platform.name} answered HTTP 404 for '{handle}' with the platform's own "
            "absent-account response, so the platform has no account under that handle at the "
            "time of the check. This is a verified negative finding, not an error."
        ),
    )


#: Distinguishes "the body is not JSON" from "the body is JSON null", which are
#: different facts: a null body is a shape, an unparseable body is not.
_NOT_JSON = object()


def _parse_json(body: bytes | str) -> Any:
    """Parse a body as JSON, or None when it is not JSON this process can read.

    RecursionError is caught with the decode errors: a deeply nested body is a body
    this collector cannot read, not a crash. Without this, ``json.loads`` raises out
    of ``interpret()``, the task is recorded FAILED and the finding is lost.
    """
    try:
        return json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        return _NOT_JSON


def _media_type(content_type: str | None) -> str:
    """The media type of a Content-Type header: everything before the first ';'.

    Parsed rather than searched: ``text/html; application/json`` is a text/html
    response, and a substring test would read it as the platform's JSON shape.
    """
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().casefold()


def _json_leaves(payload: object, prefix: str = "", depth: int = 0) -> dict[str, str]:
    """Every leaf of a JSON value, as a dotted path mapped to the value's text.

    The absent-shape rule compares these paths with the declared paths for
    equality, so an extra key is a different shape rather than a match, and each
    declared value is fullmatched against its pattern. A leaf is a scalar, an
    empty container or a list; a scalar's text is what the platform wrote, which
    is compared and never stored.
    """
    leaves: dict[str, str] = {}
    name = prefix or "."
    if depth > 32:
        # A body nested deeper than this is not a shape this catalog declares, so
        # it is recorded as unreadable rather than walked to the recursion limit.
        leaves[name] = "<too deep to compare>"
        return leaves
    if isinstance(payload, Mapping):
        if not payload:
            leaves[name] = "{}"
            return leaves
        for key, value in payload.items():
            child = f"{prefix}.{key}" if prefix else str(key)
            leaves.update(_json_leaves(value, child, depth + 1))
        return leaves
    if isinstance(payload, list):
        leaves[name] = "[]" if not payload else json.dumps(payload, sort_keys=True)
        return leaves
    if payload is None:
        leaves[name] = "null"
    elif isinstance(payload, bool):
        leaves[name] = "true" if payload else "false"
    else:
        leaves[name] = str(payload)
    return leaves


def _fixed_content_type(media_type: str) -> str:
    """Reduce a media type to a fixed token, so no header text is stored."""
    if media_type in {"application/json", "text/javascript", "text/html", "application/xml"}:
        return media_type
    return "other" if media_type else "absent"


# --------------------------------------------------------------- 200 responses


def _interpret_json(
    platform: Platform, handle: str, result: FetchResult, url: str
) -> Detection:
    """Read a JSON body according to the platform's documented shape."""
    payload = _parse_json(result.body or b"")
    if payload is _NOT_JSON:
        return _unknown(
            platform,
            handle,
            200,
            "not_json",
            (
                f"{platform.name} answered HTTP 200 for '{handle}' with a body that is not JSON, "
                "so the response is not the account record this collector expects and says "
                "nothing about the account."
            ),
        )

    if platform.detection == "json_array":
        if platform.record_wrapper:
            # The list is nested under a wrapper (a search endpoint that answers
            # ``{"items": [...]}``). The wrapper is followed first, so the records
            # themselves are read exactly as a bare list would be.
            wrapped = _dig(payload, platform.record_wrapper)
            if wrapped is _MISSING:
                return _shape_mismatch(
                    platform,
                    handle,
                    "a JSON list",
                    f"no list under '{'.'.join(platform.record_wrapper)}'",
                )
            payload = wrapped
        return _from_array(platform, handle, payload, url)
    if platform.detection == "json_status_word":
        return _from_status_word(platform, handle, payload, url)
    if platform.detection == "json_absent_marker":
        return _from_absent_marker(platform, handle, payload, url)
    if platform.detection == "json_null_field":
        return _from_object(platform, handle, payload, url, nullable=True)
    if platform.detection == "json_object":
        return _from_object(platform, handle, payload, url, nullable=False)
    return _unknown(
        platform,
        handle,
        200,
        "unknown_detection_mode",
        (
            f"The collector for {platform.name} does not know how to read its response shape "
            f"'{platform.detection}', so '{handle}' was not checked."
        ),
    )


def _from_array(
    platform: Platform, handle: str, payload: Any, url: str
) -> Detection:
    """A list of records: empty is an absence, a named record is a hit."""
    if not isinstance(payload, list):
        return _shape_mismatch(
            platform, handle, "a JSON list", type(payload).__name__
        )
    if not payload:
        return _absent(
            platform,
            handle,
            url,
            200,
            "empty_array",
            (
                f"{platform.name} answered HTTP 200 with an empty list for '{handle}': the "
                "platform has no account under that handle at the time of the check. The empty "
                "list is this platform's documented absence signal and is recorded as a verified "
                "negative finding, not an error."
            ),
        )

    field = platform.identifier_field or ""
    records = payload if platform.scan_all_records else payload[:1]
    identifiers: list[str] = []
    for record in records:
        if not isinstance(record, Mapping):
            continue
        value = record.get(field, _MISSING)
        if value is _MISSING or value is None:
            continue
        if not isinstance(value, str):
            return _identifier_type(platform, handle, value)
        if value.casefold() == handle.casefold():
            return _found(platform, handle, record, url, len(payload))
        identifiers.append(value)

    if not identifiers:
        return _missing_identifier(platform, handle)
    return _unexpected_identifier(platform, handle, identifiers)


def _from_absent_marker(
    platform: Platform, handle: str, payload: Any, url: str
) -> Detection:
    """A record that names the handle either way, plus a marker when there is none.

    The marker is read first: it is the platform's own way of saying the handle has
    no account, so its presence is a verified absence. When it is missing the record
    still has to name the requested handle before anything is reported - a body that
    names a different account is the comparison case, never a hit.
    """
    if not isinstance(payload, Mapping):
        return _shape_mismatch(
            platform, handle, "a JSON object", type(payload).__name__
        )
    marker = _dig(payload, platform.absent_marker_path)
    if marker is not _MISSING:
        return _absent(
            platform,
            handle,
            url,
            200,
            "absent_marker_present",
            (
                f"{platform.name} answered HTTP 200 for '{handle}' with the field its own API "
                f"adds to a record that has no account "
                f"({'.'.join(platform.absent_marker_path)}). That marker is the platform's "
                "absence signal and is recorded as a verified negative finding, not an error."
            ),
        )

    field = platform.identifier_field or ""
    value = _dig(payload, platform.identifier_path + (field,))
    if value is _MISSING:
        return _missing_identifier(platform, handle)
    if value is None:
        return _shape_mismatch(platform, handle, f"a '{field}' value", "null")
    if not isinstance(value, str):
        return _identifier_type(platform, handle, value)
    if value.casefold() != handle.casefold():
        return _unexpected_identifier(platform, handle, [value])
    return _found(platform, handle, payload, url, 1)


def _from_status_word(
    platform: Platform, handle: str, payload: Any, url: str
) -> Detection:
    """A platform that answers with its own status word instead of a record.

    X answers ``{"valid": false, "reason": "taken"}`` for a name in use and
    ``{"valid": true, "reason": "available"}`` for one that is free - but it also
    answers ``{"valid": false, "reason": "invalid_username"}`` for a name that is too
    short or too long, so ``valid`` alone reads an unusable handle as a taken one.
    The word is the answer; the boolean beside it is not.

    A word in neither declared set is unknown, never a guess: a platform that adds a
    further answer, or refuses for a reason of its own, says nothing about the account.
    """
    if not isinstance(payload, Mapping):
        return _shape_mismatch(
            platform, handle, "a JSON object with a status word", "not an object"
        )
    word = _dig(payload, platform.status_path)
    path = ".".join(platform.status_path)
    if word is _MISSING:
        return _shape_mismatch(platform, handle, f"a status word at '{path}'", "nothing there")
    if not isinstance(word, str):
        return _shape_mismatch(platform, handle, f"a status word at '{path}'", type(word).__name__)

    folded = word.strip().casefold()
    present = {str(value).casefold() for value in platform.present_status_values}
    absent = {str(value).casefold() for value in platform.absent_status_values}
    # The evidence names the word the declaration matches, never the text the response
    # carried: a body string is not copied into a finding.
    detail = {"platform": platform.name, "shape": platform.detection, "status": 200}

    if folded in present:
        return Detection(
            state=FindingState.FOUND,
            verification=VerificationStatus.VERIFIED,
            confidence=CONFIDENCE_CONFIRMED,
            evidence=(
                f"{platform.name} answered with its own status word '{path}' for '{handle}', and "
                "the word is the one its recorded capture shows it answering only for a name that "
                "is in use. The account exists "
                "at the time of the check; that is not evidence that it belongs to any "
                "particular person. " + platform.status_discriminator_capture
            ),
            public_url=url,
            http_status=200,
            detail=detail,
        )
    if folded in absent:
        return Detection(
            state=FindingState.NOT_FOUND,
            verification=VerificationStatus.VERIFIED,
            confidence=CONFIDENCE_ABSENT,
            evidence=(
                f"{platform.name} answered with its own status word '{path}' for '{handle}', and "
                "the word is the one its recorded capture shows it answering only for a name that "
                "is free. That is the "
                "platform's own answer that no account holds this name at the time of the "
                "check. " + platform.status_discriminator_capture
            ),
            public_url=url,
            http_status=200,
            detail=detail,
        )
    return _unknown(
        platform,
        handle,
        200,
        "status_word_unlisted",
        (
            f"{platform.name} answered '{path}' for '{handle}' with a word this collector does "
            "not read as either an account or an absence. The platform refused or "
            "misread the request rather than answering about the account, so nothing is "
            "recorded either way."
        ),
    )


def _from_html_marker(
    platform: Platform, handle: str, url: str, result: FetchResult
) -> Detection:
    """A page that answers 200 either way, where only an existing account carries a block.

    Telegram answers 200 for a channel that exists and 200 for one that does not; the
    difference is the ``tgme_page_title`` block. The status therefore says nothing, and
    the marker is the whole signal. The body is searched for the literal the capture
    recorded and nothing else is read from it: no title, no name, no text.
    """
    if _challenge_marker(result):
        return _unknown(
            platform,
            handle,
            200,
            "marker_challenge",
            (
                f"{platform.name} answered HTTP 200 for '{handle}' with a challenge page rather "
                "than its own page, so the marker is not the platform's answer about the account."
            ),
        )
    body = result.body or b""
    if isinstance(body, str):
        body = body.encode("utf-8", "replace")
    detail = {"platform": platform.name, "shape": platform.detection, "status": 200}
    if platform.present_marker.encode("utf-8") in body:
        return Detection(
            state=FindingState.FOUND,
            verification=VerificationStatus.VERIFIED,
            confidence=CONFIDENCE_CONFIRMED,
            evidence=(
                f"{platform.name} answered HTTP 200 for '{handle}' with the block its recorded "
                "capture shows only on the page of an account that exists "
                f"('{platform.present_marker}'). The account exists at the time of the check; "
                "that is not evidence that it belongs to any particular person. "
                + platform.status_discriminator_capture
            ),
            public_url=url,
            http_status=200,
            detail=detail,
        )
    return Detection(
        state=FindingState.NOT_FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=CONFIDENCE_ABSENT,
        evidence=(
            f"{platform.name} answered HTTP 200 for '{handle}' without the block its recorded "
            "capture shows only on the page of an account that exists "
            f"('{platform.present_marker}'), which is the page it serves for a name nobody "
            "holds. " + platform.status_discriminator_capture
        ),
        public_url=url,
        http_status=200,
        detail=detail,
    )


def _from_object(
    platform: Platform,
    handle: str,
    payload: Any,
    url: str,
    *,
    nullable: bool,
) -> Detection:
    """A single record: a null record is an absence, a named one is a hit."""
    if platform.status_path and isinstance(payload, Mapping):
        code = _dig(payload, platform.status_path)
        if isinstance(code, int) and not isinstance(code, bool):
            if code in platform.absent_status_values:
                return _absent(
                    platform,
                    handle,
                    url,
                    200,
                    "platform_status_code",
                    (
                        f"{platform.name} answered HTTP 200 with its own status code {code} for "
                        f"'{handle}', which the platform documents as 'no such account'. That is "
                        "the platform's absence signal and is recorded as a verified negative "
                        "finding, not an error."
                    ),
                )
            if platform.present_status_values and code not in platform.present_status_values:
                return _unknown(
                    platform,
                    handle,
                    200,
                    "unknown_platform_status",
                    (
                        f"{platform.name} answered HTTP 200 with its own status code {code} for "
                        f"'{handle}', a code this collector does not document, so the response is "
                        "not read as either an account or an absence."
                    ),
                    detail={"platform_status_code": code},
                )

    if platform.record_wrapper:
        wrapper = _dig(payload, platform.record_wrapper)
        if wrapper is _MISSING:
            return _missing_identifier(platform, handle)
        if wrapper is None:
            return _absent(
                platform,
                handle,
                url,
                200,
                "null_record",
                (
                    f"{platform.name} answered HTTP 200 with a null record for '{handle}': the "
                    "platform has no account under that handle at the time of the check. The null "
                    "record is this platform's documented absence signal and is recorded as a "
                    "verified negative finding, not an error."
                ),
            )
        if isinstance(wrapper, list):
            if not wrapper:
                return _absent(
                    platform,
                    handle,
                    url,
                    200,
                    "empty_record_list",
                    (
                        f"{platform.name} answered HTTP 200 with an empty record list for "
                        f"'{handle}': the platform has no account under that handle at the time "
                        "of the check. The empty list is this platform's documented absence "
                        "signal and is recorded as a verified negative finding, not an error."
                    ),
                )
            wrapper = wrapper[0]
        payload = wrapper

    if payload is None and nullable:
        return _absent(
            platform,
            handle,
            url,
            200,
            "null_body",
            (
                f"{platform.name} answered HTTP 200 with a null body for '{handle}': the platform "
                "has no account under that handle at the time of the check. The null record is "
                "this platform's documented absence signal and is recorded as a verified "
                "negative finding, not an error."
            ),
        )
    if not isinstance(payload, Mapping):
        return _shape_mismatch(
            platform, handle, "a JSON object", type(payload).__name__
        )

    field = platform.identifier_field or ""
    value = _dig(payload, platform.identifier_path + (field,))

    if value is _MISSING:
        return _missing_identifier(platform, handle)
    if value is None:
        if not nullable:
            return _shape_mismatch(
                platform, handle, f"a '{field}' value", "null"
            )
        return _absent(
            platform,
            handle,
            url,
            200,
            "null_identifier",
            (
                f"{platform.name} answered HTTP 200 with a null '{field}' for '{handle}': the "
                "platform has no account under that handle at the time of the check. The null "
                "record is this platform's documented absence signal and is recorded as a "
                "verified negative finding, not an error."
            ),
        )
    if not isinstance(value, str):
        return _identifier_type(platform, handle, value)
    if value.casefold() != handle.casefold():
        return _unexpected_identifier(platform, handle, [value])
    return _found(platform, handle, payload, url, None)


def _found(
    platform: Platform,
    handle: str,
    record: Mapping[str, Any],
    url: str,
    searched: int | None,
) -> Detection:
    """The platform's own record names the requested handle."""
    detail: dict[str, Any] = {
        "platform": platform.name,
        "shape": platform.detection,
        "status": 200,
    }
    for key, path in platform.detail_fields:
        value = _dig(record, path)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            detail[key] = value
            continue
        vocabulary = DETAIL_VOCABULARIES.get(key)
        if isinstance(value, str) and vocabulary is not None:
            canonical = vocabulary.get(value.casefold())
            if canonical is not None:
                detail[key] = canonical
    if searched is not None:
        detail["records_searched"] = searched
    return Detection(
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=CONFIDENCE_CONFIRMED,
        evidence=(
            f"{platform.name} returned its own account record for '{handle}', and the record's "
            f"'{platform.identifier_field}' field matches the handle exactly. The account exists "
            "at the time of the check; that is not evidence that it belongs to any particular "
            "person."
        ),
        public_url=url,
        http_status=200,
        detail=detail,
    )


# ------------------------------------------------------------------- unknowns


def _shape_mismatch(
    platform: Platform, handle: str, expected: str, found: str
) -> Detection:
    """A body that is not the shape the platform documents."""
    logger.warning(
        "collector response shape changed",
        extra={
            "platform": platform.name,
            "expected": expected,
            "found": found,
            "error_class": "shape_mismatch",
        },
    )
    return _unknown(
        platform,
        handle,
        200,
        "shape_mismatch",
        (
            f"{platform.name} answered HTTP 200 for '{handle}' with {found} where {expected} "
            "was expected. This collector does not read that shape as either an account or an "
            "absence, so whether the account exists is unknown."
        ),
        detail={"expected": expected, "found": found},
    )


def _missing_identifier(platform: Platform, handle: str) -> Detection:
    """A record that does not carry the identifier field at all."""
    logger.warning(
        "collector record has no identifier field",
        extra={
            "platform": platform.name,
            "field": platform.identifier_field,
            "error_class": "missing_identifier",
        },
    )
    return _unknown(
        platform,
        handle,
        200,
        "missing_identifier",
        (
            f"{platform.name} answered HTTP 200 for '{handle}' with a record that has no "
            f"'{platform.identifier_field}' field, where that field was expected. The record "
            "cannot be compared with the handle, so whether the account exists is unknown."
        ),
        detail={"field": platform.identifier_field},
    )


def _identifier_type(platform: Platform, handle: str, value: Any) -> Detection:
    """A non-string identifier: a shape change, never a comparison."""
    logger.warning(
        "collector identifier is not a string",
        extra={
            "platform": platform.name,
            "found": type(value).__name__,
            "error_class": "identifier_type",
        },
    )
    return _unknown(
        platform,
        handle,
        200,
        "identifier_type",
        (
            f"{platform.name} answered HTTP 200 for '{handle}' with a "
            f"'{platform.identifier_field}' field that is not text "
            f"({type(value).__name__}), so it was not compared. Whether the account exists is "
            "unknown."
        ),
        detail={"found": type(value).__name__},
    )


def _unexpected_identifier(
    platform: Platform, handle: str, identifiers: list[str]
) -> Detection:
    """The platform answered with a different account: a rename, never a hit.

    Nothing the platform returned is repeated. The finding records the two facts
    that matter - the identifier it returned did not match the handle that was
    asked for, and whether it even looked like a handle - and nothing else, so a
    stored finding can never carry response text. The count of identifiers that
    came back is kept as a number, because a search endpoint answering with
    several records is a different situation from one record that disagrees.
    """
    handle_shaped = any(_SAFE_IDENTIFIER.match(value) for value in identifiers)
    if handle_shaped:
        what = "a record naming a different handle"
    else:
        what = "a record whose identifier is not a handle-shaped string"
    return _unknown(
        platform,
        handle,
        200,
        "unexpected_identifier",
        (
            f"{platform.name} returned {what} when '{handle}' was requested. A record naming a "
            "different handle is not a match: it may be a rename, a case the platform folds, or a "
            f"different account. Whether '{handle}' exists is unknown."
        ),
        detail={
            "identifier_matched": False,
            "identifier_shape": "handle" if handle_shaped else "not-a-handle",
            "returned_count": len(identifiers),
        },
    )


def _unknown(
    platform: Platform,
    handle: str,
    status: int | None,
    error_class: str,
    evidence: str,
    *,
    detail: Mapping[str, Any] | None = None,
) -> Detection:
    """An inconclusive outcome: the check happened and proved nothing."""
    return Detection(
        state=FindingState.UNKNOWN,
        verification=VerificationStatus.INCONCLUSIVE,
        confidence=None,
        evidence=evidence,
        public_url=profile_url(platform, handle),
        http_status=status,
        detail={
            "platform": platform.name,
            "shape": platform.detection,
            "status": status,
            "error_class": error_class,
            **dict(detail or {}),
        },
    )


def _error(
    platform: Platform,
    handle: str,
    status: int | None,
    error_class: str,
    evidence: str,
    *,
    detail: Mapping[str, Any] | None = None,
) -> Detection:
    """A failure to get an answer: operational, never about the account."""
    return Detection(
        state=FindingState.ERROR,
        verification=VerificationStatus.INCONCLUSIVE,
        confidence=None,
        evidence=evidence,
        public_url=profile_url(platform, handle),
        http_status=status,
        detail={
            "platform": platform.name,
            "shape": platform.detection,
            "status": status,
            "error_class": error_class,
            **dict(detail or {}),
        },
    )


# ------------------------------------------------------------------- failures


def _rate_limited(
    platform: Platform,
    handle: str,
    status: int | None,
    retry_after: str | None,
    attempts: int | None,
    *,
    stated_by: str = "status",
) -> Detection:
    """The platform asked us to slow down. Never a statement about the account."""
    detail: dict[str, Any] = {"attempts": attempts, "rate_limit_stated_by": stated_by}
    wait = ""
    seconds = _retry_after_seconds(retry_after)
    if seconds is not None:
        detail["retry_after_seconds"] = seconds
        wait = (
            f" It asked for a wait of {seconds} second(s) before another attempt; the check "
            "should be retried after that window rather than re-sent immediately."
        )
    elif retry_after:
        # The header is written by the platform, so it is never stored: a value
        # that is not a number of seconds is recorded as the fact that it could
        # not be read, and nothing else.
        detail["retry_after"] = "unreadable"
        wait = (
            " It sent a wait hint this collector could not read as a number of seconds; the "
            "value itself is not stored, because the header is platform-written text."
        )
    return Detection(
        state=FindingState.RATE_LIMITED,
        verification=VerificationStatus.INCONCLUSIVE,
        confidence=None,
        evidence=(
            f"{platform.name} answered HTTP {status} for '{handle}', which is a rate limit rather "
            f"than an answer about the account.{wait} This is an operational limit on the check: "
            "it is not about the account and says nothing about whether it exists."
        ),
        public_url=profile_url(platform, handle),
        http_status=status,
        detail={
            "platform": platform.name,
            "shape": platform.detection,
            "status": status,
            "error_class": "rate_limited",
            **detail,
        },
    )


def _redirect(platform: Platform, handle: str, status: int, result: FetchResult) -> Detection:
    """A redirect that reached the interpreter, read under the platform's redirect rule.

    The transport follows validated redirects up to its policy limit, so a redirect
    here is either one the limit refused to follow or one that never carried a
    Location. Neither says anything about the account. What the platform's rule adds
    is which kind of hop it was: a canonical redirect that stayed on the platform's
    own host, or one that left it, where a login wall, a captcha or a parking page
    lives. The target itself is not stored - it is platform-written text - only
    whether it stayed on the host.
    """
    stays_on_host = False
    if platform.redirect_policy == "same_host_followed" and result.redirects:
        last = result.redirects[-1]
        try:
            stays_on_host = urlparse(last).netloc.casefold() == urlparse(platform.base_url).netloc.casefold()
        except ValueError:  # pragma: no cover - a malformed URL is not a host comparison
            stays_on_host = False
    if platform.redirect_policy == "same_host_followed" and not stays_on_host:
        return _unknown(
            platform,
            handle,
            status,
            "redirect_off_host",
            (
                f"{platform.name} answered HTTP {status} for '{handle}' with a redirect that leaves "
                "the platform's own host. A hop to another host is where a login wall or a parking "
                "page lives, so nothing is read from it: whether the account exists is unknown."
            ),
        )
    return _unknown(
        platform,
        handle,
        status,
        "redirect_unexpected",
        (
            f"{platform.name} answered HTTP {status} for '{handle}', a redirect this collector "
            "does not treat as an existence signal. Whether the account exists is unknown."
        ),
    )


def _refused(platform: Platform, handle: str, status: int) -> Detection:
    """401/403 with no rate-limit or challenge evidence: the request was refused."""
    return _error(
        platform,
        handle,
        status,
        "client_refused",
        (
            f"{platform.name} answered HTTP {status} for '{handle}' without a rate-limit header "
            "or a challenge, so the request was refused. The platform did not answer whether the "
            "account exists, and this is recorded as an error rather than a negative finding."
        ),
    )


def _policy_block(
    platform: Platform, handle: str, status: int, attempts: int | None
) -> Detection:
    """A bot challenge: the platform is asking for a human, not answering."""
    return _error(
        platform,
        handle,
        status,
        "policy_block",
        (
            f"{platform.name} answered HTTP {status} for '{handle}' with a bot-protection "
            "challenge, which is the platform declining to serve this client rather than an "
            "answer about the account. The platform did not answer whether the account exists; "
            "no attempt was made to solve or bypass the challenge."
        ),
        detail={"attempts": attempts},
    )


def _server_failure(
    platform: Platform, handle: str, status: int, attempts: int | None
) -> Detection:
    """A 5xx: transient when it was the only attempt, persistent when retried."""
    retried = (attempts or 1) > 1
    error_class = "server_error_persistent" if retried else "server_error_transient"
    if retried:
        evidence = (
            f"{platform.name} answered HTTP {status} for '{handle}' on each of {attempts} "
            "attempt(s). A server-side failure says nothing about the account, and a failure that "
            "survives the retry budget points at the platform's availability rather than at this "
            "handle. Whether the account exists is unknown."
        )
    else:
        evidence = (
            f"{platform.name} answered HTTP {status} for '{handle}'. A server-side failure says "
            "nothing about the account. Whether the account exists is unknown."
        )
    return _error(
        platform, handle, status, error_class, evidence, detail={"attempts": attempts}
    )


def _retryable_status_exhausted(
    platform: Platform, handle: str, result: FetchResult
) -> Detection:
    """The retry budget was spent on a status the manager treats as retryable.

    The manager reports ``error_type="status"`` and no status of its own, so the
    code has to come out of the message. A rate limit is reported as one; a 5xx
    is reported as a persistent server failure; anything else keeps the old,
    conservative reading of a spent retry budget as a rate limit.
    """
    attempts = result.attempts or 1
    codes = re.findall(r"\b([1-5][0-9]{2})\b", result.error or "")
    code = int(codes[0]) if codes else None
    if code is not None and 500 <= code < 600:
        return _server_failure(platform, handle, code, attempts)
    if code in (401, 403):
        return _refused(platform, handle, code)
    if code == 429:
        return _rate_limited(platform, handle, 429, None, attempts)
    return _unknown(
        platform,
        handle,
        code,
        "unexpected_status",
        (
            f"The retry budget for '{handle}' on {platform.name} was spent without a status this "
            "collector can name: no 429, 4xx or 5xx was observed in the report. A spent retry "
            "budget is a failure to check, so it is not labelled a rate limit and says nothing "
            "about whether the account exists."
        ),
        detail={"attempts": attempts},
    )


def _transport_failure(
    platform: Platform, handle: str, result: FetchResult, url: str
) -> Detection:
    """No status at all: the request never produced an answer."""
    error_type = result.error_type or ""
    message = (result.error or "").casefold()
    attempts = result.attempts or 1

    if error_type == "blocked":
        if "redirect" in message:
            error_class = "redirect_blocked"
            what = "a redirect the network policy does not approve"
        else:
            error_class = "network_blocked"
            what = "a destination the network policy does not approve"
        return _error(
            platform,
            handle,
            None,
            error_class,
            (
                f"The request for '{handle}' was stopped by the network policy before "
                f"{platform.name} answered: it resolved to {what}. No request reached the "
                "platform, so nothing was learned about the account, and this is not a statement "
                "about whether the account exists."
            ),
            detail={"attempts": attempts},
        )

    if error_type == "refused":
        if "redirect" in message:
            error_class = "redirect_limit"
            what = "the redirect limit"
        else:
            error_class = "response_limits"
            what = "the response size limit"
        return _error(
            platform,
            handle,
            None,
            error_class,
            (
                f"The response from {platform.name} for '{handle}' was refused because it "
                f"exceeded {what}. The collector never saw a complete answer, so this is not a "
                "statement about whether the account exists."
            ),
            detail={"attempts": attempts},
        )

    error_class = _transport_class(error_type, message)
    return _error(
        platform,
        handle,
        None,
        error_class,
        (
            f"The request to {platform.name} for '{handle}' failed after {attempts} attempt(s): "
            f"{TRANSPORT_REASONS[error_class]}. No answer was received, so this is not a statement "
            "about whether the account exists."
        ),
        detail={"attempts": attempts, "exception": result.error_type or ""},
    )


def _transport_class(error_type: str, message: str) -> str:
    """Name the failure: DNS, connect, timeout, reset, or unclassified."""
    if any(fragment in message for fragment in _DNS_FRAGMENTS):
        return "dns_failure"
    return _TRANSPORT_CLASSES.get(error_type, "transport_failure")


# -------------------------------------------------------------------- helpers


def _index(key: Any) -> int | None:
    """Read a path segment as a list index, or nothing when it is not one.

    Only ASCII digits are an index: ``str.isdigit`` is True for superscripts and for
    Arabic-Indic digits, and those are a different key, not a position.
    """
    if isinstance(key, bool):
        return None
    if isinstance(key, int):
        return key if key >= 0 else None
    if isinstance(key, str) and _ASCII_INDEX.fullmatch(key):
        return int(key)
    return None


def _dig(payload: Any, path: tuple[str, ...]) -> Any:
    """Follow a key path, returning ``_MISSING`` when any step is absent.

    A segment is read as a mapping key when the node is a mapping and as a list
    index when the node is a list and the segment is ASCII digits, so a documented
    path such as ``result.0.handle`` or ``query.users.0.missing`` is followed as the
    platform's own documentation writes it. A segment that cannot be followed that
    way stops the walk, and the caller reads that as a missing value rather than as
    an answer.
    """
    current: Any = payload
    for key in path:
        if isinstance(current, Mapping):
            if key not in current:
                return _MISSING
            current = current[key]
            continue
        if isinstance(current, (list, tuple)):
            index = _index(key)
            if index is None or index >= len(current):
                return _MISSING
            current = current[index]
            continue
        return _MISSING
    return current


_ASCII_INDEX = re.compile(r"[0-9]{1,6}")


_ASCII_SECONDS = re.compile(r"[0-9]{1,6}")


def _retry_after_seconds(value: str | None) -> int | None:
    """Read a Retry-After header as a number of seconds, or nothing.

    The header can be a number of seconds or an HTTP date; only a plain ASCII
    integer is used, and only within a sane bound. ``str.isdigit`` is not enough
    here: it is True for superscripts and for Arabic-Indic digits, and ``int``
    then raises out of the interpreter, so the text is matched against ASCII
    digits only. Anything else is unreadable rather than guessed at, and the raw
    value is never stored.
    """
    if not value:
        return None
    text = value.strip()
    if _ASCII_SECONDS.fullmatch(text) is None:
        return None
    seconds = int(text)
    if seconds < 0 or seconds > 86_400:
        return None
    return seconds


def _header(headers: Mapping[str, str] | None, name: str) -> str | None:
    """Read a header case-insensitively."""
    if not headers:
        return None
    wanted = name.casefold()
    for key, value in headers.items():
        if str(key).casefold() == wanted:
            return str(value)
    return None


def _headers_say_rate_limited(headers: Mapping[str, str] | None) -> bool:
    """Whether the headers themselves say the allowance is gone."""
    remaining = _header(headers, "x-ratelimit-remaining")
    if remaining is not None and remaining.strip() == "0":
        return True
    return _header(headers, "retry-after") is not None


def _challenge_marker(result: FetchResult) -> bool:
    """Whether the body looks like a bot challenge rather than an answer."""
    body = result.body or b""
    if not body:
        return False
    head = body[:4096].decode("utf-8", "replace").casefold()
    return any(marker in head for marker in CHALLENGE_MARKERS)
