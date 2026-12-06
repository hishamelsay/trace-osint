"""Error classification (Phase 3.1.4).

Phase 3.0 acceptance criterion 5 asks that policy blocks, rate limits with and
without ``retry-after``, DNS failures, connect versus total timeouts, transient
versus persistent ``5xx`` and a redirect to an unapproved host are distinguished,
tested, and each has its own evidence sentence.

The mechanism is one closed vocabulary, ``ERROR_CLASSES``, carried in
``Detection.detail["error_class"]``. The tests below do three things:

* drive every class from a real ``FetchResult`` and assert the class and state;
* assert the vocabulary is closed - every class in ``ERROR_CLASSES`` is
  reachable, and no detection invents a class outside it;
* assert the evidence sentences differ, so a reader can tell the situations
  apart without parsing structured detail.
"""

from __future__ import annotations

import pytest

from app.collectors.control import calibrate
from app.collectors.detection import ERROR_CLASSES
from app.collectors.models import Platform
from app.core.states import FindingState
from dataclasses import replace

from tests.capture_fixtures import observed
from tests.collectors_shared import collector, json_response, response

#: The platform every status, header and transport case is asked of: it is status-only,
#: so what it answers about the account is the status, which is what these cases vary.
GITHUB = "github"

#: The platform the five response-shape cases are asked of: a body shape. GitHub used to
#: carry these too, and no longer reads a body at all, so a case about reading one is
#: asked of a platform that does.
BODY = "codeberg"

#: ``label`` -> the platform that answers it. Everything not named here is asked of
#: ``GITHUB``.
BODY_SHAPE_CASES = frozenset(
    {
        "absent-shape-unverified",
        "not-json",
        "shape-mismatch",
        "missing-identifier",
        "identifier-type",
        "unexpected-identifier",
    }
)


def subject(label: str) -> str:
    """The platform a case is asked of."""
    return BODY if label in BODY_SHAPE_CASES else GITHUB


def html(body: str, status: int = 403) -> object:
    """A canned HTML response."""
    return response(status=status, body=body.encode("utf-8"), headers={"content-type": "text/html"})


