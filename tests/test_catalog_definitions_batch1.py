"""Catalog conversion, batch 1: the file is data, so a test is what keeps it honest.

Each entry came from a measured row in phase3-evidence/platform-catalog-2026-12-06.json
whose terms page was opened and whose capture proves a 200/404 pair. Nothing here is
loaded in the deployed service: the loader reads a path only when TRACE_SITE_DEFINITIONS_JSON
names it, and the deployed service does not set that variable.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from app.collectors import site_definitions
from app.collectors.platforms import PLATFORMS

FILE = (
    Path(__file__).resolve().parents[1]
    / "app"
    / "data"
    / "site-definitions-catalog-batch1.json"
)


def _site(url: str) -> str:
    host = urlsplit(url).netloc.casefold().split(":")[0]
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def test_every_entry_parses_and_stays_off() -> None:
    loaded = site_definitions.load(str(FILE))

    assert loaded, "the batch file must yield platforms"
    for platform in loaded:
        assert platform.enabled_by_default is False, platform.name
        assert platform.disabled_reason, f"{platform.name} must say why it is off"
        assert platform.policy_url.startswith("https://"), platform.name
        assert platform.detection == "html_status", platform.name


def test_every_entry_carries_the_capture_its_shape_needs() -> None:
    for platform in site_definitions.load(str(FILE)):
        capture = platform.status_discriminator_capture
        assert capture, f"{platform.name} has no capture, so a bare status is not evidence"
        assert "200" in capture and "404" in capture, platform.name
        assert 404 in platform.absent_http_statuses, platform.name


def test_no_entry_shadows_a_reviewed_platform() -> None:
    names = {platform.name for platform in PLATFORMS}
    sites = {_site(platform.base_url) for platform in PLATFORMS if platform.base_url}

    for platform in site_definitions.load(str(FILE)):
        assert platform.name not in names, platform.name
        assert _site(platform.base_url) not in sites, platform.name


def test_the_census_does_not_move() -> None:
    before = len(PLATFORMS)
    site_definitions.load(str(FILE))
    assert len(PLATFORMS) == before


def test_the_file_records_that_no_reviewer_accepted_it() -> None:
    data = json.loads(FILE.read_text(encoding="utf-8"))
    assert data["reviewed"] is False
    assert len(data["platforms"]) == len(site_definitions.load(str(FILE)))
