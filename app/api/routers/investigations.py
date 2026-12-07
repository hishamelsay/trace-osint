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

from app.api.deps import (
    AuditRepoDep,
    EngineDep,
    EngineTaskRepoDep,
    FindingRepoDep,
    InvestigationRepoDep,
    SettingsDep,
    SourceRepoDep,
)
from app.api.schemas import (
    AppendixOut,
    AppendixRowOut,
    AuditEntryOut,
    AuditListOut,
    DeletionResultOut,
    InvestigationCreate,
    InvestigationDetailOut,
    InvestigationListOut,
    DiffFindingOut,
    DiffRowOut,
    DiffSideOut,
    InvestigationOut,
    ProgressOut,
    RunDiffOut,
    TaskListOut,
    TaskRowOut,
)
from app.api.validation import normalise_operator, normalise_source_selection, normalise_targets
from app.audit import record_deletion, record_investigation_created
from app.collectors.registry import CollectorRegistry
from app.core.errors import BadRequestError, ConflictError, NotFoundError, RateLimitedError
from app.core.states import InvestigationStatus, TargetKind
from app.results.appendix import build_appendix, summarise
from app.results.diff import DiffResult, RunContext, RunSide, build_diff
from app.web.masking import mask_identifier
from app.core.logging import get_logger
from app.engine.exceptions import (
    EngineShutdown,
    InvestigationAlreadyRunning,
    InvestigationNotFound,
    SubscriberLimitReached,
)

logger = get_logger(__name__)


def _masked_target(target: dict[str, str]) -> dict[str, str]:
    """The identifier of one check, shortened for a response anyone can read."""
    return {**target, "value": mask_identifier(target.get("kind"), target.get("value", ""))}


router = APIRouter(prefix="/investigations", tags=["investigations"])


