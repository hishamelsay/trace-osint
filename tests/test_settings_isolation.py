"""Configuration isolation.

The Phase 1.1 review found that request handling reached for the process-wide
cached settings instead of the settings the application was built with, so an
application created with ``max_targets_per_investigation=2`` still enforced 5
and a phone number was always parsed with the process default region.

These tests pin the corrected behaviour: every request is answered with the
settings of the application that received it, and nothing in the request path
touches the process cache. Each application uses its own temporary database.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.migrations import upgrade_to_head
from app.main import create_app


pytestmark = pytest.mark.integration

THREE_TARGETS = {
    "targets": [
        {"kind": "username", "value": "alpha"},
        {"kind": "username", "value": "bravo"},
        {"kind": "username", "value": "charlie"},
    ]
}


def make_settings(tmp_path: Path, name: str, **overrides: object) -> Settings:
    """Settings for one isolated application, with its own database file."""
    values: dict[str, object] = {
        "_env_file": None,
        "environment": "test",
        "database_url": f"sqlite+aiosqlite:///{tmp_path / (name + '.db')}",
        "log_level": "WARNING",
        "log_format": "text",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@asynccontextmanager
async def running(settings: Settings) -> AsyncIterator[FastAPI]:
    """An application with its real lifespan started and stopped.

    The database is migrated first: the lifespan verifies the schema revision
    and refuses to start a database that Alembic has not brought to head.
    """
    await upgrade_to_head(settings.database_url)
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@asynccontextmanager
async def client_for(settings: Settings) -> AsyncIterator[AsyncClient]:
    """An HTTP client bound to one application instance."""
    async with running(settings) as application:
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://trace.test") as http_client:
            yield http_client


async def test_a_target_cap_is_read_from_the_application(tmp_path: Path) -> None:
    """A cap of 2 rejects three targets; the same payload passes a cap of 5."""
    strict = make_settings(tmp_path, "strict", max_targets_per_investigation=2)
    permissive = make_settings(tmp_path, "permissive", max_targets_per_investigation=5)

    async with client_for(strict) as client:
        response = await client.post("/api/investigations", json=THREE_TARGETS)

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "bad_request"
    assert error["details"]["max_targets"] == 2

    async with client_for(permissive) as client:
        response = await client.post("/api/investigations", json=THREE_TARGETS)

    assert response.status_code == 201
    assert len(response.json()["targets"]) == 3


async def test_b_phone_region_is_read_from_the_application(tmp_path: Path) -> None:
    """The same national number is parsed with each application's own region."""
    american = make_settings(tmp_path, "american", default_phone_region="US")
    egyptian = make_settings(tmp_path, "egyptian", default_phone_region="EG")
    payload = {"targets": [{"kind": "phone", "value": "4152678901"}]}

    async with client_for(american) as client:
        response = await client.post("/api/investigations", json=payload)

    # No admitted platform checks phone numbers, so no run is created; the refusal
    # still reports the number as this application's region parsed it.
    assert response.status_code == 400
    assert response.json()["error"]["details"]["targets"][0]["value"] == "+14152678901"

    async with client_for(egyptian) as client:
        response = await client.post("/api/investigations", json=payload)

    assert response.status_code == 422
    detail = response.json()["error"]["details"][0]
    assert detail["field"] == "targets.0.value"
    assert "phone" in detail["message"].lower()


async def test_c_two_applications_do_not_leak_configuration(tmp_path: Path) -> None:
    """Two applications live in one process and keep their own settings."""
    first_settings = make_settings(
        tmp_path, "first", max_targets_per_investigation=2, default_phone_region="US"
    )
    second_settings = make_settings(
        tmp_path, "second", max_targets_per_investigation=4, default_phone_region="GB"
    )

    await upgrade_to_head(first_settings.database_url)
    await upgrade_to_head(second_settings.database_url)
    first = create_app(first_settings)
    second = create_app(second_settings)
    assert first.state.settings is first_settings
    assert second.state.settings is second_settings
    assert first.state.settings is not second.state.settings

    async with first.router.lifespan_context(first), second.router.lifespan_context(second):
        first_client = AsyncClient(transport=ASGITransport(app=first), base_url="http://first.test")
        second_client = AsyncClient(transport=ASGITransport(app=second), base_url="http://second.test")
        async with first_client, second_client:
            # The cap differs: three targets fit the second application only.
            assert (await first_client.post("/api/investigations", json=THREE_TARGETS)).status_code == 400
            assert (await second_client.post("/api/investigations", json=THREE_TARGETS)).status_code == 201

            # The phone region differs: a US number parses for the first only.
            us_payload = {"targets": [{"kind": "phone", "value": "4152678901"}]}
            gb_payload = {"targets": [{"kind": "phone", "value": "02079460958"}]}
            # A phone run is refused (nothing checks phones), and the refusal reports the
            # number parsed with the receiving application's own region.
            us_first = (await first_client.post("/api/investigations", json=us_payload)).json()
            assert us_first["error"]["details"]["targets"][0]["value"] == "+14152678901"
            assert (await first_client.post("/api/investigations", json=gb_payload)).status_code == 422
            gb_second = (await second_client.post("/api/investigations", json=gb_payload)).json()
            assert gb_second["error"]["details"]["targets"][0]["value"] == "+442079460958"
            assert (await second_client.post("/api/investigations", json=us_payload)).status_code == 422

            # One checkable run each, so each application wrote to its own database.
            one = {"targets": [{"kind": "username", "value": "alpha"}]}
            assert (await first_client.post("/api/investigations", json=one)).status_code == 201
            assert (await second_client.post("/api/investigations", json=one)).status_code == 201
            first_list = (await first_client.get("/api/investigations")).json()
            second_list = (await second_client.get("/api/investigations")).json()
            assert first_list["total"] == 1
            assert second_list["total"] == 2


async def test_request_handling_never_reads_the_process_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the global loader booby-trapped, every endpoint still works."""
    settings = make_settings(
        tmp_path, "isolated", default_phone_region="US", max_targets_per_investigation=3
    )

    def explode() -> Settings:  # pragma: no cover - only fails if the code regresses
        raise AssertionError("the request path read the process-wide settings")

    monkeypatch.setattr("app.core.config.get_settings", explode)
    monkeypatch.setattr("app.api.schemas.get_settings", explode, raising=False)

    async with client_for(settings) as client:
        health = await client.get("/api/health")
        created = await client.post(
            "/api/investigations",
            json={"targets": [{"kind": "username", "value": "octocat"}]},
        )
        refused = await client.post(
            "/api/investigations",
            json={"targets": [{"kind": "phone", "value": "4152678901"}]},
        )
        fetched = await client.get(f"/api/investigations/{created.json()['id']}")

    assert health.status_code == 200
    assert created.status_code == 201
    assert created.json()["targets"][0]["value"] == "octocat"
    assert fetched.status_code == 200
    # The refusal reports the number as this application's region parsed it.
    assert refused.status_code == 400
    assert refused.json()["error"]["details"]["targets"][0]["value"] == "+14152678901"
