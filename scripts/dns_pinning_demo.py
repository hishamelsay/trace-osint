"""Demonstrate the DNS pinning decisions, for the Phase 2.1 evidence.

This prints, for a scripted DNS answer, what the policy decides and what the
pinned resolver would do next. It is the same code path the engine uses; nothing
is stubbed except the DNS answers themselves, which is the only way to make a
rebinding sequence reproducible.

    ./.venv/bin/python scripts/dns_pinning_demo.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.engine.exceptions import BlockedDestination
from app.engine.network import NetworkPolicy
from app.engine.resolver import PinnedDestinationMissing, PinnedResolver

PUBLIC = "93.184.216.34"
PRIVATE = "10.0.0.5"


async def decision(label: str, answers: tuple[str, ...]) -> None:
    """Ask the policy about one DNS answer and print the verdict."""

    async def resolver(host: str, port: int) -> tuple[str, ...]:
        return answers

    policy = NetworkPolicy(allowed_hosts={"example.com"}, resolver=resolver)
    try:
        destination = await policy.pin_destination("https://example.com/profile")
    except BlockedDestination as exc:
        print(f"{label:<44} BLOCKED  {exc}")
    else:
        print(f"{label:<44} ALLOWED  pinned to {', '.join(destination.addresses)}")


async def main() -> None:
    print("DNS pinning - what the policy decides for each answer")
    print("=" * 70)
    await decision(f"public answer ({PUBLIC})", (PUBLIC,))
    await decision(f"private answer ({PRIVATE})", (PRIVATE,))
    await decision(f"mixed answer ({PUBLIC} + {PRIVATE})", (PUBLIC, PRIVATE))
    await decision("IPv6 loopback (::1)", ("::1",))
    await decision("IPv6 unique-local (fd00::5)", ("fd00::5",))
    await decision("cloud metadata (169.254.169.254)", ("169.254.169.254",))
    print()

    print("pinned resolver - a connection may only use a validated address")
    print("=" * 70)
    resolver = PinnedResolver()
    try:
        await resolver.resolve("example.com", 443)
    except PinnedDestinationMissing as exc:
        print(f"unpinned host{'':<30} REFUSED  {exc}")
    token = resolver.pin("example.com", (PUBLIC,))
    answers = await resolver.resolve("example.com", 443)
    print(f"after pinning{'':<29} RESOLVED {answers[0]['host']}")
    resolver.release(token)
    try:
        await resolver.resolve("example.com", 443)
    except PinnedDestinationMissing as exc:
        print(f"after the request ends{'':<21} REFUSED  {exc}")
    print()
    print(f"resolver counters: {resolver.snapshot()}")


if __name__ == "__main__":
    asyncio.run(main())
