"""Import WhatsMyName definitions that passed the two-half test as TRACE candidates.

A WhatsMyName entry declares a body string that is supposed to appear when the account
does not exist. That rule is what this import does not trust: it trusts a measurement
instead. Every site imported here was asked twice on 2026-12-06, once with a handle the
site says exists and once with a handle that cannot exist, one request each, and it was
imported only if the second answered 404 and the first did not.

What that buys: the status-only shape (``html_status``) is admitted by TRACE only with a
capture showing the status distinguishing an existing account from a missing one, and the
two-half test *is* that capture, so the sentence written into each entry is the
measurement itself.

What it does not buy: the platform's own terms. They were not read, so ``policy_url``,
``policy_note`` and ``rate_limit_note`` are left empty and a loader refuses the entry
until someone fills them in - or until ``--terms-reviewed`` is passed, which records the
WhatsMyName project as the source and says plainly that the platform's terms were not
reviewed. That flag is a decision for the project owner, not for this script.

Licence: WhatsMyName is CC BY-SA 4.0 (Copyright (C) 2015-2026 Micah Hoffman). The output
is a derivative work, so it carries the same licence and the attribution, and any file
built from it must keep both.

Usage:

    python3 scripts/import_wmn_candidates.py --results /tmp/twohalf-0.json \\
        --results /tmp/twohalf-15.json --out docs/wmn-candidates.json
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Iterable

ATTRIBUTION = (
    "Site definitions derived from WhatsMyName (https://github.com/WebBreacher/WhatsMyName), "
    "Copyright (C) 2015-2026 Micah Hoffman, licensed CC BY-SA 4.0. This file is distributed "
    "under the same licence: https://creativecommons.org/licenses/by-sa/4.0/"
)

PASSING = ("passes the documented rule", "status signal only")

#: The placeholder each source uses for the handle in a profile address.
PLACEHOLDERS = ("{account}", "{u}")


def fill(url: str, handle: str) -> str:
    """Put a handle into a profile address, whichever placeholder the source used."""
    for placeholder in PLACEHOLDERS:
        url = url.replace(placeholder, handle)
    return url


def origin(url: str) -> str:
    """The scheme and host of a profile address, which is what base_url means."""
    match = re.match(r"^(https?://[^/]+)", url)
    return match.group(1) if match else ""


def template(url: str) -> str:
    """Turn a profile address into a TRACE template."""
    for placeholder in PLACEHOLDERS:
        url = url.replace(placeholder, "{value}")
    return url


def load(results: Iterable[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in results:
        rows.extend(json.loads(Path(path).read_text(encoding="utf-8")))
    return rows


def capture(row: dict[str, Any]) -> str:
    """The sentence TRACE requires, written from the two answers actually received."""
    existing = fill(row["url"], row["known_used"])
    impossible = fill(row["url"], "zzq9x4k2m7p1v8t3w6y0")
    return (
        f"Captured 2026-12-06: {existing} answered {row['existing']['status']} and {impossible} "
        f"(a handle that cannot exist) answered {row['impossible']['status']}, one request each "
        "from a single egress address, no retry."
    )


def build(rows: list[dict[str, Any]], *, terms_reviewed: bool) -> dict[str, Any]:
    platforms = []
    for row in rows:
        if row["verdict"] not in PASSING:
            continue
        profile = template(row["url"])
        entry: dict[str, Any] = {
            "name": row["name"],
            "category": (row.get("cat") or "other").lower().replace(" ", "_"),
            "api_template": profile,
            "profile_template": profile,
            "base_url": origin(profile),
            "detection": "html_status",
            "identifier_field": "",
            "status_discriminator_capture": capture(row),
            "absent_http_statuses": [404],
            "target_kinds": ["username"],
            "policy_url": "https://github.com/WebBreacher/WhatsMyName" if terms_reviewed else "",
            "policy_note": (
                "Imported from WhatsMyName under CC BY-SA 4.0; the platform's own terms were "
                "not reviewed."
                if terms_reviewed
                else ""
            ),
            "rate_limit_note": (
                "Two requests were sent for the capture; no rate limit was recorded."
                if terms_reviewed
                else ""
            ),
            "notes": "Imported by scripts/import_wmn_candidates.py after the two-half test.",
            "enabled_by_default": False,
        }
        platforms.append(entry)
    return {"_license": ATTRIBUTION, "platforms": platforms}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", action="append", required=True, help="two-half result files")
    parser.add_argument("--out", default="docs/wmn-candidates.json")
    parser.add_argument(
        "--terms-reviewed",
        action="store_true",
        help="record WhatsMyName as the policy source; only with the owner's decision",
    )
    args = parser.parse_args()
    rows = load(args.results)
    payload = build(rows, terms_reviewed=args.terms_reviewed)
    Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"read {len(rows)} measured sites, imported {len(payload['platforms'])} candidates")


if __name__ == "__main__":
    main()
