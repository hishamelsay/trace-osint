"""Request and response models for the HTTP API.

These models describe the *shape* of a request: types, lengths, allowed kinds
and unknown-field rejection. They deliberately contain no configuration-dependent
logic, so they validate identically for every application instance. Normalisation
that depends on settings - the default phone region in particular - happens in
:mod:`app.api.validation`, against the settings of the running application.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import inspect as sa_inspect

from app.core.states import (
    CONFIDENCE_SEMANTICS,
    FindingState,
    InvestigationStatus,
    TargetKind,
    VerificationStatus,
)
from app.db.models import AuditEntry, Finding, FindingChange, FindingObservation, Investigation
from app.results.explain import ConfidenceExplanation, explain
from app.web.masking import mask_identifier


def _as_utc(value: datetime) -> datetime:
    """Return a timezone-aware UTC datetime.

    SQLite does not store the offset, so a value read back from the database is
    naive. Attaching UTC keeps API output identical before and after a round
    trip, which is what makes timestamps comparable between responses.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _loaded_observation(finding: Finding) -> FindingObservation | None:
    """Return the finding's observation when the caller loaded it.

    The models declare ``lazy="raise"``, so an unloaded relationship raises on
    access. A finding read by a path that did not ask for the observation still
    renders: the fields that need it are left null rather than failing the whole
    response.
    """
    state = sa_inspect(finding)
    if "observation" in state.unloaded:
        return None
    return finding.observation


class TargetIn(BaseModel):
    """One identifier submitted for investigation.

    The value is kept as sent. Canonicalisation needs the application's
    configured phone region, so it happens in :func:`app.api.validation.normalise_targets`
    rather than in a validator here.
    """

    model_config = ConfigDict(extra="forbid")

    kind: TargetKind = Field(description="username, email or phone")
    value: str = Field(min_length=1, max_length=254, description="The raw identifier")


class InvestigationCreate(BaseModel):
    """Payload for creating an investigation."""

    model_config = ConfigDict(extra="forbid")

    targets: list[TargetIn] = Field(min_length=1, max_length=20)
    label: str | None = Field(default=None, max_length=120)
    operator: str | None = Field(
        default=None,
        max_length=32,
        description=(
            "Who is asking for this investigation. Recorded on the investigation and on "
            "every audit entry written for it. There is no authentication yet, so this is "
            "a self-declared name; when it is omitted the investigation is recorded as "
            "'unattributed'."
        ),
    )
    sources: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=20,
        description=(
            "Optional list of registered source names to check. Omit it to check every "
            "registered source. A name that is not registered, or is registered but "
            "disabled, is rejected with 422 rather than silently skipped."
        ),
    )
    consent: bool | None = Field(
        default=None,
        description=(
            "The operator's declaration that the target is their own account, or that its "
            "owner agreed to the check. The interface sends true; it is stored with the UTC "
            "moment it was given. A declaration, not a verification: the system cannot check "
            "whether it is true. Omit it and the row records that no basis was recorded, "
            "which is not the same as a refusal."
        ),
    )

    @field_validator("sources")
    @classmethod
    def _clean_sources(cls, value: list[str] | None) -> list[str] | None:
        """Reject blank names and duplicates; keep the caller's order."""
        if value is None:
            return None
        cleaned: list[str] = []
        seen: set[str] = set()
        for name in value:
            candidate = name.strip()
            if not candidate:
                raise ValueError("a source name cannot be blank")
            key = candidate.casefold()
            if key in seen:
                raise ValueError(f"duplicate source: {candidate}")
            seen.add(key)
            cleaned.append(candidate)
        return cleaned

    @field_validator("label")
    @classmethod
    def _strip_label(cls, value: str | None) -> str | None:
        """Treat a blank label as absent."""
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class TargetOut(BaseModel):
    """A stored target."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: TargetKind
    value: str


class SourceOut(BaseModel):
    """A public source referenced by a finding."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    category: str


