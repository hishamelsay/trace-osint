"""Section 9 (Task 7, git and evidence), Section 10 (limitations, next phase) and appendices."""

from __future__ import annotations

from reportlab.lib.units import mm

from p11_helpers import git_head, read, tracked_count, wrap
from rpt_common import (BULLETS, CODE, CONTENT_W, Callout, H1, H2, H3, P, SP, TBL)


def section9():
    head, subject = git_head()
    out = [H1(9, "Task 7 - git and evidence")]
    out.append(P("The corrections are committed with a message that names them, and the evidence that supports this "
                 "report travels with the project."))

    out.append(H2("9.1  Commits"))
    out.append(TBL([
        ["Commit", "Message", "Contents"],
        ["<font name='Courier'>58dc2c3</font>", "Phase 1: backend foundation",
         "The snapshot the reviewer inspected."],
        ["<font name='Courier'>74ce2ac</font>", "Phase 1.1: settings isolation, Alembic migrations, transaction scope",
         "21 changed or added files: the settings fix, the validation module, migrations, three new test modules, "
         "the four documents, the evidence capture scripts."],
        ["<font name='Courier'>git log -1</font>", "Phase 1.1: evidence captures, report and snapshot",
         "The phase11-evidence directory, the report generator and this report, committed after the "
         "corrections so the snapshot and the repository hold the same tree."],
    ], [24 * mm, 62 * mm, CONTENT_W - 86 * mm]))
    out.append(SP(4))
    out.append(P(f"The evidence files and this report are committed immediately after the corrections, so the snapshot "
                 f"and the repository hold the same tree. Working tree clean at delivery; {tracked_count()} tracked "
                 f"files."))
    out.append(SP(2))

    out.append(H2("9.2  Evidence files in this phase"))
    out.append(TBL([
        ["File", "What it shows"],
        ["<font name='Courier'>01_pytest_full.txt</font>", "The complete test run quoted in Section 7.3"],
        ["<font name='Courier'>02_settings_isolation_tests.txt</font>", "The four isolation tests, verbose"],
        ["<font name='Courier'>03_migration_tests.txt</font>", "The four migration tests, verbose"],
        ["<font name='Courier'>04_transaction_tests.txt</font>", "The two transaction tests, verbose"],
        ["<font name='Courier'>05_alembic_lifecycle.txt</font>", "Upgrade, current, schema, downgrade, schema on a fresh database"],
        ["<font name='Courier'>06_alembic_history.txt</font>", "The migration chain as Alembic reports it"],
        ["<font name='Courier'>07_stamp_adoption.txt</font>", "An existing database adopted with stamp, rows intact"],
        ["<font name='Courier'>08_settings_isolation_demo.txt</font>", "Two applications in one process, printed"],
        ["<font name='Courier'>09_global_settings_audit.txt</font>", "Grep proof that the request layer never reads the global"],
        ["<font name='Courier'>10_http_smoke.txt</font>", "Six live HTTP exchanges against a real uvicorn process"],
        ["<font name='Courier'>11_api_docs.png</font>", "The served /docs page after the change"],
        ["<font name='Courier'>12_git_log.txt</font>, <font name='Courier'>13_tracked_files.txt</font>", "Repository state at capture"],
        ["<font name='Courier'>14_project_tree.txt</font>", "Every file in the project except .venv, .git and caches"],
        ["<font name='Courier'>15_dependencies.txt</font>", "Installed versions and <font name='Courier'>uv pip check</font>"],
        ["<font name='Courier'>16_baseline_counterfactual.txt</font>", "The new tests run against Phase 1: five failures"],
        ["<font name='Courier'>17_import_graph.txt</font>", "Module graph, cycle check, clean import"],
        ["<font name='Courier'>18_repository_hygiene.txt</font>", "Tracked files that could hold secrets, and a scan for them"],
        ["<font name='Courier'>server.log</font>", "The structured log lines the smoke run produced"],
    ], [78 * mm, CONTENT_W - 78 * mm]))
    out.append(SP(3))
    out.append(P("Regenerating everything is one command: <font name='Courier'>./scripts/capture_evidence_11.sh</font>. "
                 "The counterfactual in file 16 is a one-off against the baseline commit and its command is quoted in "
                 "Section 2.2.", "small"))

    out.append(H2("9.3  What the snapshot contains, and what it does not"))
    out.append(P("The snapshot is <font name='Courier'>TRACE_OSINT_phase11_snapshot.zip</font>: the whole project "
                 "including <font name='Courier'>.git</font> so the history can be inspected, and the evidence above. "
                 "Excluded, deliberately:"))
    out.extend(BULLETS([
        "<font name='Courier'>.venv/</font> - reproducible from <font name='Courier'>requirements-dev.txt</font>.",
        "<font name='Courier'>__pycache__/</font>, <font name='Courier'>*.pyc</font>, <font name='Courier'>"
        ".pytest_cache/</font> - build artefacts.",
        "<font name='Courier'>.env</font> - never committed; only <font name='Courier'>.env.example</font> with "
        "placeholder values is present.",
        "<font name='Courier'>*.db</font>, <font name='Courier'>*.db-wal</font>, <font name='Courier'>*.db-shm</font> "
        "- local databases are not shipped; a fresh one is created by a migration or by the test fixtures.",
    ]))
    out.append(SP(2))
    return out


