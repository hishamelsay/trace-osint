"""Ask each candidate site's robots.txt about the exact path the checker would request.

One fetch per host, then the standard-library parser decides. Three outcomes:

* ``allow``  - robots.txt has no rule against the path (including no robots.txt at all).
* ``deny``   - a rule disallows it; the rule is recorded so the entry can say why.
* ``unknown``- robots.txt could not be read (5xx, timeout, DNS); nothing is enabled on a
  guess, so an unreadable file keeps the site off.

robots.txt is a crawling convention, not a licence, so a site allowed here still waits
for the terms review before anything beyond a single measured request.
"""
from __future__ import annotations

import json
import ssl
import sys
import urllib.error
import urllib.request
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

UA = "TRACE-check"
FAKE = "zzq9x4k2m7p1v8t3w6y0"
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE


def gate(entry: dict[str, Any]) -> dict[str, Any]:
    url = entry["api_template"].replace("{value}", FAKE)
    parts = url.split("/")
    origin = "/".join(parts[:3])
    robots_url = origin + "/robots.txt"
    try:
        req = urllib.request.Request(robots_url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=8, context=ctx) as r:
            text = r.read(200_000).decode("utf-8", "replace")
            status = r.status
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404, 410):
            return {"name": entry["name"], "verdict": "allow", "reason": f"robots.txt answered {e.code}: no rules to follow", "robots": robots_url}
        return {"name": entry["name"], "verdict": "unknown", "reason": f"robots.txt answered {e.code}", "robots": robots_url}
    except Exception as e:
        return {"name": entry["name"], "verdict": "unknown", "reason": f"robots.txt could not be read ({type(e).__name__})", "robots": robots_url}

    parser = urllib.robotparser.RobotFileParser()
    parser.parse(text.splitlines())
    if parser.can_fetch(UA, url):
        return {"name": entry["name"], "verdict": "allow", "reason": f"robots.txt ({status}) has no rule against this path", "robots": robots_url}
    rule = ""
    for line in text.splitlines():
        low = line.strip().lower()
        if low.startswith("disallow:") and low.split(":", 1)[1].strip() not in ("", "/"):
            rule = line.strip()
            break
    return {"name": entry["name"], "verdict": "deny", "reason": f"robots.txt disallows this path ({rule or 'a rule matches'})", "robots": robots_url}


def main() -> None:
    entries: list[dict[str, Any]] = []
    for path in sys.argv[1:]:
        entries.extend(json.loads(Path(path).read_text(encoding="utf-8"))["platforms"])
    seen, unique = set(), []
    for entry in entries:
        if entry["name"].casefold() in seen:
            continue
        seen.add(entry["name"].casefold())
        unique.append(entry)
    with ThreadPoolExecutor(max_workers=8) as pool:
        verdicts = list(pool.map(gate, unique))
    json.dump(verdicts, open("/tmp/robots-verdicts.json", "w"), ensure_ascii=False, indent=1)
    from collections import Counter
    print("candidates:", len(unique), dict(Counter(v["verdict"] for v in verdicts)))


if __name__ == "__main__":
    main()
