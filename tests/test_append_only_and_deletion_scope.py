"""Append-only in the database, and what a deletion actually removes.

Phase 3.4 closed three gaps the reviewer found in 3.3:

* append-only held only for updates that went through the ORM, so a bulk update
  could rewrite a summary, and the redaction path could be handed any sentence;
* a deleted investigation's result, URL and timestamp survived in another
  investigation's change row;
* nothing stopped a redaction of a live investigation.

The database triggers these tests exercise are created by migration 0006.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.audit import record_deletion
from app.core.states import FindingState, TargetKind, VerificationStatus
from app.db.base import utcnow
from app.db.models import AUDIT_TOMBSTONE_SUMMARY, AuditEntry, FindingChange
from app.db.repositories import (
    AuditRepository,
    FindingRepository,
    InvestigationRepository,
    SourceRepository,
    TargetSpec,
)

pytestmark = pytest.mark.integration

GITHUB_ABSENCE = (
    "github answered HTTP 404 for 'alice' with the same body it returns for a route that "
    "does not exist, so the platform has no account under that handle at the time of the check."
)
GITHUB_RECORD = "github answered with its own account record and it names 'alice'."


async def _one_entry(session, *, investigation_id: str = "inv-1") -> AuditEntry:  # type: ignore[no-untyped-def]
    """Append one ordinary entry."""
    return await AuditRepository(session).append(
        actor="tester",
        action="probe.recorded",
        investigation_id=investigation_id,
        subject="username 'alice' on github",
        summary="Checked username 'alice' on github: HTTP 200, recorded as found.",
        detail={"platform": "github", "state": "FOUND"},
    )


async def test_a_bulk_update_cannot_rewrite_an_audit_summary(db) -> None:  # type: ignore[no-untyped-def]
    """The reviewer's hole: ``UPDATE`` through the session skipped the ORM guard.

    The trigger refuses it in the database, so no code path - ORM, bulk statement,
    raw SQL - can rewrite an entry.
    """
    session = db.session()
    try:
        entry = await _one_entry(session)
        await session.flush()

        with pytest.raises(IntegrityError, match="append-only"):
            await session.execute(
                text("UPDATE audit_log SET summary = 'rewritten' WHERE id = :id"),
                {"id": entry.id},
            )
        await session.rollback()
    finally:
        await session.close()


async def test_a_bulk_update_cannot_blank_the_detail_alone(db) -> None:  # type: ignore[no-untyped-def]
    """A partial edit is refused too: only a complete tombstone may be written."""
    session = db.session()
    try:
        entry = await _one_entry(session)
        await session.flush()

        with pytest.raises(IntegrityError, match="append-only"):
            await session.execute(
                text("UPDATE audit_log SET detail = NULL WHERE id = :id"), {"id": entry.id}
            )
        await session.rollback()
    finally:
        await session.close()


async def test_a_bulk_delete_cannot_remove_an_entry(db) -> None:  # type: ignore[no-untyped-def]
    """The log has no delete path, not even a statement that bypasses the ORM."""
    session = db.session()
    try:
        entry = await _one_entry(session)
        await session.flush()

        with pytest.raises(IntegrityError, match="cannot be deleted"):
            await session.execute(text("DELETE FROM audit_log WHERE id = :id"), {"id": entry.id})
        await session.rollback()
    finally:
        await session.close()


async def test_a_redaction_can_only_write_the_fixed_tombstone(db) -> None:  # type: ignore[no-untyped-def]
    """A tombstone says one fixed thing; it cannot be given a sentence to say."""
    session = db.session()
    try:
        entry = await _one_entry(session)
        entry._redaction_authorised = True  # type: ignore[attr-defined]
        entry.subject = None
        entry.detail = None
        entry.summary = "the account belonged to the person who was asked about"
        entry.redacted_at = utcnow()
        entry.redacted_reason = "investigation_deleted"

        with pytest.raises(ValueError, match="fixed tombstone sentence"):
            await session.flush()
    finally:
        await session.rollback()
        await session.close()


async def test_a_redaction_cannot_leave_content_behind(db) -> None:  # type: ignore[no-untyped-def]
    """Writing the tombstone sentence while keeping the detail is refused."""
    session = db.session()
    try:
        entry = await _one_entry(session)
        entry._redaction_authorised = True  # type: ignore[attr-defined]
        entry.summary = AUDIT_TOMBSTONE_SUMMARY
        entry.redacted_at = utcnow()
        entry.redacted_reason = "investigation_deleted"

        with pytest.raises(ValueError, match="only clear content"):
            await session.flush()
    finally:
        await session.rollback()
        await session.close()


async def test_redaction_refuses_an_investigation_that_still_exists(session) -> None:  # type: ignore[no-untyped-def]
    """Redaction is the deletion path's step, not a general-purpose edit."""
    investigation = await InvestigationRepository(session).create(
        [TargetSpec(TargetKind.USERNAME, "alice")]
    )
    await AuditRepository(session).append(
        actor="tester",
        action="investigation.created",
        investigation_id=investigation.id,
        summary="Created investigation for 1 identifier.",
    )

    with pytest.raises(ValueError, match="has not been deleted"):
        await AuditRepository(session).redact_for_investigation(investigation.id)


