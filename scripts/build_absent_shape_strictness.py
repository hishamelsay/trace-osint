"""How strict the absent-shape rule is now, measured per platform (Phase 3.2.3).

Phase 3.2.1 asked a 404 for a content type, a key and a wording. The review
found that all three checks were textual: a substring content type, a key that
only had to be present, and a wording searched over the whole body. Phase 3.2.3
makes the rule structural - an exact media type, the exact set of leaf paths,
and a fullmatch on each declared value - and this script measures the result
instead of asserting it.

For every catalog platform it runs five responses through the real interpreter:

* the recorded absent body, exactly as captured (must stay a verified absence);
* the recorded body with one extra key (a different shape: must be UNKNOWN);
* the recorded body with the platform's own wording buried in a longer string
  (must be UNKNOWN, because the pattern is fullmatched, not searched);
* an HTML block page served with the platform's JSON media type (must be UNKNOWN:
  there is no text fallback);
* the recorded body served as ``text/html; application/json`` (must be UNKNOWN:
  the media type is parsed, not substring-matched).

The script exits non-zero if any row disagrees with the rule, so the evidence
file cannot claim a strictness the code does not have.

Writes ``phase3-evidence/phase323/absent-shape-strictness.json`` and ``.md``.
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
from tests.capture_fixtures import has, observed, observed_body  # noqa: E402
from tests.collectors_shared import response  # noqa: E402

OUT_DIR = ROOT / "phase3-evidence" / "phase323"

BLOCK_PAGE = b"<html><body><h1>404 not found - blocked by proxy</h1></body></html>"


def media_type_of(name: str) -> str:
    headers = observed(name, "absent").headers
    for key, value in headers.items():
        if str(key).casefold() == "content-type":
            return str(value).split(";", 1)[0].strip().casefold()
    return ""


def with_extra_key(payload: dict) -> dict:
    payload = dict(payload)
    payload["detail"] = "backend not found"
    return payload


def with_wording_buried(payload: dict, first_path: str) -> dict:
    parts = first_path.split(".")
    node = payload
    for part in parts[:-1]:
        node = node[part]
    value = node[parts[-1]]
    node[parts[-1]] = f"{value} - blocked by proxy"
    return payload


def measure(platform, result) -> dict:
    detection = interpret(platform, "alice", result)
    return {
        "state": detection.state.value,
        "verification": detection.verification.value,
        "confidence": detection.confidence,
        "error_class": detection.detail.get("error_class"),
        "absence": detection.detail.get("absence"),
    }


def main() -> int:
    rows = []
    failures = []
    for platform in PLATFORMS:
        if not has(platform.name, "absent"):
            rows.append({"platform": platform.name, "skipped": "no recorded absent probe"})
            continue
        if not platform.absent_content_types or not platform.absent_body_fields:
            rows.append(
                {
                    "platform": platform.name,
                    "skipped": "no declared 404 absence shape, so every 404 stays UNKNOWN",
                }
            )
            continue
        recorded = observed(platform.name, "absent")
        payload = json.loads(observed_body(platform.name, "absent") or "{}")
        declared_paths = [path for path, _ in platform.absent_body_fields]
        media_type = media_type_of(platform.name)

        cases = {"recorded_absent_body": recorded}
        if declared_paths:
            cases["extra_key"] = response(
                status=404,
                body=json.dumps(with_extra_key(dict(payload))).encode("utf-8"),
                headers={"content-type": media_type},
            )
            cases["wording_buried_in_a_longer_string"] = response(
                status=404,
                body=json.dumps(
                    with_wording_buried(json.loads(json.dumps(payload)), declared_paths[0])
                ).encode("utf-8"),
                headers={"content-type": media_type},
            )
        cases["html_body_with_a_json_media_type"] = response(
            status=404, body=BLOCK_PAGE, headers={"content-type": media_type}
        )
        cases["mixed_content_type"] = response(
            status=404,
            body=json.dumps(payload).encode("utf-8"),
            headers={"content-type": "text/html; application/json"},
        )

        results = {label: measure(platform, result) for label, result in cases.items()}

        expected = {
            "recorded_absent_body": "NOT_FOUND" if platform.absent_body_fields else "UNKNOWN",
            "extra_key": "UNKNOWN",
            "wording_buried_in_a_longer_string": "UNKNOWN",
            "html_body_with_a_json_media_type": "UNKNOWN",
            "mixed_content_type": "UNKNOWN",
        }
        for label, want in expected.items():
            if label not in results:
                continue
            got = results[label]["state"]
            if got != want:
                failures.append(f"{platform.name}:{label}: expected {want}, got {got}")

        rows.append(
            {
                "platform": platform.name,
                "enabled_by_default": platform.enabled_by_default,
                "declared_media_types": list(platform.absent_content_types),
                "declared_leaf_paths": declared_paths,
                "results": results,
            }
        )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "absent-shape-strictness.json").write_text(
        json.dumps({"rows": rows, "failures": failures}, indent=2) + "\n", encoding="utf-8"
    )

    documented = [row for row in rows if "results" in row]
    lines = [
        "# How strict the 404 rule is now (Phase 3.2.3)",
        "",
        "Five responses per catalog platform, run through the real interpreter. Generated by",
        "`scripts/build_absent_shape_strictness.py`; the script exits non-zero if any cell",
        "disagrees with the rule, so this table is a measurement rather than a claim.",
        "",
        "| Platform | Declared media type | Recorded absent body | One extra key | Wording inside a longer string | HTML body with a JSON media type | `text/html; application/json` |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in documented:
        results = row["results"]
        cells = [
            f"`{results['recorded_absent_body']['state']}`",
            f"`{results['extra_key']['state']}`" if "extra_key" in results else "n/a",
            f"`{results['wording_buried_in_a_longer_string']['state']}`"
            if "wording_buried_in_a_longer_string" in results
            else "n/a",
            f"`{results['html_body_with_a_json_media_type']['state']}`",
            f"`{results['mixed_content_type']['state']}`",
        ]
        lines.append(
            f"| {row['platform']} | {', '.join(f'`{m}`' for m in row['declared_media_types']) or 'none declared'} | "
            + " | ".join(cells)
            + " |"
        )
    lines += [
        "",
        "Reading the table: only the platform's own captured absent body is a verified absence.",
        "Every other column is `UNKNOWN` with `absent_shape_unverified`, which is the safe",
        "direction: a platform that rewords its absence stops producing negative findings until",
        "someone looks.",
        "",
    ]
    if failures:
        lines += ["**Rows that disagreed with the rule:**", ""] + [f"* {item}" for item in failures]
    (OUT_DIR / "ABSENT_SHAPE_STRICTNESS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps({"platforms": len(documented), "failures": failures}, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
