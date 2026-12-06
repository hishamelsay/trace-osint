"""Fold a verification run into the report the build ships, and its captures into the catalog.

A verification run answers for a slice of the catalog: on 2026-12-06 a second network
answered for the 135 platforms the first run could not settle. The report the pages read
has to carry the best answer for every platform, so this merges by platform name, with the
newer run winning where both have an answer, and recomputes the health block from the
merged rows instead of copying either run's summary.

The catalog half is the same idea for the two fields a capture proves: the absence status
list and the sentence quoting what the two probes answered. Only those two fields are
touched; every other field of a catalog entry is the review's, not this script's.

Usage: python scripts/merge_verification.py RESULTS CATALOG_UPDATES
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

REPORT = Path("docs/selfcheck-report.json")
CATALOG = Path("docs/catalog-all.json")
CAPTURE_FIELDS = ("absent_http_statuses", "status_discriminator_capture")


def merge_report(report: dict, results: dict) -> dict:
    """Every platform's best answer, with the health block recounted from the rows."""
    rows: dict[str, dict] = {}
    for entry in report.get("platforms", []):
        rows[str(entry["platform"]).strip().lower()] = entry
    for entry in results.get("platforms", []):
        rows[str(entry["platform"]).strip().lower()] = entry
    merged = sorted(rows.values(), key=lambda entry: str(entry["platform"]).lower())
    verdicts = Counter(str(entry.get("verdict", "")) for entry in merged)
    health = dict(report.get("health") or {})
    health.update(
        {
            "total": len(merged),
            "checked": len(merged),
            "verified": verdicts["verified"],
            "failed": verdicts["failed"],
            "blocked": verdicts["blocked"],
            "no_fixture": verdicts["no_fixture"],
            "platforms_checked": len(merged),
            "checked_at": (results.get("health") or {}).get("checked_at")
            or health.get("checked_at"),
        }
    )
    health.pop("platforms", None)
    return {"health": health, "platforms": merged}


def _key(name: str) -> str:
    """A platform name reduced to what identifies it across the two files.

    The catalog spells some platforms with the kind in brackets ("Libretooth.gr (Mastodon
    Instance)") while a verification run names the host alone, so the comparison ignores
    a trailing bracket and spacing. It never merges two different names: the parenthetical
    is the only thing dropped.
    """
    text = str(name).strip().lower()
    if text.endswith(")") and "(" in text:
        text = text[: text.rindex("(")].strip()
    return " ".join(text.split())


def merge_catalog(catalog: list[dict], updates: dict) -> tuple[list[dict], int, list[str]]:
    """Apply the two capture fields to the entries that own them."""
    entries = updates.get("platforms") or []
    wanted = {_key(entry.get("platform", "")): entry for entry in entries}
    changed = 0
    for entry in catalog:
        value = wanted.get(_key(entry.get("name", "")))
        if not value:
            continue
        for field in CAPTURE_FIELDS:
            if field in value:
                entry[field] = value[field]
        changed += 1
    names = {_key(entry.get("name", "")) for entry in catalog}
    unmatched = sorted(
        str(entry.get("platform")) for entry in entries if _key(entry.get("platform", "")) not in names
    )
    return catalog, changed, unmatched


def main() -> int:
    results_path, updates_path = sys.argv[1], sys.argv[2]
    results = json.loads(Path(results_path).read_text(encoding="utf-8"))
    updates = json.loads(Path(updates_path).read_text(encoding="utf-8"))

    report = json.loads(REPORT.read_text(encoding="utf-8"))
    merged = merge_report(report, results)
    REPORT.write_text(json.dumps(merged, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    catalog_payload = json.loads(CATALOG.read_text(encoding="utf-8"))
    entries = catalog_payload["platforms"] if isinstance(catalog_payload, dict) else catalog_payload
    entries, changed, unmatched = merge_catalog(entries, updates)
    CATALOG.write_text(json.dumps(catalog_payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    verdicts = Counter(entry["verdict"] for entry in merged["platforms"])
    print(
        json.dumps(
            {
                "rows": len(merged["platforms"]),
                "verdicts": dict(verdicts),
                "catalog_entries_updated": changed,
                "updates_without_a_catalog_entry": unmatched,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
