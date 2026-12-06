"""Evidence quality (Phase 3.1.5).

Phase 3.0 acceptance criterion 6: evidence text is asserted for every state and
never contains response body content.

A finding is read by a person deciding what to do next, and it is stored,
listed and exported. So the sentence has to carry three things - what was
observed, what it does not prove, and what the reader may conclude - and it has
to carry them without copying a single byte of the platform's response. These
tests pin both halves down for every state the interpreter can produce.
"""

from __future__ import annotations

import json

import pytest

from dataclasses import replace

from app.collectors import PLATFORMS, UsernameCollector, platform_by_name
from app.collectors.detection import CONFIDENCE_INDICATOR, ERROR_CLASSES
from app.core.states import FindingState, VerificationStatus
from tests.capture_fixtures import observed
from tests.collectors_shared import (
    BODY_MARKER,
    collector,
    json_response,
    mark_every_string,
    response,
)

#: One canned response per state, for the platform-neutral assertions.
STATE_CASES: dict[str, object] = {
    "found": json_response({"login": "alice", "id": 1, "type": "User"}),
    "not_found": observed("github", "absent"),
    "unknown": json_response({"login": "alice-renamed"}),
    "rate_limited": response(status=429, headers={"Retry-After": "60"}),
    "error": response(status=500, attempts=2),
    "transport": response(status=None, error="cannot connect", error_type="ClientConnectorError"),
}

#: Every key the interpreter is allowed to put in ``detail``.
DETAIL_KEYS = {
    "platform",
    "shape",
    "status",
    "absence",
    "error_class",
    "identifier_matched",
    "identifier_shape",
    "returned_count",
    "records_searched",
    "account_type",
    "retry_after",
    "retry_after_seconds",
    # What stated the rate limit: the platform's status, or its own headers. A
    # closed vocabulary, so it carries no platform-written text.
    "rate_limit_stated_by",
    "content_type",
    "attempts",
    "exception",
    "expected",
    "found",
    "field",
    "platform_status_code",
}


@pytest.mark.parametrize("case", sorted(STATE_CASES))
def test_every_state_has_a_sentence_that_reads_as_one(case: str) -> None:
    """Evidence is a complete sentence about one platform, not a fragment."""
    detection = collector("github").interpret("alice", STATE_CASES[case])  # type: ignore[arg-type]
    assert detection.evidence.strip()
    assert detection.evidence.rstrip().endswith(".")
    assert detection.evidence.startswith("github") or "github" in detection.evidence
    assert len(detection.evidence) <= 600
    assert "\n" not in detection.evidence


@pytest.mark.parametrize("platform", [platform.name for platform in PLATFORMS])
def test_no_body_content_reaches_the_evidence(platform: str) -> None:
    """A marker planted in every string of the body never appears in evidence."""
    payloads = [
        {"login": "alice", "id": 1, "type": "User", "name": "Alice", "bio": "hello"},
        {"status": {"code": 0}, "them": [{"basics": {"username": "alice"}}]},
        {"kind": "t2", "data": {"name": "alice"}},
        [{"username": "alice"}],
        {"id": "alice"},
        {"login": "alice-renamed"},
    ]
    for payload in payloads:
        canned = json_response(mark_every_string(payload))
        detection = collector(platform).interpret("alice", canned)
        assert BODY_MARKER not in detection.evidence
        assert BODY_MARKER not in json.dumps(detection.detail, default=str)


@pytest.mark.parametrize("platform", [platform.name for platform in PLATFORMS])
def test_html_bodies_are_never_quoted(platform: str) -> None:
    """A challenge page's text is not copied into the finding."""
    body = "<html><body>Attention Required! " + BODY_MARKER + " cf-challenge</body></html>"
    detection = collector(platform).interpret("alice", response(status=403, body=body.encode()))
    assert BODY_MARKER not in detection.evidence
    assert "Attention Required" not in detection.evidence


@pytest.mark.parametrize("case", sorted(STATE_CASES))
def test_detail_is_storable_and_short(case: str) -> None:
    """Structured detail is JSON-serialisable and holds no long free text."""
    detection = collector("github").interpret("alice", STATE_CASES[case])  # type: ignore[arg-type]
    assert set(detection.detail) <= DETAIL_KEYS
    serialised = json.dumps(detection.detail, default=str)
    assert len(serialised) <= 400
    for value in detection.detail.values():
        if isinstance(value, str):
            assert len(value) <= 120


