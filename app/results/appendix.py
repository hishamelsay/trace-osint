"""The report's source appendix: every source, what it answered, and why.

A limitations section that only lists the platforms that failed is decoration: a
reader cannot tell whether a platform was never asked, was asked and refused, or
was not in the catalog at all. This module builds the appendix that makes the
section real - one row per source, whether or not this run asked it, with the
state it ended in and a sentence saying why.

The rows are derived from what the run recorded (its task rows) and from the
catalog, never from a summary count, so a source that was planned and never
answered still appears. Nothing here reads a platform's response text: a reason
is built from the task's status, its finding state and the collector's error
class vocabulary, all of which are closed values.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

#: The states an appendix row can be in. Closed, because a reader is meant to be
#: able to tell them apart at a glance.
APPENDIX_STATES: tuple[str, ...] = (
    "answered",
    "no_answer",
    "failed",
    "not_asked",
    "disabled",
)

#: One plain sentence per state, so the appendix never explains itself in jargon.
_STATE_REASONS: Mapping[str, str] = {
    "answered": "this run asked it and it produced a finding",
    "no_answer": "this run asked it and it gave no answer about the account",
    "failed": "this run asked it and the check did not complete",
    "not_asked": "this run did not ask it",
    "disabled": "it is in the catalog but not admitted, so no run asks it",
}


@dataclass(frozen=True, slots=True)
class AppendixRow:
    """One source, as the report's appendix states it."""

    source: str
    category: str
    state: str
    reason: str
    checks: int
    states: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.state not in APPENDIX_STATES:
            raise ValueError(f"appendix state {self.state!r} is not one of {APPENDIX_STATES}")

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "category": self.category,
            "state": self.state,
            "reason": self.reason,
            "checks": self.checks,
            "states": list(self.states),
        }


def _row_state(statuses: Sequence[str], finding_states: Sequence[str]) -> str:
    """The one state a source's checks add up to."""
    if not statuses:
        return "not_asked"
    answered = [state for state in finding_states if state in ("FOUND", "NOT_FOUND")]
    if answered:
        return "answered"
    if any(status in ("pending", "running") for status in statuses):
        return "no_answer"
    if all(status == "completed" for status in statuses):
        return "no_answer"
    return "failed"


def build_appendix(
    *,
    task_rows: Iterable[Mapping[str, object]],
    catalog: Iterable[Mapping[str, object]],
) -> tuple[AppendixRow, ...]:
    """One row per catalog source, with this run's checks folded in.

    ``task_rows`` are the run's own rows (source, status, finding_state), and
    ``catalog`` is the source list (name, category, enabled). A catalog source the
    run never touched is ``not_asked``; one that is not admitted is ``disabled``
    and says so even when a run somehow has rows for it.
    """
    by_source: dict[str, dict[str, list[str]]] = {}
    categories: dict[str, str] = {}
    for row in task_rows:
        source = str(row.get("source") or "")
        if not source:
            continue
        bucket = by_source.setdefault(source, {"statuses": [], "states": []})
        bucket["statuses"].append(str(row.get("status") or ""))
        state = row.get("finding_state")
        if state:
            bucket["states"].append(str(state))
        category = row.get("category")
        if category:
            categories[source] = str(category)

    rows: list[AppendixRow] = []
    seen: set[str] = set()
    for entry in catalog:
        name = str(entry.get("name") or "")
        if not name:
            continue
        seen.add(name)
        category = str(entry.get("category") or categories.get(name, ""))
        enabled = bool(entry.get("enabled", True))
        bucket = by_source.get(name)
        if not enabled:
            rows.append(
                AppendixRow(
                    source=name,
                    category=category,
                    state="disabled",
                    reason=_STATE_REASONS["disabled"],
                    checks=len(bucket["statuses"]) if bucket else 0,
                    states=tuple(bucket["states"]) if bucket else (),
                )
            )
            continue
        if not bucket:
            rows.append(
                AppendixRow(
                    source=name,
                    category=category,
                    state="not_asked",
                    reason=_STATE_REASONS["not_asked"],
                    checks=0,
                    states=(),
                )
            )
            continue
        state = _row_state(bucket["statuses"], bucket["states"])
        rows.append(
            AppendixRow(
                source=name,
                category=category,
                state=state,
                reason=_STATE_REASONS[state],
                checks=len(bucket["statuses"]),
                states=tuple(sorted(set(bucket["states"]))),
            )
        )

    # A source with rows that is no longer in the catalog still belongs in the
    # appendix: a reader asking "what did you ask" must see it.
    for name, bucket in by_source.items():
        if name in seen:
            continue
        state = _row_state(bucket["statuses"], bucket["states"])
        rows.append(
            AppendixRow(
                source=name,
                category=categories.get(name, ""),
                state=state,
                reason=_STATE_REASONS[state],
                checks=len(bucket["statuses"]),
                states=tuple(sorted(set(bucket["states"]))),
            )
        )
    return tuple(rows)


def summarise(rows: Sequence[AppendixRow]) -> str:
    """One sentence a report can print above the appendix."""
    counts: dict[str, int] = {state: 0 for state in APPENDIX_STATES}
    for row in rows:
        counts[row.state] = counts.get(row.state, 0) + 1
    return (
        f"{len(rows)} sources in the appendix: {counts['answered']} answered, "
        f"{counts['no_answer']} gave no answer, {counts['failed']} did not complete, "
        f"{counts['not_asked']} were not asked, {counts['disabled']} are not admitted."
    )
