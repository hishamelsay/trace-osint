"""Reading and writing the catalog self-check result.

One row is the current result and older rows are kept, so a failed attempt leaves
the previous answer in place: the page can then state how old it is instead of
dropping to "checked 0", which would be a lie about a tool that is working.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.selfcheck import SelfCheckReport
from app.db.models import CatalogRefreshAttempt, SelfCheckResult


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


class CatalogRefreshRepository:
    """When the self-check was last re-run because the stored result stopped covering.

    The attempt is recorded before the run, not after it: an attempt that fails is
    still an attempt, and the point of the record is to keep a platform that cannot
    be reached from starting a run on every request.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def last_attempt(self) -> datetime | None:
        """When a coverage-triggered refresh last started, or None if it never has."""
        attempted_at = await self._session.scalars(
            select(CatalogRefreshAttempt.attempted_at)
            .order_by(CatalogRefreshAttempt.attempted_at.desc(), CatalogRefreshAttempt.id.desc())
            .limit(1)
        )
        return attempted_at.first()

    async def record(self, *, trigger: str = "coverage", at: datetime | None = None) -> None:
        """Record an attempt that is about to start."""
        self._session.add(
            CatalogRefreshAttempt(attempted_at=at or datetime.now(timezone.utc), trigger=trigger)
        )
        await self._session.flush()