@pytest.mark.parametrize("case", sorted(STATE_CASES))
def test_confidence_and_verification_match_the_state(case: str) -> None:
    """Definitive findings are verified with a score; the rest are inconclusive.

    The one exception is a shape the same host also returns for a route that does
    not exist (Phase 3.2.4): the state is still definitive, but the claim is an
    indicator, so it carries the indicator score rather than the verified one.
    """
    detection = collector("github").interpret("alice", STATE_CASES[case])  # type: ignore[arg-type]
    if str(detection.detail.get("absence", "")).endswith("_shared_with_route"):
        assert detection.verification is VerificationStatus.INDICATOR
        assert detection.confidence == CONFIDENCE_INDICATOR
    elif detection.is_definitive:
        assert detection.verification is VerificationStatus.VERIFIED
        assert detection.confidence is not None and 0 < detection.confidence <= 1
    else:
        assert detection.verification is VerificationStatus.INCONCLUSIVE
        assert detection.confidence is None


@pytest.mark.parametrize("case", sorted(STATE_CASES))
def test_non_definitive_states_name_their_error_class(case: str) -> None:
    """Every inconclusive or failed check says which failure it was."""
    detection = collector("github").interpret("alice", STATE_CASES[case])  # type: ignore[arg-type]
    if not detection.is_definitive:
        assert detection.detail["error_class"] in ERROR_CLASSES


def test_absence_says_it_is_a_statement_about_a_moment() -> None:
    """A negative finding is bounded in time, and says so."""
    detection = collector("github").interpret("alice", observed("github", "absent"))
    assert detection.state is FindingState.NOT_FOUND
    assert "at the time of the check" in detection.evidence
    # github's absence rests on the status its capture shows discriminating, and the
    # sentence quotes that capture rather than asking a reader to take it on trust.
    assert collector("github").platform.status_discriminator_capture in detection.evidence


def test_an_indicator_absence_says_it_is_one() -> None:
    """Where the absence shape is shared with a route that does not exist, it says so."""
    shared = replace(
        platform_by_name("codeberg"),
        name="shared_absence",
        absent_shape_shared_with_route=True,
    )
    detection = UsernameCollector(shared).interpret("alice", observed("codeberg", "absent"))
    assert detection.state is FindingState.NOT_FOUND
    assert "indicator" in detection.evidence
    assert "at the time of the check" in detection.evidence


def test_a_verified_absence_says_it_is_verified() -> None:
    """Where the shape is the platform's alone, the sentence says verified."""
    detection = collector("lichess").interpret("alice", observed("lichess", "absent"))
    assert detection.state is FindingState.NOT_FOUND
    assert detection.verification is VerificationStatus.VERIFIED
    assert "at the time of the check" in detection.evidence
    assert "verified negative finding" in detection.evidence


def test_a_hit_never_claims_ownership() -> None:
    """Existence is all the platform proved; the sentence refuses the rest."""
    detection = collector("codeberg").interpret("alice", json_response({"login": "alice"}))
    assert detection.state is FindingState.FOUND
    assert "not evidence that it belongs to any particular person" in detection.evidence
    assert "belongs to" in detection.evidence  # ... and it is the refusal, not a claim


def test_a_failure_says_it_is_not_about_the_account() -> None:
    """Operational failures are labelled as failures to check."""
    for case in ("transport", "error", "rate_limited"):
        detection = collector("github").interpret("alice", STATE_CASES[case])  # type: ignore[arg-type]
        assert "account" in detection.evidence
        assert detection.state is not FindingState.NOT_FOUND
        assert detection.state is not FindingState.FOUND


def test_evidence_names_the_handle_it_was_asked_about() -> None:
    """The reader can tell which identifier the sentence is about."""
    for case in ("found", "not_found", "unknown"):
        detection = collector("github").interpret("alice", STATE_CASES[case])  # type: ignore[arg-type]
        assert "alice" in detection.evidence


@pytest.mark.parametrize("platform", [platform.name for platform in PLATFORMS])
def test_no_platform_string_is_stored_in_a_finding(platform: str) -> None:
    """A finding never carries text the platform wrote, in evidence or in detail.

    Two cases where response text used to travel: a record naming a different
    account, and a record whose identifier matched. Neither leaves a string
    behind - only facts about the comparison.
    """
    for payload in (
        {"login": "alice-renamed", "id": 1, "type": "Organization", "name": "Alice Smith"},
        {"login": "alice", "id": 1, "type": "Organization", "name": "Alice Smith"},
        {"status": {"code": 0}, "them": [{"basics": {"username": "alice-renamed"}}]},
        [{"username": "alice-renamed", "name": "Alice Smith"}],
        {"id": "alice-renamed"},
        {"kind": "t2", "data": {"name": "alice-renamed"}},
    ):
        detection = collector(platform).interpret("alice", json_response(payload))
        stored = json.dumps(detection.detail, default=str) + detection.evidence
        assert "alice-renamed" not in stored
        assert "Alice Smith" not in stored


def test_a_rejected_handle_says_nothing_was_sent() -> None:
    """A handle refused before the request is reported as exactly that."""
    detection = collector("github").rejected("bad handle", "the handle is empty")
    assert detection.state is FindingState.UNKNOWN
    assert "Nothing was sent to the platform" in detection.evidence
    assert detection.public_url is None
    assert detection.http_status is None
