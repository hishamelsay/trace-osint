"""Sections 8-11 and appendices."""
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer, PageBreak
from rpt_common import (S, P, H1, H2, H3, SP, BULLETS, TBL, CODE, Callout,
                        NAVY, ACCENT, MUTED, BG_SOFT, CONTENT_W)


def section8_issues():
    out = [H1(8, "Issues and Limitations")]
    out.append(P("Everything below is a real constraint found in this environment or in the sources the application "
                 "must use. None of it is a feature left unfinished: Phase 0 has no features by design."))

    out.append(H2("8.1  The system interpreter does not meet the stated requirement"))
    out.append(P("The system Python is 3.10.12; the directive requires 3.11 or newer. There is no root access and no "
                 "candidate for a 3.11 package, so a system upgrade is not possible. Resolution: a standalone CPython "
                 "3.12.16 build was provisioned with uv and the project venv was created from it. Consequence for the "
                 "reviewer: the project must be run through <font name='Courier'>.venv/bin/python</font>, and the README "
                 "will state the interpreter requirement explicitly. If the reviewer's machine has 3.11 or 3.12 "
                 "installed, the same requirements.txt will work there."))

    out.append(H2("8.2  Host resources limit concurrency"))
    out.append(P("One vCPU and about 1 GiB of RAM. Concurrent checks therefore default to 10 in flight with a ceiling of "
                 "25, and response bodies are read with a byte cap and discarded after marker extraction. A larger "
                 "default would not make the tool faster on this host; it would make timeouts and memory pressure more "
                 "likely. This is a documented configuration limit, not a hidden one."))

    out.append(H2("8.3  Platform-side limits, measured rather than assumed"))
    out.append(P("Section 7.1 is the evidence. Six of the ten probed platforms return a normal 200 response for a "
                 "username that cannot exist, three refuse this host's IP range outright, and one platform's URL "
                 "pattern no longer behaves as expected. Some platforms will therefore be reported as UNKNOWN, and some "
                 "will need a documented public API instead of page scraping. The application will say so in the UI and "
                 "in the report, because a false FOUND is worse than an honest UNKNOWN. Platforms whose behaviour cannot "
                 "be established will be shipped disabled with the reason recorded, rather than enabled and guessing."))

    out.append(H2("8.4  No external API keys, so email and phone depth is limited"))
    out.append(P("No commercial enrichment, reputation or breach-lookup keys exist for this project, and none will be "
                 "used without explicit authorisation from the owner. What remains fully functional: email syntax and "
                 "domain validation, MX/SPF/DMARC through DNS, public domain registration metadata through RDAP, public "
                 "avatar-presence as a documented indicator, and offline phone validation with region, carrier, line "
                 "type and time zone. What is not available: anything that would identify a person. Breach and leak "
                 "databases are prohibited by the directive and are not implemented."))

    out.append(H2("8.5  Two async database pitfalls found during the probe"))
    out.append(P("First, importing <font name='Courier'>sqlalchemy.ext.asyncio</font> raises "
                 "<font name='Courier'>ModuleNotFoundError: greenlet</font> unless the extras form is installed, so "
                 "requirements.txt pins <font name='Courier'>sqlalchemy[asyncio]</font>. Second, reading a lazily loaded "
                 "relationship after the async session had moved on raised "
                 "<font name='Courier'>MissingGreenlet</font>; the probe was corrected with "
                 "<font name='Courier'>selectinload</font>. Design rule for Phase 6: repository methods return fully "
                 "loaded objects, and no lazy relationship is traversed outside an awaited session context."))

    out.append(H2("8.6  Live progress assumes one process"))
    out.append(P("The event bus is in-process, so the application runs as a single uvicorn worker. That is correct for "
                 "an academic deployment and it is documented. Running multiple workers would need an external broker "
                 "and is deliberately out of scope; the risk is that a reviewer starts the app with "
                 "<font name='Courier'>--workers 4</font> and sees progress events only on one worker's clients. The "
                 "README will warn about this in the run instructions."))

    out.append(H2("8.7  No root, no package manager for system libraries"))
    out.append(P("There is no sudo, so no apt installs, no systemd unit, no Docker. Everything must run as an "
                 "unprivileged user from the venv. If a later phase needs a system library, the alternative is a "
                 "pure-Python dependency or a bundled wheel; that will be reported rather than worked around silently."))

    out.append(H2("8.8  The workspace may not survive between sessions"))
    out.append(P("This is a container. Nothing guarantees that <font name='Courier'>/downloads/trace-osint</font> is "
                 "still present when the next phase starts. Mitigation: the project is snapshotted as a compressed "
                 "archive with each phase report, the source of every artifact is listed in the report, and Phase 1 will "
                 "initialise git so history travels with the archive. This is the main operational risk for a "
                 "multi-phase build and the reviewer should know it exists."))

    out.append(H2("8.9  Report language and Arabic text"))
    out.append(P("PDF reports are generated in English, which is the working language for the technical review. Arabic "
                 "in ReportLab needs an embedded font with Arabic glyphs plus shaping and bidi handling; that is not "
                 "installed and was not half-implemented. If the reviewer wants an Arabic report variant, it becomes a "
                 "small, explicit task in Phase 8."))

    out.append(H2("8.10  Things the application will refuse to do"))
    out.append(P("Listed here so the reviewer does not read their absence as missing work: no CAPTCHA solving, no "
                 "authentication bypass, no scraping behind a login, no use of leaked or purchased databases, no "
                 "claim that a matching username proves a shared identity, and no transmission of a target's data to a "
                 "third-party service without the owner's explicit authorisation."))
    out.append(SP(4))
    return out


