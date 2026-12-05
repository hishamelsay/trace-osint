"""Section 2.3-2.7: architecture, project structure, roadmap, risks, exclusions."""
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer, Flowable, Table, TableStyle, KeepTogether
from rpt_common import (S, P, H1, H2, H3, SP, BULLETS, TBL, CODE, Callout, HRule,
                        NAVY, NAVY_SOFT, ACCENT, CYAN, MUTED, LINE, BG_SOFT, CONTENT_W)


class ArchDiagram(Flowable):
    """Layered architecture diagram drawn as vector art."""

    def __init__(self, width):
        Flowable.__init__(self)
        self.width = width
        self.height = 372
        self._h = 372

    def wrap(self, aw, ah):
        return aw, self._h

    def _box(self, c, x, y, w, h, title, sub=None, fill=BG_SOFT, border=LINE, tc=NAVY, fs=7.6):
        c.setFillColor(fill)
        c.setStrokeColor(border)
        c.setLineWidth(0.6)
        c.roundRect(x, y, w, h, 3, stroke=1, fill=1)
        if sub:
            c.setFillColor(tc)
            c.setFont("Helvetica-Bold", fs)
            c.drawCentredString(x + w / 2, y + h - fs - 4, title)
            c.setFont("Helvetica", fs - 0.9)
            c.setFillColor(colors.HexColor("#475569"))
            for i, line in enumerate(sub):
                c.drawCentredString(x + w / 2, y + h - fs - 4 - (fs + 2.4) * (i + 1), line)
        else:
            c.setFillColor(tc)
            c.setFont("Helvetica-Bold", fs)
            c.drawCentredString(x + w / 2, y + h / 2 - fs / 2 + 1, title)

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
        W = self.width
        x0, w = 0, W
        y = self.height

        # 1 client
        y -= 34
        self._box(c, x0, y, w, 34, "CLIENT  -  browser",
                  ["Jinja2 dashboard (dark cybersecurity theme) + Chart.js charts + EventSource for live progress"],
                  fill=colors.HexColor("#E8F1FA"), border=colors.HexColor("#9CC3E4"))
        self._arrow(c, x0 + w / 2, y, y - 13, "HTTP/JSON + text/event-stream (SSE)")
        # 2 api
        y -= 13 + 40
        self._box(c, x0, y, w, 40, "API LAYER  -  app/api",
                  ["routers: investigations | progress (SSE) | reports | settings | health",
                   "Pydantic request/response schemas, input validation, dependency injection"],
                  fill=colors.HexColor("#E8F1FA"), border=colors.HexColor("#9CC3E4"))
        self._arrow(c, x0 + w / 2, y, y - 13)
        # 3 core
        y -= 13 + 44
        self._box(c, x0, y, w, 44, "CORE SERVICES  -  app/core, app/engine",
                  ["InvestigationManager: task registry, lifecycle, cancellation, status machine",
                   "EventBus (in-process pub/sub) | Settings (pydantic-settings, .env) | structured JSON logging",
                   "error model and result-state mapping | request throttling and retry policy"],
                  fill=colors.HexColor("#EAF6F4"), border=colors.HexColor("#7FC9BE"))
        self._arrow(c, x0 + w / 2, y, y - 13, "asyncio task fan-out")
        # 4 engine
        y -= 13 + 40
        self._box(c, x0, y, w, 40, "ASYNC EXECUTION ENGINE  -  app/engine (aiohttp + asyncio)",
                  ["bounded concurrency: global Semaphore + per-host limits | aiohttp session pool, total/connect timeouts",
                   "retry with exponential backoff and jitter | per-source error isolation | progress accounting"],
                  fill=colors.HexColor("#EAF6F4"), border=colors.HexColor("#7FC9BE"))
        self._arrow(c, x0 + w / 3, y, y - 13)
        self._arrow(c, x0 + w / 2, y, y - 13)
        self._arrow(c, x0 + 2 * w / 3, y, y - 13)
        # 5 three analysers
        y -= 13 + 46
        bw = (w - 24) / 3
        self._box(c, x0, y, bw, 46, "USERNAME SCANNER",
                  ["app/scanners + app/platforms", "declarative PlatformDefinition", "strategies: status+marker,", "JSON API, custom callable"],
                  fill=colors.HexColor("#FFF7ED"), border=colors.HexColor("#E7B27A"))
        self._box(c, x0 + bw + 12, y, bw, 46, "EMAIL ANALYSER",
                  ["app/analyzers/email.py", "syntax, DNS MX/SPF/DMARC,", "RDAP domain metadata,", "optional keyed APIs"],
                  fill=colors.HexColor("#FFF7ED"), border=colors.HexColor("#E7B27A"))
        self._box(c, x0 + 2 * (bw + 12), y, bw, 46, "PHONE ANALYSER",
                  ["app/analyzers/phone.py", "offline libphonenumber:", "validity, region, carrier,", "line type, time zone"],
                  fill=colors.HexColor("#FFF7ED"), border=colors.HexColor("#E7B27A"))
        self._arrow(c, x0 + w / 2, y, y - 13)
        # 6 aggregation
        y -= 13 + 34
        self._box(c, x0, y, w, 34, "AGGREGATION  -  app/aggregation",
                  ["normalisation to one Finding schema | de-duplication | verification status | confidence score with explanation"],
                  fill=colors.HexColor("#F3EDFB"), border=colors.HexColor("#B9A3DC"))
        self._arrow(c, x0 + w / 3, y, y - 13)
        self._arrow(c, x0 + 2 * w / 3, y, y - 13)
        # 7 storage + reporting
        y -= 13 + 40
        self._box(c, x0, y, w / 2 - 6, 40, "PERSISTENCE  -  app/db",
                  ["SQLAlchemy 2.x async + aiosqlite", "investigations, targets, findings,", "sources, reports, status history"],
                  fill=colors.HexColor("#F3EDFB"), border=colors.HexColor("#B9A3DC"))
        self._box(c, x0 + w / 2 + 6, y, w / 2 - 6, 40, "REPORTING  -  app/reporting",
                  ["Jinja2 HTML report + ReportLab PDF", "shared branding, cover, methodology,", "verified vs unverified sections"],
                  fill=colors.HexColor("#F3EDFB"), border=colors.HexColor("#B9A3DC"))


