"""A phone-only run: the offline panel is the result, so the run exists and completes.

The refusal in ``create_investigation`` exists to stop a run that has no answer at all.
A phone number is not that case: the panel is an analysis of the number itself, produced
without contacting anyone, so a phone-only run must be created, run to completion, and
say in its own words that nothing was asked and nothing failed.
"""

from __future__ import annotations

import asyncio

from httpx import AsyncClient
from sqlalchemy import update

from app.db.models import Source

API = "/api/investigations"
NUMBER = "+201012345678"


async def _create_phone_run(client: AsyncClient) -> dict:
    created = await client.post(API, json={"targets": [{"kind": "phone", "value": NUMBER}]})
    assert created.status_code == 201, created.text
    return created.json()


async def _wait_for_finish(client: AsyncClient, investigation_id: str) -> str:
    """Poll the run until it stops moving, the way a client would."""
    for _ in range(50):
        body = (await client.get(f"{API}/{investigation_id}")).json()
        if body["status"] in {"completed", "failed", "cancelled"}:
            return body["status"]
        await asyncio.sleep(0.1)
    raise AssertionError("the run did not finish")


async def test_a_phone_only_run_is_created(client: AsyncClient) -> None:
    """The panel is a result, so the run is not refused before it exists."""
    body = await _create_phone_run(client)

    assert body["targets"][0]["kind"] == "phone"
    assert body["targets"][0]["value"] == NUMBER


async def test_a_phone_only_run_completes(client: AsyncClient) -> None:
    """It starts, it finishes, and it stores no finding: nothing was asked."""
    created = await _create_phone_run(client)
    started = await client.post(f"{API}/{created['id']}/run")
    assert started.status_code == 202, started.text

    assert await _wait_for_finish(client, created["id"]) == "completed"
    body = (await client.get(f"{API}/{created['id']}")).json()
    assert body["findings"] == []


async def test_the_run_page_says_nothing_was_contacted_and_prints_the_panel(
    client: AsyncClient,
) -> None:
    """The page states the reading before it shows the facts."""
    created = await _create_phone_run(client)
    await client.post(f"{API}/{created['id']}/run")
    await _wait_for_finish(client, created["id"])

    page = await client.get(f"/investigations/{created['id']}")
    assert page.status_code == 200, page.text
    body = page.text
    assert "Nothing was contacted" in body
    # The plan left pairs out, so the sentence names them. It used to say "There was
    # nothing to ask" while the same page counted the pairs it never put - one run,
    # two accounts of it. The count now decides the words, and this page prints the
    # same number the not-checked section does.
    assert "There was nothing to ask" not in body
    assert "The plan left out" in body
    assert "Phone analysis" in body
    assert "Time zone" in body
    assert "Africa/Cairo" in body
    assert "Not a real-time carrier lookup" in body


async def test_the_export_prints_the_disclaimer(client: AsyncClient) -> None:
    """The exported document carries the limit, not only the page."""
    created = await _create_phone_run(client)
    await client.post(f"{API}/{created['id']}/run")
    await _wait_for_finish(client, created["id"])

    page = await client.get(f"/investigations/{created['id']}/document")
    assert page.status_code == 200, page.text
    body = page.text
    assert "Offline libphonenumber reference data" in body
    assert "Not a real-time carrier lookup and not a location or presence verification" in body
    assert "no platform was asked about it" in body


async def test_a_run_with_no_panel_and_no_platform_is_still_refused(
    client: AsyncClient, db
) -> None:  # type: ignore[no-untyped-def]
    """The refusal keeps its case: with every source off, a username has no answer either."""
    async with db.transaction() as session:
        await session.execute(update(Source).values(enabled=False))

    refused = await client.post(API, json={"targets": [{"kind": "username", "value": "octocat"}]})

    assert refused.status_code == 400, refused.text
    assert refused.json()["error"]["details"]["kinds"] == ["username"]
    assert refused.json()["error"]["details"]["admitted_platforms"] == 0
