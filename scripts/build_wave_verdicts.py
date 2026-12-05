"""Derive each wave-2 candidate's tier from the probes, and write the verdict list.

The tier is computed here, from the recorded bodies, not read from the packs' own
labels: a pack's opinion is evidence to check, not a conclusion to copy. The policy
is the one the review set:

* **Tier A** - the platform distinguishes an absent account, its absent body is a
  shape that can be pinned (JSON media type, a known status, a fixed set of leaf
  paths), and a bogus route under the same API prefix answers something different.
* **Tier B** - the platform distinguishes by status or media type but the absent body
  is HTML with no stable JSON shape, and the bogus route differs. Admitted, but its
  absence is an indicator, and the reason is recorded.
* **Tier C** - a bogus route answers the same body as a missing account. Admitted
  only with the shared-with-route flag, at indicator confidence.
* **Excluded** - blocked, indistinguishable, no clean pair, or a signal that is only a
  page title or a redirect. The observed response is kept in the row so a reviewer can
  see why.

Writes ``phase3-evidence/phase35/candidate-verdicts.json`` and
``CANDIDATE_VERDICTS.md``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "phase3-evidence" / "phase35"
SOURCE = OUT / "candidates.json"

#: Already in the catalog: their evidence is checked, not their admission.
IN_CATALOG = {
    "github",
    "gitlab",
    "codeberg",
    "reddit",
    "hackernews",
    "keybase",
    "devto",
    "dockerhub",
    "mastodon",
    "mastodon.social",
    "chesscom",
    "chess.com",
    "lichess",
    "mixcloud",
    "gitea",
}

#: Platforms whose only signal is a page title or a redirect. Not admitted, whatever
#: the pack's own label says.
TITLE_OR_REDIRECT_ONLY = {"substack", "threads", "telegram", "roblox", "steam"}

#: Keyed by a numeric id rather than a handle: admitting one means the catalog has to
#: declare the numeric kind, and the planning layer has to route only numeric targets
#: to it.
NUMERIC_ID = {"stackoverflow", "superuser", "serverfault"}


def _status(probe: dict[str, Any] | None) -> Any:
    return (probe or {}).get("status")


def _media(probe: dict[str, Any] | None) -> str:
    return ((probe or {}).get("content_type") or "").split(";")[0].strip().casefold()


def _shape(row: dict[str, Any]) -> dict[str, Any]:
    shape = row.get("absent_shape") or {}
    if not isinstance(shape, dict):
        return {}
    return shape


def _is_json_shape(shape: dict[str, Any]) -> bool:
    family = str(shape.get("content_type_family") or "").casefold()
    if "json" in family:
        return True
    return bool(shape.get("body_is_json"))


def _leaf_paths(shape: dict[str, Any]) -> dict[str, Any]:
    paths = shape.get("leaf_paths")
    return paths if isinstance(paths, dict) and paths else {}


def classify(row: dict[str, Any]) -> tuple[str, str]:
    """Return (tier, reason) for one candidate, from the probes alone."""
    name = row["platform"]
    if not row["distinguishes"]:
        return "excluded", (
            row.get("pack_reason")
            or "the existing and the absent probe are not distinguishable"
        )
    if name in TITLE_OR_REDIRECT_ONLY:
        return "excluded", (
            "the only signal is a page title or a redirect; that is not an existence signal"
        )
    if row.get("route_matches_absent"):
        return "C", (
            "a bogus route under the same API prefix answers the same body as a missing "
            "account, so the shape cannot tell an absence from a wrong URL"
        )
    shape = _shape(row)
    if _is_json_shape(shape) and _leaf_paths(shape):
        reason = (
            "the absent body is a pinnable JSON shape and the bogus route differs"
        )
        if name in NUMERIC_ID:
            reason += "; keyed by a numeric id, not a handle"
        return "A", reason
    if _status(row.get("absent_probe")) is not None and _status(
        row.get("absent_probe")
    ) != _status(row.get("existing_probe")):
        return "B", (
            "the platform distinguishes by status but the absent body is HTML with no "
            "stable JSON shape, and the bogus route differs; the absence is an indicator"
        )
    return "excluded", "no clean pair: the status does not separate the two answers"


def main() -> int:
    payload = json.loads(SOURCE.read_text())
    verdicts = []
    for row in payload["rows"]:
        tier, reason = classify(row)
        verdicts.append(
            {
                "platform": row["platform"],
                "tier": tier,
                "reason": reason,
                "in_catalog": row["platform"] in IN_CATALOG,
                "numeric_id": row["platform"] in NUMERIC_ID,
                "distinguishes": row["distinguishes"],
                "existing": {
                    "url": row["existing_probe"].get("url"),
                    "status": row["existing_probe"].get("status"),
                    "content_type": row["existing_probe"].get("content_type"),
                },
                "absent": {
                    "url": row["absent_probe"].get("url"),
                    "status": row["absent_probe"].get("status"),
                    "content_type": row["absent_probe"].get("content_type"),
                },
                "route": {
                    "url": (row.get("route_probe") or {}).get("url"),
                    "status": (row.get("route_probe") or {}).get("status"),
                    "content_type": (row.get("route_probe") or {}).get("content_type"),
                },
                "route_matches_absent": row.get("route_matches_absent"),
                "absent_shape": row.get("absent_shape"),
                "observed": (row["absent_probe"].get("body_snippet") or "")[:300],
            }
        )
    verdicts.sort(key=lambda v: ({"A": 0, "B": 1, "C": 2}.get(v["tier"], 3), v["platform"]))
    (OUT / "candidate-verdicts.json").write_text(
        json.dumps({"source": str(SOURCE), "verdicts": verdicts}, indent=2) + "\n",
        encoding="utf-8",
    )

    counts = {
        tier: sum(1 for v in verdicts if v["tier"] == tier) for tier in ("A", "B", "C", "excluded")
    }
    new = {
        tier: [v["platform"] for v in verdicts if v["tier"] == tier and not v["in_catalog"]]
        for tier in ("A", "B", "C")
    }
    lines = [
        "# Wave-2 candidate verdicts",
        "",
        "Derived by `scripts/build_wave_verdicts.py` from the merged probes in",
        "`candidates.json` - the packs' own labels are not copied, the tier is computed",
        "from the recorded bodies.",
        "",
        f"- probed: {len(verdicts)}",
        f"- tier A: {counts['A']} ({len(new['A'])} new)",
        f"- tier B: {counts['B']} ({len(new['B'])} new)",
        f"- tier C: {counts['C']} ({len(new['C'])} new)",
        f"- excluded: {counts['excluded']}",
        "",
        "## Admitted tiers",
        "",
        "| platform | tier | in catalog | note |",
        "| --- | --- | --- | --- |",
    ]
    for v in verdicts:
        if v["tier"] == "excluded":
            continue
        lines.append(
            f"| {v['platform']} | {v['tier']} | {'yes' if v['in_catalog'] else 'new'} | {v['reason']} |"
        )
    lines += ["", "## Excluded, with the observed response", ""]
    lines += ["| platform | observed absent response | why it cannot be used |", "| --- | --- | --- |"]
    for v in verdicts:
        if v["tier"] != "excluded":
            continue
        observed = (
            f"{v['absent']['status']} {v['absent']['content_type'] or 'no content type'}"
        )
        lines.append(f"| {v['platform']} | {observed} | {v['reason']} |")
    (OUT / "CANDIDATE_VERDICTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"counts": counts, "new": {k: len(v) for k, v in new.items()}}, indent=1))
    print("new A:", sorted(new["A"]))
    print("new B:", sorted(new["B"]))
    print("new C:", sorted(new["C"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
