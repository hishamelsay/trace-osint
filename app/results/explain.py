"""Plain-language explanations of a stored result's confidence.

A stored finding already carries its state, its verification status, a
confidence score and the evidence sentence written when it was recorded. What a
reader could not do until now is ask *why* that score, and *what would have made
it stronger*. This module answers both from the stored fields alone, so the
explanation can never drift from the row it describes: it is derived on read,
never stored.

The sentence is composed from what was actually stored, never from the number
alone. A score is a number; two different kinds of evidence can carry the same
one, and a score can be wrong while the state beside it is right. So the basis
is chosen from the state, the verification status and the stored evidence
sentence, the score is used only to tell apart two documented classes that share
a state, and a score that matches no documented class is reported as a
disagreement instead of being given a story. If there is no evidence sentence,
the explanation says so rather than explaining the number.

Two rules carry over from the collector layer:

* confidence is evidence strength, not a probability that two accounts belong to
  the same person, and every explanation says so;
* the explanation names the *class* of evidence ("the platform's own record"),
  never text a platform returned. The evidence sentence it quotes is the
  system's own, written by the collector.

The check between the stored sentence and the recorded state is a keyword list,
not verification: it flags the wording it knows ("no account", "does not exist")
and cannot read a sentence phrased any other way. When it does flag one, the
explanation says the row and its evidence disagree and shows both; when it does
not, the sentence is still quoted in full, so a reader sees what the check could
not.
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

#: The documented combinations of state, verification and score, with the
#: evidence class each one names. A pair of states can share a score and a score
#: can appear under two states, so the lookup is on all three.
DOCUMENTED_EXPLANATIONS: tuple[tuple[FindingState, VerificationStatus, float, str], ...] = (
    (
        FindingState.FOUND,
        VerificationStatus.VERIFIED,
        CONFIDENCE_CONFIRMED,
        "the platform's own account record named the identifier that was asked for",
    ),
    (
        FindingState.FOUND,
        VerificationStatus.INDICATOR,
        CONFIDENCE_INDICATOR,
        "a page mentioned the identifier, which is an indicator and not the "
        "platform's own record",
    ),
    (
        FindingState.NOT_FOUND,
        VerificationStatus.VERIFIED,
        CONFIDENCE_ABSENT,
        "the platform answered with its documented absence signal, and the same host "
        "does not answer a missing route that way",
    ),
    (
        FindingState.NOT_FOUND,
        VerificationStatus.INDICATOR,
        CONFIDENCE_INDICATOR,
        "the same host answers a route that does not exist with that same shape, so "
        "the absence is an indicator rather than the platform's own signal",
    ),
    (
        FindingState.NOT_FOUND,
        VerificationStatus.INDICATOR,
        CONFIDENCE_SOFT_ABSENCE,
        "the page showed a not-found marker that could also be a soft 404",
    ),
)

#: The documented scores, for callers that check the table against the scores
#: the interpreter emits.
EVIDENCE_CLASSES: tuple[tuple[float, str], ...] = tuple(
    (score, description) for _state, _verification, score, description in DOCUMENTED_EXPLANATIONS
)


@dataclass(frozen=True, slots=True)
class ConfidenceExplanation:
    """Why a stored result carries the confidence it does, in plain words."""

    score: float | None
    basis: str
    evidence: str | None
    missing: tuple[str, ...]
    summary: str


def _documented(state: FindingState, verification: VerificationStatus) -> list[float]:
    """Every documented score for this state and verification status."""
    return [
        score
        for row_state, row_verification, score, _description in DOCUMENTED_EXPLANATIONS
        if row_state is state and row_verification is verification
    ]


def _basis_for(
    state: FindingState,
    verification: VerificationStatus,
    confidence: float | None,
    evidence: str | None,
) -> str:
    """Name the evidence class that produced the score, from what was stored."""
    if evidence is None:
        return (
            "no evidence sentence was stored with this result, so the score cannot be "
            "traced to anything the check observed"
        )
    if confidence is None:
        return "the check produced no evidence about the account"
    for row_state, row_verification, score, description in DOCUMENTED_EXPLANATIONS:
        if row_state is state and row_verification is verification and abs(confidence - score) <= 1e-9:
            return description
    documented = _documented(state, verification)
    if documented:
        listed = ", ".join(f"{score:.2f}" for score in documented)
        return (
            f"an unrecognised score for {verification.value} evidence: the documented "
            f"score for this state is {listed}, so the stored row and its evidence class "
            "disagree and the score is reported rather than explained"
        )
    return (
        f"an unrecognised score for {verification.value} evidence: it is not one of the "
        "documented evidence classes, so it is reported rather than explained"
    )


#: Words that say "there is no account" and words that say "there is one". Used to
#: check the stored evidence against the recorded state before the two are presented
#: as one sentence: a sentence that says the account exists next to a NOT_FOUND state
#: is a contradiction, and it must be reported rather than smoothed over.
_ABSENCE_MARKERS: tuple[str, ...] = (
    "no account",
    "does not exist",
    "not found",
    "404",
    "absent",
)
_PRESENCE_MARKERS: tuple[str, ...] = (
    "own account record",
    "names the identifier",
    "returned a record",
    "account record",
)


def _evidence_may_contradict(state: FindingState, evidence: str | None) -> bool:
    """Whether the stored sentence looks like it says the opposite of the state.

    This is a keyword heuristic, not verification: it matches a fixed list of
    phrases and cannot understand a sentence it has not seen. It catches the
    contradictions that matter most (a FOUND row whose sentence says the account
    does not exist, and the reverse) and it misses anything phrased differently -
    "the page said the account exists" is not flagged, and neither is any wording
    the lists below do not contain. It is named `may_contradict` for that reason.
    The API exposes the evidence sentence as its own field, so a reader can judge
    for themselves rather than trusting this check.
    """
    if evidence is None:
        return False
    lowered = evidence.casefold()
    has_absence = any(marker in lowered for marker in _ABSENCE_MARKERS)
    has_presence = any(marker in lowered for marker in _PRESENCE_MARKERS)
    if state is FindingState.FOUND:
        return has_absence and not has_presence
    if state is FindingState.NOT_FOUND:
        return has_presence and not has_absence
    return False


def _quote(evidence: str) -> str:
    """Quote the stored sentence without letting it close the quote early."""
    return evidence.replace('"', "'")


#: The "what this does not cover" lists, keyed so a rendering in another
#: language can say the same thing in its own words (2026-12-06). The key is
#: derived from the state and the verification status alone, so the English
#: report and the Arabic one carry the same list for the same row.
MISSING: dict[str, tuple[str, ...]] = {
    "found_verified": (
        "a second, independent source has not confirmed the same identifier",
        "the record shows the account exists, not who controls it",
        "a deleted account looks the same as a live one until the next check",
    ),
    "found_indicator": (
        "the platform's own account record was not available for this check",
        "a page can be a generic shell, a placeholder or a soft 404",
        "the identifier appearing on a page does not establish ownership",
    ),
    "not_found_verified": (
        "an absence is true at the time of the check; the account can be created later",
        "no second source has confirmed the absence",
    ),
    "not_found_indicator": (
        "the absence marker was not the platform's own documented signal",
        "the same shape is what the host answers for a route that does not exist, "
        "so a wrong URL looks the same as an absence",
        "a soft 404 and a real absence look the same at page level",
    ),
    "rate_limited": (
        "the check never got an answer, so nothing was learned about the account",
        "the platform asked for a wait before another attempt",
    ),
    "error": (
        "the request failed before the platform answered, so nothing was learned about the account",
        "a failure to check is not a negative finding",
    ),
    "unknown": (
        "the response was not something this collector reads as evidence either way",
        "the account may exist; this check could not tell",
    ),
}


def missing_key(state: FindingState, verification: VerificationStatus) -> str:
    """The key of the list this state and verification status carries.

    It is the one place the choice is made, so the English report and any other
    edition print the same list for the same row.
    """
    if state is FindingState.FOUND:
        return "found_verified" if verification is VerificationStatus.VERIFIED else "found_indicator"
    if state is FindingState.NOT_FOUND:
        return (
            "not_found_verified"
            if verification is VerificationStatus.VERIFIED
            else "not_found_indicator"
        )
    if state is FindingState.RATE_LIMITED:
        return "rate_limited"
    if state is FindingState.ERROR:
        return "error"
    return "unknown"


def _missing_for(state: FindingState, verification: VerificationStatus) -> tuple[str, ...]:
    """What the evidence does not cover, and what would make it stronger."""
    return MISSING[missing_key(state, verification)]


def explain(
    *,
    state: FindingState,
    verification: VerificationStatus,
    confidence: float | None,
    evidence_summary: str | None,
    platform: str | None = None,
) -> ConfidenceExplanation:
    """Explain the confidence behind one stored result.

    ``evidence_summary`` is required - a result with no evidence sentence gets an
    explanation that says the evidence is missing, and a caller cannot quietly
    omit it and still receive a confident-sounding paragraph.
    """
    evidence = (evidence_summary or "").strip() or None
    if _evidence_may_contradict(state, evidence):
        basis = (
            "the stored evidence sentence says the opposite of the recorded state, so the "
            "score cannot be explained from it; the row and its evidence disagree"
        )
        evidence_line = (
            f' The stored evidence sentence reads: "{_quote(evidence or "")}" - wording that '
            f"appears to contradict the recorded state {state.value}. This is a keyword check, "
            "not a reading of the sentence, so judge it against the sentence itself."
        )
    else:
        basis = _basis_for(state, verification, confidence, evidence)
        evidence_line = (
            " The evidence sentence is missing from this result, so nothing stored says what "
            "the score rests on."
            if evidence is None
            else f' The stored evidence says: "{_quote(evidence)}"'
        )
    missing = _missing_for(state, verification)
    if confidence is None:
        opening = f"No confidence score was recorded, because {basis}."
    else:
        opening = f"The confidence is {confidence:.2f}, because {basis}."
    platform_line = f" The platform was {platform}." if platform else ""
    summary = (
        f"{opening}{platform_line}{evidence_line} What this does not cover: "
        f"{'; '.join(missing)}. {CONFIDENCE_SEMANTICS}"
    )
    return ConfidenceExplanation(
        score=confidence, basis=basis, evidence=evidence, missing=missing, summary=summary
    )
