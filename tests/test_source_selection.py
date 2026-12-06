"""Source selection and catalog registration (Phase 3.1.1).

Phase 3.0 acceptance criteria covered here:

* criterion 7 - an unknown or disabled source in a selection is a ``422`` that
  names the reason, and the plan contains exactly the selected sources;
* criterion 8, partly - Reddit is never registered or enabled by the
  application itself.

The engine's planner is exercised through a real engine built on the test
database, and the plan's sources are compared by name. Nothing here submits a
run, so no request leaves the process.
"""

from __future__ import annotations

import pytest

from app.collectors.bootstrap import CATALOG
from app.collectors.platforms import PLATFORMS
from app.collectors.activation import activation_plan, read_classes, read_robots
from app.collectors.registry import ALL_PLATFORMS
from app.collectors.selfcheck import verdict_map
from app.core.config import Settings as _Settings
from app.core.config import Settings
from app.db.repositories import InvestigationRepository, SourceRepository, TargetSpec
from app.db.session import Database
from app.engine.init import create_engine
from app.engine.models import SourceRegistry, SourceSpec
from app.main import create_app
from app.core.states import TargetKind

API = "/api/investigations"

#: What a fresh installation should register: the catalog's enabled platforms.
# The catalog, not the username tuple: gravatar ships enabled and is registered, so a
# count taken from PLATFORMS alone would be wrong by one.
ENABLED = tuple(platform.name for platform in CATALOG if platform.enabled_by_default)

#: The platforms the terms review allows and the self-check verified: activation adds
#: their rows at startup, so a fresh database holds these as well as the shipped ones.
ACTIVATED = tuple(
    platform.name
    for platform in activation_plan(
        [item for item in ALL_PLATFORMS if "username" in item.target_kinds],
        verdict_map(_Settings(_env_file=None).selfcheck_report_path),
        read_classes(),
        read_robots(),
    )["added"]
)
REGISTERED = ENABLED + ACTIVATED



def source_spec(name: str) -> SourceSpec:
    """A registry entry for one platform name."""
    platform = next(item for item in PLATFORMS if item.name == name)
    host = platform.base_url.split("//", 1)[1]
    return SourceSpec(
        name=platform.name,
        host=host,
        url_template=platform.base_url,
        category=platform.category,
        base_url=platform.base_url,
    )


# ------------------------------------------------------------------ startup


async def test_startup_registers_the_enabled_catalog(client, db) -> None:
    """A fresh database ends up with exactly the enabled catalog platforms."""
    async with db.transaction() as session:
        rows = await SourceRepository(session).list()
    assert {row.name for row in rows} == set(REGISTERED)
    assert all(row.base_url for row in rows)
    assert all(row.enabled for row in rows)


async def test_reddit_is_not_registered_by_startup(client, db) -> None:
    """The disabled platform is not switched on by the application itself."""
    async with db.transaction() as session:
        rows = {row.name: row for row in await SourceRepository(session).list()}
    assert "reddit" not in rows


async def test_registration_is_idempotent(app, db) -> None:
    """Running the registration again adds nothing and duplicates nothing."""
    from app.collectors.bootstrap import register_catalog_sources

    first = await register_catalog_sources(db)
    second = await register_catalog_sources(db)
    assert first == second == ENABLED
    async with db.transaction() as session:
        rows = await SourceRepository(session).list()
    assert len(rows) == len(REGISTERED)
    assert len({row.name for row in rows}) == len(rows)


async def test_startup_does_not_re_enable_a_disabled_source(settings, migrate) -> None:
    """An operator's decision to disable a source survives every restart."""
    await migrate(settings.database_url)
    database = Database(settings.database_url)
    try:
        async with database.transaction() as session:
            repository = SourceRepository(session)
            row = await repository.get_or_create(
                "github", category="code_hosting", base_url="https://api.github.com"
            )
            row.enabled = False
    finally:
        await database.dispose()

    application = create_app(settings)
    async with application.router.lifespan_context(application):
        running = application.state.db
        async with running.transaction() as session:
            rows = {row.name: row for row in await SourceRepository(session).list()}
        assert rows["github"].enabled is False
        assert set(rows) == set(REGISTERED)


async def test_registration_can_be_turned_off(settings, migrate) -> None:
    """A deployment that registers sources by hand can disable the startup step."""
    off = settings.model_copy(update={"register_catalog_sources": False})
    await migrate(off.database_url)
    application = create_app(off)
    async with application.router.lifespan_context(application):
        assert application.state.catalog_sources == ()
        async with application.state.db.transaction() as session:
            assert await SourceRepository(session).list() == []


# -------------------------------------------------------------- selection