#: ``label -> (FetchResult, expected state, expected error class)``.
CASES: dict[str, tuple[object, FindingState, str]] = {
    # --- rate limits, with and without a stated wait
    "rate-limit-429": (response(status=429), FindingState.RATE_LIMITED, "rate_limited"),
    "rate-limit-429-retry-after": (
        response(status=429, headers={"Retry-After": "120"}),
        FindingState.RATE_LIMITED,
        "rate_limited",
    ),
    "rate-limit-403-remaining-zero": (
        response(status=403, headers={"X-RateLimit-Remaining": "0"}),
        FindingState.RATE_LIMITED,
        "rate_limited",
    ),
    "rate-limit-exhausted-retries": (
        response(status=None, error="429 after retries", error_type="status", attempts=2),
        FindingState.RATE_LIMITED,
        "rate_limited",
    ),
    "retry-budget-without-a-status": (
        response(status=None, error="gave up", error_type="status", attempts=3),
        FindingState.UNKNOWN,
        "unexpected_status",
    ),
    # --- a 404 that is not the platform's own absent shape
    "absent-shape-unverified": (
        response(
            status=404,
            body=b"<html><body>nginx 404 upstream gone</body></html>",
            headers={"content-type": "text/html"},
        ),
        FindingState.UNKNOWN,
        "absent_shape_unverified",
    ),
    # --- refusals and blocks
    "refused-401": (response(status=401), FindingState.ERROR, "client_refused"),
    "refused-403": (response(status=403), FindingState.ERROR, "client_refused"),
    "policy-block-captcha": (
        html("<html><body><h1>Please solve the CAPTCHA</h1></body></html>"),
        FindingState.ERROR,
        "policy_block",
    ),
    "policy-block-cloudflare": (
        html("<html><title>Just a moment...</title><body>Checking your browser</body></html>"),
        FindingState.ERROR,
        "policy_block",
    ),
    # --- server failures, transient versus persistent
    "server-error-transient": (response(status=500), FindingState.ERROR, "server_error_transient"),
    "server-error-persistent": (
        response(status=503, attempts=3),
        FindingState.ERROR,
        "server_error_persistent",
    ),
    "server-error-exhausted-retries": (
        response(status=None, error="503 after retries", error_type="status", attempts=2),
        FindingState.ERROR,
        "server_error_persistent",
    ),
    # --- statuses that are not existence signals
    "redirect": (response(status=302), FindingState.UNKNOWN, "redirect_unexpected"),
    "unexpected-status": (response(status=418), FindingState.UNKNOWN, "unexpected_status"),
    # --- transport failures
    "dns-failure": (
        response(status=None, error="[Errno -2] Name or service not known", error_type="ClientConnectorDNSError"),
        FindingState.ERROR,
        "dns_failure",
    ),
    "dns-failure-plain-connector": (
        response(status=None, error="getaddrinfo failed", error_type="ClientConnectorError"),
        FindingState.ERROR,
        "dns_failure",
    ),
    "connect-timeout": (
        response(status=None, error="connect timeout", error_type="ConnectionTimeoutError"),
        FindingState.ERROR,
        "connect_timeout",
    ),
    "total-timeout": (
        response(status=None, error="total timeout", error_type="ServerTimeoutError"),
        FindingState.ERROR,
        "total_timeout",
    ),
    "connection-reset": (
        response(status=None, error="connection reset by peer", error_type="ClientPayloadError"),
        FindingState.ERROR,
        "connection_reset",
    ),
    "connect-failure": (
        response(status=None, error="cannot connect", error_type="ClientConnectorError"),
        FindingState.ERROR,
        "connect_failure",
    ),
    "transport-unclassified": (
        response(status=None, error="boom", error_type="RuntimeError"),
        FindingState.ERROR,
        "transport_failure",
    ),
    # --- network policy
    "network-blocked": (
        response(status=None, error="destination not approved", error_type="blocked"),
        FindingState.ERROR,
        "network_blocked",
    ),
    "redirect-blocked": (
        response(status=None, error="redirect to unapproved host", error_type="blocked"),
        FindingState.ERROR,
        "redirect_blocked",
    ),
    "response-limits": (
        response(status=None, error="response exceeded 524288 bytes", error_type="refused"),
        FindingState.ERROR,
        "response_limits",
    ),
    "redirect-limit": (
        response(status=None, error="too many redirects", error_type="refused"),
        FindingState.ERROR,
        "redirect_limit",
    ),
    # --- response shapes
    "not-json": (response(body=b"<html>challenge</html>"), FindingState.UNKNOWN, "not_json"),
    "shape-mismatch": (json_response([{"login": "alice"}]), FindingState.UNKNOWN, "shape_mismatch"),
    "missing-identifier": (
        json_response({"id": 1, "name": "Alice"}),
        FindingState.UNKNOWN,
        "missing_identifier",
    ),
    "identifier-type": (json_response({"login": 4711}), FindingState.UNKNOWN, "identifier_type"),
    "unexpected-identifier": (
        json_response({"login": "alice-renamed"}),
        FindingState.UNKNOWN,
        "unexpected_identifier",
    ),
}

#: Classes that only a platform-specific shape or a broken catalog entry can
#: produce, tested separately below.
SHAPE_ONLY = ("unknown_platform_status", "unknown_detection_mode")


@pytest.mark.parametrize("label", sorted(CASES))
def test_each_failure_mode_gets_its_own_class_and_state(label: str) -> None:
    """Every case lands on the documented state and error class."""
    result, state, error_class = CASES[label]
    detection = collector(subject(label)).interpret("alice", result)  # type: ignore[arg-type]
    assert detection.state is state
    assert detection.detail["error_class"] == error_class


@pytest.mark.parametrize("label", sorted(CASES))
def test_every_failure_mode_has_evidence(label: str) -> None:
    """No failure mode is recorded without a sentence a reader can act on."""
    result, _, _ = CASES[label]
    detection = collector(subject(label)).interpret("alice", result)  # type: ignore[arg-type]
    assert detection.evidence.strip()
    assert detection.evidence.rstrip().endswith(".")


def _classes_outside_interpret() -> set[str]:
    """The classes the control probe and a declared-protected platform produce.

    They cannot be produced by ``interpret`` alone: one needs a second live answer,
    the other needs a platform the catalog declares as sitting behind a challenge.
    They are driven here, from a real recorded absence, so the closure assertion
    below stays a statement about what the code can actually emit. The absence is a
    body platform's, because that is where the control probe calibrates against a
    captured shape.
    """
    absent = observed(BODY, "absent")
    real = collector(BODY).interpret("alice", absent)
    stale = collector(BODY).interpret(
        "alice",
        response(
            status=404,
            body=b'{"message": "Not Found", "trace_id": "x"}',
            headers={"content-type": "application/json"},
        ),
    )
    unavailable = collector(BODY).interpret(
        "alice", response(status=None, error="dns", error_type="ClientConnectorDNSError")
    )
    protected = replace(collector(BODY).platform, name="protected", protection="cloudflare")
    from app.collectors.detection import interpret

    return {
        calibrate(real, stale, control_handle="zzq123456789").detail["error_class"],
        calibrate(real, unavailable, control_handle="zzq123456789").detail["error_class"],
        interpret(protected, "alice", response(
            status=403,
            body=b"<html>Just a moment: checking your browser</html>",
            headers={"content-type": "text/html"},
        )).detail["error_class"],
    }