def section9_coverage():
    out = [H1(9, "Requirements Coverage")]
    out.append(P("Nine academic requirements from the directive, mapped to the phase that will implement them. At "
                 "Phase 0 every row is <b>designed, not implemented</b>; that is the honest state and it is the reason "
                 "this report claims no functional completeness."))
    rows = [
        ["#", "Requirement (directive section 1)", "Design status", "Implementation phase"],
        ["1", "Asynchronous Python framework using asyncio and aiohttp", "Designed: engine layer, bounded concurrency, session pool, retry, cancellation (2.3)", "Phase 2"],
        ["2", "Concurrent public username footprint checks across multiple sites", "Designed: fan-out over a declarative registry, error isolation (2.3, 2.4)", "Phase 3"],
        ["3", "Modular platform-specific checking mechanisms", "Designed: PlatformDefinition contract, strategy families (2.3)", "Phase 3"],
        ["4", "Email and phone identifier analysis from legitimate public sources", "Designed: DNS/RDAP and offline metadata; no private sources (2.3, 8.4)", "Phase 4"],
        ["5", "Web interface using Flask or FastAPI", "Designed: FastAPI, routers, Pydantic schemas; framework boots (7.2)", "Phase 1, extended Phase 7"],
        ["6", "Real-time investigation progress and results", "Designed: event bus plus SSE; transport proven in 7.2", "Phase 2, surfaced Phase 7"],
        ["7", "Consolidated HTML and PDF reports", "Designed: shared branding, twelve required sections; rendering path proven in 7.4", "Phase 8"],
        ["8", "Jinja2 templates and ReportLab", "Both installed and exercised in probe P8", "Phase 7 and Phase 8"],
        ["9", "Documentation, testing and professional demonstration", "Designed: docs set, unit and integration tests, demo script", "Phase 9 and Phase 10"],
    ]
    out.append(TBL(rows, [8 * mm, 56 * mm, CONTENT_W - 100 * mm, 36 * mm]))
    out.append(SP(4))
    out.append(P("Additional directive requirements that cut across phases: passive and authorised sources only, no "
                 "fabricated data, no hardcoded dashboard metrics, structured logging, type hints, input validation, and "
                 "a report after every phase with a stop. Each is written into the acceptance criteria of the roadmap in "
                 "2.5 rather than treated as a final polish step.", "small"))
    out.append(SP(4))
    return out


def section10_next():
    out = [H1(10, "Next Phase")]
    out.append(P("<b>Proposed Phase 1 - Project Structure and Backend Foundation. Not started.</b>"))
    out.append(H2("10.1  Scope proposed for Phase 1"))
    out.extend(BULLETS([
        "Create the package structure from 2.4 with real modules, not empty files: every module gets its "
        "responsibility, type hints and a docstring, and no module contains placeholder logic that pretends to work.",
        "Configuration through pydantic-settings with a checked-in .env.example and no secrets in code; settings for "
        "concurrency, timeouts, retry ceiling, database URL and logging level.",
        "Structured JSON logging with request identifiers, and a typed error hierarchy that maps failures to the five "
        "result states.",
        "FastAPI application factory with lifespan startup and shutdown, routers for health and investigations, and "
        "Pydantic schemas for target input validation (username, email, phone) with explicit rejection messages.",
        "Database foundation: SQLAlchemy 2 async models for investigations, targets, findings and sources, session "
        "management, and repository methods that eager-load relationships.",
        "A pytest harness with unit tests for input validation and the health route, and one integration test that "
        "round-trips an investigation record through SQLite. Green before the report is written.",
        "requirements.txt with pinned versions, .gitignore, README skeleton, git repository initialised with a first "
        "commit.",
    ]))
    out.append(H2("10.2  Acceptance criteria for the Phase 1 report"))
    out.extend(BULLETS([
        "<font name='Courier'>.venv/bin/python -m uvicorn app.main:app</font> starts without warnings and serves "
        "<font name='Courier'>/api/health</font>.",
        "<font name='Courier'>POST /api/investigations</font> validates and persists a target, and "
        "<font name='Courier'>GET /api/investigations</font> returns it from SQLite; both demonstrated with real "
        "request and response bodies in the report.",
        "Malformed usernames, emails and phone numbers are rejected with field-level messages, demonstrated with "
        "actual requests.",
        "<font name='Courier'>pytest -q</font> output pasted into the report with the real pass count.",
        "No dashboard page, scanner, analyser or report template yet; those stay out of Phase 1 on purpose.",
    ]))
    out.append(H2("10.3  What Phase 1 will not do"))
    out.append(P("No platform scanning, no email or phone analysis, no live progress streaming, no dashboard UI, no "
                 "report generation. Those are Phases 2 to 8. Phase 1 ends with a running, tested foundation and a "
                 "report, then stops for review."))
    out.append(SP(4))
    return out


