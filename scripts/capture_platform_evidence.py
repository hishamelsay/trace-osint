"""Capture the live evidence behind every platform claim in the catalog.

The catalog says a platform answers a certain way for a handle that exists and a
handle that does not. That is a claim about a third party's current behaviour,
so it is checked rather than asserted: this script sends the smallest possible
set of public GET requests - one existing handle, one handle that cannot exist,
and the policy page - and records the status, content type, rate-limit headers
and the first bytes of the body for each.

It writes JSON to stdout and nothing else. It never sends a write request, never
authenticates, and never touches a handle it did not construct itself.

Usage:
    python3 scripts/capture_platform_evidence.py > phase3-evidence/platform-probes.json
"""

from __future__ import annotations

import datetime
import json
import ssl
import sys
import urllib.error
import urllib.request
from typing import Any

#: A handle that cannot plausibly belong to anyone, per platform rules. Each is
#: valid for that platform's own pattern so a rejection cannot be blamed on
#: validation.
ABSENT_HANDLE = {
    "github": "zzq-trace-probe-9f3k2",
    "gitlab": "zzq-trace-probe-9f3k2",
    "codeberg": "zzq-trace-probe-9f3k2",
    "reddit": "zzq_trace_probe_9f3k2",
    "hackernews": "zzqtraceprobe",
    "keybase": "zzq_trace_probe",
}

#: Handles that are expected to exist. Two are offered per platform so a stale
#: pick does not silently turn into a false "absent" observation.
EXISTING_HANDLES = {
    "github": ("torvalds", "defunkt"),
    "gitlab": ("gitlab-bot", "stanhu"),
    "codeberg": ("Codeberg", "forgejo"),
    "reddit": ("spez", "reddit"),
    "hackernews": ("pg", "dang"),
    "keybase": ("max", "chris"),
}

PROBES: tuple[dict[str, str], ...] = (
    {"platform": "github", "kind": "existing", "url": "https://api.github.com/users/torvalds"},
    {"platform": "github", "kind": "existing", "url": "https://api.github.com/users/defunkt"},
    {"platform": "github", "kind": "absent", "url": "https://api.github.com/users/zzq-trace-probe-9f3k2"},
    {"platform": "gitlab", "kind": "existing", "url": "https://gitlab.com/api/v4/users?username=gitlab-bot"},
    {"platform": "gitlab", "kind": "existing", "url": "https://gitlab.com/api/v4/users?username=stanhu"},
    {"platform": "gitlab", "kind": "absent", "url": "https://gitlab.com/api/v4/users?username=zzq-trace-probe-9f3k2"},
    {"platform": "codeberg", "kind": "existing", "url": "https://codeberg.org/api/v1/users/Codeberg"},
    {"platform": "codeberg", "kind": "existing", "url": "https://codeberg.org/api/v1/users/forgejo"},
    {"platform": "codeberg", "kind": "absent", "url": "https://codeberg.org/api/v1/users/zzq-trace-probe-9f3k2"},
    {"platform": "reddit", "kind": "existing", "url": "https://www.reddit.com/user/spez/about.json"},
    {"platform": "reddit", "kind": "existing", "url": "https://www.reddit.com/user/reddit/about.json"},
    {"platform": "reddit", "kind": "absent", "url": "https://www.reddit.com/user/zzq_trace_probe_9f3k2/about.json"},
    {"platform": "hackernews", "kind": "existing", "url": "https://hacker-news.firebaseio.com/v0/user/pg.json"},
    {"platform": "hackernews", "kind": "existing", "url": "https://hacker-news.firebaseio.com/v0/user/dang.json"},
    {"platform": "hackernews", "kind": "absent", "url": "https://hacker-news.firebaseio.com/v0/user/zzqtraceprobe.json"},
    {"platform": "keybase", "kind": "existing", "url": "https://keybase.io/_/api/1.0/user/lookup.json?username=max"},
    {"platform": "keybase", "kind": "existing", "url": "https://keybase.io/_/api/1.0/user/lookup.json?username=chris"},
    {"platform": "keybase", "kind": "absent", "url": "https://keybase.io/_/api/1.0/user/lookup.json?username=zzq_trace_probe"},
    # Policy pages, so the catalog's policy links are checked rather than trusted.
    {"platform": "github", "kind": "policy", "url": "https://docs.github.com/en/site-policy/github-terms/github-terms-of-service"},
    {"platform": "gitlab", "kind": "policy", "url": "https://about.gitlab.com/terms/"},
    {"platform": "codeberg", "kind": "policy", "url": "https://codeberg.org/Codeberg-e-V/Codeberg-Policies/src/branch/main/README.md"},
    {"platform": "reddit", "kind": "policy", "url": "https://www.redditinc.com/policies/data-api-terms"},
    {"platform": "hackernews", "kind": "policy", "url": "https://github.com/HackerNews/API"},
    {"platform": "keybase", "kind": "policy", "url": "https://keybase.io/docs/api/1.0"},
    # Platforms the catalog excludes, probed so the exclusion reason rests on an
    # observation rather than on memory.
    {"platform": "x", "kind": "excluded", "url": "https://x.com/zzqtraceprobe9f3k2"},
    {"platform": "instagram", "kind": "excluded", "url": "https://www.instagram.com/zzqtraceprobe9f3k2/"},
    {"platform": "facebook", "kind": "excluded", "url": "https://www.facebook.com/zzqtraceprobe9f3k2"},
    {"platform": "tiktok", "kind": "excluded", "url": "https://www.tiktok.com/@zzqtraceprobe9f3k2"},
    {"platform": "linkedin", "kind": "excluded", "url": "https://www.linkedin.com/in/zzqtraceprobe9f3k2"},
    {"platform": "telegram", "kind": "excluded", "url": "https://t.me/zzqtraceprobe9f3k2"},
    {"platform": "discord", "kind": "excluded", "url": "https://discord.com/users/000000000000000000"},
    {"platform": "snapchat", "kind": "excluded", "url": "https://www.snapchat.com/add/zzqtraceprobe9f3k2"},
)

