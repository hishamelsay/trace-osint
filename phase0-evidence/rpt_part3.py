"""Sections 3-7: files created/modified, dependencies, tests executed, functional verification."""
import os
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer, Image, KeepTogether
from rpt_common import (S, P, H1, H2, H3, SP, BULLETS, TBL, CODE, Callout,
                        NAVY, ACCENT, MUTED, BG_SOFT, CONTENT_W)

EVID = "/downloads/trace-osint/phase0-evidence"


def section3_files():
    out = [H1(3, "Files Created")]
    out.append(P("All files were created inside <font name='Courier'>/downloads/trace-osint</font>. No file outside "
                 "that directory was created, modified or deleted. Sizes are as reported by the filesystem."))
    rows = [["Path (relative to /downloads/trace-osint)", "Bytes", "Purpose"]]
    entries = [
        ("phase0-evidence/probe_dns_phone.py", "DNS MX/TXT and offline phone-metadata probe (P3, P4)"),
        ("phase0-evidence/dns_phone_result.json", "Raw output of P3 and P4"),
        ("phase0-evidence/probe_async_username.py", "Concurrent aiohttp username probe across 10 platforms (P5)"),
        ("phase0-evidence/async_username_result.json", "Raw output of P5, 20 requests"),
        ("phase0-evidence/probe_web_app.py", "Minimal FastAPI app with JSON and SSE routes (P6)"),
        ("phase0-evidence/uvicorn.log", "Server log of P6, empty because no warnings were emitted"),
        ("phase0-evidence/probe_db.py", "Async SQLite through SQLAlchemy, two related tables (P7)"),
        ("phase0-evidence/probe.db", "SQLite database written by P7"),
        ("phase0-evidence/probe_reporting.py", "Jinja2 HTML and ReportLab PDF renderer probe (P8)"),
        ("phase0-evidence/probe_report.html", "HTML report produced by P8"),
        ("phase0-evidence/probe_report.pdf", "Two-page PDF produced by P8"),
        ("phase0-evidence/probe_report_p1-1.png", "Page 1 of that PDF rendered to an image and inspected"),
        ("phase0-evidence/probe_browser.py", "Headless Chromium launch and screenshot probe (P9)"),
        ("phase0-evidence/probe_browser.png", "Screenshot produced by P9"),
        ("phase0-evidence/rpt_common.py", "Layout helpers used to build this report"),
        ("phase0-evidence/rpt_part1.py", "Cover, Section 1, Sections 2.1-2.2"),
        ("phase0-evidence/rpt_part2.py", "Sections 2.3-2.7, architecture diagram"),
        ("phase0-evidence/rpt_part3.py", "Sections 3-7"),
        ("phase0-evidence/rpt_part4.py", "Sections 8-11 and appendices"),
        ("phase0-evidence/rpt_part5.py", "Appendices A and B"),
        ("phase0-evidence/build_report.py", "Assembles and writes this report"),
        ("reports/TRACE_OSINT_Phase0_Report.pdf", "This document"),
        (".venv/", "Project virtual environment, CPython 3.12.16, full dependency set"),
    ]
    for path, purpose in entries:
        full = os.path.join("/downloads/trace-osint", path)
        try:
            size = f"{os.path.getsize(full):,}" if os.path.isfile(full) else "dir"
        except OSError:
            size = "n/a"
        rows.append([f"<font name='Courier' size='7.6'>{path}</font>", size, purpose])
    out.append(TBL(rows, [58 * mm, 13 * mm, CONTENT_W - 71 * mm]))
    out.append(SP(4))
    out.append(P("This report itself is written to <font name='Courier'>reports/TRACE_OSINT_Phase0_Report.pdf</font>.", "small"))
    out.append(SP(4))
    return out


def section4_modified():
    out = [H1(4, "Files Modified")]
    out.append(P("<b>None.</b> Phase 0 was additive. No pre-existing file in the workspace was edited, renamed or "
                 "deleted, and nothing outside <font name='Courier'>/downloads/trace-osint</font> was touched. "
                 "The only changes to the wider system were user-level tool installs (uv, and a throwaway dnspython "
                 "install used to test the no-root install path) plus the Playwright Chromium download in the user "
                 "cache, all of which are listed in Section 5."))
    out.append(SP(4))
    return out


