"""Storage for the audit log: append, read, and the one permitted redaction.

There is no update method and no delete method here, on purpose. The only
mutation this repository offers is :meth:`AuditRepository.redact_for_investigation`,
which clears the content of entries belonging to a deleted investigation and
leaves the tombstone. The model itself refuses anything else (see the guards in
:mod:`app.db.models`), so a future caller cannot widen this quietly.
"""

from __future__ import annotations

from typing import Any, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.db.models import (
    AUDIT_REDACTION_REASONS,
    AUDIT_TOMBSTONE_SUMMARY,
    AuditEntry,
    Investigation,
)

#: The action recorded for the entry that documents a deletion. That entry is
#: never redacted: it is what the database guard looks for before it permits a
#: tombstone, and its counts are the last record of what the deletion removed.
DELETION_ACTION = "investigation.deleted"

#: The sentence a redacted entry keeps. Defined beside the model, because the
#: database trigger compares against the same string.
TOMBSTONE_SUMMARY = AUDIT_TOMBSTONE_SUMMARY

#: Why an entry may be redacted. A closed list, so the reason is always a fact
#: about the system rather than free text.
REDACTION_REASONS: tuple[str, ...] = AUDIT_REDACTION_REASONS


class AuditRepository:
    """Append and read audit entries."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append(
        self,
        *,
        action: str,
        summary: str,
        investigation_id: str | None = None,
        subject: str | None = None,
        detail: dict[str, Any] | None = None,
        actor: str,
    ) -> AuditEntry:
        """Append one entry. The only way a row enters this table."""
        if not summary.strip():
            raise ValueError("an audit entry requires a plain-language summary")
        entry = AuditEntry(
            investigation_id=investigation_id,
            action=action,
            actor=actor,
            subject=subject,
            summary=summary,
            detail=detail,
        )
        self._session.add(entry)
        await self._session.flush()
        return entry

    async def list_for_investigation(
        self, investigation_id: str, *, limit: int = 200, offset: int = 0
    ) -> Sequence[AuditEntry]:
        """Entries of one investigation, oldest first."""
        result = await self._session.scalars(
            select(AuditEntry)
            .where(AuditEntry.investigation_id == investigation_id)
            .order_by(AuditEntry.id)
            .limit(limit)
            .offset(offset)
        )
        return result.all()

    async def latest_for_action(self, investigation_id: str, action: str) -> AuditEntry | None:
        """The newest entry of one action for one investigation, or None.

        Used to read back what a run recorded about itself - the plan it started
        with - without making that entry a second source of truth: the entry is
        the record, this only finds it again.
        """
        result = await self._session.scalars(
            select(AuditEntry)
            .where(
                AuditEntry.investigation_id == investigation_id,
                AuditEntry.action == action,
            )
            .order_by(AuditEntry.id.desc())
            .limit(1)
        )
        return result.first()

    async def run_started_plans(self) -> list[dict[str, Any]]:
        """The plan each stored run wrote when it started, for the aggregate page.

        A redacted entry keeps no detail, so a deleted investigation contributes
        nothing here, which is the same rule the rest of the log follows.
        """
        rows = await self._session.execute(
            select(AuditEntry.detail).where(AuditEntry.action == "investigation.run_started")
        )
        return [dict(detail) for (detail,) in rows.all() if detail]

    async def list_recent(self, *, limit: int = 100, offset: int = 0) -> Sequence[AuditEntry]:
        """The newest entries across every investigation, newest first."""
        result = await self._session.scalars(
            select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit).offset(offset)
        )
        return result.all()

    async def count(self, *, investigation_id: str | None = None) -> int:
        """Number of entries, optionally for one investigation."""
        statement = select(func.count()).select_from(AuditEntry)
        if investigation_id is not None:
            statement = statement.where(AuditEntry.investigation_id == investigation_id)
        return int(await self._session.scalar(statement) or 0)

    async def count_redactable(self, investigation_id: str) -> int:
        """Entries of one investigation that still carry content."""
        statement = (
            select(func.count())
            .select_from(AuditEntry)
            .where(
                AuditEntry.investigation_id == investigation_id,
                AuditEntry.redacted_at.is_(None),
                AuditEntry.action != DELETION_ACTION,
            )
        )
        return int(await self._session.scalar(statement) or 0)

    async def redact_for_investigation(
        self, investigation_id: str, *, reason: str = "investigation_deleted"
    ) -> int:
        """Clear the content of every entry of one investigation.

        Keeps the row, its action, its actor, its timestamps and the
        investigation id, so a reviewer can still see that the actions happened,
        when, and who asked for them. Returns the number of entries redacted.

        The actor survives on purpose, and so does the deletion entry. A deletion
        has to be attributable: an entry that says content was removed and cannot
        say who removed it is the one entry in the log a reader must be able to
        trust. The operator is the researcher who asked for the investigation, not
        a subject of it, so keeping the name is not a disclosure about anyone the
        investigation was about. What must not survive is the target and the
        evidence, and those are what redaction clears.
        """
        if reason not in REDACTION_REASONS:
            raise ValueError(f"unknown redaction reason: {reason}")
        # Redaction is the deletion path's step, not a general-purpose edit: an
        # investigation that still exists must never lose its log's content.
        still_there = await self._session.scalar(
            select(func.count()).select_from(Investigation).where(Investigation.id == investigation_id)
        )
        if int(still_there or 0):
            raise ValueError(
                f"investigation {investigation_id} has not been deleted; its audit entries "
                "cannot be redacted while it exists"
            )
        # The database guard refuses a tombstone for an investigation the log does
        # not record as deleted, which is what stops a raw UPDATE from tombstoning a
        # row that never belonged to one. Check it here too, so the caller gets a
        # sentence instead of an IntegrityError.
        recorded = await self._session.scalar(
            select(func.count())
            .select_from(AuditEntry)
            .where(
                AuditEntry.investigation_id == investigation_id,
                AuditEntry.action == DELETION_ACTION,
            )
        )
        if not int(recorded or 0):
            raise ValueError(
                f"the log does not record investigation {investigation_id} as deleted; "
                "record the deletion first, then redact its entries"
            )
        entries = await self.list_for_investigation(investigation_id, limit=10_000)
        redacted = 0
        now = utcnow()
        for entry in entries:
            if entry.redacted_at is not None:
                continue
            if entry.action == DELETION_ACTION:
                # The deletion entry is the record the guard needs, and its counts
                # are the only remaining account of what was deleted. It is the one
                # entry of the investigation that stays readable.
                continue
            entry._redaction_authorised = True  # type: ignore[attr-defined]
            entry.subject = None
            entry.detail = None
            entry.summary = TOMBSTONE_SUMMARY
            entry.redacted_at = now
            entry.redacted_reason = reason
            redacted += 1
        await self._session.flush()
        return redacted
