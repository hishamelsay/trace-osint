"""Comparing two runs without claiming more than the answers support (2026-12-05).

The demo needs to show what changed between two runs. The danger in that screen is
not a missing row, it is a confident wrong one: a pair one run never asked must not
read as NOT_FOUND, and a check that failed must not read as a change. These tests go
through the route and assert the words, not only the shape.
"""

from __future__ import annotations

from typing import Sequence

import pytest
from httpx import AsyncClient

from app.core.states import FindingState, InvestigationStatus, TargetKind, VerificationStatus
from app.db.repositories import InvestigationRepository, SourceRepository, TargetSpec
from app.db.repositories.findings import FindingRepository
from app.db.session import Database

API = "/api/investigations"

#: One answer: (source name, target value, state, confidence, public url).
Answer = tuple[str, str, FindingState, float | None, str | None]


async def make_run(
    db: Database,
    answers: Sequence[Answer],
    *,
    status: str = "completed",
    selected_sources: Sequence[str] | None = None,
    operator: str = "tester",
) -> str:
    """Create one run with one finding per answer, and return its id."""
    values = sorted({value for _source, value, *_rest in answers})
    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value=value) for value in values],
            selected_sources=selected_sources,
            operator=operator,
        )
        findings = FindingRepository(session)
        sources = SourceRepository(session)
        for source_name, value, state, confidence, public_url in answers:
            source = await sources.get_or_create(
                source_name, category="code", base_url=f"https://{source_name}.test"
            )
            target = next(item for item in investigation.targets if item.value == value)
            await findings.upsert_with_observation(
                investigation_id=investigation.id,
                target_id=target.id,
                source=source,
                state=state,
                verification_status=VerificationStatus.VERIFIED,
                evidence_summary=f"{source_name} answered for {value}",
                confidence=confidence,
                public_url=public_url,
            )
        await investigations.set_status(investigation.id, InvestigationStatus(status))
        return investigation.id


def row_for(payload: dict, value: str, source_name: str) -> dict:
    """The diff row for one pair."""
    for row in payload["rows"]:
        if row["value"] == value and row["source_name"] == source_name:
            return row
    raise AssertionError(f"no row for {source_name}/{value} in {payload['rows']}")


async def test_a_definitive_answer_that_moved_is_changed(db: Database, client: AsyncClient) -> None:
    """FOUND then NOT_FOUND is the change the screen exists to show."""
    first = await make_run(
        db,
        [("github", "alice", FindingState.FOUND, 0.9, "https://github.com/alice")],
    )
    second = await make_run(
        db,
        [("github", "alice", FindingState.NOT_FOUND, 0.9, "https://github.com/alice")],
    )

    response = await client.get(f"{API}/{first}/diff/{second}")

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["complete"] is True
    row = row_for(payload, "alice", "github")
    assert row["row_class"] == "changed"
    assert row["fields_changed"] == ["state"]
    assert row["a"]["state"] == "FOUND"
    assert row["b"]["state"] == "NOT_FOUND"
    assert row["reason"] is None
    assert payload["summary"]["changed"] == 1


async def test_a_failed_check_is_not_comparable(db: Database, client: AsyncClient) -> None:
    """A rate limit says nothing about the account, so nothing is claimed."""
    first = await make_run(
        db,
        [("github", "alice", FindingState.FOUND, 0.9, "https://github.com/alice")],
    )
    second = await make_run(
        db,
        [("github", "alice", FindingState.RATE_LIMITED, None, None)],
    )

    payload = (await client.get(f"{API}/{first}/diff/{second}")).json()

    row = row_for(payload, "alice", "github")
    assert row["row_class"] == "not_comparable"
    assert row["fields_changed"] == []
    assert row["b"]["state"] == "RATE_LIMITED"


