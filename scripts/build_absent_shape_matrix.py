"""What a 404 now produces, per platform, computed from the catalog and the capture.

Phase 3.2.1 changed what a 404 means: it is a negative finding only when the
response is the platform's own absent-account shape. This script writes the
before/after picture a reviewer needs - for every enabled catalog platform, what
the recorded absent response produces and what a foreign 404 produces - so the
report does not have to be trusted on its own arithmetic.

Writes ``phase3-evidence/phase321/absent-shape-matrix.json`` and ``.md``.
"""

from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from app.collectors import PLATFORMS  # noqa: E402
from app.collectors.detection import interpret  # noqa: E402
from app.collectors.registry import CollectorRegistry  # noqa: E402
from tests.capture_fixtures import has, observed  # noqa: E402
from tests.collectors_shared import response  # noqa: E402

OUT_DIR = ROOT / "phase3-evidence" / "phase321"

#: A 404 that is not the platform's shape: an nginx-style proxy page.
FOREIGN_404 = response(
    status=404,
    body=b"<html><body><h1>404 Not Found</h1><p>nginx upstream gone</p></body></html>",
    headers={"content-type": "text/html; charset=utf-8"},
)


def main() -> int:
    rows = []
    for platform in PLATFORMS:
        collector = CollectorRegistry.default().get(platform.name)
        if collector is None:
            continue
        absent = None
        if has(platform.name, "absent"):
            detection = interpret(platform, "alice", observed(platform.name, "absent"))
            absent = {
                "state": detection.state.value,
                "verification": detection.verification.value,
                "confidence": detection.confidence,
                "absence": detection.detail.get("absence"),
                "error_class": detection.detail.get("error_class"),
            }
        foreign = interpret(platform, "alice", FOREIGN_404)
        rows.append(
            {
                "platform": platform.name,
                "enabled_by_default": platform.enabled_by_default,
                "documented_404_shape": bool(platform.absent_content_types),
                "observed_absent": absent,
                "foreign_404": {
                    "state": foreign.state.value,
                    "verification": foreign.verification.value,
                    "confidence": foreign.confidence,
                    "error_class": foreign.detail.get("error_class"),
                },
            }
        )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "absent-shape-matrix.json").write_text(json.dumps(rows, indent=2) + "\n")

    lines = [
        "# A 404 after Phase 3.2.1: what each platform produces",
        "",
        "Two columns per platform: the response the capture recorded for an absent handle, and a "
        "404 that is not the platform's shape (an nginx-style proxy page). Before Phase 3.2.1 "
        "both columns were `NOT_FOUND`, verified, confidence 0.9.",
        "",
        "| Platform | Enabled | Documented 404 shape | Recorded absent response | Foreign 404 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        absent = row["observed_absent"]
        absent_text = (
            "no recorded probe"
            if absent is None
            else f"`{absent['state']}` {absent['verification']} "
            f"{'' if absent['confidence'] is None else absent['confidence']}"
        )
        foreign = row["foreign_404"]
        foreign_text = (
            f"`{foreign['state']}` {foreign['verification']} "
            f"{'' if foreign['confidence'] is None else foreign['confidence']} "
            f"({foreign['error_class']})"
        )
        lines.append(
            f"| {row['platform']} | {'yes' if row['enabled_by_default'] else 'no'} | "
            f"{'yes' if row['documented_404_shape'] else 'no'} | {absent_text} | {foreign_text} |"
        )
    lines += [
        "",
        "Reading the table:",
        "",
        "* a platform with a documented 404 shape still records a verified negative finding for its "
        "own absent response, at the same 0.9 evidence score;",
        "* the foreign 404 is `UNKNOWN` with `absent_shape_unverified` for every platform, where it "
        "used to be a verified `NOT_FOUND`;",
        "* a platform whose absence is not a 404 (gitlab, hackernews, keybase) is unaffected: its "
        "recorded absence is still a verified negative finding.",
        "",
    ]
    (OUT_DIR / "ABSENT_SHAPE_MATRIX.md").write_text("\n".join(lines) + "\n")
    print(json.dumps({"platforms": len(rows), "written": str(OUT_DIR)}, indent=2))
    for row in rows:
        print(
            row["platform"],
            "| absent:",
            row["observed_absent"] and row["observed_absent"]["state"],
            "| foreign:",
            row["foreign_404"]["state"],
            row["foreign_404"]["error_class"],
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
