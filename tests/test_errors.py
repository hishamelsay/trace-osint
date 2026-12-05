"""Error handling: one response shape, request ids, no internals leaked."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_investigation_repository

pytestmark = pytest.mark.integration


async def test_not_found_uses_the_error_envelope(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.get("/api/investigations/missing")

    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) >= {"code", "message", "request_id"}
    assert body["error"]["code"] == "not_found"
    assert response.headers["X-Request-ID"] == body["error"]["request_id"]


async def test_validation_error_lists_each_field(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "email", "value": "nope"}, {"kind": "phone", "value": "1"}]},
    )

    assert response.status_code == 422
    details = response.json()["error"]["details"]
    assert [detail["field"] for detail in details] == ["targets.0.value", "targets.1.value"]
    assert all(detail["type"] for detail in details)


async def test_query_parameter_validation_is_reported(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.get("/api/investigations", params={"limit": 500})

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "limit"


async def test_unhandled_failure_returns_generic_500(app) -> None:  # type: ignore[no-untyped-def]
    class ExplodingRepository:
        async def get(self, investigation_id: str):  # type: ignore[no-untyped-def]
            raise RuntimeError("database exploded with secret detail")

        async def list(self, **kwargs):  # type: ignore[no-untyped-def]
            raise RuntimeError("database exploded with secret detail")

        async def count(self) -> int:
            raise RuntimeError("database exploded with secret detail")

    app.dependency_overrides[get_investigation_repository] = lambda: ExplodingRepository()
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://trace.test") as failing_client:
        response = await failing_client.get("/api/investigations/anything")

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    assert "secret detail" not in response.text
    assert error["request_id"]
    app.dependency_overrides.clear()


async def test_unsupported_method_is_rejected(client) -> None:  # type: ignore[no-untyped-def]
    response = await client.delete("/api/investigations")

    assert response.status_code == 405
