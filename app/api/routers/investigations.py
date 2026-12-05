"""Investigation endpoints.

Phase 1 scope: create, list and read investigations, all backed by the
database. No source is contacted here and no finding is fabricated; the
scanners arrive in Phase 3, and until then a new investigation is stored in
state ``pending`` with an empty findings list.
"""

from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.api.deps import InvestigationRepoDep, SettingsDep
from app.api.schemas import (
    InvestigationCreate,
    InvestigationDetailOut,
    InvestigationListOut,
    InvestigationOut,
)
from app.core.errors import BadRequestError, NotFoundError
from app.core.logging import get_logger
from app.db.repositories import TargetSpec

logger = get_logger(__name__)

router = APIRouter(prefix="/investigations", tags=["investigations"])


@router.post(
    "",
    response_model=InvestigationDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create an investigation",
    description=(
        "Validates each target (username, email or phone), normalises it, and persists "
        "the investigation with its targets. Returns the stored record including its id."
    ),
)
async def create_investigation(
    payload: InvestigationCreate,
    repository: InvestigationRepoDep,
    settings: SettingsDep,
) -> InvestigationDetailOut:
    """Persist a new investigation."""
    if len(payload.targets) > settings.max_targets_per_investigation:
        raise BadRequestError(
            f"at most {settings.max_targets_per_investigation} targets are allowed per investigation",
            details={"max_targets": settings.max_targets_per_investigation},
        )
    specs = [TargetSpec(kind=target.kind, value=target.value) for target in payload.targets]
    investigation = await repository.create(specs, label=payload.label)
    logger.info(
        "investigation created",
        extra={"investigation_id": investigation.id, "targets": len(specs)},
    )
    return InvestigationDetailOut.from_model(investigation)


@router.get(
    "",
    response_model=InvestigationListOut,
    summary="List investigations",
    description="Newest first, with targets and findings loaded, plus the total count.",
)
async def list_investigations(
    repository: InvestigationRepoDep,
    limit: int = Query(default=50, ge=1, le=200, description="Page size"),
    offset: int = Query(default=0, ge=0, description="Rows to skip"),
) -> InvestigationListOut:
    """Return a page of stored investigations."""
    investigations = await repository.list(limit=limit, offset=offset)
    total = await repository.count()
    return InvestigationListOut(
        items=[InvestigationOut.from_model(item) for item in investigations],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{investigation_id}",
    response_model=InvestigationDetailOut,
    summary="Get one investigation",
    description="Returns the investigation with its targets and every recorded finding.",
    responses={404: {"description": "No investigation with that id"}},
)
async def get_investigation(
    investigation_id: str,
    repository: InvestigationRepoDep,
) -> InvestigationDetailOut:
    """Return one investigation by id."""
    investigation = await repository.get(investigation_id)
    if investigation is None:
        raise NotFoundError("investigation", investigation_id)
    return InvestigationDetailOut.from_model(investigation)
