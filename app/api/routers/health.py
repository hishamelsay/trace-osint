"""Health and readiness endpoint."""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.api.deps import SettingsDep, get_db
from app.api.schemas import DatabaseHealth, HealthOut
from app.core.errors import error_payload
from app.db.session import Database

router = APIRouter(tags=["health"])

DbDep = Annotated[Database, Depends(get_db)]


@router.get(
    "/health",
    response_model=HealthOut,
    summary="Liveness and readiness",
    description=(
        "Reports process status, the running version and whether the database answers a "
        "trivial query. The database check is a real round-trip, not a constant."
    ),
)
async def health(request: Request, db: DbDep, settings: SettingsDep):  # type: ignore[no-untyped-def]
    """Return application health, including a real database probe."""
    database_ok = await db.ping()
    started_at = getattr(request.app.state, "started_at", None)
    uptime = round(time.monotonic() - started_at, 3) if started_at is not None else 0.0

    if not database_ok:
        return JSONResponse(
            status_code=503,
            content=error_payload(
                "database_unavailable",
                "The database did not answer a readiness probe.",
                {"dialect": db.dialect},
            ),
        )

    return HealthOut(
        status="ok",
        app=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        uptime_seconds=uptime,
        database=DatabaseHealth(status="ok", dialect=db.dialect),
    )
