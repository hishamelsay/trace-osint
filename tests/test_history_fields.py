"""History that shows what changed, not only that something did (2026-12-05).

A change row has always stored both sides in full, including the evidence text and
the URL, and the response left them out. These tests go through the route, because
the gap was in the response model rather than in the data.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.core.states import FindingState, VerificationStatus
from app.db.repositories.findings import SourceRepository
from app.db.repositories.observations import ObservationRepository
from app.db.session import Database


async def record_pair(
    db: Database, *, redact_previous: bool = False
) -> tuple[int, int]:
    """Record two answers for one pair and return (observation id, change id)."""
    async with db.transaction() as session:
        source = await SourceRepository(session).get_or_create(
            "github", category="code", base_url="https://api.github.com"
        )
        repository = ObservationRepository(session)
        first, _change, _created = await repository.record(
            source=source,
            target_kind="username",
            target_value="alice",
            state=FindingState.FOUND,
            verification_status=VerificationStatus.VERIFIED,
            confidence=0.9,
            evidence_summary="github answered HTTP 200 and the record's login field matched",
            public_url="https://github.com/alice",
        )
        second, change, _created = await repository.record(
            source=source,
            target_kind="username",
            target_value="alice",
            state=FindingState.NOT_FOUND,
            verification_status=VerificationStatus.VERIFIED,
            confidence=0.85,
            evidence_summary="github answered HTTP 404 with its absent-account body",
            public_url="https://github.com/alice",
        )
        assert change is not None
        if redact_previous:
            change.previous_state = FindingState.UNKNOWN.value
            change.previous_verification_status = VerificationStatus.INCONCLUSIVE.value
            change.previous_confidence = None
            change.previous_evidence_summary = None
            change.previous_public_url = None
            change.previous_observed_at = None
            change.previous_investigation_id = None
            change.previous_redacted_at = second.last_observed_at
            await session.flush()
        return second.id, change.id


@pytest.mark.asyncio
async def test_a_change_carries_what_each_side_saw(client: AsyncClient, db: Database) -> None:
    observation_id, _change_id = await record_pair(db)

    response = await client.get(f"/api/observations/{observation_id}")

    assert response.status_code == 200, response.text
    change = response.json()["changes"][0]
    assert change["previous_evidence_summary"].startswith("github answered HTTP 200")
    assert change["new_evidence_summary"].startswith("github answered HTTP 404")
    assert change["previous_public_url"] == "https://github.com/alice"
    assert change["new_public_url"] == "https://github.com/alice"
    assert change["fields_changed"] == ["state", "confidence"]
    assert change["previous_redacted"] is False
    assert change["previous_state"] == "FOUND"
    assert change["new_state"] == "NOT_FOUND"


@pytest.mark.asyncio
async def test_a_redacted_earlier_answer_is_not_reported_as_unknown(
    client: AsyncClient, db: Database
) -> None:
    """UNKNOWN is a real answer this system records; a deletion is not one."""
    observation_id, _change_id = await record_pair(db, redact_previous=True)

    response = await client.get(f"/api/observations/{observation_id}")

    change = response.json()["changes"][0]
    assert change["previous_redacted"] is True
    assert change["previous_state"] is None
    assert change["previous_verification_status"] is None
    assert change["previous_evidence_summary"] is None
    assert change["previous_public_url"] is None
    assert change["previous_investigation_id"] is None
    assert change["new_state"] == "NOT_FOUND"


@pytest.mark.asyncio
async def test_one_identifier_lists_every_source_that_answered(
    client: AsyncClient, db: Database
) -> None:
    observation_id, _change_id = await record_pair(db)

    response = await client.get(
        "/api/observations", params={"target_kind": "username", "target_value": "alice"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 1
    item = body["items"][0]
    assert item["id"] == observation_id
    assert item["source"]["name"] == "github"
    assert item["change_count"] == 1
    assert item["state"] == "NOT_FOUND"


@pytest.mark.asyncio
async def test_an_identifier_nobody_answered_returns_an_empty_list(client: AsyncClient) -> None:
    response = await client.get(
        "/api/observations", params={"target_kind": "username", "target_value": "nobody-at-all"}
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "target_kind": "username",
        "target_value": "nobody-at-all",
        "count": 0,
        "items": [],
    }
