"""Section 6 (Task 4, quality review), Section 7 (Task 5, tests) and Section 8 (Task 6, docs)."""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, Paragraph

from p11_helpers import EVID, http, pytest_summary, pytest_warning, read, wrap
from rpt_common import (BULLETS, CODE, CONTENT_W, Callout, H1, H2, H3, P, S, SP, TBL)


def section6():
    out = [H1(6, "Task 4 - configuration and repository quality review")]
    out.append(P("Each item the directive lists was read against the code, not against the Phase 1 report. Where "
                 "something was wrong it was fixed; where it was sound it is recorded as reviewed with the reason. "
                 "Nothing structural was changed: no new layer, no dependency-injection framework, no different "
                 "database, no new endpoint."))

    out.append(TBL([
        ["Item", "What was checked", "Finding", "Action"],
        ["Database lifecycle",
         "Engine creation, schema creation, disposal, per-instance state",
         "One engine per application, created in the lifespan, disposed in <font name='Courier'>finally</font>. "
         "Sound.",
         "None. The lifespan still calls <font name='Courier'>create_all</font> for tests and throwaway databases; "
         "deployed databases are brought up with <font name='Courier'>alembic upgrade head</font> (Section 5)."],
        ["Transaction handling",
         "When the commit happens relative to the response",
         "<b>Defect found.</b> The dependency teardown ran after the response was sent, so a failing commit could "
         "reach the client as a <font name='Courier'>201</font>.",
         "Session dependency declared <font name='Courier'>scope=\"function\"</font>; two tests added; the old "
         "behaviour is reproduced on the baseline."],
        ["Async session cleanup",
         "Rollback on error, close in every path",
         "<font name='Courier'>transaction()</font> rolls back on exception and closes in <font name='Courier'>"
         "finally</font>; sessions are never shared across requests. Sound.",
         "None."],
        ["Error handling",
         "One envelope, typed exceptions, no internals leaked",
         "Sound. The new settings-aware validation reuses the same envelope through a typed "
         "<font name='Courier'>ValidationFailedError</font>, so the contract did not change.",
         "Added <font name='Courier'>ValidationFailedError</font>; the 500-without-internals test still passes."],
        ["Repository eager loading",
         "Every query that returns an ORM object",
         "<font name='Courier'>lazy=\"raise\"</font> plus <font name='Courier'>selectinload</font> on every read "
         "path; the explicit-failure test still passes. Sound.",
         "None."],
        ["Input normalisation",
         "Username, email, phone; duplicates; error paths",
         "Normalisation was correct but region-blind. Duplicates were compared on raw text, so "
         "<font name='Courier'>@Torvalds</font> and <font name='Courier'>Torvalds</font> could both be stored.",
         "Normalisation now uses the application's region; duplicates are compared after normalisation. All 17 "
         "validation tests still pass."],
        ["Confidence score bounds",
         "Where 0..1 is enforced",
         "Enforced in <font name='Courier'>FindingRepository.add</font> and in the response schema, but not in the "
         "database.",
         "Added check constraint <font name='Courier'>ck_findings_confidence_range</font> through migration 0002, "
         "with a test that inserts 1.4 and expects a failure."],
        ["Git ignore rules",
         "What could be committed by accident",
         "<font name='Courier'>.env</font>, <font name='Courier'>*.db</font> and <font name='Courier'>reports/*.zip"
         "</font> were already ignored; the SQLite sidecar files were not.",
         "Added <font name='Courier'>*.db-wal</font> and <font name='Courier'>*.db-shm</font>. No "
         "<font name='Courier'>.env</font> and no database file is tracked."],
        ["Dependency consistency",
         "Pins, conflicts, unused additions",
         "<font name='Courier'>uv pip check</font> reports every installed package compatible; the only addition is "
         "<font name='Courier'>alembic==1.16.5</font> (with its own dependency, Mako).",
         "Alembic pinned in <font name='Courier'>requirements-dev.txt</font>; runtime requirements unchanged."],
    ], [26 * mm, 40 * mm, 56 * mm, CONTENT_W - 122 * mm]))
    out.append(SP(4))

    out.append(H2("6.1  What was deliberately left alone"))
    out.extend(BULLETS([
        "No new layer or abstraction: settings travel through <font name='Courier'>app.state</font>, which FastAPI "
        "already provides, rather than through a new service locator.",
        "No change to the database engine, the models' columns, the endpoints or the response models.",
        "No change to the error envelope, the five result states or the request-id behaviour.",
        "No authentication, rate limiting or worker configuration: those belong to Phase 9 and Phase 2.",
        "No dependency upgrades: the versions the reviewer saw in Phase 1 are the versions here, plus Alembic.",
    ]))

    out.append(H2("6.2  The one behavioural change a caller could notice"))
    out.append(P("A request that sends two spellings of the same identifier is now rejected as a duplicate, where "
                 "before it was stored twice. That is the correct reading of the Phase 1 rule (\"the same identifier "
                 "twice in one request is a mistake\"), and it is covered by <font name='Courier'>"
                 "test_duplicate_targets_are_rejected</font> as well as by the new normalisation test. Nothing else "
                 "about the public contract moved: the same paths, the same status codes, the same field names."))
    out.append(SP(2))
    return out


