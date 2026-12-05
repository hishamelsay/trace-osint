"""Timeouts expressed as a deadline around an operation.

The aiohttp transport applies its own connect and total timeouts; this module
exists so that any awaitable the engine runs - a request, a body read, a
persistence step - can be bounded the same way and fail with one typed error
instead of a bare ``TimeoutError``.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import AsyncIterator

from app.engine.exceptions import TotalTimeout


@dataclass(frozen=True, slots=True)
class Timeouts:
    """Connect and total timeouts, in seconds."""

    connect_seconds: float
    total_seconds: float

    @classmethod
    def from_settings(cls, settings: object) -> "Timeouts":
        """Build from the application settings."""
        return cls(
            connect_seconds=float(getattr(settings, "connect_timeout_seconds")),
            total_seconds=float(getattr(settings, "request_timeout_seconds")),
        )


@asynccontextmanager
async def deadline(seconds: float, *, label: str) -> AsyncIterator[None]:
    """Bound the enclosed block, raising :class:`TotalTimeout` when it expires."""
    try:
        async with asyncio.timeout(seconds):
            yield
    except TimeoutError as exc:
        raise TotalTimeout(f"{label} exceeded {seconds:g}s") from exc
