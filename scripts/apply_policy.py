"""Fold the terms classification into the catalog's policy fields.

The imported definitions carried a robots.txt sentence and nothing about the platform's
own terms, which is what the review was for. This reads the classification workbook (one
row per candidate: robots verdict, terms verdict, the clause quoted from the terms, and the
final class) and writes the terms evidence onto each platform, so an entry says why it is
where it is instead of pointing at robots.txt alone.

It never enables anything. The loader refuses a definition that asks to be enabled before
the self-check has run, and that stays true: this only fills in the evidence a reader and
the self-check need.

    python scripts/apply_policy.py path/to/classification.xlsx
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import openpyxl

CATALOG = Path("docs/catalog-all.json")
#: The classes alone, keyed by site name, so the web layer can gate the enabled count
#: without loading the catalog's prose. A platform counts as enabled only when the
#: self-check verified it *and* this map classes it allow.
CLASSES = Path("docs/policy-classes.json")
SHEET = "Candidates (306)"


def read_policy(path: Path) -> dict[str, dict[str, str]]:
    """The workbook's rows, keyed by site name, with the fields the catalog wants."""
    book = openpyxl.load_workbook(path, read_only=True)
    rows = list(book[SHEET].iter_rows(values_only=True))
    header = {name: index for index, name in enumerate(rows[0])}
    policy: dict[str, dict[str, str]] = {}
    for row in rows[1:]:
        name = str(row[header["Site name"]] or "").strip().lower()
        if not name:
            continue
        quote = row[header["Quoted basis from the terms"]]
        reason = str(row[header["Reason"]] or "").strip()
        klass = str(row[header["Final class"]] or "").strip().lower()
        policy[name] = {
            "class": klass,
            "terms_url": str(row[header["Terms URL fetched"]] or "").strip(),
            "robots_url": str(row[header["robots.txt URL"]] or "").strip(),
            "reason": reason,
            "quote": str(quote or "").strip(),
        }
    return policy


def policy_note(row: dict[str, str]) -> str:
    """One sentence a reader can act on, carrying the class and its basis."""
    basis = row["reason"] or "no reason recorded"
    if row["quote"]:
        basis += f' Quoted from the terms: "{row["quote"]}"'
    return f"Classed {row['class']} on 2026-12-06. {basis}"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    policy = read_policy(Path(argv[1]))
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    touched = 0
    counts: dict[str, int] = {}
    for platform in catalog["platforms"]:
        row = policy.get(str(platform["name"]).strip().lower())
        if row is None:
            continue
        counts[row["class"]] = counts.get(row["class"], 0) + 1
        # A row with no terms page keeps the robots.txt URL it already carried: an
        # empty policy_url is a required field the loader refuses, and dropping the
        # entry over a missing terms page would lose the robots evidence with it.
        platform["policy_url"] = row["terms_url"] or row["robots_url"] or platform["policy_url"]
        platform["policy_note"] = policy_note(row)
        touched += 1
    CATALOG.write_text(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    CLASSES.write_text(
        json.dumps(
            {
                "source": "trace-osint-candidate-policy-classification.xlsx, 2026-12-06",
                "classes": {name: row["class"] for name, row in policy.items()},
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"policy written onto {touched} of {len(catalog['platforms'])} platforms: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
