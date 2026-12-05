"""ORM models for investigations, their targets, findings and sources.

Relationships are declared with ``lazy="raise"`` on purpose. In an async
session a lazily loaded attribute raises ``MissingGreenlet`` at an arbitrary
later point; declaring ``raise`` turns that into an immediate, explicit error
and forces every query path to state the loading strategy it needs. All read
paths in :mod:`app.db.repositories` eager-load what they return.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.states import (
    FindingState,
    InvestigationStatus,
    TargetKind,
    VerificationStatus,
)
from app.db.base import Base, TimestampMixin, utcnow


def new_investigation_id() -> str:
    """Return a URL-safe identifier for a new investigation."""
    return uuid.uuid4().hex


class Investigation(Base, TimestampMixin):
    """One investigation run over one or more targets."""

    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_investigation_id)
    label: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), default=InvestigationStatus.PENDING.value, nullable=False, index=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: The sources this investigation asked for, by name. NULL means "every
    #: source the engine can contact", which is how a run behaved before the
    #: selection existed, so an old row keeps its original meaning.
    selected_sources: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)

    targets: Mapped[list["Target"]] = relationship(
        back_populates="investigation",
        cascade="all, delete-orphan",
        lazy="raise",
        order_by="Target.id",
    )
    findings: Mapped[list["Finding"]] = relationship(
        back_populates="investigation",
        cascade="all, delete-orphan",
        lazy="raise",
        order_by="Finding.id",
    )

    @property
    def is_terminal(self) -> bool:
        """Whether the investigation has reached a final state."""
        return self.status in {
            InvestigationStatus.COMPLETED.value,
            InvestigationStatus.FAILED.value,
            InvestigationStatus.CANCELLED.value,
        }

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Investigation(id={self.id!r}, status={self.status!r})"


class Target(Base, TimestampMixin):
    """A single identifier submitted for investigation."""

    __tablename__ = "targets"
    __table_args__ = (
        UniqueConstraint("investigation_id", "kind", "value", name="uq_targets_investigation_kind_value"),
        Index("ix_targets_value_kind", "value", "kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[str] = mapped_column(String(254), nullable=False)

    investigation: Mapped[Investigation] = relationship(back_populates="targets", lazy="raise")
    findings: Mapped[list["Finding"]] = relationship(
        back_populates="target", cascade="all, delete-orphan", lazy="raise", order_by="Finding.id"
    )

    @property
    def target_kind(self) -> TargetKind:
        """Typed view of the stored kind string."""
        return TargetKind(self.kind)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Target(id={self.id!r}, kind={self.kind!r}, value={self.value!r})"


class Source(Base, TimestampMixin):
    """A public source that can be checked for a target."""

    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    base_url: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    findings: Mapped[list["Finding"]] = relationship(
        back_populates="source", lazy="raise", order_by="Finding.id"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Source(name={self.name!r}, enabled={self.enabled!r})"


class Finding(Base, TimestampMixin):
    """One checked target against one source, with its evidence.

    A row records what was observed, never an inference about identity. The
    pair (target, source) is unique so that repeated runs cannot duplicate a
    finding.
    """

    __tablename__ = "findings"
    __table_args__ = (
        UniqueConstraint("target_id", "source_id", name="uq_findings_target_source"),
        Index("ix_findings_investigation_state", "investigation_id", "state"),
        # The repository rejects an out-of-range score first; this constraint is
        # the same rule at the storage layer, so no future writer - a script, a
        # migration, a second service - can store 1.4 by accident.
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)",
            name="confidence_range",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_id: Mapped[int] = mapped_column(
        ForeignKey("targets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), nullable=False, index=True)

    state: Mapped[str] = mapped_column(
        String(16), nullable=False, default=FindingState.UNKNOWN.value, index=True
    )
    verification_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=VerificationStatus.INCONCLUSIVE.value
    )
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    evidence_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    public_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    investigation: Mapped[Investigation] = relationship(back_populates="findings", lazy="raise")
    target: Mapped[Target] = relationship(back_populates="findings", lazy="raise")
    source: Mapped[Source] = relationship(back_populates="findings", lazy="raise")

    @property
    def finding_state(self) -> FindingState:
        """Typed view of the stored state string."""
        return FindingState(self.state)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Finding(id={self.id!r}, state={self.state!r})"


class EngineTask(Base, TimestampMixin):
    """Durable state of one (target, source) unit of engine work.

    The engine keeps its live counters in memory, but every task it starts and
    every task it finishes is written here, so progress survives a restart and a
    later reader can tell what was actually attempted. The unique constraint is
    what prevents duplicate execution of the same pair inside one investigation.
    """

    __tablename__ = "engine_tasks"
    __table_args__ = (
        UniqueConstraint(
            "investigation_id",
            "target_id",
            "source_id",
            name="uq_engine_tasks_investigation_target_source",
        ),
        Index("ix_engine_tasks_investigation_status", "investigation_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_id: Mapped[int] = mapped_column(
        ForeignKey("targets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    finding_state: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"EngineTask(id={self.id!r}, status={self.status!r})"
