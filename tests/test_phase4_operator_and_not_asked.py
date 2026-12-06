"""Phase 4: who ran an investigation, and what the plan did not ask (2026-12-05).

Two things are pinned here.

**Operator identity.** The audit log has carried an actor column since Phase 3, but
nothing ever wrote a person into it. An investigation now records who asked for it,
and every entry written for that investigation carries that name. When nobody was
named the record says "unattributed": a log that said "system" would be inventing
an actor, and a NULL would invite someone to fill it in later with a guess.

**The not-asked record.** A source that cannot answer for a target kind is never
sent the value (Phase 3.2.2). That leaves a second question: when an email target
is checked against username-only sources, the run finishes with nothing to show,
and a reader cannot tell "not asked" from "asked and found nothing". The run entry
now names the targets that were not asked, the progress snapshot counts them, and
neither is ever recorded as a failed check.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import AsyncClient

from app.core.states import TargetKind
from app.db.migrations import upgrade_to_head
from app.db.models import UNATTRIBUTED_OPERATOR
from app.db.repositories.audit import AuditRepository
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.models import SourceSpec
from tests.engine_support import LocalServer
from tests.test_engine_lifecycle import make_engine, source

EMAIL = "hisham.elsayed@example.com"
USERNAME = "alice"


# --------------------------------------------------------------------- helpers


@pytest_asyncio.fixture
async def env(settings) -> AsyncIterator[SimpleNamespace]:  # type: ignore[no-untyped-def]
    """A migrated database and a local server that records every request."""
    await upgrade_to_head(settings.database_url)
    database = Database(settings.database_url)
    async with LocalServer() as server:
        yield SimpleNamespace(settings=settings, database=database, server=server)
    await database.dispose()


async def entries(database: Database, investigation_id: str) -> list[tuple[str, str, str, dict]]:
    """Every audit entry of one investigation, as plain values.

    Read inside the transaction and copied out: an ORM row that outlives its
    session is exactly the kind of "it was there a moment ago" this project does
    not build assertions on.
    """
    async with database.transaction() as session:
        rows = await AuditRepository(session).list_for_investigation(investigation_id)
        return [(row.action, row.actor, row.summary, dict(row.detail or {})) for row in rows]


def actions(rows: list[tuple[str, str, str, dict]]) -> list[str]:
    return [action for action, _actor, _summary, _detail in rows]


async def run_investigation(
    env: SimpleNamespace,
    targets: list[tuple[TargetKind, str]],
    *,
    operator: str | None = None,
) -> tuple[str, SimpleNamespace, object, object]:  # type: ignore[no-untyped-def]
    """Create one investigation against the local server and run it."""
    engine = await make_engine(env, [source(env, "/github", name="github")])
    try:
        async with env.database.transaction() as session:
            investigation = await InvestigationRepository(session).create(
                [TargetSpec(kind=kind, value=value) for kind, value in targets],
                operator=operator,
            )
            investigation_id = investigation.id
        initial = await engine.submit(investigation_id)
        final = await engine.wait(investigation_id, timeout=5)
    finally:
        await engine.shutdown()
    return investigation_id, initial, final, engine


# ---------------------------------------------------------------- operator API


@pytest.mark.asyncio
async def test_the_operator_is_recorded_on_the_investigation(client: AsyncClient) -> None:
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "username", "value": USERNAME}], "operator": "hisham"},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["operator"] == "hisham"

    read = await client.get(f"/api/investigations/{body['id']}")
    assert read.json()["operator"] == "hisham"


@pytest.mark.asyncio
async def test_an_investigation_with_no_operator_says_so(client: AsyncClient) -> None:
    response = await client.post(
        "/api/investigations", json={"targets": [{"kind": "username", "value": USERNAME}]}
    )

    assert response.status_code == 201, response.text
    assert response.json()["operator"] == UNATTRIBUTED_OPERATOR


@pytest.mark.asyncio
async def test_a_blank_operator_is_unattributed(client: AsyncClient) -> None:
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "username", "value": USERNAME}], "operator": "   "},
    )

    assert response.status_code == 201, response.text
    assert response.json()["operator"] == UNATTRIBUTED_OPERATOR


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "operator",
    [
        "hisham; drop table investigations",
        "-leading-dash",
        "x" * 33,
    ],
)
async def test_an_operator_that_could_imitate_a_sentence_is_refused(
    client: AsyncClient, operator: str
) -> None:
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "username", "value": USERNAME}], "operator": operator},
    )

    assert response.status_code == 422, response.text
    details = response.json()["error"]["details"]
    assert any(detail["field"] == "operator" for detail in details), details


@pytest.mark.asyncio
async def test_an_operator_at_the_actor_width_is_accepted_and_recorded(
    client: AsyncClient, db: Database
) -> None:
    """The widest accepted name must fit the audit actor column, or it cannot be logged.

    The investigation column and ``audit_log.actor`` are the same width for this
    reason: a name the API accepts and then cannot write to the log would fail
    after the investigation already existed.
    """
    operator = "a" * 32
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "username", "value": USERNAME}], "operator": operator},
    )

    assert response.status_code == 201, response.text
    investigation_id = response.json()["id"]
    assert response.json()["operator"] == operator
    rows = await entries(db, investigation_id)
    assert [actor for _action, actor, _summary, _detail in rows] == [operator]


@pytest.mark.asyncio
async def test_whitespace_in_an_operator_name_is_collapsed(client: AsyncClient) -> None:
    """A name cannot carry a line break into a log line: it is normalised to one space."""
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "username", "value": USERNAME}], "operator": "hisham\n  elsayed"},
    )

    assert response.status_code == 201, response.text
    assert response.json()["operator"] == "hisham elsayed"


@pytest.mark.asyncio
async def test_the_creation_entry_names_the_operator(
    client: AsyncClient, db: Database
) -> None:
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "username", "value": USERNAME}], "operator": "hisham"},
    )
    investigation_id = response.json()["id"]

    rows = await entries(db, investigation_id)
    created = [(actor, summary) for action, actor, summary, _ in rows if action == "investigation.created"]
    assert created == [
        (
            "hisham",
            f"Operator 'hisham' created investigation {investigation_id} for 1 identifier: "
            f"username '{USERNAME}'. The scope it was created with: every registered source. "
            "Nothing has been checked yet.",
        )
    ]


@pytest.mark.asyncio
async def test_the_creation_entry_says_when_nobody_was_named(
    client: AsyncClient, db: Database
) -> None:
    response = await client.post(
        "/api/investigations", json={"targets": [{"kind": "username", "value": USERNAME}]}
    )
    investigation_id = response.json()["id"]

    rows = await entries(db, investigation_id)
    created = [(actor, summary) for action, actor, summary, _ in rows if action == "investigation.created"]
    assert created[0][0] == UNATTRIBUTED_OPERATOR
    assert created[0][1].startswith(
        f"Investigation {investigation_id} was created with no operator named"
    )


@pytest.mark.asyncio
async def test_the_deletion_entry_names_the_operator(client: AsyncClient, db: Database) -> None:
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "username", "value": USERNAME}], "operator": "hisham"},
    )
    investigation_id = response.json()["id"]

    deleted = await client.delete(f"/api/investigations/{investigation_id}")
    assert deleted.status_code == 200, deleted.text

    rows = await entries(db, investigation_id)
    deletion = [(actor, summary) for action, actor, summary, _ in rows if action == "investigation.deleted"]
    assert len(deletion) == 1
    assert deletion[0][0] == "hisham"
    assert deletion[0][1].startswith(f"Operator 'hisham' deleted investigation {investigation_id}")


# ------------------------------------------------------------- the run's entries


@pytest.mark.asyncio
async def test_every_entry_a_run_writes_carries_the_operator(env: SimpleNamespace) -> None:
    investigation_id, _initial, _final, _engine = await run_investigation(
        env, [(TargetKind.USERNAME, USERNAME)], operator="hisham"
    )

    rows = await entries(env.database, investigation_id)
    run_rows = [
        (action, actor) for action, actor, _summary, _detail in rows if action != "investigation.created"
    ]
    assert ("investigation.run_started", "hisham") in run_rows
    assert ("probe.recorded", "hisham") in run_rows
    assert {actor for _action, actor in run_rows} == {"hisham"}


@pytest.mark.asyncio
async def test_a_run_with_no_operator_names_nobody(env: SimpleNamespace) -> None:
    investigation_id, _initial, _final, _engine = await run_investigation(
        env, [(TargetKind.USERNAME, USERNAME)]
    )

    rows = await entries(env.database, investigation_id)
    started = [row for row in rows if row[0] == "investigation.run_started"]
    assert started[0][1] == UNATTRIBUTED_OPERATOR
    assert started[0][2].startswith(
        f"The run of investigation {investigation_id} was started with no operator named"
    )


# ------------------------------------------------------------- the not-asked record


@pytest.mark.asyncio
async def test_an_email_target_is_recorded_as_not_asked_and_not_as_a_failure(
    env: SimpleNamespace,
) -> None:
    investigation_id, initial, final, _engine = await run_investigation(
        env, [(TargetKind.EMAIL, EMAIL)], operator="hisham"
    )

    # Nothing was sent, and the run says so rather than reporting a failed check.
    assert env.server.requests == []
    assert initial.total_tasks == 0
    assert final.total_tasks == 0
    assert final.failed_tasks == 0
    assert final.skipped_pairs == 1
    assert final.not_asked_targets == 1

    rows = await entries(env.database, investigation_id)
    assert "probe.recorded" not in actions(rows)
    started = [row for row in rows if row[0] == "investigation.run_started"][0]
    assert started[3]["not_asked"] == [{"kind": "email", "value": EMAIL}]
    assert started[3]["skipped_pairs"] == 1
    assert "Not asked at all: 1 target" in started[2]
    assert f"email '{EMAIL}'" in started[2]


@pytest.mark.asyncio
async def test_a_mixed_investigation_reports_exactly_what_it_did_not_ask(
    env: SimpleNamespace,
) -> None:
    investigation_id, initial, final, _engine = await run_investigation(
        env, [(TargetKind.USERNAME, USERNAME), (TargetKind.EMAIL, EMAIL)]
    )

    assert env.server.requests == ["/github"]
    assert initial.total_tasks == 1
    assert final.total_tasks == 1
    assert final.skipped_pairs == 1
    assert final.not_asked_targets == 1

    rows = await entries(env.database, investigation_id)
    started = [row for row in rows if row[0] == "investigation.run_started"][0]
    assert started[3]["not_asked"] == [{"kind": "email", "value": EMAIL}]
    assert f"username '{USERNAME}'" not in started[2]


@pytest.mark.asyncio
async def test_a_phone_target_is_reported_the_same_way(env: SimpleNamespace) -> None:
    investigation_id, _initial, final, _engine = await run_investigation(
        env, [(TargetKind.PHONE, "+201001234567")]
    )

    assert env.server.requests == []
    assert final.not_asked_targets == 1
    rows = await entries(env.database, investigation_id)
    started = [row for row in rows if row[0] == "investigation.run_started"][0]
    assert started[3]["not_asked"] == [{"kind": "phone", "value": "+201001234567"}]
