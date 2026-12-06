"""Bounded, cancellable execution of many collector checks.

The engine has its own scheduler; this runner exists for the paths that are not
a stored investigation - a CLI check, a test, a future batch job - and it keeps
the same discipline: a fixed concurrency ceiling, one shared fetcher (so the
network policy still applies), and a detection for every platform even when the
fetch raised.
"""

from __future__ import annotations

import asyncio
from typing import Iterable, Mapping, Sequence

from app.collectors.base import Fetcher
from app.collectors.control import ControlProbe
from app.collectors.models import Detection
from app.collectors.registry import CollectorRegistry
from app.core.logging import get_logger
from app.core.states import FindingState, VerificationStatus

logger = get_logger(__name__)


class CollectorRunner:
    """Run collector checks with a concurrency ceiling."""

    def __init__(
        self,
        *,
        fetcher: Fetcher,
        registry: CollectorRegistry | None = None,
        max_concurrency: int = 5,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")
        self._fetcher = fetcher
        self._registry = registry or CollectorRegistry.default()
        self._semaphore = asyncio.Semaphore(max_concurrency)
        # One probe for the whole batch: a platform's control request is issued once
        # and every absence found in this batch is calibrated against that answer.
        self._probe = ControlProbe(fetcher)

    @property
    def registry(self) -> CollectorRegistry:
        """The registry this runner uses."""
        return self._registry

    async def check(self, platform: str, handle: str) -> Detection:
        """Check one handle on one platform."""
        collector = self._registry.get(platform)
        if collector is None:
            return Detection(
                state=FindingState.UNKNOWN,
                verification=VerificationStatus.INCONCLUSIVE,
                confidence=None,
                evidence=f"No collector is registered for '{platform}'; nothing was requested.",
            )
        async with self._semaphore:
            try:
                return await collector.check(
                    handle, fetcher=self._fetcher, label=platform, probe=self._probe
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - one platform must not stop the batch
                logger.warning(
                    "collector check raised",
                    extra={"platform": platform, "error": type(exc).__name__},
                )
                return Detection(
                    state=FindingState.ERROR,
                    verification=VerificationStatus.INCONCLUSIVE,
                    confidence=None,
                    evidence=(
                        f"The {platform} check failed before it could classify a response "
                        f"({type(exc).__name__}). No conclusion is recorded."
                    ),
                )

    async def check_all(
        self, handle: str, platforms: Iterable[str] | None = None
    ) -> Mapping[str, Detection]:
        """Check one handle on several platforms concurrently."""
        names: Sequence[str] = list(platforms) if platforms is not None else self._registry.names()
        results = await asyncio.gather(*(self.check(name, handle) for name in names))
        return dict(zip(names, results))
