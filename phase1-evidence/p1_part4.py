"""Sections 9-11 and appendices for the Phase 1 report."""
from pathlib import Path

from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, Spacer
from rpt_common import S, P, H1, H2, H3, SP, BULLETS, TBL, CODE, Callout, CONTENT_W

EVID = Path("/downloads/trace-osint/phase1-evidence")


def _wrap(text: str, width: int = 106) -> str:
    """Hard-wrap long lines so monospace blocks never run past the margin.

    Preformatted does not wrap; without this, long JSON lines are clipped at
    the right edge of the page instead of being readable.
    """
    lines: list[str] = []
    for line in text.splitlines():
        while len(line) > width:
            lines.append(line[:width])
            line = "    " + line[width:]
        lines.append(line)
    return "\n".join(lines)


def _read(name: str, limit: int | None = None) -> str:
    try:
        text = (EVID / name).read_text()
    except OSError:
        return "(evidence file missing)"
    if limit is not None and len(text) > limit:
        return text[:limit] + "\n... (truncated; full file in phase1-evidence/)"
    return text


def section9():
    out = [H1(9, "Requirements Coverage")]
    out.append(P("The Phase 1 directive has eight numbered requirement blocks. Each is answered with the artefact that "
                 "satisfies it and the evidence that it works."))
    out.append(TBL([
        ["Directive item", "Status", "Where it lives", "Evidence"],
        ["1. Project structure, real modules, type hints, docstrings, git", "<b>Done</b>", "app/api, app/core, app/db, tests, docs, scripts; commit 58dc2c3", "Section 3 file table; every module opens with a docstring used verbatim in that table"],
        ["2. Configuration: settings, .env, .env.example, concurrency, timeouts, retry, database URL, logging", "<b>Done</b>", "app/core/config.py, .env.example", "Section 2.2; startup rejects invalid combinations"],
        ["3. Structured logging, request ids, consistent errors, typed exceptions, five states", "<b>Done</b>", "app/core/logging.py, errors.py, states.py, app/api/middleware.py", "Section 2.3 log sample; Section 7 error bodies carry the same request id as the log"],
        ["4. FastAPI factory, lifespan, four endpoints, Pydantic validation", "<b>Done</b>", "app/main.py, app/api/routers, app/api/schemas.py", "Criteria 1-6 with real HTTP output"],
        ["5. SQLAlchemy 2 async, four models, init, sessions, relationships, repositories, eager loading", "<b>Done</b>", "app/db/", "Section 2.5; repository tests including the explicit lazy='raise' error"],
        ["6. Tests for inputs, health, creation, retrieval, persistence, errors", "<b>Done</b>", "tests/ (49 tests)", "Section 6 and Appendix C"],
        ["7. Preserve reviewer decisions A-E", "<b>Done</b>", "docs/decisions.md; enforced in states.py, identifiers.py, config.py", "Section 11.2 maps each decision to its enforcement point"],
        ["8. Acceptance criteria 1-10", "<b>Done</b>", "-", "Section 7, one subsection per criterion"],
    ], [50 * mm, 16 * mm, 52 * mm, CONTENT_W - 118 * mm]))
    out.append(SP(3))
    out.append(P("Nothing in Phases 2 to 10 is claimed here. The scanner, analysers, aggregation, dashboard and reports "
                 "remain unbuilt, and the application says so in its own description string and README.", "small"))
    out.append(SP(4))
    return out


def section10():
    out = [H1(10, "Next Phase")]
    out.append(P("<b>Proposed Phase 2 - Asynchronous Investigation Engine. Not started.</b>"))
    out.append(H2("10.1  Scope proposed for Phase 2"))
    out.extend(BULLETS([
        "An <font name='Courier'>app/engine</font> package with a session factory for aiohttp, a global semaphore plus "
        "per-host limiter, request and connect timeouts, a byte-capped body reader and a retry policy with jitter, all "
        "driven by the settings already defined in Phase 1.",
        "An <font name='Courier'>InvestigationManager</font> that owns the run lifecycle: start, progress, cancel, and "
        "the status transitions pending to running to completed, failed or cancelled.",
        "An in-process event bus and a progress accounting model, with unit tests against a local aiohttp test server "
        "that returns scripted status codes and bodies, including a slow endpoint and a connection failure.",
        "Proof that one failing source cannot abort a run: a test where three sources are configured, one raises, and "
        "the run still completes with an ERROR finding and two others recorded.",
        "No real platform yet: Phase 2 is engine mechanics, Phase 3 is the first real sources.",
    ]))
    out.append(H2("10.2  Acceptance criteria proposed for Phase 2"))
    out.extend(BULLETS([
        "A run against the local test server completes inside the configured timeout with bounded concurrency, "
        "demonstrated by request timestamps showing the limit was respected.",
        "Cancellation stops in-flight requests and leaves the investigation in <font name='Courier'>cancelled</font> "
        "with partial findings preserved.",
        "Retry behaviour is visible in the test server's request log: two attempts for a 503, none for a 404.",
        "The five states are produced by the engine in a test, and a 404 from a scripted source still produces UNKNOWN "
        "unless a platform rule says otherwise.",
        "Full suite green, including the Phase 1 tests, which must not be weakened to accommodate the engine.",
    ]))
    out.append(H2("10.3  What Phase 2 will not do"))
    out.append(P("No real platform definitions, no email or phone analysis, no dashboard, no reports. Those stay with "
                 "their phases so each report can be reviewed on its own."))
    out.append(SP(4))
    return out