USER_AGENT = "trace-osint-collector-research/0.1 (public account-existence check)"
TIMEOUT_SECONDS = 20
SNIPPET_BYTES = 300
INTERESTING_HEADERS = ("content-type", "x-ratelimit-limit", "x-ratelimit-remaining", "retry-after", "location")


def probe(url: str) -> dict[str, Any]:
    """Send one GET request and record what came back."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    context = ssl.create_default_context()
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=context) as response:
            body = response.read(SNIPPET_BYTES + 1)
            return {
                "status": response.status,
                "final_url": response.geturl(),
                "headers": {
                    name: response.headers.get(name)
                    for name in INTERESTING_HEADERS
                    if response.headers.get(name) is not None
                },
                "body_snippet": body[:SNIPPET_BYTES].decode("utf-8", errors="replace"),
                "truncated": len(body) > SNIPPET_BYTES,
            }
    except urllib.error.HTTPError as error:
        body = error.read(SNIPPET_BYTES + 1) if error.fp is not None else b""
        return {
            "status": error.code,
            "final_url": error.geturl(),
            "headers": {
                name: error.headers.get(name)
                for name in INTERESTING_HEADERS
                if error.headers is not None and error.headers.get(name) is not None
            },
            "body_snippet": body[:SNIPPET_BYTES].decode("utf-8", errors="replace"),
            "truncated": len(body) > SNIPPET_BYTES,
        }
    except Exception as error:  # noqa: BLE001 - a failed probe is itself a result
        return {"status": None, "error": f"{type(error).__name__}: {error}"}


def main() -> int:
    """Probe every URL and print the record as JSON."""
    results = []
    for entry in PROBES:
        record = dict(entry)
        record.update(probe(entry["url"]))
        results.append(record)
        status = record.get("status")
        print(f"{record['platform']:<11}{record['kind']:<9}{status}", file=sys.stderr)
    json.dump(
        {
            "captured_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "captured_with": USER_AGENT,
            "absent_handle": ABSENT_HANDLE,
            "existing_handles": EXISTING_HANDLES,
            "results": results,
        },
        sys.stdout,
        indent=2,
        sort_keys=False,
    )
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
