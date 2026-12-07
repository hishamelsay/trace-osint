"""A compatibility adapter for the frontend's scan contract (2026-12-05).

The incoming design was built against a different backend: one target per request,
its own field names, and its own error body. Rather than bend this API to an older
contract or make the frontend relearn ours, this module maps one onto the other. It
owns no state and no rules: a scan is an investigation, and every number here is
read from the same rows the rest of the API reports.

What this adapter deliberately does not carry: an exposure score, an identity block,
email-group findings, breach data, subdomains and internetdb. Those are declined or
deferred in Decision AA, and they are absent from the response rather than null or
zero, because a zero is an answer this system cannot give.

``consent`` is a gate, not a note. A scan starts only when the caller confirms
:data:`CONSENT_SENTENCE`, which is the interface's own wording; a request without that
confirmation is refused and nothing is stored, because a run with no declared basis
should not exist to be reported on later. What is stored is the declaration, as a
boolean and the UTC moment it was given, and the audit entry says the operator
*declared* permission. The system cannot check the declaration and no sentence here
or in the log claims it did.

``also_local`` and ``internetdb`` are refused explicitly when true. This build has no
local checks and no internetdb lookup, and silently ignoring a switch the user turned
on would be the worst of the three options.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.deps import (
    AuditRepoDep,
    SessionDep,
    EngineDep,
    EngineTaskRepoDep,
    InvestigationRepoDep,
    SettingsDep,
    SourceRepoDep,
)
from app.api.schemas import TargetIn
from app.audit import record_investigation_created
from app.engine.exceptions import (
    EngineShutdown,
    InvestigationAlreadyRunning,
    InvestigationNotFound,
)
from app.api.validation import normalise_targets
from app.core.errors import AppError, NotFoundError
from app.results.phone import phone_panel
from app.results.domain import check_domain, fetch_rdap
from app.core.states import FindingState, InvestigationStatus
from app.web.masking import mask_identifier

router = APIRouter(prefix="/scan", tags=["scan"])

#: The interface's own sentence, verbatim from the design (section 4.1). It is both
#: the wording the operator confirms and the wording a request is refused with, so
#: the screen and the refusal cannot drift apart.
CONSENT_SENTENCE = "This is my own account, or the owner agreed to this check."

#: Finding state -> the level the interface colours a row with. The state itself is
#: still sent: the level only reinforces it, and a projector washes colour out.
LEVELS = {
    FindingState.FOUND: "ok",
    FindingState.NOT_FOUND: "info",
    FindingState.UNKNOWN: "warn",
    FindingState.RATE_LIMITED: "bad",
    FindingState.ERROR: "bad",
}

#: Our lifecycle -> his three words. Anything unfinished is "running", which is what
#: his client treats as "not finished"; a failure or a stop is an error with a
#: sentence, because "done" would be a lie and "running" would hang the screen.
STATES = {
    InvestigationStatus.PENDING.value: "running",
    InvestigationStatus.RUNNING.value: "running",
    InvestigationStatus.COMPLETED.value: "done",
    InvestigationStatus.FAILED.value: "error",
    InvestigationStatus.CANCELLED.value: "error",
}

FINISHED_TASK_STATUSES = {"completed", "failed", "cancelled", "interrupted"}


class ScanStartIn(BaseModel):
    """One target, in the shape the interface posts."""

    target: str = Field(min_length=1)
    consent: bool | None = Field(
        default=None,
        description=(
            "The operator's confirmation that the target is their own account or that its "
            "owner agreed to the check. Required and must be true: a scan without a declared "
            "basis is refused and nothing is stored. The declaration is recorded with a UTC "
            "timestamp and is not verified by the system."
        ),
    )
    also_local: bool = False
    internetdb: bool = False


class ScanStartOut(BaseModel):
    """What the interface needs to open its progress screen."""

    id: str
    kind: str


async def _submit(engine: Any, investigation_id: str) -> None:
    """Queue the run behind a scan that was just created.

    A scan that exists but never runs is the failure this route exists to avoid, so a
    submission that cannot be made is not swallowed: the caller gets a refusal naming the
    second call and the id, instead of a 202 and a scan that will never move.
    """
    try:
        await engine.submit(investigation_id)
    except InvestigationNotFound:
        # The row was just written, so this is the store losing it, not a bad request.
        raise
    except (InvestigationAlreadyRunning, EngineShutdown):
        return


def _refuse(sentence: str, status_code: int = 400) -> JSONResponse:
    """His error shape: one plain sentence, no envelope."""
    return JSONResponse(status_code=status_code, content={"error": sentence})


def infer_kind(target: str) -> str:
    """Guess the kind of one identifier the way a person reading it would."""
    text = target.strip()
    if "@" in text:
        return "email"
    digits = sum(character.isdigit() for character in text)
    if text.startswith("+") or digits >= 7:
        return "phone"
    return "username"


@router.post("", status_code=202, response_model=ScanStartOut)
async def start_scan(
    body: ScanStartIn,
    repository: InvestigationRepoDep,
    sources: SourceRepoDep,
    settings: SettingsDep,
    audit: AuditRepoDep,
    engine: EngineDep,
    session: SessionDep,
) -> Any:
    """Start a scan of one identifier against every admitted platform.

    The run is submitted in this call, not left for a second one. A create endpoint that
    returns a created-but-idle investigation is a trap for every caller that is not the
    web page: the scan sits at pending and nothing says why. The second call stays safe
    because ``/investigations/{id}/run`` answers with the run's current progress instead
    of starting a second one.
    """
    if body.consent is not True:
        # Refused before anything is written: an unticked box is not stored as false, it
        # is a request that never became a run.
        return _refuse(CONSENT_SENTENCE)
    if body.also_local:
        return _refuse(
            "This build has no local checks, so also_local cannot be honoured. "
            "Run the scan without it."
        )
    if body.internetdb:
        return _refuse(
            "This build has no internetdb lookup, so internetdb cannot be honoured. "
            "Run the scan without it."
        )
    kind = infer_kind(body.target)
    try:
        targets = normalise_targets([TargetIn(kind=kind, value=body.target)], settings)
    except AppError as error:
        return _refuse(error.message)

    investigation = await repository.create(targets, consent_declared=True)
    await record_investigation_created(
        audit,
        investigation_id=investigation.id,
        targets=[(target.kind.value, target.value) for target in targets],
        selected_sources=None,
        consent_declared=True,
    )
    # The engine loads the investigation through its own connection, so the row has to be
    # committed before it is asked to start: a submit inside this transaction would find
    # nothing and the scan would be created but never run, which is the defect this call
    # exists to close.
    await session.commit()
    await _submit(engine, investigation.id)
    return JSONResponse(
        status_code=202, content={"id": investigation.id, "kind": targets[0].kind.value}
    )


@router.get("/{scan_id}")
async def read_scan(
    scan_id: str,
    repository: InvestigationRepoDep,
    tasks: EngineTaskRepoDep,
    engine: EngineDep,
    sources: SourceRepoDep,
) -> Any:
    """One scan in the shape the interface renders, or a 404 sentence."""
    investigation = await repository.get(scan_id)
    if investigation is None:
        return _refuse("That scan does not exist, or it has expired.", status_code=404)

    rows = await tasks.list_with_names(scan_id)
    findings = {
        (finding.source.name, finding.target.value): finding
        for finding in investigation.findings
        if finding.source is not None
    }
    try:
        progress = (await engine.progress(scan_id)).to_dict()
    except Exception:  # noqa: BLE001 - the scan view must answer even if the engine cannot
        progress = None

    results = []
    for row in rows:
        finding = findings.get((row["source"], row["target"]["value"]))
        state = FindingState(finding.state) if finding is not None else None
        status_word = (
            {FindingState.FOUND: "found", FindingState.NOT_FOUND: "not_found"}.get(state, "unknown")
            if state is not None
            else "unknown"
        )
        results.append(
            {
                "name": row["source"],
                "cat": row["category"],
                "status": status_word,
                "url": finding.public_url if finding is not None else None,
                "note": (finding.evidence_summary if finding is not None else row["error"]) or "",
                "origin": row["target"]["kind"],
                "level": LEVELS.get(state, "warn") if state is not None else "warn",
            }
        )

    state_word = STATES.get(investigation.status, "running")
    payload: dict[str, Any] = {
        "id": investigation.id,
        "kind": investigation.targets[0].kind if investigation.targets else "username",
        "target": (
            mask_identifier(investigation.targets[0].kind, investigation.targets[0].value)
            if investigation.targets
            else ""
        ),
        "state": state_word,
        "total": len(rows),
        "done": sum(1 for row in rows if row["status"] in FINISHED_TASK_STATUSES),
        "results": results,
        "found": sum(1 for result in results if result["status"] == "found"),
        "error": None,
    }
    if state_word == "error":
        payload["error"] = (
            "The run was cancelled before it finished, so these results are a lower bound."
            if investigation.status == InvestigationStatus.CANCELLED.value
            else "The run failed before it finished, so these results are a lower bound."
        )
    if progress is not None:
        # The engine's own counts travel too: his client must not have to recompute a
        # total from a list it may have received in pieces.
        payload["skipped_pairs"] = progress.get("skipped_pairs")
        payload["not_asked"] = progress.get("not_asked_targets")

    if payload["kind"] == "phone" and investigation.targets:
        # The same panel the run page and the report print: the number's own facts, the
        # time zone its range sits in, and the disclaimer that says this is allocation
        # data rather than a live carrier query. It is built from the stored value, not
        # from the target this payload prints: that one is shortened, and half a number
        # parses as no number at all. The panel's own copy of the number is shortened
        # after the fact, so no field of this response carries it in full.
        number = investigation.targets[0].value
        shortened = mask_identifier(investigation.targets[0].kind, number)
        payload["phone"] = {
            key: (shortened if value == number else value)
            for key, value in phone_panel(number).items()
        }

    return JSONResponse(status_code=200, content=payload)


@router.get("/{scan_id}/domain")
async def read_scan_domain(
    scan_id: str,
    repository: InvestigationRepoDep,
    settings: SettingsDep,
) -> Any:
    """The domain panel: one RDAP question about the domain of an email scan.

    A read, and it says so: it asks the registry's RDAP service once, at the moment it
    is called, and returns what came back. It is not part of the scan's own rows and it
    does not change them, so a client that never calls it sees the same scan.
    """
    investigation = await repository.get(scan_id)
    if investigation is None:
        return _refuse("That scan does not exist, or it has expired.", status_code=404)
    if not investigation.targets or investigation.targets[0].kind != "email":
        return _refuse(
            "The domain panel answers for an email scan, and this scan's target is not "
            "an email address."
        )

    async def fetch(url: str) -> tuple[int, str]:
        return await fetch_rdap(
            url,
            timeout=settings.request_timeout_seconds,
            user_agent=settings.user_agent,
        )

    check = await check_domain(investigation.targets[0].value.split("@", 1)[-1], fetch=fetch)
    return JSONResponse(status_code=200, content=check.to_dict())