def section2_arch():
    out = [H2("2.3  Architecture proposal")]
    out.append(P("The directive forbids a single-file application and requires separated responsibilities. The proposal "
                 "is a layered design with one direction of dependency: the API layer calls core services, core services "
                 "call the execution engine, the engine calls sources, and everything flows back through aggregation "
                 "before it is persisted or reported. No layer imports upward, which keeps the scanner modules testable "
                 "without a running web server."))
    out.append(SP(3))
    out.append(ArchDiagram(CONTENT_W))
    out.append(Paragraph("Figure 1 - Proposed layered architecture. Each box maps to one package listed in 2.4.", S["caption"]))
    out.append(SP(6))

    out.append(H3("Platform module contract (Phase 3 interface, defined now)"))
    out.append(P("Each supported site is one declarative <font name='Courier'>PlatformDefinition</font>, so adding a "
                 "platform is data, not new control flow. Fields, as required by the directive:"))
    out.append(TBL([
        ["Field", "Purpose"],
        ["name, category", "Display name and grouping (social, developer, forum, creative, other)."],
        ["profile_url_template", "Public URL pattern with a <font name='Courier'>{username}</font> placeholder."],
        ["strategy", "<font name='Courier'>status</font>, <font name='Courier'>status_marker</font>, <font name='Courier'>json_api</font> or a named callable. Status-only is allowed only where probe evidence supports it."],
        ["expected_behaviour", "Observed responses for existing and missing accounts, recorded with the date observed."],
        ["verification_rules", "Markers that must be present or absent, login-wall detection, redirect rules, body-size sanity checks."],
        ["error_handling", "Mapping from HTTP status, exception and marker outcome to a result state."],
        ["rate_limit_policy", "Per-host concurrency, delay and retry ceiling."],
        ["enabled, notes", "Feature flag and the documented reason when a platform is disabled."],
    ], [34 * mm, CONTENT_W - 34 * mm]))
    out.append(SP(5))

    out.append(H3("Result-state model and the rule against status-code-only conclusions"))
    out.append(P("The directive defines five states. Probe P5 measured why they exist: six of ten platforms answered "
                 "<font name='Courier'>HTTP 200</font> for a username that cannot exist, so a naive status check would "
                 "report a false FOUND. The engine therefore treats the HTTP status as one signal among several."))
    out.append(TBL([
        ["State", "Meaning", "Typical evidence"],
        ["FOUND", "Public profile page exists and passed the platform's verification rules.", "Status 200 plus required markers, no login wall, expected canonical URL."],
        ["NOT_FOUND", "Platform answered definitively that the profile does not exist.", "Status 404, or a documented not-found marker on a 200 response."],
        ["UNKNOWN", "The answer could not be established.", "Login wall, JavaScript shell, soft-404, ambiguous marker, blocked datacenter IP."],
        ["RATE_LIMITED", "The platform refused or throttled the request.", "Status 429, or 403 with rate-limit markers; retried within the policy ceiling."],
        ["ERROR", "The check failed for a local or transport reason.", "Timeout, DNS failure, TLS error, malformed response; isolated per source."],
    ], [27 * mm, 60 * mm, CONTENT_W - 87 * mm]))
    out.append(SP(5))

    out.append(H3("Async engine design rules"))
    out.extend(BULLETS([
        "One <font name='Courier'>aiohttp.ClientSession</font> per investigation run, shared by all sources, with a "
        "connector limit and explicit total and connect timeouts; sessions are never created per request.",
        "A global <font name='Courier'>asyncio.Semaphore</font> bounds in-flight requests (default 10, configurable, "
        "hard ceiling 25 because this host has 1 vCPU and about 1 GiB RAM), with a second, smaller per-host limiter.",
        "Fan-out uses <font name='Courier'>asyncio.gather(..., return_exceptions=True)</font> so one failing source "
        "cannot cancel the investigation; every exception is converted into an ERROR finding with its cause.",
        "Retries are capped (2) with exponential backoff plus jitter, and only for transport errors and 429/5xx, never "
        "for a definitive 404.",
        "Cancellation is cooperative: the manager cancels the run task, the engine closes the session and marks the "
        "investigation cancelled, and partial findings are preserved.",
        "Progress is published as events (source started, source finished with state, counters) on an in-process event "
        "bus, which the SSE endpoint forwards. This requires a single uvicorn worker, which is documented as a scale "
        "limit rather than hidden.",
        "Response bodies are read with a byte cap and discarded after marker extraction; only the evidence summary is "
        "retained, never full page content.",
    ]))
    out.append(SP(3))

    out.append(H3("Confidence and verification model (anti-fabrication rule)"))
    out.append(P("Every finding carries a verification status (<font name='Courier'>verified</font>, "
                 "<font name='Courier'>indicator</font>, <font name='Courier'>inconclusive</font>), a numeric confidence "
                 "with a written reason, a collection timestamp and, where applicable, the public URL. The application "
                 "never states or implies that a matching username establishes that two accounts belong to the same "
                 "person; the report template carries that limitation in fixed text, and the UI repeats it on the "
                 "results page."))
    out.append(SP(5))
    out.append(H3("How the design satisfies the separation required by directive section 4"))
    out.append(TBL([
        ["Required separation", "Where it lives", "Why it is separate"],
        ["API routes", "app/api/routers", "HTTP concerns only: validation, status codes, streaming."],
        ["Core investigation engine", "app/engine/runner.py", "Orchestrates sources without knowing HTTP or SQL."],
        ["Asynchronous task manager", "app/engine/manager.py", "Owns task lifecycle, cancellation and status."],
        ["Username scanner", "app/scanners", "Turns a username into checks, independent of platform detail."],
        ["Platform definitions", "app/platforms", "Data, not control flow; each platform is reviewable alone."],
        ["Email and phone analysis", "app/analyzers", "Pure functions over identifiers; testable without a network."],
        ["Public API integrations", "app/integrations", "Optional and key-gated; the app works without them."],
        ["Data aggregation", "app/aggregation", "One schema, de-duplication and confidence in one place."],
        ["Database models", "app/db", "Persistence only; no source logic leaks in."],
        ["Reporting engine", "app/reporting", "Reads aggregated findings; never re-queries sources."],
        ["Frontend templates and assets", "app/templates, app/static", "Presentation only; all numbers come from the API."],
    ], [40 * mm, 38 * mm, CONTENT_W - 78 * mm]))
    out.append(Paragraph("Automated tests sit outside the application package in <font name='Courier'>tests/</font>, split "
                         "into unit tests per module and integration tests per flow, so every separation above can be "
                         "tested on its own.", S["small"]))
    out.append(SP(4))
    return out