def section7():
    out = [H1(7, "Task 5 - all tests executed")]
    out.append(P("Run from the project root in the virtual environment, with the same command a reviewer would use."))

    out.append(H2("7.1  Command and result"))
    out.append(TBL([
        ["Item", "Value"],
        ["Command", "<font name='Courier'>./.venv/bin/python -m pytest -q</font>"],
        ["Total tests", "59"],
        ["Passed", "<b>59</b>"],
        ["Failed", "0"],
        ["Warnings", "1 - from a third-party package, not project code (Section 7.2)"],
        ["Duration", pytest_summary().split(" in ")[-1] if " in " in pytest_summary() else "see output"],
        ["Summary line", "<font name='Courier'>" + pytest_summary() + "</font>"],
    ], [40 * mm, CONTENT_W - 40 * mm]))
    out.append(SP(4))

    out.append(H2("7.2  Tests per module"))
    out.append(TBL([
        ["Module", "Tests", "What it covers"],
        ["<font name='Courier'>tests/test_target_validation.py</font>", "17", "Username, email and phone rules; field-level detail; duplicates; cap"],
        ["<font name='Courier'>tests/test_states.py</font>", "12", "The five result states; a transport status never becomes NOT_FOUND"],
        ["<font name='Courier'>tests/test_health.py</font>", "5", "Health payload, database probe, request-id echo, OpenAPI"],
        ["<font name='Courier'>tests/test_investigations.py</font>", "5", "Create, get, list, 404, survival across instances"],
        ["<font name='Courier'>tests/test_repositories.py</font>", "5", "Eager loading, evidence and confidence guards, cascade delete"],
        ["<font name='Courier'>tests/test_errors.py</font>", "5", "Error envelope, per-field details, generic 500"],
        ["<font name='Courier'>tests/test_settings_isolation.py</font>", "<b>4</b>", "<b>New</b> - per-application cap, region, no leakage, no global read"],
        ["<font name='Courier'>tests/test_migrations.py</font>", "<b>4</b>", "<b>New</b> - upgrade, downgrade, stamp adoption, confidence constraint"],
        ["<font name='Courier'>tests/test_transactions.py</font>", "<b>2</b>", "<b>New</b> - failed commit is a 500, successful write is committed"],
        ["<b>Total</b>", "<b>59</b>", "49 from Phase 1 unchanged, 10 new"],
    ], [62 * mm, 14 * mm, CONTENT_W - 76 * mm]))
    out.append(SP(3))
    out.append(P("The warning is emitted by FastAPI's own telemetry import, not by project code, and it is listed "
                 "rather than suppressed:", "small"))
    out.append(CODE(wrap(pytest_warning())))
    out.append(SP(2))

    out.append(H2("7.3  Actual output"))
    out.append(CODE(wrap(read("01_pytest_full.txt"))))

    out.append(H2("7.4  The application still starts and the API still works"))
    out.append(P("A real uvicorn process on port 8011, driven with curl. The full transcript, including bodies, is in "
                 "<font name='Courier'>phase11-evidence/10_http_smoke.txt</font>; the statuses were:"))
    out.append(TBL([
        ["Request", "Status", "What it shows"],
        ["<font name='Courier'>GET /api/health</font>", "200", "The process is up and the database answers a real probe"],
        ["<font name='Courier'>POST /api/investigations</font> (3 targets)", "201", "Normalisation still works end to end"],
        ["<font name='Courier'>POST /api/investigations</font> (6 targets)", "400", "The cap still answers <font name='Courier'>bad_request</font>"],
        ["<font name='Courier'>POST /api/investigations</font> (invalid username and email)", "422", "Both bad fields reported with paths"],
        ["<font name='Courier'>GET /api/investigations</font>", "200", "The stored record is there"],
        ["<font name='Courier'>GET /openapi.json</font>", "200", "The schema is served"],
    ], [70 * mm, 16 * mm, CONTENT_W - 86 * mm]))
    out.append(SP(3))
    out.append(P("The health response and the validation failure, verbatim:"))
    out.append(CODE(http("10_http_smoke.txt").split("$ curl -i http://127.0.0.1:8011/api/investigations\n")[0][:900]))

    image_path = Path(EVID) / "11_api_docs.png"
    if image_path.exists():
        image = Image(str(image_path), width=CONTENT_W, height=CONTENT_W * 900 / 1280)
        out.append(KeepTogether([
            H3("The served documentation page after the change"),
            image,
            Paragraph("Swagger UI at <font name='Courier'>/docs</font> on the running server, captured during the "
                      "Phase 1.1 evidence run. The four endpoints and the response schemas are unchanged.",
                      S["caption"]),
        ]))
    out.append(SP(4))
    return out


