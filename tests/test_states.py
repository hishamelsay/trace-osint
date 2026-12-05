"""Result-state semantics: infrastructure failure is not a negative finding."""

from __future__ import annotations

import pytest

from app.core.states import (
    CONFIDENCE_SEMANTICS,
    FindingState,
    classify_transport_status,
    is_definitive_finding,
    is_infrastructure_failure,
)


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [
        (200, FindingState.UNKNOWN),
        (204, FindingState.UNKNOWN),
        (301, FindingState.UNKNOWN),
        (401, FindingState.UNKNOWN),
        (403, FindingState.UNKNOWN),
        (404, FindingState.UNKNOWN),
        (429, FindingState.RATE_LIMITED),
        (500, FindingState.ERROR),
        (503, FindingState.ERROR),
    ],
)
def test_transport_status_never_asserts_a_negative_finding(status_code: int, expected: FindingState) -> None:
    """A bare status code may not decide that an account is absent."""
    assert classify_transport_status(status_code) is expected


def test_only_found_and_not_found_are_findings() -> None:
    assert is_definitive_finding(FindingState.FOUND)
    assert is_definitive_finding(FindingState.NOT_FOUND)
    for state in (FindingState.UNKNOWN, FindingState.RATE_LIMITED, FindingState.ERROR):
        assert not is_definitive_finding(state)


def test_infrastructure_failures_are_separated() -> None:
    assert is_infrastructure_failure(FindingState.ERROR)
    assert is_infrastructure_failure(FindingState.RATE_LIMITED)
    assert not is_infrastructure_failure(FindingState.NOT_FOUND)


def test_confidence_semantics_rule_out_the_identity_claim() -> None:
    assert "not a probability" in CONFIDENCE_SEMANTICS
    assert "same individual" in CONFIDENCE_SEMANTICS
