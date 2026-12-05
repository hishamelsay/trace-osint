"""Section 6 to 9 and the appendices of the Phase 1.2 report."""

from __future__ import annotations

from reportlab.lib.units import mm
from reportlab.platypus import PageBreak

from p12_helpers import (git_head, pytest_summary, pytest_warning, read, shorten_alembic,
                         tracked_count, wrap)
def CASE_ROW(name: str, text: str) -> str:
    """Test name on its own line, the assertion under it."""
    return (f"<font name='Courier' size='7.2'>{name}</font><br/><font size='8'>{text}</font>")


from rpt_common import BULLETS, CODE, CONTENT_W, Callout, H1, H2, H3, P, SP, TBL

MODULE_COUNTS = [
    ("tests/test_target_validation.py", "17", "Username, email and phone rules; field-level detail; duplicates; cap"),
    ("tests/test_states.py", "12", "The five result states; a transport status never becomes NOT_FOUND"),
    ("tests/test_schema_lifecycle.py", "7", "New in Phase 1.2 - the lifecycle cases A to G (Section 6)"),
    ("tests/test_health.py", "5", "Health payload, database probe, request-id echo, OpenAPI"),
    ("tests/test_investigations.py", "5", "Create, get, list, 404, survival across instances"),
    ("tests/test_migrations.py", "5", "Schema equals metadata, downgrade, adoption, constraint, generated head"),
    ("tests/test_repositories.py", "5", "Eager loading, evidence and confidence guards, cascade delete"),
    ("tests/test_errors.py", "5", "Error envelope, per-field details, generic 500"),
    ("tests/test_settings_isolation.py", "4", "Per-application cap, region, no leakage, no global read"),
    ("tests/test_transactions.py", "2", "Failed commit is a 500; successful write is committed"),
]


def section6():
    out = [H1(6, "The migration lifecycle tests")]

    out.append(P("The directive lists six cases, A to F. All six are in "
                 "<font name='Courier'>tests/test_schema_lifecycle.py</font>, each on its own temporary database, each "
                 "starting a real ASGI lifespan rather than calling the guard directly. A seventh case, G, covers the "
                 "state the directive's list implies but does not name: a database written by a newer checkout."))

    out.append(H2("6.1  What each case asserts"))
    out.append(TBL([
        ["Case", "Test and assertion"],
        ["A", CASE_ROW("test_a_a_fresh_database_is_usable_after_upgrade_head",
                                "The application refuses the empty file, <font name='Courier'>upgrade head</font> fixes it, then health, create and list all answer, and the recorded revision is the head")],
        ["B", CASE_ROW("test_b_startup_against_an_unmigrated_database_creates_no_tables",
                                "Two unmigrated databases: an empty file (refused, still zero tables) and a pre-Alembic one (refused, same tables, same row, no <font name='Courier'>alembic_version</font> added)")],
        ["C", CASE_ROW("test_c_startup_against_an_outdated_revision_reports_both_revisions",
                                "One migration behind: refused as <font name='Courier'>outdated</font>, message names both revisions and the command")],
        ["D", CASE_ROW("test_d_startup_at_the_current_head_succeeds",
                                "At head: starts, health 200, <font name='Courier'>app.state.schema_revision</font> equals the head")],
        ["E", CASE_ROW("test_e_an_existing_database_is_adopted_by_stamp_and_keeps_its_rows",
                                "A stamped legacy database starts and serves the row it held before adoption")],
        ["F", CASE_ROW("test_f_the_application_never_creates_or_changes_the_schema",
                                "Source audit of <font name='Courier'>app/</font> for any schema-mutating call, plus behavioural proof that a refused start writes nothing and a second start does not restamp")],
        ["G", CASE_ROW("test_g_a_revision_this_code_does_not_know_is_refused",
                                "A forged revision id is refused as <font name='Courier'>unknown_revision</font> and the message lists the chain this code knows")],
    ], [18 * mm, CONTENT_W - 18 * mm]))

    out.append(H2("6.2  The run"))
    out.append(P("Verbatim, from <font name='Courier'>phase12-evidence/02_schema_lifecycle_tests.txt</font>:", "small"))
    out.append(CODE(wrap(read("02_schema_lifecycle_tests.txt"))))

    out.append(H2("6.3  The two cases worth reading in full"))
    out.append(H3("B - a refused start leaves the database exactly as it was"))
    out.append(CODE('''async def test_b_startup_against_an_unmigrated_database_creates_no_tables(tmp_path):
    empty_path = tmp_path / "empty.db"
    application = create_app(make_settings(empty_path, "empty"))
    with pytest.raises(SchemaNotMigrated) as refusal:
        async with application.router.lifespan_context(application):
            pass
    assert refusal.value.state is SchemaState.MISSING_VERSION_TABLE
    assert "alembic upgrade head" in str(refusal.value)
    assert table_names(empty_path) == set()          # nothing was created

    await make_legacy_database(legacy_path, "written before alembic")
    before = table_names(legacy_path)
    application = create_app(make_settings(legacy_path, "legacy"))
    with pytest.raises(SchemaNotMigrated) as refusal:
        async with application.router.lifespan_context(application):
            pass
    assert table_names(legacy_path) == before        # same tables
    assert "alembic_version" not in before           # nothing stamped
    assert labels == ["written before alembic"]      # same row'''))
    out.append(H3("F - the audit that keeps the application out of the schema"))
    out.append(CODE('''forbidden = re.compile(
    r"(\\.create_all\\(|\\.drop_all\\(|\\.create_schema\\(|command\\.(stamp|upgrade)\\(|\\.stamp\\()")
for path in sorted(APP_DIR.rglob("*.py")):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.lstrip()
        if stripped.startswith("#") or stripped.startswith(("def ", "async def ")):
            continue                              # definitions are allowed; calls are not
        if forbidden.search(line):
            offenders.append(f"{path.relative_to(PROJECT_ROOT)}:{number}: {line.strip()}")
assert offenders == []'''))
    out.append(P("The audit is what stops the next contributor from reintroducing the defect in a different shape: a "
                 "call to <font name='Courier'>create_all</font> in a lifespan, a startup hook, or a repository "
                 "fails this test, not a review."))
    return out