def section11():
    out = [H1(11, "Reviewer Handoff")]
    out.append(H2("11.1  State of the work"))
    out.append(P("A working backend with four endpoints, four tables, typed configuration, structured logs, one error "
                 "contract, the five result states and 49 passing tests. It runs from "
                 "<font name='Courier'>.venv/bin/python -m uvicorn app.main:app</font> on a single worker. No scanner "
                 "exists, so no finding can be produced or fabricated; the only writes are investigations and their "
                 "validated targets."))
    out.append(H2("11.2  Where the reviewer decisions are enforced"))
    out.append(TBL([
        ["Decision", "Enforcement point", "Test that proves it"],
        ["A. Platform verification needs known-existing and known-nonexistent cases", "No platform definition exists yet; <font name='Courier'>classify_transport_status</font> refuses to return NOT_FOUND from a bare status", "test_states.py, nine status codes"],
        ["B. Offline phone metadata is not live verification", "<font name='Courier'>describe_number()</font> returns a mandatory disclaimer field", "test_target_validation.py asserts the disclaimer text"],
        ["C. Confidence is evidence quality, not identity probability", "<font name='Courier'>CONFIDENCE_SEMANTICS</font> used as the schema field description", "test_states.py asserts the wording"],
        ["D. Respect source policies and rate limits", "Concurrency, per-host and retry settings validated at startup", "Config validators; engine consumes them in Phase 2"],
        ["E. No unauthorised discovery or bypass", "No such code path exists; 401/403 map to UNKNOWN", "test_states.py"],
    ], [46 * mm, 72 * mm, CONTENT_W - 118 * mm]))
    out.append(SP(3))
    out.append(H2("11.3  Reproducing this phase"))
    out.append(CODE("""cd /downloads/trace-osint
uv venv --python 3.12 .venv
uv pip install --python ./.venv/bin/python -r requirements-dev.txt
cp .env.example .env
./.venv/bin/python -m pytest -q                      # expect: 49 passed
./scripts/capture_evidence.sh                        # expect: evidence captured in phase1-evidence
./.venv/bin/python -m uvicorn app.main:app --port 8000   # then open http://127.0.0.1:8000/docs"""))
    out.append(H2("11.4  Open questions for the reviewer"))
    out.extend(BULLETS([
        "Should findings become readable through the API in Phase 2 (so the engine's output is visible end to end), or "
        "stay internal until the first real platform exists in Phase 3?",
        "Is the default cap of five targets per investigation appropriate, or should it be lower for a demonstration?",
        "Does the reviewer want database migrations introduced earlier than Phase 6, given the schema will change when "
        "the engine lands?",
        "Is a single-worker deployment acceptable for the final demonstration, or should the progress transport be "
        "designed for more than one process from the start?",
    ]))
    out.append(SP(3))
    out.append(Callout("<b>Work stops here.</b> Phase 2 has not been started, no engine file exists, and the suite is "
                       "green at commit 58dc2c3.", CONTENT_W))
    return out


def appendix_a():
    out = [PageBreak(), H1("Appendix A", "Server log from the acceptance run")]
    out.append(P("Structured JSON log written while the acceptance script ran. The excerpt ends where the file "
                 "continues; the full file is <font name='Courier'>phase1-evidence/server.log</font>."))
    out.append(CODE(_wrap(_read("server.log", 2600))))
    out.append(SP(4))
    return out


def appendix_b():
    out = [PageBreak(), H1("Appendix B", "Tracked files at commit 58dc2c3")]
    out.append(P("Output of <font name='Courier'>git ls-files</font>: 62 files, including the Phase 0 evidence kept as "
                 "history. The virtual environment, databases and .env are ignored."))
    files = _read("13_tracked_files.txt").splitlines()
    rows = [["File", "File"]]
    half = (len(files) + 1) // 2
    for index in range(half):
        left = f"<font name='Courier' size='7.2'>{files[index]}</font>"
        right = (f"<font name='Courier' size='7.2'>{files[index + half]}</font>"
                 if index + half < len(files) else "")
        rows.append([left, right])
    out.append(TBL(rows, [CONTENT_W / 2, CONTENT_W / 2]))
    out.append(SP(4))
    return out


def appendix_c():
    out = [PageBreak(), H1("Appendix C", "Full test output")]
    out.append(P("Verbatim <font name='Courier'>pytest -q</font> output from the final run."))
    out.append(CODE(_wrap(_read("11_pytest.txt", 3000))))
    out.append(SP(6))
    out.append(Callout("<b>End of Phase 1 report.</b> Awaiting reviewer approval before Phase 2.", CONTENT_W))
    return out
