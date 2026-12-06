"""The platform list comes from the catalog, not from a number in a template (2026-12-05).

The home page advertises how many sites are checked. A constant there would be a
claim the code cannot support the moment a platform is added, disabled or held, so
the count comes from the registered rows and this test pins it to the catalog.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.collectors.bootstrap import CATALOG
from app.collectors.platforms import PLATFORMS
from app.collectors.activation import activation_plan, read_classes, read_robots
from app.collectors.registry import ALL_PLATFORMS
from app.collectors.selfcheck import verdict_map
from app.core.config import Settings as _Settings

#: What a fresh installation registers: the catalog's enabled platforms.
# Enabled catalog entries: the username platforms plus gravatar, which ships enabled.
ADMITTED = {platform.name for platform in CATALOG if platform.enabled_by_default}
ADMITTED |= set(
    platform.name
    for platform in activation_plan(
        [item for item in ALL_PLATFORMS if "username" in item.target_kinds],
        verdict_map(_Settings(_env_file=None).selfcheck_report_path),
        read_classes(),
        read_robots(),
    )["added"]
)


async def test_the_platform_count_comes_from_the_catalog(client: AsyncClient) -> None:
    """Registered and admitted counts are the catalog's, not a template's."""
    response = await client.get("/api/sources")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["registered"] == len(ADMITTED)
    assert body["admitted"] == len(ADMITTED)
    assert {item["name"] for item in body["items"]} == ADMITTED


async def test_a_held_platform_is_not_advertised(client: AsyncClient) -> None:
    """A platform the catalog holds back is not counted among the ones contacted."""
    body = (await client.get("/api/sources")).json()

    assert "reddit" not in {item["name"] for item in body["items"]}


async def test_each_entry_says_what_it_can_answer_for(client: AsyncClient) -> None:
    """A form can warn before a run only if the platform says what it accepts."""
    body = (await client.get("/api/sources")).json()

    for item in body["items"]:
        assert item["kinds"], item["name"]
        assert set(item["kinds"]) <= {"username", "email", "phone"}