async def test_a_deleted_investigation_leaves_the_one_tombstone(db) -> None:  # type: ignore[no-untyped-def]
    """After a real deletion the entry is the fixed tombstone and nothing else."""
    session = db.session()
    try:
        source = await SourceRepository(session).get_or_create("github", category="code_hosting")
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(TargetKind.USERNAME, "alice")]
        )
        audit = AuditRepository(session)
        entry = await _one_entry(session, investigation_id=investigation.id)
        await session.flush()

        await InvestigationRepository(session).delete(investigation.id)
        await record_deletion(
            audit,
            investigation_id=investigation.id,
            findings_deleted=1,
            observations_removed=1,
            observations_kept=0,
            audit_entries_redacted=1,
        )
        assert await audit.redact_for_investigation(investigation.id) == 1

        await session.flush()
        stored = (
            await session.execute(
                select(AuditEntry)
                .where(AuditEntry.id == entry.id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert stored.summary == AUDIT_TOMBSTONE_SUMMARY
        assert stored.subject is None
        assert stored.detail is None
        assert stored.redacted_reason == "investigation_deleted"
        assert stored.action == "probe.recorded"
        assert stored.investigation_id == investigation.id
        assert source.name == "github"
    finally:
        await session.rollback()
        await session.close()


async def test_deleting_a_run_removes_its_answer_from_a_surviving_change_row(db) -> None:  # type: ignore[no-untyped-def]
    """The reviewer's finding: "it was FOUND before it was deleted" survived.

    A second investigation re-checks the same handle, so the change row belongs to
    that second run and the canonical observation stays. Everything the first run
    contributed to that row - state, score, evidence, URL, timestamp - is gone.
    """
    session = db.session()
    try:
        source = await SourceRepository(session).get_or_create("github", category="code_hosting")
        findings = FindingRepository(session)

        first = await InvestigationRepository(session).create(
            [TargetSpec(TargetKind.USERNAME, "alice")]
        )
        await findings.upsert_with_observation(
            investigation_id=first.id,
            target_id=first.targets[0].id,
            source=source,
            state=FindingState.FOUND,
            verification_status=VerificationStatus.VERIFIED,
            evidence_summary=GITHUB_RECORD,
            confidence=0.95,
            public_url="https://github.com/alice",
        )

        second = await InvestigationRepository(session).create(
            [TargetSpec(TargetKind.USERNAME, "alice")]
        )
        _finding, observation, change, _created = await findings.upsert_with_observation(
            investigation_id=second.id,
            target_id=second.targets[0].id,
            source=source,
            state=FindingState.NOT_FOUND,
            verification_status=VerificationStatus.INDICATOR,
            evidence_summary=GITHUB_ABSENCE,
            confidence=0.5,
        )
        assert change is not None
        assert change.previous_investigation_id == first.id
        assert change.previous_public_url == "https://github.com/alice"
        change_id = change.id

        summary = await InvestigationRepository(session).delete(first.id)
        assert summary.change_rows_scrubbed == 1

        stored = (
            await session.execute(
                select(FindingChange)
                .where(FindingChange.id == change_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert stored.previous_state == FindingState.UNKNOWN.value
        assert stored.previous_verification_status == VerificationStatus.INCONCLUSIVE.value
        assert stored.previous_confidence is None
        assert stored.previous_evidence_summary is None
        assert stored.previous_public_url is None
        assert stored.previous_observed_at is None
        assert stored.previous_redacted_at is not None
        assert stored.previous_investigation_id is None
        # The surviving run's own answer is untouched.
        assert stored.new_state == FindingState.NOT_FOUND.value
        assert stored.new_confidence == 0.5
        assert stored.new_evidence_summary == GITHUB_ABSENCE
        assert stored.investigation_id == second.id

        assert observation.last_investigation_id == second.id
    finally:
        await session.rollback()
        await session.close()


async def test_a_deleted_runs_own_change_rows_go_with_it(db) -> None:  # type: ignore[no-untyped-def]
    """A change row recorded by the deleted run is that run's record, so it goes."""
    session = db.session()
    try:
        source = await SourceRepository(session).get_or_create("github", category="code_hosting")
        findings = FindingRepository(session)

        first = await InvestigationRepository(session).create(
            [TargetSpec(TargetKind.USERNAME, "alice")]
        )
        await findings.upsert_with_observation(
            investigation_id=first.id,
            target_id=first.targets[0].id,
            source=source,
            state=FindingState.FOUND,
            verification_status=VerificationStatus.VERIFIED,
            evidence_summary=GITHUB_RECORD,
            confidence=0.95,
        )
        second = await InvestigationRepository(session).create(
            [TargetSpec(TargetKind.USERNAME, "alice")]
        )
        await findings.upsert_with_observation(
            investigation_id=second.id,
            target_id=second.targets[0].id,
            source=source,
            state=FindingState.NOT_FOUND,
            verification_status=VerificationStatus.INDICATOR,
            evidence_summary=GITHUB_ABSENCE,
            confidence=0.5,
        )
        _finding, observation, own_change, _created = await findings.upsert_with_observation(
            investigation_id=first.id,
            target_id=first.targets[0].id,
            source=source,
            state=FindingState.FOUND,
            verification_status=VerificationStatus.VERIFIED,
            evidence_summary=GITHUB_RECORD,
            confidence=0.95,
        )
        assert own_change is not None
        assert own_change.investigation_id == first.id

        summary = await InvestigationRepository(session).delete(first.id)
        assert summary.change_rows_deleted == 1

        remaining = (
            await session.execute(
                select(FindingChange).where(FindingChange.investigation_id == first.id)
            )
        ).scalars().all()
        assert remaining == []
        # The observation now names the run that still reports it, not the deleted one.
        assert observation.last_investigation_id == second.id
    finally:
        await session.rollback()
        await session.close()


async def test_replace_into_cannot_rewrite_an_entry(db) -> None:  # type: ignore[no-untyped-def]
    """REPLACE resolves a conflict by deleting the row, and must still be refused.

    SQLite only fires the delete trigger for that implicit delete when
    ``recursive_triggers`` is on, which is why the connection turns it on. Without
    it this statement would silently rewrite a summary.
    """
    session = db.session()
    try:
        entry = await _one_entry(session)
        await session.flush()
        row = (
            await session.execute(
                text(
                    "SELECT id, action, actor, summary, investigation_id, created_at, updated_at "
                    "FROM audit_log WHERE id = :id"
                ),
                {"id": entry.id},
            )
        ).one()

        with pytest.raises(IntegrityError, match="cannot be deleted|append-only"):
            await session.execute(
                text(
                    "REPLACE INTO audit_log (id, action, actor, summary, investigation_id, "
                    "created_at, updated_at) VALUES (:id, :action, :actor, :summary, :inv, "
                    ":created_at, :updated_at)"
                ),
                {
                    "id": row.id,
                    "action": row.action,
                    "actor": row.actor,
                    "summary": "rewritten through REPLACE",
                    "inv": row.investigation_id,
                    "created_at": row.created_at,
                    "updated_at": row.updated_at,
                },
            )
        await session.rollback()
    finally:
        await session.close()


async def test_the_guard_pins_identity_and_creation_time(db) -> None:  # type: ignore[no-untyped-def]
    """A tombstone transition that also changes the id or the creation time fails."""
    session = db.session()
    try:
        entry = await _one_entry(session)
        await session.flush()
        with pytest.raises(IntegrityError, match="append-only"):
            await session.execute(
                text(
                    "UPDATE audit_log SET summary = :tombstone, subject = NULL, "
                    "detail = NULL, redacted_at = :now, redacted_reason = "
                    "'investigation_deleted', created_at = '2000-01-01 00:00:00' WHERE id = :id"
                ),
                {"tombstone": AUDIT_TOMBSTONE_SUMMARY, "now": utcnow(), "id": entry.id},
            )
        await session.rollback()
    finally:
        await session.close()


async def test_a_tombstone_is_refused_for_a_live_investigation(db) -> None:  # type: ignore[no-untyped-def]
    """Even a well-formed tombstone cannot be written while the investigation exists."""
    session = db.session()
    try:
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(TargetKind.USERNAME, "alice")]
        )
        entry = await _one_entry(session, investigation_id=investigation.id)
        await session.flush()

        with pytest.raises(IntegrityError, match="append-only"):
            await session.execute(
                text(
                    "UPDATE audit_log SET summary = :tombstone, subject = NULL, detail = NULL, "
                    "redacted_at = :now, redacted_reason = 'investigation_deleted' "
                    "WHERE id = :id"
                ),
                {"tombstone": AUDIT_TOMBSTONE_SUMMARY, "now": utcnow(), "id": entry.id},
            )
        await session.rollback()
    finally:
        await session.close()


# ------------------------------------------------- the six holes round 6 named
#
# Every test below runs the statement as raw SQL on a connection that has
# ``recursive_triggers`` off, which is what any other tool talking to the same file
# looks like. The guards must hold there, not only on the application's connection.

_TOMBSTONE_SQL = (
    "UPDATE audit_log SET summary = :tombstone, subject = NULL, detail = NULL, "
    "redacted_at = :redacted, redacted_reason = 'investigation_deleted', "
    "updated_at = :updated WHERE id = :id"
)


async def _row(session, entry_id: int):  # type: ignore[no-untyped-def]
    """The stored columns of one entry, as SQLite holds them."""
    return (
        await session.execute(
            text(
                "SELECT id, action, actor, summary, investigation_id, created_at, updated_at "
                "FROM audit_log WHERE id = :id"
            ),
            {"id": entry_id},
        )
    ).one()


async def test_an_insert_cannot_reuse_an_entry_id_with_the_pragma_off(db, settings) -> None:  # type: ignore[no-untyped-def]
    """The reviewer's hole: ``REPLACE`` is only closed while recursive_triggers is on.

    On a connection that leaves the pragma off, the implicit delete never fires the
    delete trigger, so the insert itself has to be refused.
    """
    session = db.session()
    try:
        entry = await _one_entry(session)
        await session.flush()
        row = await _row(session, entry.id)
        await session.commit()
    finally:
        await session.close()

    engine = create_async_engine(settings.database_url)
    try:
        async with engine.connect() as raw:
            pragma = (await raw.execute(text("PRAGMA recursive_triggers"))).scalar()
            assert not pragma, "this test only means something with the pragma off"
            with pytest.raises(IntegrityError, match="cannot be replaced"):
                await raw.execute(
                    text(
                        "INSERT INTO audit_log (id, action, actor, summary, investigation_id, "
                        "created_at, updated_at) VALUES (:id, :action, :actor, :summary, :inv, "
                        ":created_at, :updated_at)"
                    ),
                    {
                        "id": row.id,
                        "action": row.action,
                        "actor": row.actor,
                        "summary": "rewritten through a plain INSERT",
                        "inv": row.investigation_id,
                        "created_at": row.created_at,
                        "updated_at": row.updated_at,
                    },
                )
            await raw.rollback()
    finally:
        await engine.dispose()

    session = db.session()
    try:
        stored = await _row(session, row.id)
        assert stored.summary == row.summary
    finally:
        await session.close()


async def test_replace_into_is_refused_with_the_pragma_off(db, settings) -> None:  # type: ignore[no-untyped-def]
    """The same statement the earlier test covered, on a connection that is not ours."""
    session = db.session()
    try:
        entry = await _one_entry(session)
        await session.flush()
        row = await _row(session, entry.id)
        await session.commit()
    finally:
        await session.close()

    engine = create_async_engine(settings.database_url)
    try:
        async with engine.connect() as raw:
            assert not (await raw.execute(text("PRAGMA recursive_triggers"))).scalar()
            with pytest.raises(IntegrityError, match="cannot be replaced|append-only"):
                await raw.execute(
                    text(
                        "REPLACE INTO audit_log (id, action, actor, summary, investigation_id, "
                        "created_at, updated_at) VALUES (:id, :action, :actor, :summary, :inv, "
                        ":created_at, :updated_at)"
                    ),
                    {
                        "id": row.id,
                        "action": row.action,
                        "actor": row.actor,
                        "summary": "rewritten through REPLACE",
                        "inv": row.investigation_id,
                        "created_at": row.created_at,
                        "updated_at": row.updated_at,
                    },
                )
            await raw.rollback()
    finally:
        await engine.dispose()


async def test_a_tombstone_is_refused_for_an_entry_with_no_investigation(db) -> None:  # type: ignore[no-untyped-def]
    """A row that belongs to no investigation has nothing that could be deleted."""
    session = db.session()
    try:
        entry = await _one_entry(session, investigation_id=None)
        await session.flush()
        with pytest.raises(IntegrityError, match="append-only"):
            await session.execute(
                text(_TOMBSTONE_SQL),
                {
                    "tombstone": AUDIT_TOMBSTONE_SUMMARY,
                    "redacted": utcnow(),
                    "updated": utcnow(),
                    "id": entry.id,
                },
            )
        await session.rollback()
    finally:
        await session.close()


async def test_a_tombstone_is_refused_for_an_investigation_that_never_existed(db) -> None:  # type: ignore[no-untyped-def]
    """No investigation row, and no record in the log that one was ever deleted."""
    session = db.session()
    try:
        entry = await _one_entry(session, investigation_id="never-existed")
        await session.flush()
        with pytest.raises(IntegrityError, match="append-only"):
            await session.execute(
                text(_TOMBSTONE_SQL),
                {
                    "tombstone": AUDIT_TOMBSTONE_SUMMARY,
                    "redacted": utcnow(),
                    "updated": utcnow(),
                    "id": entry.id,
                },
            )
        await session.rollback()
    finally:
        await session.close()


async def _deleted_investigation_with_one_entry(session):  # type: ignore[no-untyped-def]
    """An entry of an investigation that was deleted, with the deletion recorded."""
    investigation = await InvestigationRepository(session).create(
        [TargetSpec(TargetKind.USERNAME, "alice")]
    )
    entry = await _one_entry(session, investigation_id=investigation.id)
    await session.flush()
    await InvestigationRepository(session).delete(investigation.id)
    await record_deletion(
        AuditRepository(session),
        investigation_id=investigation.id,
        findings_deleted=0,
        observations_removed=0,
        observations_kept=0,
        audit_entries_redacted=1,
    )
    await session.flush()
    return entry


async def test_a_tombstone_cannot_be_backdated(db) -> None:  # type: ignore[no-untyped-def]
    """``redacted_at`` is the transaction's clock, not a value the caller picks."""
    session = db.session()
    try:
        entry = await _deleted_investigation_with_one_entry(session)
        with pytest.raises(IntegrityError, match="append-only"):
            await session.execute(
                text(_TOMBSTONE_SQL),
                {
                    "tombstone": AUDIT_TOMBSTONE_SUMMARY,
                    "redacted": "2000-01-01 00:00:00",
                    "updated": utcnow(),
                    "id": entry.id,
                },
            )
        await session.rollback()
    finally:
        await session.close()


async def test_a_tombstone_cannot_be_dated_into_the_future(db) -> None:  # type: ignore[no-untyped-def]
    """Nor can it claim a time that has not happened yet."""
    session = db.session()
    try:
        entry = await _deleted_investigation_with_one_entry(session)
        future = utcnow().replace(year=utcnow().year + 1)
        with pytest.raises(IntegrityError, match="append-only"):
            await session.execute(
                text(_TOMBSTONE_SQL),
                {
                    "tombstone": AUDIT_TOMBSTONE_SUMMARY,
                    "redacted": future,
                    "updated": utcnow(),
                    "id": entry.id,
                },
            )
        await session.rollback()
    finally:
        await session.close()


async def test_the_deletion_entry_is_the_one_record_that_stays_readable(db) -> None:  # type: ignore[no-untyped-def]
    """The record of a deletion keeps its counts; only the content around it goes."""
    session = db.session()
    try:
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(TargetKind.USERNAME, "alice")]
        )
        entry = await _one_entry(session, investigation_id=investigation.id)
        await session.flush()
        audit = AuditRepository(session)
        await InvestigationRepository(session).delete(investigation.id)
        deletion = await record_deletion(
            audit,
            investigation_id=investigation.id,
            findings_deleted=1,
            observations_removed=1,
            observations_kept=0,
            audit_entries_redacted=1,
        )
        await session.flush()
        assert await audit.count_redactable(investigation.id) == 1

        assert await audit.redact_for_investigation(investigation.id) == 1
        await session.flush()

        kept = (
            await session.execute(
                select(AuditEntry)
                .where(AuditEntry.id == deletion.id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert kept.redacted_at is None
        assert kept.detail is not None
        assert kept.detail["findings_deleted"] == 1

        redacted = (
            await session.execute(
                select(AuditEntry)
                .where(AuditEntry.id == entry.id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert redacted.is_tombstone
    finally:
        await session.rollback()
        await session.close()


# ------------------------------------------------- round 7: the append and the NULL
#
# The reviewer showed that two plain inserts reopened the ghost tombstone, and that a
# NULL in the redaction reason slipped past the guard because the WHEN clause
# evaluated to NULL rather than false. Both are closed here.


async def test_a_deletion_is_recorded_by_the_database_not_by_a_caller(db) -> None:  # type: ignore[no-untyped-def]
    """Deleting the investigation row is what puts it in the registry."""
    session = db.session()
    try:
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(TargetKind.USERNAME, "alice")]
        )
        await session.flush()
        await InvestigationRepository(session).delete(investigation.id)
        await session.flush()

        registered = (
            await session.execute(
                text("SELECT id FROM investigation_deletions WHERE id = :id"),
                {"id": investigation.id},
            )
        ).all()
        assert registered == [(investigation.id,)]
    finally:
        await session.rollback()
        await session.close()


async def test_a_deletion_entry_cannot_be_appended_for_a_ghost(db) -> None:  # type: ignore[no-untyped-def]
    """Step two of the reviewer's path: log a deletion for an investigation that never was."""
    session = db.session()
    try:
        with pytest.raises(IntegrityError, match="never saw deleted"):
            await session.execute(
                text(
                    "INSERT INTO audit_log (id, action, actor, summary, investigation_id, "
                    "created_at, updated_at) VALUES (901, 'investigation.deleted', 'system', "
                    "'Deleted a ghost.', 'ghost-investigation', :now, :now)"
                ),
                {"now": utcnow()},
            )
        await session.rollback()
    finally:
        await session.close()


async def test_the_ghost_tombstone_path_stops_at_the_second_statement(db) -> None:  # type: ignore[no-untyped-def]
    """The reviewer's two inserts and an update: the second insert is refused.

    The first insert - an ordinary entry naming an investigation that never existed -
    still succeeds, because the log is append-only and an append is what the
    application does too. What it cannot do any more is *record a deletion*, and
    without that record the tombstone update has nothing to satisfy.
    """
    session = db.session()
    try:
        await session.execute(
            text(
                "INSERT INTO audit_log (id, action, actor, summary, investigation_id, "
                "created_at, updated_at) VALUES (902, 'probe.recorded', 'system', "
                "'An entry naming an investigation that never existed.', "
                "'ghost-investigation', :now, :now)"
            ),
            {"now": utcnow()},
        )
        with pytest.raises(IntegrityError, match="never saw deleted"):
            await session.execute(
                text(
                    "INSERT INTO audit_log (id, action, actor, summary, investigation_id, "
                    "created_at, updated_at) VALUES (903, 'investigation.deleted', 'system', "
                    "'Deleted a ghost.', 'ghost-investigation', :now, :now)"
                ),
                {"now": utcnow()},
            )
        await session.rollback()
    finally:
        await session.close()


async def test_a_tombstone_is_refused_when_the_reason_is_null(db) -> None:  # type: ignore[no-untyped-def]
    """A NULL comparison made the guard evaluate to NULL, and SQLite let it pass."""
    session = db.session()
    try:
        entry = await _deleted_investigation_with_one_entry(session)
        with pytest.raises(IntegrityError, match="append-only"):
            await session.execute(
                text(
                    "UPDATE audit_log SET summary = :tombstone, subject = NULL, detail = NULL, "
                    "redacted_at = :now, redacted_reason = NULL, updated_at = :now WHERE id = :id"
                ),
                {"tombstone": AUDIT_TOMBSTONE_SUMMARY, "now": utcnow(), "id": entry.id},
            )
        await session.rollback()
    finally:
        await session.close()
