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

from app.core.text import counted

from typing import Any, Final, Sequence

from app.core.states import FindingState, VerificationStatus
from app.db.models import UNATTRIBUTED_OPERATOR, AuditEntry, FindingChange
from app.db.repositories.audit import AuditRepository

#: Every action the log can record.
AUDIT_ACTIONS: Final[tuple[str, ...]] = (
    "investigation.created",
    "investigation.run_started",
    "investigation.completed",
    "investigation.failed",
    "investigation.cancelled",
    "investigation.deleted",
    "investigation.exported",
    "probe.recorded",
    "probe.changed",
)

#: Plain-language descriptions, used by the API and the docs so a reader knows
#: what each action means without opening the code.
ACTION_DESCRIPTIONS: Final[dict[str, str]] = {
    "investigation.created": "An investigation was created and its identifiers were stored.",
    "investigation.run_started": "A run was started: every selected source is checked against every target.",
    "investigation.completed": "A run finished and every check in its plan was answered.",
    "investigation.failed": (
        "A run ended without finishing, because of an error or because the process stopped."
    ),
    "investigation.cancelled": "A running investigation was cancelled before it finished.",
    "investigation.deleted": "An investigation and everything derived from it were deleted.",
    "investigation.exported": (
        "A report of the investigation was exported, with the hash of the file's body recorded."
    ),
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


def who(operator: str, verb: str, subject: str) -> str:
    """The opening of a sentence that names who acted, or says nobody was named.

    A log that said "the system" when nobody was named would be inventing an
    actor. It says so instead, and the entry's actor column carries the same word.
    """
    if operator == UNATTRIBUTED_OPERATOR:
        sentence = f"{subject} was {verb} with no operator named"
    else:
        sentence = f"Operator '{operator}' {verb} {subject}"
    return sentence[0].upper() + sentence[1:]


async def record_investigation_created(
    audit: AuditRepository,
    *,
    investigation_id: str,
    targets: list[tuple[str, str]],
    selected_sources: list[str] | None,
    operator: str = UNATTRIBUTED_OPERATOR,
    consent_declared: bool | None = None,
) -> AuditEntry:
    """Log the creation of an investigation, and who asked for it."""
    asked = ", ".join(f"{kind} '{value}'" for kind, value in targets)
    if selected_sources is None:
        scope = "every registered source"
    else:
        scope = "only " + ", ".join(selected_sources)
    opening = who(operator, "created", f"investigation {investigation_id}")
    summary = (
        f"{opening} for {counted(len(targets), 'identifier')}: {asked}. "
        f"The scope it was created with: {scope}. Nothing has been checked yet."
    )
    if consent_declared:
        # Declared, not verified: the system cannot check this, and the log must not
        # read as if it had.
        summary += (
            " The operator declared that this is their own account or that the owner "
            "agreed to the check. The system records the declaration and cannot verify it."
        )
    return await audit.append(
        action="investigation.created",
        investigation_id=investigation_id,
        actor=operator,
        subject=asked[:254],
        summary=summary,
        detail={
            "operator": operator,
            "targets": [{"kind": kind, "value": value} for kind, value in targets],
            "selected_sources": selected_sources,
            "consent_declared": consent_declared,
        },
    )


async def record_run_started(
    audit: AuditRepository,
    *,
    investigation_id: str,
    total_tasks: int,
    operator: str = UNATTRIBUTED_OPERATOR,
    skipped_pairs: int = 0,
    not_asked: Sequence[tuple[str, str]] = (),
    skipped: Sequence[tuple[str, str]] = (),
) -> AuditEntry:
    """Log the start of a run, what it will check, and what it will not.

    ``not_asked`` is the part that matters when a plan is empty or short: a target
    no approved source can check is not a failed check, it is a target that was
    never sent anywhere. The entry says so, so a reader of the log does not have to
    read an empty result as a run that found nothing.
    """
    opening = who(operator, "started", f"the run of investigation {investigation_id}")
    summary = (
        f"{opening}: queued {counted(total_tasks, 'check')}, one per target and source. Nothing was "
        "written to the platforms; each check is a single public read."
    )
    if not_asked:
        listed = ", ".join(f"{kind} '{value}'" for kind, value in not_asked)
        summary += (
            f" Not asked at all: {counted(len(not_asked), 'target')}, because no approved source "
            f"can check that kind: {listed}. Nothing was sent for them, so they are not failures."
        )
    if skipped_pairs:
        summary += (
            f" Left out of the plan for the same reason: "
            f"{counted(skipped_pairs, 'target-and-source pair')}."
        )
    return await audit.append(
        action="investigation.run_started",
        investigation_id=investigation_id,
        actor=operator,
        summary=summary,
        detail={
            "operator": operator,
            "total_tasks": total_tasks,
            "skipped_pairs": skipped_pairs,
            "skipped": [{"source": source, "kind": kind} for source, kind in skipped],
            "not_asked": [{"kind": kind, "value": value} for kind, value in not_asked],
        },
    )


async def record_run_finished(
    audit: AuditRepository,
    *,
    investigation_id: str,
    outcome: str,
    total_tasks: int,
    completed_tasks: int,
    failed_tasks: int,
    interrupted_tasks: int = 0,
    operator: str = UNATTRIBUTED_OPERATOR,
    cause: str | None = None,
    warning: str | None = None,
) -> AuditEntry:
    """Log how a run ended, with the counts it ended on.

    Without this entry the log says a run started and never says what became of
    it: a reader could not tell a finished run from one whose process died, and a
    recovery that marked eleven checks interrupted left no trace at all. The
    counts are the ones the rows hold, so the sentence and the task table agree.

    ``outcome`` is ``completed`` or ``failed``. A cancellation has its own entry,
    written where the stop is persisted.

    ``warning`` is the run-level warning a reader needs when the failures are not
    about the targets - one error class covering an unusual share of the checks that
    got no answer. It is written into the sentence as well as the detail, because a
    reader who only skims the log is exactly the reader it is for.
    """
    if outcome not in {"completed", "failed"}:
        raise ValueError(f"unknown run outcome: {outcome}")
    if outcome == "completed":
        opening = who(operator, "finished", f"the run of investigation {investigation_id}")
        summary = (
            f"{opening}: {completed_tasks} of {counted(total_tasks, 'check')} answered"
            + (f", {failed_tasks} failed." if failed_tasks else ", none failed.")
        )
        action = "investigation.completed"
    else:
        opening = who(operator, "could not finish", f"the run of investigation {investigation_id}")
        parts = [f"{completed_tasks} of {counted(total_tasks, 'check')} answered"]
        if failed_tasks:
            parts.append(f"{failed_tasks} failed")
        if interrupted_tasks:
            parts.append(f"{interrupted_tasks} were interrupted and are not answers")
        summary = f"{opening}: " + ", ".join(parts) + "."
        if cause:
            summary += f" {cause[0].upper()}{cause[1:]}"
        action = "investigation.failed"
    if warning:
        summary += f" {warning[0].upper()}{warning[1:]}"
    return await audit.append(
        action=action,
        investigation_id=investigation_id,
        actor=operator,
        summary=summary,
        detail={
            "operator": operator,
            "outcome": outcome,
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "failed_tasks": failed_tasks,
            "interrupted_tasks": interrupted_tasks,
            "cause": cause,
            "warning": warning,
        },
    )


async def record_run_cancelled(
    audit: AuditRepository,
    *,
    investigation_id: str,
    completed_tasks: int,
    failed_tasks: int,
    total_tasks: int,
    operator: str = UNATTRIBUTED_OPERATOR,
) -> AuditEntry:
    """Log the cancellation of a run."""
    opening = who(operator, "cancelled", f"the run of investigation {investigation_id}")
    summary = (
        f"{opening} after {completed_tasks} completed "
        f"and {counted(failed_tasks, 'failed check')} out of {total_tasks}. Checks that never ran are "
        "recorded as cancelled, not as negative findings."
    )
    return await audit.append(
        action="investigation.cancelled",
        investigation_id=investigation_id,
        actor=operator,
        summary=summary,
        detail={
            "operator": operator,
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
    operator: str = UNATTRIBUTED_OPERATOR,
    signals: Sequence[str] = (),
) -> AuditEntry:
    """Log one check and what was stored for it."""
    confidence_text = "no confidence score" if confidence is None else f"confidence {confidence:.2f}"
    status_text = "no HTTP status" if http_status is None else f"HTTP {http_status}"
    target_kind = getattr(target_kind, "value", target_kind)
    target_value = str(target_value)
    if change is None:
        stored = (
            f"Stored as finding {finding_id} against observation {observation_id}, which has now "
            f"been observed {counted(observation_count, 'time')}."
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
        actor=operator,
        subject=f"{target_kind} '{target_value}' on {platform}"[:254],
        summary=summary,
        detail={
            "operator": operator,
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
            # Which signals the finding rests on, in the collector's own vocabulary.
            # A reader can see whether an absence was confirmed by a live control
            # request in this run or rests on the captured signal alone.
            "signals_agreed": list(signals),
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
    operator: str = UNATTRIBUTED_OPERATOR,
) -> AuditEntry:
    """Log the deletion of an investigation, after its entries were redacted."""
    opening = who(operator, "deleted", f"investigation {investigation_id}")
    summary = (
        f"{opening} and everything derived from it: "
        f"{counted(findings_deleted, 'finding')} removed, "
        f"{counted(observations_removed, 'observation')} and their history removed, "
        f"{counted(observations_kept, 'observation')} kept because another investigation still "
        f"reports them, and "
        f"{counted(audit_entries_redacted, 'earlier audit entry', 'earlier audit entries')} "
        "redacted to a tombstone. The identifiers are no longer stored."
    )
    return await audit.append(
        action="investigation.deleted",
        investigation_id=investigation_id,
        actor=operator,
        summary=summary,
        detail={
            "operator": operator,
            "findings_deleted": findings_deleted,
            "observations_removed": observations_removed,
            "observations_kept": observations_kept,
            "audit_entries_redacted": audit_entries_redacted,
            **(detail_extra or {}),
        },
    )


async def record_export(
    audit: AuditRepository,
    *,
    investigation_id: str,
    fmt: str,
    sha256: str,
    byte_size: int,
    operator: str = UNATTRIBUTED_OPERATOR,
    language: str | None = None,
) -> AuditEntry:
    """Log one export, before the file is handed over.

    The hash is the point: it is the only thing that ties a file someone is holding to
    the run it claims to describe. It is written first, so a file that was handed over
    always has an entry behind it.

    ``language`` names the edition when the format has one (the PDF and the HTML file
    exist in English and Arabic). It is recorded so a reader of the log can tell which
    of two files of the same run they are looking at.
    """
    edition = "" if language in (None, "en") else " in %s" % language
    detail = {"format": fmt, "sha256": sha256, "byte_size": byte_size}
    if language is not None:
        detail["language"] = language
    return await audit.append(
        action="investigation.exported",
        investigation_id=investigation_id,
        actor=operator,
        summary=(
            "The investigation was exported as %s%s (%d bytes). The SHA-256 of the file body "
            "is %s, and it is the hash a reader can recompute from the file itself."
            % (fmt, edition, byte_size, sha256)
        ),
        detail=detail,
    )
