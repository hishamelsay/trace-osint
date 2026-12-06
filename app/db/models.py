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
from sqlalchemy import event, inspect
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


#: The actor recorded when a request names nobody. It is a fact about the record,
#: not a stand-in name: an audit row that says "unattributed" is telling the truth
#: about what the system knows, which is better than inventing a person.
UNATTRIBUTED_OPERATOR: Final[str] = "unattributed"


class Investigation(Base, TimestampMixin):
    """One investigation run over one or more targets."""

    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_investigation_id)
    label: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    #: Who asked for this investigation. Self-declared, because there is no
    #: authentication yet: it records the name the caller gave, and
    #: ``UNATTRIBUTED_OPERATOR`` when they gave none. Every audit entry written for
    #: the investigation carries it as its actor, so the log answers who as well as
    #: what and when. The width matches ``audit_log.actor``: a name this column
    #: accepts must be a name the log can hold, or an accepted request could not be
    #: recorded.
    operator: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=UNATTRIBUTED_OPERATOR,
        server_default=UNATTRIBUTED_OPERATOR,
    )
    status: Mapped[str] = mapped_column(
        String(16), default=InvestigationStatus.PENDING.value, nullable=False, index=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: Whether the operator declared a basis for the check, and when. NULL means the
    #: basis was not recorded, which is what every row from before the gate is; it
    #: never means "declined". The declaration is not a verification: the system
    #: cannot check it and no entry may say it did.
    consent_declared: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    consent_declared_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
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
    #: The canonical observation this finding reported. Several investigations
    #: share one row, which is what keeps two runs from storing two different
    #: answers for the same handle.
    observation_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("finding_observations.id", ondelete="SET NULL"), nullable=True, index=True
    )

    investigation: Mapped[Investigation] = relationship(back_populates="findings", lazy="raise")
    target: Mapped[Target] = relationship(back_populates="findings", lazy="raise")
    source: Mapped[Source] = relationship(back_populates="findings", lazy="raise")
    observation: Mapped[Optional["FindingObservation"]] = relationship(lazy="raise")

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