class ConfidenceExplanationOut(BaseModel):
    """Why a stored result carries the confidence it does, and what it misses."""

    score: float | None = Field(default=None, description="The stored evidence-strength score")
    basis: str = Field(description="The class of evidence that produced the score")
    evidence: str | None = Field(
        default=None,
        description="The evidence sentence the explanation was composed from, verbatim",
    )
    missing: list[str] = Field(default_factory=list, description="What the evidence does not cover")
    summary: str = Field(description="One plain-language paragraph combining the two")

    @classmethod
    def from_explanation(cls, explanation: ConfidenceExplanation) -> "ConfidenceExplanationOut":
        """Build the response model from the derived explanation."""
        return cls(
            score=explanation.score,
            basis=explanation.basis,
            evidence=explanation.evidence,
            missing=list(explanation.missing),
            summary=explanation.summary,
        )


class FindingOut(BaseModel):
    """A stored finding with its evidence."""

    id: int
    target_id: int
    state: FindingState = Field(description="FOUND, NOT_FOUND, UNKNOWN, RATE_LIMITED or ERROR")
    verification_status: VerificationStatus
    confidence: float | None = Field(
        default=None, ge=0.0, le=1.0, description=CONFIDENCE_SEMANTICS
    )
    evidence_summary: str | None
    public_url: str | None
    collected_at: datetime
    source: SourceOut | None = None
    observation_id: int | None = Field(
        default=None,
        description=(
            "The canonical observation this finding reports. Two investigations that checked the "
            "same identifier on the same source share one observation id."
        ),
    )
    observation_count: int | None = Field(
        default=None, description="How many times this pair has been observed in total"
    )
    confidence_explanation: ConfidenceExplanationOut | None = Field(
        default=None,
        description=(
            "Derived on read from the stored fields: which evidence produced the confidence and "
            "what it does not cover."
        ),
    )

    @field_validator("collected_at", mode="before")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        """Normalise the collection timestamp to UTC."""
        return _as_utc(value)

    @classmethod
    def from_model(cls, finding: Finding) -> "FindingOut":
        """Build the response model from a fully loaded ORM row."""
        observation = _loaded_observation(finding)
        explanation = explain(
            state=finding.finding_state,
            verification=VerificationStatus(finding.verification_status),
            confidence=finding.confidence,
            evidence_summary=finding.evidence_summary,
            platform=finding.source.name if finding.source is not None else None,
        )
        return cls(
            id=finding.id,
            target_id=finding.target_id,
            state=finding.finding_state,
            verification_status=VerificationStatus(finding.verification_status),
            confidence=finding.confidence,
            evidence_summary=finding.evidence_summary,
            public_url=finding.public_url,
            collected_at=finding.collected_at,
            source=SourceOut.model_validate(finding.source) if finding.source is not None else None,
            observation_id=finding.observation_id,
            observation_count=observation.observation_count if observation is not None else None,
            confidence_explanation=ConfidenceExplanationOut.from_explanation(explanation),
        )


class InvestigationOut(BaseModel):
    """An investigation without its findings."""

    id: str
    status: InvestigationStatus
    label: str | None
    operator: str = Field(
        description="Who asked for this investigation, or 'unattributed' when nobody was named."
    )
    created_at: datetime
    updated_at: datetime
    targets: list[TargetOut] = Field(default_factory=list)
    selected_sources: list[str] | None = Field(
        default=None,
        description="The sources this investigation asked for; null means every registered source.",
    )

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        """Normalise timestamps so a round trip does not change their form."""
        return _as_utc(value)

    @classmethod
    def from_model(
        cls, investigation: Investigation, *, mask_targets: bool = False
    ) -> "InvestigationOut":
        """Build the response model from a fully loaded ORM row.

        ``mask_targets`` shortens a phone number or an email address the way the public
        history page does. A response anyone can read is a directory, and the identifier
        is what a crawler harvests from it. The run page, the report and its exports build
        their own payload from the row, so they keep naming the identifier in full: a
        report that will not say what it is about is useless.
        """
        targets = [TargetOut.model_validate(target) for target in investigation.targets]
        if mask_targets:
            targets = [
                target.model_copy(update={"value": mask_identifier(target.kind, target.value)})
                for target in targets
            ]
        return cls(
            id=investigation.id,
            status=InvestigationStatus(investigation.status),
            label=investigation.label,
            operator=investigation.operator,
            created_at=investigation.created_at,
            updated_at=investigation.updated_at,
            targets=targets,
            selected_sources=(
                list(investigation.selected_sources)
                if investigation.selected_sources is not None
                else None
            ),
        )


