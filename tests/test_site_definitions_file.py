"""The candidate definitions file is data, so a test is what keeps it honest.

Nothing loads that file in the deployed service: the loader only reads a path named by
``TRACE_SITE_DEFINITIONS_JSON``. That makes it easy for the file to rot - a duplicate of a
reviewed platform, an entry that quietly turns itself on, a policy field nobody checked.
These tests read the committed file through the real loader, so the file cannot drift away
from the catalog it is meant to extend.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from app.collectors import site_definitions
from app.collectors.identifier_platforms import IDENTIFIER_PLATFORMS
from app.collectors.platforms import PLATFORMS

CANDIDATES = (
    Path(__file__).resolve().parents[1] / "app" / "data" / "site-definitions-tracehound.json"
)


def _site(url: str) -> str:
    """The registrable part of a host, so api.example.com and www.example.com agree."""
    host = urlsplit(url).netloc.casefold().split(":")[0]
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _reviewed() -> tuple:
    return tuple(PLATFORMS) + tuple(IDENTIFIER_PLATFORMS)


def test_every_candidate_parses_and_stays_off() -> None:
    loaded = site_definitions.load(str(CANDIDATES))

    assert loaded, "the candidate file must yield at least one platform"
    for platform in loaded:
        assert platform.enabled_by_default is False, platform.name
        assert platform.disabled_reason, f"{platform.name} must say why it is off"
        assert platform.policy_url == "" or platform.policy_url.startswith("https://"), (
            f"{platform.name} carries a policy URL that is not https"
        )


def test_no_candidate_shadows_a_reviewed_platform() -> None:
    names = {platform.name for platform in _reviewed()}
    sites = {_site(platform.base_url) for platform in _reviewed() if platform.base_url}

    for platform in site_definitions.load(str(CANDIDATES)):
        assert platform.name not in names, (
            f"{platform.name} repeats a reviewed platform's name"
        )
        assert _site(platform.base_url) not in sites, (
            f"{platform.name} repeats a reviewed platform's site"
        )