#: Kinds whose run has an answer without a platform being asked: the result is a panel
#: computed offline from the identifier itself. See :func:`create_investigation`.
PANEL_KINDS = frozenset({TargetKind.PHONE.value})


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
    audit: AuditRepoDep,
) -> InvestigationDetailOut:
    """Persist a new investigation."""
    if len(payload.targets) > settings.max_targets_per_investigation:
        raise BadRequestError(
            f"at most {settings.max_targets_per_investigation} targets are allowed per investigation",
            details={"max_targets": settings.max_targets_per_investigation},
        )
    specs = normalise_targets(payload.targets, settings)
    source_rows = await sources.list()
    selected = normalise_source_selection(payload.sources, source_rows)
    # The same registry the engine plans with: the identifier sources answer for email
    # and phone, and gravatar ships enabled, so a check that used the username-only
    # registry would refuse a run the engine can actually carry out.
    registry = CollectorRegistry.with_identifiers()
    admitted = [source for source in source_rows if source.enabled]
    checkable = {
        spec.kind.value
        for spec in specs
        if any(registry.supports_kind(source.name, spec.kind.value) for source in admitted)
    }
    # A phone number is not only something a platform could be asked about: the offline
    # panel is an analysis of the number itself, produced without contacting anyone. A
    # run that refuses to exist hides a result the tool can honestly produce, so a kind
    # with a panel of its own counts as answerable. The refusal stays for a kind with no
    # panel and no admitted platform: there the run really has no answer to give.
    checkable |= {spec.kind.value for spec in specs if spec.kind.value in PANEL_KINDS}
    if not checkable:
        raise BadRequestError(
            "No admitted platform can answer for this kind of identifier, so nothing would be "
            "checked. Nothing was created.",
            details={
                "kinds": sorted({spec.kind.value for spec in specs}),
                "admitted_platforms": len(admitted),
                # The normalised targets travel with the refusal so a caller can see the
                # exact values that were read (lower-cased, region-parsed) and fix them.
                "targets": [{"kind": spec.kind.value, "value": spec.value} for spec in specs],
            },
        )
    operator = normalise_operator(payload.operator)
    investigation = await repository.create(
        specs,
        label=payload.label,
        selected_sources=selected,
        operator=operator,
        consent_declared=payload.consent,
    )
    await record_investigation_created(
        audit,
        investigation_id=investigation.id,
        targets=[(spec.kind.value, spec.value) for spec in specs],
        selected_sources=selected,
        operator=operator,
        consent_declared=payload.consent,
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
        items=[InvestigationOut.from_model(item, mask_targets=True) for item in investigations],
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
    return InvestigationDetailOut.from_model(investigation, mask_targets=True)


@router.post(
    "/{investigation_id}/run",
    response_model=ProgressOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start an investigation run",
    description=(
        "Queues the investigation in the engine and returns its initial progress. "
        "Each target is checked against each registered source. Calling it again while "
        "the run is active returns that run's progress and starts nothing: a caller that "
        "posts here after a route that already started the run cannot make it run twice. "
        "Creating an investigation never starts one."
    ),
    responses={404: {"description": "No investigation with that id"}},
)
async def run_investigation(
    investigation_id: str, engine: EngineDep, audit: AuditRepoDep
) -> ProgressOut:
    """Submit one investigation to the engine."""
    try:
        snapshot = await engine.submit(investigation_id)
    except InvestigationNotFound:
        raise NotFoundError("investigation", investigation_id) from None
    except InvestigationAlreadyRunning:
        # Idempotent, not a conflict: the run the caller asked for is the run already
        # going, so its progress is the honest answer. Refusing would make a client that
        # posts both calls fail on the second one for no reason.
        return ProgressOut.from_snapshot(await engine.progress(investigation_id))
    except EngineShutdown:
        raise ConflictError("the engine is shutting down and accepts no new runs") from None
    # The run's own start entry is written by the engine, in the same transaction as
    # the status change and with the investigation's operator as its actor. A second
    # copy here would be a second entry for one run, and it would carry no actor.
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
async def cancel_investigation(
    investigation_id: str, engine: EngineDep, audit: AuditRepoDep
) -> ProgressOut:
    """Cancel the active run of one investigation."""
    try:
        snapshot = await engine.cancel(investigation_id)
    except InvestigationNotFound:
        raise NotFoundError("investigation", investigation_id) from None
    # As with the start entry: the engine records the cancellation itself, once, with
    # the operator. Nothing is written here.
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


@router.delete(
    "/{investigation_id}",
    response_model=DeletionResultOut,
    summary="Delete an investigation and everything derived from it",
    description=(
        "Removes the investigation, its targets, its findings and its queued task rows in one "
        "transaction. A canonical observation shared with another investigation is kept, because "
        "deleting one run must not rewrite what another run recorded. The audit log keeps a "
        "tombstone: the actions stay visible, their content is redacted, and a new entry records "
        "the deletion itself."
    ),
    responses={404: {"description": "No investigation with that id"}},
)
async def delete_investigation(
    investigation_id: str,
    repository: InvestigationRepoDep,
    audit: AuditRepoDep,
) -> DeletionResultOut:
    """Delete one investigation, its derived rows and the content of its audit entries."""
    existing = await repository.get(investigation_id)
    if existing is None:
        raise NotFoundError("investigation", investigation_id)
    # Read before the delete: the deletion entry names who asked for it, and the row
    # that carries the name is gone by the time the entry is written.
    operator = existing.operator
    try:
        summary = await repository.delete(investigation_id)
    except LookupError:
        raise NotFoundError("investigation", investigation_id) from None
    # The deletion entry goes in first: the database guard only permits a tombstone
    # when the log already carries the record that this investigation was deleted, so
    # a row whose investigation never existed cannot be turned into one.
    pending = await audit.count_redactable(investigation_id)
    await record_deletion(
        audit,
        investigation_id=investigation_id,
        operator=operator,
        findings_deleted=summary.findings_deleted,
        observations_removed=summary.observations_removed,
        observations_kept=summary.observations_kept,
        audit_entries_redacted=pending,
        detail_extra={
            "targets_deleted": summary.targets_deleted,
            "engine_tasks_deleted": summary.engine_tasks_deleted,
            "change_rows_scrubbed": summary.change_rows_scrubbed,
            "change_rows_deleted": summary.change_rows_deleted,
        },
    )
    redacted = await audit.redact_for_investigation(investigation_id)
    logger.info(
        "investigation deleted",
        extra={
            "investigation_id": investigation_id,
            "findings_deleted": summary.findings_deleted,
            "observations_removed": summary.observations_removed,
            "observations_kept": summary.observations_kept,
            "audit_entries_redacted": redacted,
            "change_rows_scrubbed": summary.change_rows_scrubbed,
            "change_rows_deleted": summary.change_rows_deleted,
        },
    )
    return DeletionResultOut(
        investigation_id=investigation_id,
        findings_deleted=summary.findings_deleted,
        targets_deleted=summary.targets_deleted,
        engine_tasks_deleted=summary.engine_tasks_deleted,
        observations_removed=summary.observations_removed,
        observations_kept=summary.observations_kept,
        audit_entries_redacted=redacted,
        change_rows_scrubbed=summary.change_rows_scrubbed,
        change_rows_deleted=summary.change_rows_deleted,
    )


@router.get(
    "/{investigation_id}/audit",
    response_model=AuditListOut,
    summary="Read the audit log of one investigation",
    description=(
        "Every recorded action for this investigation, oldest first, in plain language. After a "
        "deletion the entries remain as tombstones: the action, the time and the actor stay, the "
        "content is gone."
    ),
    responses={404: {"description": "No investigation with that id"}},
)
async def get_investigation_audit(
    investigation_id: str,
    repository: InvestigationRepoDep,
    audit: AuditRepoDep,
    limit: int = Query(default=200, ge=1, le=1000, description="Page size"),
    offset: int = Query(default=0, ge=0, description="Rows to skip"),
) -> AuditListOut:
    """Return the audit entries of one investigation."""
    investigation = await repository.get(investigation_id)
    entries = await audit.list_for_investigation(investigation_id, limit=limit, offset=offset)
    total = await audit.count(investigation_id=investigation_id)
    if investigation is None and total == 0:
        raise NotFoundError("investigation", investigation_id)
    return AuditListOut(
        items=[AuditEntryOut.from_model(entry) for entry in entries],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{investigation_id}/diff/{other_id}",
    response_model=RunDiffOut,
    summary="Compare the findings of two investigations",
    description=(
        "One row per identifier and platform, joined on that pair. A row is 'changed' only "
        "when both runs reached a definitive answer and a compared field moved; when either "
        "side is UNKNOWN, RATE_LIMITED or ERROR the row is 'not_comparable', because a failed "
        "check is not an answer. A pair only one run has is 'only_in_a' or 'only_in_b', never "
        "NOT_FOUND, with the reason read from that run's own record. 'complete' is false when "
        "either run has not finished or was cancelled: a partial run is not evidence of "
        "absence. Pass only_changes=true to drop the unchanged rows."
    ),
    responses={
        404: {"description": "No investigation with one of those ids"},
        422: {"description": "Both ids name the same run"},
    },
)
async def get_run_diff(
    investigation_id: str,
    other_id: str,
    repository: InvestigationRepoDep,
    findings: FindingRepoDep,
    tasks: EngineTaskRepoDep,
    audit: AuditRepoDep,
    only_changes: bool = Query(
        default=False, description="Return only the rows that are not unchanged"
    ),
) -> RunDiffOut:
    """Compare two runs, row by row, without claiming more than the answers support."""
    if investigation_id == other_id:
        raise BadRequestError(
            "a run cannot be compared with itself",
            code="same_investigation",
            status_code=422,
        )
    a = await repository.get(investigation_id)
    if a is None:
        raise NotFoundError("investigation", investigation_id)
    b = await repository.get(other_id)
    if b is None:
        raise NotFoundError("investigation", other_id)

    async def context(investigation) -> RunContext:
        planned = {
            (kind, value, name): status
            for kind, value, name, status in await tasks.plan_rows(investigation.id)
        }
        started = await audit.latest_for_action(investigation.id, "investigation.run_started")
        detail = dict(started.detail or {}) if started is not None else {}
        not_asked = frozenset(
            (item.get("kind"), item.get("value")) for item in detail.get("not_asked") or []
        )
        return RunContext(
            selected_sources=investigation.selected_sources,
            planned=planned,
            not_asked=not_asked,
        )

    result: DiffResult = build_diff(
        await findings.snapshot_for_investigation(a.id),
        await findings.snapshot_for_investigation(b.id),
        a_side=RunSide(
            id=a.id,
            operator=a.operator,
            status=a.status,
            started_at=a.started_at,
            label=a.label,
        ),
        b_side=RunSide(
            id=b.id,
            operator=b.operator,
            status=b.status,
            started_at=b.started_at,
            label=b.label,
        ),
        a_context=await context(a),
        b_context=await context(b),
        only_changes=only_changes,
    )
    return RunDiffOut(
        a=DiffSideOut(
            id=result.a.id,
            label=result.a.label,
            operator=result.a.operator,
            status=result.a.status,
            started_at=result.a.started_at,
        ),
        b=DiffSideOut(
            id=result.b.id,
            label=result.b.label,
            operator=result.b.operator,
            status=result.b.status,
            started_at=result.b.started_at,
        ),
        complete=result.complete,
        summary=result.summary,
        rows=[
            DiffRowOut(
                kind=row.kind,
                value=mask_identifier(row.kind, row.value),
                source_id=row.source_id,
                source_name=row.source_name,
                row_class=row.row_class,
                a=DiffFindingOut(**row.a) if row.a is not None else None,
                b=DiffFindingOut(**row.b) if row.b is not None else None,
                fields_changed=list(row.fields_changed),
                reason=row.reason,
            )
            for row in result.rows
        ],
    )


@router.get(
    "/{investigation_id}/appendix",
    response_model=AppendixOut,
    summary="The source appendix of one run",
    description=(
        "One row per catalog source: what this run asked, what came back, and which sources "
        "were never asked. This is what makes the report's limitations section checkable rather "
        "than decorative - a source that was never asked appears with that state instead of "
        "being left out."
    ),
    responses={404: {"description": "No investigation with that id"}},
)
async def get_appendix(
    investigation_id: str,
    repository: InvestigationRepoDep,
    tasks: EngineTaskRepoDep,
    sources: SourceRepoDep,
) -> AppendixOut:
    """Every source in the catalog, with this run's checks folded in."""
    investigation = await repository.get(investigation_id)
    if investigation is None:
        raise NotFoundError("investigation", investigation_id)
    rows = await tasks.list_with_names(investigation_id)
    catalog = [
        {"name": source.name, "category": source.category, "enabled": source.enabled}
        for source in await sources.list()
    ]
    appendix = build_appendix(task_rows=rows, catalog=catalog)
    return AppendixOut(
        items=[AppendixRowOut(**row.to_dict()) for row in appendix],
        total=len(appendix),
        summary=summarise(appendix),
    )


@router.get(
    "/{investigation_id}/tasks",
    response_model=TaskListOut,
    summary="List the checks of one run",
    description=(
        "One row per target and platform, with the status the engine recorded and the HTTP "
        "status when there was one. This is what lets a page name the platform that failed "
        "instead of only counting failures. A run that never started has no rows."
    ),
    responses={404: {"description": "No investigation with that id"}},
)
async def list_tasks(
    investigation_id: str,
    repository: InvestigationRepoDep,
    tasks: EngineTaskRepoDep,
) -> TaskListOut:
    """Every check of one run, named."""
    investigation = await repository.get(investigation_id)
    if investigation is None:
        raise NotFoundError("investigation", investigation_id)
    rows = await tasks.list_with_names(investigation_id)
    return TaskListOut(
        items=[TaskRowOut(**{**row, "target": _masked_target(row["target"])}) for row in rows],
        total=len(rows),
    )
