"""Sections 2.4-2.7, 3, 4 and 5 for the Phase 1 report."""
import ast
import os
from pathlib import Path

from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer
from rpt_common import (S, P, H1, H2, H3, SP, BULLETS, TBL, CODE, Callout,
                        NAVY, ACCENT, MUTED, BG_SOFT, CONTENT_W)

ROOT = Path("/downloads/trace-osint")

MANUAL_PURPOSES = {
    "README.md": "Project overview, setup, run and test instructions, current scope",
    "pyproject.toml": "Project metadata and pytest configuration (asyncio mode, markers)",
    "requirements.txt": "Pinned runtime dependencies",
    "requirements-dev.txt": "Pinned test dependencies on top of the runtime set",
    ".env.example": "Every supported setting with safe defaults, no secrets",
    ".gitignore": "Excludes .venv, databases, .env and caches from version control",
    "docs/architecture.md": "Layers, packages, data model and async database rules",
    "docs/api.md": "Endpoint reference, validation rules and error codes",
    "docs/decisions.md": "Reviewer decisions A-E that bind later phases",
    "scripts/dev.sh": "Start the development server with a single worker",
    "scripts/capture_evidence.sh": "Reproduce every HTTP exchange in Section 7",
    "scripts/check_foreign_keys.py": "Prove the application connection enforces foreign keys",
    "tests/conftest.py": "Fixtures: isolated settings, application with lifespan, HTTP client, session",
}


def _docstring_line(path: Path) -> str:
    """Return the first line of a module docstring, or an empty string."""
    try:
        module = ast.parse(path.read_text())
    except SyntaxError:
        return ""
    doc = ast.get_docstring(module)
    if not doc:
        return ""
    return doc.strip().splitlines()[0].rstrip(".")


def _describe(path: Path) -> str:
    relative = str(path.relative_to(ROOT))
    if relative in MANUAL_PURPOSES:
        return MANUAL_PURPOSES[relative]
    if path.suffix == ".py":
        return _docstring_line(path) or "module"
    return ""


def _py_files():
    files = sorted(ROOT.joinpath("app").rglob("*.py")) + sorted(ROOT.joinpath("tests").rglob("*.py"))
    return files


