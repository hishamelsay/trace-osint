"""The registry must request the platform's API template, not its base URL (2026-12-05).

The product ran end to end against the real catalog and returned nothing but
UNKNOWN: every check went to ``https://api.github.com?q=octocat`` instead of
``https://api.github.com/users/octocat``. The tests never caught it because they
built sources from catalog objects and never went through the registry row that
production uses. These tests go through the row.

Each one asserts the URL the engine would request, which is the value
``SourceWorker.execute`` passes to the transport (``task.source.url_for(...)``),
rather than the state that came back: a test on the state would pass for the
wrong reason, because an unreadable body also produces UNKNOWN.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import AsyncIterator

import pytest
import pytest_asyncio

from app.collectors.platforms import PLATFORMS, platform_by_name
from app.db.migrations import upgrade_to_head
from app.db.repositories.findings import SourceRepository
from app.db.session import Database
from app.engine.manager import InvestigationEngine


@pytest_asyncio.fixture
async def registry_env(settings) -> AsyncIterator[SimpleNamespace]:  # type: ignore[no-untyped-def]
    """A migrated database with no sources in it yet."""
    await upgrade_to_head(settings.database_url)
    database = Database(settings.database_url)
    yield SimpleNamespace(settings=settings, database=database)
    await database.dispose()


async def register(database: Database, name: str, base_url: str) -> None:
    """Store one source exactly as scripts/register_platforms.py stores it."""
    async with database.transaction() as session:
        platform = platform_by_name(name)
        await SourceRepository(session).get_or_create(
            name,
            category=platform.category if platform is not None else "other",
            base_url=base_url,
            notes="registered for the test",
        )


async def registry_for(env: SimpleNamespace):  # type: ignore[no-untyped-def]
    engine = InvestigationEngine(settings=env.settings, database=env.database)
    try:
        return await engine._load_registry()
    finally:
        await engine.shutdown()


@pytest.mark.asyncio
async def test_the_requested_url_is_the_api_template_not_the_base_url(
    registry_env: SimpleNamespace,
) -> None:
    """The one check that would have caught the defect the demo found."""
    await register(registry_env.database, "github", "https://api.github.com")

    registry = await registry_for(registry_env)

    spec = next(source for source in registry.sources if source.name == "github")
    # The row stores api.github.com, which is where github used to be asked. What is
    # requested is the catalog's template, which is now the profile address: the row is
    # a record of where the source was registered, not a second copy of the rule.
    assert spec.url_for("octocat") == "https://github.com/octocat"
    # The host follows the template; the stored row keeps what it was registered with.
    assert spec.host == "github.com"
    assert spec.base_url == "https://api.github.com"


@pytest.mark.asyncio
async def test_every_catalog_platform_is_asked_through_its_template(
    registry_env: SimpleNamespace,
) -> None:
    """All of them, so the next field swapped for a base URL is caught too."""
    for platform in PLATFORMS:
        await register(registry_env.database, platform.name, platform.base_url)

    registry = await registry_for(registry_env)

    for platform in PLATFORMS:
        spec = next(source for source in registry.sources if source.name == platform.name)
        assert spec.url_for("octocat") == platform.api_template.replace("{value}", "octocat"), (
            platform.name
        )
        assert spec.host == platform.api_template.split("/")[2].lower(), platform.name


@pytest.mark.asyncio
async def test_a_source_outside_the_catalog_keeps_its_configured_url(
    registry_env: SimpleNamespace,
) -> None:
    """An operator-registered source that the catalog does not know is not rewritten."""
    await register(registry_env.database, "example-org", "https://api.example.org")

    registry = await registry_for(registry_env)

    spec = next(source for source in registry.sources if source.name == "example-org")
    assert spec.url_for("octocat") == "https://api.example.org?q=octocat"


def test_the_application_builds_its_engine_without_an_injected_registry(
    registry_env: SimpleNamespace,
) -> None:
    """Production must read the rows; a registry built from catalog objects here
    would put the tests' shortcut into the product and hide the row again."""
    from app.engine.init import create_engine

    engine = create_engine(settings=registry_env.settings, database=registry_env.database)

    assert engine._registry is None, (
        "the application factory injected a registry, so the stored source rows would "
        "never be read and the URL template would come from wherever that registry got it"
    )
