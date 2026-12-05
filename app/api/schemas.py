"""Request and response models for the HTTP API.

Input validation is deliberately strict and centralised here: a malformed
username, email or phone number is rejected with a field-level message before
any database work happens.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from app.core.config import get_settings
from app.core.identifiers import normalise_for_kind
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
    """One identifier submitted for investigation."""

    model_config = ConfigDict(extra="forbid")

    kind: TargetKind = Field(description="username, email or phone")
    value: str = Field(min_length=1, max_length=254, description="The raw identifier")

    @field_validator("value", mode="after")
    @classmethod
    def _normalise(cls, value: str, info: ValidationInfo) -> str:
        """Replace the raw value with its canonical form.

        Validation lives on the field, not the model, so the reported error
        points at ``targets[i].value`` instead of the whole target object.
        """
        kind = info.data.get("kind")
        if kind is None:  # kind itself failed validation; its error is reported
            return value
        settings = get_settings()
        return normalise_for_kind(kind.value, value, settings.default_phone_region)


class InvestigationCreate(BaseModel):
    """Payload for creating an investigation."""

    model_config = ConfigDict(extra="forbid")

    targets: list[TargetIn] = Field(min_length=1, max_length=20)
    label: str | None = Field(default=None, max_length=120)

    @field_validator("label")
    @classmethod
    def _strip_label(cls, value: str | None) -> str | None:
        """Treat a blank label as absent."""
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("targets", mode="after")
    @classmethod
    def _reject_duplicates(cls, targets: list[TargetIn]) -> list[TargetIn]:
        """The same identifier twice in one request is a mistake, not a target."""
        seen: set[tuple[str, str]] = set()
        for target in targets:
            key = (target.kind.value, target.value)
            if key in seen:
                raise ValueError(f"duplicate target: {target.kind.value} {target.value}")
            seen.add(key)
        return targets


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