def section8():
    out = [H1(8, "Task 6 - documentation updated")]
    out.append(P("The four documents named in the directive were updated. They describe the corrected behaviour, not "
                 "the old one, and each statement points at the code that enforces it."))
    out.append(TBL([
        ["Document", "What was added"],
        ["<font name='Courier'>README.md</font>",
         "Status raised to Phase 1.1; a Project layout section; a Configuration and settings isolation section with "
         "the <font name='Courier'>create_app(settings)</font> example and the rule that nothing on a request path "
         "reads the global; a Database and migrations section with every Alembic command, the "
         "<font name='Courier'>-x url=</font> form and the <font name='Courier'>stamp</font> route for a Phase 1 "
         "database; test counts updated to 59."],
        ["<font name='Courier'>docs/architecture.md</font>",
         "New packages <font name='Courier'>app/api/validation.py</font> and <font name='Courier'>migrations/</font>; "
         "a Configuration and settings isolation section with the flow diagram and its four rules; a two-stage "
         "validation table; a Schema and migrations section covering the async environment, batch mode, URL "
         "precedence and the equivalence test; the async rules now state the function-scoped commit; the request "
         "lifecycle lists the new order of events."],
        ["<font name='Courier'>docs/api.md</font>",
         "The target cap is documented as coming from the running application and answered with "
         "<font name='Courier'>400</font>; a note that shape and meaning are validated in two stages that share one "
         "envelope; duplicates are described as being detected after normalisation."],
        ["<font name='Courier'>docs/decisions.md</font>",
         "Three new binding decisions: F (configuration belongs to the application instance), G (a response is only "
         "sent after the transaction commits) and H (schema changes go through Alembic, never through a dropped "
         "database), each with the place it is enforced."],
    ], [40 * mm, CONTENT_W - 40 * mm]))
    out.append(SP(4))
    out.append(Callout(
        "<b>Why the decisions file matters here.</b> Decisions A to E were the reviewer's rules for later phases. "
        "F, G and H are rules for this codebase, written so that a future change that reintroduces a global settings "
        "read, a commit after the response, or a hand-edited schema is a visible violation of a recorded decision "
        "rather than a matter of taste.", CONTENT_W))
    out.append(SP(4))
    return out
