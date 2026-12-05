"""A DNS resolver that only ever answers with addresses the policy approved.

The rebinding problem this module closes is a gap between two moments:

* the policy resolves a host name, checks every address it got back, and
  decides the name is safe;
* aiohttp then opens a socket and resolves the *same name again*, so the
  address that is actually connected to is not necessarily the address that
  was checked. A name that answers with a public address for the check and a
  private one for the connection defeats the whole policy.

:class:`PinnedResolver` removes the second resolution. The request path pins
the validated addresses for one host immediately before the request, and the
connector is built with this resolver, so the socket can only ever be opened to
an address that was in the approved answer. A host that was never pinned is
refused outright, which also means a connection that nobody validated cannot
be created at all.

The pin lives in a :class:`contextvars.ContextVar`, so two concurrent requests
for the same host cannot see each other's answer: each one pins inside its own
task context, and the value is reset when the request finishes.

The original host name is still the one in the URL, so the ``Host`` header and
TLS SNI and certificate verification are unchanged: only the address lookup is
replaced.
"""

from __future__ import annotations

import ipaddress
import socket
from contextvars import ContextVar, Token
from typing import Iterable, Mapping

from aiohttp.abc import AbstractResolver


class PinnedDestinationMissing(OSError):
    """Raised when a connection is attempted for a host that was never pinned.

    It is an ``OSError`` because that is what aiohttp's connector expects from
    a resolver, so the failure surfaces as a normal connection error instead of
    escaping as an unexpected exception type.
    """


class PinnedResolver(AbstractResolver):
    """Answer DNS from the addresses the security policy just validated."""

    def __init__(self) -> None:
        self._pin: ContextVar[Mapping[str, tuple[str, ...]] | None] = ContextVar(
            f"trace_pinned_destinations_{id(self)}", default=None
        )
        self._resolutions = 0
        self._refusals = 0

    # ------------------------------------------------------------------ pinning
    def pin(self, host: str, addresses: Iterable[str]) -> Token:
        """Pin one host to the addresses the policy approved for this request."""
        return self._pin.set({host.lower().rstrip("."): tuple(addresses)})

    def release(self, token: Token) -> None:
        """Undo a pin. Safe to call after the request, including on failure."""
        self._pin.reset(token)

    @property
    def pinned_hosts(self) -> tuple[str, ...]:
        """Hosts pinned in the current context, for tests and diagnostics."""
        return tuple(sorted((self._pin.get() or {}).keys()))

    # ------------------------------------------------------------------ resolver
    async def resolve(
        self, host: str, port: int = 0, family: int = socket.AF_INET
    ) -> list[dict[str, object]]:
        """Return the pinned addresses for ``host``, or refuse to resolve."""
        key = host.lower().rstrip(".")
        addresses = (self._pin.get() or {}).get(key)
        if not addresses:
            self._refusals += 1
            raise PinnedDestinationMissing(
                f"{host} has no validated address for this request; refusing to resolve it"
            )
        wanted = {socket.AF_INET: 4, socket.AF_INET6: 6}.get(family)
        resolved: list[dict[str, object]] = []
        for address in addresses:
            try:
                ip = ipaddress.ip_address(address)
            except ValueError:
                self._refusals += 1
                raise PinnedDestinationMissing(f"{address!r} is not a valid pinned address") from None
            if wanted is not None and ip.version != wanted:
                continue
            resolved.append(
                {
                    "hostname": host,
                    "host": str(ip),
                    "port": port,
                    "family": socket.AF_INET if ip.version == 4 else socket.AF_INET6,
                    "proto": 0,
                    "flags": 0,
                }
            )
        if not resolved:
            self._refusals += 1
            raise PinnedDestinationMissing(
                f"{host} has no pinned address for address family {family}"
            )
        self._resolutions += 1
        return resolved

    async def close(self) -> None:
        """Nothing to close: no cache, no socket, no background task."""
        return None

    def snapshot(self) -> dict[str, object]:
        """Counters for the report."""
        return {
            "resolutions": self._resolutions,
            "refusals": self._refusals,
            "pinned_hosts": len(self._pin.get() or {}),
        }
