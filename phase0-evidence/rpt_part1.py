"""Cover page, Section 1 (Phase Information), Section 2.1-2.2 (environment + probes)."""
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer, PageBreak, NextPageTemplate, Table, TableStyle
from rpt_common import (S, P, H1, H2, H3, SP, BULLETS, TBL, CODE, Callout, HRule,
                        NAVY, NAVY_SOFT, ACCENT, CYAN, MUTED, LINE, BG_SOFT, CONTENT_W,
                        PAGE_W, PAGE_H, MARGIN)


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
    out.append(Paragraph("Phase 0 Report: Environment Inspection and Architecture", S["subtitle"]))
    out.append(Spacer(1, 16 * mm))

    meta = [
        ("Phase", "0 of 10 - Environment Inspection and Architecture"),
        ("Completion status", "COMPLETE (Phase 0 deliverables only)"),
        ("Implementation state", "No application source code written; Phase 1 not started"),
        ("Report version", "1.0"),
        ("Date", "5 December 2026"),
        ("Working directory", "/downloads/trace-osint"),
        ("Interpreter", "CPython 3.12.16 in project venv (system Python 3.10.12)"),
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
        "<font color='#FFFFFF'><b>Scope of this report.</b></font> <font color='#C9DCEE'>Phase 0 asks for one thing: "
        "inspect the real environment, then propose the architecture, roadmap, risks and initial structure. Nothing in "
        "this report is projected or assumed. Every environment fact below was produced by a command executed in this "
        "workspace, and the raw outputs are listed in Appendix A and stored alongside this document in "
        "<font name='Courier' size='8'>phase0-evidence/</font>. Where the environment does not meet a stated requirement, "
        "the gap is reported as a gap, with the mitigation that was actually tested.</font>", S["covermeta"]))
    out.append(NextPageTemplate("main"))
    out.append(PageBreak())
    return out


def section1():
    out = [H1(1, "Phase Information")]
    rows = [
        ["Field", "Value"],
        ["Phase number", "0"],
        ["Phase name", "Environment Inspection and Architecture"],
        ["Completion status", "<b>COMPLETE</b> - all five Phase 0 deliverables produced (environment assessment, architecture proposal, implementation roadmap, technical risks, initial project structure proposal). Phase 1 has <b>not</b> been started."],
        ["Date and time of execution", "5 December 2026, 02:52 to 03:00 (Africa/Cairo)"],
        ["Executed by", "Autonomous implementation agent, working the role set defined in the directive (architecture, backend, asyncio, OSINT research, frontend, UI/UX, database, QA, security, documentation)."],
        ["Project", "TRACE OSINT - Digital Footprint Intelligence Platform"],
        ["Directive received", "5 December 2026, 02:52 (project owner, WhatsApp message wamid...AEF1B295...F52140A126)"],
        ["Working directory", "/downloads/trace-osint"],
        ["Report version", "1.0"],
        ["Awaiting", "Reviewer instructions before any Phase 1 work"],
    ]
    out.append(TBL(rows, [46 * mm, CONTENT_W - 46 * mm]))
    out.append(SP(6))
    out.append(Callout(
        "<b>Honesty statement.</b> This is a Phase 0 report, so it reports <i>no application features</i>. "
        "Zero of the nine academic requirements are implemented at this point; Section 9 states that explicitly rather "
        "than listing partial credit. What was executed is a set of nine environment capability probes, and their real "
        "outputs are quoted in Section 7 and Appendix A. No test result in this document was inferred, estimated or "
        "copied from documentation.", CONTENT_W))
    out.append(SP(4))
    return out


