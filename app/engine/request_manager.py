"""The HTTP request manager: one place where outbound requests happen.

The manager owns the whole outbound path: the network policy check, the
per-host rate limit, the global and per-host concurrency permits, the request
itself, response size limiting, redirect validation and the retry loop. Workers
never touch a socket directly, and the transport is an injected dependency, so
a test can supply a scripted transport or a real aiohttp transport pointed at a
local server.

Two properties matter more than speed here:

* the body is read with a hard ceiling, so a hostile or broken response cannot
  exhaust memory;
* every failure is classified. A timeout, a blocked destination, an oversized
  body and a 503 are different facts, and none of them is ever reported as
  "not found".
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol

import aiohttp
from yarl import URL

from app.core.logging import get_logger
from app.engine.concurrency import ConcurrencyController
from app.engine.exceptions import (
    BlockedDestination,
    SourceNotApproved,
    ConnectTimeout,
    ResponseTooLarge,
    TooManyRedirects,
    TotalTimeout,
    TransportFailure,
)
from app.engine.models import FetchResult
from app.engine.network import NetworkPolicy, PinnedDestination
from app.engine.rate_limiter import HostRateLimiter
from app.engine.resolver import PinnedResolver
from app.engine.retry import RetryPolicy, parse_retry_after
from app.engine.timeout import Timeouts

logger = get_logger(__name__)

REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


@dataclass(frozen=True, slots=True)
class TransportResponse:
    """One response, already bounded and decoded."""

    url: str
    status: int
    headers: Mapping[str, str]
    body: bytes
    elapsed_seconds: float = 0.0


class Transport(Protocol):
    """The narrow interface the manager needs from an HTTP client."""

    async def fetch(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeouts: Timeouts,
        max_bytes: int,
    ) -> TransportResponse: ...

    async def aclose(self) -> None: ...


class AiohttpTransport:
    """Real HTTP transport: pooled connections, bounded bodies, typed failures.

    The connector is built with :class:`~app.engine.resolver.PinnedResolver`, so
    name resolution during connection setup cannot disagree with the address the
    policy checked: only the addresses pinned for this request are ever used.
    """

    def __init__(
        self,
        *,
        policy: NetworkPolicy,
        timeouts: Timeouts,
        user_agent: str,
        max_connections: int,
        max_connections_per_host: int,
        max_bytes: int,
        resolver: PinnedResolver | None = None,
    ) -> None:
        self._policy = policy
        self._timeouts = timeouts
        self._user_agent = user_agent
        self._max_bytes = max_bytes
        self._resolver = resolver or PinnedResolver()
        self._session: aiohttp.ClientSession | None = None
        self._connector_limit = max_connections
        self._connector_limit_per_host = max_connections_per_host
        self._peer_checks = 0

    @property
    def resolver(self) -> PinnedResolver:
        """The pinned resolver the connector uses."""
        return self._resolver

    async def _session_or_create(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(
                    limit=self._connector_limit,
                    limit_per_host=self._connector_limit_per_host,
                    resolver=self._resolver,
                    use_dns_cache=False,
                ),
                timeout=aiohttp.ClientTimeout(
                    total=self._timeouts.total_seconds,
                    connect=self._timeouts.connect_seconds,
                ),
                headers={"User-Agent": self._user_agent},
                auto_decompress=True,
                trust_env=False,
            )
        return self._session

    def _verify_peer(self, response: aiohttp.ClientResponse, destination: PinnedDestination) -> None:
        """Confirm the socket really went to an address the policy approved.

        The resolver already restricts what can be connected to; this reads the
        address of the established connection back, so the claim is checked at
        the socket instead of being inferred from the configuration.
        """
        connection = getattr(response, "connection", None)
        transport = getattr(connection, "transport", None)
        if transport is None:
            return
        try:
            peername = transport.get_extra_info("peername")
        except (AttributeError, OSError):
            return
        if not isinstance(peername, tuple) or not peername:
            return
        address = str(peername[0]).split("%", 1)[0]
        self._peer_checks += 1
        if address not in destination.addresses:
            raise BlockedDestination(
                f"connection to {destination.host} used {address}, which the policy did not approve"
            )

    async def fetch(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeouts: Timeouts,
        max_bytes: int,
    ) -> TransportResponse:
        """Request one URL, following validated redirects up to the policy limit."""
        session = await self._session_or_create()
        current = url
        started = time.perf_counter()
        redirects: list[str] = []
        while True:
            # Every hop is resolved, validated and then pinned. The connector can
            # only open a socket to an address in this set, so the address that
            # was checked is the address that is connected to.
            destination = await self._policy.pin_destination(current)
            token = self._resolver.pin(destination.host, destination.addresses)
            try:
                async with session.get(
                    current,
                    headers=dict(headers),
                    allow_redirects=False,
                    timeout=aiohttp.ClientTimeout(
                        total=timeouts.total_seconds, connect=timeouts.connect_seconds
                    ),
                ) as response:
                    self._verify_peer(response, destination)
                    if response.status in REDIRECT_STATUSES:
                        location = response.headers.get("Location")
                        if not location:
                            raise TransportFailure(f"{current} redirected without a Location header")
                        if len(redirects) >= self._policy.max_redirects:
                            raise TooManyRedirects(
                                f"more than {self._policy.max_redirects} redirects from {url}"
                            )
                        current = str(URL(current).join(URL(location)))
                        redirects.append(current)
                        continue
                    body = bytearray()
                    async for chunk in response.content.iter_chunked(8192):
                        body.extend(chunk)
                        if len(body) > max_bytes:
                            raise ResponseTooLarge(
                                f"response body exceeded {max_bytes} bytes at {current}"
                            )
                    return TransportResponse(
                        url=current,
                        status=response.status,
                        headers={key.lower(): value for key, value in response.headers.items()},
                        body=bytes(body),
                        elapsed_seconds=time.perf_counter() - started,
                    )
            except aiohttp.ServerTimeoutError as exc:
                if "connect" in str(exc).lower():
                    raise ConnectTimeout(str(exc)) from exc
                raise TotalTimeout(str(exc)) from exc
            except asyncio.TimeoutError as exc:
                raise TotalTimeout(f"request to {current} exceeded {timeouts.total_seconds:g}s") from exc
            except aiohttp.ClientConnectorError as exc:
                raise TransportFailure(f"cannot connect to {current}: {exc}") from exc
            except aiohttp.ClientPayloadError as exc:
                raise TransportFailure(f"incomplete response from {current}: {exc}") from exc
            except aiohttp.ClientError as exc:
                raise TransportFailure(f"request to {current} failed: {exc}") from exc
            finally:
                self._resolver.release(token)

    async def aclose(self) -> None:
        """Close the session and its pool."""
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None


class HttpRequestManager:
    """Fetch approved URLs with limits, retries and classification."""

    def __init__(
        self,
        *,
        transport: Transport,
        policy: NetworkPolicy,
        retry_policy: RetryPolicy,
        limiter: HostRateLimiter,
        controller: ConcurrencyController,
        timeouts: Timeouts,
        max_bytes: int,
        user_agent: str,
        sleep: Any = asyncio.sleep,
        permit_wait_seconds: float = 20.0,
    ) -> None:
        self._transport = transport
        self._policy = policy
        self._retry = retry_policy
        self._limiter = limiter
        self._controller = controller
        self._timeouts = timeouts
        self._max_bytes = max_bytes
        self._user_agent = user_agent
        self._sleep = sleep
        self._permit_wait = float(permit_wait_seconds)

    @property
    def controller(self) -> ConcurrencyController:
        """The concurrency controller in use."""
        return self._controller

    @property
    def limiter(self) -> HostRateLimiter:
        """The rate limiter in use."""
        return self._limiter

    @property
    def policy(self) -> NetworkPolicy:
        """The network policy in use."""
        return self._policy

    @property
    def transport(self) -> Transport:
        """The transport in use."""
        return self._transport

    async def fetch(
        self, url: str, *, label: str = "", headers: Mapping[str, str] | None = None
    ) -> FetchResult:
        """Fetch one approved URL, retrying temporary failures.

        Returns a :class:`FetchResult` for every outcome, including the ones
        that never produced a response; the caller classifies it.
        """
        parts = self._policy.check_url(url)
        host = (parts.hostname or "").lower().rstrip(".")
        request_headers = {"User-Agent": self._user_agent, "Accept": "*/*"}
        if headers:
            # A platform that authenticates with a header (Twilio's Basic auth) needs
            # its own credential on the request. It is merged here rather than in the
            # collector, so the network policy, retries and per-host limits still own
            # every request.
            request_headers.update(headers)
        attempts = 0
        started = time.perf_counter()
        last_error: Exception | None = None
        while attempts < self._retry.total_attempts:
            attempts += 1
            # The wait for a turn is bounded. A host that asked for quiet through
            # Retry-After, or a host already at its concurrency cap, otherwise holds the
            # task pending with no attempt recorded: the run stays open with nothing to
            # show and nothing that ever fails.
            try:
                async with asyncio.timeout(self._permit_wait):
                    await self._limiter.acquire(host)
                # permit() releases the global permit itself if this await is
                # cancelled, so a bounded wait cannot leak capacity.
                permit = self._controller.permit(host)
                await permit.__aenter__()
            except TimeoutError:
                logger.info(
                    "host permit wait expired",
                    extra={
                        "url": url,
                        "label": label,
                        "host": host,
                        "waited_seconds": self._permit_wait,
                    },
                )
                return FetchResult(
                    url=url,
                    status=None,
                    body=b"",
                    headers={},
                    attempts=attempts,
                    elapsed_seconds=time.perf_counter() - started,
                    error=(
                        f"waited {self._permit_wait:g}s for a turn at {host} and was not sent"
                    ),
                    error_type="permit_timeout",
                )
            try:
                response = await self._transport.fetch(
                    url,
                    headers=request_headers,
                    timeouts=self._timeouts,
                    max_bytes=self._max_bytes,
                )
            except asyncio.CancelledError:
                # Cancellation is never retried and never swallowed.
                raise
            except (BlockedDestination, SourceNotApproved) as exc:
                logger.warning(
                    "request blocked by network policy",
                    extra={"url": url, "label": label, "reason": str(exc)},
                )
                return FetchResult(
                    url=url,
                    status=None,
                    body=b"",
                    headers={},
                    attempts=attempts,
                    elapsed_seconds=time.perf_counter() - started,
                    error=str(exc),
                    error_type="blocked",
                )
            except (ResponseTooLarge, TooManyRedirects) as exc:
                last_error = exc
                logger.warning(
                    "request refused by response limits",
                    extra={"url": url, "label": label, "reason": str(exc)},
                )
                return FetchResult(
                    url=url,
                    status=None,
                    body=b"",
                    headers={},
                    attempts=attempts,
                    elapsed_seconds=time.perf_counter() - started,
                    error=str(exc),
                    error_type="refused",
                )
            except (TotalTimeout, ConnectTimeout) as exc:
                # A timeout is not retried. Waiting the full deadline three times turns
                # one slow platform into 3x its deadline in the scan's wall time, and the
                # second and third attempts almost never answer when the first did not:
                # a host that could not answer in eight seconds is not going to answer in
                # the next eight. One attempt, then the failure is recorded. A status
                # worth retrying (429, 5xx) still is, below and in the retry policy.
                logger.info(
                    "timeout not retried",
                    extra={
                        "url": url,
                        "label": label,
                        "attempt": attempts,
                        "error_type": type(exc).__name__,
                    },
                )
                return FetchResult(
                    url=url,
                    status=None,
                    body=b"",
                    headers={},
                    attempts=attempts,
                    elapsed_seconds=time.perf_counter() - started,
                    error=str(exc),
                    error_type="timeout",
                )
            except TransportFailure as exc:
                last_error = exc
                retry_after = None
            else:
                retry_after = parse_retry_after(response.headers.get("retry-after"))
                if not self._retry.should_retry_status(response.status):
                    return FetchResult(
                        url=response.url,
                        requested_url=url,
                        status=response.status,
                        body=response.body,
                        headers=response.headers,
                        attempts=attempts,
                        elapsed_seconds=time.perf_counter() - started,
                    )
                if retry_after is not None and self._retry.should_retry_status(response.status):
                    # A Retry-After applies to the host, not to this one task: every
                    # other request to the same host waits for the same deadline.
                    self._limiter.defer(host, retry_after)
                last_error = TransportFailure(f"HTTP {response.status} from {url}")
                if attempts >= self._retry.total_attempts:
                    return FetchResult(
                        url=response.url,
                        requested_url=url,
                        status=response.status,
                        body=response.body,
                        headers=response.headers,
                        attempts=attempts,
                        elapsed_seconds=time.perf_counter() - started,
                        error=f"HTTP {response.status}",
                        error_type="status",
                    )
            finally:
                # Every exit from the block above - a return, a retry, or a raise - gives
                # the two permits back before the next attempt asks for them again.
                await permit.__aexit__(None, None, None)
            delay = self._retry.backoff(attempts, retry_after=retry_after)
            if delay is None or attempts >= self._retry.total_attempts:
                break
            logger.info(
                "retrying request",
                extra={
                    "url": url,
                    "label": label,
                    "attempt": attempts,
                    "delay_seconds": round(delay, 3),
                    "error_type": type(last_error).__name__ if last_error else "status",
                },
            )
            await self._sleep(delay)
        return FetchResult(
            url=url,
            status=None,
            body=b"",
            headers={},
            attempts=attempts,
            elapsed_seconds=time.perf_counter() - started,
            error=str(last_error) if last_error else "request failed",
            error_type=type(last_error).__name__ if last_error else "unknown",
        )

    async def aclose(self) -> None:
        """Close the underlying transport."""
        await self._transport.aclose()


def build_request_manager(
    *,
    settings: Any,
    registry_hosts: frozenset[str],
    transport: Transport | None = None,
) -> HttpRequestManager:
    """Build a request manager from settings.

    Production code calls this without a transport: the aiohttp transport is
    created here and the network policy forbids loopback. A test passes its own
    transport (or builds its own manager) when it needs a local server.
    """
    policy = NetworkPolicy(
        allowed_hosts=registry_hosts,
        allow_loopback=False,
        max_redirects=int(getattr(settings, "max_redirects", 3)),
    )
    timeouts = Timeouts.from_settings(settings)
    retry_policy = RetryPolicy.from_settings(settings)
    controller = ConcurrencyController(
        max_concurrent_requests=settings.max_concurrent_requests,
        per_host_max_concurrent=settings.per_host_max_concurrent,
    )
    limiter = HostRateLimiter(min_interval_seconds=float(getattr(settings, "per_host_min_interval_seconds", 0.0)))
    resolved_transport = transport or AiohttpTransport(
        policy=policy,
        timeouts=timeouts,
        user_agent=settings.user_agent,
        max_connections=settings.max_concurrent_requests,
        max_connections_per_host=settings.per_host_max_concurrent,
        max_bytes=settings.max_response_bytes,
        resolver=PinnedResolver(),
    )
    return HttpRequestManager(
        transport=resolved_transport,
        policy=policy,
        retry_policy=retry_policy,
        limiter=limiter,
        controller=controller,
        timeouts=timeouts,
        max_bytes=settings.max_response_bytes,
        user_agent=settings.user_agent,
        permit_wait_seconds=float(getattr(settings, "host_permit_timeout_seconds", 20.0)),
    )
