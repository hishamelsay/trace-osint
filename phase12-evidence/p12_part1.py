"""Cover, Section 1, Section 2 and Section 3 of the Phase 1.2 report."""

from __future__ import annotations

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import (NextPageTemplate, PageBreak, Paragraph, Spacer, Table, TableStyle)

from p12_helpers import git_head, read, shorten_alembic, tracked_count, wrap
from rpt_common import (ACCENT, BULLETS, CODE, CONTENT_W, CYAN, Callout, H1, H2, H3,
                        MARGIN, NAVY, NAVY_SOFT, P, PAGE_H, PAGE_W, S, SP, TBL)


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
    canv.drawString(MARGIN, PAGE_H - 33 * mm, "ACADEMIC SOFTWARE ENGINEERING PROJECT  /  PHASE 1.2 REPORT")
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
    out.append(Paragraph("Phase 1.2 Report: Production Database Migration Lifecycle", S["subtitle"]))
    out.append(Spacer(1, 14 * mm))
    meta = [
        ("Phase", "1.2 - database lifecycle correction, required before Phase 2"),
        ("Completion status", "COMPLETE - every requirement of the directive answered, nothing from Phase 2 started"),
        ("Test state", "67 tests, 0 failures, 1 warning from a third-party package"),
        ("Report version", "1.2"),
        ("Date", "5 December 2026"),
        ("Git", f"branch main; Phase 1.1 snapshot cf32cf3, correction in {head}"),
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
        "<font color='#FFFFFF'><b>What this report answers.</b></font> <font color='#C9DCEE'>The review found that the "
        "FastAPI lifespan still created the schema with <font name='Courier'>create_all</font>, so a fresh database "
        "could hold application tables with no <font name='Courier'>alembic_version</font> row and the next migration "
        "would fail on tables that already existed. The lifespan no longer touches the schema. It reads the recorded "
        "revision and either starts or refuses to start with an actionable error, and Alembic is now the only thing "
        "that creates, changes or stamps a database. The defect is reproduced in Section 2 against the Phase 1.1 "
        "commit, the fix is shown with real process output in Sections 3 to 5, and the reviewer's six lifecycle tests "
        "plus one extra are quoted with their output in Section 6. Every claim is followed by the command that "
        "produced it.</font>",
        S["covermeta"]))
    out.append(NextPageTemplate("main"))
    out.append(PageBreak())
    return out


def section1():
    head, subject = git_head()
    out = [H1(1, "Phase information")]
    out.append(TBL([
        ["Field", "Value"],
        ["Phase number", "1.2 (production database migration lifecycle correction)"],
        ["Directive", "Production Database Migration Lifecycle Correction - 1 issue, 8 required fixes, 6 migration tests"],
        ["Completion status", "COMPLETE - every requirement answered in Sections 3 to 7 with the output that proves it"],
        ["Phase 2 status", "Not started. No engine, scanner, analyser, dashboard or report code was added."],
        ["Baseline under review", "Phase 1.1 snapshot at cf32cf3 (the archive the reviewer inspected)"],
        ["Correction committed", f"<font name='Courier'>{head}</font> - {subject}"],
        ["Tests", "67 tests, 0 failures, 1 warning from a third-party package (Section 7)"],
        ["Working directory", "/downloads/trace-osint"],
        ["Tracked files", f"{tracked_count()}"],
        ["Report version", "1.2, 5 December 2026"],
    ], [38 * mm, CONTENT_W - 38 * mm]))
    out.append(SP(6))
    out.append(Callout(
        "<b>How to read this report.</b> Section 2 shows the defect in the reviewer's terms, reproduces it against the "
        "Phase 1.1 code and shows what it costs a caller. Sections 3 to 5 answer the eight required fixes in order: "
        "the lifespan stops creating the schema (3), startup verifies the revision and refuses when it is wrong (4), "
        "and the mandatory startup sequence plus the three documented workflows (production, tests, legacy adoption) "
        "are in 5. Section 6 quotes the six migration tests the directive asked for, plus one for a revision this "
        "code does not know. Section 7 is the full suite, Section 8 the git and evidence record, Section 9 what is "
        "still imperfect. Raw output is reproduced verbatim in monospace blocks and the evidence files travel with "
        "the snapshot in <font name='Courier'>phase12-evidence/</font>.", CONTENT_W))
    return out


