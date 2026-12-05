"""Diff the refreshed platform capture against the Phase 3.0 capture.

Phase 3.1 acceptance criterion 9 asks that the live capture be refreshed and
diffed. This script does the diff: it reads two capture files, derives the
signal each probe actually returned (record, absent, blocked, or unusable) and
compares it with what the collector documents for that platform.

Run:

    python3 phase3-evidence/build_capture_diff.py \
        phase3-evidence/platform-probes.json \
        phase3-evidence/platform-probes-2026-12-05T16-15-09Z.json

It writes ``phase3-evidence/CAPTURE_DIFF.md`` and
``phase3-evidence/capture-diff.json``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent

#: What the collector expects for each platform: an existing handle must produce
#: a record, a handle that cannot exist must produce the documented absence.
EXPECTED = {
    "github": {"existing": "record", "absent": "absent"},
    "gitlab": {"existing": "record", "absent": "absent"},
    "codeberg": {"existing": "record", "absent": "absent"},
    "hackernews": {"existing": "record", "absent": "absent"},
    "keybase": {"existing": "record", "absent": "absent"},
    "reddit": {"existing": "blocked", "absent": "blocked"},
}


def signal(probe: dict[str, Any]) -> str:
    """What one probe actually returned, in the collector's vocabulary."""
    status = probe.get("status")
    if status is None:
        return "no-answer"
    if status == 403:
        return "blocked"
    if status == 404:
        return "absent"
    if status != 200:
        return f"http-{status}"
    body = probe.get("body_snippet") or ""
    platform = probe["platform"]
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        # The stored snippet is truncated, so a large record never parses. Fall
        # back to what the first bytes say, which is enough to tell a record from
        # an absence without inventing anything.
        head = body.strip()
        if head in ("", "null"):
            return "absent"
        if platform == "keybase" and '"code":205' in head.replace(" ", ""):
            return "absent"
        if head.startswith("{"):
            return "record"
        if head.startswith("["):
            return "absent" if head.startswith("[]") else "record"
        return "unparsed"
    if platform == "gitlab":
        return "absent" if payload == [] else "record"
    if platform == "hackernews":
        return "absent" if payload is None else "record"
    if platform == "keybase":
        code = (payload.get("status") or {}).get("code")
        if code == 205:
            return "absent"
        them = payload.get("them")
        if them in (None, [], {}):
            return "absent"
        return "record"
    if isinstance(payload, dict):
        return "record"
    return "unparsed"


def key(probe: dict[str, Any]) -> tuple[str, str, str]:
    return (probe["platform"], probe["kind"], probe["url"])


def compare(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    old_by_key = {key(probe): probe for probe in old["results"]}
    new_by_key = {key(probe): probe for probe in new["results"]}
    rows: list[dict[str, Any]] = []
    for probe_key in sorted(set(old_by_key) | set(new_by_key)):
        before = old_by_key.get(probe_key)
        after = new_by_key.get(probe_key)
        before_signal = signal(before) if before else "missing"
        after_signal = signal(after) if after else "missing"
        platform, kind, _url = probe_key
        expected = EXPECTED.get(platform, {}).get(kind)
        rows.append(
            {
                "platform": platform,
                "kind": kind,
                "url": probe_key[2],
                "status_before": before.get("status") if before else None,
                "status_after": after.get("status") if after else None,
                "signal_before": before_signal,
                "signal_after": after_signal,
                "expected": expected,
                "counts": expected is not None,
                "drift": before_signal != after_signal
                or (before or {}).get("status") != (after or {}).get("status"),
                "matches_documented": expected is None or after_signal == expected,
            }
        )
    platforms: dict[str, dict[str, Any]] = {}
    for platform in sorted(EXPECTED):
        own = [row for row in rows if row["platform"] == platform and row["counts"]]
        platforms[platform] = {
            "operational": all(row["matches_documented"] for row in own),
            "drift": any(row["drift"] for row in own),
            "probes": len(own),
        }
    return {
        "captured_before": old.get("captured_at"),
        "captured_after": new.get("captured_at"),
        "probe_count_before": len(old["results"]),
        "probe_count_after": len(new["results"]),
        "drifted_probes": [row for row in rows if row["drift"]],
        "platforms": platforms,
        "rows": rows,
    }


def render(report: dict[str, Any]) -> str:
    lines = [
        "# Platform capture diff",
        "",
        f"Before: `{report['captured_before']}` ({report['probe_count_before']} probes)  ",
        f"After: `{report['captured_after']}` ({report['probe_count_after']} probes)",
        "",
        "Generated by `phase3-evidence/build_capture_diff.py` from the two capture files.",
        "The signal is what the probe actually returned, in the collector's vocabulary;",
        "`expected` is what the catalog documents for that platform.",
        "",
        "## Per platform",
        "",
        "| Platform | Probes | Signal matches the catalog | Drift since the first capture |",
        "| --- | --- | --- | --- |",
    ]
    for platform, facts in report["platforms"].items():
        matches = "yes" if facts["operational"] else "**no**"
        drift = "yes" if facts["drift"] else "no"
        lines.append(f"| {platform} | {facts['probes']} | {matches} | {drift} |")
    lines += [
        "",
        "## Every probe",
        "",
        "| Platform | Kind | Status before | Status after | Signal before | Signal after | Expected | Verdict |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in report["rows"]:
        if not row["counts"]:
            verdict = "not an existence probe"
        else:
            verdict = "matches" if row["matches_documented"] else "**differs**"
        if row["drift"] and row["counts"]:
            verdict += " (drift)"
        lines.append(
            f"| {row['platform']} | {row['kind']} | {row['status_before']} | "
            f"{row['status_after']} | {row['signal_before']} | {row['signal_after']} | "
            f"{row['expected']} | {verdict} |"
        )
    lines += [
        "",
        "## Reading the result",
        "",
        "- `record` - the platform returned an account record, which is what a hit requires.",
        "- `absent` - the platform returned its documented absence signal.",
        "- `blocked` - the platform refused the request (403), which the collector records as",
        "  an error, never as an absence. Reddit answered 403 for both probes, which is why it",
        "  stays disabled.",
        "- `unparsed` - the snippet could not be read as the documented shape.",
        "",
        "Drift means a probe's status or signal changed between the two captures. The catalog,",
        "the fixtures and the edge-case list are updated in the same change as any drift.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    old = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    new = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
    report = compare(old, new)
    (HERE / "capture-diff.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    (HERE / "CAPTURE_DIFF.md").write_text(render(report), encoding="utf-8")
    drifted = len(report["drifted_probes"])
    print(f"wrote CAPTURE_DIFF.md and capture-diff.json; {drifted} drifted probe(s)")
    for platform, facts in report["platforms"].items():
        state = "operational" if facts["operational"] else "NOT as documented"
        print(f"  {platform:<11} {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
