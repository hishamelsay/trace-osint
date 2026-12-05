"""Section 4 and Section 5 of the Phase 1.2 report."""

from __future__ import annotations

from reportlab.lib.units import mm

from p12_helpers import read, wrap
from rpt_common import BULLETS, CODE, CONTENT_W, H1, H2, H3, P, SP, TBL


def refusal(name: str) -> str:
    """The command, the exit status and the two lines that explain a refusal."""
    kept = []
    for line in read(name).splitlines():
        stripped = line.strip()
        if stripped.startswith("$ ") or stripped.startswith("exit status"):
            kept.append(stripped)
        elif '"startup refused' in line:
            kept.append(stripped)
        elif "SchemaNotMigrated:" in line:
            kept.append(stripped.split("SchemaNotMigrated: ", 1)[1].rstrip('\\n"}'))
        elif stripped.startswith("tables after") or stripped == "[]":
            kept.append(stripped)
    return wrap("\n".join(kept))


def section4():
    out = [H1(4, "Fix 2 - startup schema-version verification")]

    out.append(P("Requirements 5, 6 and 7: detect a missing version table, a database with no revision, an outdated "
                 "revision and a database already at head; fail startup with a clear actionable message when it is not "
                 "migrated; never stamp or migrate silently. All three live in "
                 "<font name='Courier'>app/db/schema_guard.py</font>, called once from the lifespan."))

    out.append(H2("4.1  Five states, one of which may serve traffic"))
    out.append(TBL([
        ["State", "What the database looks like", "Startup"],
        ["<font name='Courier'>missing_version_table</font>",
         "no <font name='Courier'>alembic_version</font> table at all", "refuses"],
        ["<font name='Courier'>no_revision</font>", "the table exists and holds no row", "refuses"],
        ["<font name='Courier'>outdated</font>", "a revision this code knows, but not the head", "refuses"],
        ["<font name='Courier'>unknown_revision</font>", "a revision this code has never heard of", "refuses"],
        ["<font name='Courier'>current</font>", "the head this code ships", "starts"],
    ], [40 * mm, 78 * mm, CONTENT_W - 118 * mm]))
    out.append(SP(3))
    out.append(P("Each state carries its own message, and every message names the database, the revision the database "
                 "records, the head this code expects, and the command that fixes it. The messages are built in one "
                 "place, <font name='Courier'>SchemaReport.message()</font>, so a caller and a reader see the same "
                 "words.", "small"))

    out.append(H2("4.2  The check is a read"))
    out.append(P("Two questions are asked of the database and nothing is written:", "small"))
    out.append(CODE('''async def _table_names(database: Database) -> set[str]:
    async with database.engine.connect() as connection:
        return set(await connection.run_sync(
            lambda sync_connection: sqlalchemy_inspect(sync_connection).get_table_names()))

async def _recorded_revisions(database: Database) -> list[str]:
    async with database.engine.connect() as connection:
        result = await connection.execute(text(f"SELECT version_num FROM {VERSION_TABLE}"))
        return [row[0] for row in result if row[0] is not None]

async def verify_schema(database: Database, *, head: str | None = None) -> str:
    """Return the recorded revision, or raise SchemaNotMigrated."""
    report = await inspect_schema(database, head=head)
    if not report.ok:
        raise SchemaNotMigrated(report)
    assert report.current is not None
    return report.current'''))
    out.append(P("No <font name='Courier'>INSERT</font>, <font name='Courier'>UPDATE</font>, "
                 "<font name='Courier'>CREATE</font> or Alembic command exists on this path. A refused startup disposes "
                 "the engine and exits; the database file is unchanged, which Section 6 measures."))

    out.append(H2("4.3  What a refusal looks like on a real process"))
    out.append(P("Three real uvicorn starts, each against a database in the state named. Each is a separate process "
                 "with its own exit status, not a unit test:", "small"))

    out.append(H3("An empty database file"))
    out.append(CODE(refusal("03_startup_unmigrated.txt")))
    out.append(H3("A database one migration behind"))
    out.append(CODE(refusal("04_startup_outdated.txt")))
    out.append(H3("A version table with no revision row"))
    out.append(CODE(refusal("05_startup_no_revision.txt")))

    out.append(H2("4.4  It never stamps and never migrates"))
    out.extend(BULLETS([
        "The application package contains no Alembic import on any request path, and the lifespan has no "
        "<font name='Courier'>create_schema</font> call (Section 3.2, evidence 09).",
        "Repair is a command a person runs. The message says which command and stops there; nothing is applied, "
        "nothing is stamped, and the process exits non-zero.",
        "The adoption route (Section 5.3) is <font name='Courier'>alembic stamp</font> typed by a human after checking "
        "the schema, and the tests prove it keeps every row.",
    ]))

    out.append(H2("4.5  Where the expected head comes from"))
    out.append(P("The application needs to know which revision it expects, but Alembic stays a development dependency "
                 "(<font name='Courier'>requirements-dev.txt</font>). A small generated module carries the answer, so "
                 "the runtime compares strings and never imports Alembic:", "small"))
    out.append(CODE('''$ cat app/db/schema_head.py          # written by scripts/write_schema_head.py
SCHEMA_HEAD = "0002_findings_confidence_range"

#: Every revision in the chain, oldest first.
KNOWN_REVISIONS: tuple[str, ...] = ("72b110d04877", "0002_findings_confidence_range")'''))
    out.append(P("The generated file cannot drift: <font name='Courier'>tests/test_migrations.py</font> asserts that "
                 "<font name='Courier'>SCHEMA_HEAD</font> and <font name='Courier'>KNOWN_REVISIONS</font> still match "
                 "what <font name='Courier'>migrations/</font> contains, so a forgotten "
                 "<font name='Courier'>scripts/write_schema_head.py</font> run fails the suite instead of reaching a "
                 "database."))
    return out


