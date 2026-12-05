"""The server-rendered pages render, and they say the honest thing (2026-12-05).

These are not a substitute for looking at the screens; they are what stops a page
from breaking silently between demos. Each one asserts the words a reader depends
on rather than the markup: an incomplete run says it is incomplete above the
heading, a finding shows its evidence and what that evidence does not cover, and a
comparison never calls a check that did not run an absence.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.core.states import FindingState, InvestigationStatus, TargetKind, VerificationStatus
from app.db.repositories import InvestigationRepository, SourceRepository, TargetSpec
from app.db.repositories.findings import FindingRepository
from app.db.session import Database


async def make_run(
    db: Database,
    answers: list[tuple[str, FindingState]],
    *,
    status: str = "completed",
    label: str | None = None,
) -> str:
    """One run with a finding per answer."""
    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value="octocat")], label=label
        )
        findings = FindingRepository(session)
        sources = SourceRepository(session)
        for name, state in answers:
            source = await sources.get_or_create(
                name, category="code", base_url=f"https://{name}.test"
            )
            await findings.upsert_with_observation(
                investigation_id=investigation.id,
                target_id=investigation.targets[0].id,
                source=source,
                state=state,
                verification_status=VerificationStatus.VERIFIED,
                evidence_summary=f"{name} answered for octocat",
                confidence=0.9,
                public_url=f"https://{name}.test/octocat",
            )
        await investigations.set_status(investigation.id, InvestigationStatus(status))
        return investigation.id


async def test_the_list_page_renders(client: AsyncClient, db: Database) -> None:
    """The home page lists what exists."""
    await make_run(db, [("github", FindingState.FOUND)], label="Case 14")

    response = await client.get("/")

    assert response.status_code == 200, response.text
    assert "Case 14" in response.text


async def test_the_old_create_address_points_at_the_home_search_card(client: AsyncClient) -> None:
    """The create form is the search card now, so the old address must not 404."""
    response = await client.get("/investigations/new", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/#hero"


async def test_the_home_page_carries_the_search_card(client: AsyncClient, db: Database) -> None:
    """The card is the only way to start a run, and it asks for consent before it will."""
    await make_run(db, [("github", FindingState.FOUND)], label="Case 14")

    response = await client.get("/")

    assert response.status_code == 200, response.text
    assert 'id="scan-form"' in response.text
    assert 'id="consent"' in response.text
    assert "Case 14" in response.text


async def test_a_finding_page_shows_its_evidence_and_what_it_does_not_cover(
    client: AsyncClient, db: Database
) -> None:
    """The two honesty blocks are the product, not decoration."""
    run = await make_run(db, [("github", FindingState.FOUND)])

    response = await client.get(f"/investigations/{run}")

    assert response.status_code == 200, response.text
    assert "github answered for octocat" in response.text
    # The heading is upper-cased by the stylesheet, so match the text, not the pixels.
    assert "does not cover" in response.text.lower()
    assert "Confidence describes the evidence behind one finding" in response.text


async def test_an_unfinished_run_says_so_above_the_heading(
    client: AsyncClient, db: Database
) -> None:
    """A cancelled run is not a run that found nothing."""
    run = await make_run(db, [("github", FindingState.FOUND)], status="cancelled")

    response = await client.get(f"/investigations/{run}")

    assert response.status_code == 200, response.text
    assert "cancelled before it finished" in response.text.lower()


async def test_the_diff_page_reads_a_change_without_naming_a_disappearance(
    client: AsyncClient, db: Database
) -> None:
    """Two runs are compared with the words the log is allowed to use."""
    first = await make_run(db, [("github", FindingState.FOUND)], label="before")
    second = await make_run(db, [("github", FindingState.NOT_FOUND)], label="after")

    response = await client.get(f"/investigations/{first}/diff/{second}")

    assert response.status_code == 200, response.text
    assert "Answered differently" in response.text
    assert "disappeared" not in response.text
    assert "appeared" not in response.text


async def test_the_two_field_diff_form_redirects_to_the_comparison(
    client: AsyncClient, db: Database
) -> None:
    """The template's short form lands on the address the comparison actually has."""
    first = await make_run(db, [("github", FindingState.FOUND)])
    second = await make_run(db, [("github", FindingState.FOUND)])

    response = await client.get("/diff", params={"a": first, "b": second}, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == f"/investigations/{first}/diff/{second}"


async def test_an_unknown_investigation_page_is_not_found(client: AsyncClient) -> None:
    """A page for something that does not exist says so rather than rendering empty."""
    response = await client.get("/investigations/" + "0" * 32)

    assert response.status_code == 404
