"""The scan adapter answers in the frontend's shape without inventing its numbers (2026-12-05).

The interface was built against another backend. These tests hold the mapping to
three things: the numbers come from the rows, the declined panels are absent rather
than zero, and a switch this build cannot honour is refused out loud instead of being
ignored.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from httpx import AsyncClient

from app.api.routers.scan import CONSENT_SENTENCE
from app.core.states import FindingState, InvestigationStatus, TargetKind, VerificationStatus
from app.db.repositories import (
    AuditRepository,
    InvestigationRepository,
    SourceRepository,
    TargetSpec,
)
from app.db.repositories.engine_tasks import EngineTaskRepository
from app.db.repositories.findings import FindingRepository
from app.db.session import Database


async def finished_scan(db: Database) -> str:
    """One completed scan with a found and a not-found answer, and its task rows."""
    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value="octocat")]
        )
        findings = FindingRepository(session)
        sources = SourceRepository(session)
        tasks = EngineTaskRepository(session)
        for name, state in (("github", FindingState.FOUND), ("codeberg", FindingState.NOT_FOUND)):
            source = await sources.get_or_create(
                name, category="code_hosting", base_url="https://%s.test" % name
            )
            await findings.upsert_with_observation(
                investigation_id=investigation.id,
                target_id=investigation.targets[0].id,
                source=source,
                state=state,
                verification_status=VerificationStatus.VERIFIED,
                evidence_summary="%s answered for octocat" % name,
                confidence=0.9,
                public_url="https://%s.test/octocat" % name,
            )
            await tasks.insert_pending(
                investigation.id,
                [
                    {
                        "investigation_id": investigation.id,
                        "target_id": investigation.targets[0].id,
                        "source_id": source.id,
                        "status": "completed",
                        "attempts": 1,
                    }
                ],
            )
        await investigations.set_status(investigation.id, InvestigationStatus.COMPLETED)
        return investigation.id


async def test_a_scan_is_created_from_one_identifier(client: AsyncClient) -> None:
    """One string in, an id and the kind we read from it out."""
    response = await client.post("/api/scan", json={"target": "octocat", "consent": True})

    assert response.status_code == 202, response.text
    assert response.json()["kind"] == "username"
    assert (await client.get("/api/scan/%s" % response.json()["id"])).status_code == 200


async def test_the_kind_is_read_from_the_identifier(client: AsyncClient) -> None:
    """An email is an email without the caller having to say so."""
    response = await client.post("/api/scan", json={"target": "name@example.org", "consent": True})

    assert response.status_code == 202, response.text
    assert response.json()["kind"] == "email"


@pytest.mark.parametrize("switch", ["also_local", "internetdb"])
async def test_a_switch_this_build_cannot_honour_is_refused(
    client: AsyncClient, switch: str
) -> None:
    """Ignoring a switch the user turned on would be worse than refusing it."""
    response = await client.post("/api/scan", json={"target": "octocat", switch: True, "consent": True})

    assert response.status_code == 400, response.text
    assert switch in response.json()["error"]


async def test_the_scan_state_carries_counts_and_named_results(
    client: AsyncClient, db: Database
) -> None:
    """His renderer needs the numbers and the per-platform rows in one answer."""
    scan = await finished_scan(db)

    body = (await client.get("/api/scan/%s" % scan)).json()

    assert body["state"] == "done"
    assert body["total"] == 2 and body["done"] == 2
    assert body["found"] == 1
    by_name = {row["name"]: row for row in body["results"]}
    assert by_name["github"]["status"] == "found"
    assert by_name["github"]["level"] == "ok"
    assert by_name["github"]["url"] == "https://github.test/octocat"
    assert by_name["codeberg"]["status"] == "not_found"
    assert by_name["codeberg"]["note"].startswith("codeberg answered")


async def test_the_declined_panels_are_absent_not_zero(
    client: AsyncClient, db: Database
) -> None:
    """A zero would be an answer; Decision AA says this system does not give one."""
    scan = await finished_scan(db)

    body = (await client.get("/api/scan/%s" % scan)).json()

    for absent in ("score", "identity", "email", "phone_external", "derived_username"):
        assert absent not in body, absent


async def test_a_phone_scan_carries_offline_metadata_and_its_disclaimer(
    client: AsyncClient,
) -> None:
    """Phone facts are reference data, and Decision B says they must say so."""
    created = await client.post("/api/scan", json={"target": "+201000000000", "consent": True})
    assert created.status_code == 202, created.text

    body = (await client.get("/api/scan/%s" % created.json()["id"])).json()

    assert body["kind"] == "phone"
    assert body["phone"]["e164"] == "+201000000000"
    assert body["phone"]["disclaimer"]


async def test_an_unknown_scan_is_a_404_with_a_sentence(client: AsyncClient) -> None:
    """His contract wants a sentence, and a 404 rather than a 403."""
    response = await client.get("/api/scan/" + "0" * 32)

    assert response.status_code == 404
    assert "error" in response.json()


async def test_a_scan_without_a_declared_basis_is_refused_and_stores_nothing(
    client: AsyncClient, db: Database
) -> None:
    """No basis, no run: the refusal is the interface's own sentence and nothing is written."""
    response = await client.post("/api/scan", json={"target": "octocat"})

    assert response.status_code == 400
    assert response.json() == {"error": CONSENT_SENTENCE}
    async with db.transaction() as session:
        assert await InvestigationRepository(session).count() == 0


async def test_an_unticked_box_is_refused_rather_than_stored_as_false(
    client: AsyncClient, db: Database
) -> None:
    """A false is not a record of a declined check; it is a request that never became a run."""
    response = await client.post("/api/scan", json={"target": "octocat", "consent": False})

    assert response.status_code == 400
    assert response.json() == {"error": CONSENT_SENTENCE}
    async with db.transaction() as session:
        assert await InvestigationRepository(session).count() == 0


async def test_the_declaration_is_stored_with_its_moment_and_logged_as_declared(
    client: AsyncClient, db: Database
) -> None:
    """The row carries the declaration and when it was given; the log says declared, not verified."""
    created = await client.post("/api/scan", json={"target": "octocat", "consent": True})
    assert created.status_code == 202, created.text

    async with db.transaction() as session:
        investigation = await InvestigationRepository(session).get(created.json()["id"])
        assert investigation is not None
        assert investigation.consent_declared is True
        assert investigation.consent_declared_at is not None
        moment = investigation.consent_declared_at
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        assert abs((datetime.now(timezone.utc) - moment).total_seconds()) < 300
        entries = await AuditRepository(session).list_for_investigation(investigation.id)

    summary = " ".join(entry.summary for entry in entries)
    assert "operator declared" in summary
    assert "cannot verify it" in summary
    assert "verified that" not in summary
    assert "confirmed the owner agreed" not in summary