#: The classes only the status-only shape can emit.
STATUS_ONLY = ("status_challenge", "status_redirected_away")


def _status_only_classes() -> set[str]:
    """The status-only classes, driven through the platform that declares the shape.

    A status-only class is reachable only through a platform whose definition records
    the capture showing its status discriminating between an existing account and a
    missing one. A platform without that capture cannot be built with this shape at
    all - ``tests/test_html_status.py`` pins that refusal - so this is the whole set
    of ways these two classes can be produced.
    """
    github = collector(GITHUB).platform
    assert github.detection == "html_status"
    assert github.status_discriminator_capture, "the shape needs its capture on record"
    asked = github.api_template.replace("{value}", "alice")
    challenged = collector(GITHUB).interpret(
        "alice",
        response(
            status=200,
            body=b"<html><title>Just a moment...</title></html>",
            headers={"content-type": "text/html"},
            url=asked,
        ),
    )
    away = collector(GITHUB).interpret(
        "alice", response(status=200, url="https://github.com/login")
    )
    produced = {challenged.detail["error_class"], away.detail["error_class"]}
    assert produced == set(STATUS_ONLY), produced
    return produced


def test_the_vocabulary_is_closed_and_every_class_is_reachable() -> None:
    """Every documented class can actually be produced by the code."""
    produced = {error_class for _, _, error_class in CASES.values()}
    produced |= set(SHAPE_ONLY)
    produced |= _classes_outside_interpret()
    produced |= _status_only_classes()
    assert produced == set(ERROR_CLASSES)
    assert len(ERROR_CLASSES) == len(set(ERROR_CLASSES))


@pytest.mark.parametrize("label", sorted(CASES))
def test_no_detection_invents_a_class_outside_the_vocabulary(label: str) -> None:
    """A class outside ``ERROR_CLASSES`` would be an undocumented failure mode."""
    result, _, _ = CASES[label]
    detection = collector(subject(label)).interpret("alice", result)  # type: ignore[arg-type]
    assert detection.detail["error_class"] in ERROR_CLASSES


def test_no_two_classes_share_an_evidence_sentence() -> None:
    """The sentence identifies the class: no wording is reused across classes."""
    by_class: dict[str, set[str]] = {}
    for label, (result, _, error_class) in CASES.items():
        detection = collector(subject(label)).interpret("alice", result)  # type: ignore[arg-type]
        by_class.setdefault(error_class, set()).add(detection.evidence)
    owner: dict[str, str] = {}
    for error_class, sentences in by_class.items():
        for sentence in sentences:
            assert sentence not in owner, (
                f"'{error_class}' reuses a sentence from '{owner[sentence]}'"
            )
            owner[sentence] = error_class


def test_rate_limit_sentences_differ_when_a_wait_is_stated() -> None:
    """The one class with two situations keeps them apart in the evidence."""
    plain = collector(GITHUB).interpret("alice", response(status=429))
    waiting = collector(GITHUB).interpret(
        "alice", response(status=429, headers={"Retry-After": "120"})
    )
    assert plain.state is waiting.state is FindingState.RATE_LIMITED
    assert plain.detail["error_class"] == waiting.detail["error_class"]
    assert plain.evidence != waiting.evidence
    assert "retry_after_seconds" not in plain.detail
    assert waiting.detail["retry_after_seconds"] == 120


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("server-error-transient", "server-error-persistent"),
        ("connect-timeout", "total-timeout"),
        ("dns-failure", "connect-failure"),
        ("network-blocked", "redirect-blocked"),
        ("response-limits", "redirect-limit"),
        ("policy-block-captcha", "refused-403"),
    ],
)
def test_pairs_that_must_not_be_confused_differ_in_both_class_and_evidence(
    left: str, right: str
) -> None:
    """The pairs criterion 5 names are separated by class and by sentence."""
    left_result, _, left_class = CASES[left]
    right_result, _, right_class = CASES[right]
    left_detection = collector(GITHUB).interpret("alice", left_result)  # type: ignore[arg-type]
    right_detection = collector(GITHUB).interpret("alice", right_result)  # type: ignore[arg-type]
    assert left_class != right_class
    assert left_detection.evidence != right_detection.evidence


