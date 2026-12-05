"""Cover, Section 1, Section 2 and Section 3 of the Phase 1.1 report."""

from __future__ import annotations

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (Flowable, KeepTogether, NextPageTemplate, PageBreak,
                                Paragraph, Spacer, Table, TableStyle)

from p11_helpers import git_head, graph_only, read, tracked_count, wrap
from rpt_common import (ACCENT, BG_SOFT, BULLETS, CODE, CONTENT_W, CYAN, Callout, H1, H2, H3,
                        HRule, LINE, MARGIN, NAVY, NAVY_SOFT, P, PAGE_H, PAGE_W, S, SP, TBL)


def cover_bg(canv, doc):
    canv.saveState()
    canv.setFillColor(NAVY)
    canv.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    canv.setFillColor(NAVY_SOFT)
    canv.rect(0, PAGE_H - 92 * mm, PAGE_W, 92 * mm, stroke=0, fill=1)
    canv.setFillColor(ACCENT)
    canv.rect(0, PAGE_H - 93 * mm, PAGE_W, 1.1 * mm, stroke=0, fill=1)
    canv.setStrokeColor(colors.HexColor("#1D3A5F"))
    canv.setLineWidth(0.6)
    for i in range(14):
        x = PAGE_W - 120 + i * 9
        canv.line(x, 0, x + 70, PAGE_H * 0.42)
    canv.setFillColor(CYAN)
    canv.rect(MARGIN, PAGE_H - 40 * mm, 26 * mm, 1.2 * mm, stroke=0, fill=1)
    canv.setFont("Helvetica-Bold", 8.4)
    canv.setFillColor(colors.HexColor("#8FB6D8"))
    canv.drawString(MARGIN, PAGE_H - 33 * mm, "ACADEMIC SOFTWARE ENGINEERING PROJECT  /  PHASE 1.1 REPORT")
    canv.setFont("Helvetica", 7.6)
    canv.drawString(MARGIN, 16 * mm,
                    "Prepared for the external technical reviewer. Contains no credentials, secrets or personal data.")
    canv.restoreState()


def cover():
    head, _ = git_head()
    out = [Spacer(1, 30 * mm)]
    out.append(Paragraph("TRACE OSINT", S["title"]))
    out.append(Spacer(1, 3 * mm))
    out.append(Paragraph("Digital Footprint Intelligence Platform", S["subtitle"]))
    out.append(Spacer(1, 2 * mm))
    out.append(Paragraph("Phase 1.1 Report: Independent Code Audit and Required Corrections", S["subtitle"]))
    out.append(Spacer(1, 14 * mm))
    meta = [
        ("Phase", "1.1 - corrections required before Phase 2"),
        ("Completion status", "COMPLETE - Tasks 1 to 7 executed, nothing from Phase 2 started"),
        ("Test state", "59 tests, 0 failures, 1 external warning"),
        ("Report version", "1.1"),
        ("Date", "5 December 2026"),
        ("Git", f"branch main; Phase 1 baseline 58dc2c3, corrections in {head}"),
        ("Runtime", "CPython 3.12.16 in .venv, FastAPI 0.165.1, SQLAlchemy 2.1.10, Alembic 1.16.5, SQLite"),
        ("Distribution", "External technical reviewer, via project owner"),
    ]
    rows = [[Paragraph(f"<font color='#8FB6D8'>{k}</font>", S["covermeta"]),
             Paragraph(f"<font color='#FFFFFF'>{v}</font>", S["covermeta"])] for k, v in meta]
    table = Table(rows, colWidths=[38 * mm, CONTENT_W - 38 * mm], hAlign="LEFT")
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LINEBELOW", (0, 0), (-1, -1), 0.35, colors.HexColor("#22456B")),
                               ("TOPPADDING", (0, 0), (-1, -1), 4),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    out.append(table)
    out.append(Spacer(1, 10 * mm))
    out.append(Paragraph(
        "<font color='#FFFFFF'><b>What this report answers.</b></font> <font color='#C9DCEE'>The review found that "
        "request handling read a process-wide settings cache instead of the settings the application was built with, "
        "so an application configured with a target cap of 2 still enforced 5 and a phone number was always parsed "
        "with the process default region. Both are fixed, and both are now pinned by tests that fail against the "
        "Phase 1 code. Alembic is in place on the async engine with two reviewed migrations, a database created "
        "before Alembic existed is adopted without losing a row, and the transaction that stores a request now "
        "commits before the response is sent. Every claim below is followed by the command that produced it.</font>",
        S["covermeta"]))
    out.append(NextPageTemplate("main"))
    out.append(PageBreak())
    return out


