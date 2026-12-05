"""Probe the route 404 for the wave-2 candidates and merge the recorded pairs.

The two probe packs carry, for each candidate, the existing-account response and the
absent-account response. What they do not all carry is the third probe the catalog
rule needs: a bogus route under the same API prefix. Without it a platform cannot be
tiered, because an absence that shares a shape with a wrong URL is an indicator, not a
verified fact.

This script does two things and nothing else:

* probes the bogus route for every distinguishing candidate that has no route probe
  recorded (and leaves an already-recorded one alone, so the packs' evidence stands);
* merges the three probes per platform into one file, with the comparison computed
  here rather than read from the packs, so the verdict is derived from bodies.

Writes ``phase3-evidence/phase35/candidates.json``. Live network, one request per
missing route probe, half a second apart, with the project's descriptive User-Agent.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "phase3-evidence" / "phase35"
PACKS = (
    Path("/downloads/footprint_evidence_devcode-ccbca2cc.json"),
    Path("/downloads/platform_probe_social_media_gaming-98893fb8.json"),
)
UA = "trace-osint-collector-research/0.1 (public account-existence check)"
ABSENT_ROUTE_SEGMENT = "zzq-trace-absent-route-9f3k2"


def fetch(url: str) -> dict[str, Any]:
    """One GET, recorded exactly as it came back."""
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = response.read(4000)
            status = response.status
            headers = dict(response.headers.items())
    except urllib.error.HTTPError as exc:
        body = exc.read(4000)
        status = exc.code
        headers = dict(exc.headers.items()) if exc.headers else {}
    except Exception as exc:
        return {"url": url, "error": f"{type(exc).__name__}", "status": None}
    content_type = ""
    for key, value in headers.items():
        if str(key).casefold() == "content-type":
            content_type = str(value)
    return {
        "url": url,
        "status": status,
        "content_type": content_type,
        "body": body.decode("utf-8", "replace"),
        "error": None,
    }


def route_url_for(existing_url: str) -> str:
    """A bogus segment under the same prefix, with any query dropped."""
    parts = urlsplit(existing_url)
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme, parts.netloc, f"{path}/{ABSENT_ROUTE_SEGMENT}", "", ""))


def normalise(probe: dict[str, Any]) -> tuple[Any, str, str]:
    """The three facts a comparison uses: status, media type family, body."""
    status = probe.get("status")
    content_type = (probe.get("content_type") or "").split(";")[0].strip().casefold()
    body = (probe.get("body") or probe.get("body_snippet") or "").strip()
    return status, content_type, body


def same(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Whether two probes are indistinguishable to a reader of the response."""
    sa, ca, ba = normalise(a)
    sb, cb, bb = normalise(b)
    if sa != sb or ca != cb:
        return False
    if ba and bb:
        return ba == bb or ba[:2000] == bb[:2000]
    return False


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for pack in PACKS:
        payload = json.loads(pack.read_text())
        for platform in payload["platforms"]:
            if "probes" in platform:  # devcode pack shape
                existing = platform["probes"]["existing"]
                absent = platform["probes"]["absent"]
                recorded_route = platform.get("route_probe")
            else:  # social pack shape
                existing = platform["existing_probe"]
                absent = platform["absent_probe"]
                recorded_route = platform.get("route_probe")
            rows.append(
                {
                    "platform": platform["platform"],
                    "pack": pack.name,
                    "distinguishes": bool(platform.get("distinguishes")),
                    "pack_status": platform.get("status"),
                    "pack_reason": platform.get("reason") or platform.get("basis"),
                    "absent_shape": platform.get("absent_shape"),
                    "existing_probe": existing,
                    "absent_probe": absent,
                    "route_probe": recorded_route,
                    "route_probe_source": "pack" if recorded_route else None,
                }
            )

    for row in rows:
        if not row["distinguishes"] or row["route_probe"]:
            continue
        url = route_url_for(row["existing_probe"]["url"])
        row["route_probe"] = fetch(url)
        row["route_probe_source"] = "this_run"
        time.sleep(0.5)
        print(row["platform"], "route:", row["route_probe"].get("status"))

    for row in rows:
        route = row.get("route_probe")
        row["route_matches_absent"] = bool(route) and same(route, row["absent_probe"])
        row["route_matches_existing"] = bool(route) and same(route, row["existing_probe"])

    (OUT / "candidates.json").write_text(
        json.dumps(
            {
                "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "packs": [str(pack) for pack in PACKS],
                "route_probe_rule": "existing URL path + '/' + bogus segment, query dropped",
                "rows": rows,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    probed = sum(1 for row in rows if row["route_probe_source"] == "this_run")
    print(f"rows={len(rows)} route_probes_this_run={probed} -> {OUT / 'candidates.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
