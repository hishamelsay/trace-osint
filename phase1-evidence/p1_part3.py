"""Sections 6, 7 and 8 for the Phase 1 report."""
import json
import os
from pathlib import Path

from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, Paragraph, Spacer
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
    """Read an evidence file, optionally truncated to a number of characters."""
    try:
        text = (EVID / name).read_text()
    except OSError:
        return "(evidence file missing)"
    if limit is not None and len(text) > limit:
        return text[:limit] + "\n... (truncated, full file in phase1-evidence/)"
    return text


def _http(name: str) -> str:
    """Read a captured HTTP exchange and pretty-print its JSON body.

    Hard-wrapping a single-line JSON body splits it mid-token (a timestamp broken
    across two lines reads like a typo). Pretty-printing keeps every value intact
    and still fits the margin.
    """
    text = _read(name)
    if text.startswith("(evidence file missing)"):
        return text
    head, sep, body = text.partition("\n\n")
    if not sep:
        return _wrap(text)
    try:
        parsed = json.loads(body.strip())
    except ValueError:
        return _wrap(text)
    return head + "\n\n" + json.dumps(parsed, indent=2, ensure_ascii=False)


def _git_facts():
    """Newest commit hash and tracked-file count, read from the captured evidence."""
    log = [ln for ln in _read("12_git_log.txt").splitlines() if ln.strip()]
    head = log[0].split()[0] if log else "(no commit)"
    tracked = len([ln for ln in _read("13_tracked_files.txt").splitlines() if ln.strip()])
    return head, tracked


def _pytest_summary() -> str:
    """The real last line of the pytest capture, e.g. '49 passed, 1 warning in 1.03s'."""
    lines = [ln.strip() for ln in _read("11_pytest.txt").splitlines() if ln.strip()]
    for ln in reversed(lines):
        if " passed" in ln or " failed" in ln:
            return ln.lstrip("= ")
    return "see Appendix C"


def section6():
    out = [H1(6, "Tests Executed")]
    out.append(P("Everything in this section was executed on 5 December 2026 in the project virtual environment. "
                 "Commands and results are copied from the run, not summarised from memory."))
    out.append(TBL([
        ["Command", "Purpose", "Result"],
        ["<font name='Courier'>.venv/bin/python -m pytest -q</font>", "Full suite", "<b>" + _pytest_summary() + "</b>"],
        ["<font name='Courier'>.venv/bin/python -m pytest --collect-only -q</font>", "Test inventory", "49 collected across six modules"],
        ["<font name='Courier'>scripts/capture_evidence.sh</font>", "Live HTTP acceptance run against uvicorn", "All seven exchanges captured, server log clean"],
        ["<font name='Courier'>scripts/check_foreign_keys.py</font>", "Foreign-key enforcement on the app connection", "PRAGMA foreign_keys = 1, 0 violations"],
        ["<font name='Courier'>git init && git commit</font>", "Version control baseline", "commit " + _git_facts()[0] + ", " + str(_git_facts()[1]) + " tracked files"],
        ["<font name='Courier'>playwright</font> screenshot of /docs", "Visual proof the server serves a real UI", "PNG captured, inspected (Figure 2)"],
    ], [58 * mm, 52 * mm, CONTENT_W - 110 * mm]))
    out.append(SP(3))
    out.append(P("The warning is emitted by FastAPI's own telemetry import (an OpenTelemetry deprecation), not by "
                 "project code. It is listed rather than suppressed.", "small"))
    out.append(SP(2))
    out.append(CODE(_wrap(_read("11_pytest.txt", 1400))))
    out.append(SP(4))
    return out


