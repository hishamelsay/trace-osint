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

from app.core.states import (
    CONFIDENCE_SEMANTICS,
    FindingState,
    InvestigationStatus,
    TargetKind,
    VerificationStatus,
)
from app.db.models import Finding, Investigation


def _as_utc(value: datetime) -> datetime:
    """Return a timezone-aware UTC datetime.

    SQLite does not store the offset, so a value read back from the database is
    naive. Attaching UTC keeps API output identical before and after a round
    trip, which is what makes timestamps comparable between responses.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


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

    @field_validator("collected_at", mode="before")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        """Normalise the collection timestamp to UTC."""
        return _as_utc(value)

    @classmethod
    def from_model(cls, finding: Finding) -> "FindingOut":
        """Build the response model from a fully loaded ORM row."""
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
        )


class InvestigationOut(BaseModel):
    """An investigation without its findings."""

    id: str
    status: InvestigationStatus
    label: str | None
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
    def from_model(cls, investigation: Investigation) -> "InvestigationOut":
        """Build the response model from a fully loaded ORM row."""
        return cls(
            id=investigation.id,
            status=InvestigationStatus(investigation.status),
            label=investigation.label,
            created_at=investigation.created_at,
            updated_at=investigation.updated_at,
            targets=[TargetOut.model_validate(target) for target in investigation.targets],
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
    def from_model(cls, investigation: Investigation) -> "InvestigationDetailOut":
        """Build the response model, including findings and their sources."""
        base = InvestigationOut.from_model(investigation)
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
