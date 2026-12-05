"""Turn a candidate capture into the Phase 3.2 verdict table.

Reads the newest ``phase3-evidence/platform-candidates-*.json`` written by
``scripts/capture_candidate_evidence.py`` and writes:

* ``phase3-evidence/CANDIDATE_VERDICTS.md`` - the reviewable table.
* ``phase3-evidence/candidate-verdicts.json`` - the same facts, machine readable.

The verdict for each candidate is not decided here. It is read from the catalog:
a name in ``PLATFORMS`` is admitted, a name in ``EXCLUDED_PLATFORMS`` is excluded
and carries that entry's recorded reason. The script's own contribution is the
mechanical classification of the two probes (does the pair distinguish at all),
so the two files cannot drift from the code that admits and rejects platforms.
"""

from __future__ import annotations

import glob
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.collectors.platforms import EXCLUDED_PLATFORMS, PLATFORMS  # noqa: E402

OUT_MD = ROOT / "phase3-evidence" / "CANDIDATE_VERDICTS.md"
OUT_JSON = ROOT / "phase3-evidence" / "candidate-verdicts.json"
BODY_SIGNAL_CHARS = 120


def classify(existing: dict, absent: dict) -> tuple[str, str]:
    """Return (signal class, one-line description) for one candidate's two probes."""
    es, as_ = existing.get("status"), absent.get("status")
    if existing.get("error") or absent.get("error"):
        return "transport-error", "at least one probe did not complete"
    if es in (401, 403) and as_ in (401, 403):
        return "blocked", f"both probes answered {es}/{as_}: the endpoint refuses a plain client"
    if es == as_ == 404:
        return "no-distinction", "both probes answered 404, so the endpoint was not shown to distinguish"
    if es == as_ == 200:
        return "no-distinction", "both probes answered 200: the status is not an existence signal"
    if es == 200 and as_ == 404:
        return "distinguishes", "200 with a record for the existing handle, 404 for the absent one"
    if es == 200:
        return "distinguishes-other", f"200 for the existing handle, {as_} for the absent one"
    return "other", f"existing {es}, absent {as_}"


def main() -> int:
    paths = sorted(glob.glob(str(ROOT / "phase3-evidence" / "platform-candidates-*.json")))
    if not paths:
        print("no candidate capture found", file=sys.stderr)
        return 1
    capture_path = pathlib.Path(paths[-1])
    capture = json.loads(capture_path.read_text())

    probes: dict[str, dict[str, dict]] = {}
    for row in capture["results"]:
        probes.setdefault(row["platform"], {})[row["kind"]] = row

    admitted = {platform.name: platform for platform in PLATFORMS}
    excluded = {name: reason for name, reason in EXCLUDED_PLATFORMS}

    rows = []
    for name, pair in probes.items():
        existing, absent = pair.get("existing", {}), pair.get("absent", {})
        signal_class, signal_note = classify(existing, absent)
        if name in admitted:
            platform = admitted[name]
            verdict = "admitted"
            reason = (
                f"catalog entry: detection {platform.detection}, "
                f"identifier {platform.identifier_field}"
            )
        elif name in excluded:
            verdict = "excluded"
            reason = excluded[name]
        else:
            verdict = "unadjudicated"
            reason = "probed but neither admitted nor documented as excluded"
        rows.append(
            {
                "platform": name,
                "verdict": verdict,
                "reason": reason,
                "signal_class": signal_class,
                "signal_note": signal_note,
                "existing": {
                    "handle": existing.get("handle"),
                    "status": existing.get("status"),
                    "final_url": existing.get("final_url"),
                    "content_type": (existing.get("headers") or {}).get("content-type"),
                    "body_signal": (existing.get("body_snippet") or "")[:BODY_SIGNAL_CHARS],
                },
                "absent": {
                    "handle": absent.get("handle"),
                    "status": absent.get("status"),
                    "final_url": absent.get("final_url"),
                    "content_type": (absent.get("headers") or {}).get("content-type"),
                    "body_signal": (absent.get("body_snippet") or "")[:BODY_SIGNAL_CHARS],
                },
            }
        )

    rows.sort(key=lambda row: (row["verdict"] != "admitted", row["platform"]))
    counts = {key: sum(1 for row in rows if row["verdict"] == key) for key in
              ("admitted", "excluded", "unadjudicated")}

    payload = {
        "capture": capture_path.name,
        "captured_at": capture.get("captured_at"),
        "probe_count": len(capture["results"]),
        "candidate_count": len(rows),
        "counts": counts,
        "catalog_size": len(PLATFORMS),
        "excluded_list_size": len(EXCLUDED_PLATFORMS),
        "candidates": rows,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n")

    lines = [
        "# Phase 3.2 candidate verdicts",
        "",
        f"Source capture: `phase3-evidence/{capture_path.name}` "
        f"({payload['probe_count']} probes, {payload['candidate_count']} candidates, "
        f"captured {payload['captured_at']}).",
        "",
        "Every candidate was probed twice with one public GET: a handle known to exist and a "
        "handle that cannot exist. A platform is admitted only when the pair distinguishes, and "
        "the record for the existing handle names the requested handle. The verdict column is "
        "read from `app/collectors/platforms.py`, so this table and the catalog cannot disagree.",
        "",
        f"Admitted: **{counts['admitted']}**. Excluded: **{counts['excluded']}**. "
        f"Catalog after this batch: **{len(PLATFORMS)}** platforms. "
        f"Documented exclusions: **{len(EXCLUDED_PLATFORMS)}**.",
        "",
        "## Summary",
        "",
        "| Candidate | Existing probe | Absent probe | Signal | Verdict |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['platform']} | `{row['existing']['status']}` | `{row['absent']['status']}` | "
            f"{row['signal_class']} | {row['verdict']} |"
        )
    lines += ["", "## Detail", ""]
    for row in rows:
        lines += [
            f"### {row['platform']} - {row['verdict']}",
            "",
            f"- Signal: {row['signal_class']} ({row['signal_note']}).",
            f"- Existing probe `{row['existing']['handle']}`: status `{row['existing']['status']}`, "
            f"`{row['existing']['final_url']}`, `{row['existing']['content_type']}`, "
            f"body begins `{row['existing']['body_signal']}`",
            f"- Absent probe `{row['absent']['handle']}`: status `{row['absent']['status']}`, "
            f"`{row['absent']['final_url']}`, `{row['absent']['content_type']}`, "
            f"body begins `{row['absent']['body_signal']}`",
            f"- Verdict: {row['reason']}",
            "",
        ]
    OUT_MD.write_text("\n".join(lines) + "\n")
    print(json.dumps({"capture": capture_path.name, "counts": counts,
                      "catalog_size": len(PLATFORMS),
                      "excluded_list_size": len(EXCLUDED_PLATFORMS)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