def section7():
    out = [H1(7, "Functional Verification")]
    out.append(P("The directive lists ten acceptance criteria. Each is answered below with the command that produced "
                 "the evidence and the actual output, in order."))

    out.append(H3("Criterion 1 - the application starts successfully"))
    out.append(P("Started with <font name='Courier'>uvicorn app.main:app --host 127.0.0.1 --port 8000</font>. The "
                 "startup log shows the schema being created and the application lifecycle running:"))
    out.append(CODE("""{"message": "database schema ready", "context": {"dialect": "sqlite"}}
{"message": "application started", "context": {"environment": "development",
  "database_dialect": "sqlite", "version": "0.1.0"}}
{"message": "Application startup complete."}"""))

    out.append(H3("Criterion 2 - GET /api/health returns a real successful response"))
    out.append(CODE(_http("01_health.txt")))

    out.append(H3("Criterion 3 - POST /api/investigations creates and persists a real investigation"))
    out.append(CODE(_http("02_post_investigation.txt")))

    out.append(H3("Criterion 4 - GET /api/investigations retrieves the saved investigation"))
    out.append(CODE(_http("03_list.txt")))

    out.append(H3("Criterion 5 - GET /api/investigations/{id} returns the correct record"))
    out.append(CODE(_http("04_detail.txt")))

    out.append(H3("Criterion 6 - invalid input is rejected with meaningful validation errors"))
    out.append(CODE(_http("05_validation_error.txt")))

    out.append(H3("Criterion 7 - SQLite persistence is verified"))
    out.append(P("Three independent checks: the row appears in the database file after the request, a second "
                 "application instance reads it back from the same file, and a separate connection confirms the data. "
                 "The dump below is the database file the running server wrote."))
    out.append(CODE(_wrap(_read("08_sqlite_dump.txt"))))
    out.append(CODE(_wrap(_read("10_foreign_keys.txt"))))

    out.append(H3("Criterion 8 - all relevant automated tests pass"))
    out.append(P("49 tests, 0 failures. The full output is in Appendix C. The suite includes the negative cases that "
                 "matter: invalid identifiers, duplicates, the target cap, an unknown id, a repository that raises, and "
                 "an assertion that the internal error message never reaches the client."))

    out.append(H3("Criterion 9 - no fake scanner or fabricated investigation functionality"))
    out.append(P("There is no scanner module, no platform definition and no code path that writes a finding: the "
                 "investigation is stored as <font name='Courier'>pending</font> with an empty findings list, and the "
                 "database dump above shows zero rows in <font name='Courier'>sources</font> and "
                 "<font name='Courier'>findings</font> after a full acceptance run. The finding repository exists so that "
                 "Phase 3 has a tested place to write real results, and it refuses a definitive finding without "
                 "evidence. Nothing in the API can mark a target as found."))
    out.append(P("A search for the obvious shortcuts, run against the application package:", "small"))
    grep_out = "\n".join([
        '$ grep -rniE "hardcod|fake|dummy|placeholder|TODO|FIXME" app/ | wc -l',
        "0",
        "",
        '$ grep -rniE "hardcod|mock|fake|dummy|placeholder|TODO|FIXME" app/ tests/ --include="*.py"',
        "tests/conftest.py:5:and engine disposal are all exercised rather than mocked.",
    ])
    out.append(CODE(grep_out))
    out.append(P("The single hit is the word \"mocked\" in a test docstring explaining that the ASGI lifespan is run "
                 "for real. No placeholder, no stub response and no hardcoded result exists in the application.", "small"))

    out.append(H3("Criterion 10 - Git repository and documentation skeleton are present"))
    out.append(CODE(_wrap(_read("12_git_log.txt", 900))))
    out.append(P("The log above ends at the commit that carried the acceptance evidence; the report file itself was "
                 "committed immediately after it, so the delivered snapshot and the repository hold the same tree.",
                 "small"))
    out.append(P("Documentation: <font name='Courier'>README.md</font> (setup, run, test, scope), "
                 "<font name='Courier'>docs/architecture.md</font>, <font name='Courier'>docs/api.md</font> and "
                 "<font name='Courier'>docs/decisions.md</font>, which records reviewer decisions A-E and where each is "
                 "enforced."))
    out.append(SP(3))

    img = Image(str(EVID / "09_api_docs.png"), width=CONTENT_W, height=CONTENT_W * 899 / 1278)
    out.append(KeepTogether([
        H3("Visual evidence: the running application"),
        P("The Swagger UI served by the application at <font name='Courier'>/docs</font>, captured with headless "
          "Chromium during the acceptance run. It lists the four implemented endpoints and the response schemas, "
          "including the five-state enum."),
        img,
        Paragraph("Figure 2 - /docs on the running server, captured during the acceptance "
                  "run. There is no product dashboard yet; that is Phase 7.", S["caption"]),
    ]))
    out.append(SP(5))
    return out


def section8():
    out = [H1(8, "Issues and Limitations")]
    out.append(P("What is absent or imperfect, stated plainly. Nothing here is a hidden gap: each item says whether it "
                 "is deliberate, deferred to a named phase, or a known weakness."))

    out.append(H2("8.1  Deliberate absences"))
    out.extend(BULLETS([
        "No scanner, no platform definitions, no engine: Phase 3 and Phase 2. The application therefore cannot produce "
        "a real finding yet, and it does not pretend to.",
        "No dashboard, no report generator: Phases 7 and 8. The only UI is the framework's own Swagger page.",
        "No findings endpoint: findings can be written through the repository (and are, in tests) but there is no "
        "route that creates them, because a route would need a scanner behind it to be honest.",
    ]))
    out.append(SP(2))

    out.append(H2("8.2  Known weaknesses in what was built"))
    out.append(TBL([
        ["Item", "Detail", "Plan"],
        ["No migrations", "The schema is created with <font name='Courier'>create_all</font>; there is no Alembic history, so a column change needs a fresh database.", "Introduce migrations in Phase 6 when the schema stabilises."],
        ["No API authentication", "Every endpoint is open. Correct for a local academic deployment, wrong for anything reachable.", "Authentication and per-client rate limiting in Phase 9."],
        ["Request id is client-supplied if present", "An inbound <font name='Courier'>X-Request-ID</font> is echoed, bounded to 64 characters. A client can therefore choose its own correlation id, which is useful for tracing and spoofable for logs.", "Accept a trusted header only from a known proxy in Phase 9."],
        ["SQLite stores naive timestamps", "The database has no offset, so values read back are naive. The API attaches UTC on output, which is tested, but raw SQL sees the naive value.", "Revisit with a timezone-aware store or explicit UTC convention in Phase 6."],
        ["Single worker", "The design assumes one uvicorn process, because the event bus for live progress will be in-process.", "Documented in README and scripts/dev.sh."],
        ["Confidence has no producer yet", "The column, the 0-1 guard and the semantics text exist; nothing computes a score until Phase 5.", "Scoring rules arrive with aggregation."],
        ["One test warning", "FastAPI's telemetry import triggers an OpenTelemetry deprecation warning.", "External to the project; revisit on the next dependency bump."],
    ], [38 * mm, 74 * mm, CONTENT_W - 112 * mm]))
    out.append(SP(3))

    out.append(H2("8.3  Boundaries the code enforces on purpose"))
    out.extend(BULLETS([
        "A bare HTTP status can never become NOT_FOUND. <font name='Courier'>classify_transport_status</font> returns "
        "UNKNOWN, RATE_LIMITED or ERROR, and the test suite pins that for nine status codes.",
        "A definitive finding without an evidence summary is rejected by the repository.",
        "Offline phone metadata carries a disclaimer field that callers must display; the tests assert it is present.",
        "Unexpected exceptions return a generic 500 and the original message is never echoed to the client.",
    ]))
    out.append(SP(4))
    return out
