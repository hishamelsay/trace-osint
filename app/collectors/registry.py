"""The set of collectors this process will use.

The registry is built from the static catalog, so the platforms a check may
contact are reviewable in code. It never discovers platforms at runtime and it
never accepts a platform name from a request: an operator registers a source in
the database, and the registry decides whether a collector exists for it.
"""

from __future__ import annotations

from typing import Iterator, Mapping, Sequence

from app.collectors.base import UsernameCollector
from app.collectors.identifiers import (
    Credentials,
    GravatarCollector,
    HaveIBeenPwnedCollector,
    IdentifierCollector,
    TwilioLookupCollector,
)
from app.collectors.models import Platform
from app.collectors.identifier_platforms import IDENTIFIER_PLATFORMS
from app.collectors.platforms import PLATFORMS

#: Every platform this build knows: the username catalog plus the identifier sources.

# Site definitions may also come from a JSON file, named by TRACE_SITE_DEFINITIONS_JSON.
# Unset - the deployed state - adds nothing. The import and the read are both inside the
# guard: an optional source that fails to load is a source that contributes no platforms,
# never a catalog that fails to import.
try:
    from app.collectors.site_definitions import load as _load_site_definitions

    _JSON_PLATFORMS = _load_site_definitions()
except Exception:  # noqa: BLE001 - an optional source never breaks the catalog
    _JSON_PLATFORMS = ()

#: The imported definitions that are not already in this build. An imported entry with
#: the same name as a reviewed platform would otherwise sit beside it, and the registry
#: resolves a name to one platform: a run could then be judged by the imported copy,
#: which carries no capture, while the reviewed one with its capture sat unused. The
#: reviewed platform wins, and a repeated name inside the file keeps its first entry.
def _unique(platforms: tuple[Platform, ...], taken: set[str]) -> tuple[Platform, ...]:
    kept: list[Platform] = []
    for platform in platforms:
        key = platform.name.strip().lower()
        if key in taken:
            continue
        taken.add(key)
        kept.append(platform)
    return tuple(kept)


BUILT_IN: tuple[Platform, ...] = PLATFORMS + IDENTIFIER_PLATFORMS
ALL_PLATFORMS: tuple[Platform, ...] = BUILT_IN + _unique(
    _JSON_PLATFORMS, {platform.name.strip().lower() for platform in BUILT_IN}
)

#: How each platform is written for a reader, keyed by the id a run records.
#: ``github`` is the key; "GitHub" is the label. Built from the catalog, so a label
#: lives beside the platform it names and a run that stored only the id still prints
#: the right name - the reports of runs made before the label existed included.
LABELS: dict[str, str] = {platform.name.strip().lower(): platform.label for platform in ALL_PLATFORMS}


def platform_label(name: object) -> str:
    """The platform's name as a reader sees it, or the id when nothing better is known."""
    key = str(name or "").strip()
    return LABELS.get(key.lower(), key)
from app.core.states import TargetKind


#: Platforms whose rules differ from a username probe, and the collector that owns them.
_SPECIAL_COLLECTORS = {
    "gravatar": GravatarCollector,
    "haveibeenpwned": HaveIBeenPwnedCollector,
    "twilio_lookup": TwilioLookupCollector,
}


class CollectorRegistry:
    """Look up a collector by platform name."""

    def __init__(
        self,
        platforms: Sequence[Platform] = ALL_PLATFORMS,
        credentials: Credentials | None = None,
    ) -> None:
        self._collectors: Mapping[str, UsernameCollector] = {}
        for platform in platforms:
            special = _SPECIAL_COLLECTORS.get(platform.name.lower())
            if special is None:
                self._collectors[platform.name.lower()] = UsernameCollector(platform)
            else:
                self._collectors[platform.name.lower()] = special(platform, credentials)

    @classmethod
    def default(cls) -> "CollectorRegistry":
        """The registry built from the username catalog.

        The identifier sources are not part of it: they ship disabled and answer for
        kinds this registry's callers do not plan for. ``with_identifiers`` adds them,
        which is what the catalog endpoint uses.
        """
        return cls(PLATFORMS)

    @classmethod
    def with_identifiers(cls, credentials: Credentials | None = None) -> "CollectorRegistry":
        """Every platform, including the email and phone sources."""
        return cls(ALL_PLATFORMS, credentials)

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

    def catalog_status(self) -> list[dict[str, str]]:
        """Every catalog platform with the status this build reports for it.

        A platform that ships disabled is listed with its reason, so "we decided not
        to run this" and "this does not exist" never look the same to a reader.
        """
        rows: list[dict[str, str]] = []
        for collector in self._collectors.values():
            platform = collector.platform
            if isinstance(collector, IdentifierCollector):
                rows.append(collector.public_status())
            else:
                rows.append(
                    {
                        "name": platform.name,
                        "kinds": ", ".join(platform.target_kinds),
                        "status": "enabled" if platform.enabled_by_default else "disabled",
                        "reason": platform.disabled_reason,
                    }
                )
        return rows

    def platforms(self) -> tuple[Platform, ...]:
        """The catalog entries behind the registry."""
        return tuple(collector.platform for collector in self._collectors.values())

    def __len__(self) -> int:
        return len(self._collectors)

    def __iter__(self) -> Iterator[UsernameCollector]:
        return iter(self._collectors.values())

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name.strip().lower() in self._collectors


def platform_in_catalog(name: str) -> Platform | None:
    """The platform a source row names, built-in or imported.

    The engine reads the API template from here. Looking a name up only among the
    built-ins sent every imported source to its base URL with ``?q=<handle>``, which no
    platform answers with an account record.
    """
    key = name.strip().lower()
    for platform in ALL_PLATFORMS:
        if platform.name.strip().lower() == key:
            return platform
    return None
