"""One end-to-end run where a catalog platform answers from a local server.

The collector path is exercised through the engine rather than around it: a real
investigation is submitted, the worker fetches from a local stand-in for the
platform's API, and the persisted finding rows are read back. That is what
proves the detection reaches storage with its state, verification, confidence
and evidence intact, and that a rename-free match is not the only outcome that
survives the round trip.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import AsyncIterator

import pytest_asyncio
from aiohttp import web
from aiohttp.test_utils import TestServer

from app.collectors import CollectorRegistry, platform_by_name
from app.core.config import Settings
from app.core.states import (
    FindingState,
    InvestigationStatus,
    TargetKind,
    VerificationStatus,
)
from app.db.migrations import upgrade_to_head
from app.db.repositories.engine_tasks import EngineTaskRepository
from app.db.repositories.findings import FindingRepository
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.concurrency import ConcurrencyController
from app.engine.manager import InvestigationEngine
from app.engine.models import SourceRegistry, SourceSpec
from app.engine.network import NetworkPolicy
from app.engine.rate_limiter import HostRateLimiter
from app.engine.request_manager import AiohttpTransport, HttpRequestManager
from app.engine.retry import RetryPolicy
from app.engine.timeout import Timeouts


class GithubLikeServer:
    """A local stand-in for the GitHub user API: one handle exists, one does not."""

    def __init__(self) -> None:
        self.paths: list[str] = []
        self._server: TestServer | None = None

    async def __aenter__(self) -> "GithubLikeServer":
        application = web.Application()
        application.router.add_get("/users/alice", self._account)
        application.router.add_route("*", "/{tail:.*}", self._missing)
        self._server = TestServer(application)
        await self._server.start_server()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        assert self._server is not None
        await self._server.close()

    @property
    def port(self) -> int:
        assert self._server is not None
        return int(self._server.port)

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    async def _account(self, request: web.Request) -> web.StreamResponse:
        self.paths.append(request.path)
        return web.json_response({"login": "alice", "id": 1, "type": "User"})

    async def _missing(self, request: web.Request) -> web.StreamResponse:
        self.paths.append(request.path)
        # The shape GitHub actually answered for an absent handle in the capture:
        # a 404 alone is not an absence (Phase 3.2.3), so the stand-in serves the
        # platform's own body rather than a convenient one.
        return web.json_response(
            {
                "message": "Not Found",
                "documentation_url": "https://docs.github.com/rest",
                "status": "404",
            },
            status=404,
        )


@pytest_asyncio.fixture
async def env(settings: Settings) -> AsyncIterator[SimpleNamespace]:
    """A migrated database and the local platform stand-in."""
    await upgrade_to_head(settings.database_url)
    database = Database(settings.database_url)
    async with GithubLikeServer() as server:
        yield SimpleNamespace(settings=settings, database=database, server=server)
    await database.dispose()


async def make_engine(env: SimpleNamespace) -> InvestigationEngine:
    """An engine whose only source is a catalog platform, served locally."""
    source = SourceSpec(
        name="github",
        host="127.0.0.1",
        url_template=env.server.url("/users/{value}"),
        category="code_hosting",
        base_url="https://api.github.com",
    )
    registry = SourceRegistry(sources=(source,))
    policy = NetworkPolicy(allowed_hosts=registry.hosts, allow_loopback=True)
    timeouts = Timeouts(connect_seconds=1.0, total_seconds=2.0)
    manager = HttpRequestManager(
        transport=AiohttpTransport(
            policy=policy,
            timeouts=timeouts,
            user_agent="trace-test",
            max_connections=4,
            max_connections_per_host=4,
            max_bytes=65536,
        ),
        policy=policy,
        retry_policy=RetryPolicy(
            max_attempts=0, base_backoff_seconds=0.01, max_backoff_seconds=0.02
        ),
        limiter=HostRateLimiter(),
        controller=ConcurrencyController(
            max_concurrent_requests=4, per_host_max_concurrent=4
        ),
        timeouts=timeouts,
        max_bytes=65536,
        user_agent="trace-test",
    )
    engine = InvestigationEngine(
        settings=env.settings,
        database=env.database,
        registry=registry,
        request_manager=manager,
    )
    # The collector for this platform is asked at the stand-in's address, so the URL the
    # collector believes it asked for is the URL the stand-in answered. A status-only
    # platform compares those two, and a test whose stand-in sits on another host would
    # be measuring the comparison rather than the pipeline.
    engine._collectors = CollectorRegistry(
        [
            replace(
                platform_by_name("github"),
                api_template=env.server.url("/users/{value}"),
                base_url=env.server.url(""),
            )
        ]
    )
    await engine.start()
    return engine


async def read_findings(env: SimpleNamespace, investigation_id: str):
    """The persisted findings of one investigation."""
    async with env.database.transaction() as session:
        return list(await FindingRepository(session).list_for_investigation(investigation_id))


async def read_tasks(env: SimpleNamespace, investigation_id: str):
    """The persisted task rows of one investigation."""
    async with env.database.transaction() as session:
        return list(await EngineTaskRepository(session).list_for_investigation(investigation_id))


async def test_a_platform_run_stores_confirmed_and_absent_findings(
    env: SimpleNamespace,
) -> None:
    engine = await make_engine(env)
    try:
        async with env.database.transaction() as session:
            investigation = await InvestigationRepository(session).create(
                [
                    TargetSpec(kind=TargetKind.USERNAME, value="alice"),
                    TargetSpec(kind=TargetKind.USERNAME, value="bob"),
                ]
            )
            investigation_id = investigation.id
        await engine.submit(investigation_id)
        final = await engine.wait(investigation_id, timeout=10)
        tasks = await read_tasks(env, investigation_id)
        findings = await read_findings(env, investigation_id)
    finally:
        await engine.shutdown()

    assert final.status == "completed"
    assert final.successful_tasks == 2
    assert [task.status for task in tasks] == ["completed", "completed"]

    by_state = {finding.state: finding for finding in findings}
    assert set(by_state) == {FindingState.FOUND.value, FindingState.NOT_FOUND.value}

    found = by_state[FindingState.FOUND.value]
    assert found.verification_status == VerificationStatus.VERIFIED.value
    assert found.confidence == 0.95
    assert found.public_url == "https://github.com/alice"
    assert found.evidence_summary and "github" in found.evidence_summary
    assert "not evidence that it belongs to any particular person" in found.evidence_summary

    absent = by_state[FindingState.NOT_FOUND.value]
    # The catalog platform here is github, status-only: the 404 is the platform's own
    # answer, and the capture that makes it one is quoted in the stored sentence.
    assert absent.verification_status == VerificationStatus.VERIFIED.value
    assert absent.confidence == 0.9
    assert absent.public_url == "https://github.com/bob"
    assert absent.evidence_summary and "at the time of the check" in absent.evidence_summary
    assert platform_by_name("github").status_discriminator_capture in absent.evidence_summary
    # The absence was cross-checked in this run, and the stored sentence says which
    # signals agreed: the captured shape and the live control request.
    assert "platform_absence_signal" in absent.evidence_summary
    assert "live_control_probe" in absent.evidence_summary

    # One request per target, plus exactly one control request for the platform:
    # the stand-in answers every unknown path with the platform's absent shape, so
    # the control agreed and the absence survived to the stored row.
    controls = [path for path in env.server.paths if path not in ("/users/alice", "/users/bob")]
    assert len(controls) == 1, env.server.paths
    assert controls[0].startswith("/users/zzq"), controls[0]
    assert sorted(env.server.paths) == sorted(["/users/alice", "/users/bob", *controls])


async def test_the_investigation_status_is_recorded_as_completed(env: SimpleNamespace) -> None:
    engine = await make_engine(env)
    try:
        async with env.database.transaction() as session:
            investigation = await InvestigationRepository(session).create(
                [TargetSpec(kind=TargetKind.USERNAME, value="alice")]
            )
            investigation_id = investigation.id
        await engine.submit(investigation_id)
        await engine.wait(investigation_id, timeout=10)
        async with env.database.transaction() as session:
            stored = await InvestigationRepository(session).get(investigation_id)
    finally:
        await engine.shutdown()
    assert stored is not None
    assert stored.status == InvestigationStatus.COMPLETED.value