class InvestigationDetailOut(InvestigationOut):
    """An investigation with its findings."""

    findings: list[FindingOut] = Field(default_factory=list)

    @classmethod
    def from_model(
        cls, investigation: Investigation, *, mask_targets: bool = False
    ) -> "InvestigationDetailOut":
        """Build the response model, including findings and their sources."""
        base = InvestigationOut.from_model(investigation, mask_targets=mask_targets)
        return cls(
            **base.model_dump(),
            findings=[FindingOut.from_model(finding) for finding in investigation.findings],
        )


class InvestigationListOut(BaseModel):
    """A page of investigations."""

    items: list[InvestigationOut]
    total: int
    limit: int
    offset: int


class ProgressOut(BaseModel):
    """Live or persisted progress of one investigation run."""

    investigation_id: str
    status: str
    total_tasks: int
    completed_tasks: int
    successful_tasks: int
    failed_tasks: int
    cancelled_tasks: int
    interrupted_tasks: int = 0
    skipped_pairs: int = Field(
        default=0,
        description=(
            "Target-and-source pairs the plan left out because the source cannot answer for "
            "that target kind. These were never sent, so they are not failures."
        ),
    )
    warning: str | None = Field(
        default=None,
        description=(
            "The run-level warning while it holds: an unusual share of the checks so far ended in "
            "the same error class. Present on the live stream as well as in the report."
        ),
    )
    not_asked_targets: int = Field(
        default=0,
        description="Targets no approved source can check, so they were not asked anywhere.",
    )
    current_source: str | None = None
    progress_percent: int
    started_at: datetime | None = None
    last_update: datetime

    @field_validator("last_update", "started_at", mode="before")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        """Normalise timestamps to UTC, as everywhere else in this API."""
        return _as_utc(value) if value is not None else None

    @classmethod
    def from_snapshot(cls, snapshot: object) -> "ProgressOut":
        """Build the response model from an engine snapshot."""
        return cls(
            investigation_id=snapshot.investigation_id,  # type: ignore[attr-defined]
            status=snapshot.status,  # type: ignore[attr-defined]
            total_tasks=snapshot.total_tasks,  # type: ignore[attr-defined]
            completed_tasks=snapshot.completed_tasks,  # type: ignore[attr-defined]
            successful_tasks=snapshot.successful_tasks,  # type: ignore[attr-defined]
            failed_tasks=snapshot.failed_tasks,  # type: ignore[attr-defined]
            cancelled_tasks=snapshot.cancelled_tasks,  # type: ignore[attr-defined]
            interrupted_tasks=getattr(snapshot, "interrupted_tasks", 0),
            skipped_pairs=getattr(snapshot, "skipped_pairs", 0),
            not_asked_targets=getattr(snapshot, "not_asked_targets", 0),
            current_source=snapshot.current_source,  # type: ignore[attr-defined]
            progress_percent=snapshot.progress_percent,  # type: ignore[attr-defined]
            started_at=snapshot.started_at,  # type: ignore[attr-defined]
            last_update=snapshot.last_update,  # type: ignore[attr-defined]
        )


class DatabaseHealth(BaseModel):
    """Database status as reported by the health endpoint."""

    status: Literal["ok", "unavailable"]
    dialect: str


class HealthOut(BaseModel):
    """Liveness and readiness response."""

    status: Literal["ok", "degraded"]
    app: str
    version: str
    environment: str
    uptime_seconds: float
    database: DatabaseHealth


class ErrorDetail(BaseModel):
    """One field-level validation problem."""

    field: str
    message: str
    type: str


class ErrorBody(BaseModel):
    """The canonical error payload."""

    code: str
    message: str
    request_id: str | None = None
    details: Any = None


class ErrorResponse(BaseModel):
    """Envelope for every error the API returns."""

    error: ErrorBody


