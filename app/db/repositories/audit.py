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
        actor: str = "system",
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

    async def redact_for_investigation(
        self, investigation_id: str, *, reason: str = "investigation_deleted"
    ) -> int:
        """Clear the content of every entry of one investigation.

        Keeps the row, its action, its actor, its timestamps and the
        investigation id, so a reviewer can still see that the actions happened
        and when. Returns the number of entries redacted.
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
        entries = await self.list_for_investigation(investigation_id, limit=10_000)
        redacted = 0
        now = utcnow()
        for entry in entries:
            if entry.redacted_at is not None:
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