def section7():
    out = [H1(7, "The full suite")]

    out.append(H2("7.1  Command and result"))
    out.append(TBL([
        ["Item", "Value"],
        ["Command", "<font name='Courier'>./.venv/bin/python -m pytest -q</font>"],
        ["Collected", "67"],
        ["Passed", "67"],
        ["Failed", "0"],
        ["Warnings", "1 - from a third-party package, not project code (7.3)"],
        ["Summary line", f"<font name='Courier'>{pytest_summary()}</font>"],
    ], [34 * mm, CONTENT_W - 34 * mm]))

    out.append(H2("7.2  Tests per module"))
    rows = [["Module", "Tests", "What it covers"]] + [[f"<font name='Courier'>{m}</font>", c, w]
                                                      for m, c, w in MODULE_COUNTS]
    rows.append(["<b>Total</b>", "<b>67</b>", "60 from Phase 1 and 1.1 unchanged, 7 new in Phase 1.2"])
    out.append(TBL(rows, [66 * mm, 13 * mm, CONTENT_W - 79 * mm]))

    out.append(H2("7.3  The one warning"))
    out.append(P("It comes from FastAPI's own telemetry import, is present since Phase 1, and is listed rather than "
                 "suppressed:", "small"))
    out.append(CODE(wrap(pytest_warning(), width=96)))

    out.append(H2("7.4  The application still serves"))
    out.append(P("A real uvicorn process, migrated database, driven with curl "
                 "(<font name='Courier'>phase12-evidence/06_startup_at_head.txt</font>):", "small"))
    out.append(CODE(wrap(read("06_startup_at_head.txt", limit=1800))))
    return out


