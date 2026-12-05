"""URL and destination safety (SSRF defence).

These tests need no server: they exercise the policy that decides whether a
request may happen at all. The production factory builds the policy with
``allow_loopback=False``; the loopback tests below construct a policy with the
flag on, which only the injected test path does.
"""

from __future__ import annotations

import pytest

from app.engine.exceptions import BlockedDestination, DNSFailure, SourceNotApproved
from app.engine.network import NetworkPolicy


def policy(**overrides: object) -> NetworkPolicy:
    """A policy that approves example.com and nothing else."""
    return NetworkPolicy(allowed_hosts={"example.com"}, **overrides)  # type: ignore[arg-type]


def test_http_and_https_are_allowed() -> None:
    assert policy().check_url("https://example.com/profile").hostname == "example.com"
    assert policy().check_url("http://example.com/profile").hostname == "example.com"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/x", "gopher://example.com/1"])
def test_other_schemes_are_refused(url: str) -> None:
    with pytest.raises(BlockedDestination):
        policy().check_url(url)


def test_credentials_in_the_url_are_refused() -> None:
    with pytest.raises(BlockedDestination):
        policy().check_url("https://user:secret@example.com/x")


def test_an_unregistered_host_is_refused_before_any_socket_opens() -> None:
    with pytest.raises(SourceNotApproved):
        policy().check_url("https://not-registered.example/x")


def test_a_lookalike_domain_is_not_covered_by_an_approved_host() -> None:
    with pytest.raises(SourceNotApproved):
        policy().check_url("https://notexample.com/x")


def test_a_subdomain_of_an_approved_host_is_allowed() -> None:
    assert policy().check_url("https://api.example.com/x").hostname == "api.example.com"


def test_a_non_standard_port_is_refused() -> None:
    with pytest.raises(BlockedDestination):
        policy().check_url("https://example.com:8443/x")


async def test_loopback_is_refused_without_the_injected_flag() -> None:
    # A literal loopback address is refused as an address; a name that resolves
    # to loopback is refused when it is resolved, before the socket opens.
    async def resolver(host: str, port: int) -> tuple[str, ...]:
        return ("127.0.0.1",)

    guarded = NetworkPolicy(
        allowed_hosts={"localhost", "127.0.0.1", "::1"}, resolver=resolver
    )
    for url in ("http://localhost/x", "http://127.0.0.1/x"):
        with pytest.raises(BlockedDestination):
            await guarded.check_destination(url)
    with pytest.raises(BlockedDestination):
        NetworkPolicy(allowed_hosts={"::1"}).check_url("http://[::1]/x")


def test_metadata_hostnames_are_refused() -> None:
    with pytest.raises(BlockedDestination):
        NetworkPolicy(allowed_hosts={"metadata.google.internal"}).check_url(
            "http://metadata.google.internal/computeMetadata/v1/"
        )


@pytest.mark.parametrize(
    "address",
    [
        "169.254.169.254",  # AWS / Azure / GCP metadata
        "169.254.170.2",  # ECS task metadata
        "100.100.100.200",  # Alibaba metadata
        "10.0.0.5",
        "172.16.4.2",
        "192.168.1.10",
        "127.0.0.1",
        "0.0.0.0",
        "::1",
        "fd00::1",
        "fe80::1",
    ],
)
def test_private_loopback_and_metadata_addresses_are_refused(address: str) -> None:
    with pytest.raises(BlockedDestination):
        policy().check_address(address)


def test_a_public_address_is_accepted() -> None:
    policy().check_address("93.184.216.34")


def test_loopback_is_accepted_only_when_the_policy_allows_it() -> None:
    policy(allow_loopback=True).check_address("127.0.0.1")
    with pytest.raises(BlockedDestination):
        policy().check_address("127.0.0.1")


async def test_a_name_resolving_to_a_private_address_is_refused() -> None:
    async def resolver(host: str, port: int) -> tuple[str, ...]:
        return ("10.1.2.3",)

    with pytest.raises(BlockedDestination):
        await policy(resolver=resolver).check_destination("https://example.com/x")


async def test_one_bad_address_in_the_answer_blocks_the_request() -> None:
    async def resolver(host: str, port: int) -> tuple[str, ...]:
        return ("93.184.216.34", "10.0.0.9")

    with pytest.raises(BlockedDestination):
        await policy(resolver=resolver).check_destination("https://example.com/x")


async def test_a_name_that_resolves_nowhere_is_a_transport_failure() -> None:
    async def resolver(host: str, port: int) -> tuple[str, ...]:
        return ()

    with pytest.raises(DNSFailure):
        await policy(resolver=resolver).check_destination("https://example.com/x")


async def test_a_public_destination_is_accepted() -> None:
    async def resolver(host: str, port: int) -> tuple[str, ...]:
        return ("93.184.216.34",)

    assert await policy(resolver=resolver).check_destination("https://example.com/x") == (
        "93.184.216.34",
    )
