"""Audit log endpoints.

The log is read here, never written: entries are created by the actions they
describe, in the same transaction, so a reader cannot see an action without its
record. Reading it needs no knowledge of the code - every entry carries a
sentence and a plain description of its action.
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.api.deps import AuditRepoDep
from app.api.schemas import AuditEntryOut, AuditListOut
from app.audit import ACTION_DESCRIPTIONS, AUDIT_ACTIONS

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get(
    "",
    response_model=AuditListOut,
    summary="Read the audit log",
    description=(
        "The newest entries across every investigation, newest first. Each entry says what was "
        "asked, which platform was checked, what came back and what was stored. Entries are "
        "append-only; a deleted investigation leaves a tombstone rather than a hole."
    ),
)
async def list_audit(
    audit: AuditRepoDep,
    limit: int = Query(default=100, ge=1, le=1000, description="Page size"),
    offset: int = Query(default=0, ge=0, description="Rows to skip"),
) -> AuditListOut:
    """Return the newest audit entries."""
    entries = await audit.list_recent(limit=limit, offset=offset)
    total = await audit.count()
    return AuditListOut(
        items=[AuditEntryOut.from_model(entry) for entry in entries],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/actions",
    summary="List the actions the audit log can record",
    description=(
        "The closed vocabulary of audit actions with a plain-language description of each, so a "
        "reviewer can read the log without reading the code that writes it."
    ),
)
async def list_audit_actions() -> list[dict[str, str]]:
    """Return every action name with its description."""
    return [
        {"action": action, "description": ACTION_DESCRIPTIONS.get(action, "")}
        for action in AUDIT_ACTIONS
    ]