def section5_deps():
    out = [H1(5, "Dependencies")]
    out.append(P("Nothing was installed into the system interpreter. The stack lives in the project virtual "
                 "environment, created with uv against CPython 3.12.16, because the system interpreter is 3.10.12 and "
                 "the directive requires 3.11 or newer. Versions below are the exact versions resolved today."))
    rows = [
        ["Package", "Version", "Role in the project"],
        ["CPython (uv standalone build)", "3.12.16", "Interpreter for the project venv; satisfies the 3.11+ requirement"],
        ["fastapi", "0.165.1", "Web framework and routing"],
        ["starlette", "1.10.0", "ASGI foundation under FastAPI"],
        ["uvicorn", "0.55.0", "ASGI server; single worker by design for the SSE bus"],
        ["uvloop", "0.23.0", "Faster event loop, optional at runtime"],
        ["aiohttp", "3.14.5", "Asynchronous HTTP client for all source checks"],
        ["pydantic", "2.14.4", "Request, response and finding schemas"],
        ["pydantic-settings", "2.16.4", "Typed configuration from environment and .env"],
        ["sqlalchemy", "2.1.10", "ORM and unit of work, async engine"],
        ["greenlet", "3.5.6", "Required by SQLAlchemy's asyncio extension (installed via sqlalchemy[asyncio])"],
        ["aiosqlite", "0.22.1", "Async SQLite driver"],
        ["jinja2", "3.1.6", "Dashboard templates and HTML report"],
        ["reportlab", "5.1.3", "PDF report generation"],
        ["pillow", "13.0.0", "Image handling for report assets"],
        ["dnspython", "2.9.2", "MX, SPF and DMARC record lookups"],
        ["phonenumbers", "9.0.45", "Offline phone number validation and metadata (libphonenumber port)"],
        ["python-dotenv", "1.2.4", ".env loading for local development"],
        ["pytest", "9.2.0", "Test runner"],
        ["pytest-asyncio", "1.5.0", "Async test support"],
        ["playwright", "1.65.3 (probe only)", "Headless Chromium for visual verification; not an application dependency"],
    ]
    out.append(TBL(rows, [40 * mm, 22 * mm, CONTENT_W - 62 * mm]))
    out.append(SP(4))
    out.append(Callout(
        "<b>One dependency was found the hard way and is worth recording.</b> <font name='Courier'>sqlalchemy</font> "
        "alone is not enough for the async engine: importing <font name='Courier'>sqlalchemy.ext.asyncio</font> fails "
        "with <font name='Courier'>ModuleNotFoundError: greenlet</font> until <font name='Courier'>sqlalchemy[asyncio]"
        "</font> is installed. requirements.txt will pin the extras form, not the bare package.", CONTENT_W))
    out.append(SP(4))
    return out


