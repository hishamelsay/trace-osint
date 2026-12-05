"""Capture the 404 a platform returns for a missing account and for a missing route.

The reviewer's residual risk on the absent-shape rule: if a framework-wide route
404 and a missing-account 404 have the same body, the shape cannot tell an
absence from a wrong URL, and a documented absence is weaker than it looks. This
script asks each platform for both, on the same host, and records the answers
side by side so the comparison is evidence rather than opinion.

It also records GitHub's ``documentation_url`` verbatim, because the catalog
pins it exactly and a documentation change would otherwise cost every GitHub
absence.

Writes ``phase3-evidence/phase34/route-404-capture.json`` and
``ROUTE_404_COMPARISON.md``. The Phase 3.2.4 capture in ``phase324/`` is left
untouched: it is the record of what was probed then, and its route probe was the
site root. Live network, 18 requests, sequential, one second
apart, with the project's descriptive User-Agent. Run deliberately, not in tests.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.collectors import PLATFORMS  # noqa: E402
from app.collectors.detection import _json_leaves  # noqa: E402

OUT = ROOT / "phase3-evidence" / "phase34"
UA = "trace-osint-collector-research/0.1 (public account-existence check)"
ABSENT_HANDLE = "zzq-trace-absent-9f3k2"
ABSENT_ROUTE = "/zzq-trace-absent-route-9f3k2"
#: The bogus route probe appends this segment to the account URL, so it stays
#: under the same API prefix the account probe uses. Phase 3.4: the 3.2.4 capture
#: probed the site root instead, which only proved "not shared with the root".
ABSENT_ROUTE_SEGMENT = "zzq-trace-absent-route-9f3k2"

#: Platforms whose absent shape is declared, so a comparison is meaningful.
TARGETS = tuple(
    platform
    for platform in PLATFORMS
    if platform.absent_content_types and platform.absent_body_fields
)


def fetch(url: str) -> dict[str, Any]:
    """One GET, with the answer recorded exactly as it came back."""
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            body = response.read(4000)
            status = response.status
            headers = dict(response.headers.items())
    except urllib.error.HTTPError as exc:
        body = exc.read(4000)
        status = exc.code
        headers = dict(exc.headers.items()) if exc.headers else {}
    except Exception as exc:  # network failure is recorded, not raised
        return {"url": url, "error": f"{type(exc).__name__}", "status": None}
    content_type = ""
    for key, value in headers.items():
        if str(key).casefold() == "content-type":
            content_type = str(value)
    text = body.decode("utf-8", "replace")
    return {
        "url": url,
        "status": status,
        "content_type": content_type,
        "body": text,
        "error": None,
    }


def leaves_of(body: str) -> dict[str, str] | None:
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return None
    return _json_leaves(payload)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for platform in TARGETS:
        api = platform.api_template
        account_url = api.replace("{value}", ABSENT_HANDLE)
        base = platform.base_url.rstrip("/")
        # Two route probes, recorded separately:
        #   * under the same API prefix the account probe uses - a path the API
        #     does not define, which is the comparison that matters;
        #   * the site root, kept only so the difference is on the record.
        # Built from the path, with the query dropped: appending to a URL that
        # carries ``?acct={value}`` would only repeat the absence lookup with a
        # different value, which is not a route probe at all.
        parts = urlsplit(account_url)
        route_url = urlunsplit(
            (parts.scheme, parts.netloc, f"{parts.path.rstrip('/')}/{ABSENT_ROUTE_SEGMENT}", "", "")
        )
        root_url = f"{base}{ABSENT_ROUTE}"
        account = fetch(account_url)
        time.sleep(1.0)
        route = fetch(route_url)
        time.sleep(1.0)
        root = fetch(root_url)
        time.sleep(1.0)

        account_leaves = leaves_of(account.get("body") or "")
        route_leaves = leaves_of(route.get("body") or "")
        root_leaves = leaves_of(root.get("body") or "")
        same_body = (account.get("body") or "").strip() == (route.get("body") or "").strip()
        same_keys = bool(account_leaves) and account_leaves == route_leaves
        root_same_body = (account.get("body") or "").strip() == (root.get("body") or "").strip()
        root_same_keys = bool(account_leaves) and account_leaves == root_leaves
        rows.append(
            {
                "platform": platform.name,
                "absent_account": account,
                "absent_route": route,
                "absent_route_root": root,
                "route_probe": "bogus_segment_under_api_prefix",
                "route_probe_url_rule": (
                    "account URL's path + '/' + bogus segment, query dropped"
                ),
                "root_identical_body": root_same_body,
                "root_identical_leaf_paths": root_same_keys,
                "account_leaf_paths": sorted(account_leaves or {}),
                "route_leaf_paths": sorted(route_leaves or {}),
                "identical_body": same_body,
                "identical_leaf_paths": same_keys,
                "account_is_declared_shape": bool(account_leaves)
                and sorted(account_leaves) == sorted(dict(platform.absent_body_fields)),
            }
        )
        print(
            platform.name,
            "| account:",
            account.get("status"),
            "| route:",
            route.get("status"),
            "| identical body:",
            same_body,
        )

    (OUT / "route-404-capture.json").write_text(
        json.dumps({"captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "rows": rows}, indent=2)
        + "\n",
        encoding="utf-8",
    )

    lines = [
        "# Account 404 vs route 404, same host (Phase 3.2.4)",
        "",
        "Live capture, three requests per platform, with the project's descriptive",
        "User-Agent. `scripts/capture_route_404_evidence.py` writes this file; nothing here is",
        "written by hand.",
        "",
        "Route probe: the account URL with one bogus segment appended, so it stays under",
        "the same API prefix. The site root is captured too, and listed separately, because",
        "a comparison against the root says nothing about the API prefix.",
        "",
        "| Platform | Account 404 | Route 404 (same prefix) | Identical body | Identical leaf paths | Route 404 (site root) | Root identical | Account body is the declared shape |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['platform']} | {row['absent_account'].get('status')} | "
            f"{row['absent_route'].get('status')} | "
            f"{'yes' if row['identical_body'] else 'no'} | "
            f"{'yes' if row['identical_leaf_paths'] else 'no'} | "
            f"{row['absent_route_root'].get('status')} | "
            f"{'yes' if row['root_identical_leaf_paths'] else 'no'} | "
            f"{'yes' if row['account_is_declared_shape'] else 'NO'} |"
        )
    lines += ["", "## The bodies, verbatim", ""]
    for row in rows:
        lines += [
            f"### {row['platform']}",
            "",
            f"Account: `{row['absent_account'].get('status')}` "
            f"`{row['absent_account'].get('content_type')}`",
            "",
            "```",
            (row["absent_account"].get("body") or row["absent_account"].get("error") or "")[:600],
            "```",
            "",
            f"Route (same API prefix): `{row['absent_route'].get('status')}` "
            f"`{row['absent_route'].get('content_type')}`",
            "",
            "```",
            (row["absent_route"].get("body") or row["absent_route"].get("error") or "")[:600],
            "```",
            "",
            f"Route (site root): `{row['absent_route_root'].get('status')}` "
            f"`{row['absent_route_root'].get('content_type')}`",
            "",
            "```",
            (row["absent_route_root"].get("body") or row["absent_route_root"].get("error") or "")[:600],
            "```",
            "",
        ]
    (OUT / "ROUTE_404_COMPARISON.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
