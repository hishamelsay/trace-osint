"""Benchmarks and evidence for the Phase 2 engine.

Three subcommands, all against a controlled local server so the numbers measure
the engine and not the internet:

``bench``    runs the same workload at several concurrency settings and reports
             wall time, throughput and the maximum number of requests the server
             saw in flight at once.
``sse``      runs one investigation and prints the raw Server-Sent Events stream
             exactly as the endpoint produces it.
``persist``  runs one investigation and dumps the engine task rows and findings
             that were written to the database.

Usage: ./.venv/bin/python scripts/engine_benchmark.py bench
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

# Run from the project root so ``app`` is importable without installing it.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiohttp import web
from aiohttp.test_utils import TestServer
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.states import TargetKind
from app.db.migrations import upgrade_to_head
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
from app.main import create_app

DELAY_SECONDS = 0.05


class Server:
    """A local server that records concurrency while it answers."""

    def __init__(self) -> None:
        self.in_flight = 0
        self.max_in_flight = 0
        self.per_host: dict[str, int] = {}
        self.max_per_host: dict[str, int] = {}
        self.requests = 0
        self._server: TestServer | None = None

    async def __aenter__(self) -> "Server":
        application = web.Application()
        application.router.add_route("*", "/{tail:.*}", self._handle)
        self._server = TestServer(application)
        await self._server.start_server()
        return self

    async def __aexit__(self, *exc: object) -> None:
        assert self._server is not None
        await self._server.close()

    @property
    def port(self) -> int:
        assert self._server is not None
        return int(self._server.port)

    def url(self, host: str = "127.0.0.1", path: str = "/probe") -> str:
        return f"http://{host}:{self.port}{path}"

    async def _handle(self, request: web.Request) -> web.Response:
        host = request.host.split(":")[0]
        self.requests += 1
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        self.per_host[host] = self.per_host.get(host, 0) + 1
        self.max_per_host[host] = max(self.max_per_host.get(host, 0), self.per_host[host])
        try:
            await asyncio.sleep(DELAY_SECONDS)
            return web.Response(text="ok")
        finally:
            self.in_flight -= 1
            self.per_host[host] -= 1


async def build_environment(
    *,
    concurrency: int,
    per_host: int,
    sources: list[SourceSpec],
    settings_overrides: dict | None = None,
) -> SimpleNamespace:
    """A migrated temporary database plus an engine wired to the local server."""
    directory = Path(tempfile.mkdtemp(prefix="trace-bench-"))
    database_url = f"sqlite+aiosqlite:///{directory / 'bench.db'}"
    await upgrade_to_head(database_url)
    overrides = dict(settings_overrides or {})
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=database_url,
        log_level="WARNING",
        log_format="text",
        max_concurrent_requests=max(1, min(concurrency, 25)),
        per_host_max_concurrent=max(1, min(per_host, 10)),
        **overrides,
    )
    database = Database(database_url)
    registry = SourceRegistry(sources=tuple(sources))
    policy = NetworkPolicy(allowed_hosts=registry.hosts, allow_loopback=True)
    timeouts = Timeouts(connect_seconds=2.0, total_seconds=5.0)
    manager = HttpRequestManager(
        transport=AiohttpTransport(
            policy=policy,
            timeouts=timeouts,
            user_agent="trace-benchmark",
            max_connections=settings.max_concurrent_requests,
            max_connections_per_host=settings.per_host_max_concurrent,
            max_bytes=settings.max_response_bytes,
        ),
        policy=policy,
        retry_policy=RetryPolicy.from_settings(settings),
        limiter=HostRateLimiter(),
        controller=ConcurrencyController(
            max_concurrent_requests=settings.max_concurrent_requests,
            per_host_max_concurrent=settings.per_host_max_concurrent,
        ),
        timeouts=timeouts,
        max_bytes=settings.max_response_bytes,
        user_agent="trace-benchmark",
    )
    engine = InvestigationEngine(
        settings=settings, database=database, registry=registry, request_manager=manager
    )
    await engine.start()
    return SimpleNamespace(
        settings=settings, database=database, engine=engine, directory=directory
    )


async def make_investigation(database: Database, targets: int) -> str:
    async with database.transaction() as session:
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(kind=TargetKind.USERNAME, value=f"user{index}") for index in range(targets)]
        )
        return investigation.id


async def command_bench() -> None:
    """Concurrency benchmark: same workload, three limits."""
    print("engine benchmark - controlled local server, %.0f ms per request" % (DELAY_SECONDS * 1000))
    print("workload: 24 targets x 1 source = 24 requests per run")
    print()
    print(f"{'global':>6} {'per-host':>9} {'wall (s)':>9} {'req/s':>7} {'peak in flight':>15}")
    print("-" * 52)
    for concurrency, per_host in ((1, 1), (4, 4), (8, 8), (8, 2)):
        async with Server() as server:
            sources = [SourceSpec(name="bench", host="127.0.0.1", url_template=server.url())]
            env = await build_environment(concurrency=concurrency, per_host=per_host, sources=sources)
            try:
                investigation_id = await make_investigation(env.database, 24)
                started = time.perf_counter()
                await env.engine.submit(investigation_id)
                final = await env.engine.wait(investigation_id, timeout=60)
                elapsed = time.perf_counter() - started
                print(
                    f"{concurrency:>6} {per_host:>9} {elapsed:>9.3f} {24 / elapsed:>7.1f} "
                    f"{server.max_in_flight:>15}"
                )
                assert final.completed_tasks == 24, final.to_dict()
                assert final.status == "completed"
            finally:
                await env.engine.shutdown()
                await env.database.dispose()

    print()
    print("per-host independence - 24 targets x 2 hosts (127.0.0.1 and localhost),")
    print("global limit 8, per-host limit 2")
    print()
    print(f"{'host':>12} {'requests':>9} {'peak in flight':>15}")
    print("-" * 40)
    async with Server() as server:
        sources = [
            SourceSpec(name="host-a", host="127.0.0.1", url_template=server.url("127.0.0.1")),
            SourceSpec(name="host-b", host="localhost", url_template=server.url("localhost")),
        ]
        env = await build_environment(concurrency=8, per_host=2, sources=sources)
        try:
            investigation_id = await make_investigation(env.database, 12)
            started = time.perf_counter()
            await env.engine.submit(investigation_id)
            final = await env.engine.wait(investigation_id, timeout=60)
            elapsed = time.perf_counter() - started
            for host in ("127.0.0.1", "localhost"):
                print(f"{host:>12} {12:>9} {server.max_per_host.get(host, 0):>15}")
            print("-" * 40)
            print(f"wall {elapsed:.3f}s, tasks {final.completed_tasks}, status {final.status}")
            assert server.max_per_host.get("127.0.0.1", 0) <= 2
            assert server.max_per_host.get("localhost", 0) <= 2
        finally:
            await env.engine.shutdown()
            await env.database.dispose()


async def command_sse() -> None:
    """Capture the raw Server-Sent Events stream from the endpoint."""
    async with Server() as server:
        sources = [SourceSpec(name="sse", host="127.0.0.1", url_template=server.url())]
        env = await build_environment(concurrency=2, per_host=2, sources=sources)
        application = create_app(env.settings)
        try:
            async with application.router.lifespan_context(application):
                application.state.engine = env.engine
                investigation_id = await make_investigation(env.database, 3)
                await env.engine.submit(investigation_id)
                transport = ASGITransport(app=application)
                async with AsyncClient(transport=transport, base_url="http://trace.test") as client:
                    response = await client.get(
                        f"/api/investigations/{investigation_id}/events", timeout=30
                    )
                print(f"GET /api/investigations/{investigation_id}/events")
                print(f"HTTP {response.status_code} {response.headers['content-type']}")
                print()
                print(response.text)
                await env.engine.wait(investigation_id, timeout=30)
        finally:
            await env.engine.shutdown()
            await env.database.dispose()


async def command_persist() -> None:
    """Dump the rows one run wrote to the database."""
    async with Server() as server:
        sources = [SourceSpec(name="persist", host="127.0.0.1", url_template=server.url())]
        env = await build_environment(concurrency=2, per_host=2, sources=sources)
        try:
            investigation_id = await make_investigation(env.database, 2)
            await env.engine.submit(investigation_id)
            final = await env.engine.wait(investigation_id, timeout=30)
            print("progress after the run:")
            print(json.dumps(final.to_dict(), indent=2))
        finally:
            await env.engine.shutdown()
        database_file = env.directory / "bench.db"
        await env.database.dispose()
    connection = sqlite3.connect(database_file)
    try:
        print()
        print("engine_tasks:")
        for row in connection.execute(
            "SELECT id, investigation_id, target_id, source_id, status, attempts, "
            "http_status, finding_state, error FROM engine_tasks ORDER BY id"
        ):
            print(" ", row)
        print()
        print("findings:")
        for row in connection.execute(
            "SELECT id, target_id, source_id, state, verification_status, "
            "substr(evidence_summary, 1, 90) FROM findings ORDER BY id"
        ):
            print(" ", row)
        print()
        print("investigations:")
        for row in connection.execute("SELECT id, status, started_at, completed_at FROM investigations"):
            print(" ", row)
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 2 engine benchmarks and evidence")
    parser.add_argument("command", choices=("bench", "sse", "persist"))
    arguments = parser.parse_args()
    if arguments.command == "bench":
        asyncio.run(command_bench())
    elif arguments.command == "sse":
        asyncio.run(command_sse())
    else:
        asyncio.run(command_persist())


if __name__ == "__main__":
    main()
