"""DNS rebinding and destination pinning (Phase 2.1, Task 1).

The claim these tests defend is narrow and checkable: the socket is opened to an
address the policy checked. Nothing here says "a name was resolved safely"; each
test either inspects the addresses the policy approved, or reads back the peer
address of a real connection to a local server.

Two kinds of test:

* policy and resolver tests, which need no server, and pin the addresses the
  policy returns for a scripted DNS answer;
* transport tests, which run against the local test server and show that the
  connector used the pinned address (a pin to 127.0.0.2 cannot reach a server
  listening on 127.0.0.1) while the ``Host`` header still carries the name.
"""

from __future__ import annotations

import socket

import pytest

from app.core.config import Settings
from app.engine.exceptions import BlockedDestination, DNSFailure
from app.engine.network import NetworkPolicy
from app.engine.request_manager import AiohttpTransport, build_request_manager
from app.engine.resolver import PinnedDestinationMissing, PinnedResolver
from tests.engine_support import LocalServer, build_test_manager

PUBLIC_V4 = "93.184.216.34"
PUBLIC_V6 = "2606:2800:220:1:248:1893:25c8:1946"
PRIVATE_V4 = "10.0.0.5"
LOOPBACK_V6 = "::1"
PRIVATE_V6 = "fd00::5"


class ScriptedResolver:
    """A DNS answer that never changes, and a record of what was asked."""

    def __init__(self, answers: dict[str, tuple[str, ...]]) -> None:
        self.answers = answers
        self.calls: list[str] = []

    async def __call__(self, host: str, port: int) -> tuple[str, ...]:
        self.calls.append(host)
        if host not in self.answers:
            raise DNSFailure(f"no scripted answer for {host}")
        return self.answers[host]


class RebindingResolver:
    """A DNS answer that changes between lookups, which is the attack itself."""

    def __init__(self, *answers: tuple[str, ...]) -> None:
        self.answers = list(answers)
        self.calls = 0

    async def __call__(self, host: str, port: int) -> tuple[str, ...]:
        self.calls += 1
        if len(self.answers) > 1:
            return self.answers.pop(0)
        return self.answers[0]


# --------------------------------------------------------------------- policy
async def test_a_public_answer_followed_by_a_private_answer_is_blocked() -> None:
    resolver = RebindingResolver((PUBLIC_V4,), (PRIVATE_V4,))
    policy = NetworkPolicy(allowed_hosts={"example.com"}, resolver=resolver)

    first = await policy.pin_destination("https://example.com/profile")
    assert first.addresses == (PUBLIC_V4,)

    with pytest.raises(BlockedDestination):
        await policy.pin_destination("https://example.com/profile")
    assert resolver.calls == 2


async def test_mixed_public_and_private_answers_are_blocked() -> None:
    policy = NetworkPolicy(
        allowed_hosts={"example.com"},
        resolver=ScriptedResolver({"example.com": (PUBLIC_V4, PRIVATE_V4)}),
    )
    with pytest.raises(BlockedDestination):
        await policy.pin_destination("https://example.com/profile")


@pytest.mark.parametrize("address", [PUBLIC_V4, PUBLIC_V6])
async def test_public_ipv4_and_ipv6_destinations_are_accepted(address: str) -> None:
    policy = NetworkPolicy(
        allowed_hosts={"example.com"}, resolver=ScriptedResolver({"example.com": (address,)})
    )
    destination = await policy.pin_destination("https://example.com/profile")
    assert destination.addresses == (address,)


@pytest.mark.parametrize("address", [LOOPBACK_V6, PRIVATE_V6, "fe80::1", "169.254.169.254"])
async def test_private_ipv6_and_metadata_answers_are_blocked(address: str) -> None:
    policy = NetworkPolicy(
        allowed_hosts={"example.com"}, resolver=ScriptedResolver({"example.com": (address,)})
    )
    with pytest.raises(BlockedDestination):
        await policy.pin_destination("https://example.com/profile")


# -------------------------------------------------------------------- resolver
async def test_the_resolver_refuses_a_host_that_was_never_pinned() -> None:
    resolver = PinnedResolver()
    with pytest.raises(PinnedDestinationMissing):
        await resolver.resolve("example.com", 443)
    assert resolver.snapshot()["refusals"] == 1


async def test_the_resolver_answers_only_with_the_pinned_addresses() -> None:
    resolver = PinnedResolver()
    token = resolver.pin("example.com", (PUBLIC_V4, PUBLIC_V6))
    try:
        v4 = await resolver.resolve("example.com", 443, family=socket.AF_INET)
        v6 = await resolver.resolve("example.com", 443, family=socket.AF_INET6)
        everything = await resolver.resolve("example.com", 443, family=socket.AF_UNSPEC)
    finally:
        resolver.release(token)

    assert [entry["host"] for entry in v4] == [PUBLIC_V4]
    assert [entry["host"] for entry in v6] == [PUBLIC_V6]
    assert len(everything) == 2
    assert resolver.pinned_hosts == ()


