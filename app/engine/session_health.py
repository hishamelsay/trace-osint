"""One warning for a run whose failures all look the same.

A run that answers "unknown" for half its platforms because a network path is
blocked, or because one error class repeats across every source, is not reporting
anything about the targets. It is reporting a property of the run, and an operator
who reads only the per-finding states will read it as "the targets are unknown"
instead of "this run could not ask".

The check is deliberately simple and stated here rather than inferred at a call
site: when one error class covers at least a third of the checks that produced no
answer, and there are at least three of those, the run carries a warning naming the
class and the share. The thresholds are constants, so a test can pin the boundary
and a reader can disagree with them in one place.
"""

from __future__ import annotations

from app.core.text import counted

from typing import Final, Iterable, Mapping

from app.core.states import FindingState
from app.engine.models import TaskOutcome

#: A warning needs at least this many checks without an answer, so a two-platform
#: run cannot produce one from a single coincidence.
MINIMUM_CHECKS: Final[int] = 3

#: The share of the unanswered checks one error class has to cover.
SAME_ERROR_SHARE: Final[float] = 0.30


def unanswered(outcomes: Iterable[TaskOutcome]) -> list[TaskOutcome]:
    """The outcomes that produced no answer about the target."""
    return [
        outcome
        for outcome in outcomes
        if outcome.state in (FindingState.ERROR, FindingState.RATE_LIMITED)
    ]


def error_counts(outcomes: Iterable[TaskOutcome]) -> dict[str, int]:
    """How many unanswered checks ended in each error class.

    The class is the collector's closed vocabulary where a collector named one; a
    transport-only check has no class, and its state is the honest key there.
    """
    counts: dict[str, int] = {}
    for outcome in unanswered(outcomes):
        key = outcome.error_class or outcome.state.value
        counts[key] = counts.get(key, 0) + 1
    return counts


def repeated_error_warning(counts: Mapping[str, int]) -> str | None:
    """The session warning for these counts, or None when there is nothing to say."""
    total = sum(counts.values())
    if total < MINIMUM_CHECKS:
        return None
    error_class, count = max(counts.items(), key=lambda item: (item[1], item[0]))
    share = count / total
    if share < SAME_ERROR_SHARE:
        return None
    return (
        f"{count} of the {counted(total, 'check')} that gave no answer ended in the same error class "
        f"('{error_class}', {share:.0%} of them). That is a property of this run rather than "
        "of the targets: a blocked network path, a rate limit or a platform refusing this "
        "client looks like this. The individual findings still say what each check returned, "
        "and nothing about the targets was concluded from these."
    )


def warning_for(outcomes: Iterable[TaskOutcome]) -> str | None:
    """The session warning for one run's outcomes, or None."""
    return repeated_error_warning(error_counts(outcomes))