def section1():
    head, subject = git_head()
    out = [H1(1, "Phase information")]
    out.append(TBL([
        ["Field", "Value"],
        ["Phase number", "1.1 (corrections to Phase 1)"],
        ["Directive", "Independent Code Audit and Required Corrections - 7 tasks, mandatory stop before Phase 2"],
        ["Completion status", "<b>COMPLETE</b> - every task answered in Sections 3 to 9, with the output that proves it."],
        ["Phase 2 status", "<b>Not started.</b> No engine, scanner, analyser, dashboard or report code was added."],
        ["Baseline under review", "Phase 1 commit 58dc2c3 (the snapshot the reviewer inspected)"],
        ["Corrections committed", f"{head} - {subject}"],
        ["Tests", "59 tests, 0 failures, 1 warning from a third-party dependency (Section 7)"],
        ["Working directory", "/downloads/trace-osint"],
        ["Tracked files", f"{tracked_count()}"],
        ["Report version", "1.1, 5 December 2026"],
    ], [42 * mm, CONTENT_W - 42 * mm]))
    out.append(SP(6))
    out.append(Callout(
        "<b>How to read this report.</b> Section 2 states the defect in the reviewer's terms and shows the exact code "
        "that caused it. Section 3 is Task 1, Section 4 is Task 2, Section 5 is Task 3, Section 6 is Task 4, Section 7 "
        "is Task 5, Section 8 is Task 6 and Section 9 is Task 7 - in the order the directive lists them. Section 10 "
        "lists what is still imperfect and what the next phase would be. Raw output is reproduced verbatim in "
        "monospace blocks; the evidence files themselves travel with the snapshot in <font name='Courier'>"
        "phase11-evidence/</font>.", CONTENT_W))
    out.append(SP(4))
    return out


def section2():
    out = [H1(2, "The defect")]
    out.append(P("The review's finding was specific: request-handling and validation code called the globally cached "
                 "<font name='Courier'>get_settings()</font> instead of using the <font name='Courier'>Settings</font> "
                 "instance passed to <font name='Courier'>create_app(settings)</font>. The Phase 1 report claimed the "
                 "opposite - that a test could pass its own settings and get an independent application - so the "
                 "claim was wrong for the two decisions that matter to a caller: how many targets are allowed, and "
                 "which region a national phone number belongs to."))

    out.append(H2("2.1  Where the global was read"))
    out.append(P("Two places, both on the request path:"))
    out.append(CODE(wrap("""# app/api/deps.py  (Phase 1, commit 58dc2c3)
SettingsDep = Annotated[Settings, Depends(get_settings)]
#                                     ^^^^^^^^^^^^ the process-wide cached object,
#                                     not the one create_app() was given""")))

    out.append(CODE(wrap("""# app/api/schemas.py  (Phase 1) - inside a Pydantic field validator
@field_validator("value", mode="after")
@classmethod
def _normalise(cls, value: str, info: ValidationInfo) -> str:
    kind = info.data.get("kind")
    if kind is None:
        return value
    settings = get_settings()                 # process cache, again
    return normalise_for_kind(kind.value, value, settings.default_phone_region)""")))

    out.append(P("<font name='Courier'>create_app(settings)</font> did use its argument for the app name, the API "
                 "prefix, the request-id header and the database URL, which is why the defect was easy to miss: most "
                 "of the application was instance-configured. The two input rules were not."))

    out.append(H2("2.2  What it cost, measured"))
    out.append(P("Both symptoms were reproduced against the Phase 1 code with the new tests from Task 2. The command "
                 "and its output are in <font name='Courier'>phase11-evidence/16_baseline_counterfactual.txt</font>:"))
    out.append(CODE(wrap("""$ git worktree add /tmp/p11-baseline 58dc2c3
$ cp tests/test_settings_isolation.py tests/test_transactions.py /tmp/p11-baseline/tests/
$ cd /tmp/p11-baseline
$ python -m pytest -q tests/test_settings_isolation.py \
      tests/test_transactions.py

FAILED tests/test_settings_isolation.py::test_a_target_cap_is_read_from_the_application
FAILED tests/test_settings_isolation.py::test_b_phone_region_is_read_from_the_application
FAILED tests/test_settings_isolation.py::test_c_two_applications_do_not_leak_configuration
FAILED tests/test_settings_isolation.py::test_request_handling_never_reads_the_process_settings
FAILED tests/test_transactions.py::test_a_failed_commit_returns_500_and_stores_nothing
5 failed, 1 passed, 1 warning in 0.18s""")))

    out.append(TBL([
        ["Configured on the application", "What actually happened", "Consequence for a caller"],
        ["<font name='Courier'>max_targets_per_<br/>investigation</font> = 2",
         "The global cache returned 5, so three targets were accepted with <font name='Courier'>201</font>.",
         "A per-deployment limit silently did nothing. This is the failure a reviewer cannot see from the outside."],
        ["<font name='Courier'>default_phone_region=\"US\"</font>",
         "The number was parsed as Egyptian, so <font name='Courier'>4152678901</font> was rejected with <font name='Courier'>422</font>.",
         "A valid number for the deployment's region was refused, with a message blaming the caller."],
        ["Two applications in one process",
         "Both answered with whichever settings the process cache held first.",
         "Tests and any future multi-tenant use could not trust their own configuration."],
    ], [52 * mm, 58 * mm, CONTENT_W - 110 * mm]))
    out.append(SP(4))

    out.append(H2("2.3  Why the Phase 1 suite did not catch it"))
    out.append(P("Every application in the Phase 1 tests was built from a fixture whose settings matched the process "
                 "defaults: cap 5, region EG. When the instance settings and the global settings agree, reading the "
                 "wrong one is invisible. The correction therefore is not only the code change but a test that makes "
                 "the two disagree on purpose - which is exactly what Task 2 asked for."))
    out.append(SP(2))
    return out


