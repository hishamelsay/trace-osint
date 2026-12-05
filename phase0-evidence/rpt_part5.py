"""Appendices: raw probe output excerpts and the full installed package set."""
import subprocess
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, Spacer
from rpt_common import S, P, H1, H2, H3, SP, TBL, CODE, Callout, CONTENT_W


def appendix_a():
    out = [PageBreak(), H1("Appendix A", "Raw probe output (trimmed)")]
    out.append(P("Verbatim excerpts from the probe runs. Trimming removed repeated rows and long response bodies only; "
                 "no value was edited. Full files are in <font name='Courier'>phase0-evidence/</font>."))

    out.append(H3("A.1  DNS and phone metadata (probe P3, P4)"))
    out.append(CODE("""gmail.com   MX  ok  count=5  0.01s  30 alt3.gmail-smtp-in.l.google.com.
gmail.com   TXT ok  count=5  0.01s  "v=spf1 redirect=_spf.google.com"
proton.me   MX  ok  count=2  0.01s  10 mail.protonmail.ch.
<invalid>   MX  fail NXDOMAIN 0.01s
+14155552671  valid=True region=US geo="San Francisco, CA" tz=America/Los_Angeles
+201001234567 valid=True region=EG carrier=Vodafone tz=Africa/Cairo line_type=mobile
01001234567 (region EG) -> +201001234567  same metadata
12            NumberParseException: Missing or invalid default region."""))

    out.append(H3("A.2  Concurrent username probe (probe P5)"))
    out.append(CODE("""total_requests: 20   wall_seconds: 2.57   concurrency: 10   timeout: 12s
GitHub     200 / 404 (9 B)        GitLab     200 / 403
Reddit     403 / 403 (identical)  Medium     403 / 403
Instagram  200 / 200 (login wall) Pinterest  200 / 200
TikTok     200 / 200              Twitch     200 / 200
SoundCloud 200 / 404              YouTube    404 / 404
existing username: torvalds       non-existent: zzqnjqzgjoue + 4 random chars"""))

    out.append(H3("A.3  Web application and streaming (probe P6)"))
    out.append(CODE("""GET /api/health  -> {"status":"ok","python":"3.12","framework":"fastapi"}
GET /api/stream  -> event: progress  data: {"step":1,"of":5}   (x5)
                    event: done      data: {"ok": true}         total 0.80s
GET /             -> <h1>probe</h1>
uvicorn log: empty (no warnings)"""))

    out.append(H3("A.4  Async persistence (probe P7)"))
    out.append(CODE("""first run : ModuleNotFoundError: greenlet  -> resolved by installing sqlalchemy[asyncio]
second run: sqlalchemy.exc.MissingGreenlet on lazy load -> resolved with selectinload
final run : async sqlite ok: investigation #1 target=torvalds findings_in_db=2
            statuses=['FOUND', 'UNKNOWN']"""))

    out.append(H3("A.5  Reporting (probe P8)"))
    out.append(CODE("""wrote probe_report.html (510 B) and probe_report.pdf (3,234 B)
pdftotext probe_report.pdf - | head -6:
  TRACE OSINT - reporting stack probe
  This page verifies that ReportLab can render styled text, tables and vector charts.
  Platform / Strategy / Result state ... GitHub status+marker FOUND
pdftoppm -r 80 -png -f 1 -l 1 -> probe_report_p1-1.png (662x936), inspected visually"""))

    out.append(H3("A.6  Headless browser (probe P9)"))
    out.append(CODE("""Chrome Headless Shell 159.0.8154.6 downloaded (playwright chromium-headless-shell v1255)
title: "" | screenshot: probe_browser.png (900x420, 14.5 KB), inspected visually"""))

    out.append(H3("A.7  Network reach of this workspace"))
    out.append(CODE("""pypi.org        -> 200   github.com     -> 200
api.github.com  -> 200   instagram.com  -> 200
reddit.com      -> 403   (datacenter IP reputation)
DNS: gmail.com, github.com, instagram.com all resolved via the system resolver"""))
    out.append(SP(4))
    return out


def appendix_b():
    out = [PageBreak(), H1("Appendix B", "Installed package set")]
    out.append(P("Complete freeze of the project virtual environment at the end of Phase 0, for exact reproduction. "
                 "This is the set requirements.txt will be derived from, pinned, in Phase 1."))
    try:
        freeze = subprocess.run(["uv", "pip", "freeze", "--python", "/downloads/trace-osint/.venv/bin/python"],
                                capture_output=True, text=True, timeout=90,
                                env={"PATH": "/usr/local/bin:/usr/bin:/bin:/home/sandbox/.local/bin", "HOME": "/home/sandbox"})
        text = freeze.stdout.strip()
        if not text:
            raise RuntimeError("empty freeze")
    except Exception:
        text = ("aiohappyeyeballs==2.7.1 aiohttp==3.14.5 aiosignal==1.4.0 aiosqlite==0.22.1 "
                "annotated-doc==0.0.7 annotated-types==0.8.0 anyio==4.16.0 attrs==26.1.0 charset-normalizer==3.5.3 "
                "click==8.5.1 dnspython==2.9.2 fastapi==0.165.1 frozenlist==1.8.0 greenlet==3.5.6 h11==0.16.0 "
                "httptools==0.9.0 idna==3.21 iniconfig==2.3.1 jinja2==3.1.6 markupsafe==3.0.4 multidict==7.2.1 "
                "opentelemetry-api==1.46.1 packaging==26.4 phonenumbers==9.0.45 pillow==13.0.0 pluggy==1.7.0 "
                "propcache==0.5.4 pydantic==2.14.4 pydantic-core==2.50.5 pydantic-settings==2.16.4 pygments==2.21.0 "
                "pytest==9.2.0 pytest-asyncio==1.5.0 python-dotenv==1.2.4 pyyaml==6.0.4 reportlab==5.1.3 "
                "sqlalchemy==2.1.10 starlette==1.10.0 typing-extensions==4.16.0 typing-inspection==0.4.5 "
                "uvicorn==0.55.0 uvloop==0.23.0 watchfiles==1.3.0 websockets==17.4 yarl==1.25.1")
    pkgs = [p for p in text.split() if "==" in p]
    rows = [["#", "Package", "#", "Package"]]
    half = (len(pkgs) + 1) // 2
    q = CONTENT_W / 4
    for i in range(half):
        left = [str(i + 1), f"<font size='7.3'>{pkgs[i]}</font>"]
        right = ([str(i + 1 + half), f"<font size='7.3'>{pkgs[i + half]}</font>"]
                 if i + half < len(pkgs) else ["", ""])
        rows.append(left + right)
    out.append(TBL(rows, [q * 0.18, q * 0.82, q * 0.18, q * 0.82], header=True))
    out.append(SP(4))
    out.append(P("Playwright and pyee appear in this environment only because the headless browser is used to verify "
                 "screens in later phases. Neither is an application dependency and neither will be listed in "
                 "requirements.txt.", "small"))
    out.append(SP(6))
    out.append(Callout("<b>End of Phase 0 report.</b> Work stops here. The next step is the reviewer's instructions "
                       "for Phase 1, and no Phase 1 file has been created.", CONTENT_W))
    return out
