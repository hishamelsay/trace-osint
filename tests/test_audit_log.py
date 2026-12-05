"""The audit log: append-only, readable without the code, tombstoned on deletion."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import AsyncIterator

import pytest
import pytest_asyncio

from app.audit import AUDIT_ACTIONS, ACTION_DESCRIPTIONS, record_deletion, record_probe
from app.core.states import FindingState, TargetKind, VerificationStatus
from app.db.migrations import upgrade_to_head
from app.db.repositories import AuditRepository, InvestigationRepository, TargetSpec
from app.db.session import Database
from tests.engine_support import LocalServer
from tests.test_engine_lifecycle import make_engine, source

pytestmark = pytest.mark.integration


async def test_an_entry_states_what_was_asked_and_what_was_stored(session) -> None:  # type: ignore[no-untyped-def]
    """A reader who has never seen the code can follow one entry end to end."""
    audit = AuditRepository(session)

    entry = await record_probe(
        audit,
        investigation_id="abc123",
        target_kind="username",
        target_value="alice",
        platform="github",
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=0.95,
        http_status=200,
        finding_id=7,
        observation_id=3,
        change=None,
        observation_count=1,
    )

    assert entry.action == "probe.recorded"
    assert entry.action in AUDIT_ACTIONS
    assert ACTION_DESCRIPTIONS[entry.action]
    assert entry.subject == "username 'alice' on github"
    for fragment in ("username 'alice'", "github", "HTTP 200", "FOUND", "finding 7", "observation 3"):
        assert fragment in entry.summary
    assert entry.detail is not None
    assert entry.detail["platform"] == "github"
    assert entry.detail["state"] == "FOUND"
    assert entry.detail["changed"] is False


async def test_a_changed_answer_says_so_and_keeps_both_sides(session) -> None:  # type: ignore[no-untyped-def]
    """The log names the change rather than pretending the answer was always this."""
    from app.db.models import FindingChange

    change = FindingChange(
        observation_id=1,
        previous_state="NOT_FOUND",
        previous_verification_status="verified",
        previous_confidence=0.9,
        previous_observed_at=None,
        new_state="FOUND",
        new_verification_status="verified",
        new_confidence=0.95,
        detected_at=None,
    )
    entry = await record_probe(
        AuditRepository(session),
        investigation_id="abc123",
        target_kind="username",
        target_value="alice",
        platform="github",
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=0.95,
        http_status=200,
        finding_id=7,
        observation_id=3,
        change=change,
        observation_count=2,
    )

    assert entry.action == "probe.changed"
    # Phase 3.4 follow-up: the log line says that the answer changed and deliberately
    # does not repeat either answer, because an earlier answer can belong to an
    # investigation that is later deleted and a line that never carried it cannot
    # leak it. The change row keeps both sides.
    assert "answered differently" in entry.summary
    # The line states the answer this check recorded, and never the earlier one.
    assert "recorded as FOUND" in entry.summary
    assert "NOT_FOUND" not in entry.summary
    assert entry.detail["changed"] is True
    assert "nothing was overwritten" in entry.summary
    assert entry.detail is not None and entry.detail["changed"] is True


async def test_an_entry_cannot_be_rewritten(db) -> None:  # type: ignore[no-untyped-def]
    """Append-only means the sentence a reviewer read cannot change later."""
    session = db.session()
    try:
        entry = await AuditRepository(session).append(
            actor="tester",
            action="investigation.created", summary="Created investigation x for 1 identifier."
        )
        entry.summary = "Something else entirely."

        with pytest.raises(ValueError, match="append-only"):
            await session.flush()
    finally:
        await session.rollback()
        await session.close()


async def test_an_entry_cannot_be_deleted(db) -> None:  # type: ignore[no-untyped-def]
    """There is no delete path: a deleted investigation leaves a tombstone."""
    session = db.session()
    try:
        entry = await AuditRepository(session).append(
            actor="tester",
            action="investigation.created", summary="Created investigation x for 1 identifier."
        )

        with pytest.raises(ValueError, match="cannot be deleted"):
            await session.delete(entry)
            await session.flush()
    finally:
        await session.rollback()
        await session.close()


async def test_a_redaction_clears_content_and_keeps_the_record(session) -> None:  # type: ignore[no-untyped-def]
    """The tombstone keeps when and what, and loses the content it described."""
    audit = AuditRepository(session)
    # The investigation has to have existed and been deleted through the table: the
    # database records that deletion itself, and both the deletion entry and the
    # tombstone now require that record.
    investigation = await InvestigationRepository(session).create(
        [TargetSpec(TargetKind.USERNAME, "alice")]
    )
    entry = await record_probe(
        audit,
        investigation_id=investigation.id,
        target_kind="username",
        target_value="alice",
        platform="github",
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=0.95,
        http_status=200,
        finding_id=7,
        observation_id=3,
        change=None,
        observation_count=1,
    )
    original_action = entry.action
    original_created = entry.created_at
    await InvestigationRepository(session).delete(investigation.id)
    await record_deletion(
        audit,
        investigation_id=investigation.id,
        findings_deleted=0,
        observations_removed=0,
        observations_kept=0,
        audit_entries_redacted=1,
    )

    redacted = await audit.redact_for_investigation(investigation.id)

    assert redacted == 1
    assert entry.is_tombstone
    assert entry.subject is None
    assert entry.detail is None
    assert "deleted" in entry.summary
    assert entry.action == original_action
    assert entry.created_at == original_created
    assert entry.redacted_reason == "investigation_deleted"
    assert entry.redacted_at is not None


async def test_a_redaction_cannot_change_what_happened(db) -> None:  # type: ignore[no-untyped-def]
    """A redaction may clear content; it may not rewrite the action itself."""
    session = db.session()
    try:
        entry = await AuditRepository(session).append(
            actor="tester",
            action="investigation.created", summary="Created investigation x for 1 identifier."
        )
        entry._redaction_authorised = True  # type: ignore[attr-defined]
        entry.action = "investigation.deleted"
        entry.redacted_at = entry.created_at
        entry.redacted_reason = "investigation_deleted"

        with pytest.raises(ValueError, match="cannot change"):
            await session.flush()
    finally:
        await session.rollback()
        await session.close()


async def test_redacting_twice_changes_nothing_more(session) -> None:  # type: ignore[no-untyped-def]
    """A second deletion of the same id does not rewrite a tombstone."""
    audit = AuditRepository(session)
    investigation = await InvestigationRepository(session).create(
        [TargetSpec(TargetKind.USERNAME, "alice")]
    )
    await audit.append(
        actor="tester",
        action="investigation.created",
        investigation_id=investigation.id,
        summary="Created x.",
    )
    await InvestigationRepository(session).delete(investigation.id)

    await record_deletion(
        audit,
        investigation_id=investigation.id,
        findings_deleted=0,
        observations_removed=0,
        observations_kept=0,
        audit_entries_redacted=1,
    )
    assert await audit.redact_for_investigation(investigation.id) == 1
    assert await audit.redact_for_investigation(investigation.id) == 0


async def test_an_entry_requires_a_sentence(session) -> None:  # type: ignore[no-untyped-def]
    """An entry without a readable summary would be unreadable in the log."""
    with pytest.raises(ValueError, match="plain-language summary"):
        await AuditRepository(session).append(
            action="investigation.created", summary="   ", actor="tester"
        )


async def test_the_api_exposes_the_log_of_one_investigation(client) -> None:  # type: ignore[no-untyped-def]
    """Creating an investigation is visible in its own log, in plain words."""
    created = (
        await client.post(
            "/api/investigations",
            json={"targets": [{"kind": "username", "value": "torvalds"}]},
        )
    ).json()

    response = await client.get(f"/api/investigations/{created['id']}/audit")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    entry = body["items"][0]
    assert entry["action"] == "investigation.created"
    assert entry["action_description"] == ACTION_DESCRIPTIONS["investigation.created"]
    assert "username 'torvalds'" in entry["summary"]
    assert entry["redacted_at"] is None


async def test_the_api_lists_the_action_vocabulary(client) -> None:  # type: ignore[no-untyped-def]
    """The vocabulary is readable, so the log can be read without the code."""
    response = await client.get("/api/audit/actions")

    assert response.status_code == 200
    actions = {item["action"]: item["description"] for item in response.json()}
    assert set(actions) == set(AUDIT_ACTIONS)
    assert all(description for description in actions.values())


async def test_the_global_log_is_newest_first(client) -> None:  # type: ignore[no-untyped-def]
    """The log across investigations answers "what has this system done"."""
    for value in ("torvalds", "alice"):
        await client.post("/api/investigations", json={"targets": [{"kind": "username", "value": value}]})

    response = await client.get("/api/audit")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["items"][0]["id"] > body["items"][1]["id"]


async def test_audit_of_an_unknown_investigation_is_not_found(client) -> None:  # type: ignore[no-untyped-def]
    """An unknown id is a 404, not an empty log that implies it once existed."""
    response = await client.get("/api/investigations/" + "0" * 32 + "/audit")

    assert response.status_code == 404


# ------------------------------------------------------- the run's own actions


@pytest_asyncio.fixture
async def engine_env(settings) -> AsyncIterator[SimpleNamespace]:  # type: ignore[no-untyped-def]
    """A migrated database and a local server that records what it was asked."""
    await upgrade_to_head(settings.database_url)
    database = Database(settings.database_url)
    async with LocalServer(slow_seconds=0.3) as server:
        yield SimpleNamespace(settings=settings, database=database, server=server)
    await database.dispose()


async def _audit_actions(database: Database, investigation_id: str) -> list[str]:  # type: ignore[no-untyped-def]
    async with database.transaction() as session:
        entries = await AuditRepository(session).list_for_investigation(investigation_id)
    return [entry.action for entry in entries]


async def test_starting_a_run_writes_an_entry_a_person_can_read(engine_env: SimpleNamespace) -> None:
    """A run is an investigative action, so it is in the log, in words."""
    engine = await make_engine(engine_env, [source(engine_env, "/ok", name="local")])
    try:
        async with engine_env.database.transaction() as session:
            investigation = await InvestigationRepository(session).create(
                [TargetSpec(kind=TargetKind.USERNAME, value="alice")]
            )
        await engine.submit(investigation.id)
        await engine.wait(investigation.id, timeout=10)
        async with engine_env.database.transaction() as session:
            entries = await AuditRepository(session).list_for_investigation(investigation.id)
    finally:
        await engine.shutdown()

    by_action = {entry.action: entry for entry in entries}
    started = by_action["investigation.run_started"]
    assert started.action in AUDIT_ACTIONS
    assert investigation.id in started.summary
    assert "1 check(s)" in started.summary
    assert started.detail["total_tasks"] == 1
    # The check itself is logged too, and neither entry carries platform text.
    assert "probe.recorded" in by_action
    assert "HTTP" in by_action["probe.recorded"].summary


async def test_a_cancelled_run_says_so_in_the_log(engine_env: SimpleNamespace) -> None:
    """A stop is recorded as a stop, with the counts it stopped at."""
    engine = await make_engine(engine_env, [source(engine_env, "/slow", name="local")])
    try:
        async with engine_env.database.transaction() as session:
            investigation = await InvestigationRepository(session).create(
                [TargetSpec(kind=TargetKind.USERNAME, value="alice")]
            )
        await engine.submit(investigation.id)
        # Wait for the run to have started rather than sleeping a fixed time: on a
        # loaded machine the cancel could otherwise arrive before the start entry
        # was written, and the test would fail for the harness's timing rather than
        # for the behaviour it is checking.
        for _ in range(200):
            if "investigation.run_started" in await _audit_actions(
                engine_env.database, investigation.id
            ):
                break
            await asyncio.sleep(0.01)
        await engine.cancel(investigation.id)
        actions = await _audit_actions(engine_env.database, investigation.id)
        async with engine_env.database.transaction() as session:
            entries = await AuditRepository(session).list_for_investigation(investigation.id)
    finally:
        await engine.shutdown()

    assert actions.count("investigation.run_started") == 1
    assert actions.count("investigation.cancelled") == 1
    cancelled = next(e for e in entries if e.action == "investigation.cancelled")
    assert investigation.id in cancelled.summary
    assert "cancelled, not as negative findings" in cancelled.summary
    assert cancelled.detail["total_tasks"] == 1


async def test_a_cancel_that_lands_first_still_records_the_plan(
    engine_env: SimpleNamespace,
) -> None:
    """Regression: the run's own account of what it did not check must survive.

    The start entry used to be written inside the run coroutine, at the status
    transition. A cancel that arrived before the coroutine got there left the log
    with no record of the plan at all, and ``/progress`` then reported zero
    skipped pairs and zero targets asked nowhere for a run whose own submit
    response had just said otherwise. The entry is now written in the transaction
    that accepts the run, so this cancel cannot get in front of it.
    """
    engine = await make_engine(engine_env, [source(engine_env, "/ok", name="github")])
    try:
        async with engine_env.database.transaction() as session:
            investigation = await InvestigationRepository(session).create(
                [TargetSpec(kind=TargetKind.PHONE, value="+201000000000")]
            )
        await engine.submit(investigation.id)
        # No wait at all: this is the race the reviewer hit four times out of four.
        await engine.cancel(investigation.id)
        progress = await engine.progress(investigation.id)
        async with engine_env.database.transaction() as session:
            entries = await AuditRepository(session).list_for_investigation(investigation.id)
    finally:
        await engine.shutdown()

    started = [entry for entry in entries if entry.action == "investigation.run_started"]
    assert len(started) == 1, [entry.action for entry in entries]
    assert started[0].detail["not_asked"] == [{"kind": "phone", "value": "+201000000000"}]
    assert started[0].detail["skipped_pairs"] >= 1
    assert progress.not_asked_targets == 1
    assert progress.skipped_pairs == started[0].detail["skipped_pairs"]


async def test_a_finished_run_says_how_it_ended(engine_env: SimpleNamespace) -> None:
    """The log answers how a run ended, not only that it started."""
    engine = await make_engine(engine_env, [source(engine_env, "/ok", name="local")])
    try:
        async with engine_env.database.transaction() as session:
            investigation = await InvestigationRepository(session).create(
                [TargetSpec(kind=TargetKind.USERNAME, value="alice")]
            )
        await engine.submit(investigation.id)
        await engine.wait(investigation.id, timeout=10)
        async with engine_env.database.transaction() as session:
            entries = await AuditRepository(session).list_for_investigation(investigation.id)
    finally:
        await engine.shutdown()

    finished = [entry for entry in entries if entry.action == "investigation.completed"]
    assert len(finished) == 1, [entry.action for entry in entries]
    assert finished[0].detail["outcome"] == "completed"
    assert finished[0].detail["total_tasks"] == 1
    assert finished[0].detail["completed_tasks"] == 1
    assert "finished" in finished[0].summary


async def test_a_recovered_run_says_how_it_ended(engine_env: SimpleNamespace) -> None:
    """A process that died mid-run leaves an entry, not a silence."""
    from app.core.states import InvestigationStatus
    from app.db.repositories import SourceRepository
    from app.db.repositories.engine_tasks import EngineTaskRepository

    async with engine_env.database.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value="alice")]
        )
        stored = await SourceRepository(session).get_or_create(
            "local", category="test", base_url="http://127.0.0.1:1"
        )
        await EngineTaskRepository(session).insert_pending(
            investigation.id,
            [
                {
                    "investigation_id": investigation.id,
                    "target_id": investigation.targets[0].id,
                    "source_id": stored.id,
                    "status": "pending",
                    "attempts": 0,
                }
            ],
        )
        await investigations.set_status(investigation.id, InvestigationStatus.RUNNING)

    engine = await make_engine(engine_env, [source(engine_env, "/ok", name="local")])
    try:
        report = await engine.recover_interrupted(revision="test-revision")
        async with engine_env.database.transaction() as session:
            entries = await AuditRepository(session).list_for_investigation(investigation.id)
    finally:
        await engine.shutdown()

    assert report.investigations_recovered == 1
    failed = [entry for entry in entries if entry.action == "investigation.failed"]
    assert len(failed) == 1, [entry.action for entry in entries]
    assert failed[0].detail["interrupted_tasks"] == 1
    assert "test-revision" in failed[0].detail["cause"]


async def test_system_cannot_be_used_as_an_operator_name(client) -> None:  # type: ignore[no-untyped-def]
    """A caller must not be able to write an entry that reads as the app's own."""
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "username", "value": "alice"}], "operator": "system"},
    )

    assert response.status_code == 422, response.text
    assert "system" in response.text

    # The name the migration produces stays accepted: it claims nothing.
    allowed = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "username", "value": "alice"}], "operator": "unattributed"},
    )
    assert allowed.status_code == 201, allowed.text
