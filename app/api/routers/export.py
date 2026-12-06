"""The report export: one investigation as a file you can hold (2026-12-06).

Three formats, one body. The JSON is canonical, so the same run exported twice produces
the same bytes and the hash in the response header is one a reader can recompute. The PDF
and the HTML file are built from that same body and print its hash in the footer, so a
file someone saved can be checked against the JSON it came from.

Two languages. The report exists in English and in Arabic; ``lang`` picks the edition and
changes nothing else. Both editions of both files are built from the same body, so the
Arabic PDF and the English PDF of one run report the same numbers in the same order.

The audit entry is written before the file is handed over. That order is the point: a
file someone is holding always has an entry behind it saying what was exported, when,
by whom, in which language, and what its hash was.

An investigation that was deleted has no rows left to report on, so its export is its
audit log alone, in JSON. The PDF and the HTML file need the findings and refuse with a
sentence that says so, rather than printing an empty report that would read as "nothing
was found".
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Query, Response

from app.api.deps import AuditRepoDep, EngineDep, InvestigationRepoDep, SettingsDep
from app.api.schemas import AuditEntryOut, InvestigationDetailOut
from app.audit import record_export
from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.core.states import InvestigationStatus
from app.db.schema_head import SCHEMA_HEAD
from app.results.panels import panels_for
from app.results.export import (
    DISCLAIMER,
    SCHEMA_VERSION,
    build_body,
    build_pdf,
    canonical_json,
    sha256_hex,
)
from app.web import document
from app.web.i18n import available, catalogue, is_supported

router = APIRouter(prefix="/investigations", tags=["export"])

FORMATS = ("json", "pdf", "html")

#: How many audit entries a document carries. The log of one investigation is small
#: by construction, and a document that dropped the tail of its own log would be
#: printing less than the hash covers.
AUDIT_LIMIT = 1000


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _filename(investigation_id: str, fmt: str, lang: str) -> str:
    """The name a reader sees in their downloads folder, with the edition in it."""
    suffix = "" if lang == "en" else ".%s" % lang
    extension = {"json": "json", "pdf": "pdf", "html": "html"}[fmt]
    return "trace-%s%s.%s" % (investigation_id, suffix, extension)


@router.get(
    "/{investigation_id}/export",
    summary="Export one investigation",
    description=(
        "Returns the investigation as a canonical JSON body, as a PDF, or as a complete "
        "HTML file; all three are built from the same body. The SHA-256 of the returned "
        "file is in the X-Export-SHA256 header and in the audit entry, and the PDF and the "
        "HTML file print it in their footer. lang=en|ar picks the edition of the PDF and "
        "the HTML file; the JSON body is the same in both, because it is the data. A run "
        "that has not finished is refused with 409: a report of a run that is still asking "
        "would be a snapshot pretending to be a result. A deleted investigation exports "
        "its audit log only, in JSON."
    ),
    responses={
        404: {"description": "No investigation with that id"},
        409: {"description": "The run has not finished"},
    },
)
async def export_investigation(
    investigation_id: str,
    repository: InvestigationRepoDep,
    audit: AuditRepoDep,
    engine: EngineDep,
    settings: SettingsDep,
    format: str = Query(default="json", description="json, pdf or html"),
    lang: str = Query(default="en", description="en or ar: the edition of the PDF and HTML file"),
) -> Response:
    """Build one export file, record it, then return it."""
    if format not in FORMATS:
        raise BadRequestError(
            "format must be json, pdf or html", details={"format": format, "allowed": list(FORMATS)}
        )
    if not is_supported(lang):
        raise BadRequestError(
            "lang must be one of the report languages",
            details={"lang": lang, "allowed": list(available())},
        )

    investigation = await repository.get(investigation_id)
    if investigation is None:
        return await _export_deleted(investigation_id, audit=audit, settings=settings, fmt=format)

    if investigation.status in (
        InvestigationStatus.RUNNING.value,
        InvestigationStatus.PENDING.value,
    ):
        raise ConflictError(
            "This investigation has not finished, so it cannot be exported as a report yet. "
            "A report of a run that is still asking would be a snapshot pretending to be a result.",
            details={"status": investigation.status},
        )

    progress: dict[str, Any] | None
    try:
        progress = (await engine.progress(investigation_id)).to_dict()
    except Exception:  # noqa: BLE001 - an export must not fail because progress is gone
        progress = None

    entry = await audit.latest_for_action(investigation_id, "investigation.run_started")
    plan = dict(entry.detail or {}) if entry is not None else None

    detail = InvestigationDetailOut.from_model(investigation).model_dump(mode="json")
    body = build_body(
        detail,
        progress=progress,
        plan=plan,
        exported_at=_now(),
        exported_by=investigation.operator,
        app_version=settings.app_version,
        schema_head=SCHEMA_HEAD,
        audit=await _audit_entries(audit, investigation_id),
        panels=await panels_for(detail["targets"]),
    )

    digest_of_body = sha256_hex(canonical_json(body))
    if format == "json":
        payload = canonical_json(body)
        media = "application/json"
    elif format == "html":
        payload = document.build_html(body, sha256=digest_of_body, lang=lang)
        media = "text/html; charset=utf-8"
    else:
        payload = build_pdf(body, catalogue(lang), sha256=digest_of_body)
        media = "application/pdf"

    digest = sha256_hex(payload)
    await record_export(
        audit,
        investigation_id=investigation_id,
        fmt=format,
        sha256=digest,
        byte_size=len(payload),
        operator=investigation.operator,
        language=lang,
    )
    return _file(
        payload, media=media, filename=_filename(investigation_id, format, lang), digest=digest
    )


async def _audit_entries(audit: AuditRepoDep, investigation_id: str) -> list[dict[str, Any]]:
    """Every audit entry of one investigation, oldest first, as the document prints it."""
    entries = await audit.list_for_investigation(investigation_id, limit=AUDIT_LIMIT, offset=0)
    return [AuditEntryOut.from_model(entry).model_dump(mode="json") for entry in entries]


async def _export_deleted(
    investigation_id: str, *, audit: AuditRepoDep, settings: SettingsDep, fmt: str
) -> Response:
    """A deleted investigation is its audit log: the rows are gone, the record is not."""
    entries = await audit.list_for_investigation(investigation_id)
    if not entries:
        raise NotFoundError("investigation", investigation_id)
    if fmt != "json":
        raise BadRequestError(
            "A deleted investigation has no findings to print, so it exports as its audit log "
            "in JSON. Ask for format=json."
        )
    body = {
        "export": {
            "schema": SCHEMA_VERSION,
            "format": "json",
            "exported_at": _now(),
            "exported_by": entries[-1].actor,
            "app_version": settings.app_version,
            "schema_head": SCHEMA_HEAD,
        },
        "investigation": None,
        "audit": [
            {
                "action": entry.action,
                "actor": entry.actor,
                "at": entry.created_at.isoformat() if entry.created_at else None,
                "summary": entry.summary,
                "detail": entry.detail,
            }
            for entry in entries
        ],
        "notice": (
            "This investigation was deleted. Its findings and targets are gone; what remains "
            "is this audit log, which is kept on purpose."
        ),
        "disclaimer": DISCLAIMER,
    }
    payload = canonical_json(body)
    digest = sha256_hex(payload)
    await record_export(
        audit,
        investigation_id=investigation_id,
        fmt="json",
        sha256=digest,
        byte_size=len(payload),
        operator=entries[-1].actor,
    )
    return _file(
        payload, media="application/json", filename="trace-%s.json" % investigation_id, digest=digest
    )


def _file(payload: bytes, *, media: str, filename: str, digest: str) -> Response:
    """The bytes, with the hash a reader can recompute from them."""
    return Response(
        content=payload,
        media_type=media,
        headers={
            "Content-Disposition": 'attachment; filename="%s"' % filename,
            "X-Export-SHA256": digest,
        },
    )
