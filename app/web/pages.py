"""Server-rendered pages on the agreed design.

Seven routes and one document: the home page and its search card, the history list
with the compare form, one investigation as a report, its live progress, its audit
trail, the difference between two runs, and the standalone export document. Every
one of them renders what the JSON API already reports, so a page cannot say
something the API would refuse to say.

The words all come from :mod:`app.web.i18n.en`; the templates hold keys and data,
never prose. That is why every route passes ``S``, ``lang`` and ``dir``: a template
rendered without them has no strings and fails loudly under StrictUndefined.

The counts on the home and history lists are not in the API. They are computed here
from the loaded findings of each investigation, so the numbers on a row always equal
the rows a reader can open.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.api.deps import (
    AuditRepoDep,
    EngineDep,
    EngineTaskRepoDep,
    FindingRepoDep,
    InvestigationRepoDep,
    SessionDep,
    SettingsDep,
    SourceRepoDep,
)
from app.api.schemas import AuditEntryOut, InvestigationDetailOut, InvestigationOut
from app.collectors import exclusions
from app.collectors.platforms import EXCLUDED_PLATFORMS, PLATFORMS
from app.collectors.registry import CollectorRegistry
from app.collectors.selfcheck import health_from_fixtures, health_from_payload
from app.collectors.selfcheck_service import resolve_stored_report
from app.core.states import TargetKind
from app.db.schema_head import SCHEMA_HEAD
from app.results.export import build_body, canonical_json, sha256_hex
from app.results.email import email_panel
from app.results.phone import phone_panel
from app.web.i18n import en

WEB_DIR = Path(__file__).parent
TEMPLATES = Jinja2Templates(directory=str(WEB_DIR / "templates"))
STATIC_DIR = WEB_DIR / "static"

router = APIRouter(tags=["pages"], include_in_schema=False)

S = en.STRINGS
LANG = en.LANG
DIR = en.DIR

#: How many audit entries the audit page and the export document carry. The log of
#: one investigation is small by construction (a run writes a handful of entries),
#: and a report that silently dropped the tail of its own log would be lying.
AUDIT_PAGE_LIMIT = 1000


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _render(
    request: Request, template: str, *, status_code: int = 200, **context: Any
) -> HTMLResponse:
    """Render one page with the strings and the settings every page needs."""
    settings = request.app.state.settings
    return TEMPLATES.TemplateResponse(
        request,
        template,
        {
            "S": S,
            "lang": LANG,
            "dir": DIR,
            "app_version": getattr(settings, "app_version", ""),
            "api_prefix": settings.api_prefix,
            "static_url": "/static",
            **context,
        },
        status_code=status_code,
    )


def _not_found(request: Request) -> HTMLResponse:
    """The design's 404 page, with the status a 404 has to carry."""
    return _render(request, "404.html", status_code=404, nav="")


def _catalog(sources: list[Any]) -> dict[str, int]:
    """The numbers the home page prints, read from the committed exclusion table.

    All four come from ``phase3-evidence/exclusions.json``, which
    ``scripts/build_exclusions.py`` generates from ``docs/collectors/EXCLUSIONS.md``.
    The registered-source list is not a second source for these numbers: it carries
    platforms the table documents as held (reddit), so counting it said 13 admitted
    where the evidence says 12.
    """
    examined = exclusions.counts()
    return {
        "admitted": examined["admitted"],
        "qualified": examined["qualified"],
        "excluded": examined["excluded"],
        "examined": examined["examined"],
    }


def _kinds_supported(sources: list[Any]) -> list[str]:
    """The kinds of identifier at least one admitted platform can answer for."""
    registry = CollectorRegistry.default()
    admitted = [source for source in sources if source.enabled]
    return [
        kind.value
        for kind in TargetKind
        if any(registry.supports_kind(source.name, kind.value) for source in admitted)
    ]


def _counts(detail: dict[str, Any]) -> dict[str, int]:
    """Found / not found / could not check for one run, from its own findings."""
    counts = {"found": 0, "not_found": 0, "could_not_check": 0}
    for finding in detail["findings"]:
        state = str(finding["state"]).split(".")[-1]
        if state == "FOUND":
            counts["found"] += 1
        elif state == "NOT_FOUND":
            counts["not_found"] += 1
        else:
            counts["could_not_check"] += 1
    counts["total"] = sum(counts.values())
    return counts


