"""One normalised result, the shape every consumer of a check reads.

A check is interpreted once, in :mod:`app.collectors.detection`, and then read
by four different places: the engine's outcome, the audit entry, the appendix a
report prints, and the self-check. Each of those used to pick its own fields out
of the detection's ``detail`` mapping, which is how a field gets forgotten in one
place and remembered in another. :class:`CheckResult` is the one projection they
all read, and it carries the three things a reader needs beside a verdict:

* the **band** - verified, likely or indeterminate - with the signals that
  produced it, so a confident-looking answer cannot be printed without its basis;
* the **rate limit** as a field of its own, with what stated it, rather than an
  exception or a state a caller has to notice;
* the **error class** for a check that produced no answer, from the closed
  vocabulary in the interpreter.

Nothing here invents a reading. A band is derived from the state and the
verification the interpreter recorded; a rate limit is derived from the state and
the headers the platform sent. Where two sources disagree about one identifier,
both results are kept as they are - the band describes one source's evidence, not
a vote between sources.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping

from app.collectors.models import Detection
from app.core.states import FindingState, VerificationStatus


class ConfidenceBand(str, Enum):
    """How much one source's answer can carry, in three named bands.

    The band is a reading of the evidence class the interpreter recorded, not a
    probability: ``verified`` means the platform itself said so, ``likely`` means
    something weaker but still specific said so, and ``indeterminate`` means the
    check produced no usable statement about the account.
    """

    VERIFIED = "verified"
    LIKELY = "likely"
    INDETERMINATE = "indeterminate"


#: What each band means, in one sentence a report can print beside it.
BAND_MEANINGS: Mapping[ConfidenceBand, str] = {
    ConfidenceBand.VERIFIED: (
        "the platform's own answer named the account, or its own captured absence shape said "
        "there is none, and this run's control agreed"
    ),
    ConfidenceBand.LIKELY: (
        "something specific to the platform pointed one way, but not the platform's own record "
        "of the account"
    ),
    ConfidenceBand.INDETERMINATE: (
        "the check produced no statement about the account, so nothing is claimed either way"
    ),
}

#: What stated a rate limit. Kept as a closed vocabulary so a reader can tell a
#: platform that answered "slow down" from one that was throttled by a proxy.
RATE_LIMIT_STATEMENTS: tuple[str, ...] = ("status", "header", "none")


def band_for(state: FindingState, verification: VerificationStatus) -> ConfidenceBand:
    """The band one source's answer falls in."""
    if state in (FindingState.FOUND, FindingState.NOT_FOUND):
        if verification is VerificationStatus.VERIFIED:
            return ConfidenceBand.VERIFIED
        if verification is VerificationStatus.INDICATOR:
            return ConfidenceBand.LIKELY
    return ConfidenceBand.INDETERMINATE


@dataclass(frozen=True, slots=True)
class RateLimit:
    """Whether a check was limited, what said so, and how long it asked for.

    A field of its own because it is an operational fact about the check: it is
    neither a finding about the target nor an error to be swallowed.
    """

    limited: bool = False
    stated_by: str = "none"
    retry_after_seconds: int | None = None

    def __post_init__(self) -> None:
        if self.stated_by not in RATE_LIMIT_STATEMENTS:
            raise ValueError(
                f"rate limit stated_by {self.stated_by!r} is not one of {RATE_LIMIT_STATEMENTS}"
            )

    def to_dict(self) -> dict[str, object]:
        return {
            "limited": self.limited,
            "stated_by": self.stated_by,
            "retry_after_seconds": self.retry_after_seconds,
        }


@dataclass(frozen=True, slots=True)
class CheckResult:
    """One check, normalised: the verdict, its basis, and the operational facts."""

    platform: str
    handle: str
    state: FindingState
    band: ConfidenceBand
    verification: VerificationStatus
    confidence: float | None
    signals: tuple[str, ...]
    rate_limit: RateLimit
    error_class: str | None
    evidence: str
    public_url: str | None
    http_status: int | None
    redirect_rule: str = "refuse"

    @property
    def is_finding(self) -> bool:
        """Whether this result states something about the account."""
        return self.state in (FindingState.FOUND, FindingState.NOT_FOUND)

    @property
    def band_basis(self) -> str:
        """The band, its meaning, and the signals it rests on, in one sentence."""
        meaning = BAND_MEANINGS[self.band]
        if not self.signals:
            return f"{self.band.value}: {meaning}; no signal names were recorded."
        return f"{self.band.value}: {meaning}. Signals: {', '.join(self.signals)}."

    def to_dict(self) -> dict[str, object]:
        return {
            "platform": self.platform,
            "handle": self.handle,
            "state": self.state.value,
            "band": self.band.value,
            "band_basis": self.band_basis,
            "verification": self.verification.value,
            "confidence": self.confidence,
            "signals": list(self.signals),
            "rate_limit": self.rate_limit.to_dict(),
            "error_class": self.error_class,
            "evidence": self.evidence,
            "public_url": self.public_url,
            "http_status": self.http_status,
            "redirect_rule": self.redirect_rule,
        }


def rate_limit_from(state: FindingState, detail: Mapping[str, Any]) -> RateLimit:
    """The rate limit a detection recorded, if it recorded one."""
    if state is not FindingState.RATE_LIMITED:
        return RateLimit()
    stated_by = detail.get("rate_limit_stated_by")
    if not isinstance(stated_by, str) or stated_by not in RATE_LIMIT_STATEMENTS:
        stated_by = "status"
    seconds = detail.get("retry_after_seconds")
    return RateLimit(
        limited=True,
        stated_by=stated_by,
        retry_after_seconds=seconds if isinstance(seconds, int) else None,
    )


def result_from_detection(
    detection: Detection,
    *,
    platform: str,
    handle: str,
    redirect_rule: str = "refuse",
) -> CheckResult:
    """Normalise one detection into the contract every consumer reads."""
    detail = detection.detail or {}
    signals = detail.get("signals_agreed") or ()
    return CheckResult(
        platform=platform,
        handle=handle,
        state=detection.state,
        band=band_for(detection.state, detection.verification),
        verification=detection.verification,
        confidence=detection.confidence,
        signals=tuple(str(name) for name in signals),
        rate_limit=rate_limit_from(detection.state, detail),
        error_class=detail.get("error_class"),
        evidence=detection.evidence,
        public_url=detection.public_url,
        http_status=detection.http_status,
        redirect_rule=redirect_rule,
    )
