"""Cover, Section 1 and Section 2 (2.1-2.3) for the Phase 1 report."""
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer, PageBreak, NextPageTemplate, Table, TableStyle, Flowable
from rpt_common import (S, P, H1, H2, H3, SP, BULLETS, TBL, CODE, Callout, HRule,
                        NAVY, NAVY_SOFT, ACCENT, CYAN, MUTED, LINE, BG_SOFT, CONTENT_W,
                        PAGE_W, PAGE_H, MARGIN)


def _validation_body():
    """Pretty-print the real 422 body captured in phase1-evidence/05_validation_error.txt."""
    import json as _json
    import os as _os
    ev = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "05_validation_error.txt")
    try:
        with open(ev, encoding="utf-8") as fh:
            raw = fh.read().replace("\r\n", "\n")
        body = _json.loads(raw.split("\n\n", 1)[-1])
        return _json.dumps(body, indent=2)
    except Exception:
        return "(05_validation_error.txt not available at build time)"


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
    canv.drawString(MARGIN, PAGE_H - 33 * mm, "ACADEMIC SOFTWARE ENGINEERING PROJECT  /  PHASE REPORT")
    canv.setFont("Helvetica", 7.6)
    canv.drawString(MARGIN, 16 * mm, "Prepared for technical review. Contains no credentials, secrets or personal data.")
    canv.restoreState()


def cover():
    out = [Spacer(1, 34 * mm)]
    out.append(Paragraph("TRACE OSINT", S["title"]))
    out.append(Spacer(1, 3 * mm))
    out.append(Paragraph("Digital Footprint Intelligence Platform", S["subtitle"]))
    out.append(Spacer(1, 2 * mm))
    out.append(Paragraph("Phase 1 Report: Project Structure and Backend Foundation", S["subtitle"]))
    out.append(Spacer(1, 16 * mm))
    meta = [
        ("Phase", "1 of 10 - Project Structure and Backend Foundation"),
        ("Completion status", "COMPLETE - all ten Phase 1 acceptance criteria demonstrated"),
        ("Implementation state", "Working backend, 49 automated tests passing, Phase 2 not started"),
        ("Report version", "1.0"),
        ("Date", "5 December 2026"),
        ("Git", "branch main, first commit 58dc2c3, 62 tracked files"),
        ("Runtime", "CPython 3.12.16 in .venv, FastAPI 0.165.1, SQLAlchemy 2.1.10, SQLite"),
        ("Distribution", "Academic reviewer, via project owner"),
    ]
    rows = [[Paragraph(f"<font color='#8FB6D8'>{k}</font>", S["covermeta"]),
             Paragraph(f"<font color='#FFFFFF'>{v}</font>", S["covermeta"])] for k, v in meta]
    t = Table(rows, colWidths=[38 * mm, CONTENT_W - 38 * mm], hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.35, colors.HexColor("#22456B")),
                           ("TOPPADDING", (0, 0), (-1, -1), 4),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    out.append(t)
    out.append(Spacer(1, 12 * mm))
    out.append(Paragraph(
        "<font color='#FFFFFF'><b>What this phase delivered.</b></font> <font color='#C9DCEE'>A running FastAPI "
        "application with validated investigation intake, an asynchronous SQLite layer with four related tables, "
        "typed errors, structured logs and 49 passing tests. Every claim in this report is backed by a command that "
        "was executed here, and the raw output is reproduced verbatim in the sections and appendices that follow. "
        "Nothing about scanning, analysis or reporting is implemented or simulated, and the application cannot "
        "produce a fabricated finding because no code path creates one.</font>", S["covermeta"]))
    out.append(NextPageTemplate("main"))
    out.append(PageBreak())
    return out


def section1():
    out = [H1(1, "Phase Information")]
    out.append(TBL([
        ["Field", "Value"],
        ["Phase number", "1"],
        ["Phase name", "Project Structure and Backend Foundation"],
        ["Completion status", "<b>COMPLETE</b> - all ten acceptance criteria in section 8 of the Phase 1 directive demonstrated with real output (Section 7)."],
        ["Phase 2 status", "<b>Not started.</b> No scanner, engine, analyser, dashboard or report code exists."],
        ["Date and time of execution", "5 December 2026, 03:02 to 03:20 (Africa/Cairo)"],
        ["Directive received", "5 December 2026, 03:02 (project owner, WhatsApp message wamid ...266DEEC...3580AA)"],
        ["Working directory", "/downloads/trace-osint"],
        ["Repository", "git branch <font name='Courier'>main</font>, commit <font name='Courier'>58dc2c3</font>, 62 tracked files"],
        ["Runtime", "CPython 3.12.16 (.venv), FastAPI 0.165.1, SQLAlchemy 2.1.10, aiosqlite 0.22.1"],
        ["Report version", "1.0"],
    ], [46 * mm, CONTENT_W - 46 * mm]))
    out.append(SP(6))
    out.append(Callout(
        "<b>How to read this report.</b> Sections 2 and 3 describe what was built and where it lives. Section 6 lists "
        "the tests that ran, Section 7 walks the directive's ten acceptance criteria one by one with the command and "
        "its actual output. Section 8 states what is missing on purpose. Implemented functionality and planned "
        "functionality are kept apart everywhere: anything in Phases 2-8 appears only in Section 10.", CONTENT_W))
    out.append(SP(4))
    return out