def test_rate_limit_with_a_stated_wait_names_the_wait() -> None:
    """A ``retry-after`` value is carried into the evidence, not dropped."""
    detection = collector(GITHUB).interpret(
        "alice", response(status=429, headers={"Retry-After": "120"})
    )
    assert "120" in detection.evidence
    assert detection.detail["retry_after_seconds"] == 120


def test_rate_limit_without_a_stated_wait_does_not_invent_one() -> None:
    """No wait is mentioned when the platform did not state one."""
    detection = collector(GITHUB).interpret("alice", response(status=429))
    assert "retry_after" not in detection.detail
    assert "wait" not in detection.evidence


def test_persistent_server_failure_names_the_attempt_count() -> None:
    """A retried 5xx says how many attempts it took."""
    detection = collector(GITHUB).interpret("alice", response(status=503, attempts=3))
    assert "3 attempt(s)" in detection.evidence
    assert detection.detail["attempts"] == 3


def test_unknown_platform_status_code_is_neither_absence_nor_hit() -> None:
    """A code outside the documented set is reported as unknown, never guessed."""
    detection = collector("keybase").interpret(
        "alice", json_response({"status": {"code": 999, "name": "WHATEVER"}, "them": None})
    )
    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "unknown_platform_status"
    assert detection.detail["platform_status_code"] == 999


def test_unknown_detection_mode_is_reported_not_crashed() -> None:
    """An unreadable shape cannot be declared; built around the model, it still reports."""
    with pytest.raises(ValueError, match="does not support"):
        Platform(
            name="broken",
            category="other",
            api_template="https://example.test/{value}",
            profile_template="https://example.test/{value}",
            detection="xml",
            identifier_field="login",
            policy_url="https://example.test/policy",
            policy_note="test fixture",
            rate_limit_note="test fixture",
            base_url="https://example.test",
        )

    broken = Platform(
        name="broken",
        category="other",
        api_template="https://example.test/{value}",
        profile_template="https://example.test/{value}",
        detection="json_object",
        identifier_field="login",
        policy_url="https://example.test/policy",
        policy_note="test fixture",
        rate_limit_note="test fixture",
        base_url="https://example.test",
    )
    object.__setattr__(broken, "detection", "xml")
    from app.collectors import UsernameCollector

    detection = UsernameCollector(broken).interpret("alice", json_response({"login": "alice"}))
    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "unknown_detection_mode"


def test_policy_block_is_never_reported_as_an_absence() -> None:
    """A challenge page for a handle that exists must not read as 'no account'."""
    detection = collector(GITHUB).interpret(
        "alice", html("<html>Attention Required! cf-challenge</html>")
    )
    assert detection.state is FindingState.ERROR
    assert detection.state is not FindingState.NOT_FOUND


def test_an_unreadable_retry_after_is_never_stored() -> None:
    """The header is platform-written text; only a parsed number may be kept."""
    detection = collector(GITHUB).interpret(
        "alice", response(status=429, headers={"Retry-After": "EVIL-PLATFORM-TEXT"})
    )

    assert detection.state is FindingState.RATE_LIMITED
    assert detection.detail["retry_after"] == "unreadable"
    assert "EVIL-PLATFORM-TEXT" not in str(detection.detail)
    assert "EVIL-PLATFORM-TEXT" not in detection.evidence
    assert "could not read as a number of seconds" in detection.evidence


def test_a_spent_retry_budget_is_not_labelled_a_rate_limit() -> None:
    """Without an observed 429 the class is not guessed; the check is unknown."""
    detection = collector(GITHUB).interpret(
        "alice", response(status=None, error="gave up", error_type="status", attempts=3)
    )

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "unexpected_status"
    assert detection.detail["error_class"] != "rate_limited"
    assert "HTTP 429" not in detection.evidence
    assert "not labelled a rate limit" in detection.evidence


def test_a_server_supplied_message_never_reaches_a_finding() -> None:
    """A transport failure stores its class, never the message the peer wrote."""
    detection = collector(GITHUB).interpret(
        "alice",
        response(status=None, error="EVIL-SERVER-TEXT", error_type="ClientConnectorError"),
    )

    assert detection.state is FindingState.ERROR
    assert "EVIL-SERVER-TEXT" not in detection.evidence
    assert "EVIL-SERVER-TEXT" not in str(detection.detail)
    assert detection.detail["exception"] == "ClientConnectorError"
