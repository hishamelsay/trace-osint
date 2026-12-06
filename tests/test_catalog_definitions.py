"""The catalog conversion files are data, so a test is what keeps them honest.

Each entry came from a measured row in phase3-evidence/platform-catalog-2026-12-06.json
whose terms page was opened and whose capture proves a 200/404 pair. Nothing here is
loaded in the deployed service: the loader reads a path only when
TRACE_SITE_DEFINITIONS_JSON names it, and the deployed service does not set it.

This test reads every batch file, so a new batch cannot arrive unchecked.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from app.collectors import site_definitions
from app.collectors.platforms import PLATFORMS

DATA = Path(__file__).resolve().parents[1] / "app" / "data"
BATCHES = sorted(DATA.glob("site-definitions-catalog-batch*.json"))


def _site(url: str) -> str:
    host = urlsplit(url).netloc.casefold().split(":")[0]
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def test_there_is_at_least_one_batch_and_every_entry_parses() -> None:
    assert BATCHES, "no conversion batch is committed"

    for path in BATCHES:
        loaded = site_definitions.load(str(path))
        data = json.loads(path.read_text(encoding="utf-8"))
        assert len(loaded) == len(data["platforms"]), path.name
        assert data["reviewed"] is False, path.name


def test_every_entry_stays_off_and_records_why() -> None:
    for path in BATCHES:
        for platform in site_definitions.load(str(path)):
            assert platform.enabled_by_default is False, platform.name
            assert platform.disabled_reason, platform.name
            assert platform.policy_url.startswith("https://"), platform.name
            assert platform.detection == "html_status", platform.name


def test_every_entry_carries_the_capture_its_shape_needs() -> None:
    for path in BATCHES:
        for platform in site_definitions.load(str(path)):
            capture = platform.status_discriminator_capture
            assert capture, f"{platform.name} has no capture, so a bare status is not evidence"
            assert "200" in capture and "404" in capture, platform.name
            assert 404 in platform.absent_http_statuses, platform.name


def test_no_entry_shadows_a_reviewed_platform() -> None:
    names = {platform.name for platform in PLATFORMS}
    sites = {_site(platform.base_url) for platform in PLATFORMS if platform.base_url}

    for path in BATCHES:
        for platform in site_definitions.load(str(path)):
            assert platform.name not in names, platform.name
            assert _site(platform.base_url) not in sites, platform.name


def test_no_site_and_no_name_is_converted_twice_across_batches() -> None:
    names: set[str] = set()
    sites: set[str] = set()

    for path in BATCHES:
        for platform in site_definitions.load(str(path)):
            assert platform.name not in names, f"{platform.name} is converted twice"
            assert _site(platform.base_url) not in sites, (
                f"{platform.name} repeats a site another batch already converts"
            )
            names.add(platform.name)
            sites.add(_site(platform.base_url))


def test_the_census_does_not_move() -> None:
    before = len(PLATFORMS)
    for path in BATCHES:
        site_definitions.load(str(path))
    assert len(PLATFORMS) == before