async def test_a_platform_the_other_run_did_not_ask_says_so(
    db: Database, client: AsyncClient
) -> None:
    """Only in one run is not absence: the reason comes from that run's selection."""
    first = await make_run(
        db,
        [
            ("github", "alice", FindingState.FOUND, 0.9, "https://github.com/alice"),
            ("gitlab", "alice", FindingState.FOUND, 0.9, "https://gitlab.com/alice"),
        ],
    )
    second = await make_run(
        db,
        [("github", "alice", FindingState.FOUND, 0.9, "https://github.com/alice")],
        selected_sources=["github"],
    )

    payload = (await client.get(f"{API}/{first}/diff/{second}")).json()

    row = row_for(payload, "alice", "gitlab")
    assert row["row_class"] == "only_in_a"
    assert row["b"] is None
    assert row["reason"] == "the platform was not in that run's selected sources, so it was not asked"
    assert row_for(payload, "alice", "github")["row_class"] == "unchanged"


async def test_a_target_asked_nowhere_says_so(db: Database, client: AsyncClient) -> None:
    """The not-asked record is what explains a pair the other run never had."""
    first = await make_run(
        db,
        [("github", "alice", FindingState.FOUND, 0.9, "https://github.com/alice")],
    )
    second = await make_run(db, [("github", "bob", FindingState.FOUND, 0.9, None)])
    # The plan recorded bob as unplannable for the second run.
    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        await investigations.set_status(second, InvestigationStatus.COMPLETED)
    from app.audit import record_run_started
    from app.db.repositories import AuditRepository

    async with db.transaction() as session:
        await record_run_started(
            AuditRepository(session),
            investigation_id=second,
            operator="tester",
            total_tasks=1,
            skipped_pairs=0,
            not_asked=[("username", "alice")],
        )

    payload = (await client.get(f"{API}/{first}/diff/{second}")).json()

    row = row_for(payload, "alice", "github")
    assert row["row_class"] == "only_in_a"
    assert row["reason"] == (
        "no approved source could check this identifier, so it was never asked"
    )


async def test_a_run_cannot_be_compared_with_itself(db: Database, client: AsyncClient) -> None:
    """Two identical runs would read as twelve unchanged rows and prove nothing."""
    run = await make_run(
        db, [("github", "alice", FindingState.FOUND, 0.9, "https://github.com/alice")]
    )

    response = await client.get(f"{API}/{run}/diff/{run}")

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "same_investigation"


async def test_a_cancelled_run_makes_the_comparison_incomplete(
    db: Database, client: AsyncClient
) -> None:
    """A run that stopped early has missing pairs that are not absences."""
    first = await make_run(
        db, [("github", "alice", FindingState.FOUND, 0.9, "https://github.com/alice")]
    )
    second = await make_run(
        db, [], status="cancelled", selected_sources=["github"]
    )

    payload = (await client.get(f"{API}/{first}/diff/{second}")).json()

    assert payload["complete"] is False
    assert row_for(payload, "alice", "github")["row_class"] == "only_in_a"


async def test_only_changes_drops_the_rows_that_did_not_move(
    db: Database, client: AsyncClient
) -> None:
    """The screen shows the difference; the unchanged rows stay available."""
    answers = [
        ("github", "alice", FindingState.FOUND, 0.9, "https://github.com/alice"),
        ("gitlab", "alice", FindingState.FOUND, 0.9, "https://gitlab.com/alice"),
    ]
    first = await make_run(db, answers)
    second = await make_run(
        db,
        [
            ("github", "alice", FindingState.NOT_FOUND, 0.8, "https://github.com/alice"),
            ("gitlab", "alice", FindingState.FOUND, 0.9, "https://gitlab.com/alice"),
        ],
    )

    full = (await client.get(f"{API}/{first}/diff/{second}")).json()
    changed_only = (
        await client.get(f"{API}/{first}/diff/{second}", params={"only_changes": "true"})
    ).json()

    assert full["summary"]["unchanged"] == 1
    assert [row["row_class"] for row in changed_only["rows"]] == ["changed"]


async def test_an_unknown_run_is_a_404(db: Database, client: AsyncClient) -> None:
    """A deleted or unknown id is not a comparison against nothing."""
    run = await make_run(
        db, [("github", "alice", FindingState.FOUND, 0.9, "https://github.com/alice")]
    )

    missing = await client.get(f"{API}/{run}/diff/inv_does_not_exist")
    assert missing.status_code == 404, missing.text

    async with db.transaction() as session:
        await InvestigationRepository(session).delete(run)
    deleted = await client.get(f"{API}/inv_does_not_exist/diff/{run}")
    assert deleted.status_code == 404, deleted.text