def section2_rest():
    out = []
    out.append(H2("2.4  FastAPI foundation"))
    out.append(P("<font name='Courier'>create_app(settings)</font> builds the application from a settings object, "
                 "which is what makes it testable: a test passes its own settings pointing at a temporary database and "
                 "gets an independent application with its own engine. The lifespan creates the schema on startup and "
                 "disposes the engine on shutdown; both are visible in the server log reproduced in Appendix B."))
    out.append(TBL([
        ["Method", "Path", "Success", "Behaviour"],
        ["GET", "/api/health", "200", "Process status, version, environment, uptime and a real <font name='Courier'>SELECT 1</font> against the database. Returns 503 with <font name='Courier'>database_unavailable</font> if the probe fails."],
        ["POST", "/api/investigations", "201", "Validates and normalises 1-5 targets, persists the investigation and its targets, returns the stored record."],
        ["GET", "/api/investigations", "200", "Newest first, paginated with <font name='Courier'>limit</font> and <font name='Courier'>offset</font>, returns items plus total."],
        ["GET", "/api/investigations/{id}", "200", "The investigation with targets and findings, or a typed 404."],
    ], [14 * mm, 42 * mm, 16 * mm, CONTENT_W - 72 * mm]))
    out.append(SP(3))
    out.append(P("Input rules are enforced by Pydantic before any database work, and the stored value is the "
                 "normalised one. These three normalisations are from the real POST in Section 7:"))
    out.append(TBL([
        ["Kind", "Submitted", "Stored", "Rule"],
        ["username", "@Torvalds", "Torvalds", "Leading @ stripped, 3-32 characters, letters/digits/._-, must start and end alphanumeric"],
        ["email", "Person@Example.COM", "person@example.com", "Syntax and domain validated, lower-cased"],
        ["phone", "01001234567", "+201001234567", "Parsed with the configured default region, stored as E.164, must be a valid number"],
    ], [18 * mm, 38 * mm, 36 * mm, CONTENT_W - 92 * mm]))
    out.append(SP(4))

    out.append(H2("2.5  Database foundation"))
    out.append(P("Four tables with real relationships, created by SQLAlchemy 2 async metadata against SQLite through "
                 "aiosqlite. Findings are unique per target and source, so a repeated run cannot duplicate one."))
    out.append(CODE("""investigations 1 --- n targets 1 --- n findings n --- 1 sources

investigations  id (32-char hex), label, status, started_at, completed_at, notes,
                created_at, updated_at
targets         id, investigation_id -> investigations.id (CASCADE), kind, value,
                created_at, updated_at          UNIQUE(investigation_id, kind, value)
sources         id, name (UNIQUE), category, base_url, enabled, notes,
                created_at, updated_at
findings        id, investigation_id (CASCADE), target_id (CASCADE), source_id,
                state, verification_status, confidence, evidence_summary, public_url,
                collected_at, created_at, updated_at    UNIQUE(target_id, source_id)"""))
    out.append(P("Two rules keep this layer honest in async code. First, every relationship is declared "
                 "<font name='Courier'>lazy=\"raise\"</font>: a forgotten loader option produces an immediate, "
                 "explicit error naming the attribute instead of a <font name='Courier'>MissingGreenlet</font> later. "
                 "Second, repositories eager-load with <font name='Courier'>selectinload</font> everything the caller "
                 "will touch, so no route can trigger an implicit query. Both behaviours are asserted by tests, "
                 "including one that expects the explicit error."))
    out.append(P("Repository rules that protect the data: a definitive finding (FOUND or NOT_FOUND) must carry an "
                 "evidence summary; confidence must be between 0 and 1; infrastructure failures are storable but never "
                 "converted into a negative result. SQLite runs with <font name='Courier'>PRAGMA foreign_keys=ON</font> "
                 "on every application connection, verified separately because the default is off.", "small"))
    out.append(SP(4))

    out.append(H2("2.6  Automated tests"))
    out.append(P("49 tests across six modules, all passing in under a second. They cover the directive's list and the "
                 "cases that are easy to get wrong: normalisation, duplicate rejection, the 400 that is not a 422, a "
                 "second application instance reading the same file, and the repository guards."))
    out.append(TBL([
        ["Module", "Tests", "What it covers"],
        ["test_target_validation.py", "17", "Username, email and phone normalisation; invalid values with field detail; unknown kind; empty and duplicate target lists; extra fields; target cap; offline phone disclaimer"],
        ["test_states.py", "12", "Transport status never yields NOT_FOUND; findings versus infrastructure failures; confidence semantics"],
        ["test_health.py", "5", "Health payload and real database probe; request id echo; root payload; OpenAPI paths"],
        ["test_investigations.py", "5", "Create, get, paginated list, 404, and survival across a second application instance"],
        ["test_repositories.py", "5", "Eager loading; explicit lazy='raise' error; evidence and confidence guards; duplicate finding; cascade delete"],
        ["test_errors.py", "5", "Error envelope; per-field validation details; query validation; generic 500 with no internals; 405"],
    ], [40 * mm, 12 * mm, CONTENT_W - 52 * mm]))
    out.append(SP(4))

    out.append(H2("2.7  Packages deliberately not created"))
    out.append(P("The Phase 0 proposal listed more packages than Phase 1 needs. Creating them now would mean empty "
                 "files or, worse, stubs that appear to work, and the directive forbids both. They are absent, and the "
                 "diagram in Figure 1 shows them as absent."))
    out.append(TBL([
        ["Package", "Phase", "Why not now"],
        ["app/engine", "2", "Bounded concurrency, retry and cancellation need the sources they orchestrate"],
        ["app/scanners, app/platforms", "3", "Platform definitions must be probed against known-existing and known-nonexistent accounts first"],
        ["app/analyzers", "4", "Email and phone analysis depends on the findings schema being exercised by real sources"],
        ["app/integrations", "5", "Optional API clients need keys and availability probes"],
        ["app/aggregation", "5-6", "Confidence scoring needs findings to score"],
        ["app/reporting, app/templates, app/static", "7-8", "Dashboard and reports read data the scanners produce"],
    ], [52 * mm, 16 * mm, CONTENT_W - 68 * mm]))
    out.append(SP(4))
    return out


