"""Investigation creation, retrieval, listing and persistence."""

from __future__ import annotations

import re

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app

pytestmark = pytest.mark.integration

ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


async def test_create_persists_investigation_and_targets(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.post(
        "/api/investigations",
        json={
            "label": "phase-1 smoke",
            "targets": [
                {"kind": "username", "value": "torvalds"},
                {"kind": "email", "value": "person@example.com"},
            ],
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert ID_PATTERN.match(body["id"])
    assert body["status"] == "pending"
    assert body["label"] == "phase-1 smoke"
    assert body["findings"] == []
    assert [target["value"] for target in body["targets"]] == ["torvalds", "person@example.com"]
    assert all(isinstance(target["id"], int) for target in body["targets"])


async def test_get_returns_the_saved_record(client) -> None:  # type: ignore[no-untyped-def]
    created = (await client.post("/api/investigations", json={"targets": [{"kind": "username", "value": "torvalds"}]})).json()

    response = await client.get(f"/api/investigations/{created['id']}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == created["id"]
    assert body["targets"] == created["targets"]
    assert body["created_at"] == created["created_at"]


async def test_list_is_paginated_and_counted(client) -> None:  # type: ignore[no-untyped-def]
    for index in range(3):
        await client.post("/api/investigations", json={"targets": [{"kind": "username", "value": f"user{index}"}]})

    first_page = (await client.get("/api/investigations", params={"limit": 2})).json()
    second_page = (await client.get("/api/investigations", params={"limit": 2, "offset": 2})).json()

    assert first_page["total"] == 3
    assert len(first_page["items"]) == 2
    assert first_page["limit"] == 2 and first_page["offset"] == 0
    assert len(second_page["items"]) == 1
    assert second_page["offset"] == 2
    assert {item["id"] for item in first_page["items"]}.isdisjoint({item["id"] for item in second_page["items"]})


async def test_unknown_id_returns_404(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.get("/api/investigations/does-not-exist")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert "does-not-exist" in error["message"]
    assert error["request_id"]


async def test_investigation_survives_a_new_application_instance(client, settings) -> None:  # type: ignore[no-untyped-def]
    created = (await client.post("/api/investigations", json={"targets": [{"kind": "phone", "value": "+201001234567"}]})).json()

    # A second process, same database file: this is what proves persistence
    # rather than an in-memory object graph.
    second_app = create_app(settings)
    async with second_app.router.lifespan_context(second_app):
        transport = ASGITransport(app=second_app)
        async with AsyncClient(transport=transport, base_url="http://trace.test") as second_client:
            response = await second_client.get(f"/api/investigations/{created['id']}")

    assert response.status_code == 200
    assert response.json()["id"] == created["id"]
    assert response.json()["targets"][0]["value"] == "+201001234567"