def section6_tests():
    out = [H1(6, "Tests Executed")]
    out.append(P("The project has no application code yet, so there are no application tests to report. What follows "
                 "are the nine environment probes, with the exact command and the actual outcome. All were executed in "
                 "this workspace on 5 December 2026 between 02:52 and 03:00 Africa/Cairo."))
    rows = [
        ["ID", "Command", "Expected", "Actual result"],
        ["P1", "<font name='Courier'>uname -a; id; nproc; free -g; df -h; python3 -V; which ...</font>", "Inventory of runtime, resources, tooling", "1 vCPU, ~1 GiB RAM, 497 GB free, Python 3.10.12, no sudo, git/node/pdftoppm/ffmpeg present"],
        ["P2", "<font name='Courier'>uv venv --python 3.12 .venv &amp;&amp; uv pip install fastapi aiohttp ...</font>", "Stack installs and imports", "PASS - 17 direct packages in 1.5 s, all importable; a second run after adding sqlalchemy[asyncio] also passed"],
        ["P3", "<font name='Courier'>.venv/bin/python phase0-evidence/probe_dns_phone.py</font>", "MX and TXT resolvable, NXDOMAIN handled", "PASS - gmail.com 5 MX in 0.01 s, proton.me 2 MX, invalid domain raised NXDOMAIN"],
        ["P4", "same script, phone section", "Valid, invalid and region-less inputs classified", "PASS - +201001234567 valid, EG, Vodafone, mobile; '12' raised NumberParseException as designed"],
        ["P5", "<font name='Courier'>.venv/bin/python phase0-evidence/probe_async_username.py</font>", "20 concurrent requests complete, responses captured", "PASS - 20 requests, 10 concurrent, 2.57 s wall; 6 of 10 platforms returned 200 for a non-existent username"],
        ["P6", "<font name='Courier'>uvicorn probe_web_app:app --port 8099</font> then curl health, stream, root", "JSON route, SSE stream, HTML route", "PASS - health JSON returned; 5 progress events plus done in 0.80 s; HTML 200"],
        ["P7", "<font name='Courier'>.venv/bin/python phase0-evidence/probe_db.py</font>", "Create tables, insert parent and children, read back", "PASS after fix - investigation #1 with 2 findings read back; first run exposed the async lazy-load error described in 8.5"],
        ["P8", "<font name='Courier'>.venv/bin/python phase0-evidence/probe_reporting.py</font> then pdftotext and pdftoppm", "HTML and PDF produced and readable", "PASS - 2-page PDF, 3.2 KB; page 1 rendered to PNG and inspected visually"],
        ["P9", "<font name='Courier'>.venv/bin/python phase0-evidence/probe_browser.py</font>", "Chromium launches and screenshots a local page", "PASS - 900x420 screenshot captured"],
    ]
    out.append(TBL(rows, [10 * mm, 62 * mm, 40 * mm, CONTENT_W - 112 * mm]))
    out.append(SP(4))
    out.append(P("No test in this table is projected. Where a probe failed on first execution (P7), the failure and its "
                 "fix are both reported in Section 8 rather than quietly corrected.", "small"))
    out.append(SP(4))
    return out