def section2_struct():
    out = [H2("2.4  Initial project structure proposal")]
    out.append(P("Proposed tree for Phase 1 to create. Nothing in it exists yet apart from the Phase 0 evidence folder "
                 "and the virtual environment."))
    out.append(Spacer(1, 2))
    tree = """trace-osint/
  app/
    main.py                  app factory, lifespan (DB init, session cleanup), router mounting
    api/
      __init__.py
      routers/investigations.py   create, list, detail, cancel
      routers/progress.py         GET /api/investigations/{id}/stream   (SSE)
      routers/reports.py          generate and download HTML/PDF
      routers/settings.py         runtime settings read/update (non-secret)
      routers/health.py           liveness and readiness
      deps.py                   dependency injection (db session, manager, settings)
      schemas.py                Pydantic request/response models
    core/
      config.py                 pydantic-settings, .env, no secrets in code
      logging.py                structured JSON logging, request ids
      errors.py                 exception hierarchy, state mapping
      events.py                 in-process EventBus (asyncio.Queue fan-out)
      security.py               input hardening, rate limiting, secret redaction
    engine/
      manager.py                InvestigationManager: registry, lifecycle, cancel
      runner.py                 orchestration: scanners + analysers -> aggregation
      http.py                   aiohttp session factory, UA policy, byte caps
      throttle.py               global + per-host semaphores, token bucket
      retry.py                  backoff with jitter, retryable classification
      progress.py               counters and progress events
    scanners/
      base.py                   Scanner protocol
      username_scanner.py       username footprint scan over the registry
      registry.py               loads and validates platform definitions
    platforms/
      definitions/*.yaml        one file (or block) per platform, declarative
      strategies.py             status, status_marker, json_api, custom callables
    analyzers/
      email.py                  syntax, MX/SPF/DMARC, RDAP metadata
      phone.py                  offline libphonenumber metadata
      domain.py                 shared DNS and RDAP helpers
      gravatar.py               public avatar-presence indicator (documented)
    integrations/
      base.py                   optional, key-gated client interface; disabled by default
      *.py                      one module per external API, each with an availability probe
    aggregation/
      models.py                 Finding, FindingState, VerificationStatus (Pydantic)
      normalizer.py             per-source payload -> Finding
      dedupe.py                 duplicate suppression across sources
      confidence.py             scoring rules with written explanations
    db/
      base.py, models.py, session.py
      repositories/investigations.py, findings.py, reports.py
    reporting/
      html.py                   Jinja2 HTML report renderer
      pdf.py                    ReportLab PDF renderer
      branding.py               palette, logo, typography shared by both
      templates/report/*.html
    templates/                  dashboard pages (Jinja2)
    static/
      css/, js/, vendor/chart.umd.js    vendored, no CDN dependency
  tests/
    unit/                     validators, strategies, confidence, dedupe, reporting
    integration/              engine against a local aiohttp test server, API round-trips
    fixtures/                 recorded platform responses
  docs/                       architecture.md, methodology.md, api.md, limitations.md
  scripts/                    dev server, sample investigation, report smoke render
  requirements.txt, requirements-dev.txt, .env.example, .gitignore, README.md"""
    out.append(KeepTogether([CODE(tree), Spacer(1, 10)]))
    out.append(SP(3))
    return out


