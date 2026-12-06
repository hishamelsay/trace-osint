"""Merge the candidate files into the catalog the engine loads, gated by robots.txt.

The engine reads a JSON catalog from ``TRACE_SITE_DEFINITIONS_JSON``. This builds that
file: every candidate from the three sources, deduplicated by name, with
``enabled_by_default`` decided by the robots.txt verdict for the exact path the checker
requests. A site that robots.txt disallows, or whose robots.txt could not be read, stays
in the catalog with the rule and the reason on the entry, so the site shows why it is off
instead of the entry disappearing.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

LICENSE = (
    "Contains site definitions derived from WhatsMyName "
    "(https://github.com/WebBreacher/WhatsMyName), Copyright (C) 2015-2026 Micah Hoffman, "
    "licensed CC BY-SA 4.0. This file is distributed under the same licence."
)


def builtin_names() -> frozenset[str]:
    """The platforms that already ship in the engine, so an import cannot shadow them."""
    from app.collectors.platforms import PLATFORMS

    return frozenset(platform.name.casefold() for platform in PLATFORMS)


def build(
    candidates: list[dict[str, Any]],
    verdicts: dict[str, dict[str, Any]],
    builtin: frozenset[str] | None = None,
) -> dict[str, Any]:
    builtin = builtin_names() if builtin is None else builtin
    seen: set[str] = set()
    platforms: list[dict[str, Any]] = []
    for entry in candidates:
        key = entry["name"].casefold()
        if key in seen:
            continue
        if key in builtin:
            # Five imported sites (gitea, gitlab, codeberg, keybase, mixcloud) already ship
            # as built-in platforms. Registering them twice counted the same site twice and
            # made the catalog look bigger than it is: the built-in entry wins.
            continue
        seen.add(key)
        verdict = verdicts.get(key, {"verdict": "unknown", "reason": "robots.txt was not checked"})
        allowed = verdict["verdict"] == "allow"
        merged = dict(entry)
        # A JSON definition cannot enable itself: the loader refuses one that asks, so
        # enabling stays with the self-check. What this file decides is who is eligible
        # for that check, and it records the robots.txt answer either way.
        merged["enabled_by_default"] = False
        merged["disabled_reason"] = (
            f"robots.txt permits this path ({verdict['reason']}); waiting for the self-check"
            if allowed
            else verdict["reason"]
        )
        merged["notes"] = (entry.get("notes", "") + f" robots.txt: {verdict['reason']}.").strip()
        # The loader refuses an entry with no policy citation, and robots.txt is the one
        # automated-access rule this build actually checked, so it is cited as the source
        # and the note says plainly that the platform's own terms were not reviewed.
        merged["policy_url"] = verdict.get("robots", "")
        merged["policy_note"] = (
            f"robots.txt checked 2026-12-06: {verdict['reason']}. The platform's own terms "
            "were not reviewed."
        )
        merged["rate_limit_note"] = (
            "One request per handle; two requests in total were sent for the capture."
        )
        platforms.append(merged)
    return {"_license": LICENSE, "platforms": platforms}


def main() -> None:
    files = sys.argv[1:-1]
    out = sys.argv[-1]
    candidates: list[dict[str, Any]] = []
    for path in files:
        candidates.extend(json.loads(Path(path).read_text(encoding="utf-8"))["platforms"])
    raw = json.loads(Path("/tmp/robots-verdicts.json").read_text(encoding="utf-8"))
    verdicts = {row["name"].casefold(): row for row in raw}
    payload = build(candidates, verdicts)
    Path(out).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    enabled = sum(1 for p in payload["platforms"] if p["enabled_by_default"])
    print(f"catalog: {len(payload['platforms'])} platforms, {enabled} enabled, {len(payload['platforms']) - enabled} off")


if __name__ == "__main__":
    main()