class AuditEntryOut(BaseModel):
    """One entry of the append-only audit log."""

    id: int
    investigation_id: str | None
    action: str
    action_description: str = Field(description="What this action means, in plain words")
    actor: str
    subject: str | None = Field(default=None, description="What was asked; null once redacted")
    summary: str = Field(description="A sentence a reviewer can follow without the code")
    detail: dict[str, Any] | None = Field(default=None, description="Structured facts; null once redacted")
    redacted_at: datetime | None = Field(
        default=None, description="When the content was removed, if it was"
    )
    redacted_reason: str | None = None
    created_at: datetime

    @field_validator("created_at", "redacted_at", mode="before")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        """Normalise timestamps to UTC, as everywhere else in this API."""
        return _as_utc(value) if value is not None else None

    @classmethod
    def from_model(cls, entry: AuditEntry) -> "AuditEntryOut":
        """Build the response model from a stored entry.

        A tombstone, and the entry that records a deletion, are the only rows that describe
        an investigation that no longer exists. The operator on those rows is the person who
        asked for the deleted run, and their name is a self-declared string from a public
        form: it is shortened here for the same reason the history list shortens it, because
        a reader of the log has no more right to a full name than a reader of the list. The
        stored row is untouched; the name is still there for anyone with the database.
        """
        from app.audit import ACTION_DESCRIPTIONS
        from app.db.repositories.audit import DELETION_ACTION
        from app.web.masking import mask_operator

        actor = entry.actor
        summary = entry.summary
        detail = entry.detail
        if entry.redacted_at is not None or entry.action == DELETION_ACTION:
            masked = mask_operator(actor)
            if masked != actor:
                summary = summary.replace(f"'{actor}'", f"'{masked}'")
                if isinstance(detail, dict) and detail.get("operator") == actor:
                    detail = {**detail, "operator": masked}
            actor = masked
        return cls(
            id=entry.id,
            investigation_id=entry.investigation_id,
            action=entry.action,
            action_description=ACTION_DESCRIPTIONS.get(
                entry.action, "An action this build does not describe."
            ),
            actor=actor,
            subject=entry.subject,
            summary=summary,
            detail=detail,
            redacted_at=entry.redacted_at,
            redacted_reason=entry.redacted_reason,
            created_at=entry.created_at,
        )


class AuditListOut(BaseModel):
    """A page of audit entries."""

    items: list[AuditEntryOut]
    total: int
    limit: int
    offset: int


class DeletionResultOut(BaseModel):
    """What deleting an investigation removed, and what it left behind."""

    investigation_id: str
    findings_deleted: int
    targets_deleted: int
    engine_tasks_deleted: int
    observations_removed: int = Field(
        description="Observations deleted because no other investigation still reports them"
    )
    observations_kept: int = Field(
        description="Observations kept because another investigation still reports them"
    )
    audit_entries_redacted: int = Field(
        description="Audit entries reduced to a tombstone instead of being deleted"
    )
    change_rows_scrubbed: int = Field(
        default=0,
        description=(
            "Change rows whose earlier answer, URL and timestamp came from the deleted "
            "investigation and were cleared"
        ),
    )
    change_rows_deleted: int = Field(
        default=0,
        description="Change rows that belonged to the deleted investigation and were removed",
    )