def section2_roadmap():
    out = [H2("2.5  Implementation roadmap")]
    out.append(P("Phases follow the directive exactly; each ends with a report and a stop. Exit criteria are written so "
                 "a reviewer can check them without reading the code."))
    rows = [
        ["Phase", "Focus", "Exit criteria"],
        ["1", "Project structure and backend foundation", "Structure above created; config, logging, error model, schemas; app boots; /api/health and an empty /api/investigations served from SQLite; pytest green; git initialised with a first commit."],
        ["2", "Asynchronous investigation engine", "Bounded concurrency, session pool, retry, timeout, cancellation, progress events proven by tests against a local test server; one failing source cannot abort a run."],
        ["3", "Username platform scanner", "Declarative registry with at least 10 platforms; every platform's behaviour recorded with a probe date; five result states exercised by fixtures; no status-only classification where evidence says otherwise."],
        ["4", "Email and phone analysis", "Syntax and domain validation, MX/SPF/DMARC, RDAP metadata, offline phone metadata; explicit refusal to query private sources; documented limits per identifier type."],
        ["5", "API integrations and aggregation", "Optional key-gated clients with availability probes and transparent fallbacks; one Finding schema; de-duplication and confidence scoring tested."],
        ["6", "Database integration", "Persisted investigations, targets, findings, sources, reports; relationships and cascade rules; queries behind repositories; no lazy loading in async paths."],
        ["7", "Professional web dashboard", "Eight required pages, dark theme, real data only, SSE live progress, Chart.js from vendored asset; every metric computed from the database; screenshots captured for review."],
        ["8", "PDF and HTML reporting", "Report contains all twelve required sections; consistent branding; HTML and PDF verified page by page as rendered images."],
        ["9", "Integration testing and security review", "End-to-end run, failure injection, input fuzzing, secret redaction check, dependency audit, no auth or CAPTCHA bypass paths in code."],
        ["10", "Documentation and final delivery", "README, architecture, methodology, API reference, limitations, demo script, and a reproducible setup path."],
    ]
    out.append(TBL(rows, [12 * mm, 42 * mm, CONTENT_W - 54 * mm]))
    out.append(SP(5))
    return out


