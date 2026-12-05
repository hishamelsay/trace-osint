"""URL and destination safety for outbound requests.

Three separate questions are answered here, because they fail in different
ways:

1. *Is this URL one the engine may ever request?* Only ``http`` and ``https``,
   no credentials embedded in the URL, a host in the approved source registry,
   and a standard port. A caller cannot pass an arbitrary URL through: a host
   the operator never registered is refused before any socket is opened.
2. *Where does that host actually point?* Every address the name resolves to is
   checked against loopback, private, link-local, multicast and reserved
   ranges, plus the cloud metadata endpoints. One bad address in the answer
   blocks the request, so a name that resolves to both a public and a private
   address is refused.
3. *Is the redirect destination safe?* Each hop is re-checked with the same
   rules before it is followed, which is what stops a public URL from
   redirecting the engine into the local network.

Loopback is refused unless the policy was built with ``allow_loopback=True``.
Production code never sets it: only the test transport helper does, so a test
can point the engine at a local server. The flag lives on the policy object,
which is injected, so nothing in the request path can switch it on.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from typing import Awaitable, Callable, Collection, Iterable
from urllib.parse import SplitResult, urlsplit

from app.engine.exceptions import BlockedDestination, DNSFailure, SourceNotApproved

#: Address ranges no outbound request may reach.
BLOCKED_NETWORKS: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
    ipaddress.ip_network("2001:db8::/32"),
)

#: Cloud metadata services, which are never a legitimate source.
METADATA_ADDRESSES = frozenset(
    {
        ipaddress.ip_address("169.254.169.254"),  # AWS, Azure, GCP, OpenStack
        ipaddress.ip_address("169.254.170.2"),  # ECS task metadata
        ipaddress.ip_address("100.100.100.200"),  # Alibaba Cloud
        ipaddress.ip_address("fd00:ec2::254"),  # AWS IPv6 metadata
    }
)

LOOPBACK_HOSTNAMES = frozenset({"localhost", "localhost.localdomain", "ip6-localhost"})

METADATA_HOSTNAMES = frozenset(
    {
        "metadata",
        "metadata.google.internal",
        "metadata.goog",
        "instance-data",
        "instance-data.ec2.internal",
    }
)

Resolver = Callable[[str, int], Awaitable[Iterable[str]]]


@dataclass(frozen=True, slots=True)
class PinnedDestination:
    """One URL and the addresses its host is allowed to be connected to.

    The addresses are the ones the policy resolved and checked. The transport
    pins exactly this set on the resolver before the request, so the socket is
    opened to a validated address rather than to whatever the name answers with
    at connection time.
    """

    url: str
    host: str
    port: int
    scheme: str
    addresses: tuple[str, ...]


def is_ip_literal(host: str) -> bool:
    """Whether the host is already an IP address."""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


async def default_resolver(host: str, port: int) -> tuple[str, ...]:
    """Resolve a host name to every address it answers with."""
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError) as exc:
        raise DNSFailure(f"cannot resolve {host}: {exc}") from exc
    return tuple(sorted({info[4][0] for info in infos}))


class NetworkPolicy:
    """The rules an outbound URL and its destination must satisfy."""

    def __init__(
        self,
        *,
        allowed_hosts: Collection[str],
        allow_loopback: bool = False,
        allowed_ports: Collection[int] = (80, 443),
        max_redirects: int = 3,
        resolver: Resolver | None = None,
    ) -> None:
        self._allowed = frozenset(host.lower().rstrip(".") for host in allowed_hosts)
        self._allow_loopback = allow_loopback
        self._allowed_ports = frozenset(int(port) for port in allowed_ports)
        self._max_redirects = max_redirects
        self._resolver: Resolver = resolver or default_resolver

    @property
    def allowed_hosts(self) -> frozenset[str]:
        """Hosts an operator registered as sources."""
        return self._allowed

    @property
    def allow_loopback(self) -> bool:
        """Whether loopback destinations are permitted (tests only)."""
        return self._allow_loopback

    @property
    def max_redirects(self) -> int:
        """How many redirect hops may be followed."""
        return self._max_redirects

    def check_url(self, url: str) -> SplitResult:
        """Validate a URL's shape and host. Raises on the first violation."""
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"}:
            raise BlockedDestination(f"scheme {parts.scheme!r} is not allowed")
        if parts.username or parts.password:
            raise BlockedDestination("credentials in the URL are not allowed")
        host = (parts.hostname or "").lower().rstrip(".")
        if not host:
            raise BlockedDestination("the URL has no host")
        if host in METADATA_HOSTNAMES:
            raise BlockedDestination(f"{host} is a cloud metadata endpoint")
        if is_ip_literal(host):
            # A literal address is judged as an address first, so a metadata or
            # private destination is refused for the right reason even when its
            # host is not registered.
            self.check_address(host)
        if not self._host_allowed(host):
            raise SourceNotApproved(f"{host} is not an approved source host")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        if port not in self._allowed_ports:
            loopback = self._is_loopback_literal(host) or host in LOOPBACK_HOSTNAMES
            if not (self._allow_loopback and loopback):
                raise BlockedDestination(f"port {port} is not allowed")
        return parts

    def _host_allowed(self, host: str) -> bool:
        if host in self._allowed:
            return True
        return any(host.endswith(f".{approved}") for approved in self._allowed)

    @staticmethod
    def _is_loopback_literal(host: str) -> bool:
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False

    def check_address(self, address: str) -> None:
        """Refuse one resolved address when it is not a public destination."""
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise BlockedDestination(f"{address!r} is not a valid address") from exc
        if ip in METADATA_ADDRESSES:
            raise BlockedDestination(f"{address} is a cloud metadata endpoint")
        if self._allow_loopback and ip.is_loopback:
            return
        for network in BLOCKED_NETWORKS:
            if ip.version == network.version and ip in network:
                raise BlockedDestination(f"{address} is in the blocked range {network}")
        if ip.is_private or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise BlockedDestination(f"{address} is not a public destination")

    async def check_destination(self, url: str) -> tuple[str, ...]:
        """Validate the URL and every address its host resolves to."""
        destination = await self.pin_destination(url)
        return destination.addresses

    async def pin_destination(self, url: str) -> PinnedDestination:
        """Validate a URL and return the exact addresses it may connect to.

        Every address in the answer is checked, so one private address among
        public ones blocks the whole request. The returned set is what the
        transport pins, which is what makes the check apply to the connection
        itself rather than only to the lookup.
        """
        parts = self.check_url(url)
        host = (parts.hostname or "").lower().rstrip(".")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        if is_ip_literal(host):
            addresses: tuple[str, ...] = (host,)
        else:
            addresses = tuple(await self._resolver(host, port))
        if not addresses:
            raise DNSFailure(f"{host} resolved to no address")
        for address in addresses:
            self.check_address(address)
        return PinnedDestination(
            url=url, host=host, port=port, scheme=parts.scheme, addresses=tuple(addresses)
        )
