"""Compare two investigations without claiming more than the answers support.

A diff is computed from findings alone: one row per (target kind, target value,
source), joined on that key. Four rules decide what a row may say, and each one
exists because the obvious wording would be a lie:

* only FOUND and NOT_FOUND are statements about the target. A side that is UNKNOWN,
  RATE_LIMITED or ERROR makes the row ``not_comparable``: the check failed, and
  nothing is claimed about the account.
* a pair only one run has is ``only_in_a`` or ``only_in_b``, never NOT_FOUND. The
  reason is read from stored facts - the run's selected sources, its planned task
  rows, and the targets the plan recorded as not asked - and is ``unknown`` when
  none of them explains it.
* a run that is not terminal, or that was cancelled, makes the diff ``incomplete``.
  A partial run is not evidence of absence.
* evidence text and URL are compared by URL only. The evidence text carries
  durations and attempt counts, so comparing it would mark every row changed; this
  is the same rule the observation history follows.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence

from app.core.states import (
    InvestigationStatus,
    is_definitive_finding,
    FindingState,
    VerificationStatus,
)

#: What a row compares. Evidence text is deliberately absent: it carries timings.
COMPARED_FIELDS: tuple[str, ...] = ("state", "verification_status", "confidence", "public_url")

#: Row classes, in the order they are presented: what moved first, noise last.
CLASS_ORDER: tuple[str, ...] = (
    "changed",
    "not_comparable",
    "only_in_a",
    "only_in_b",
    "unchanged",
)

#: A run in one of these states has finished; a cancelled one finished early.
TERMINAL_STATUSES: frozenset[str] = frozenset(
    {
        InvestigationStatus.COMPLETED.value,
        InvestigationStatus.FAILED.value,
        InvestigationStatus.CANCELLED.value,
    }
)

#: Task states that explain a planned pair the run never answered.
UNANSWERED_TASK_STATUSES: frozenset[str] = frozenset({"cancelled", "interrupted", "failed"})


@dataclass(frozen=True, slots=True)
class RunSide:
    """One run, as the diff header describes it."""

    id: str
    operator: str | None
    status: str
    started_at: datetime | None
    label: str | None


@dataclass(frozen=True, slots=True)
class RunContext:
    """What can explain a pair this run has no finding for."""

    selected_sources: Sequence[str] | None
    #: (kind, value, source name) -> task status, for pairs the plan created.
    planned: Mapping[tuple[str, str, str], str]
    #: Targets the plan recorded as not asked, because no source could check them.
    not_asked: frozenset[tuple[str, str]]


@dataclass(frozen=True, slots=True)
class DiffRow:
    """One (identifier, platform) pair across the two runs."""

    kind: str
    value: str
    source_id: int
    source_name: str
    row_class: str
    a: dict[str, Any] | None
    b: dict[str, Any] | None
    fields_changed: tuple[str, ...]
    reason: str | None


@dataclass(frozen=True, slots=True)
class DiffResult:
    """The comparison, with the header facts a reader needs to judge it."""

    a: RunSide
    b: RunSide
    complete: bool
    rows: tuple[DiffRow, ...]

    @property
    def summary(self) -> dict[str, int]:
        """How many rows of each class."""
        counts = {row_class: 0 for row_class in CLASS_ORDER}
        for row in self.rows:
            counts[row.row_class] = counts.get(row.row_class, 0) + 1
        return counts


def is_complete(a_status: str, b_status: str) -> bool:
    """Whether both runs finished, and finished on their own terms.

    A cancelled run stopped early, so its missing pairs are not evidence of
    absence; a running one has not finished asking.
    """
    if a_status not in TERMINAL_STATUSES or b_status not in TERMINAL_STATUSES:
        return False
    return InvestigationStatus.CANCELLED.value not in (a_status, b_status)


def _compared(state: dict[str, Any]) -> dict[str, Any]:
    return {field: state.get(field) for field in COMPARED_FIELDS}


def _fields_changed(a: dict[str, Any], b: dict[str, Any]) -> tuple[str, ...]:
    return tuple(
        field for field in COMPARED_FIELDS if a.get(field) != b.get(field)
    )


def _why_missing(kind: str, value: str, source_name: str, other: RunContext) -> str:
    """Why the other run has no finding for this pair, from stored facts only."""
    if (kind, value) in other.not_asked:
        return "no approved source could check this identifier, so it was never asked"
    if other.selected_sources is not None and source_name not in other.selected_sources:
        return "the platform was not in that run's selected sources, so it was not asked"
    status = other.planned.get((kind, value, source_name))
    if status is not None and status in UNANSWERED_TASK_STATUSES:
        return f"the check was planned and ended {status}, which says nothing about the account"
    if status is not None:
        return f"the check was planned and is {status}"
    return "unknown: the run has no finding and no record explaining why"


def _classify(a: dict[str, Any] | None, b: dict[str, Any] | None) -> str:
    if a is None:
        return "only_in_b"
    if b is None:
        return "only_in_a"
    a_definitive = is_definitive_finding(FindingState(a["state"]))
    b_definitive = is_definitive_finding(FindingState(b["state"]))
    if not (a_definitive and b_definitive):
        return "not_comparable"
    return "changed" if _fields_changed(a, b) else "unchanged"


def build_diff(
    a_snapshot: Mapping[tuple[str, str, int], dict[str, Any]],
    b_snapshot: Mapping[tuple[str, str, int], dict[str, Any]],
    *,
    a_side: RunSide,
    b_side: RunSide,
    a_context: RunContext,
    b_context: RunContext,
    only_changes: bool = False,
) -> DiffResult:
    """Compare two snapshots keyed by (target kind, target value, source id)."""
    rows: list[DiffRow] = []
    for key in sorted(set(a_snapshot) | set(b_snapshot)):
        kind, value, source_id = key
        a = a_snapshot.get(key)
        b = b_snapshot.get(key)
        present = a or b
        assert present is not None
        row_class = _classify(a, b)
        # A row that is not comparable names no changed field: naming one would
        # suggest a movement that the answers do not support.
        fields_changed = (
            _fields_changed(a, b) if (a and b and row_class == "changed") else ()
        )
        reason: str | None = None
        if row_class == "only_in_a":
            reason = _why_missing(kind, value, present["source_name"], b_context)
        elif row_class == "only_in_b":
            reason = _why_missing(kind, value, present["source_name"], a_context)
        rows.append(
            DiffRow(
                kind=kind,
                value=value,
                source_id=source_id,
                source_name=present["source_name"],
                row_class=row_class,
                a=_compared(a) if a else None,
                b=_compared(b) if b else None,
                fields_changed=fields_changed,
                reason=reason,
            )
        )
    rows.sort(
        key=lambda row: (
            CLASS_ORDER.index(row.row_class),
            row.value,
            row.kind,
            row.source_name,
        )
    )
    if only_changes:
        rows = [row for row in rows if row.row_class != "unchanged"]
    return DiffResult(
        a=a_side,
        b=b_side,
        complete=is_complete(a_side.status, b_side.status),
        rows=tuple(rows),
    )
