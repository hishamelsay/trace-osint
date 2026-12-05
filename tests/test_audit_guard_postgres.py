"""The audit guard on PostgreSQL, which is the database the deployment runs on.

Every other test in this suite runs on SQLite, so the PostgreSQL half of the
append-only guard is a branch that has never executed until someone deploys. It
had a defect the day it was written: it compared the ``detail`` column, which
PostgreSQL creates as ``json`` because the model declares ``sa.JSON``, against a
``jsonb`` literal, and there is no ``json = jsonb`` operator. Deleting an
investigation was therefore a 500 on PostgreSQL while it passed on SQLite.

These tests run the same paths against a real server. They are skipped unless
``TRACE_TEST_POSTGRES_URL`` points at one, for example

    TRACE_TEST_POSTGRES_URL='postgresql+asyncpg://postgres:@/postgres?host=/tmp/pgdata' \\
        .venv/bin/python -m pytest tests/test_audit_guard_postgres.py -q

Each test gets its own database, created and dropped around it, so the run leaves
the server as it found it.
"""

from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import Settings
from app.core.states import FindingState, TargetKind, VerificationStatus
from app.db.migrations import upgrade_to_head
from app.db.models import AuditEntry
from app.db.repositories import (
    AuditRepository,
    FindingRepository,
    InvestigationRepository,
    SourceRepository,
    TargetSpec,
)
from app.main import create_app

BASE_URL = os.environ.get("TRACE_TEST_POSTGRES_URL")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not BASE_URL,
        reason="set TRACE_TEST_POSTGRES_URL to run the PostgreSQL half of the guard",
    ),
]


async def _administer(statement: str) -> None:
    """Run one statement on the maintenance database, outside any transaction."""
    engine = create_async_engine(
        make_url(BASE_URL).set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    async with engine.connect() as connection:
        await connection.execute(text(statement))
    await engine.dispose()


@pytest_asyncio.fixture
async def pg_app():  # type: ignore[no-untyped-def]
    """A running application on its own freshly migrated PostgreSQL database."""
    name = f"trace_test_{uuid.uuid4().hex[:12]}"
    await _administer(f'CREATE DATABASE "{name}"')
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=make_url(BASE_URL).set(database=name).render_as_string(hide_password=False),
        log_level="WARNING",
        log_format="text",
        max_targets_per_investigation=5,
        require_consent=False,
    )
    await upgrade_to_head(settings.database_url)
    application = create_app(settings)
    try:
        async with application.router.lifespan_context(application):
            yield application
    finally:
        await _administer(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


async def _prepare(application, handle: str = "alice") -> tuple[str, str]:  # type: ignore[no-untyped-def]
    """One investigation with a finding and one audit entry that carries content."""
    async with application.state.db.transaction() as session:
        source = await SourceRepository(session).get_or_create("github", category="code_hosting")
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(TargetKind.USERNAME, handle)]
        )
        target = investigation.targets[0]
        await FindingRepository(session).upsert_with_observation(
            investigation_id=investigation.id,
            target_id=target.id,
            source=source,
            state=FindingState.FOUND,
            verification_status=VerificationStatus.VERIFIED,
            evidence_summary="The platform returned its own record.",
            confidence=0.95,
        )
        entry = await AuditRepository(session).append(
            actor="tester",
            action="investigation.created",
            investigation_id=investigation.id,
            subject=f"username '{handle}'",
            summary=f"Created investigation for username '{handle}'.",
            detail={"targets": [{"kind": "username", "value": handle}]},
        )
        return investigation.id, entry.id


async def test_the_detail_column_is_json_which_is_why_the_guard_casts(pg_app) -> None:  # type: ignore[no-untyped-def]
    """The fact the defect rested on: ``sa.JSON`` is ``json`` on PostgreSQL."""
    async with pg_app.state.db.transaction() as session:
        data_type = await session.scalar(
            text(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_name = 'audit_log' AND column_name = 'detail'"
            )
        )
    assert data_type == "json"


async def test_the_version_column_holds_this_project_revision_ids(pg_app) -> None:  # type: ignore[no-untyped-def]
    """Alembic's default VARCHAR(32) is shorter than the revision ids."""
    async with pg_app.state.db.transaction() as session:
        width = await session.scalar(
            text(
                "SELECT character_maximum_length FROM information_schema.columns "
                "WHERE table_name = 'alembic_version' AND column_name = 'version_num'"
            )
        )
    assert width is not None and width >= 39


async def test_deleting_an_investigation_redacts_its_audit_log(pg_app) -> None:  # type: ignore[no-untyped-def]
    """The request that returned 500: it redacts the entries and keeps the tombstone."""
    investigation_id, entry_id = await _prepare(pg_app)
    transport = ASGITransport(app=pg_app)
    async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
        response = await client.delete(f"/api/investigations/{investigation_id}")
    assert response.status_code == 200, response.text
    assert response.json()["audit_entries_redacted"] == 1

    async with pg_app.state.db.transaction() as session:
        entries = list(
            await session.scalars(
                select(AuditEntry)
                .where(AuditEntry.investigation_id == investigation_id)
                .order_by(AuditEntry.id)
            )
        )
    redacted = next(entry for entry in entries if entry.id == entry_id)
    assert redacted.subject is None
    assert redacted.detail is None
    assert redacted.redacted_at is not None
    assert redacted.redacted_reason == "investigation_deleted"
    assert redacted.summary.startswith("This entry described an investigation")
    assert any(entry.action == "investigation.deleted" for entry in entries)


async def test_a_raw_update_of_an_audit_entry_is_still_refused(pg_app) -> None:  # type: ignore[no-untyped-def]
    """The guard still guards: the fix must not have opened the update path."""
    _investigation_id, entry_id = await _prepare(pg_app)
    with pytest.raises(DBAPIError) as caught:
        async with pg_app.state.db.transaction() as session:
            await session.execute(
                text("UPDATE audit_log SET summary = 'rewritten' WHERE id = :id"),
                {"id": entry_id},
            )
    assert "append-only" in str(caught.value)


async def test_a_raw_delete_of_an_audit_entry_is_still_refused(pg_app) -> None:  # type: ignore[no-untyped-def]
    _investigation_id, entry_id = await _prepare(pg_app)
    with pytest.raises(DBAPIError) as caught:
        async with pg_app.state.db.transaction() as session:
            await session.execute(
                text("DELETE FROM audit_log WHERE id = :id"), {"id": entry_id}
            )
    assert "cannot be deleted" in str(caught.value)
