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

import json
from datetime import datetime, timezone
import hashlib
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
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
from app.collectors.identifier_platforms import IDENTIFIER_PLATFORMS
from app.collectors.platforms import EXCLUDED_PLATFORMS, PLATFORMS
from app.collectors.activation import activation_plan, read_classes, read_robots
from app.collectors.bootstrap import registrable_platforms
from app.collectors.registry import ALL_PLATFORMS, CollectorRegistry, platform_label
from app.collectors.selfcheck import health_from_fixtures, health_from_payload, verdict_map
from app.collectors.selfcheck_service import refresh_if_uncovered, resolve_stored_report
from app.core.states import FindingState, TargetKind
from app.db.schema_head import SCHEMA_HEAD
from app.results.export import build_body, build_pdf, canonical_json, sha256_hex
from app.results.panels import panels_for
from app.results import statistics
from app.results.sample import sample_body
from app.web import charts as charts_module
from app.web import document
from app.results.report_view import nothing_sentence
from app.results.explain_ar import explain_arabic
from app.web.audit_ar import arabic_summary as audit_ar
from app.web.health_ar import health_in
from app.web.i18n import ar, catalogue, counted_phrase, en, is_supported
from app.web.masking import mask_identifier, mask_operator

WEB_DIR = Path(__file__).parent
TEMPLATES = Jinja2Templates(directory=str(WEB_DIR / "templates"))
TEMPLATES.env.filters["urlbreaks"] = document.url_breaks
TEMPLATES.env.globals["mask"] = mask_identifier
TEMPLATES.env.globals["mask_op"] = mask_operator
# A platform is stored by its id and read by its name: "github" is the key,
# "GitHub" is the label. The template asks for the label and never builds it.
TEMPLATES.env.globals["plat"] = platform_label
STATIC_DIR = WEB_DIR / "static"


def _asset_version() -> str:
    """A short digest of the stylesheet and the script, for the ``?v=`` on both.

    A browser that keeps an old app.js beside a new page is a page whose form does
    nothing: the handler it holds was written for other markup. The name of an asset is
    what a cache keys on, so the name carries the digest of its contents: a deploy that
    changes either file changes the address the page asks for, and nothing else moves.
    Read once, at import, because the files do not change while the process runs.
    """
    digest = hashlib.sha256()
    for name in ("trace.css", "app.js"):
        path = STATIC_DIR / name
        digest.update(path.read_bytes() if path.exists() else b"")
    return digest.hexdigest()[:12]


ASSET_VERSION = _asset_version()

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


#: The two languages the interface exists in, and the switch's own labels.
LANGUAGES = {"en": (en.LANG, en.DIR), "ar": (ar.LANG, ar.DIR)}


def _language(request: Request) -> str:
    """The language this request asked for, from ?lang=, then the cookie, then English.

    A switch that only changed the report left the rest of the site English, so the whole
    interface reads the same parameter and a link carries it: one page, two editions.
    """
    asked = (request.query_params.get("lang") or request.cookies.get("th-lang") or "").lower()
    return asked if asked in LANGUAGES else "en"


def _render(
    request: Request, template: str, *, status_code: int = 200, **context: Any
) -> HTMLResponse:
    """Render one page with the strings and the settings every page needs."""
    settings = request.app.state.settings
    language = _language(request)
    lang, direction = LANGUAGES[language]
    strings = catalogue(language)["strings"]
    response = TEMPLATES.TemplateResponse(
        request,
        template,
        {
            "S": strings,
            "lang": lang,
            "dir": direction,
            # A link that drops the language lands the reader in the English edition:
            # the parameter travels with every internal link, not only with the switch.
            "lang_q": ("?lang=" + language) if language != "en" else "",
            "other_lang": "en" if language == "ar" else "ar",
            "other_lang_label": S["lang_switch_to_ar"] if language == "en" else S["lang_switch_to_en"],
            "app_version": getattr(settings, "app_version", ""),
            "api_prefix": settings.api_prefix,
            "static_url": "/static",
            # The two assets are asked for at an address that carries their contents,
            # so a cached copy cannot outlive the page that uses it.
            "asset_version": ASSET_VERSION,
            "audit_ar": audit_ar,
            "confidence_ar": _confidence_ar,
            **context,
        },
        status_code=status_code,
    )
    response.set_cookie("th-lang", language, max_age=31536000, samesite="lax")
    return response