def _row(investigation: Any) -> dict[str, Any]:
    """One history row: the investigation as the API reports it, plus its counts."""
    detail = InvestigationDetailOut.from_model(investigation).model_dump(mode="json")
    return {
        "inv": InvestigationOut.from_model(investigation).model_dump(mode="json"),
        "counts": _counts(detail),
    }


async def _task_rows(request: Request, investigation_id: str) -> list[dict[str, Any]]:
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


async def _progress(engine: EngineDep, investigation_id: str) -> dict[str, Any] | None:
    """The stored progress of a run, or None when the engine cannot report it."""
    try:
        return (await engine.progress(investigation_id)).to_dict()
    except Exception:  # noqa: BLE001 - a page must render even if the engine cannot report
        return None


async def _audit_entries(audit: AuditRepoDep, investigation_id: str) -> list[dict[str, Any]]:
    """Every audit entry of one investigation, oldest first, all pages of them."""
    entries = await audit.list_for_investigation(investigation_id, limit=AUDIT_PAGE_LIMIT, offset=0)
    return [AuditEntryOut.from_model(entry).model_dump(mode="json") for entry in entries]


def _phone(investigation: Any) -> dict[str, Any] | None:
    """The phone panel for a phone target, or nothing at all.

    A phone target is checked against no platform (Decision B), so this panel is the
    whole of what the run can say about one: what the number's own structure carries.
    """
    for target in investigation.targets:
        if target.kind == TargetKind.PHONE.value:
            return phone_panel(target.value)
    return None


async def _email(investigation: Any) -> dict[str, Any] | None:
    """The email panel for an email target: the address's own facts, and its mail policies."""
    for target in investigation.targets:
        if target.kind == TargetKind.EMAIL.value:
            return await email_panel(target.value)
    return None