class ImplementedDiagram(Flowable):
    """What exists after Phase 1, and what deliberately does not."""

    def __init__(self, width):
        Flowable.__init__(self)
        self.width = width
        self._h = 330

    def wrap(self, aw, ah):
        return aw, self._h

    def _box(self, c, x, y, w, h, title, lines, fill, border, dashed=False):
        c.setFillColor(fill)
        c.setStrokeColor(border)
        c.setLineWidth(0.7)
        if dashed:
            c.setDash(3, 2)
        c.roundRect(x, y, w, h, 3, stroke=1, fill=1)
        c.setDash()
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 7.8)
        c.drawCentredString(x + w / 2, y + h - 11, title)
        c.setFont("Helvetica", 6.9)
        c.setFillColor(colors.HexColor("#475569"))
        for i, line in enumerate(lines):
            c.drawCentredString(x + w / 2, y + h - 20 - i * 8.2, line)

    def _arrow(self, c, x, y1, y2, label=None):
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setLineWidth(0.8)
        c.line(x, y1, x, y2)
        c.setFillColor(colors.HexColor("#94A3B8"))
        p = c.beginPath()
        p.moveTo(x - 2.6, y2 + 3.2)
        p.lineTo(x + 2.6, y2 + 3.2)
        p.lineTo(x, y2)
        p.close()
        c.drawPath(p, stroke=0, fill=1)
        if label:
            c.setFont("Helvetica-Oblique", 6.2)
            c.setFillColor(colors.HexColor("#64748B"))
            c.drawString(x + 5, y2 + 1.5, label)

    def draw(self):
        c = self.canv
        w, y = self.width, self._h
        ok_fill, ok_border = colors.HexColor("#E8F1FA"), colors.HexColor("#9CC3E4")
        core_fill, core_border = colors.HexColor("#EAF6F4"), colors.HexColor("#7FC9BE")

        y -= 26
        self._box(c, 0, y, w, 26, "CLIENT  -  browser or curl", ["Swagger UI at /docs, JSON over HTTP"], ok_fill, ok_border)
        self._arrow(c, w / 2, y, y - 12, "HTTP + JSON, X-Request-ID")

        y -= 12 + 58
        self._box(c, 0, y, w, 58, "API LAYER  -  app/api  (implemented)",
                  ["middleware.py: request id, access log      schemas.py: validation and response models",
                   "routers/health.py, routers/investigations.py      deps.py: session, repository, settings",
                   "four endpoints, one error envelope, 422 with field-level details"],
                  ok_fill, ok_border)
        self._arrow(c, w / 2, y, y - 12, "repositories")

        y -= 12 + 46
        self._box(c, 0, y, w, 46, "CORE  -  app/core  (implemented)",
                  ["config.py: typed settings      logging.py: JSON logs, request ids, redaction",
                   "errors.py: typed exceptions      states.py: FOUND / NOT_FOUND / UNKNOWN / RATE_LIMITED / ERROR",
                   "identifiers.py: username, email and phone normalisation"],
                  core_fill, core_border)
        self._arrow(c, w / 2, y, y - 12)

        y -= 12 + 50
        self._box(c, 0, y, w, 50, "PERSISTENCE  -  app/db  (implemented)",
                  ["models.py: investigations, targets, sources, findings      session.py: async engine, schema, ping",
                   "repositories/: all queries, selectinload everywhere, lazy='raise' on every relationship",
                   "SQLite with PRAGMA foreign_keys=ON, verified in Section 7"],
                  ok_fill, ok_border)

        y -= 14 + 62
        self._box(c, 0, y, w, 62, "NOT IMPLEMENTED  -  Phases 2 to 8  (deliberately absent, not stubbed)",
                  ["engine (bounded concurrency, retry)   scanners and platform definitions   email / phone analysers",
                   "aggregation and confidence scoring   API integrations   HTML and PDF reporting",
                   "dashboard templates and static assets"],
                  colors.HexColor("#FDF6EC"), colors.HexColor("#D9B98C"), dashed=True)


