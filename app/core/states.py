"""Investigation result states and their meaning.

The five states exist because a public source can fail in ways that say
nothing about whether an account exists. Phase 0 measured this directly:
several platforms answer ``HTTP 200`` for a username that cannot exist, and
several refuse the request outright. Treating either as "not found" would
fabricate a result, so the states below keep a negative finding separate from
an absence of evidence and from an infrastructure failure.

Confidence, wherever it is recorded, describes the *quality of the evidence*
for one finding. It is never the probability that two accounts belong to the
same person; that claim is out of scope for this project.
"""

from __future__ import annotations

from enum import Enum


class FindingState(str, Enum):
    """Outcome of checking one target against one source."""

    FOUND = "FOUND"
    NOT_FOUND = "NOT_FOUND"
    UNKNOWN = "UNKNOWN"
    RATE_LIMITED = "RATE_LIMITED"
    ERROR = "ERROR"


class VerificationStatus(str, Enum):
    """How strongly the evidence supports the recorded state."""

    VERIFIED = "verified"
    INDICATOR = "indicator"
    INCONCLUSIVE = "inconclusive"


class TargetKind(str, Enum):
    """Identifier types the platform accepts."""

    USERNAME = "username"
    EMAIL = "email"
    PHONE = "phone"


class InvestigationStatus(str, Enum):
    """Lifecycle of an investigation record."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


def is_definitive_finding(state: FindingState) -> bool:
    """Whether the state is a real finding about the target.

    Only ``FOUND`` and ``NOT_FOUND`` are findings. ``UNKNOWN``,
    ``RATE_LIMITED`` and ``ERROR`` describe the check, not the target.
    """
    return state in (FindingState.FOUND, FindingState.NOT_FOUND)


def is_infrastructure_failure(state: FindingState) -> bool:
    """Whether the state is caused by the source or the network, not the target."""
    return state in (FindingState.RATE_LIMITED, FindingState.ERROR)


def classify_transport_status(status_code: int) -> FindingState:
    """Map a bare HTTP status to a state *without* platform-specific rules.

    This deliberately never returns ``NOT_FOUND``: Phase 0 evidence showed that
    a 404 or a 200 means different things on different platforms, so only a
    platform definition (Phase 3) may decide that an account is absent.
    """
    if status_code == 429:
        return FindingState.RATE_LIMITED
    if 500 <= status_code <= 599:
        return FindingState.ERROR
    if status_code in (401, 403):
        return FindingState.UNKNOWN  # authentication wall or blocked request
    if status_code == 404:
        return FindingState.UNKNOWN  # ambiguous without a platform rule
    if 200 <= status_code <= 299:
        return FindingState.UNKNOWN  # page loaded; existence still unproven
    return FindingState.UNKNOWN


CONFIDENCE_SEMANTICS = (
    "Confidence expresses the quality and completeness of the evidence behind a "
    "single finding. It is not a probability that two accounts belong to the "
    "same individual, and matching identifiers never establish identity."
)