@router.get("/", response_class=HTMLResponse)
async def home_page(
    request: Request,
    repository: InvestigationRepoDep,
    sources: SourceRepoDep,
    session: SessionDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> HTMLResponse:
    """The search card, the recent runs, and what the platform list actually is."""
    investigations = await repository.list(limit=limit, offset=offset)
    total = await repository.count()
    source_rows = await sources.list()
    settings = request.app.state.settings
    # The catalog states its own health: how many platforms were checked, when, and
    # what the last self-check found. It is read from the last report when there is
    # one and falls back to the fixture dates, which say "no self-check is on record"
    # rather than implying one ran.
    stored, _source = await resolve_stored_report(session, settings)
    health = health_from_payload(stored) or health_from_fixtures()
    return _render(
        request,
        "home.html",
        nav="home",
        catalog=_catalog(source_rows),
        catalog_health=health,
        sources=[
            {"name": source.name, "category": source.category}
            for source in source_rows
            if source.enabled
        ],
        kinds_supported=_kinds_supported(source_rows),
        rows=[_row(investigation) for investigation in investigations],
        total=total,
    )


@router.get("/investigations", response_class=HTMLResponse)
async def history_page(
    request: Request,
    repository: InvestigationRepoDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> HTMLResponse:
    """Every run, newest first, with the compare form."""
    investigations = await repository.list(limit=limit, offset=offset)
    total = await repository.count()
    return _render(
        request,
        "history.html",
        nav="history",
        rows=[_row(investigation) for investigation in investigations],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/investigations/new")
async def create_page_redirect() -> RedirectResponse:
    """The create form is the search card on the home page; the old address points there."""
    return RedirectResponse("/#hero", status_code=303)


@router.get("/investigations/{investigation_id}", response_class=HTMLResponse)
async def investigation_page(
    request: Request,
    investigation_id: str,
    repository: InvestigationRepoDep,
    engine: EngineDep,
    audit: AuditRepoDep,
    sources: SourceRepoDep,
) -> HTMLResponse:
    """One investigation as a report: what was asked, what answered, what was not checked."""
    investigation = await repository.get(investigation_id)
    if investigation is None:
        return _not_found(request)
    return _render(
        request,
        "investigation.html",
        inv=InvestigationDetailOut.from_model(investigation).model_dump(mode="json"),
        progress=await _progress(engine, investigation_id),
        plan=await _plan_record(audit, investigation_id),
        tasks=await _task_rows(request, investigation_id),
        registered_sources=[
            {"name": source.name, "category": source.category, "enabled": source.enabled}
            for source in await sources.list()
        ],
        phone=_phone(investigation),
        email=await _email(investigation),
        extras=None,
        nav="list",
    )


@router.get("/investigations/{investigation_id}/audit", response_class=HTMLResponse)
async def audit_page(
    request: Request,
    investigation_id: str,
    repository: InvestigationRepoDep,
    audit: AuditRepoDep,
) -> HTMLResponse:
    """Every recorded action for one investigation, oldest first."""
    investigation = await repository.get(investigation_id)
    entries = await _audit_entries(audit, investigation_id)
    if investigation is None and not entries:
        return _not_found(request)
    return _render(
        request,
        "audit.html",
        inv=(
            InvestigationOut.from_model(investigation).model_dump(mode="json")
            if investigation is not None
            else {
                "id": investigation_id,
                "status": "completed",
                "label": None,
                "operator": "",
                "targets": [],
                "selected_sources": None,
                "created_at": None,
                "updated_at": None,
            }
        ),
        audit=entries,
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
        return _not_found(request)
    progress = await _progress(engine, investigation_id)
    if progress is None:
        return _not_found(request)
    return _render(
        request,
        "live.html",
        inv=InvestigationOut.from_model(investigation).model_dump(mode="json"),
        progress=progress,
        tasks=await _task_rows(request, investigation_id),
        nav="list",
    )


@router.get("/diff")
async def diff_redirect(a: str = Query(...), b: str = Query(...)) -> RedirectResponse:
    """The compare form lands here; the comparison has its own address."""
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
    data = payload.model_dump(mode="json")
    # The API names a row's classification `row_class` and keeps the identifier and the
    # platform flat; the template reads `class`, `target` and `source`. The mapping lives
    # here so the page cannot drift from the API's own vocabulary.
    data["rows"] = [
        {
            "target": {"kind": row["kind"], "value": row["value"]},
            "source": {"name": row["source_name"]},
            "class": row["row_class"],
            "a": row["a"],
            "b": row["b"],
            "fields_changed": row["fields_changed"],
            "reason": row["reason"],
        }
        for row in data["rows"]
    ]
    return _render(
        request,
        "diff.html",
        diff=data,
        only_changes=only_changes,
        nav="list",
    )


@router.get("/investigations/{investigation_id}/document", response_class=HTMLResponse)
async def export_document(
    request: Request,
    investigation_id: str,
    repository: InvestigationRepoDep,
    engine: EngineDep,
    audit: AuditRepoDep,
    settings: SettingsDep,
) -> HTMLResponse:
    """The export document: the report as a file, with the hash of its JSON body.

    The body is built by the same function the JSON export uses, so the hash in the
    footer is the hash of that body and a reader can compare the two. The document
    does not write an audit entry of its own, and says so in its footer; the JSON and
    PDF exports do record theirs.
    """
    investigation = await repository.get(investigation_id)
    if investigation is None:
        return _not_found(request)
    detail = InvestigationDetailOut.from_model(investigation).model_dump(mode="json")
    progress = await _progress(engine, investigation_id)
    plan = await _plan_record(audit, investigation_id)
    exported_at = _now()
    body = build_body(
        detail,
        progress=progress,
        plan=plan,
        exported_at=exported_at,
        exported_by=investigation.operator,
        app_version=settings.app_version,
        schema_head=SCHEMA_HEAD,
    )
    return _render(
        request,
        "report.html",
        inv=detail,
        progress=progress,
        plan=plan,
        phone=_phone(investigation),
        email=await _email(investigation),
        extras=None,
        audit=await _audit_entries(audit, investigation_id),
        css=(STATIC_DIR / "trace.css").read_text(encoding="utf-8"),
        export={
            "sha256": sha256_hex(canonical_json(body)),
            "schema_head": SCHEMA_HEAD,
            "exported_at": exported_at,
            "exported_by": investigation.operator,
            "app_version": settings.app_version,
        },
        nav="list",
    )