def section8():
    head, subject = git_head()
    out = [H1(8, "Git, evidence and the snapshot")]

    out.append(H2("8.1  Commits"))
    out.append(TBL([
        ["Commit", "Message", "Contents"],
        ["<font name='Courier'>58dc2c3</font>", "Phase 1: backend foundation", "The snapshot the reviewer first inspected"],
        ["<font name='Courier'>74ce2ac</font>", "Phase 1.1: settings isolation, Alembic migrations, transaction scope",
         "The settings fix, the validation module, migrations, three test modules, four documents"],
        ["<font name='Courier'>14e23e5</font>", "Phase 1.1: evidence captures, report and snapshot",
         "The phase11-evidence directory, its generators and the Phase 1.1 report"],
        ["<font name='Courier'>cf32cf3</font>", "Phase 1.1: refresh repo-state evidence and report",
         "The repository state the reviewer inspected for this phase"],
        [f"<font name='Courier'>{head}</font>", subject,
         "The lifecycle correction: schema guard, generated head, six plus one lifecycle tests, the migration helper, "
         "the dev utility, the documentation and this report"],
    ], [24 * mm, 60 * mm, CONTENT_W - 84 * mm]))
    out.append(SP(4))
    out.append(P(f"Working tree clean at delivery; {tracked_count()} tracked files. Evidence files 17 to 19 were "
                 f"captured at the commit above, and the snapshot's HEAD is one commit later: that commit adds those "
                 f"three files and this rebuilt report, and nothing else. A commit cannot list itself, so it is the only "
                 f"difference between the log in evidence 17 and the history inside the zip."))

    out.append(H2("8.2  Evidence files in this phase"))
    out.append(TBL([
        ["File", "What it shows"],
        ["<font name='Courier'>01_pytest_full.txt</font>", "The complete suite quoted in Section 7"],
        ["<font name='Courier'>02_schema_lifecycle_tests.txt</font>", "The seven lifecycle tests, verbose"],
        ["<font name='Courier'>03_startup_unmigrated.txt</font>", "A real uvicorn start against an empty database: exit 3, no tables created"],
        ["<font name='Courier'>04_startup_outdated.txt</font>", "A real start one migration behind: exit 3, both revisions named"],
        ["<font name='Courier'>05_startup_no_revision.txt</font>", "A real start with an empty version row: exit 3"],
        ["<font name='Courier'>06_startup_at_head.txt</font>", "A real start at head: health, create, list, and the startup line with the revision"],
        ["<font name='Courier'>07_legacy_adoption.txt</font>", "Refused, stamped, then served - with the row intact"],
        ["<font name='Courier'>08_documented_sequence.txt</font>", "The README sequence run in order on a new database"],
        ["<font name='Courier'>09_no_schema_mutation_audit.txt</font>", "grep proof that no schema mutation and no Alembic import sits in app/"],
        ["<font name='Courier'>10_alembic_lifecycle.txt</font>", "Upgrade, current, schema dump, downgrade on a fresh database"],
        ["<font name='Courier'>11_dependencies.txt</font>", "Installed versions, pip check, Alembic version"],
        ["<font name='Courier'>12_import_graph.txt</font>", "Module graph and cycle check"],
        ["<font name='Courier'>13_repository_hygiene.txt</font>", "No tracked database, environment or credential file"],
        ["<font name='Courier'>14_defect_reproduction.txt</font>", "The reviewer's failure reproduced, and the documented repair"],
        ["<font name='Courier'>15_baseline_counterfactual.txt</font>", "The same probe against the Phase 1.1 code: it creates the tables and serves"],
        ["<font name='Courier'>16_test_counts.txt</font>", "Per-module test counts, as collected"],
        ["<font name='Courier'>17_git_log.txt</font>", "Commit history with file statistics"],
        ["<font name='Courier'>18_tracked_files.txt</font>", "Every tracked file, at capture time"],
        ["<font name='Courier'>19_project_tree.txt</font>", "Every file in the project except .venv, .git and caches"],
    ], [58 * mm, CONTENT_W - 58 * mm]))

    out.append(H2("8.3  What the snapshot contains"))
    out.append(P("The zip is the whole project including <font name='Courier'>.git</font>, so the history can be "
                 "inspected. Excluded deliberately:", "small"))
    out.extend(BULLETS([
        "<font name='Courier'>.venv/</font> - reproducible from the pinned requirements.",
        "<font name='Courier'>__pycache__/</font>, <font name='Courier'>*.pyc</font>, "
        "<font name='Courier'>.pytest_cache/</font> - build artefacts.",
        "<font name='Courier'>.env</font> - never committed; only <font name='Courier'>.env.example</font> with "
        "placeholder values is present.",
        "<font name='Courier'>*.db</font>, <font name='Courier'>*.db-wal</font>, <font name='Courier'>*.db-shm</font> - "
        "local databases are not shipped; every one in this report was built by a migration or a test fixture.",
    ]))
    return out


