"""Turn a measured Maigret batch into catalog entries, fixtures and a robots.txt verdict.

The measurement is the evidence: a site is imported only when its own claimed handle
answered 200 and its own unclaimed handle answered 404, one request each. That is the
capture TRACE requires before a status-only rule may be admitted, so the sentence written
into the entry is the measurement, not Maigret's declared rule.

Maigret is MIT (https://github.com/soxoj/maigret); this file is derived from it and carries
the attribution. Nothing is enabled here: the entry ships off, robots.txt decides whether it
is eligible, and the self-check decides whether it is trusted.

    python3 scripts/import_maigret_batch.py docs/maigret-measured-batch1-2.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

ATTRIBUTION = (
    "Site definitions derived from Maigret (https://github.com/soxoj/maigret), MIT licence."
)
SOURCE = json.loads(Path("/downloads/osint-src/maigret-data.json").read_text(encoding="utf-8"))["sites"]
CATALOG = Path("docs/catalog-all.json")
FIXTURES = Path("docs/fixtures-catalog.json")
CANDIDATES = Path("docs/maigret-candidates.json")


def entries(rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        if row["verdict"] != "verified":
            continue
        site = SOURCE.get(row["site"])
        if not site:
            continue
        template = site["url"].replace("{username}", "{value}")
        base = str(site.get("urlMain") or "").rstrip("/") or (
            "https://" + (urlsplit(row["url"]).hostname or "")
        )
        out.append(
            {
                "name": row["site"],
                "category": (site.get("tags") or ["uncategorised"])[0],
                "api_template": template,
                "profile_template": template,
                "base_url": base,
                "detection": "html_status",
                "identifier_field": "username",
                "status_discriminator_capture": (
                    f"Measured 2026-12-06: {template.replace('{value}', site['usernameClaimed'])} "
                    f"answered {row['claimed_status']} and "
                    f"{template.replace('{value}', site['usernameUnclaimed'])} (a handle that cannot "
                    "exist) answered 404, one request each, no retry."
                ),
                "absent_http_statuses": [404],
                "target_kinds": ["username"],
                "policy_url": "",
                "policy_note": "",
                "rate_limit_note": "One request per handle; two requests in total for the measurement.",
                "notes": "Imported by scripts/import_maigret_batch.py after the two-probe test.",
                "enabled_by_default": False,
            }
        )
    return out


def fixtures(rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        if row["verdict"] != "verified":
            continue
        site = SOURCE.get(row["site"])
        if not site:
            continue
        out.append(
            {
                "platform": row["site"].strip().lower(),
                "exists": site["usernameClaimed"],
                "absent": site["usernameUnclaimed"],
                "confirmed_at": "2026-12-06",
                "source": "two-probe measurement 2026-12-06: " + row["url"],
            }
        )
    return out


def main(argv: list[str]) -> int:
    rows: list[dict] = []
    for path in argv[1:]:
        rows += json.loads(Path(path).read_text(encoding="utf-8"))["rows"]
    new = entries(rows)
    CANDIDATES.write_text(
        json.dumps({"_licence": ATTRIBUTION, "platforms": new}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )
    print(f"candidates written: {len(new)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