async def test_create_with_a_selection_stores_the_canonical_names(client, db) -> None:
    """Names are stored as the registry spells them, and echoed back."""
    created = await client.post(
        API,
        json={"targets": [{"kind": "username", "value": "alice"}], "sources": ["GitHub", "gitlab"]},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["selected_sources"] == ["github", "gitlab"]
    async with db.transaction() as session:
        stored = await InvestigationRepository(session).get(body["id"])
    assert stored is not None
    assert stored.selected_sources == ["github", "gitlab"]


async def test_create_without_a_selection_means_every_source(client) -> None:
    """Omitting the list keeps the historical meaning: every registered source."""
    created = await client.post(API, json={"targets": [{"kind": "username", "value": "alice"}]})
    assert created.status_code == 201, created.text
    assert created.json()["selected_sources"] is None


async def test_unknown_source_is_a_422_naming_the_reason(client) -> None:
    """An unknown name is rejected, and the message says what is registered."""
    created = await client.post(
        API,
        json={"targets": [{"kind": "username", "value": "alice"}], "sources": ["not-a-platform-xyz"]},
    )
    assert created.status_code == 422
    text = created.text
    assert "sources.0" in text
    assert "unknown source 'not-a-platform-xyz'" in text
    assert "github" in text  # the registered names are listed


async def test_disabled_source_is_a_422_naming_the_reason(client, db) -> None:
    """A registered but disabled source cannot be selected."""
    async with db.transaction() as session:
        repository = SourceRepository(session)
        row = await repository.get_or_create(
            "reddit", category="social", base_url="https://www.reddit.com"
        )
        row.enabled = False
    created = await client.post(
        API,
        json={"targets": [{"kind": "username", "value": "alice"}], "sources": ["reddit"]},
    )
    assert created.status_code == 422
    assert "sources.0" in created.text
    assert "disabled" in created.text


async def test_source_without_a_base_url_is_a_422(client, db) -> None:
    """A source the engine cannot contact is refused rather than silently skipped."""
    async with db.transaction() as session:
        await SourceRepository(session).get_or_create("manual-only", category="other")
    created = await client.post(
        API,
        json={"targets": [{"kind": "username", "value": "alice"}], "sources": ["manual-only"]},
    )
    assert created.status_code == 422
    assert "no base URL" in created.text


@pytest.mark.parametrize(
    "sources",
    [["github", "GitHub"], ["github", "  "]],
    ids=["duplicate", "blank"],
)
async def test_malformed_selection_is_a_422(client, sources: list[str]) -> None:
    """A duplicate or blank name is a request error, not something to guess at."""
    created = await client.post(
        API,
        json={"targets": [{"kind": "username", "value": "alice"}], "sources": sources},
    )
    assert created.status_code == 422


async def test_empty_selection_is_a_422(client) -> None:
    """An empty list is ambiguous, so it is refused instead of read as 'all'."""
    created = await client.post(
        API, json={"targets": [{"kind": "username", "value": "alice"}], "sources": []}
    )
    assert created.status_code == 422


# ------------------------------------------------------------------ planner


def registry_of(*names: str) -> SourceRegistry:
    """A registry holding the given catalog platforms."""
    return SourceRegistry(sources=tuple(source_spec(name) for name in names))


async def test_plan_covers_exactly_the_selected_sources(session, settings, db) -> None:
    """A selection narrows the plan; a null selection keeps every source."""
    repository = InvestigationRepository(session)
    narrow = await repository.create(
        [TargetSpec(kind=TargetKind.USERNAME, value="alice")], selected_sources=["github"]
    )
    wide = await repository.create([TargetSpec(kind=TargetKind.USERNAME, value="alice")])
    engine = create_engine(settings=settings, database=db)
    registry = registry_of("github", "gitlab", "codeberg")

    narrow_plan = engine._plan(narrow, registry)
    wide_plan = engine._plan(wide, registry)

    assert [spec.name for spec in narrow_plan.sources] == ["github"]
    assert [spec.name for spec in wide_plan.sources] == ["github", "gitlab", "codeberg"]


async def test_plan_is_empty_when_a_selected_source_is_no_longer_registered(
    session, settings, db
) -> None:
    """A selection never degrades into 'check everything' when a source vanishes."""
    repository = InvestigationRepository(session)
    investigation = await repository.create(
        [TargetSpec(kind=TargetKind.USERNAME, value="alice")], selected_sources=["github"]
    )
    engine = create_engine(settings=settings, database=db)
    plan = engine._plan(investigation, registry_of("gitlab"))
    assert plan.sources == ()


async def test_plan_selection_is_case_insensitive(session, settings, db) -> None:
    """A stored name in another case still selects the registered source."""
    repository = InvestigationRepository(session)
    investigation = await repository.create(
        [TargetSpec(kind=TargetKind.USERNAME, value="alice")], selected_sources=["GitHub"]
    )
    engine = create_engine(settings=settings, database=db)
    plan = engine._plan(investigation, registry_of("github", "gitlab"))
    assert [spec.name for spec in plan.sources] == ["github"]


def test_settings_expose_the_registration_switch() -> None:
    """The startup registration is a documented, default-on setting."""
    assert Settings(_env_file=None).register_catalog_sources is True
