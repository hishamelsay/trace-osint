"""The set of collectors this process will use.

The registry is built from the static catalog, so the platforms a check may
contact are reviewable in code. It never discovers platforms at runtime and it
never accepts a platform name from a request: an operator registers a source in
the database, and the registry decides whether a collector exists for it.
"""

from __future__ import annotations

from typing import Iterator, Mapping, Sequence

from app.collectors.base import UsernameCollector
from app.collectors.models import Platform
from app.collectors.platforms import PLATFORMS
from app.core.states import TargetKind


class CollectorRegistry:
    """Look up a collector by platform name."""

    def __init__(self, platforms: Sequence[Platform] = PLATFORMS) -> None:
        self._collectors: Mapping[str, UsernameCollector] = {
            platform.name.lower(): UsernameCollector(platform) for platform in platforms
        }

    @classmethod
    def default(cls) -> "CollectorRegistry":
        """The registry built from the shipped catalog."""
        return cls(PLATFORMS)

    def get(self, name: str) -> UsernameCollector | None:
        """Return the collector for a platform name, or None."""
        return self._collectors.get(name.strip().lower())

    def require(self, name: str) -> UsernameCollector:
        """Return the collector, raising KeyError when the platform is unknown."""
        collector = self.get(name)
        if collector is None:
            raise KeyError(name)
        return collector

    def supports_kind(self, name: str, kind: str) -> bool:
        """Whether the source can answer for a target of this kind.

        A platform declares the kinds it can check. A source with no collector
        keeps the engine's built-in capability, which is a username probe and
        nothing else, so an email address or a phone number is never handed to a
        source that would only record a transport status for it.
        """
        collector = self.get(name)
        if collector is None:
            return kind == TargetKind.USERNAME.value
        return collector.supports_kind(kind)

    def names(self) -> tuple[str, ...]:
        """Platform names the registry can serve."""
        return tuple(sorted(self._collectors))

    def platforms(self) -> tuple[Platform, ...]:
        """The catalog entries behind the registry."""
        return tuple(collector.platform for collector in self._collectors.values())

    def __len__(self) -> int:
        return len(self._collectors)

    def __iter__(self) -> Iterator[UsernameCollector]:
        return iter(self._collectors.values())

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name.strip().lower() in self._collectors
