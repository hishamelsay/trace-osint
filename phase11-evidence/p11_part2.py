"""Section 4 (Task 2, isolation tests) and Section 5 (Task 3, Alembic)."""

from __future__ import annotations

from reportlab.lib.units import mm

from p11_helpers import pytest_summary, read, shorten_alembic, wrap
from rpt_common import (BULLETS, CODE, CONTENT_W, Callout, H1, H2, H3, P, SP, TBL)


def section4():
    out = [H1(4, "Task 2 - configuration isolation tests")]
    out.append(P("Four tests in <font name='Courier'>tests/test_settings_isolation.py</font> prove that an application "
                 "answers with its own settings, and one in <font name='Courier'>tests/test_transactions.py</font> "
                 "proves the transaction scope. Each builds its own application from its own <font name='Courier'>"
                 "Settings</font> object pointing at its own temporary SQLite file, and runs the real ASGI lifespan."))

    out.append(H2("4.1  What each test proves"))
    out.append(TBL([
        ["Test", "Construction", "Assertion"],
        ["A - target cap", "<font name='Courier'>max_targets_per_investigation=2</font>",
         "Three valid targets are rejected with <font name='Courier'>400</font> and "
         "<font name='Courier'>details.max_targets == 2</font>; the same payload passes an application with cap 5."],
        ["B - phone region", "<font name='Courier'>default_phone_region=\"US\"</font>",
         "<font name='Courier'>4152678901</font> is stored as <font name='Courier'>+14152678901</font>; an application "
         "with region EG rejects the same input with <font name='Courier'>422</font> at <font name='Courier'>"
         "targets.0.value</font>."],
        ["C - no leakage", "Two applications in one process, caps 2 and 4, regions US and GB",
         "Each answers with its own cap and region, neither sees the other's rows, and the two settings objects are "
         "different objects."],
        ["D - no global read", "One application, the global loader replaced with a function that raises",
         "<font name='Courier'>/api/health</font>, a create and a fetch all succeed: nothing on the request path "
         "calls the global."],
        ["E - transaction scope", "One application, the session transaction replaced with one that fails after the "
         "handler returns",
         "The caller gets <font name='Courier'>500 internal_error</font> and no row is stored - not a "
         "<font name='Courier'>201</font> for work that was rolled back."],
    ], [26 * mm, 60 * mm, CONTENT_W - 86 * mm]))
    out.append(SP(4))

    out.append(H2("4.2  Test A - the cap comes from the application"))
    out.append(CODE(wrap("""async def test_a_target_cap_is_read_from_the_application(tmp_path: Path) -> None:
    \"\"\"A cap of 2 rejects three targets; the same payload passes a cap of 5.\"\"\"
    strict = make_settings(tmp_path, "strict", max_targets_per_investigation=2)
    permissive = make_settings(tmp_path, "permissive", max_targets_per_investigation=5)

    async with client_for(strict) as client:
        response = await client.post("/api/investigations", json=THREE_TARGETS)

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "bad_request"
    assert error["details"]["max_targets"] == 2

    async with client_for(permissive) as client:
        response = await client.post("/api/investigations", json=THREE_TARGETS)

    assert response.status_code == 201
    assert len(response.json()["targets"]) == 3""")))

    out.append(H2("4.3  Test B - the phone region comes from the application"))
    out.append(CODE(wrap("""async def test_b_phone_region_is_read_from_the_application(tmp_path: Path) -> None:
    \"\"\"The same national number is parsed with each application's own region.\"\"\"
    american = make_settings(tmp_path, "american", default_phone_region="US")
    egyptian = make_settings(tmp_path, "egyptian", default_phone_region="EG")
    payload = {"targets": [{"kind": "phone", "value": "4152678901"}]}

    async with client_for(american) as client:
        response = await client.post("/api/investigations", json=payload)

    assert response.status_code == 201
    assert response.json()["targets"][0]["value"] == "+14152678901"

    async with client_for(egyptian) as client:
        response = await client.post("/api/investigations", json=payload)

    assert response.status_code == 422
    detail = response.json()["error"]["details"][0]
    assert detail["field"] == "targets.0.value"
    assert "phone" in detail["message"].lower()""")))

    out.append(H2("4.4  Test C - two applications, one process, no leakage"))
    out.append(P("Both applications run at the same time, with both lifespans open, and the requests are interleaved. "
                 "The phone cases are chosen so that each application accepts exactly the number the other rejects."))
    out.append(CODE(wrap("""    first = create_app(make_settings(tmp_path, "first",
                                     max_targets_per_investigation=2, default_phone_region="US"))
    second = create_app(make_settings(tmp_path, "second",
                                      max_targets_per_investigation=4, default_phone_region="GB"))
    assert first.state.settings is not second.state.settings

    async with first.router.lifespan_context(first), second.router.lifespan_context(second):
        ...
        # The cap differs: three targets fit the second application only.
        assert (await first_client.post(..., json=THREE_TARGETS)).status_code == 400
        assert (await second_client.post(..., json=THREE_TARGETS)).status_code == 201

        # The phone region differs: a US number parses for the first only.
        assert (await first_client.post(..., json=us_payload)).json()["targets"][0]["value"] == "+14152678901"
        assert (await first_client.post(..., json=gb_payload)).status_code == 422
        assert (await second_client.post(..., json=gb_payload)).json()["targets"][0]["value"] == "+442079460958"
        assert (await second_client.post(..., json=us_payload)).status_code == 422

        # Each application wrote to its own database.
        assert (await first_client.get("/api/investigations")).json()["total"] == 1
        assert (await second_client.get("/api/investigations")).json()["total"] == 2""")))

    out.append(H2("4.5  Test D - the global loader is booby-trapped"))
    out.append(P("This is the direct test of requirement 4. The process-wide loader is replaced with a function that "
                 "raises, and then the whole surface is exercised:"))
    out.append(CODE(wrap("""    def explode() -> Settings:
        raise AssertionError("the request path read the process-wide settings")

    monkeypatch.setattr("app.core.config.get_settings", explode)
    monkeypatch.setattr("app.api.schemas.get_settings", explode, raising=False)

    async with client_for(settings) as client:
        health = await client.get("/api/health")
        created = await client.post("/api/investigations",
                                    json={"targets": [{"kind": "phone", "value": "4152678901"}]})
        fetched = await client.get(f"/api/investigations/{created.json()['id']}")

    assert health.status_code == 200
    assert created.status_code == 201
    assert created.json()["targets"][0]["value"] == "+14152678901"
    assert fetched.status_code == 200""")))

    out.append(H2("4.6  The result, and the counterfactual"))
    out.append(P("On the corrected code all four pass. On the Phase 1 baseline, four of them fail - the tests "
                 "reproduce the reviewer's finding rather than merely describing it."))
    out.append(TBL([
        ["Run", "Command", "Result"],
        ["Corrected code", "<font name='Courier'>pytest -q tests/test_settings_isolation.py</font>",
         "<b>4 passed</b> in 0.65s"],
        ["Phase 1 baseline (58dc2c3)", "same file copied into a git worktree of the baseline",
         "<b>4 failed</b> (see phase11-evidence/16_baseline_counterfactual.txt)"],
        ["Corrected code, transactions", "<font name='Courier'>pytest -q tests/test_transactions.py</font>",
         "<b>2 passed</b> in 0.17s"],
        ["Phase 1 baseline, transactions", "same file copied into the worktree",
         "<b>1 failed</b>: <font name='Courier'>assert 201 == 500</font>"],
    ], [42 * mm, 60 * mm, CONTENT_W - 102 * mm]))
    out.append(SP(4))

    out.append(H2("4.7  Isolated temporary databases"))
    out.append(P("Every application in these tests is built by one helper, so no test can touch a real database file:"))
    out.append(CODE(wrap("""def make_settings(tmp_path: Path, name: str, **overrides: object) -> Settings:
    \"\"\"Settings for one isolated application, with its own database file.\"\"\"
    values: dict[str, object] = {
        "_env_file": None,                      # ignore the developer's .env
        "environment": "test",
        "database_url": f"sqlite+aiosqlite:///{tmp_path / (name + '.db')}",
        "log_level": "WARNING",
        "log_format": "text",
    }
    values.update(overrides)
    return Settings(**values)""")))

    out.append(Callout(
        "<b>Suite summary for the new modules.</b> <font name='Courier'>tests/test_settings_isolation.py</font> "
        f"4 passed, <font name='Courier'>tests/test_migrations.py</font> 4 passed, <font name='Courier'>"
        f"tests/test_transactions.py</font> 2 passed. Full suite: {pytest_summary()}.", CONTENT_W))
    out.append(SP(4))
    return out