def section2_risks():
    out = [H2("2.6  Potential technical risks")]
    rows = [
        ["ID", "Risk", "L", "I", "Mitigation, and what was already tested"],
        ["R1", "System Python is 3.10.12; directive requires 3.11+.", "H", "L", "Mitigated: CPython 3.12.16 provisioned with uv, full stack installed and imported. README will pin the interpreter; requirements.txt stays version-bounded."],
        ["R2", "1 vCPU and about 1 GiB RAM cap real concurrency.", "H", "M", "Measured: 20 requests with 10 concurrent took 2.57 s. Default concurrency 10, hard ceiling 25, byte-capped bodies, no in-memory page retention."],
        ["R3", "Platforms hide existence behind login walls or JS shells.", "H", "H", "Measured on 10 platforms: 6 answered 200 for a non-existent username, 3 answered 403 to this host. Marker and API strategies, honest UNKNOWN state, per-platform behaviour recorded."],
        ["R4", "No external API keys are available for email/phone enrichment.", "H", "M", "Design keeps those modules optional and key-gated; the fallback path (DNS, RDAP, offline metadata) is fully functional and documented as shallower."],
        ["R5", "Workspace is a container that may not persist between sessions.", "M", "H", "Project lives in /downloads/trace-osint and a compressed snapshot is produced with each phase report; sources are also carried in the report handoff."],
        ["R6", "Legal and ethical exposure of an OSINT tool.", "M", "H", "Passive, public, unauthenticated sources only; robots and rate limits respected; no CAPTCHA or auth bypass; identity-matching disclaimer in UI and report."],
        ["R7", "SSE over an in-process bus needs a single worker.", "M", "L", "Single uvicorn worker documented; multi-worker scale-out (external broker) explicitly out of scope for the academic deliverable."],
        ["R8", "Arabic text in PDF output needs a shaped font.", "L", "M", "Reports are English for the academic reviewer; Arabic support listed as a possible later addition, not silently half-implemented."],
        ["R9", "Front-end assets loaded from a CDN would break offline.", "M", "L", "Chart.js and fonts vendored into static/vendor at Phase 7."],
        ["R10", "Datacenter IP reputation causes 403s from some platforms.", "M", "M", "Observed for Reddit and Medium. Reported as RATE_LIMITED or UNKNOWN, never as NOT_FOUND."],
    ]
    out.append(TBL(rows, [10 * mm, 52 * mm, 12 * mm, 12 * mm, CONTENT_W - 86 * mm]))
    out.append(Paragraph("L = likelihood, I = impact. H = high, M = medium, L = low.", S["caption"]))
    out.append(SP(5))

    out.append(H2("2.7  Explicitly not done in Phase 0"))
    out.extend(BULLETS([
        "No application source code, no FastAPI app, no scanners, no database models, no templates.",
        "No Phase 1 scaffolding; the proposed tree in 2.4 exists only in this document.",
        "No automated tests of application behaviour. The nine probes are environment checks, and are labelled as such.",
        "No dependency versions frozen into requirements.txt yet; versions are recorded in Section 5 for Phase 1 to pin.",
        "No external API accounts created, no keys requested, no personal data sent anywhere.",
        "No deployment. Nothing was made publicly reachable; the probe server bound to 127.0.0.1 only.",
    ]))
    out.append(SP(3))
    return out
