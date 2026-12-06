"""Turn the committed exclusion table into the machine-readable counts the app prints.

The exclusion table (docs/collectors/EXCLUSIONS.md) is the record of every platform
that was examined: which wave first probed it, its verdict, and the evidence behind
that verdict. It is a document a person reads. This script parses it into
phase3-evidence/exclusions.json, which is what the application reads, so the page
and the table can never hold the same count independently.

Run it after any edit to the table:

    python scripts/build_exclusions.py

It fails rather than writing a file when the rows and the table's own Counts section
disagree, because a disagreement is the defect this exists to prevent.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "docs" / "collectors" / "EXCLUSIONS.md"
OUT = ROOT / "phase3-evidence" / "exclusions.json"

VERDICTS = ("ADMITTED", "QUALIFIED", "PENDING", "EXCLUDED")

#: The counts table's own names for the four buckets, and the verdict token each one
#: counts. One pairing, declared once: the counts, the file's ``verdicts`` map and the
#: checks against the table's Counts section all read it, so a bucket cannot be named
#: in one place and counted in another. ``examined`` is the total and is not a bucket.
BUCKETS = {
    "admitted": "ADMITTED",
    "qualified": "QUALIFIED",
    "capture_pending": "PENDING",
    "excluded": "EXCLUDED",
}
ROW = re.compile(r"^\|\s*(\d+)\s*\|\s*([a-z0-9_.-]+)\s*\|\s*(W\d)\s*\|\s*([A-Z]+)\s*\|")
#: How the counts table prints a bucket when the printed word is not the verdict token.
#: Only "capture_pending" differs: its rows say PENDING and its counts line says
#: CAPTURE PENDING. The page's label comes from the catalogue, not from here.
LABELS = {"capture_pending": "CAPTURE PENDING"}

STATED = {
    "examined": re.compile(r"Platforms examined[^|]*\|\s*\**(\d+)\**\s*\|"),
    **{
        key: re.compile(
            r"\| %s[^|]*\|\s*\**(\d+)\**\s*\|" % LABELS.get(key, token)
        )
        for key, token in BUCKETS.items()
    },
}


def parse(text: str) -> list[dict[str, str]]:
    """One row per platform, in table order."""
    rows: list[dict[str, str]] = []
    for line in text.splitlines():
        match = ROW.match(line)
        if not match:
            continue
        index, platform, wave, verdict = match.groups()
        if verdict not in VERDICTS:
            raise SystemExit(f"row {index} ({platform}) has an unknown verdict: {verdict}")
        rows.append({"index": index, "platform": platform, "wave": wave, "verdict": verdict})
    return rows


def stated(text: str) -> dict[str, int]:
    """The counts the table itself prints, so the rows can be checked against them."""
    found: dict[str, int] = {}
    for key, pattern in STATED.items():
        match = pattern.search(text)
        if match is None:
            raise SystemExit(f"the table does not state a {key} count")
        found[key] = int(match.group(1))
    return found


def counts(rows: list[dict[str, str]]) -> dict[str, int]:
    total = len(rows)
    by_verdict = {verdict: sum(1 for row in rows if row["verdict"] == verdict) for verdict in VERDICTS}
    return {"examined": total, **{key: by_verdict[token] for key, token in BUCKETS.items()}}


def main() -> int:
    text = TABLE.read_text(encoding="utf-8")
    rows = parse(text)
    computed = counts(rows)
    printed = stated(text)

    if computed != printed:
        print(f"the rows and the Counts section disagree: rows {computed} vs stated {printed}")
        return 1

    waves = sorted({row["wave"] for row in rows})
    payload = {
        "source": str(TABLE.relative_to(ROOT)),
        "counts": computed,
        #: Which bucket name counts which verdict. The page draws a bucket at zero from
        #: this list rather than from the rows present, so a bucket that is empty today
        #: is still a bucket on the page: an empty bucket is a state of the census, not
        #: a word someone has to remember to delete.
        "verdicts": BUCKETS,
        "by_wave": {
            wave: counts([row for row in rows if row["wave"] == wave]) for wave in waves
        },
        "platforms": rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {computed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
