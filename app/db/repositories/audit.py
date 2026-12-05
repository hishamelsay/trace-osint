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
from app.db.models import AuditEntry

#: The sentence a redacted entry keeps. It says what happened without saying
#: what the entry used to contain.
TOMBSTONE_SUMMARY = (
    "This entry described an investigation that has since been deleted. Its content was "
    "removed with that investigation; what remains is the record that this action took place."
)

#: Why an entry may be redacted. A closed list, so the reason is always a fact
#: about the system rather than free text.
REDACTION_REASONS: tuple[str, ...] = ("investigation_deleted",)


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