async def test_a_release_removes_the_pin_so_a_later_request_is_refused() -> None:
    resolver = PinnedResolver()
    token = resolver.pin("example.com", (PUBLIC_V4,))
    resolver.release(token)
    with pytest.raises(PinnedDestinationMissing):
        await resolver.resolve("example.com", 443)


async def test_a_pin_for_another_family_is_refused_rather_than_silently_used() -> None:
    resolver = PinnedResolver()
    token = resolver.pin("example.com", (PUBLIC_V4,))
    try:
        with pytest.raises(PinnedDestinationMissing):
            await resolver.resolve("example.com", 443, family=socket.AF_INET6)
    finally:
        resolver.release(token)


# ------------------------------------------------------------------- transport
async def test_the_connector_uses_the_pinned_destination(settings: Settings) -> None:
    """A name pinned to 127.0.0.1 reaches the server; the Host header keeps the name."""
    async with LocalServer() as server:
        port = server.port
        resolver = ScriptedResolver({"localhost": ("127.0.0.1",)})
        manager = build_test_manager(
            settings=settings, hosts=("localhost",), max_attempts=0, resolver=resolver
        )
        try:
            result = await manager.fetch(f"http://localhost:{port}/ok")
            resolutions = manager.transport.resolver.snapshot()  # type: ignore[union-attr]
        finally:
            await manager.aclose()

    assert result.status == 200
    assert result.error is None
    # The request that arrived carried the name, not the address.
    assert server.hosts == ["localhost"]
    # And the connector asked the pinned resolver, not the system resolver.
    assert resolutions["resolutions"] >= 1


async def test_a_pin_that_disagrees_with_the_system_answer_is_the_one_used(
    settings: Settings,
) -> None:
    """Pinned to 127.0.0.2, nothing answers, even though localhost is 127.0.0.1."""
    async with LocalServer() as server:
        port = server.port
        resolver = ScriptedResolver({"localhost": ("127.0.0.2",)})
        manager = build_test_manager(
            settings=settings, hosts=("localhost",), max_attempts=0, resolver=resolver
        )
        try:
            result = await manager.fetch(f"http://localhost:{port}/ok")
        finally:
            await manager.aclose()

    assert result.status is None
    assert result.error_type == "TransportFailure"
    assert server.requests == []


async def test_a_redirect_to_a_privately_resolving_host_is_refused(settings: Settings) -> None:
    resolver = ScriptedResolver({"127.0.0.1": ("127.0.0.1",), "private.example": (PRIVATE_V4,)})
    async with LocalServer() as server:
        port = server.port
        manager = build_test_manager(
            settings=settings,
            hosts=("127.0.0.1", "private.example"),
            max_attempts=0,
            resolver=resolver,
        )
        try:
            followed = await manager.fetch(f"http://127.0.0.1:{port}/redirect-ok")
            blocked = await manager.fetch(f"http://127.0.0.1:{port}/redirect-private")
        finally:
            await manager.aclose()

    assert followed.status == 200
    assert blocked.status is None
    assert blocked.error_type == "blocked"


async def test_every_hop_of_a_redirect_chain_is_validated(settings: Settings) -> None:
    async with LocalServer() as server:
        port = server.port
        manager = build_test_manager(settings=settings, hosts=("127.0.0.1",), max_attempts=0)
        try:
            looped = await manager.fetch(f"http://127.0.0.1:{port}/redirect-loop")
        finally:
            await manager.aclose()

    assert looped.status is None
    assert looped.error_type == "refused"


async def test_the_peer_address_is_checked_against_the_pinned_set(settings: Settings) -> None:
    """A connection whose peer is not in the pinned set is refused, not used."""
    from app.engine.exceptions import BlockedDestination
    from app.engine.network import PinnedDestination

    manager = build_test_manager(settings=settings, hosts=("127.0.0.1",))
    transport = manager.transport
    try:
        assert isinstance(transport, AiohttpTransport)
        destination = PinnedDestination(
            url="http://example.com/",
            host="example.com",
            port=80,
            scheme="http",
            addresses=(PUBLIC_V4,),
        )

        class _Transport:
            def get_extra_info(self, name: str) -> tuple[str, int]:
                return (PRIVATE_V4, 443)

        class _Connection:
            transport = _Transport()

        class _Response:
            connection = _Connection()

        with pytest.raises(BlockedDestination):
            transport._verify_peer(_Response(), destination)
    finally:
        await manager.aclose()


async def test_the_production_transport_is_pinned_and_keeps_loopback_off(
    settings: Settings,
) -> None:
    manager = build_request_manager(settings=settings, registry_hosts=frozenset({"example.com"}))
    try:
        transport = manager.transport
        assert isinstance(transport, AiohttpTransport)
        assert isinstance(transport.resolver, PinnedResolver)
        assert manager.policy.allow_loopback is False
    finally:
        await manager.aclose()