def section9():
    out = [H1(9, "What is still imperfect, and what comes next")]

    out.append(H2("9.1  Known limitations"))
    out.append(TBL([
        ["Item", "Detail", "Plan"],
        ["The check reads the revision, not the structure",
         "A database whose <font name='Courier'>alembic_version</font> row says head but whose tables were edited by "
         "hand is accepted. Structure is checked by the test suite, not at startup.",
         "A structural comparison is possible once migrations are the only writer; revisit if a deployment ever "
         "hands the file to a person"],
        ["<font name='Courier'>create_schema</font> still exists",
         "It is a documented test and development utility, and no application code calls it. The audit test keeps it "
         "that way.",
         "Keep: the adoption tests need the pre-Alembic shape"],
        ["Autogenerate cannot see CHECK constraints on SQLite",
         "Migration 0002 was written by hand and verified by test.",
         "Same pattern for future constraints"],
        ["No CI pipeline", "The suite runs from the README command, not from a pipeline.", "Worth adding once there is more than one contributor"],
        ["No authentication, no rate limiting", "Every endpoint is open, correct only for a local deployment.", "Phase 9"],
        ["SQLite concurrency", "One writer at a time. Fine for a single-process academic deployment.", "PostgreSQL is supported by the same models when it is needed"],
        ["Single worker", "The in-process event bus planned for Phase 2 does not span processes.", "Documented in README"],
    ], [46 * mm, 66 * mm, CONTENT_W - 112 * mm]))

    out.append(H2("9.2  The next phase"))
    out.append(P("Phase 2 - the asynchronous investigation engine - is the next step in the original plan, and the gate "
                 "this review raised is closed: the schema has one owner, startup proves the database matches the code, "
                 "and a database can no longer arrive in the half-migrated state that made the engine's first run "
                 "unreliable. The configuration the engine consumes is already in place and validated at startup: "
                 "<font name='Courier'>max_concurrent_requests</font>, "
                 "<font name='Courier'>per_host_max_concurrent</font>, the per-request timeouts, the response size cap "
                 "and the retry policy."))
    out.append(SP(4))
    out.append(Callout(
        "<b>Phase 2 was not started.</b> There is no engine, scanner, analyser, dashboard or report module in this "
        "snapshot: the application package holds 26 modules and the import graph in evidence 12 lists all of them. The "
        "next step waits for the reviewer's approval, as the directive requires.", CONTENT_W))
    return out


def appendices():
    out = [PageBreak(), H1("A", "The three refusal messages in full")]
    out.append(P("Reproduced exactly as the process logged them, one per state. These are the strings a deployment "
                 "operator sees.", "small"))
    for name, title in [
        ("03_startup_unmigrated.txt", "missing_version_table"),
        ("04_startup_outdated.txt", "outdated"),
        ("05_startup_no_revision.txt", "no_revision"),
    ]:
        out.append(H3(title))
        message = ""
        for line in read(name).splitlines():
            if "SchemaNotMigrated:" in line:
                message = line.split("SchemaNotMigrated: ", 1)[1].rstrip('\\n"}')
                break
        out.append(CODE(wrap(message)))

    out.append(H1("B", "Dependency inventory"))
    out.append(P("Every installed package and the consistency check "
                 "(<font name='Courier'>phase12-evidence/11_dependencies.txt</font>):", "small"))
    out.append(CODE(wrap(read("11_dependencies.txt", limit=2600))))
    return out
