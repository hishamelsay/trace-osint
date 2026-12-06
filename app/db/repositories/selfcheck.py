"""Reading and writing the catalog self-check result.

One row is the current result and older rows are kept, so a failed attempt leaves
the previous answer in place: the page can then state how old it is instead of
dropping to "checked 0", which would be a lie about a tool that is working.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.selfcheck import SelfCheckReport
from app.db.models import SelfCheckResult


class SelfCheckRepository:
    """The stored self-check results, newest first."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def latest(self) -> SelfCheckResult | None:
        """The newest stored result, or None when the catalog has never been checked."""
        result = await self._session.scalars(
            select(SelfCheckResult)
            .order_by(SelfCheckResult.checked_at.desc(), SelfCheckResult.id.desc())
            .limit(1)
        )
        return result.first()

    async def store(self, report: SelfCheckReport, *, tier: int = 1) -> SelfCheckResult:
        """Store one run's report and return the row."""
        health = report.health()
        payload: dict[str, Any] = report.to_dict()
        row = SelfCheckResult(
            checked_at=report.checked_at,
            tier=tier,
            total=health.total,
            checked=health.checked,
            verified=health.verified,
            failed=health.failed,
            blocked=health.blocked,
            no_fixture=health.no_fixture,
            green=bool(report.green),
            payload=payload,
        )
        self._session.add(row)
        await self._session.flush()
        return row