class FindingObservation(Base, TimestampMixin):
    """The canonical record of one (source, target) check, shared across runs.

    Findings are per investigation: each run keeps its own row so it can be read,
    exported and deleted on its own. What must not diverge is the *observation*
    - what a given source said about a given identifier - so it lives here, keyed
    by the source and the identifier rather than by the run. Two investigations
    that probe the same handle therefore point at one row, and a re-probe that
    comes back different is written to :class:`FindingChange` with both sides
    instead of silently replacing the earlier answer.
    """

    __tablename__ = "finding_observations"
    __table_args__ = (
        UniqueConstraint(
            "source_id",
            "target_kind",
            "target_value",
            name="uq_finding_observations_source_target",
        ),
        Index("ix_finding_observations_target", "target_value", "target_kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    target_value: Mapped[str] = mapped_column(String(254), nullable=False)

    state: Mapped[str] = mapped_column(String(16), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    evidence_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    public_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    first_observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    last_observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    observation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    #: The investigation that last wrote this canonical answer. Not a foreign
    #: key: the observation outlives the run, and a deletion clears it rather
    #: than cascading. It exists so a deletion can find the rows that carry the
    #: deleted run's values without guessing.
    last_investigation_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

    changes: Mapped[list["FindingChange"]] = relationship(
        back_populates="observation",
        cascade="all, delete-orphan",
        lazy="raise",
        order_by="FindingChange.id",
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"FindingObservation(id={self.id!r}, state={self.state!r})"


class FindingChange(Base, TimestampMixin):
    """One recorded difference between two observations of the same pair.

    A change row keeps both sides: what the earlier observation said and what the
    later one said, with the investigation that saw the later one. Nothing is
    overwritten, so a reader can tell "the account disappeared between Tuesday and
    Friday" from "the collector answered differently this time".
    """

    __tablename__ = "finding_changes"
    __table_args__ = (Index("ix_finding_changes_observation", "observation_id", "detected_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    observation_id: Mapped[int] = mapped_column(
        ForeignKey("finding_observations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: The run that observed the newer answer. Kept as a plain string so the
    #: history of a shared observation outlives the deletion of any one run.
    investigation_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

    previous_state: Mapped[str] = mapped_column(String(16), nullable=False)
    previous_verification_status: Mapped[str] = mapped_column(String(16), nullable=False)
    previous_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    previous_evidence_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    previous_public_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    previous_observed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: The investigation that recorded the earlier answer. Cleared values on a
    #: deleted run are found through it; it is not a foreign key for the same
    #: reason ``last_investigation_id`` is not.
    previous_investigation_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    #: Set when a deletion removed the earlier answer from this row. The row
    #: stays, because the newer answer belongs to an investigation that still
    #: exists; what the deleted run saw is gone.
    previous_redacted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    new_state: Mapped[str] = mapped_column(String(16), nullable=False)
    new_verification_status: Mapped[str] = mapped_column(String(16), nullable=False)
    new_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    new_evidence_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    new_public_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    observation: Mapped[FindingObservation] = relationship(back_populates="changes", lazy="raise")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"FindingChange(id={self.id!r}, {self.previous_state!r}->{self.new_state!r})"


#: The one sentence a redacted entry keeps. It says what happened without
#: saying what the entry used to contain. The database trigger in migration
#: 0006 compares against this exact string, so a tombstone can only ever say
#: this.
AUDIT_TOMBSTONE_SUMMARY = (
    "This entry described an investigation that has since been deleted. Its content was "
    "removed with that investigation; what remains is the record that this action took place."
)

class InvestigationDeletion(Base):
    """The database's own record that an investigation was deleted.

    Written by an ``AFTER DELETE`` trigger on ``investigations``, never by application
    code. A tombstone in the audit log and an ``investigation.deleted`` entry both
    require one, so the guard can tell "this investigation was deleted" from "this id
    was typed into a row", which a plain insert cannot.
    """

    __tablename__ = "investigation_deletions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    deleted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


#: Why an entry may be redacted. A closed list, so the reason is always a fact
#: about the system rather than free text.
AUDIT_REDACTION_REASONS = ("investigation_deleted",)


class AuditEntry(Base, TimestampMixin):
    """One investigative action, in plain language, append-only.

    The log answers a question the findings cannot: what did this system do, on
    whose behalf, against which platform, and what did it store. It is written to
    be read without the code, so every entry carries a sentence a reviewer can
    follow, and the structured ``detail`` beside it for anyone who wants the
    fields.

    Two rules are enforced in this module rather than left to callers:

    * an entry is never updated or deleted - the ORM guards below raise on both,
      with one exception, the redaction that deletion performs;
    * a redacted entry keeps its identity (when, which action, which
      investigation) and loses its content, so a deleted investigation leaves a
      tombstone rather than a hole.
    """

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_investigation_created", "investigation_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    #: Deliberately not a foreign key: the log outlives the row it describes.
    investigation_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    #: Who acted. No default: an entry that does not say who acted must not be
    #: writable, because a default would answer the question with an invention.
    #: ``AuditRepository.append`` requires it, and since revision 0008 the column
    #: has no server default either.
    actor: Mapped[str] = mapped_column(String(32), nullable=False)
    #: What was asked, in the same plain words the summary uses.
    subject: Mapped[Optional[str]] = mapped_column(String(254), nullable=True)
    #: The sentence a reviewer reads. Redacted on deletion.
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    #: Structured facts: platform, status, state, stored ids. Redacted on deletion.
    detail: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    redacted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    redacted_reason: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    @property
    def is_tombstone(self) -> bool:
        """Whether this entry's content was removed by a deletion."""
        return self.redacted_at is not None

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"AuditEntry(id={self.id!r}, action={self.action!r})"


#: The columns a redaction may touch. Everything else on the row is immutable.
_REDACTABLE_AUDIT_COLUMNS = frozenset({"subject", "summary", "detail", "redacted_at", "redacted_reason"})


@event.listens_for(AuditEntry, "before_update")
def _audit_entry_is_append_only(_mapper, _connection, target: AuditEntry) -> None:
    """Refuse any update to an audit entry except the redaction of its content.

    A redaction must say why and when, and may only clear content; anything else
    - rewriting a sentence, changing an action or a timestamp - is refused here,
    before it reaches the database.
    """
    state = inspect(target)
    changed = {attribute.key for attribute in state.attrs if attribute.history.has_changes()}
    if not changed:
        return
    if not getattr(target, "_redaction_authorised", False):
        raise ValueError(
            "audit entries are append-only: the only permitted update is the redaction "
            "performed when an investigation is deleted"
        )
    unauthorised = changed - _REDACTABLE_AUDIT_COLUMNS
    if unauthorised:
        raise ValueError(
            "a redaction may only clear content and record itself; it cannot change "
            f"{sorted(unauthorised)}"
        )
    if target.redacted_at is None or not target.redacted_reason:
        raise ValueError("a redaction must record when it happened and why")
    if target.redacted_reason not in AUDIT_REDACTION_REASONS:
        raise ValueError(
            f"a redaction must give a documented reason, not {target.redacted_reason!r}"
        )
    if target.summary != AUDIT_TOMBSTONE_SUMMARY:
        raise ValueError(
            "a redaction may only write the fixed tombstone sentence; it cannot say anything else"
        )
    if target.subject is not None or target.detail is not None:
        raise ValueError(
            "a redaction may only clear content: the subject and the detail must be empty"
        )


@event.listens_for(AuditEntry, "before_delete")
def _audit_entry_cannot_be_deleted(_mapper, _connection, target: AuditEntry) -> None:
    """Refuse deletion of an audit entry: the log has no delete path."""
    raise ValueError("audit entries cannot be deleted; a deleted investigation leaves a tombstone")


class SelfCheckResult(Base):
    """The catalog self-check as it last ran, stored where the service can read it.

    A file on the local filesystem is not a place a deployed service can keep a
    fact: with no shell and no persistent disk, the report is never written and the
    page says the catalog was never checked. This row is that fact in the database.
    Rows are kept rather than replaced, so after a failed attempt the previous
    result is still there and the page can state its age instead of dropping to
    zero: a stale-but-real number is honest, a zero is a lie about a tool that is
    working.
    """

    __tablename__ = "selfcheck_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    #: When the self-check ran, as the report records it (ISO 8601, UTC).
    checked_at: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    tier: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    checked: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    verified: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    blocked: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    no_fixture: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    green: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    #: The whole report, so a reader can see each platform's verdict and reason.
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class CatalogRefreshAttempt(Base):
    """One attempt to re-run the self-check because the stored row stopped covering the catalog.

    The guard against a refresh storm lives here, in the database, rather than in the
    process: a process is what gets restarted, and a guard held in memory reads "never
    attempted" after every deploy, which is exactly the moment a burst of requests
    would start a run each. The row is written before the run begins, so a platform
    that cannot be reached cannot turn every request into a fresh attempt either.
    """

    __tablename__ = "catalog_refresh_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    #: When the attempt started, in UTC.
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    #: Why a run was started: "coverage" when the stored row no longer covers the catalog.
    trigger: Mapped[str] = mapped_column(String(40), nullable=False, default="coverage")