def section10():
    out = [H1(10, "Remaining limitations and next phase")]
    out.append(P("What is still imperfect after Phase 1.1, stated plainly, and what Phase 2 would start from."))

    out.append(H2("10.1  Known limitations"))
    out.append(TBL([
        ["Item", "Detail", "Plan"],
        ["Two ways to create the schema",
         "The lifespan still calls <font name='Courier'>create_all</font> so tests and throwaway runs need no extra "
         "step; a deployed database is expected to use <font name='Courier'>alembic upgrade head</font>. The "
         "equivalence test keeps them identical, but two entry points are still two entry points.",
         "Drop <font name='Courier'>create_all</font> from the lifespan in Phase 6, once every environment is on the "
         "migration chain."],
        ["Autogenerate cannot see check constraints",
         "Alembic does not autogenerate CHECK constraints on SQLite, so migration 0002 was written by hand and "
         "verified by test.",
         "Documented here and in <font name='Courier'>docs/architecture.md</font>; future constraints follow the same "
         "pattern."],
        ["SQLite concurrency",
         "One writer at a time. Fine for a single-process academic deployment, not for parallel scanners.",
         "The engine and URL are configuration; PostgreSQL is supported by the same models when the engine needs it."],
        ["Naive timestamps in SQLite",
         "The database stores no offset; the API attaches UTC on output and tests pin that.",
         "Revisit with an explicit UTC convention in Phase 6."],
        ["No authentication, no rate limiting",
         "Every endpoint is open, correct only for a local deployment.",
         "Phase 9, as recorded in decisions A-E."],
        ["Client-supplied request id",
         "An inbound <font name='Courier'>X-Request-ID</font> is echoed, bounded to 64 characters.",
         "Accept it only from a trusted proxy in Phase 9."],
        ["Single worker",
         "The event bus planned for live progress is in-process.",
         "Documented in README and <font name='Courier'>scripts/dev.sh</font>."],
        ["No confidence producer yet",
         "The column, the 0..1 rule and now the database constraint exist; nothing computes a score.",
         "Scoring arrives with aggregation in Phase 5."],
        ["No CI pipeline",
         "The suite runs from the README command, not from a pipeline.",
         "A pipeline is worth adding when there is more than one contributor."],
    ], [40 * mm, 66 * mm, CONTENT_W - 106 * mm]))
    out.append(SP(4))

    out.append(H2("10.2  Next recommended phase"))
    out.append(P("Phase 2 - the asynchronous investigation engine - is the next step in the original plan, and the "
                 "gates from this review are closed: settings reach the code that uses them, the transaction commits "
                 "before the response, and the schema is versioned. The configuration the engine will consume is "
                 "already in place and validated at startup:"))
    out.extend(BULLETS([
        "<font name='Courier'>max_concurrent_requests</font>, <font name='Courier'>per_host_max_concurrent</font> - "
        "bounded concurrency.",
        "<font name='Courier'>request_timeout_seconds</font>, <font name='Courier'>connect_timeout_seconds</font>, "
        "<font name='Courier'>max_response_bytes</font> - per-request limits.",
        "<font name='Courier'>retry_max_attempts</font>, <font name='Courier'>retry_base_backoff_seconds</font>, "
        "<font name='Courier'>retry_max_backoff_seconds</font>, <font name='Courier'>retry_statuses</font> - a "
        "bounded retry policy.",
    ]))
    out.append(SP(2))
    out.append(Callout(
        "<b>Phase 2 was not started.</b> There is no engine, scanner, analyser, dashboard or report module in this "
        "snapshot: the application package holds 23 modules and the import graph in Section 3.4 lists all of them. "
        "The next step waits for the reviewer's approval, as the directive requires.", CONTENT_W))
    out.append(SP(4))
    return out


def appendices():
    out = [H1("A", "Server log from the smoke run")]
    out.append(P("The structured log lines produced by the six HTTP exchanges in Section 7.4, one JSON object per "
                 "line:", "small"))
    out.append(CODE(wrap(read("server.log", 2200))))

    out.append(H1("B", "Dependency inventory"))
    out.append(P("Every installed package and the consistency check, as captured in "
                 "<font name='Courier'>phase11-evidence/15_dependencies.txt</font>:", "small"))
    out.append(CODE(wrap(read("15_dependencies.txt", 2600))))

    out.append(H1("C", "Project tree"))
    out.append(P("Every file in the project except <font name='Courier'>.venv</font>, "
                 "<font name='Courier'>.git</font> and caches. The full listing is "
                 "<font name='Courier'>phase11-evidence/14_project_tree.txt</font>.", "small"))
    out.append(CODE(wrap(read("14_project_tree.txt", 3200))))
    return out
