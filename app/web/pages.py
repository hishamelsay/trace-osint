"""Server-rendered pages.

The four screens and the create form. They read the same repositories the JSON API
uses, so a page cannot show something the API would refuse to report, and the
honesty rules live in the templates: an incomplete run says so above the heading,
and every finding shows its evidence and what that evidence does not cover.

These routes are not part of the documented API surface; they exist to be looked
at. The JSON API remains the contract.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from fastapi import APIRouter, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.api.deps import (
    AuditRepoDep,
    EngineDep,
    EngineTaskRepoDep,
    FindingRepoDep,
    InvestigationRepoDep,
    SettingsDep,
    SourceRepoDep,
)
from app.api.schemas import InvestigationDetailOut, InvestigationOut, TargetIn
from app.api.validation import normalise_operator, normalise_source_selection, normalise_targets
from app.collectors.registry import CollectorRegistry
from app.core.errors import AppError, NotFoundError
from app.core.states import TargetKind

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

router = APIRouter(tags=["pages"], include_in_schema=False)


def _render(request: Request, template: str, **context: Any) -> HTMLResponse:
    """Render one page with the context every page needs."""
    settings = request.app.state.settings
    return TEMPLATES.TemplateResponse(
        request,
        template,
        {
            "app_version": getattr(settings, "app_version", ""),
            "api_prefix": settings.api_prefix,
            "static_url": "/static",
            **context,
        },
    )


async def _task_rows(request: Request, investigation_id: str) -> list[dict[str, object]]:
    """The checks of one run, named, for the pages that list them."""
    from app.db.repositories.engine_tasks import EngineTaskRepository

    async with request.app.state.db.transaction() as session:
        return await EngineTaskRepository(session).list_with_names(investigation_id)


async def _plan_record(audit: AuditRepoDep, investigation_id: str) -> dict[str, Any] | None:
    """The plan a run started with, from its own audit entry, when it is still there."""
    entry = await audit.latest_for_action(investigation_id, "investigation.run_started")
    if entry is None:
        return None
    return dict(entry.detail or {})


@router.get("/", response_class=HTMLResponse)
async def investigations_page(
    request: Request,
    repository: InvestigationRepoDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> HTMLResponse:
    """The investigation list."""
    investigations = await repository.list(limit=limit, offset=offset)
    total = await repository.count()
    rows = [
        {"inv": InvestigationOut.from_model(investigation).model_dump(mode="json"),
         "findings_count": len(investigation.findings)}
        for investigation in investigations
    ]
    return _render(
        request, "investigations.html", rows=rows, total=total, limit=limit, offset=offset, nav="list"
    )


@router.get("/investigations/new", response_class=HTMLResponse)
async def create_page(request: Request, sources: SourceRepoDep) -> HTMLResponse:
    """The form that starts a run, and what each platform can answer for."""
    registry = CollectorRegistry.default()
    rows = []
    for source in await sources.list():
        rows.append(
            {
                "name": source.name,
                "category": source.category,
                "enabled": source.enabled,
                "kinds": [
                    kind.value for kind in TargetKind if registry.supports_kind(source.name, kind.value)
                ],
            }
        )
    return _render(
        request,
        "create.html",
        sources=rows,
        kinds=[kind.value for kind in TargetKind],
        nav="new",
    )


@router.post("/investigations/new")
async def create_investigation(
    request: Request,
    repository: InvestigationRepoDep,
    sources: SourceRepoDep,
    settings: SettingsDep,
    kind: str = Form(...),
    value: str = Form(...),
    operator: str = Form(default=""),
    chosen: list[str] = Form(default=[]),
) -> Any:
    """Create an investigation from the form, then show it."""
    try:
        targets = normalise_targets([TargetIn(kind=kind, value=value)], settings)
        selected = normalise_source_selection(chosen, await sources.list())
        investigation = await repository.create(
            targets, selected_sources=selected, operator=normalise_operator(operator)
        )
    except AppError as error:
        registry = CollectorRegistry.default()
        rows = [
            {
                "name": source.name,
                "category": source.category,
                "enabled": source.enabled,
                "kinds": [
                    kind_value
                    for kind_value in (item.value for item in TargetKind)
                    if registry.supports_kind(source.name, kind_value)
                ],
            }
            for source in await sources.list()
        ]
        return _render(
            request,
            "create.html",
            sources=rows,
            kinds=[item.value for item in TargetKind],
            error=error.message,
            submitted={"kind": kind, "value": value, "operator": operator, "chosen": chosen},
            nav="new",
        )
    return RedirectResponse(f"/investigations/{investigation.id}", status_code=303)


@router.get("/investigations/{investigation_id}", response_class=HTMLResponse)
async def investigation_page(
    request: Request,
    investigation_id: str,
    repository: InvestigationRepoDep,
    engine: EngineDep,
    audit: AuditRepoDep,
    sources: SourceRepoDep,
) -> HTMLResponse:
    """One investigation, with what each check found and what it did not cover."""
    investigation = await repository.get(investigation_id)
    if investigation is None:
        raise NotFoundError("investigation", investigation_id)
    try:
        progress = (await engine.progress(investigation_id)).to_dict()
    except Exception:  # noqa: BLE001 - a page must render even if the engine cannot report
        progress = None
    return _render(
        request,
        "investigation.html",
        inv=InvestigationDetailOut.from_model(investigation).model_dump(mode="json"),
        progress=progress,
        plan=await _plan_record(audit, investigation_id),
        tasks=await _task_rows(request, investigation_id),
        registered_sources=[
            {"name": source.name, "category": source.category, "enabled": source.enabled}
            for source in await sources.list()
        ],
        nav="list",
    )


@router.get("/investigations/{investigation_id}/live", response_class=HTMLResponse)
async def live_page(
    request: Request,
    investigation_id: str,
    repository: InvestigationRepoDep,
    engine: EngineDep,
) -> HTMLResponse:
    """Live progress, server-rendered first so the page is right before any script runs."""
    investigation = await repository.get(investigation_id)
    if investigation is None:
        raise NotFoundError("investigation", investigation_id)
    try:
        progress = (await engine.progress(investigation_id)).to_dict()
    except Exception:  # noqa: BLE001
        progress = None
    return _render(
        request,
        "live.html",
        inv=InvestigationOut.from_model(investigation).model_dump(mode="json"),
        progress=progress,
        tasks=None,
        nav="list",
    )


@router.get("/diff")
async def diff_redirect(a: str = Query(...), b: str = Query(...)) -> RedirectResponse:
    """The template's two-field form lands here; the comparison has its own address."""
    return RedirectResponse(f"/investigations/{a}/diff/{b}", status_code=303)


@router.get("/investigations/{investigation_id}/diff/{other_id}", response_class=HTMLResponse)
async def diff_page(
    request: Request,
    investigation_id: str,
    other_id: str,
    repository: InvestigationRepoDep,
    findings: FindingRepoDep,
    tasks: EngineTaskRepoDep,
    audit: AuditRepoDep,
    only_changes: bool = Query(default=False),
) -> Any:
    """Two runs compared, rendered from the same function the API route uses.

    Calling the endpoint rather than rebuilding the comparison keeps one set of
    classification rules: a page cannot say something the API would not.
    """
    from app.api.routers.investigations import get_run_diff

    if investigation_id == other_id:
        return RedirectResponse(f"/investigations/{investigation_id}", status_code=303)
    payload = await get_run_diff(
        investigation_id, other_id, repository, findings, tasks, audit, only_changes
    )
    return _render(
        request, "diff.html", diff=payload.model_dump(mode="json"), only_changes=only_changes, nav="list"
    )
