"""The normalised result contract: bands, rate limits, and the one shape every reader sees.

Three claims are pinned here. A band is a reading of the evidence the interpreter
recorded, never a probability. A rate limit is a field of its own that says what
stated it. And the contract a report reads is built from the same detection the
engine stored, so the two cannot drift apart.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.collectors.detection import interpret
from app.collectors.models import Detection, Platform
from app.collectors.platforms import platform_by_name
from app.collectors.result import (
    BAND_MEANINGS,
    RATE_LIMIT_STATEMENTS,
    CheckResult,
    ConfidenceBand,
    RateLimit,
    band_for,
    result_from_detection,
)
from app.core.states import FindingState, VerificationStatus
from app.engine.models import FetchResult, SourceSpec, TargetView, TaskOutcome, TaskSpec, TaskStatus


def _fetch(status: int, *, headers: dict[str, str] | None = None, body: bytes = b"") -> FetchResult:
    return FetchResult(
        url="https://api.github.com/users/x",
        status=status,
        body=body,
        headers=headers or {},
        attempts=1,
        elapsed_seconds=0.01,
    )


@pytest.mark.parametrize(
    ("state", "verification", "expected"),
    [
        (FindingState.FOUND, VerificationStatus.VERIFIED, ConfidenceBand.VERIFIED),
        (FindingState.NOT_FOUND, VerificationStatus.VERIFIED, ConfidenceBand.VERIFIED),
        (FindingState.FOUND, VerificationStatus.INDICATOR, ConfidenceBand.LIKELY),
        (FindingState.NOT_FOUND, VerificationStatus.INDICATOR, ConfidenceBand.LIKELY),
        (FindingState.FOUND, VerificationStatus.INCONCLUSIVE, ConfidenceBand.INDETERMINATE),
        (FindingState.UNKNOWN, VerificationStatus.INCONCLUSIVE, ConfidenceBand.INDETERMINATE),
        (FindingState.RATE_LIMITED, VerificationStatus.INCONCLUSIVE, ConfidenceBand.INDETERMINATE),
        (FindingState.ERROR, VerificationStatus.INCONCLUSIVE, ConfidenceBand.INDETERMINATE),
    ],
)
def test_the_band_is_read_from_the_evidence_class(
    state: FindingState, verification: VerificationStatus, expected: ConfidenceBand
) -> None:
    """A weaker verification cannot be printed as a verified band."""
    assert band_for(state, verification) is expected


def test_every_band_says_what_it_means() -> None:
    """A band printed without its meaning is a label a reader has to guess at."""
    for band in ConfidenceBand:
        assert BAND_MEANINGS[band]


def test_the_basis_names_the_signals_when_there_are_any() -> None:
    """The band and the signals it rests on are printed together, or not at all."""
    detection = Detection(
        state=FindingState.NOT_FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=0.9,
        evidence="e",
        detail={"signals_agreed": ("platform_absence", "control_absence")},
    )

    result = result_from_detection(detection, platform="github", handle="octocat")

    assert result.band is ConfidenceBand.VERIFIED
    assert "platform_absence" in result.band_basis
    assert "control_absence" in result.band_basis


def test_a_band_with_no_signals_says_so() -> None:
    """An empty basis is stated, not left looking like an oversight."""
    detection = Detection(
        state=FindingState.UNKNOWN,
        verification=VerificationStatus.INCONCLUSIVE,
        confidence=None,
        evidence="e",
    )

    result = result_from_detection(detection, platform="github", handle="octocat")

    assert "no signal names were recorded" in result.band_basis


def test_a_429_is_a_rate_limit_stated_by_the_status() -> None:
    """The platform answering "slow down" is the status saying it."""
    detection = interpret(platform_by_name("github"), "octocat", _fetch(429))

    result = result_from_detection(detection, platform="github", handle="octocat")

    assert result.state is FindingState.RATE_LIMITED
    assert result.rate_limit.limited
    assert result.rate_limit.stated_by == "status"
    assert result.band is ConfidenceBand.INDETERMINATE


def test_a_403_with_the_allowance_header_is_stated_by_the_header() -> None:
    """A 403 that is not 429 says it is a limit only in the platform's own headers."""
    detection = interpret(
        platform_by_name("github"), "octocat", _fetch(403, headers={"x-ratelimit-remaining": "0"})
    )

    result = result_from_detection(detection, platform="github", handle="octocat")

    assert result.rate_limit.limited
    assert result.rate_limit.stated_by == "header"


def test_a_check_that_was_not_limited_says_none() -> None:
    """A rate limit field is always present, so a reader never has to test for one."""
    detection = interpret(
        platform_by_name("github"),
        "octocat",
        _fetch(
            404,
            headers={"content-type": "application/json"},
            body=b'{"message":"Not Found","documentation_url":"https://docs.github.com/rest","status":"404"}',
        ),
    )

    result = result_from_detection(detection, platform="github", handle="octocat")

    assert not result.rate_limit.limited
    assert result.rate_limit.stated_by == "none"


def test_an_invented_rate_limit_source_is_refused() -> None:
    """The vocabulary is closed, so a new source is a reviewed change."""
    with pytest.raises(ValueError, match="not one of"):
        RateLimit(limited=True, stated_by="proxy")

    assert "status" in RATE_LIMIT_STATEMENTS


def _outcome(state: FindingState, verification: VerificationStatus | None) -> TaskOutcome:
    task = TaskSpec(
        index=0,
        target=TargetView(id=1, kind="username", value="octocat"),
        source=SourceSpec(
            name="github", host="api.github.com", url_template="https://api.github.com/users/{value}"
        ),
    )
    return TaskOutcome(task=task, status=TaskStatus.COMPLETED, state=state, verification=verification)


def test_the_engine_outcome_produces_the_same_contract() -> None:
    """The stored outcome and the collector's detection normalise to one shape."""
    outcome = replace(
        _outcome(FindingState.FOUND, VerificationStatus.VERIFIED),
        signals=("platform_record",),
    )

    result = outcome.result()

    assert isinstance(result, CheckResult)
    assert result.band is ConfidenceBand.VERIFIED
    assert result.platform == "github"
    assert result.handle == "octocat"
    assert result.signals == ("platform_record",)


def test_an_outcome_with_no_collector_is_indeterminate() -> None:
    """A transport-only row claims nothing, whatever its status."""
    result = _outcome(FindingState.FOUND, None).result()

    assert result.band is ConfidenceBand.INDETERMINATE
    assert result.verification is VerificationStatus.INCONCLUSIVE


def test_the_contract_serialises_every_field_a_reader_needs() -> None:
    """The report reads the contract, so a field it needs cannot be missing."""
    payload = _outcome(FindingState.NOT_FOUND, VerificationStatus.VERIFIED).result().to_dict()

    assert set(payload) == {
        "platform",
        "handle",
        "state",
        "band",
        "band_basis",
        "verification",
        "confidence",
        "signals",
        "rate_limit",
        "error_class",
        "evidence",
        "public_url",
        "http_status",
        "redirect_rule",
    }
    assert payload["band"] == "verified"


def test_the_contract_carries_the_platforms_redirect_rule() -> None:
    """The rule a result was read under travels with the result."""
    platform = replace(platform_by_name("github"), name="redirecting", redirect_policy="same_host_followed")

    assert result_from_detection(
        Detection(
            state=FindingState.UNKNOWN,
            verification=VerificationStatus.INCONCLUSIVE,
            confidence=None,
            evidence="e",
        ),
        platform=platform.name,
        handle="octocat",
        redirect_rule=platform.redirect_policy,
    ).redirect_rule == "same_host_followed"