class ObservationChangeOut(BaseModel):
    """One recorded difference between two observations of the same pair.

    Both sides are here in full: what the earlier answer said, what the later one
    said, the evidence text and the URL on each side, and which runs saw them. A
    change row that says something moved without saying what is a history a reader
    cannot use.

    When the earlier answer belonged to a deleted investigation its content is
    gone. That side is returned as null with ``previous_redacted`` set, never as
    UNKNOWN: UNKNOWN is a real answer this system records, and a reader must not
    mistake one for the other.
    """

    id: int
    investigation_id: str | None = Field(
        default=None, description="The run that recorded the newer answer"
    )
    previous_investigation_id: str | None = Field(
        default=None, description="The run that recorded the earlier answer, when it is known"
    )
    previous_redacted: bool = Field(
        default=False,
        description=(
            "True when the earlier answer was removed with a deleted investigation; every "
            "previous_* field is then null"
        ),
    )
    previous_state: FindingState | None = None
    previous_verification_status: VerificationStatus | None = None
    previous_confidence: float | None = None
    previous_evidence_summary: str | None = Field(
        default=None, description="What the earlier check observed, in its own words"
    )
    previous_public_url: str | None = Field(
        default=None, description="The page the earlier check pointed at"
    )
    previous_observed_at: datetime | None = Field(
        default=None,
        description="None when the earlier answer belonged to a deleted investigation",
    )
    previous_redacted_at: datetime | None = Field(
        default=None,
        description="When the earlier answer was removed with its investigation",
    )
    new_state: FindingState
    new_verification_status: VerificationStatus
    new_confidence: float | None
    new_evidence_summary: str | None = Field(
        default=None, description="What the later check observed, in its own words"
    )
    new_public_url: str | None = Field(
        default=None, description="The page the later check pointed at"
    )
    fields_changed: list[str] = Field(
        default_factory=list,
        description=(
            "Which of state, verification_status and confidence moved. Evidence text and "
            "URL are recorded beside a change but never decide one, because they carry "
            "durations and attempt counts"
        ),
    )
    detected_at: datetime

    @field_validator("previous_observed_at", "detected_at", mode="before")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        """Normalise timestamps to UTC, and pass a missing one through.

        ``previous_observed_at`` is null when the earlier answer belonged to a
        deleted investigation, which is a fact about the record rather than an
        error to raise on.
        """
        return None if value is None else _as_utc(value)

    @classmethod
    def from_model(cls, change: FindingChange) -> "ObservationChangeOut":
        """Build the response model from a stored change row."""
        redacted = change.previous_redacted_at is not None
        fields_changed: list[str] = []
        if not redacted:
            if change.previous_state != change.new_state:
                fields_changed.append("state")
            if change.previous_verification_status != change.new_verification_status:
                fields_changed.append("verification_status")
            if change.previous_confidence != change.new_confidence:
                fields_changed.append("confidence")
        return cls(
            id=change.id,
            investigation_id=change.investigation_id,
            previous_investigation_id=change.previous_investigation_id,
            previous_redacted=redacted,
            previous_state=None if redacted else FindingState(change.previous_state),
            previous_verification_status=(
                None if redacted else VerificationStatus(change.previous_verification_status)
            ),
            previous_confidence=None if redacted else change.previous_confidence,
            previous_evidence_summary=None if redacted else change.previous_evidence_summary,
            previous_public_url=None if redacted else change.previous_public_url,
            previous_observed_at=change.previous_observed_at,
            previous_redacted_at=change.previous_redacted_at,
            new_state=FindingState(change.new_state),
            new_verification_status=VerificationStatus(change.new_verification_status),
            new_confidence=change.new_confidence,
            new_evidence_summary=change.new_evidence_summary,
            new_public_url=change.new_public_url,
            fields_changed=fields_changed,
            detected_at=change.detected_at,
        )


class ObservationSummaryOut(BaseModel):
    """One identifier's answer from one source, with how much history it carries."""

    id: int
    source: SourceOut | None = None
    target_kind: TargetKind
    target_value: str
    state: FindingState
    verification_status: VerificationStatus
    confidence: float | None
    public_url: str | None
    first_observed_at: datetime
    last_observed_at: datetime
    observation_count: int
    change_count: int = Field(
        default=0,
        description=(
            "How many recorded changes this observation has. A change is written only when "
            "state, verification or confidence moved, so a URL-only difference leaves no row"
        ),
    )

    @field_validator("first_observed_at", "last_observed_at", mode="before")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        """Normalise timestamps to UTC."""
        return _as_utc(value)

    @classmethod
    def from_model(
        cls, observation: FindingObservation, *, source: Source | None = None, change_count: int = 0
    ) -> "ObservationSummaryOut":
        """Build the summary from a stored observation."""
        return cls(
            id=observation.id,
            source=SourceOut.model_validate(source) if source is not None else None,
            target_kind=TargetKind(observation.target_kind),
            target_value=observation.target_value,
            state=FindingState(observation.state),
            verification_status=VerificationStatus(observation.verification_status),
            confidence=observation.confidence,
            public_url=observation.public_url,
            first_observed_at=observation.first_observed_at,
            last_observed_at=observation.last_observed_at,
            observation_count=observation.observation_count,
            change_count=change_count,
        )


