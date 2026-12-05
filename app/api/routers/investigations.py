"""Investigation endpoints.

Phase 1 provides create, list and read. Phase 2 adds the run controls: start,
cancel, read progress, and follow the run as a Server-Sent Events stream. A run
is never started implicitly - creating an investigation stores it as ``pending``
and nothing is contacted until ``POST /run`` is called.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Query, status
from fastapi.responses import StreamingResponse

from app.api.deps import EngineDep, InvestigationRepoDep, SettingsDep, SourceRepoDep
from app.api.schemas import (
    InvestigationCreate,
    InvestigationDetailOut,
    InvestigationListOut,
    InvestigationOut,
    ProgressOut,
)
from app.api.validation import normalise_source_selection, normalise_targets
from app.core.errors import BadRequestError, ConflictError, NotFoundError, RateLimitedError
from app.core.logging import get_logger
from app.engine.exceptions import (
    EngineShutdown,
    InvestigationAlreadyRunning,
    InvestigationNotFound,
    SubscriberLimitReached,
)

logger = get_logger(__name__)

router = APIRouter(prefix="/investigations", tags=["investigations"])


@router.post(
    "",
    response_model=InvestigationDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create an investigation",
    description=(
        "Validates each target (username, email or phone), normalises it, and persists "
        "the investigation with its targets. An optional 'sources' list limits the run to "
        "those registered sources; omitting it checks every registered source. Returns the "
        "stored record including its id."
    ),
)
async def create_investigation(
    payload: InvestigationCreate,
    repository: InvestigationRepoDep,
    sources: SourceRepoDep,
    settings: SettingsDep,
) -> InvestigationDetailOut:
    """Persist a new investigation."""
    if len(payload.targets) > settings.max_targets_per_investigation:
        raise BadRequestError(
            f"at most {settings.max_targets_per_investigation} targets are allowed per investigation",
            details={"max_targets": settings.max_targets_per_investigation},
        )
    specs = normalise_targets(payload.targets, settings)
    selected = normalise_source_selection(payload.sources, await sources.list())
    investigation = await repository.create(
        specs, label=payload.label, selected_sources=selected
    )
    logger.info(
        "investigation created",
        extra={
            "investigation_id": investigation.id,
            "targets": len(specs),
            "selected_sources": selected,
        },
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


@router.post(
    "/{investigation_id}/run",
    response_model=ProgressOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start an investigation run",
    description=(
        "Queues the investigation in the engine and returns its initial progress. "
        "Each target is checked against each registered source. A second call while "
        "the run is active returns 409; creating an investigation never starts one."
    ),
    responses={404: {"description": "No investigation with that id"}, 409: {"description": "Already running"}},
)
async def run_investigation(investigation_id: str, engine: EngineDep) -> ProgressOut:
    """Submit one investigation to the engine."""
    try:
        snapshot = await engine.submit(investigation_id)
    except InvestigationNotFound:
        raise NotFoundError("investigation", investigation_id) from None
    except InvestigationAlreadyRunning:
        raise ConflictError("this investigation is already running") from None
    except EngineShutdown:
        raise ConflictError("the engine is shutting down and accepts no new runs") from None
    logger.info(
        "investigation run accepted",
        extra={"investigation_id": investigation_id, "tasks": snapshot.total_tasks},
    )
    return ProgressOut.from_snapshot(snapshot)


@router.post(
    "/{investigation_id}/cancel",
    response_model=ProgressOut,
    summary="Cancel an investigation run",
    description=(
        "Cancels the active run, marks the tasks that never finished as cancelled and "
        "returns the final progress. Cancelling an investigation that is not running "
        "returns its persisted state unchanged."
    ),
    responses={404: {"description": "No investigation with that id"}},
)
async def cancel_investigation(investigation_id: str, engine: EngineDep) -> ProgressOut:
    """Cancel the active run of one investigation."""
    try:
        snapshot = await engine.cancel(investigation_id)
    except InvestigationNotFound:
        raise NotFoundError("investigation", investigation_id) from None
    return ProgressOut.from_snapshot(snapshot)


@router.get(
    "/{investigation_id}/progress",
    response_model=ProgressOut,
    summary="Read investigation progress",
    description=(
        "Live counters while the run is active, and the persisted task counts after it "
        "finishes. Every number comes from real task outcomes."
    ),
    responses={404: {"description": "No investigation with that id"}},
)
async def get_progress(investigation_id: str, engine: EngineDep) -> ProgressOut:
    """Return the progress of one investigation."""
    try:
        snapshot = await engine.progress(investigation_id)
    except InvestigationNotFound:
        raise NotFoundError("investigation", investigation_id) from None
    return ProgressOut.from_snapshot(snapshot)


@router.get(
    "/{investigation_id}/events",
    summary="Follow investigation progress as Server-Sent Events",
    description=(
        "Streams an initial snapshot event, a progress event per task transition and a "
        "heartbeat when the run is quiet. The stream closes when the run ends. The bus is "
        "in-process, so a multi-worker deployment would need a shared broker."
    ),
    responses={404: {"description": "No investigation with that id"}, 429: {"description": "Subscriber limit"}},
)
async def stream_events(investigation_id: str, engine: EngineDep) -> StreamingResponse:
    """Stream progress events for one investigation."""
    try:
        subscription = await engine.subscribe(investigation_id)
    except InvestigationNotFound:
        raise NotFoundError("investigation", investigation_id) from None
    except SubscriberLimitReached as exc:
        raise RateLimitedError(str(exc)) from None

    async def event_source():
        try:
            async for event in subscription.stream():
                payload = json.dumps(event["data"], default=str)
                yield f"event: {event['event']}\ndata: {payload}\n\n"
        finally:
            subscription.close()

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
