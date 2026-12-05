"""The audit log's plain-language layer.

Every entry is written here, from one place, so the log reads consistently and a
reviewer never has to guess what an action means. The rules this module keeps:

* an entry says what was asked, which platform answered, what came back and what
  was stored, in sentences that stand on their own without the code;
* the words in those sentences are the system's own. The only caller-supplied
  text that appears is the identifier the user asked about - never a string a
  platform returned, which is the Phase 3.1 rule carried into the log;
* ``detail`` carries the structured fields beside the sentence, so a reader who
  wants the numbers does not have to parse prose.

Actions are a closed vocabulary (:data:`AUDIT_ACTIONS`): a new kind of entry gets
a name here, in one reviewable place.
"""

from __future__ import annotations

from typing import Any, Final

from app.core.states import FindingState, VerificationStatus
from app.db.models import AuditEntry, FindingChange
from app.db.repositories.audit import AuditRepository

#: Every action the log can record.
AUDIT_ACTIONS: Final[tuple[str, ...]] = (
    "investigation.created",
    "investigation.run_started",
    "investigation.cancelled",
    "investigation.deleted",
    "probe.recorded",
    "probe.changed",
)

#: Plain-language descriptions, used by the API and the docs so a reader knows
#: what each action means without opening the code.
ACTION_DESCRIPTIONS: Final[dict[str, str]] = {
    "investigation.created": "An investigation was created and its identifiers were stored.",
    "investigation.run_started": "A run was started: every selected source is checked against every target.",
    "investigation.cancelled": "A running investigation was cancelled before it finished.",
    "investigation.deleted": "An investigation and everything derived from it were deleted.",
    "probe.recorded": "One identifier was checked against one platform and the answer was stored.",
    "probe.changed": "A re-check answered differently from the stored answer; both were kept.",
}


def _sentence_for_state(state: FindingState) -> str:
    """Describe a finding state in words a reader who is not a developer follows."""
    return {
        FindingState.FOUND: "the platform returned its own record and it names the identifier",
        FindingState.NOT_FOUND: "the platform answered with its documented absence signal",
        FindingState.UNKNOWN: "the answer was inconclusive and proves nothing either way",
        FindingState.RATE_LIMITED: "the platform asked us to slow down, so the check did not answer",
        FindingState.ERROR: "the check failed before it could get an answer",
    }[state]


async def record_investigation_created(
    audit: AuditRepository,
    *,
    investigation_id: str,
    targets: list[tuple[str, str]],
    selected_sources: list[str] | None,
) -> AuditEntry:
    """Log the creation of an investigation."""
    asked = ", ".join(f"{kind} '{value}'" for kind, value in targets)
    if selected_sources is None:
        scope = "every registered source"
    else:
        scope = "only " + ", ".join(selected_sources)
    summary = (
        f"Created investigation {investigation_id} for {len(targets)} identifier(s): {asked}. "
        f"The run, when started, will check {scope}."
    )
    return await audit.append(
        action="investigation.created",
        investigation_id=investigation_id,
        subject=asked[:254],
        summary=summary,
        detail={
            "targets": [{"kind": kind, "value": value} for kind, value in targets],
            "selected_sources": selected_sources,
        },
    )


async def record_run_started(
    audit: AuditRepository, *, investigation_id: str, total_tasks: int
) -> AuditEntry:
    """Log the start of a run."""
    summary = (
        f"Started the run of investigation {investigation_id}: {total_tasks} check(s) were queued, "
        "one per target and source. Nothing was written to the platforms; each check is a single "
        "public read."
    )
    return await audit.append(
        action="investigation.run_started",
        investigation_id=investigation_id,
        summary=summary,
        detail={"total_tasks": total_tasks},
    )


async def record_run_cancelled(
    audit: AuditRepository,
    *,
    investigation_id: str,
    completed_tasks: int,
    failed_tasks: int,
    total_tasks: int,
) -> AuditEntry:
    """Log the cancellation of a run."""
    summary = (
        f"Cancelled the run of investigation {investigation_id} after {completed_tasks} completed "
        f"and {failed_tasks} failed check(s) out of {total_tasks}. Checks that never ran are "
        "recorded as cancelled, not as negative findings."
    )
    return await audit.append(
        action="investigation.cancelled",
        investigation_id=investigation_id,
        summary=summary,
        detail={
            "completed_tasks": completed_tasks,
            "failed_tasks": failed_tasks,
            "total_tasks": total_tasks,
        },
    )


async def record_probe(
    audit: AuditRepository,
    *,
    investigation_id: str,
    target_kind: str,
    target_value: str,
    platform: str,
    state: FindingState,
    verification: VerificationStatus,
    confidence: float | None,
    http_status: int | None,
    finding_id: int,
    observation_id: int,
    change: FindingChange | None,
    observation_count: int,
) -> AuditEntry:
    """Log one check and what was stored for it."""
    confidence_text = "no confidence score" if confidence is None else f"confidence {confidence:.2f}"
    status_text = "no HTTP status" if http_status is None else f"HTTP {http_status}"
    target_kind = getattr(target_kind, "value", target_kind)
    target_value = str(target_value)
    if change is None:
        stored = (
            f"Stored as finding {finding_id} against observation {observation_id}, which has now "
            f"been observed {observation_count} time(s)."
        )
        action = "probe.recorded"
    else:
        # The sentence deliberately does not name the earlier answer. That answer can
        # belong to an investigation that is later deleted, and a log line that never
        # carried it cannot leak it; the change row keeps both answers for as long as
        # both investigations exist.
        stored = (
            f"Stored as finding {finding_id} against observation {observation_id}. This check "
            "answered differently from the answer stored for this pair, so a change record was "
            "added: nothing was overwritten, and the earlier answer is kept there rather than "
            "repeated here."
        )
        action = "probe.changed"
    summary = (
        f"Checked {target_kind} '{target_value}' on {platform}: {status_text}, "
        f"{_sentence_for_state(state)}, recorded as {state.value} with "
        f"{verification.value} evidence and {confidence_text}. {stored}"
    )
    return await audit.append(
        action=action,
        investigation_id=investigation_id,
        subject=f"{target_kind} '{target_value}' on {platform}"[:254],
        summary=summary,
        detail={
            "platform": platform,
            "target_kind": target_kind,
            "target_value": target_value,
            "http_status": http_status,
            "state": state.value,
            "verification_status": verification.value,
            "confidence": confidence,
            "finding_id": finding_id,
            "observation_id": observation_id,
            "changed": change is not None,
        },
    )


async def record_deletion(
    audit: AuditRepository,
    *,
    investigation_id: str,
    findings_deleted: int,
    observations_removed: int,
    observations_kept: int,
    audit_entries_redacted: int,
    detail_extra: dict[str, Any] | None = None,
) -> AuditEntry:
    """Log the deletion of an investigation, after its entries were redacted."""
    summary = (
        f"Deleted investigation {investigation_id} and everything derived from it: "
        f"{findings_deleted} finding(s) removed, {observations_removed} observation(s) and their "
        f"history removed, {observations_kept} observation(s) kept because another investigation "
        f"still reports them, and {audit_entries_redacted} earlier audit entr(ies) redacted to a "
        "tombstone. The identifiers are no longer stored."
    )
    return await audit.append(
        action="investigation.deleted",
        investigation_id=investigation_id,
        summary=summary,
        detail={
            "findings_deleted": findings_deleted,
            "observations_removed": observations_removed,
            "observations_kept": observations_kept,
            "audit_entries_redacted": audit_entries_redacted,
            **(detail_extra or {}),
        },
    )