def section5():
    out = [H1(5, "Task 3 - Alembic migrations")]
    out.append(P("Alembic now versions the schema, running on the same async engine as the application. Two "
                 "migrations exist: the Phase 1 baseline, generated from the ORM metadata and reviewed by hand, and a "
                 "second one that adds the confidence constraint - which is also the proof that a later schema change "
                 "is a versioned migration rather than an edit to a create-everything script."))

    out.append(H2("5.1  Configuration"))
    out.append(P("<font name='Courier'>alembic.ini</font> holds no database URL. The URL is resolved in this order, so "
                 "the same configuration works for the developer, for tests and for a reviewer's scratch file:"))
    out.append(CODE(wrap("""1. -x url=...                     on the command line
2. config.get_main_option("sqlalchemy.url")   set programmatically (the tests do this)
3. TRACE_DATABASE_URL (or .env)
4. the application default in app/core/config.py""")))

    out.append(H2("5.2  The environment runs on the async engine"))
    out.append(P("Alembic is synchronous; the application is not. <font name='Courier'>migrations/env.py</font> builds "
                 "an async engine and hands a synchronous connection to Alembic with <font name='Courier'>run_sync"
                 "</font>, so migrations use the same driver as every request:"))
    out.append(CODE(wrap("""async def _run_async_migrations() -> None:
    section = config.get_section(config.config_ini_section, {}) or {}
    section["sqlalchemy.url"] = _database_url()
    connectable = async_engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    async with connectable.connect() as connection:
        await connection.run_sync(_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(_run_async_migrations())""")))

    out.append(P("Batch mode is on, because SQLite cannot alter most objects in place. A change rebuilds the table by "
                 "copy instead of requiring a new database file:"))
    out.append(CODE(wrap("""# SQLite cannot ALTER most things in place. Batch mode rewrites a table through a
# temporary copy, which is what makes a future column change possible without
# deleting the database file.
RENDER_AS_BATCH = True""")))

    out.append(H2("5.3  The chain"))
    out.append(TBL([
        ["Revision", "Parent", "What it does", "Why"],
        ["<font name='Courier'>72b110d04877</font>", "base",
         "Creates <font name='Courier'>investigations</font>, <font name='Courier'>sources</font>, <font "
         "name='Courier'>targets</font>, <font name='Courier'>findings</font> with their named indexes, unique "
         "constraints and foreign keys.",
         "The Phase 1 schema, autogenerated from <font name='Courier'>Base.metadata</font> and reviewed by hand."],
        ["<font name='Courier'>0002_findings_<br/>confidence_range</font>", "72b110d04877",
         "Adds check constraint <font name='Courier'>ck_findings_confidence_range</font> to "
         "<font name='Courier'>findings</font> (batch rebuild on SQLite).",
         "The 0..1 rule was only in the repository; this puts it in storage so a writer that bypasses the repository "
         "cannot store 1.4."],
    ], [40 * mm, 30 * mm, 52 * mm, CONTENT_W - 122 * mm]))
    out.append(SP(4))

    out.append(H2("5.4  Upgrade, current, schema, downgrade - on a fresh database"))
    out.append(P("The repeated <font name='Courier'>alembic.runtime.migration</font> logger prefix is "
                 "shortened to <font name='Courier'>INFO</font> so the lines fit the page; nothing else is "
                 "changed, and the verbatim capture is <font name='Courier'>05_alembic_lifecycle.txt</font>.", "small"))
    out.append(CODE(wrap(shorten_alembic(read("05_alembic_lifecycle.txt")))))

    out.append(H2("5.5  The chain as Alembic reports it"))
    out.append(CODE(wrap(read("06_alembic_history.txt", 1200))))

    out.append(H2("5.6  An existing database is adopted, not rebuilt"))
    out.append(P("Phase 1 databases already have the tables but no revision history. The documented route is "
                 "<font name='Courier'>stamp</font> followed by <font name='Courier'>upgrade</font>, and the rows stay "
                 "where they are. This was run against a database written by <font name='Courier'>create_all</font> "
                 "and holding a real investigation:"))
    out.append(CODE(wrap(shorten_alembic(read("07_stamp_adoption.txt")))))
    out.append(SP(2))

    out.append(H2("5.7  The second migration is verified, not just written"))
    out.append(P("Adding the constraint would be worth little if nothing checked it. Three assertions cover it: the "
                 "migrated schema is compared field by field against the ORM metadata, the downgrade is run, and a "
                 "direct <font name='Courier'>INSERT</font> of <font name='Courier'>1.4</font> is expected to fail:"))
    migration_tests = read("03_migration_tests.txt")
    start = migration_tests.find("tests/test_migrations.py")
    out.append(CODE(wrap(migration_tests[start:] if start > 0 else migration_tests)))

    out.append(H2("5.8  The directive's Alembic requirements, answered"))
    out.append(TBL([
        ["Requirement", "Where"],
        ["Add Alembic to development dependencies",
         "<font name='Courier'>requirements-dev.txt</font>: <font name='Courier'>alembic==1.16.5</font> (pinned)."],
        ["Create a proper migration configuration",
         "<font name='Courier'>alembic.ini</font> plus <font name='Courier'>migrations/env.py</font>, "
         "<font name='Courier'>script.py.mako</font> and <font name='Courier'>versions/</font>."],
        ["Support the project's current SQLAlchemy metadata",
         "<font name='Courier'>target_metadata = Base.metadata</font>, with <font name='Courier'>app.db.models</font> "
         "imported so every table is registered."],
        ["Create the initial migration for all existing tables",
         "<font name='Courier'>72b110d04877_initial_schema.py</font>; equivalence asserted in "
         "<font name='Courier'>tests/test_migrations.py</font>."],
        ["Support SQLite development",
         "Async driver end to end, <font name='Courier'>render_as_batch=True</font>, verified on fresh temporary files."],
        ["Ensure future schema changes are versioned",
         "Second migration <font name='Courier'>0002_findings_confidence_range</font> adds a constraint through the "
         "chain, with an upgrade and a downgrade."],
        ["Document upgrade and downgrade commands",
         "<font name='Courier'>README.md</font> (Database and migrations) and <font name='Courier'>alembic.ini</font> "
         "header; decisions H records the rule."],
        ["Do not delete existing data or database files",
         "<font name='Courier'>downgrade</font> drops schema objects only, the file survives (Section 5.4), and a "
         "stamped database keeps its row (Section 5.6)."],
        ["Test the migration on a fresh temporary database",
         "Every migration test builds a new file under <font name='Courier'>tmp_path</font>."],
    ], [66 * mm, CONTENT_W - 66 * mm]))
    out.append(SP(4))
    return out
