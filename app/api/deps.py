"""FastAPI dependencies.

A dependency is the only way a router obtains a database session, a repository
or the settings object, which keeps request handling testable: tests override
these functions instead of patching module globals.
"""

from __future__ import annotations

from typing import Annotated, AsyncIterator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.repositories import (
    AuditRepository,
    FindingRepository,
    InvestigationRepository,
    ObservationRepository,
    SourceRepository,
)
from app.db.repositories.engine_tasks import EngineTaskRepository
from app.db.session import Database
from app.engine.manager import InvestigationEngine


def get_db(request: Request) -> Database:
    """Return the process-wide database handle from application state."""
    return request.app.state.db


def get_app_settings(request: Request) -> Settings:
    """Settings belonging to the application instance serving this request.

    Reading from ``app.state`` instead of the process-wide cache is what keeps
    two applications in one process independent: each carries the settings it
    was built with.
    """
    return request.app.state.settings


async def get_session(db: Annotated[Database, Depends(get_db)]) -> AsyncIterator[AsyncSession]:
    """Yield a session inside a transaction, committing on success.

    ``scope="function"`` makes the teardown - and with it the commit - run
    before the response is sent. Without it a commit failure would happen after
    the client already had its 201, which would be a lie about what was stored.
    """
    async with db.transaction() as session:
        yield session


def get_engine(request: Request) -> InvestigationEngine:
    """The investigation engine belonging to this application instance."""
    return request.app.state.engine


SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
EngineDep = Annotated[InvestigationEngine, Depends(get_engine)]
SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def get_investigation_repository(session: SessionDep) -> InvestigationRepository:
    """Repository for investigations."""
    return InvestigationRepository(session)


def get_finding_repository(session: SessionDep) -> FindingRepository:
    """Repository for findings."""
    return FindingRepository(session)


def get_source_repository(session: SessionDep) -> SourceRepository:
    """Repository for sources."""
    return SourceRepository(session)


def get_audit_repository(session: SessionDep) -> AuditRepository:
    """Repository for the append-only audit log."""
    return AuditRepository(session)


def get_engine_task_repository(session: SessionDep) -> EngineTaskRepository:
    """Engine task rows for one investigation."""
    return EngineTaskRepository(session)


def get_observation_repository(session: SessionDep) -> ObservationRepository:
    """Repository for canonical observations and their change history."""
    return ObservationRepository(session)


InvestigationRepoDep = Annotated[InvestigationRepository, Depends(get_investigation_repository)]
FindingRepoDep = Annotated[FindingRepository, Depends(get_finding_repository)]
SourceRepoDep = Annotated[SourceRepository, Depends(get_source_repository)]
AuditRepoDep = Annotated[AuditRepository, Depends(get_audit_repository)]
ObservationRepoDep = Annotated[ObservationRepository, Depends(get_observation_repository)]
EngineTaskRepoDep = Annotated[EngineTaskRepository, Depends(get_engine_task_repository)]