class ObservationListOut(BaseModel):
    """Every source's answer for one identifier."""

    target_kind: TargetKind
    target_value: str
    count: int
    items: list[ObservationSummaryOut] = Field(default_factory=list)


class ObservationOut(BaseModel):
    """The canonical answer for one (source, identifier) pair and its history."""

    id: int
    source: SourceOut | None = None
    target_kind: TargetKind
    target_value: str
    state: FindingState
    verification_status: VerificationStatus
    confidence: float | None
    evidence_summary: str | None
    public_url: str | None
    first_observed_at: datetime
    last_observed_at: datetime
    observation_count: int
    confidence_explanation: ConfidenceExplanationOut
    changes: list[ObservationChangeOut] = Field(default_factory=list)

    @field_validator("first_observed_at", "last_observed_at", mode="before")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        """Normalise timestamps to UTC."""
        return _as_utc(value)

    @classmethod
    def from_model(
        cls,
        observation: FindingObservation,
        changes: list[FindingChange],
        source: Any | None = None,
    ) -> "ObservationOut":
        """Build the response model from the stored observation and its history."""
        explanation = explain(
            state=FindingState(observation.state),
            verification=VerificationStatus(observation.verification_status),
            confidence=observation.confidence,
            evidence_summary=observation.evidence_summary,
            platform=source.name if source is not None else None,
        )
        return cls(
            id=observation.id,
            source=SourceOut.model_validate(source) if source is not None else None,
            target_kind=TargetKind(observation.target_kind),
            target_value=observation.target_value,
            state=FindingState(observation.state),
            verification_status=VerificationStatus(observation.verification_status),
            confidence=observation.confidence,
            evidence_summary=observation.evidence_summary,
            public_url=observation.public_url,
            first_observed_at=observation.first_observed_at,
            last_observed_at=observation.last_observed_at,
            observation_count=observation.observation_count,
            confidence_explanation=ConfidenceExplanationOut.from_explanation(explanation),
            changes=[ObservationChangeOut.from_model(change) for change in changes],
        )


class DiffSideOut(BaseModel):
    """One run in a comparison header."""

    id: str
    label: str | None = Field(default=None, description="The label the run was created with")
    operator: str = Field(description="The name the caller gave for this run")
    status: str = Field(description="pending, running, completed, failed or cancelled")
    started_at: datetime | None = None


class DiffFindingOut(BaseModel):
    """The compared fields of one side of a row.

    Evidence text is not here: it carries durations and attempt counts, so it
    would differ on every row and mark everything changed.
    """

    state: FindingState
    verification_status: VerificationStatus
    confidence: float | None = None
    public_url: str | None = None


class DiffRowOut(BaseModel):
    """One (identifier, platform) pair across two runs."""

    kind: str
    value: str
    source_id: int
    source_name: str
    row_class: Literal["changed", "not_comparable", "only_in_a", "only_in_b", "unchanged"]
    a: DiffFindingOut | None = Field(default=None, description="The first run's answer, null when it has none")
    b: DiffFindingOut | None = Field(default=None, description="The second run's answer, null when it has none")
    fields_changed: list[str] = Field(
        default_factory=list, description="Which compared fields moved, empty unless the row changed"
    )
    reason: str | None = Field(
        default=None,
        description=(
            "For a pair only one run has: why the other run has no finding, read from stored "
            "facts (its selected sources, its planned tasks, the targets it recorded as not "
            "asked). Null for every other row."
        ),
    )


class RunDiffOut(BaseModel):
    """Two runs compared, with the header facts a reader needs to judge it."""

    a: DiffSideOut
    b: DiffSideOut
    complete: bool = Field(
        description=(
            "True only when both runs finished and neither was cancelled. A false value means "
            "a pair missing from one side is not evidence of absence."
        )
    )
    summary: dict[str, int] = Field(description="How many rows of each class")
    rows: list[DiffRowOut]


