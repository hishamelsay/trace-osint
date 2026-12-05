"""Controlled local servers and request-manager factories for engine tests.

Nothing in these tests contacts a real website. A local aiohttp server answers
deterministic responses per path, records how many requests were in flight at
once (so concurrency is *measured*, not inferred from sleeps), and records the
arrival time of every request (so rate limiting and retry timing are measured
too).

The loopback exception is injected here and nowhere else: the production
factory in :mod:`app.engine.request_manager` builds a policy with
``allow_loopback=False``, while these helpers build their own policy with
``allow_loopback=True`` so a test can point the engine at 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Mapping

from aiohttp import web
from aiohttp.test_utils import TestServer

from app.core.config import Settings
from app.engine.concurrency import ConcurrencyController
from app.engine.exceptions import TransportFailure
from app.engine.network import NetworkPolicy
from app.engine.rate_limiter import HostRateLimiter
from app.engine.request_manager import AiohttpTransport, HttpRequestManager, TransportResponse
from app.engine.retry import RetryPolicy
from app.engine.timeout import Timeouts


class LocalServer:
    """A local HTTP server whose behaviour is scripted per path."""

    def __init__(
        self,
        *,
        flaky_failures: int = 2,
        slow_seconds: float = 0.4,
        large_bytes: int = 8192,
        retry_after: str = "1",
    ) -> None:
        self.flaky_failures = flaky_failures
        self.slow_seconds = slow_seconds
        self.large_bytes = large_bytes
        self.retry_after = retry_after
        self.requests: list[str] = []
        self.hosts: list[str] = []
        self.arrivals: list[float] = []
        self.in_flight = 0
        self.max_in_flight = 0
        self.in_flight_per_host: dict[str, int] = {}
        self.max_in_flight_per_host: dict[str, int] = {}
        self._flaky_seen = 0
        self._server: TestServer | None = None

    # ------------------------------------------------------------------ lifecycle
    async def __aenter__(self) -> "LocalServer":
        application = web.Application()
        application.router.add_route("*", "/{tail:.*}", self._handle)
        self._server = TestServer(application)
        await self._server.start_server()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        if self._server is not None:
            await self._server.close()

    @property
    def port(self) -> int:
        """The port the server listens on."""
        assert self._server is not None
        return int(self._server.port)

    def url(self, path: str = "/ok", *, host: str = "127.0.0.1") -> str:
        """An absolute URL on this server."""
        return f"http://{host}:{self.port}{path}"

    # ------------------------------------------------------------------ handler
    async def _handle(self, request: web.Request) -> web.StreamResponse:
        host = request.host.split(":")[0]
        self.requests.append(request.path)
        self.hosts.append(host)
        self.arrivals.append(time.monotonic())
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        self.in_flight_per_host[host] = self.in_flight_per_host.get(host, 0) + 1
        self.max_in_flight_per_host[host] = max(
            self.max_in_flight_per_host.get(host, 0), self.in_flight_per_host[host]
        )
        try:
            return await self._respond(request)
        finally:
            self.in_flight -= 1
            self.in_flight_per_host[host] -= 1

    async def _respond(self, request: web.Request) -> web.StreamResponse:
        path = request.path
        if path.startswith("/ok"):
            return web.Response(text="ok")
        if path.startswith("/notfound"):
            return web.Response(status=404, text="missing")
        if path.startswith("/bad"):
            return web.Response(status=400, text="bad request")
        if path.startswith("/rate"):
            return web.Response(status=429, headers={"Retry-After": self.retry_after}, text="slow down")
        if path.startswith("/unavailable"):
            return web.Response(
                status=503, headers={"Retry-After": self.retry_after}, text="unavailable"
            )
        if path.startswith("/flaky"):
            self._flaky_seen += 1
            if self._flaky_seen <= self.flaky_failures:
                return web.Response(status=503, text="temporarily unavailable")
            return web.Response(text="recovered")
        if path.startswith("/concurrency"):
            await asyncio.sleep(0.08)
            return web.Response(text="done")
        if path.startswith("/slow"):
            await asyncio.sleep(self.slow_seconds)
            return web.Response(text="slow")
        if path.startswith("/hold"):
            await asyncio.sleep(0.4)
            return web.Response(text="held")
        if path.startswith("/never"):
            await asyncio.sleep(3600)
            return web.Response(text="never")
        if path.startswith("/large"):
            return web.Response(body=b"x" * self.large_bytes)
        if path.startswith("/redirect-ok"):
            raise web.HTTPFound("/ok")
        if path.startswith("/redirect-metadata"):
            raise web.HTTPFound("http://169.254.169.254/latest/meta-data/")
        if path.startswith("/redirect-private"):
            # A redirect to a name the test's scripted DNS maps to a private
            # address: the hop must be refused before the socket opens.
            raise web.HTTPFound(f"http://private.example:{request.url.port}/blocked")
        if path.startswith("/redirect-loop"):
            raise web.HTTPFound("/redirect-loop")
        return web.Response(text="default")


class FailingTransport:
    """A transport that raises a fixed exception, for failure classification."""

    def __init__(self, error: Exception) -> None:
        self.error = error
        self.calls = 0
        self.closed = False

    async def fetch(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeouts: Timeouts,
        max_bytes: int,
    ) -> TransportResponse:
        self.calls += 1
        raise self.error

    async def aclose(self) -> None:
        self.closed = True


def build_test_manager(
    *,
    settings: Settings,
    hosts: tuple[str, ...] = ("127.0.0.1",),
    allow_loopback: bool = True,
    max_concurrent: int = 4,
    per_host: int = 4,
    max_attempts: int = 0,
    base_backoff: float = 0.01,
    max_backoff: float = 0.05,
    retry_statuses: frozenset[int] = frozenset({429, 500, 502, 503, 504}),
    max_bytes: int = 65536,
    total_timeout: float = 2.0,
    connect_timeout: float = 1.0,
    min_interval: float = 0.0,
    transport: Any = None,
    resolver: Any = None,
) -> HttpRequestManager:
    """Build a request manager for a test, with its own policy and limits."""
    policy = NetworkPolicy(allowed_hosts=hosts, allow_loopback=allow_loopback, resolver=resolver)
    timeouts = Timeouts(connect_seconds=connect_timeout, total_seconds=total_timeout)
    controller = ConcurrencyController(
        max_concurrent_requests=max_concurrent, per_host_max_concurrent=per_host
    )
    limiter = HostRateLimiter(min_interval_seconds=min_interval)
    resolved = transport or AiohttpTransport(
        policy=policy,
        timeouts=timeouts,
        user_agent="trace-test",
        max_connections=max_concurrent,
        max_connections_per_host=per_host,
        max_bytes=max_bytes,
    )
    return HttpRequestManager(
        transport=resolved,
        policy=policy,
        retry_policy=RetryPolicy(
            max_attempts=max_attempts,
            base_backoff_seconds=base_backoff,
            max_backoff_seconds=max_backoff,
            retry_statuses=retry_statuses,
        ),
        limiter=limiter,
        controller=controller,
        timeouts=timeouts,
        max_bytes=max_bytes,
        user_agent="trace-test",
    )


def transport_failure(message: str = "boom") -> TransportFailure:
    """A plain transport failure for classification tests."""
    return TransportFailure(message)
