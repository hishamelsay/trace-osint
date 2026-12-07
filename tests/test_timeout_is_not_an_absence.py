"""A deadline that expires is a failed check, never an answer about an account.

The speed plan shortened the request deadline and stopped paying it three times, so
this pins the thing that keeps the shorter deadline honest: a timeout is recorded as
ERROR with a timeout class, and no path turns it into NOT_FOUND.
"""

from __future__ import annotations

from app.collectors import UsernameCollector
from app.collectors.platforms import platform_by_name
from app.core.states import FindingState, VerificationStatus
from tests.collectors_shared import response


def timed_out(name: str = "github"):
    """The result the request manager returns when the deadline expires unretried."""
    return response(
        status=None,
        error="request timed out before an answer arrived",
        error_type="timeout",
        attempts=1,
    )


def test_a_timeout_is_recorded_as_an_error_and_not_as_an_absence() -> None:
    detection = UsernameCollector(platform_by_name("github")).interpret("alice", timed_out())

    assert detection.state is FindingState.ERROR
    assert detection.state is not FindingState.NOT_FOUND
    assert detection.verification is VerificationStatus.INCONCLUSIVE
    assert detection.confidence is None


def test_a_timeout_is_named_as_a_timeout() -> None:
    detection = UsernameCollector(platform_by_name("github")).interpret("alice", timed_out())

    assert detection.detail["error_class"] == "total_timeout"
    assert "timed out" in detection.evidence
    assert "not a statement about whether the account exists" in detection.evidence


def test_one_attempt_is_reported_as_one_attempt() -> None:
    detection = UsernameCollector(platform_by_name("github")).interpret("alice", timed_out())

    assert detection.detail["attempts"] == 1
