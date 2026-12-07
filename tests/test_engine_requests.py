"""The HTTP request manager against controlled local servers.

Every case here runs a real aiohttp client against a real local server. What
each test proves is a property of the manager: the classification of a status,
that a temporary failure is retried and a permanent one is not, that a timeout
is bounded, that a body is capped, and that a redirect into the local network
is refused.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.states import FindingState, classify_transport_status
from app.engine.exceptions import (
    ConnectTimeout,
    ResponseTooLarge,
    SourceNotApproved,
    TotalTimeout,
    TransportFailure,
)
from tests.engine_support import FailingTransport, LocalServer, build_test_manager


async def test_a_successful_response(settings: Settings) -> None:
    async with LocalServer() as server:
        manager = build_test_manager(settings=settings)
        try:
            result = await manager.fetch(server.url("/ok"))
        finally:
            await manager.aclose()
    assert result.ok
    assert result.status == 200
    assert result.body == b"ok"
    assert result.attempts == 1
    assert server.requests == ["/ok"]


async def test_a_404_is_returned_once_and_classified_without_claiming_absence(
    settings: Settings,
) -> None:
    async with LocalServer() as server:
        manager = build_test_manager(settings=settings, max_attempts=2)
        try:
            result = await manager.fetch(server.url("/notfound"))
        finally:
            await manager.aclose()
    assert result.status == 404
    assert result.attempts == 1  # a permanent client error is not retried
    # Phase 1's rule holds: a bare 404 is not proof that an account is absent.
    assert classify_transport_status(404) is FindingState.UNKNOWN


async def test_a_429_is_retried_and_retry_after_is_honoured(settings: Settings) -> None:
    async with LocalServer(retry_after="1") as server:
        manager = build_test_manager(settings=settings, max_attempts=1, max_backoff=2.0)
        try:
            result = await manager.fetch(server.url("/rate"))
        finally:
            await manager.aclose()
    assert result.status == 429
    assert result.attempts == 2
    assert result.elapsed_seconds >= 0.9  # the Retry-After delay, not our backoff
    assert len(server.arrivals) == 2


async def test_a_temporary_server_failure_is_retried_until_it_recovers(
    settings: Settings,
) -> None:
    async with LocalServer(flaky_failures=2) as server:
        manager = build_test_manager(settings=settings, max_attempts=2)
        try:
            result = await manager.fetch(server.url("/flaky"))
        finally:
            await manager.aclose()
    assert result.status == 200
    assert result.body == b"recovered"
    assert result.attempts == 3
    assert server.requests == ["/flaky", "/flaky", "/flaky"]


async def test_a_permanent_client_error_is_not_retried(settings: Settings) -> None:
    async with LocalServer() as server:
        manager = build_test_manager(settings=settings, max_attempts=3)
        try:
            result = await manager.fetch(server.url("/bad"))
        finally:
            await manager.aclose()
    assert result.status == 400
    assert result.attempts == 1


async def test_a_total_timeout_is_bounded_and_classified(settings: Settings) -> None:
    async with LocalServer(slow_seconds=0.5) as server:
        manager = build_test_manager(settings=settings, total_timeout=0.1)
        try:
            result = await manager.fetch(server.url("/slow"))
        finally:
            await manager.aclose()
    assert result.status is None
    assert result.error_type == "timeout"
    assert result.elapsed_seconds < 0.5
    assert result.attempts == 1  # the deadline is not paid three times


async def test_a_connect_timeout_is_classified(settings: Settings) -> None:
    # A connect timeout cannot be produced reliably against a local socket, so the
    # transport raises the same typed error the aiohttp transport maps to.
    transport = FailingTransport(ConnectTimeout("connect timed out"))
    manager = build_test_manager(settings=settings, transport=transport, max_attempts=1)
    try:
        result = await manager.fetch("http://127.0.0.1:9/ok")
    finally:
        await manager.aclose()
    assert result.status is None
    # A timeout is not retried: a host that could not answer inside the deadline will
    # not answer inside the next one, and each extra attempt costs the whole deadline.
    assert result.error_type == "timeout"
    assert transport.calls == 1
    assert result.attempts == 1


async def test_a_total_timeout_is_not_retried(settings: Settings) -> None:
    transport = FailingTransport(TotalTimeout("request timed out"))
    manager = build_test_manager(settings=settings, transport=transport, max_attempts=2)
    try:
        result = await manager.fetch("http://127.0.0.1:9/ok")
    finally:
        await manager.aclose()
    assert result.status is None
    assert result.error_type == "timeout"
    assert transport.calls == 1  # one attempt, not three
    assert result.attempts == 1


async def test_a_connection_failure_that_is_not_a_timeout_is_still_retried(
    settings: Settings,
) -> None:
    transport = FailingTransport(TransportFailure("connection reset"))
    manager = build_test_manager(settings=settings, transport=transport, max_attempts=1)
    try:
        result = await manager.fetch("http://127.0.0.1:9/ok")
    finally:
        await manager.aclose()
    assert result.status is None
    assert transport.calls == 2  # an ordinary transport failure is still retried


async def test_an_oversized_response_is_refused(settings: Settings) -> None:
    async with LocalServer(large_bytes=8192) as server:
        manager = build_test_manager(settings=settings, max_bytes=1024)
        try:
            result = await manager.fetch(server.url("/large"))
        finally:
            await manager.aclose()
    assert result.status is None
    assert result.error_type == "refused"
    assert "exceeded" in (result.error or "")


async def test_the_default_cap_covers_a_page_as_large_as_a_channel_page() -> None:
    """A page the platform really serves is read, not refused.

    YouTube's channel page measured 2,817,869 bytes on 2026-12-07. With the old 512 KB
    cap every real channel was recorded as a size error, so an admitted platform could
    only ever report that a handle was missing. The default has to be above the pages an
    admitted platform actually serves; the refusal test above keeps the cap a cap.
    """
    shipped = Settings(_env_file=None)
    async with LocalServer(large_bytes=2_900_000) as server:
        manager = build_test_manager(settings=shipped, max_bytes=shipped.max_response_bytes)
        try:
            result = await manager.fetch(server.url("/large"))
        finally:
            await manager.aclose()
    assert result.status == 200
    assert len(result.body or b"") == 2_900_000


async def test_a_redirect_to_a_public_path_is_followed(settings: Settings) -> None:
    async with LocalServer() as server:
        manager = build_test_manager(settings=settings)
        try:
            result = await manager.fetch(server.url("/redirect-ok"))
        finally:
            await manager.aclose()
    assert result.status == 200
    assert result.body == b"ok"


async def test_a_redirect_into_the_local_network_is_refused(settings: Settings) -> None:
    async with LocalServer() as server:
        manager = build_test_manager(settings=settings)
        try:
            result = await manager.fetch(server.url("/redirect-metadata"))
        finally:
            await manager.aclose()
    assert result.status is None
    assert result.error_type == "blocked"
    assert "metadata" in (result.error or "")
    # The redirect target was never contacted: only the first hop was requested.
    assert server.requests == ["/redirect-metadata"]


async def test_a_redirect_loop_stops_at_the_configured_limit(settings: Settings) -> None:
    async with LocalServer() as server:
        manager = build_test_manager(settings=settings)
        try:
            result = await manager.fetch(server.url("/redirect-loop"))
        finally:
            await manager.aclose()
    assert result.status is None
    assert result.error_type == "refused"
    assert "redirect" in (result.error or "")


async def test_an_unapproved_host_never_reaches_the_network(settings: Settings) -> None:
    # A URL outside the registry is a caller error, so it raises before any socket
    # is opened rather than being reported as a source failure.
    manager = build_test_manager(settings=settings, hosts=("example.com",))
    try:
        with pytest.raises(SourceNotApproved):
            await manager.fetch("http://127.0.0.1:9/ok")
    finally:
        await manager.aclose()


async def test_the_body_limit_error_is_typed(settings: Settings) -> None:
    assert issubclass(ResponseTooLarge, Exception)
