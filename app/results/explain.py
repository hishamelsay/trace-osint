"""Plain-language explanations of a stored result's confidence.

A stored finding already carries its state, its verification status, a
confidence score and the evidence sentence written when it was recorded. What a
reader could not do until now is ask *why* that score, and *what would have made
it stronger*. This module answers both from the stored fields alone, so the
explanation can never drift from the row it describes: it is derived on read,
never stored.

Two rules carry over from the collector layer:

* confidence is evidence strength, not a probability that two accounts belong to
  the same person, and every explanation says so;
* the explanation names the *class* of evidence ("the platform's own record"),
  never text a platform returned.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.collectors.detection import (
    CONFIDENCE_ABSENT,
    CONFIDENCE_CONFIRMED,
    CONFIDENCE_INDICATOR,
    CONFIDENCE_SOFT_ABSENCE,
)
from app.core.states import CONFIDENCE_SEMANTICS, FindingState, VerificationStatus

#: The documented evidence classes and what each score means. A score outside
#: this table is reported as unrecognised rather than explained by guesswork.
EVIDENCE_CLASSES: tuple[tuple[float, str], ...] = (
    (
        CONFIDENCE_CONFIRMED,
        "the platform's own account record named the identifier that was asked for",
    ),
    (
        CONFIDENCE_ABSENT,
        "the platform answered with its documented absence signal",
    ),
    (
        CONFIDENCE_SOFT_ABSENCE,
        "the page looked like a not-found page, which can also be a soft 404",
    ),
    (
        CONFIDENCE_INDICATOR,
        "a page mentioned the identifier, which is an indicator and not the platform's record",
    ),
)


@dataclass(frozen=True, slots=True)
class ConfidenceExplanation:
    """Why a stored result carries the confidence it does, in plain words."""

    score: float | None
    basis: str
    missing: tuple[str, ...]
    summary: str


def _basis_for(state: FindingState, verification: VerificationStatus, confidence: float | None) -> str:
    """Name the evidence class that produced the score."""
    if confidence is None:
        return "the check produced no evidence about the account"
    for score, description in EVIDENCE_CLASSES:
        if abs(confidence - score) <= 1e-9:
            return description
    return (
        f"an unrecognised score for {verification.value} evidence: it is not one of the "
        "documented evidence classes, so it is reported rather than explained"
    )


def _missing_for(state: FindingState, verification: VerificationStatus) -> tuple[str, ...]:
    """What the evidence does not cover, and what would make it stronger."""
    if state is FindingState.FOUND:
        if verification is VerificationStatus.VERIFIED:
            return (
                "a second, independent source has not confirmed the same identifier",
                "the record shows the account exists, not who controls it",
                "a deleted account looks the same as a live one until the next check",
            )
        return (
            "the platform's own account record was not available for this check",
            "a page can be a generic shell, a placeholder or a soft 404",
            "the identifier appearing on a page does not establish ownership",
        )
    if state is FindingState.NOT_FOUND:
        if verification is VerificationStatus.VERIFIED:
            return (
                "an absence is true at the time of the check; the account can be created later",
                "no second source has confirmed the absence",
            )
        return (
            "the absence marker was not the platform's own documented signal",
            "a soft 404 and a real absence look the same at page level",
        )
    if state is FindingState.RATE_LIMITED:
        return (
            "the check never got an answer, so nothing was learned about the account",
            "the platform asked for a wait before another attempt",
        )
    if state is FindingState.ERROR:
        return (
            "the request failed before the platform answered, so nothing was learned about the account",
            "a failure to check is not a negative finding",
        )
    return (
        "the response was not something this collector reads as evidence either way",
        "the account may exist; this check could not tell",
    )


def explain(
    *,
    state: FindingState,
    verification: VerificationStatus,
    confidence: float | None,
) -> ConfidenceExplanation:
    """Explain the confidence behind one stored result."""
    basis = _basis_for(state, verification, confidence)
    missing = _missing_for(state, verification)
    if confidence is None:
        opening = f"No confidence score was recorded, because {basis}."
    else:
        opening = f"The confidence is {confidence:.2f}, because {basis}."
    summary = (
        f"{opening} What this does not cover: {'; '.join(missing)}. {CONFIDENCE_SEMANTICS}"
    )
    return ConfidenceExplanation(
        score=confidence, basis=basis, missing=missing, summary=summary
    )