def section2():
    out = [H1(2, "Work Completed")]
    out.append(P("Phase 1 built the foundation the rest of the project stands on: a package layout with one "
                 "responsibility per module, typed configuration, structured logging, a single error contract, the five "
                 "result states as a real type, four working endpoints over an asynchronous SQLite database, and a test "
                 "suite that exercises all of it."))
    out.append(SP(2))
    out.append(ImplementedDiagram(CONTENT_W))
    out.append(Paragraph("Figure 1 - What exists after Phase 1. The dashed block is absent by design: the directive "
                         "forbids placeholder files and fabricated scanner behaviour, so those packages arrive with "
                         "their own phases.", S["caption"]))
    out.append(SP(6))

    out.append(H2("2.1  Project structure"))
    out.append(TBL([
        ["Package", "Modules", "Responsibility"],
        ["app/", "main.py, __init__.py", "Application factory, lifespan, router mounting, version"],
        ["app/api/", "deps.py, schemas.py, middleware.py, routers/", "HTTP concerns: dependencies, validation, response models, request ids"],
        ["app/core/", "config.py, logging.py, errors.py, states.py, identifiers.py", "Cross-cutting rules shared by every layer"],
        ["app/db/", "base.py, models.py, session.py, repositories/", "Persistence: models, engine, session, queries"],
        ["tests/", "conftest.py + six test modules", "49 automated tests over validation, API, repositories and errors"],
        ["docs/", "architecture.md, api.md, decisions.md", "Design, endpoint reference, binding reviewer decisions"],
        ["scripts/", "dev.sh, capture_evidence.sh, check_foreign_keys.py", "Development server, evidence capture, database check"],
        ["root", "README.md, pyproject.toml, requirements*.txt, .env.example, .gitignore", "Documentation, packaging, pinned dependencies, configuration template"],
    ], [26 * mm, 60 * mm, CONTENT_W - 86 * mm]))
    out.append(SP(4))

    out.append(H2("2.2  Configuration and environment"))
    out.append(P("Configuration is one frozen pydantic-settings object, cached for the process. Nothing else in the "
                 "codebase reads the environment, and no credential appears in source. Invalid values fail at startup, "
                 "not during a request."))
    out.append(TBL([
        ["Group", "Settings", "Default and validation"],
        ["Identity", "app_name, app_version, environment, debug, api_prefix", "TRACE OSINT, 0.1.0, development, false, /api"],
        ["Persistence", "database_url, database_echo", "sqlite+aiosqlite:///./trace_osint.db; only async drivers accepted"],
        ["Logging", "log_level, log_format", "INFO; json or text; level upper-cased on load"],
        ["Concurrency", "max_concurrent_requests, per_host_max_concurrent", "10 (1-25), 2 (1-10); per-host may not exceed the global limit"],
        ["Timeouts", "request_timeout_seconds, connect_timeout_seconds, max_response_bytes", "12 s, 5 s, 512 KiB"],
        ["Retry", "retry_max_attempts, retry_base_backoff_seconds, retry_max_backoff_seconds, retry_statuses", "2 attempts, 0.5 s base, 8 s cap, 429/500/502/503/504"],
        ["Input rules", "max_targets_per_investigation, default_phone_region", "5 (1-20), EG; region must be two letters"],
        ["Correlation", "request_id_header", "X-Request-ID"],
    ], [24 * mm, 62 * mm, CONTENT_W - 86 * mm]))
    out.append(SP(3))
    out.append(P("Cross-field rules are enforced rather than documented: a backoff cap below its base, or a per-host "
                 "limit above the global one, raises at startup. The concurrency, timeout and retry settings are wired "
                 "now and consumed by the engine in Phase 2, which is why they are listed here as configuration rather "
                 "than as features.", "small"))
    out.append(SP(4))

    out.append(H2("2.3  Logging, errors and result states"))
    out.append(P("Every request carries an id, either supplied by the caller or generated, and that id appears in the "
                 "response header, in the error body and in each log line for the request. Logs are single-line JSON "
                 "with a UTC timestamp, level, logger, message, request id and a context object; values of keys that "
                 "look like secrets are replaced with <font name='Courier'>[redacted]</font> before the record is "
                 "written. This is a real line from the Phase 1 run, wrapped to fit the page (it is one "
                 "physical line in server.log):"))
    out.append(CODE("""{"timestamp": "2026-12-05T01:08:19.701452+00:00", "level": "INFO", "logger": "app.access",
 "message": "request completed", "request_id": "b2b74556094241b1a16004398c536d46",
 "context": {"method": "GET",
  "path": "/api/investigations/6a1cf9431eac4726b4f04d2770f42d41",
  "status_code": 200, "duration_ms": 7.66}}"""))
    out.append(P("Failures use one envelope and one exception hierarchy. A validation failure lists every bad field "
                 "with its path, a missing record is a typed 404, and an unexpected failure returns a generic 500 "
                 "without internals: the test suite asserts that the underlying message does not leak."))
    out.append(CODE(_validation_body()))
    out.append(P("The five result states are a typed enum, and the rule that matters most is encoded in code rather "
                 "than in prose: <font name='Courier'>classify_transport_status()</font> can return RATE_LIMITED, ERROR "
                 "or UNKNOWN for a bare HTTP status, but it can never return NOT_FOUND. A 404, a 200 or a 403 is not "
                 "evidence that an account does not exist, which is exactly what Phase 0 measured on six of ten "
                 "platforms. Only a platform definition, with its known-existing and known-nonexistent cases, may "
                 "declare an account absent."))
    out.append(SP(4))
    return out