def section7_verification():
    out = [H1(7, "Functional Verification")]
    out.append(P("This section states what was actually executed and what the output showed, so a reviewer can judge "
                 "the environment without re-running anything."))

    out.append(H2("7.1  Concurrency and the usability of HTTP status codes"))
    out.append(P("Probe P5 requested 20 public profile URLs (10 platforms, one existing username and one random "
                 "15-character username) with a global semaphore of 10, a shared aiohttp session, a 12 s timeout and a "
                 "desktop browser user agent. Wall time was <b>2.57 s</b> for all 20 requests, which confirms that "
                 "bounded concurrent checking works on this host."))
    rows = [
        ["Platform", "Existing username", "Non-existent username", "What this means for the scanner"],
        ["GitHub", "200, 170,888 B", "404, 9 B", "Status alone is reliable here"],
        ["SoundCloud", "200, 124,821 B", "404, 81,212 B", "Status works, but the 404 body is large: use the status, not the size"],
        ["GitLab", "200, 28,212 B", "403, 5,098 B", "Bot protection on missing users: cannot distinguish from rate limiting by status"],
        ["Reddit", "403, 190,238 B", "403, 190,238 B", "Identical response for both: UNKNOWN from this host"],
        ["Medium", "403, 5,070 B", "403, 5,111 B", "Identical outcome: UNKNOWN"],
        ["Instagram", "200, 615,359 B", "200, 615,370 B", "Login wall returned for both: <b>status-only would produce a false FOUND</b>"],
        ["Pinterest", "200, 1,445,498 B", "200, 1,282,545 B", "Same failure mode as Instagram"],
        ["TikTok", "200, 379,962 B", "200, 379,479 B", "Same failure mode; body contains a not-found phrase in both cases"],
        ["Twitch", "200, 221,840 B", "200, 216,719 B", "200 for both; the difference is inside the page, not the status"],
        ["YouTube", "404, 755 B", "404, 755 B", "The @handle URL pattern returned 404 even for an existing handle: the strategy is wrong, not the platform"],
    ]
    out.append(TBL(rows, [22 * mm, 27 * mm, 30 * mm, CONTENT_W - 79 * mm]))
    out.append(SP(3))
    out.append(P("Conclusion carried into the architecture: a platform module may only classify FOUND or NOT_FOUND from "
                 "the status code when that behaviour has been recorded for the platform, and every other platform "
                 "needs marker verification, a documented public API, or an honest UNKNOWN. The YouTube row also shows "
                 "why platform definitions must be probed rather than written from memory.", "small"))
    out.append(SP(5))

    out.append(H2("7.2  Live progress transport"))
    out.append(P("Probe P6 ran a minimal FastAPI application under uvicorn on 127.0.0.1:8099. <font name='Courier'>"
                 "GET /api/health</font> returned <font name='Courier'>{\"status\":\"ok\",\"python\":\"3.12\","
                 "\"framework\":\"fastapi\"}</font>. <font name='Courier'>GET /api/stream</font> delivered five "
                 "<font name='Courier'>event: progress</font> frames followed by <font name='Courier'>event: done</font>, "
                 "arriving incrementally over 0.80 s rather than as one buffered body. That is the transport the live "
                 "investigation page will use."))
    out.append(SP(4))

    out.append(H2("7.3  Persistence"))
    out.append(P("Probe P7 created two related tables (investigations, findings) with a foreign key and cascade delete, "
                 "inserted one investigation with two findings through an async session, and read them back in a "
                 "second session. Result: <font name='Courier'>investigation #1 target=torvalds findings_in_db=2 "
                 "statuses=['FOUND','UNKNOWN']</font>. The first attempt failed with "
                 "<font name='Courier'>MissingGreenlet</font> on a lazy relationship load; see 8.5 for the design rule "
                 "that comes out of it."))
    out.append(SP(4))

    out.append(H2("7.4  Reporting output, inspected as an image"))
    out.append(P("Probe P8 rendered a Jinja2 HTML report and a two-page ReportLab PDF with a styled heading, a table, "
                 "a vector chart and page numbering. The PDF was converted to PNG with pdftoppm and inspected directly. "
                 "The table, the header band, the chart and the footer all render as intended, with no overlap or "
                 "clipping. The image below is that render."))
    out.append(SP(2))
    img = Image(os.path.join(EVID, "probe_report_p1-1.png"), width=104 * mm, height=104 * mm * 936 / 662)
    out.append(KeepTogether([img, Paragraph("Figure 2 - Page 1 of the probe PDF, rendered with pdftoppm and inspected. "
                                           "This is the reporting path Phase 8 will use.", S["caption"])]))
    out.append(SP(5))

    out.append(H2("7.5  Visual verification of the dashboard path"))
    out.append(P("Probe P9 launched Playwright's Chromium headless shell, loaded an inline dark-theme page and captured "
                 "a 900x420 screenshot. This matters because Phase 7 must be verified visually, not by reading HTML. The "
                 "screenshot below confirms the path works in this environment."))
    out.append(SP(2))
    img2 = Image(os.path.join(EVID, "probe_browser.png"), width=CONTENT_W, height=CONTENT_W * 420 / 900)
    out.append(KeepTogether([img2, Paragraph("Figure 3 - Headless Chromium screenshot of the render probe page.", S["caption"])]))
    out.append(SP(5))

    out.append(H2("7.6  Email and phone analysis paths"))
    out.append(P("Probe P3 resolved five MX records for gmail.com and two for proton.me in 0.01 to 0.07 s, and raised "
                 "NXDOMAIN for a non-existent domain, so domain-level email analysis can be built on real DNS without "
                 "any third-party service. Probe P4 parsed <font name='Courier'>+201001234567</font> as a valid Egyptian "
                 "mobile number with carrier Vodafone and time zone Africa/Cairo, and rejected the input "
                 "<font name='Courier'>12</font> with a parse exception. Both paths work offline. Neither can identify a "
                 "person, and the architecture does not pretend otherwise."))
    out.append(SP(4))
    return out