def section5():
    out = [H1(5, "Fix 3 - the documented startup sequence")]

    out.append(P("Requirement 4 asks for the startup order to be documented: install, configure, migrate, verify, "
                 "start. It is now the first thing in the README's Run section, and the application enforces step 4 "
                 "instead of trusting the reader to run it."))

    out.append(H2("5.1  The sequence, end to end"))
    out.append(CODE('''# 1. install dependencies
uv pip install --python ./.venv/bin/python -r requirements-dev.txt
# 2. configure the environment
cp .env.example .env                   # TRACE_DATABASE_URL, TRACE_ENVIRONMENT, ...
# 3. apply the migration chain
./.venv/bin/alembic upgrade head
# 4. verify the revision the database records
./.venv/bin/alembic current            # must print 0002_findings_confidence_range (head)
# 5. start the application
./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000'''))
    out.append(P("Run in order against a database that does not exist yet, with the health endpoint answering at the "
                 "end:", "small"))
    out.append(CODE(wrap(read("08_documented_sequence.txt"))))

    out.append(H2("5.2  Documentation updated"))
    out.append(TBL([
        ["Document", "What was added"],
        ["<font name='Courier'>README.md</font>",
         "Status raised to Phase 1.2; the mandatory five-step startup sequence with what happens when step 4 is "
         "skipped; the Database and migrations section split into production workflow, test database initialisation, "
         "legacy adoption, startup verification states and the development utility; test count updated."],
        ["<font name='Courier'>docs/architecture.md</font>",
         "New packages in the table (<font name='Courier'>schema_guard</font>, <font name='Courier'>schema_head</font>, "
         "<font name='Courier'>migrations</font>); the Schema and migrations section rewritten around ownership, the "
         "five states, the three workflows and the migration mechanics."],
        ["<font name='Courier'>docs/decisions.md</font>",
         "Decision I: Alembic owns the schema, startup only verifies it, with the reason and the enforcement points."],
        ["<font name='Courier'>app/db/session.py</font>",
         "The <font name='Courier'>create_schema</font> docstring now states it is a test and development utility, "
         "not a startup path."],
    ], [42 * mm, CONTENT_W - 42 * mm]))

    out.append(H2("5.3  Three workflows, kept apart"))
    out.append(TBL([
        ["Workflow", "Command", "What it does", "Rows"],
        ["Production migration",
         "<font name='Courier'>alembic upgrade head</font>",
         "Applies pending migrations; the application then verifies and starts",
         "Preserved"],
        ["Test database initialisation",
         "fixture -> <font name='Courier'>app/db/migrations.py</font>",
         "Runs the same chain on a temporary file, then starts the application",
         "Temporary"],
        ["Legacy adoption",
         "<font name='Courier'>alembic stamp head</font> then <font name='Courier'>upgrade head</font>",
         "Records the revision once, by hand, after a human checks the schema",
         "Preserved"],
    ], [34 * mm, 44 * mm, CONTENT_W - 100 * mm, 22 * mm]))
    out.append(SP(4))
    out.append(P("Adoption, measured on a database that was written before Alembic existed: it refuses to start, one "
                 "stamp adopts it, and the row it already held is still served afterwards.", "small"))
    out.append(CODE(wrap(read("07_legacy_adoption.txt").replace('\\n"}', ""))))
    return out
