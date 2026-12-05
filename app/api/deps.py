"""FastAPI dependencies.

A dependency is the only way a router obtains a database session, a repository
or the settings object, which keeps request handling testable: tests override
these functions instead of patching module globals.
"""

from __future__ import annotations

from typing import Annotated, AsyncIterator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.repositories import FindingRepository, InvestigationRepository, SourceRepository
from app.db.session import Database


def get_db(request: Request) -> Database:
    """Return the process-wide database handle from application state."""
    return request.app.state.db


async def get_session(db: Annotated[Database, Depends(get_db)]) -> AsyncIterator[AsyncSession]:
    """Yield a session inside a transaction, committing on success."""
    async with db.transaction() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_investigation_repository(session: SessionDep) -> InvestigationRepository:
    """Repository for investigations."""
    return InvestigationRepository(session)


def get_finding_repository(session: SessionDep) -> FindingRepository:
    """Repository for findings."""
    return FindingRepository(session)


def get_source_repository(session: SessionDep) -> SourceRepository:
    """Repository for sources."""
    return SourceRepository(session)


InvestigationRepoDep = Annotated[InvestigationRepository, Depends(get_investigation_repository)]
FindingRepoDep = Annotated[FindingRepository, Depends(get_finding_repository)]
SourceRepoDep = Annotated[SourceRepository, Depends(get_source_repository)]