def section3():
    out = [H1(3, "Task 1 - settings injection")]
    out.append(P("Settings now belong to the application instance and travel with it. Nothing on a request path can "
                 "reach the process cache, and the two rules that depend on configuration take the settings object "
                 "as an argument."))

    out.append(H2("3.1  The shape of the fix"))
    out.append(CODE(wrap("""create_app(settings)
    app.state.settings = settings            # per instance
        |
        +-- app.api.deps.get_app_settings(request)      -> request.app.state.settings
        |       used by: SettingsDep (health, investigations)
        |
        +-- app.api.validation.normalise_targets(targets, settings)
                uses: settings.default_phone_region, duplicate detection after normalisation
        |
        +-- app.core.config.get_settings()      composition root only (module-level app = create_app())""")))

    out.append(H2("3.2  The code that changed"))
    out.append(P("The settings dependency reads application state:"))
    out.append(CODE(wrap("""# app/api/deps.py
def get_app_settings(request: Request) -> Settings:
    \"\"\"Settings belonging to the application instance serving this request.

    Reading from app.state instead of the process-wide cache is what keeps
    two applications in one process independent: each carries the settings it
    was built with.
    \"\"\"
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_app_settings)]""")))

    out.append(P("The factory stores the object once, where the dependency can find it:"))
    out.append(CODE(wrap("""# app/main.py, inside create_app()
app.add_middleware(RequestContextMiddleware, header_name=resolved.request_id_header)
# The settings object travels with the application instance. Dependencies and
# request-time validation read it from here, never from the process cache, so
# two applications built with different settings cannot see each other's.
app.state.settings = resolved""")))

    out.append(P("Validation that needs configuration moved out of the Pydantic model into one function that takes "
                 "the settings as an argument:"))
    validation_source = read("../app/api/validation.py")
    out.append(CODE(wrap(validation_source[validation_source.index("def normalise_targets"):])))

    out.append(P("The request model now describes shape only, so it validates identically for every instance:"))
    out.append(CODE(wrap("""# app/api/schemas.py
class TargetIn(BaseModel):
    \"\"\"One identifier submitted for investigation.

    The value is kept as sent. Canonicalisation needs the application's
    configured phone region, so it happens in app.api.validation.normalise_targets
    rather than in a validator here.
    \"\"\"
    model_config = ConfigDict(extra="forbid")
    kind: TargetKind = Field(description="username, email or phone")
    value: str = Field(min_length=1, max_length=254, description="The raw identifier")""")))

    out.append(P("The router passes the instance settings through, and keeps the documented <font name='Courier'>400"
                 "</font> for a request that is valid but not allowed:"))
    out.append(CODE(wrap("""# app/api/routers/investigations.py
async def create_investigation(
    payload: InvestigationCreate,
    repository: InvestigationRepoDep,
    settings: SettingsDep,                 # this application's settings
) -> InvestigationDetailOut:
    if len(payload.targets) > settings.max_targets_per_investigation:
        raise BadRequestError(
            f"at most {settings.max_targets_per_investigation} targets are allowed per investigation",
            details={"max_targets": settings.max_targets_per_investigation},
        )
    specs = normalise_targets(payload.targets, settings)""")))

    out.append(H2("3.3  Validation now happens in two stages"))
    out.append(P("Shape is checked where it needs no configuration; meaning is checked where the configuration is "
                 "available. Both stages answer with the same envelope and the same <font name='Courier'>"
                 "details[].field</font> paths, so a caller cannot tell them apart - the Phase 1 error contract is "
                 "unchanged."))
    out.append(TBL([
        ["Stage", "Where", "Needs settings", "Example rejection"],
        ["Shape", "<font name='Courier'>app/api/schemas.py</font> (Pydantic)", "No",
         "unknown kind, empty list, extra field, value longer than 254 characters"],
        ["Meaning", "<font name='Courier'>app/api/validation.py</font>", "Yes",
         "invalid username, phone for the wrong region, duplicate after normalisation"],
    ], [20 * mm, 52 * mm, 22 * mm, CONTENT_W - 94 * mm]))
    out.append(SP(3))
    out.append(P("One behaviour improved as a side effect: duplicates are now detected <i>after</i> normalisation, so "
                 "<font name='Courier'>@Torvalds</font> and <font name='Courier'>Torvalds</font> in one request are "
                 "reported as the same target instead of being stored twice. The message names both positions: "
                 "<font name='Courier'>duplicate target: username Torvalds (also submitted as targets.0.value)</font>. "
                 "The new <font name='Courier'>ValidationFailedError</font> in <font name='Courier'>app/core/errors.py"
                 "</font> produces that 422 with the same body shape as a framework validation error."))

    out.append(H2("3.4  No circular imports"))
    out.append(P("The new module is imported by the router and imports nothing from the request layer. The graph is "
                 "checked mechanically rather than by eye:"))
    out.append(CODE(wrap(graph_only(read("17_import_graph.txt")))))
    out.append(SP(2))

    out.append(H2("3.5  Audit: the request layer cannot reach the global"))
    out.append(CODE(wrap(read("09_global_settings_audit.txt"))))
    out.append(P("The only remaining references are the definition itself and the composition root in <font "
                 "name='Courier'>app/main.py</font>. <font name='Courier'>app/api/</font> - everything that runs per "
                 "request - contains none.", "small"))

    out.append(H2("3.6  The directive's six requirements, answered"))
    out.append(TBL([
        ["Requirement", "Where it is satisfied"],
        ["1. Each application instance uses its own Settings instance",
         "<font name='Courier'>create_app(settings)</font> stores <font name='Courier'>app.state.settings</font>; "
         "<font name='Courier'>Settings</font> is frozen, so it cannot be mutated under a running app."],
        ["2. Settings available through application state or equivalent",
         "<font name='Courier'>app.state.settings</font>, read by <font name='Courier'>get_app_settings</font>."],
        ["3. Dependencies retrieve the settings of the current instance",
         "<font name='Courier'>SettingsDep = Annotated[Settings, Depends(get_app_settings)]</font>, used by both routers."],
        ["4. No hidden global access from request-specific validation",
         "<font name='Courier'>app/api/schemas.py</font> no longer imports <font name='Courier'>get_settings</font>; "
         "validation moved to <font name='Courier'>app/api/validation.py</font> which takes the object as an argument."],
        ["5. Phone normalisation uses the configured region",
         "<font name='Courier'>normalise_targets</font> passes <font name='Courier'>settings.default_phone_region</font> "
         "to <font name='Courier'>normalise_for_kind</font>; proved by Test B."],
        ["6. The target cap uses the active application's configuration",
         "The router compares against <font name='Courier'>settings.max_targets_per_investigation</font> from the "
         "instance; proved by Test A."],
        ["No circular imports introduced",
         "Import graph is acyclic (Section 3.4); <font name='Courier'>import app.main</font> succeeds."],
    ], [62 * mm, CONTENT_W - 62 * mm]))
    out.append(SP(4))
    return out