class TaskRowOut(BaseModel):
    """One (target, platform) check as the engine recorded it."""

    target: dict[str, str] = Field(description="kind and value of the identifier")
    source: str = Field(description="the platform the check was sent to")
    status: str = Field(description="pending, running, completed, failed, cancelled or interrupted")
    http_status: int | None = None
    error: str | None = None
    finding_state: str | None = None
    attempts: int = 0


class AppendixRowOut(BaseModel):
    """One source in a report's appendix, whether or not this run asked it."""

    source: str = Field(description="the platform, as the catalog names it")
    category: str = Field(default="", description="the catalog category, when known")
    state: str = Field(
        description="answered, no_answer, failed, not_asked or disabled"
    )
    reason: str = Field(description="one plain sentence saying why it is in that state")
    checks: int = Field(default=0, description="how many checks this run sent to it")
    states: list[str] = Field(
        default_factory=list,
        description="the finding states this run recorded for it, each a closed value",
    )


class AppendixOut(BaseModel):
    """The source appendix of one run."""

    items: list[AppendixRowOut]
    total: int
    summary: str = Field(description="one sentence counting the rows by state")


class TaskListOut(BaseModel):
    """Every check of one run, in the order the plan created them."""

    items: list[TaskRowOut]
    total: int


class SourceEntryOut(BaseModel):
    """One registered platform, as a page or a form needs it."""

    id: int
    name: str
    category: str
    enabled: bool = Field(description="whether the engine will contact this platform")
    kinds: list[str] = Field(
        default_factory=list, description="target kinds this platform can answer for"
    )
    tier: int = Field(
        default=2,
        description=(
            "catalog tier: 1 verified (a fixture pair confirmed by a passing self-check "
            "within the stale window), 2 admitted but unverified, 3 held"
        ),
    )


class SourceListOut(BaseModel):
    """Every registered platform, with the counts a page shows instead of a constant."""

    items: list[SourceEntryOut]
    registered: int = Field(description="how many source rows exist")
    admitted: int = Field(description="how many of them the engine will contact")
    tier_1: int = Field(
        default=0,
        description="how many entries are in the verified tier, which is what a run should check",
    )


class CatalogFixtureCheckOut(BaseModel):
    """One fixture handle as the self-check asked it, with what came back.

    The body itself is not kept: its length and digest are, so a reader can tell
    whether a platform answered the same bytes the capture recorded without the
    response text being copied into the database. A gate that says a rule no longer
    matches has to be able to say what it saw instead, or it cannot be audited.
    """

    handle: str
    expected: str = Field(description="the state the capture says this handle has")
    observed: str = Field(description="the state the live check read")
    passed: bool
    http_status: int | None = None
    error_class: str | None = None
    content_type: str | None = None
    body_bytes: int = 0
    body_digest: str = ""
    note: str = ""


class CatalogPlatformHealthOut(BaseModel):
    """One platform's line in the catalog health figure."""

    platform: str
    tier: int
    verdict: str = Field(description="verified, failed, blocked, no_fixture or unchecked")
    fixture_age_days: int | None = None
    rule_fingerprint: str = ""
    rule_dated: str = ""
    reason: str = ""
    checks: list[CatalogFixtureCheckOut] = Field(
        default_factory=list,
        description="each fixture handle this result asked, with the response facts and no body",
    )


class CatalogHealthOut(BaseModel):
    """How much of the catalog the last self-check verified, and how old it is."""

    total: int = Field(description="platforms in the catalog")
    checked: int = Field(description="platforms this self-check actually asked")
    verified: int = Field(description="platforms whose two fixtures classified as expected")
    failed: int = Field(description="platforms that answered, and read differently")
    blocked: int = Field(description="platforms that gave no usable answer")
    no_fixture: int = Field(description="platforms with no captured fixture pair")
    not_verified: int
    tier1: int = Field(description="platforms in the verified tier after this check")
    oldest_fixture_days: int | None = None
    newest_fixture_days: int | None = None
    stale_after_days: int
    checked_at: str | None = None
    sentence: str = Field(description="the one line a page or a report can state")
    source: str = Field(description="selfcheck-report when a report was read, else fixtures-only")
    platforms: list[CatalogPlatformHealthOut] = Field(default_factory=list)