def section11_handoff():
    out = [H1(11, "Reviewer Handoff")]
    out.append(P("A concise technical summary for a senior developer picking this up cold."))
    out.append(H2("11.1  State of the work"))
    out.append(P("Phase 0 only. The environment is inspected, a 3.11+ interpreter is provisioned, the full dependency "
                 "stack is installed and importable, nine capability probes have been executed with raw output kept, and "
                 "the architecture, module contract, roadmap and risk register are written. There is no application "
                 "code. Nothing has been deployed and no external service has received any data."))
    out.append(H2("11.2  Decisions a reviewer should agree with or overrule"))
    out.append(TBL([
        ["#", "Decision", "Why"],
        ["D1", "CPython 3.12.16 in a project venv, not the system 3.10.12", "The directive requires 3.11+; no root, so a standalone build is the only path."],
        ["D2", "Declarative platform registry with strategy families", "Measured evidence shows one checking strategy cannot cover these platforms; data-driven definitions keep the scanner small and auditable."],
        ["D3", "UNKNOWN as a first-class outcome, surfaced in UI and report", "Six of ten platforms returned 200 for a non-existent username; a binary found/not-found model would fabricate results."],
        ["D4", "In-process event bus with SSE and a single worker", "Simplest transport that satisfies real-time progress without adding a broker; proven in probe P6."],
        ["D5", "English report output", "Reviewer language and toolchain limits; Arabic is a separate, explicit task."],
        ["D6", "Optional, key-gated integrations that ship disabled", "No keys exist and none may be assumed; the fallback path must be the working path."],
    ], [10 * mm, 60 * mm, CONTENT_W - 70 * mm]))
    out.append(SP(5))
    out.append(H2("11.3  Open questions for the reviewer"))
    out.extend(BULLETS([
        "Is the proposed platform set acceptable, and should platforms that only answer through a public API be included "
        "with a key, or excluded for the academic demo?",
        "Should the dashboard and reports be English only, or is an Arabic interface expected for the demonstration?",
        "Are external API keys available for email or phone enrichment, or should the deliverable stay on the keyless "
        "path described in 8.4?",
        "Any institutional requirement on the report branding, cover page or citation format that Phase 8 must follow?",
    ]))
    out.append(H2("11.4  Reproducing this Phase 0 environment"))
    out.append(CODE("""# interpreter and stack
pip3 install --user uv
uv python install 3.12
cd /downloads/trace-osint
uv venv --python 3.12 .venv
uv pip install --python ./.venv/bin/python fastapi "uvicorn[standard]" aiohttp pydantic \\
    pydantic-settings "sqlalchemy[asyncio]" aiosqlite jinja2 reportlab dnspython phonenumbers \\
    python-dotenv pytest pytest-asyncio uvloop

# probes, in order
./.venv/bin/python phase0-evidence/probe_dns_phone.py
./.venv/bin/python phase0-evidence/probe_async_username.py
./.venv/bin/python phase0-evidence/probe_db.py
./.venv/bin/python phase0-evidence/probe_reporting.py
./.venv/bin/python phase0-evidence/probe_browser.py
./.venv/bin/python -m uvicorn probe_web_app:app --host 127.0.0.1 --port 8099   # run from phase0-evidence

# rebuild this report
./.venv/bin/python phase0-evidence/build_report.py"""))
    out.append(SP(4))
    out.append(Callout(
        "<b>Closing note.</b> Phase 0 is a measuring exercise, and its value is that the later phases will not be built "
        "on assumptions. The two findings that change the plan most are that the host interpreter is below the required "
        "version (fixed) and that public platforms cannot be trusted to answer honestly through status codes (designed "
        "for). Work stops here pending reviewer instructions.", CONTENT_W))
    return out
