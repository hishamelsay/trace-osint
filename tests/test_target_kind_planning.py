"""Target-kind awareness in the plan (Phase 3.2.2).

A target value may reach only the sources that can answer for its kind. The plan
used to cross every target with every source, so an email address or a phone
number was URL-encoded into a profile request against all twelve platforms: the
value was disclosed to twelve third parties, and the only thing that came back
was a transport status. These tests pin the rule where it can be enforced - the
plan, the engine that builds it, and the worker that would otherwise send the
request - and pin that a username plan is unchanged.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import AsyncIterator, Sequence

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.collectors.models import Platform
from app.collectors.platforms import PLATFORMS
from app.collectors.registry import CollectorRegistry
from app.core.states import FindingState, TargetKind
from app.db.migrations import upgrade_to_head
from app.db.models import Finding
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.models import SourceSpec, TargetView, TaskSpec, TaskStatus
from app.engine.plan import TaskPlan, plan_for
from app.engine.worker import SourceWorker
from tests.engine_support import LocalServer
from tests.test_engine_lifecycle import make_engine, source

EMAIL = "hisham.elsayed@example.com"
PHONE = "+201001234567"
USERNAME = "alice"


def catalog_source(platform: Platform) -> SourceSpec:
    """The approved source a catalog platform is reached through."""
    return SourceSpec(
        name=platform.name,
        host=platform.base_url.split("//", 1)[-1],
        url_template=platform.api_template,
        category=platform.category,
        base_url=platform.base_url,
    )


def catalog_sources() -> tuple[SourceSpec, ...]:
    return tuple(catalog_source(platform) for platform in PLATFORMS)


def catalog_source_named(name: str) -> SourceSpec:
    for platform in PLATFORMS:
        if platform.name == name:
            return catalog_source(platform)
    raise AssertionError(f"{name} is not in the catalog")


def engine_plan(targets: Sequence[TargetView], sources: Sequence[SourceSpec]) -> TaskPlan:
    """A plan built the way the engine builds one, through the collector registry."""
    collectors = CollectorRegistry.default()

    def can_answer(spec: SourceSpec, kind: str) -> bool:
        return collectors.supports_kind(spec.name, kind)

    return TaskPlan(targets=tuple(targets), sources=tuple(sources), kind_support=can_answer)


# --------------------------------------------------------------------------- plan


def test_every_catalog_platform_declares_the_username_kind_only() -> None:
    collectors = CollectorRegistry.default()

    for platform in PLATFORMS:
        assert collectors.supports_kind(platform.name, TargetKind.USERNAME.value) is True
        assert collectors.supports_kind(platform.name, TargetKind.EMAIL.value) is False
        assert collectors.supports_kind(platform.name, TargetKind.PHONE.value) is False


def test_an_email_target_is_planned_against_no_catalog_source() -> None:
    sources = catalog_sources()

    plan = engine_plan([TargetView(id=1, kind=TargetKind.EMAIL.value, value=EMAIL)], sources)

    assert len(plan) == 0
    assert plan.total_tasks == 0
    assert list(plan) == []
    assert not plan
    assert plan.skipped_pairs == len(sources)
    assert plan.unplannable_kinds == (TargetKind.EMAIL.value,)
    assert [target.value for target in plan.unplannable_targets] == [EMAIL]
    assert plan.first_source is None


def test_a_phone_target_is_planned_against_no_catalog_source() -> None:
    sources = catalog_sources()

    plan = engine_plan([TargetView(id=1, kind=TargetKind.PHONE.value, value=PHONE)], sources)

    assert len(plan) == 0
    assert list(plan) == []
    assert plan.skipped_pairs == len(sources)
    assert plan.unplannable_kinds == (TargetKind.PHONE.value,)


def test_a_username_plan_is_unchanged() -> None:
    """One username against the catalog is the same plan it was before the rule."""
    sources = catalog_sources()

    plan = engine_plan([TargetView(id=1, kind=TargetKind.USERNAME.value, value=USERNAME)], sources)

    assert len(plan) == len(PLATFORMS)
    assert [(task.target.id, task.source.name, task.index) for task in plan] == [
        (1, platform.name, index) for index, platform in enumerate(PLATFORMS)
    ]
    assert plan.skipped_pairs == 0
    assert plan.unplannable_kinds == ()
    assert plan.first_source == PLATFORMS[0].name


def test_a_mixed_investigation_plans_only_the_pairs_a_source_can_answer() -> None:
    sources = catalog_sources()
    targets = [
        TargetView(id=1, kind=TargetKind.USERNAME.value, value=USERNAME),
        TargetView(id=2, kind=TargetKind.EMAIL.value, value=EMAIL),
        TargetView(id=3, kind=TargetKind.PHONE.value, value=PHONE),
    ]

    plan = engine_plan(targets, sources)

    assert len(plan) == len(PLATFORMS)
    assert plan.skipped_pairs == 2 * len(PLATFORMS)
    assert {task.target.kind for task in plan} == {TargetKind.USERNAME.value}
    assert [task.index for task in plan] == list(range(len(PLATFORMS)))
    assert plan.unplannable_kinds == (TargetKind.EMAIL.value, TargetKind.PHONE.value)


def test_the_total_matches_the_tasks_that_exist() -> None:
    """Progress reads the total, so it must equal what a walk actually yields."""
    sources = catalog_sources()
    targets = [
        TargetView(id=1, kind=TargetKind.USERNAME.value, value=USERNAME),
        TargetView(id=2, kind=TargetKind.EMAIL.value, value=EMAIL),
    ]

    plan = engine_plan(targets, sources)
    walked = list(plan)
    batched = [task for batch in plan.batches(5) for task in batch]

    assert plan.total_tasks == len(plan) == len(walked) == len(batched)
    assert [task.index for task in walked] == list(range(len(walked)))
    assert [task.key for task in walked] == [task.key for task in batched]


def test_a_capability_is_per_source_not_a_global_kind_rule() -> None:
    """The rule is what each source can answer, not a hard-coded username-only plan."""
    sources = catalog_sources()

    def email_for_github_only(spec: SourceSpec, kind: str) -> bool:
        return kind == TargetKind.USERNAME.value or (
            kind == TargetKind.EMAIL.value and spec.name == "github"
        )

    plan = TaskPlan(
        targets=(TargetView(id=1, kind=TargetKind.EMAIL.value, value=EMAIL),),
        sources=sources,
        kind_support=email_for_github_only,
    )

    assert [(task.source.name, task.index) for task in plan] == [("github", 0)]
    assert plan.skipped_pairs == len(sources) - 1


def test_the_default_capability_leaves_an_email_target_unplanned() -> None:
    """A plan built without a capability is a username plan, not an everything plan."""
    plan = plan_for([SimpleNamespace(id=1, kind=TargetKind.EMAIL.value, value=EMAIL)], catalog_sources())

    assert len(plan) == 0
    assert list(plan) == []


# ------------------------------------------------------------------------- worker


@pytest.mark.asyncio
async def test_the_worker_sends_nothing_for_a_kind_the_source_cannot_answer(db: Database) -> None:
    """A durable row that predates the rule must still not leak the target."""

    class RecordingRequests:
        def __init__(self) -> None:
            self.urls: list[str] = []

        async def fetch(self, url: str, *, label: str = ""):  # type: ignore[no-untyped-def]
            self.urls.append(url)
            raise AssertionError("a request was sent for a target kind the source cannot answer")

    requests = RecordingRequests()
    worker = SourceWorker(
        request_manager=requests,  # type: ignore[arg-type]
        database=db,
        collectors=CollectorRegistry.default(),
    )
    async with db.transaction() as session:
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(kind=TargetKind.EMAIL, value=EMAIL)]
        )
        investigation_id = investigation.id
        target_id = investigation.targets[0].id

    task = TaskSpec(
        index=0,
        target=TargetView(id=target_id, kind=TargetKind.EMAIL.value, value=EMAIL),
        source=catalog_source_named("github"),
    )
    outcome = await worker.execute(task, investigation_id=investigation_id)

    assert requests.urls == []
    assert outcome.status is TaskStatus.CANCELLED
    assert outcome.state is FindingState.UNKNOWN
    assert outcome.http_status is None
    assert outcome.attempts == 0
    assert outcome.public_url is None
    assert "No request was sent" in (outcome.evidence or "")

    async with db.transaction() as session:
        rows = (
            await session.scalars(
                select(Finding).where(Finding.investigation_id == investigation_id)
            )
        ).all()
    assert len(rows) == 1
    assert rows[0].state == FindingState.UNKNOWN.value
    assert rows[0].public_url is None


# -------------------------------------------------------------------- end to end


@pytest_asyncio.fixture
async def env(settings) -> AsyncIterator[SimpleNamespace]:  # type: ignore[no-untyped-def]
    """A migrated database and a local server that records every request."""
    await upgrade_to_head(settings.database_url)
    database = Database(settings.database_url)
    async with LocalServer() as server:
        yield SimpleNamespace(settings=settings, database=database, server=server)
    await database.dispose()


async def run_investigation(env: SimpleNamespace, kind: TargetKind, value: str):  # type: ignore[no-untyped-def]
    engine = await make_engine(env, [source(env, "/github", name="github")])
    try:
        async with env.database.transaction() as session:
            investigation = await InvestigationRepository(session).create(
                [TargetSpec(kind=kind, value=value)]
            )
        initial = await engine.submit(investigation.id)
        final = await engine.wait(investigation.id, timeout=5)
    finally:
        await engine.shutdown()
    return initial, final


@pytest.mark.asyncio
async def test_an_email_investigation_sends_no_request_at_all(env: SimpleNamespace) -> None:
    initial, final = await run_investigation(env, TargetKind.EMAIL, EMAIL)

    assert initial.total_tasks == 0
    assert final.total_tasks == 0
    assert env.server.requests == []


@pytest.mark.asyncio
async def test_a_phone_investigation_sends_no_request_at_all(env: SimpleNamespace) -> None:
    initial, final = await run_investigation(env, TargetKind.PHONE, PHONE)

    assert initial.total_tasks == 0
    assert final.total_tasks == 0
    assert env.server.requests == []


@pytest.mark.asyncio
async def test_a_username_investigation_still_sends_its_request(env: SimpleNamespace) -> None:
    """The rule must not silence the check that is supposed to happen."""
    initial, final = await run_investigation(env, TargetKind.USERNAME, USERNAME)

    assert initial.total_tasks == 1
    assert final.total_tasks == 1
    assert env.server.requests == ["/github"]