def _confidence_ar(finding: Any) -> dict[str, Any] | None:
    """The Arabic confidence explanation for one finding, or None when it cannot be built.

    The page shows the English paragraph the API computed; in the Arabic edition it shows the
    same facts said in Arabic, from the same fields, rather than an English paragraph inside an
    Arabic page.
    """

    def value(name: str) -> Any:
        return finding.get(name) if isinstance(finding, dict) else getattr(finding, name, None)

    try:
        return explain_arabic(
            state=str(value("state") or ""),
            verification=str(value("verification_status") or ""),
            confidence=value("confidence"),
            evidence=value("evidence_summary"),
            platform=(value("source") or {}).get("name") if isinstance(value("source"), dict) else None,
        )
    except Exception:  # a page must still render when one explanation cannot be built
        return None

def _not_found(request: Request) -> HTMLResponse:
    """The design's 404 page, with the status a 404 has to carry."""
    return _render(request, "404.html", status_code=404, nav="")


#: The terms classification, keyed by site name. It is the other half of enablement:
#: a platform the self-check verified is still off while its own terms say no.
POLICY_CLASSES = Path("docs/policy-classes.json")


def _policy_classes() -> dict[str, str]:
    """The class each candidate site got, or nothing when the map is not shipped."""
    try:
        data = json.loads(POLICY_CLASSES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    classes = data.get("classes") if isinstance(data, dict) else None
    if not isinstance(classes, dict):
        return {}
    return {str(name).strip().lower(): str(value) for name, value in classes.items()}


def _contactable_names(
    settings: Any | None, verdicts: dict[str, str], classes: dict[str, str]
) -> set[str]:
    """The username platforms a run can ask: what ships enabled, plus what activation adds."""
    names = {
        platform.name
        for platform in registrable_platforms(ALL_PLATFORMS)
        if "username" in platform.target_kinds
    }
    if settings is not None and getattr(settings, "activate_verified_sources", False):
        plan = activation_plan(
            [platform for platform in ALL_PLATFORMS if "username" in platform.target_kinds],
            verdicts,
            classes,
            read_robots(),
        )
        names |= {platform.name for platform in plan["added"]}
    return names


def _catalog(sources: list[Any], settings: Any | None = None) -> dict[str, int]:
    """The numbers the home page prints, read from the committed exclusion table.

    All four come from ``phase3-evidence/exclusions.json``, which
    ``scripts/build_exclusions.py`` generates from ``docs/collectors/EXCLUSIONS.md``.
    The registered-source list is not a second source for these numbers: it carries
    platforms the table documents as held (reddit), so counting it said 13 admitted
    where the evidence says 12.
    """
    examined = exclusions.counts()
    username_platforms = [p for p in ALL_PLATFORMS if "username" in p.target_kinds]
    verdicts = verdict_map(settings.selfcheck_report_path) if settings is not None else {}
    verified_names = {name.strip().lower() for name, verdict in verdicts.items() if verdict == "verified"}
    classes = _policy_classes()
    return {
        "admitted": examined["admitted"],
        "qualified": examined["qualified"],
        "capture_pending": examined["capture_pending"],
        "excluded": examined["excluded"],
        "examined": examined["examined"],
        # The working numbers, counted from the catalog objects themselves rather than
        # typed into a sentence: how many username platforms exist, how many are enabled,
        # and how many lookups each of the other two kinds has. A sentence that prints a
        # hard-coded 14 is a number nothing checks.
        # The imported catalog is part of what the site can contact, so it is part of
        # the count. Counting ``PLATFORMS`` alone said 14 while the engine held 329
        # username platforms, and a page that undercounts its own catalog is the same
        # kind of wrong number as one that overcounts. A platform counts as enabled
        # when it ships enabled or when the last self-check verified it: the imported
        # definitions cannot enable themselves, so that report is the only thing that
        # can turn one on.
        "username_catalog": len(username_platforms),
        # The two numbers the strip now separates: what the catalog holds, what a run
        # actually asks, and what the self-check has verified. "Enabled" used to be one
        # number covering the last two, and it promised 268 while a run asked 13.
        # ``username_contactable`` is counted through the same function the startup
        # registration calls, so it cannot drift from the sources a run can plan.
        # Activation is part of the answer: with ``activate_verified_sources`` on, the
        # startup adds the verified-and-allowed platforms, so a run asks those too and
        # the page must say so. The count comes from the same plan the registration
        # uses, never from a number typed into a template.
        "username_contactable": len(_contactable_names(settings, verdicts, classes)),
        # No report means no verified count: printing 0 would say "nothing was verified"
        # about a build that simply has no measurement shipped, which is a false number
        # of the same family as the overstatement this page was fixed for.
        "username_verified": (
            sum(1 for platform in username_platforms if platform.name.lower() in verified_names)
            if verdicts
            else None
        ),
        # The user's call: a platform the self-check verified is enabled even when its
        # own terms were classed deny or unknown. The record stays honest by counting
        # those separately, so the page can say how many of the enabled ones carry a
        # documented restriction instead of implying every enabled site is unrestricted.
        "username_enabled": sum(
            1
            for platform in username_platforms
            if platform.enabled_by_default or platform.name.lower() in verified_names
        ),
        "username_policy_warned": sum(
            1
            for platform in username_platforms
            if platform.name.lower() in verified_names
            and classes.get(platform.name.lower(), "allow") != "allow"
        ),
        "email_total": sum(1 for platform in IDENTIFIER_PLATFORMS if "email" in platform.target_kinds),
        "email_enabled": sum(
            1
            for platform in IDENTIFIER_PLATFORMS
            if "email" in platform.target_kinds and platform.enabled_by_default
        ),
        # The strip on the home page prints four numbers. Two of them are the catalog's
        # own counts; these two are the shape of a result (three outcomes, from the code
        # that folds the five stored states) and the identifier sources a run can ask.
        # The engine records five states; the report folds them into three outcomes. The
        # page prints the engine's number and labels it as such, so nothing on screen
        # contradicts the report.
        "states": len(FindingState),
        # Categories are what the catalog actually covers, counted from the platforms
        # themselves: a number in a sentence that nothing counts drifts the day a category
        # is renamed.
        "categories": len({platform.category for platform in username_platforms}),
        "identifier_total": len(IDENTIFIER_PLATFORMS),
        "phone_total": sum(1 for platform in IDENTIFIER_PLATFORMS if "phone" in platform.target_kinds),
        "phone_enabled": sum(
            1
            for platform in IDENTIFIER_PLATFORMS
            if "phone" in platform.target_kinds and platform.enabled_by_default
        ),
    }


#: The kinds this build can produce a result for without any platform answering. A
#: phone number is analysed from offline reference data about the number itself, so a
#: phone run has a result to show while it asks nobody. Leaving it out of the search
#: card's accepted kinds made the card refuse a number the API accepts.
LOCAL_KINDS = ("phone",)


def _kinds_supported(sources: list[Any]) -> list[str]:
    """The kinds of identifier the search card accepts.

    A kind is accepted when an admitted platform can answer for it, or when the build
    analyses it locally: a phone number's result comes from the number's own structure,
    not from a platform, so no admitted platform has to answer for it to be worth
    typing into the one box.
    """
    registry = CollectorRegistry.with_identifiers()
    admitted = [source for source in sources if source.enabled]
    supported = [
        kind.value
        for kind in TargetKind
        if any(registry.supports_kind(source.name, kind.value) for source in admitted)
    ]
    return supported + [kind for kind in LOCAL_KINDS if kind not in supported]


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
    if not health.covers_catalog:
        # The page names the platform the stored result has no verdict for, and this
        # asks for a run that would cover it. Rate-limited in the database, so a page
        # view cannot become a refresh loop.
        await refresh_if_uncovered(request.app.state.db, settings)
    return _render(
        request,
        "home.html",
        nav="home",
        catalog=_catalog(source_rows, settings),
        catalog_health=health_in(_language(request), health),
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
        # The same three catalog numbers the landing page and the statistics page print,
        # counted by the same function: a list of runs that reported a different total
        # from the page beside it would be two answers to one question.
        catalog=_catalog([], request.app.state.settings),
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
    detail = InvestigationDetailOut.from_model(investigation).model_dump(mode="json")
    # The same builder the export uses, so the page and the file cannot show different
    # panels for the same run.
    panels = await panels_for(detail["targets"])
    plan = await _plan_record(audit, investigation_id)
    progress = await _progress(engine, investigation_id)
    # One count, read here, so the page cannot print a number its own sentence disagrees
    # with. The plan's record wins; the engine's progress is the fallback when the plan
    # entry is gone.
    skipped_pairs = (
        plan.get("skipped_pairs") if plan is not None else (progress or {}).get("skipped_pairs")
    )
    # The language this request asked for, read once: the counted noun and the sentence for
    # a run that asked nobody are language decisions, and taking them from the module's
    # English constant put "3 pairs" inside the Arabic edition of this page.
    language = _language(request)
    return _render(
        request,
        "investigation.html",
        inv=detail,
        progress=progress,
        plan=plan,
        skipped_pairs=skipped_pairs,
        # The counted noun is the language's decision, not the template's: "1 pair" and
        # "3 pairs", so the sentence never reads "1 were never sent".
        skipped_phrase=counted_phrase(language, "pair", int(skipped_pairs or 0)),
        # The sentence for a run that queued no checks, built by the same function the
        # document uses: a page that says "there was nothing to ask" over its own
        # count of pairs left out is two statements about one run.
        nothing_body=nothing_sentence(
            catalogue(language)["strings"],
            phone_only=bool(panels["phone"]),
            skipped=skipped_pairs,
            lang=language,
        ),
        tasks=await _task_rows(request, investigation_id),
        registered_sources=[
            {"name": source.name, "category": source.category, "enabled": source.enabled}
            for source in await sources.list()
        ],
        phone=panels["phone"],
        email=panels["email"],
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
    detail = InvestigationOut.from_model(investigation).model_dump(mode="json")
    # A finished run shows the same breach panel the report page shows, built by the same
    # builder, so a reader who stopped on this screen does not conclude there was no
    # result. It is only built once the run has ended: while it runs there is nothing to
    # add, and the builders make network calls a running page does not need.
    ended = str(progress.get("status") or "") in ("completed", "cancelled", "failed")
    # Every kind of target has a result to show, and this screen showed none of them: a
    # phone run ended on "Nothing was checked" with four zeroes, which reads as a fault
    # rather than as a number that is analysed rather than looked up. The same builders
    # the report uses fill the card here, so the two cannot disagree.
    panels = (await panels_for(detail["targets"])) if ended else {}
    email_panel = panels.get("email")
    phone_panel = panels.get("phone")
    # The screen used to stop on the raw table when the run ended, so a reader who waited
    # here never saw the answer. The three numbers and the accounts found come from the
    # same findings the report prints, counted by the same function.
    counts: dict[str, int] | None = None
    found_rows: list[dict[str, Any]] = []
    if ended:
        full = InvestigationDetailOut.from_model(investigation).model_dump(mode="json")
        counts = _counts(full)
        target_by_id = {target["id"]: target for target in full["targets"]}
        for finding in full["findings"]:
            if str(finding["state"]).split(".")[-1] != "FOUND":
                continue
            source = finding.get("source") or {}
            target = target_by_id.get(finding.get("target_id")) or {}
            found_rows.append(
                {
                    "platform": platform_label(source.get("name")),
                    "identifier": str(target.get("value") or ""),
                    "url": finding.get("public_url") or "",
                }
            )
    return _render(
        request,
        "live.html",
        inv=detail,
        counts=counts,
        found_rows=found_rows,
        progress=progress,
        tasks=await _task_rows(request, investigation_id),
        email=email_panel,
        phone=phone_panel,
        phone_target=any(
            str(target.get("kind") or "").split(".")[-1].lower() == "phone"
            for target in detail["targets"]
        ),
        email_target=any(
            str(target.get("kind") or "").split(".")[-1].lower() == "email"
            for target in detail["targets"]
        ),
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


async def _document_body(
    investigation: Any,
    *,
    investigation_id: str,
    engine: EngineDep,
    audit: AuditRepoDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    """The canonical body of one investigation, built the way the export builds it.

    The document route and the export route share this, so the page a reader sees
    and the file they download are the same bytes built from the same body. The
    document does not write an audit entry of its own, and says so in its footer;
    the JSON, PDF and HTML exports do record theirs.
    """
    detail = InvestigationDetailOut.from_model(investigation).model_dump(mode="json")
    return build_body(
        detail,
        progress=await _progress(engine, investigation_id),
        plan=await _plan_record(audit, investigation_id),
        exported_at=_now(),
        exported_by=investigation.operator,
        app_version=settings.app_version,
        schema_head=SCHEMA_HEAD,
        audit=await _audit_entries(audit, investigation_id),
        panels=await panels_for(detail["targets"]),
    )


@router.get("/investigations/{investigation_id}/document", response_class=HTMLResponse)
async def export_document(
    request: Request,
    investigation_id: str,
    repository: InvestigationRepoDep,
    engine: EngineDep,
    audit: AuditRepoDep,
    settings: SettingsDep,
    lang: str = Query(default="en"),
) -> HTMLResponse:
    """The export document: the report as a file, with the hash of its JSON body.

    The body is built by the same function the JSON export uses and the document is
    rendered by the same function the HTML download returns, so the hash in the
    footer is the hash of that body and a reader can compare the two. ``lang=ar``
    shows the Arabic edition of the same body.
    """
    investigation = await repository.get(investigation_id)
    if investigation is None:
        return _not_found(request)
    edition = lang if is_supported(lang) else "en"
    body = await _document_body(
        investigation, investigation_id=investigation_id, engine=engine, audit=audit, settings=settings
    )
    digest = sha256_hex(canonical_json(body))
    other = "ar" if edition == "en" else "en"
    strings = catalogue(edition)["strings"]
    links = [
        {
            "href": "/investigations/%s/document?lang=%s" % (investigation_id, other),
            # The label is this edition's name for the other language, not the other
            # edition's name for this one: read from the wrong catalogue, the English
            # page offered a link to the Arabic edition labelled "English".
            "label": strings["other_language"],
        },
        {
            "href": "/api/investigations/%s/export?format=pdf&lang=%s" % (investigation_id, edition),
            "label": catalogue(edition)["strings"]["download_pdf"],
        },
        {
            "href": "/api/investigations/%s/export?format=html&lang=%s" % (investigation_id, edition),
            "label": catalogue(edition)["strings"]["download_html"],
        },
    ]
    return HTMLResponse(
        content=document.build_html(body, sha256=digest, lang=edition, links=links).decode("utf-8")
    )


# ------------------------------------------------------------------ the statistics page


#: One bucket, two spellings in the evidence file: a row's verdict column says
#: "PENDING" and the summary table counts the same platforms under "capture_pending".
#: Both resolve to one catalogue key, so a bucket cannot be labelled from two places
#: and the two editions cannot disagree about which word it is.
_BUCKET_ALIASES = {"capture_pending": "PENDING"}


def _label_for(key: str, strings: dict[str, Any]) -> str:
    """The word a bar gets in this edition.

    A bucket the evidence file owns is looked up as ``stats_bucket_<KEY>``, so the
    Arabic page can say مقبولة where the file says ADMITTED without the page holding
    its own copy of the vocabulary. A key with no label - a bucket renamed in the file
    and not yet in the catalogues - is printed as it stands rather than guessed at.
    """
    key = _BUCKET_ALIASES.get(key, key)
    return strings.get("stats_bucket_" + key) or strings.get(key) or key


def _labelled(series: dict[str, Any], strings: dict[str, Any]) -> dict[str, Any]:
    """One series with the word each bar gets in this edition.

    The bar keeps its key beside the label: the label is what a reader sees, the key
    is the evidence file's own token, and the page carries the token in the markup so
    a test can check that every bucket the file uses is on the page without printing
    the file's vocabulary at a reader who is reading Arabic.
    """
    bars = [
        {
            "key": str(bar["key"]),
            "label": _label_for(str(bar["key"]), strings),
            "value": bar["value"],
        }
        for bar in series["bars"]
    ]
    return {**series, "bars": bars}


async def _never_started(request: Request) -> dict[str, int]:
    """Per stored run, the pairs it queued and never sent, read from its task rows."""
    from app.db.repositories.engine_tasks import EngineTaskRepository

    async with request.app.state.db.transaction() as session:
        return await EngineTaskRepository(session).never_started_counts()


async def _statistics(
    request: Request,
    *,
    lang: str,
    repository: Any,
    findings: Any,
    audit: Any,
) -> HTMLResponse:
    """The three series, each with the population it was counted from.

    Two of them are counted from rows in this instance's database; the platform
    coverage is counted from the committed exclusion table, because it is an audit of
    what was examined, not a list of what a run can contact today. Each section says
    which of the two it is, in words.
    """
    edition = lang if is_supported(lang) else "en"
    book = catalogue(edition)
    strings = book["strings"]
    rtl = book["dir"] == "rtl"

    # The buckets and their order come from the file's own declaration, so a bucket
    # that is empty today is still drawn at zero rather than dropped from the chart.
    coverage = statistics.platform_coverage(
        exclusions.platforms(),
        order=list(exclusions.verdict_tokens()),
        tokens=exclusions.verdict_tokens(),
    )
    by_status = await repository.count_by_status()
    runs = sum(int(count) for count in by_status.values())
    plans = await audit.run_started_plans()
    # A run that never wrote a plan contributes no skipped count, and an instance with
    # no plans at all says so rather than printing a zero it never observed. Skipped is
    # two recorded facts, not a subtraction: the pairs a plan left out, and the pairs a
    # run that stopped queued and never sent - a row with no start time, which is the
    # only record a pair that was never put can leave.
    skipped = None
    if plans:
        left_out = sum(int(plan.get("skipped_pairs") or 0) for plan in plans)
        skipped = left_out + sum((await _never_started(request)).values())
    outcomes = statistics.run_outcomes(
        await findings.count_states(), runs=runs, plans=len(plans), skipped=skipped
    )
    confidence = statistics.confidence_distribution(await findings.confidence_counts())

    series = {
        "coverage": _labelled(coverage, strings),
        "outcomes": _labelled(outcomes, strings),
        "confidence": _labelled(confidence, strings),
    }
    charts = {
        key: charts_module.bar_chart(
            rows["bars"],
            aria_label=strings[heading],
            rtl=rtl,
            # The coverage bars are the exclusion table's buckets, so each one carries
            # the file's own verdict token where a test can read it and a reader cannot.
            key_attr="data-verdict" if key == "coverage" else None,
        )
        for key, rows, heading in (
            ("coverage", series["coverage"], "stats_coverage_h"),
            ("outcomes", series["outcomes"], "stats_outcomes_h"),
            ("confidence", series["confidence"], "stats_confidence_h"),
        )
    }
    other = "ar" if edition == "en" else "en"
    return _render(
        request,
        "statistics.html",
        nav="statistics",
        S=strings,
        lang=edition,
        dir=book["dir"],
        other={
            "href": "/statistics/ar" if other == "ar" else "/statistics",
            "label": strings["other_language"],
            "lang": other,
        },
        # Today's catalog, counted the way the landing page counts it, so the two pages
        # cannot print two totals for the same project.
        catalog=_catalog([], request.app.state.settings),
        audit_examined=exclusions.counts()["examined"],
        series=series,
        charts=charts,
        phrases={
            "coverage": strings["stats_coverage_pop"].format(
                platforms=counted_phrase(edition, "platform", coverage["total"])
            ),
            "outcomes": strings["stats_outcomes_pop"].format(
                checks=counted_phrase(edition, "check", outcomes["total"]),
                runs=counted_phrase(edition, "run", outcomes["runs"]),
            ),
            "confidence": strings["stats_confidence_pop"].format(
                results=counted_phrase(edition, "result", confidence["total"])
            ),
        },
    )


@router.get("/method", response_class=HTMLResponse)
async def method_page(request: Request, sources: SourceRepoDep, session: SessionDep) -> HTMLResponse:
    """The method, the three outcomes and the numbers, on their own page.

    The landing page is a product page: one headline, the scan field, four numbers and three
    cards. Everything that explains the method lives here, so neither page has to be dense.
    """
    source_rows = await sources.list()
    settings = request.app.state.settings
    stored, _source = await resolve_stored_report(session, settings)
    health = health_from_payload(stored) or health_from_fixtures()
    return _render(
        request,
        "method.html",
        nav="method",
        catalog=_catalog(source_rows, settings),
        catalog_health=health_in(_language(request), health),
    )


@router.get("/platforms", response_class=HTMLResponse)
async def platforms_page(request: Request) -> HTMLResponse:
    """The platforms this build can ask, and the ones it cannot.

    Two lists, both counted rather than typed: the sites a run asks (the same set
    ``_catalog`` counts as contactable, through the same function), and the sites the
    catalog registers and holds off, with the reason recorded on the declaration. The
    four large networks this build does not support are named with the capture that
    keeps them out, so a reader can check the claim instead of taking it.
    """
    settings = request.app.state.settings
    catalog = _catalog([], settings)
    verdicts = verdict_map(settings.selfcheck_report_path)
    asked_names = _contactable_names(settings, verdicts, _policy_classes())
    asked = sorted(
        (
            {"slug": platform.name, "label": platform_label(platform.name)}
            for platform in ALL_PLATFORMS
            if "username" in platform.target_kinds and platform.name in asked_names
        ),
        key=lambda row: row["label"].casefold(),
    )
    held = sorted(
        ({"slug": platform.name, "label": platform_label(platform.name)} for platform in PLATFORMS
         if not platform.enabled_by_default),
        key=lambda row: row["label"].casefold(),
    )
    return _render(
        request,
        "platforms.html",
        nav="platforms",
        catalog=catalog,
        asked=asked,
        held=held,
        # The networks a person is most likely to look for, each with the recorded reason
        # it is not here. The slug is the key: the sentence lives in the catalogue, so the
        # Arabic edition cannot fall back to English by accident.
        unsupported=[{"slug": slug} for slug in ("instagram", "facebook", "threads", "snapchat")],
    )


@router.get("/statistics", response_class=HTMLResponse)
async def statistics_page(
    request: Request,
    repository: InvestigationRepoDep,
    findings: FindingRepoDep,
    audit: AuditRepoDep,
    lang: str = Query(default="en"),
) -> HTMLResponse:
    """What the stored rows add up to, drawn from them and never from a sample."""
    return await _statistics(
        request, lang=lang, repository=repository, findings=findings, audit=audit
    )


@router.get("/statistics/ar", response_class=HTMLResponse)
async def statistics_page_arabic(
    request: Request,
    repository: InvestigationRepoDep,
    findings: FindingRepoDep,
    audit: AuditRepoDep,
) -> HTMLResponse:
    """The Arabic edition of the statistics page."""
    return await _statistics(
        request, lang="ar", repository=repository, findings=findings, audit=audit
    )


# ------------------------------------------------------------------ the sample report


def _sample_body(request: Request) -> dict[str, Any]:
    """The sample body, built per request from the fixed fixture.

    The version and schema head come from this application instance, not from a
    stored copy, so the sample prints what this build reports and cannot age into
    contradicting ``/api/health``.
    """
    settings = request.app.state.settings
    return sample_body(app_version=settings.app_version, schema_head=SCHEMA_HEAD)


@router.get("/sample", response_class=HTMLResponse)
async def sample_page(request: Request, lang: str = Query(default="en")) -> HTMLResponse:
    """A complete report for a placeholder handle, so a reviewer can see the product.

    Nothing is scanned and nothing is stored: the body is a fixture, and it carries
    the sample mark every rendering prints above the first result.
    """
    return _sample_document(request, lang=lang, download=False)


@router.get("/sample/ar", response_class=HTMLResponse)
async def sample_page_arabic(request: Request) -> HTMLResponse:
    """The Arabic edition of the sample report."""
    return _sample_document(request, lang="ar", download=False)


@router.get("/sample/pdf")
async def sample_pdf(request: Request, lang: str = Query(default="en")) -> Response:
    """The sample report as the PDF a reviewer would be handed."""
    return _sample_file(request, lang=lang, fmt="pdf")


@router.get("/sample/ar/pdf")
async def sample_pdf_arabic(request: Request) -> Response:
    """The Arabic sample report as a PDF, with the font embedded in it."""
    return _sample_file(request, lang="ar", fmt="pdf")


def _sample_document(request: Request, *, lang: str, download: bool) -> Response:
    edition = lang if is_supported(lang) else "en"
    body = _sample_body(request)
    digest = sha256_hex(canonical_json(body))
    other = "ar" if edition == "en" else "en"
    strings = catalogue(edition)["strings"]
    links = [
        {"href": "/sample?lang=%s" % other, "label": strings["other_language"]},
        {"href": "/sample/ar/pdf" if edition == "ar" else "/sample/pdf", "label": strings["download_pdf"]},
    ]
    payload = document.build_html(body, sha256=digest, lang=edition, links=links)
    headers = {"X-Export-SHA256": digest}
    if download:
        headers["Content-Disposition"] = 'attachment; filename="trace-sample%s.html"' % (
            "" if edition == "en" else ".ar"
        )
    return Response(content=payload, media_type="text/html; charset=utf-8", headers=headers)


def _sample_file(request: Request, *, lang: str, fmt: str) -> Response:
    edition = lang if is_supported(lang) else "en"
    body = _sample_body(request)
    digest_of_body = sha256_hex(canonical_json(body))
    payload = build_pdf(body, catalogue(edition), sha256=digest_of_body)
    return Response(
        content=payload,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="trace-sample%s.pdf"'
            % ("" if edition == "en" else ".ar"),
            "X-Export-SHA256": sha256_hex(payload),
        },
    )