def section2():
    out = [H1(2, "The defect")]

    out.append(P("The reviewer's finding was specific: the application's lifespan called "
                 "<font name='Courier'>await database.create_schema()</font>, which runs "
                 "<font name='Courier'>Base.metadata.create_all()</font>. That is a second, silent entry point to the "
                 "schema next to the Alembic chain. A fresh database started that way contains the application tables "
                 "and no <font name='Courier'>alembic_version</font> row, so the next "
                 "<font name='Courier'>alembic upgrade head</font> tries to create tables that already exist and fails."))

    out.append(H2("2.1  The code that caused it"))
    out.append(P("The Phase 1.1 lifespan, from <font name='Courier'>app/main.py</font> at cf32cf3:", "small"))
    out.append(CODE('''@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Create the schema on startup and dispose the engine on shutdown."""
    database = Database(resolved.database_url, echo=resolved.database_echo)
    app.state.db = database
    app.state.started_at = time.monotonic()
    await database.create_schema()          # <- create_all: a second schema entry point
    logger.info("application started", extra={...})
    try:
        yield
    finally:
        await database.dispose()'''))

    out.append(H2("2.2  The cost, reproduced"))
    out.append(P("The Phase 1.1 application is checked out from cf32cf3 into a git worktree and started against a "
                 "database file that does not exist yet. It starts, answers, and leaves four tables with no revision "
                 "history. The same probe against the corrected code refuses and leaves an empty file:", "small"))
    out.append(CODE(wrap(read("15_baseline_counterfactual.txt"))))

    out.append(H2("2.3  And then the migration fails"))
    out.append(P("On the database the Phase 1.1 lifespan built, the first migration aborts because the tables are "
                 "already there. The documented repair - a single <font name='Courier'>stamp</font> - then adopts the "
                 "database without touching a row:", "small"))
    out.append(CODE(wrap(shorten_alembic(read("14_defect_reproduction.txt")))))

    out.append(H2("2.4  Why the Phase 1.1 tests did not catch it"))
    out.append(P("Every Phase 1.1 test built its database through the lifespan, so the tests were the thing being "
                 "tested: the application created the schema and then used it, and nothing ever asked whether a "
                 "database could arrive already built, half built, or built by an older release. The correction "
                 "therefore changes the fixture as well as the code: tests now run the migration chain first, "
                 "because that is the only way a real database reaches the application."))
    return out


def section3():
    out = [H1(3, "Fix 1 - the application no longer creates the schema")]

    out.append(P("Requirements 1, 2, 3 and 8: no automatic schema creation in the lifespan, "
                 "<font name='Courier'>create_schema()</font> kept only for tests and a documented development "
                 "utility, Alembic as the single authority, existing data preserved."))

    out.append(H2("3.1  The lifespan now"))
    out.append(CODE('''@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Verify the schema revision on startup, dispose the engine on shutdown."""
    database = Database(resolved.database_url, echo=resolved.database_echo)
    app.state.db = database
    try:
        revision = await verify_schema(database)          # a read; never a write
    except SchemaNotMigrated as refusal:
        await database.dispose()
        logger.error(
            "startup refused: database is not at the expected schema revision",
            extra={"schema_state": refusal.state.value, "schema_revision": refusal.current,
                   "schema_head": refusal.report.head, "database_dialect": database.dialect,
                   "environment": resolved.environment},
        )
        raise
    app.state.schema_revision = revision
    app.state.started_at = time.monotonic()
    logger.info("application started", extra={..., "schema_revision": revision})
    try:
        yield
    finally:
        await database.dispose()'''))

    out.append(H2("3.2  create_schema() survives, but nothing in the application calls it"))
    out.append(TBL([
        ["Caller", "Uses create_schema", "Why"],
        ["<font name='Courier'>app/main.py</font> (lifespan)", "No", "Removed in this phase; startup only verifies"],
        ["<font name='Courier'>app/api</font>, <font name='Courier'>app/core</font>, repositories", "No", "The request path never touches the schema"],
        ["<font name='Courier'>tests/test_schema_lifecycle.py</font>", "Yes", "Builds the pre-Alembic database the adoption tests need"],
        ["<font name='Courier'>tests/test_migrations.py</font>", "Yes", "Builds a legacy database for the stamp test"],
        ["<font name='Courier'>scripts/dev_create_schema.py</font>", "Yes", "Documented utility for a throwaway dev database"],
        ["<font name='Courier'>scripts/capture_evidence_11.sh</font>", "Yes", "Reproduces the Phase 1.1 behaviour for evidence"],
    ], [58 * mm, 26 * mm, CONTENT_W - 84 * mm]))
    out.append(SP(4))
    out.append(P("The audit is mechanical rather than by eye, and one of the new tests runs it: no call to "
                 "<font name='Courier'>create_all</font>, <font name='Courier'>drop_all</font>, "
                 "<font name='Courier'>create_schema</font>, <font name='Courier'>stamp</font> or "
                 "<font name='Courier'>upgrade</font> exists anywhere in <font name='Courier'>app/</font>.", "small"))
    out.append(CODE(wrap(read("09_no_schema_mutation_audit.txt", limit=1400))))

    out.append(H2("3.3  One authority, stated plainly"))
    out.append(TBL([
        ["Action", "Who may do it", "How"],
        ["Create the schema for a new database", "Alembic, run by a person", "<font name='Courier'>alembic upgrade head</font>"],
        ["Change the schema", "Alembic, through a versioned migration", "<font name='Courier'>alembic revision</font> + <font name='Courier'>upgrade head</font>"],
        ["Adopt a pre-Alembic database", "A person, once, after checking the schema", "<font name='Courier'>alembic stamp head</font>"],
        ["Build a test database", "The test fixture", "migration chain through <font name='Courier'>app/db/migrations.py</font>"],
        ["Build a throwaway dev database", "A developer, explicitly", "<font name='Courier'>scripts/dev_create_schema.py</font>"],
        ["Read the revision", "The application, at startup", "<font name='Courier'>app/db/schema_guard.py</font>"],
    ], [52 * mm, 48 * mm, CONTENT_W - 100 * mm]))
    out.append(SP(3))
    out.append(P("Nothing on that list lets the running application write the schema, which is what requirement 8 asks "
                 "for and what keeps existing rows safe: a refused startup opens a read transaction and closes it."))
    return out