def section2_env():
    out = [H1(2, "Work Completed")]
    out.append(P("Phase 0 work had four parts: (a) inspect the actual runtime, toolchain and network reach of this "
                 "workspace; (b) provision a Python 3.11+ interpreter, since the system interpreter does not satisfy the "
                 "directive, and prove the full dependency stack installs and imports; (c) run capability probes against "
                 "the specific mechanisms the application will depend on (DNS lookups, phone metadata, concurrent HTTP "
                 "checks, FastAPI plus Server-Sent Events, async SQLite, Jinja2 plus ReportLab, headless browser); "
                 "(d) turn those measurements into an architecture, a module contract, a roadmap and a risk register."))

    out.append(H2("2.1  Environment assessment (verified)"))
    rows = [
        ["Item", "Verified value", "How it was verified"],
        ["Host", "Linux x86_64 container (kernel 7.3.4), non-root user <font name='Courier'>sandbox</font> (uid 1000), no sudo", "uname -a; id; sudo -n true"],
        ["CPU", "1 vCPU", "nproc"],
        ["Memory", "about 1.0 GiB RAM", "free -g"],
        ["Disk", "504 GB total, 497 GB free", "df -h /"],
        ["System Python", "<b>3.10.12</b> - does <b>not</b> satisfy the directive's 3.11+ requirement", "python3 -V"],
        ["Provisioned interpreter", "<b>CPython 3.12.16</b> standalone build (uv-managed), project venv at <font name='Courier'>.venv</font>", "uv python install 3.12; .venv/bin/python -V"],
        ["Package tooling", "pip 24.0, uv 0.13.8, PyPI reachable", "pip3 download fastapi"],
        ["Outbound network", "HTTPS 200 from pypi.org, github.com, api.github.com; outbound requests to 10 social platforms returned responses", "curl; probe_async_username.py"],
        ["DNS", "system resolver answers; MX/TXT/NXDOMAIN handling via dnspython", "probe_dns_phone.py"],
        ["System tooling", "git 2.34.1, node, npm, pdftoppm, pdftotext, qpdf, ImageMagick, ffmpeg", "which"],
        ["UI verification path", "Playwright with Chromium headless shell 159 installed (125.7 MiB) and confirmed able to render and screenshot a local page", "probe_browser.py"],
        ["Privilege limits", "no root, no apt installs, no systemd, no Docker daemon", "sudo -n true; apt-cache policy python3.11"],
        ["Writable paths", "/downloads/trace-osint (project), /home/sandbox, /tmp", "touch tests"],
    ]
    out.append(TBL(rows, [32 * mm, 88 * mm, CONTENT_W - 120 * mm]))
    out.append(SP(5))

    out.append(H2("2.2  Capability probes executed"))
    rows = [
        ["ID", "Probe", "Question it answers", "Result"],
        ["P1", "Environment inventory", "What runtime, tooling and privileges exist?", "Recorded in 2.1"],
        ["P2", "Dependency installation", "Does the required stack install and import on the provisioned interpreter?", "<b>PASS</b> - 19 s, 17 direct packages"],
        ["P3", "DNS and MX checks", "Can email-domain analysis be built on real DNS?", "<b>PASS</b> - MX/TXT in 0.01-0.07 s, NXDOMAIN handled"],
        ["P4", "Phone number metadata", "Can phone validation and metadata run offline?", "<b>PASS</b> - valid, invalid and region-less inputs behave"],
        ["P5", "Concurrent username probe", "Does bounded concurrency work, and are status codes usable as evidence?", "<b>PASS with finding</b> - 20 requests in 2.57 s; status codes alone proved insufficient on 6 of 10 platforms"],
        ["P6", "Web app and SSE", "Can FastAPI serve JSON and stream live progress?", "<b>PASS</b> - health 200; 5 SSE events plus done in 0.80 s"],
        ["P7", "Async persistence", "Does async SQLite through SQLAlchemy persist related rows?", "<b>PASS</b> - investigation with 2 findings read back"],
        ["P8", "Reporting stack", "Do Jinja2 HTML and ReportLab PDF output render correctly?", "<b>PASS</b> - 2-page PDF rendered to image and inspected"],
        ["P9", "Headless browser", "Can the dashboard be visually verified in later phases?", "<b>PASS</b> - screenshot rendered"],
    ]
    out.append(TBL(rows, [10 * mm, 40 * mm, 62 * mm, CONTENT_W - 112 * mm]))
    out.append(SP(4))
    out.append(P("Each probe is a standalone script under <font name='Courier'>phase0-evidence/</font>, together with its "
                 "raw output. These are environment probes, not application tests; Section 6 says so explicitly.", "small"))
    return out
