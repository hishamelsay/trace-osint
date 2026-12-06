"""Health, root and OpenAPI behaviour."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


async def test_health_reports_real_database_probe(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == {"status": "ok", "dialect": "sqlite"}
    assert body["environment"] == "test"
    from app import __version__

    assert body["version"] == __version__
    assert body["uptime_seconds"] >= 0


async def test_health_returns_request_id_header(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.get("/api/health")

    assert response.headers["X-Request-ID"]
    assert len(response.headers["X-Request-ID"]) >= 16


async def test_supplied_request_id_is_echoed(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.get("/api/health", headers={"X-Request-ID": "trace-me-123"})

    assert response.headers["X-Request-ID"] == "trace-me-123"


async def test_the_api_index_points_at_api_and_docs(client) -> None:  # type: ignore[no-untyped-def]
    # "/" is the server-rendered investigation list now; the JSON API says where it
    # starts at its own prefix, which is what a caller looking for JSON needs.
    response = await client.get("/api")

    assert response.status_code == 200
    assert response.json()["api"] == "/api"
    assert response.json()["docs"] == "/docs"


async def test_openapi_lists_the_phase_one_endpoints(client) -> None:  # type: ignore[no-untyped-def]
    schema = (await client.get("/openapi.json")).json()

    paths = schema["paths"]
    assert "/api/health" in paths
    assert "/api/investigations" in paths
    assert "/api/investigations/{investigation_id}" in paths
    assert schema["info"]["title"] == "TRACE OSINT"
