"""Engine wiring for the application factory.

``create_engine`` is the only place that decides how an engine is assembled for
production. Tests build :class:`~app.engine.manager.InvestigationEngine`
directly with their own registry, request manager and bus, which is why nothing
here is read from a module global.
"""

from __future__ import annotations

from typing import Any

from app.db.session import Database
from app.engine.manager import InvestigationEngine
from app.engine.models import SourceRegistry


def create_engine(
    *, settings: Any, database: Database, registry: SourceRegistry | None = None
) -> InvestigationEngine:
    """Build the production engine for one application instance.

    The request manager is created lazily on the first run, because the approved
    host list comes from the stored sources and reading it needs the database.
    """
    return InvestigationEngine(settings=settings, database=database, registry=registry)
