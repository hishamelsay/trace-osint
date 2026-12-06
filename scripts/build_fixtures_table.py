"""Build the per-platform fixture table from the recorded captures.

A fixture is two reference handles per platform - one known to exist, one known
not to - with the date the pair was last confirmed. The self-check re-asks both
live and fails a platform whose answers no longer classify the way the capture did.

The table is generated from ``phase3-evidence/platform-probes*.json`` and
``phase3-evidence/platform-candidates*.json`` rather than typed by hand, so it
cannot drift from the captures: every handle in it was really probed, and the
confirmation date is the capture's own timestamp. Run this after a new capture and
paste its output into ``app/collectors/fixtures.py``.

    .venv/bin/python scripts/build_fixtures_table.py
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "phase3-evidence"


def capture_files() -> list[Path]:
    """Every capture that holds existing/absent probes, oldest first."""
    files = sorted(EVIDENCE.glob("platform-probes*.json"))
    files += sorted(EVIDENCE.glob("platform-candidates*.json"))
    return files


def handle_from_url(url: str) -> str | None:
    """The handle a probe asked about, read out of its URL."""
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    for key in ("username", "url", "q", "user", "name"):
        values = query.get(key)
        if values:
            return unquote(values[0])
    segments = [segment for segment in parts.path.split("/") if segment]
    return unquote(segments[-1]) if segments else None


def newest_rows() -> dict[tuple[str, str], tuple[dict, str, str]]:
    """``(platform, kind) -> (row, captured_at, capture file)``, newest wins."""
    rows: dict[tuple[str, str], tuple[dict, str, str]] = {}
    for path in capture_files():
        data = json.loads(path.read_text())
        captured_at = data.get("captured_at") or ""
        absent_map = data.get("absent_handle") or {}
        existing_map = data.get("existing_handles") or {}
        for row in data.get("results", []):
            platform = row.get("platform")
            kind = row.get("kind")
            if not platform or kind not in {"existing", "absent"}:
                continue
            handle = row.get("handle")
            if not handle and isinstance(absent_map, dict) and kind == "absent":
                handle = absent_map.get(platform)
            if not handle and isinstance(existing_map, dict) and kind == "existing":
                candidates = existing_map.get(platform) or []
                handle = candidates[0] if candidates else None
            if not handle:
                handle = handle_from_url(row.get("url") or row.get("final_url") or "")
            if not handle:
                continue
            row = dict(row, handle=handle)
            rows[(platform, kind)] = (row, captured_at, path.name)
    return rows


def main() -> None:
    from app.collectors.platforms import PLATFORMS

    rows = newest_rows()
    # Only the catalog is covered: a candidate that was excluded has no rule to
    # check, and its verdict is already recorded in EXCLUDED_PLATFORMS.
    platforms = sorted(platform.name for platform in PLATFORMS if (platform.name, "existing") in rows)
    print("FIXTURES: tuple[PlatformFixture, ...] = (")
    for platform in platforms:
        existing = rows.get((platform, "existing"))
        absent = rows.get((platform, "absent"))
        if not existing or not absent:
            print(f"    # {platform}: no complete pair in the captures")
            continue
        confirmed = (existing[1] or absent[1])[:10]
        source = f"{existing[2]}, captured {confirmed}"
        print(
            "    PlatformFixture(\n"
            f'        platform="{platform}",\n'
            f'        exists="{existing[0]["handle"]}",\n'
            f'        absent="{absent[0]["handle"]}",\n'
            f'        confirmed_at="{confirmed}",\n'
            f'        source="{source}",\n'
            "    ),"
        )
    print(")")


if __name__ == "__main__":
    main()