def section3():
    out = [H1(3, "Files Created")]
    out.append(P("Every file below was created in this phase inside <font name='Courier'>/downloads/trace-osint</font>. "
                 "Line counts are from the files as committed. Purposes for Python modules are the first line of each "
                 "module docstring, so this table cannot drift from the code."))
    rows = [["File", "Lines", "Purpose"]]
    total_lines = 0
    for path in _py_files():
        lines = len(path.read_text().splitlines())
        total_lines += lines
        rows.append([f"<font name='Courier' size='7.4'>{path.relative_to(ROOT)}</font>", str(lines), _describe(path)])
    out.append(TBL(rows, [56 * mm, 11 * mm, CONTENT_W - 67 * mm]))
    out.append(SP(3))
    out.append(P(f"<b>{len(_py_files())} Python files, {total_lines} lines</b> across application and tests. The "
                 "non-Python files created in this phase:", "small"))
    others = [
        ("README.md", "Project overview, setup, run and test instructions, current scope"),
        ("pyproject.toml", "Project metadata and pytest configuration"),
        ("requirements.txt", "13 pinned runtime dependencies"),
        ("requirements-dev.txt", "Runtime set plus pytest, pytest-asyncio and httpx"),
        (".env.example", "Every supported setting with safe defaults"),
        (".gitignore", "Excludes .venv, databases, .env and caches"),
        ("docs/architecture.md", "Layers, packages, data model, async database rules"),
        ("docs/api.md", "Endpoint reference, validation table, error codes"),
        ("docs/decisions.md", "Reviewer decisions A-E that bind later phases"),
        ("scripts/dev.sh", "Development server on 127.0.0.1:8000, single worker"),
        ("scripts/capture_evidence.sh", "Replays every HTTP exchange in Section 7"),
        ("scripts/check_foreign_keys.py", "Checks the foreign-key pragma on the application connection"),
        ("phase1-evidence/*", "Raw HTTP responses, server log, SQLite dump, pytest output, git log, Swagger screenshot"),
    ]
    out.append(TBL([["File", "Purpose"]] + [[f"<font name='Courier' size='7.4'>{a}</font>", b] for a, b in others],
                   [52 * mm, CONTENT_W - 52 * mm]))
    out.append(SP(4))
    return out


def section4():
    out = [H1(4, "Files Modified")]
    out.append(P("No file from Phase 0 was modified. The Phase 0 report, its generator modules and its probe evidence "
                 "are untouched and remain in <font name='Courier'>phase0-evidence/</font> and "
                 "<font name='Courier'>reports/</font>; they are now tracked by git as history rather than rewritten."))
    out.append(P("Three files are new versions of something the Phase 0 report proposed rather than edits of existing "
                 "code: <font name='Courier'>requirements.txt</font> and <font name='Courier'>requirements-dev.txt</font> "
                 "pin the versions that Phase 0 recorded but did not freeze, and "
                 "<font name='Courier'>pyproject.toml</font> is the pytest configuration the Phase 0 roadmap promised "
                 "for Phase 1."))
    out.append(P("Within the application, the only intentional rewrite during the phase was internal: validation of a "
                 "target moved from a model-level validator to a field-level one so that errors point at "
                 "<font name='Courier'>targets[0].value</font> instead of the whole object. It is recorded here because "
                 "it changed the API's error detail paths between test runs, not because a user file was touched."))
    out.append(SP(4))
    return out


def section5():
    out = [H1(5, "Dependencies")]
    out.append(P("Two packages were added to the Phase 0 environment. Nothing was upgraded, and no system package was "
                 "installed: the project still runs entirely from <font name='Courier'>.venv</font> as an unprivileged "
                 "user."))
    out.append(TBL([
        ["Package", "Version", "Scope", "Why"],
        ["pydantic[email] (email-validator)", "2.4.0", "runtime", "Idiomatic email syntax and domain validation instead of a hand-written regex"],
        ["httpx", "0.29.0", "development", "ASGI transport client used by the API tests; no network socket is opened"],
    ], [58 * mm, 18 * mm, 22 * mm, CONTENT_W - 98 * mm]))
    out.append(SP(3))
    out.append(P("Everything else is the Phase 0 set, now pinned in <font name='Courier'>requirements.txt</font>: "
                 "fastapi 0.165.1, uvicorn 0.55.0, aiohttp 3.14.5, pydantic 2.14.4, pydantic-settings 2.16.4, "
                 "sqlalchemy 2.1.10 with the asyncio extra, aiosqlite 0.22.1, jinja2 3.1.6, reportlab 5.1.3, "
                 "dnspython 2.9.2, phonenumbers 9.0.45, python-dotenv 1.2.4, uvloop 0.23.0. The development set adds "
                 "pytest 9.2.0, pytest-asyncio 1.5.0 and httpx."))
    out.append(P("One dependency note worth keeping: <font name='Courier'>sqlalchemy</font> must be installed with the "
                 "<font name='Courier'>[asyncio]</font> extra, because the async extension imports "
                 "<font name='Courier'>greenlet</font>. The pinned requirement states the extra explicitly.", "small"))
    out.append(SP(4))
    return out
