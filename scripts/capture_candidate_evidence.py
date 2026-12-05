"""Probe candidate platforms for the Phase 3.2 catalog expansion.

A platform is admitted to the catalog only when a live capture shows that it
distinguishes an existing handle from one that cannot exist. This script is the
capture: for each candidate it sends the smallest possible set of public GET
requests - one handle expected to exist, one that cannot - and records the
status, content type, a body snippet and any transport error.

It never authenticates, never sends a write request, and never touches a handle
it did not construct itself. JSON to stdout:

    python3 scripts/capture_candidate_evidence.py > phase3-evidence/platform-candidates-<stamp>.json
"""

from __future__ import annotations

import datetime
import json
import sys
import urllib.error
import urllib.request
from typing import Any

USER_AGENT = "trace-osint-collector-research/0.1 (public account-existence check)"
ABSENT = "zzqtraceprobe9f3k2"
TIMEOUT = 10.0

#: candidate -> (existing handle, api template, policy url, note)
CANDIDATES: dict[str, tuple[str, str, str, str]] = {
    "devto": ("ben", "https://dev.to/api/users/by_username?url={v}", "https://dev.to/terms", "Forem users API"),
    "dockerhub": ("tianon", "https://hub.docker.com/v2/users/{v}/", "https://www.docker.com/legal/docker-terms-service/", "Docker Hub v2 user API"),
    "mastodon": ("Gargron", "https://mastodon.social/api/v1/accounts/lookup?acct={v}", "https://mastodon.social/about", "Mastodon account lookup"),
    "chesscom": ("hikaru", "https://api.chess.com/pub/player/{v}", "https://www.chess.com/legal/user-agreement", "Chess.com public player API"),
    "lichess": ("thibault", "https://lichess.org/api/user/{v}", "https://lichess.org/terms-of-service", "Lichess user API"),
    "mixcloud": ("bbcradio1", "https://api.mixcloud.com/{v}/", "https://www.mixcloud.com/terms/", "Mixcloud public API"),
    "bitbucket": ("atlassian", "https://api.bitbucket.org/2.0/users/{v}", "https://www.atlassian.com/legal/cloud-terms-of-service", "Bitbucket Cloud users API"),
    "gitea": ("gitea", "https://gitea.com/api/v1/users/{v}", "https://gitea.com/gitea/awesome-gitea", "Gitea public instance API"),
    "codeforces": ("tourist", "https://codeforces.com/api/user.info?handles={v}", "https://codeforces.com/terms", "Codeforces user.info"),
    "bluesky": ("bsky.app", "https://public.api.bsky.app/xrpc/com.atproto.identity.resolveHandle?handle={v}", "https://bsky.social/about/support/tos", "AT Protocol handle resolution"),
    "stackoverflow": ("jon-skeet", "https://api.stackexchange.com/2.3/users?inname={v}&site=stackoverflow", "https://stackoverflow.com/legal/terms-of-service/public", "Stack Exchange users API"),
    "wikipedia": ("Jimbo_Wales", "https://en.wikipedia.org/w/api.php?action=query&list=users&ususers={v}&format=json", "https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use", "MediaWiki users query"),
    "lemmy": ("dessalines", "https://lemmy.world/api/v3/user?username={v}", "https://join-lemmy.org/docs/code_of_conduct.html", "Lemmy v3 user API"),
    "vimeo": ("staff", "https://vimeo.com/api/v2/{v}/info.json", "https://vimeo.com/terms", "Vimeo simple API"),
    "duolingo": ("LuisvonAhn", "https://www.duolingo.com/2017-06-30/users?username={v}", "https://www.duolingo.com/terms", "Duolingo users query"),
    "hackerone": ("yaworsk", "https://hackerone.com/{v}.json", "https://www.hackerone.com/terms", "HackerOne profile JSON"),
    "npm": ("sindresorhus", "https://www.npmjs.com/~{v}", "https://www.npmjs.com/policies/terms", "npm user profile page"),
    "pypi": ("dstufft", "https://pypi.org/user/{v}/", "https://pypi.org/policy/terms-of-use/", "PyPI user profile page"),
    "soundcloud": ("deadmau5", "https://soundcloud.com/{v}", "https://soundcloud.com/terms-of-use", "SoundCloud profile page"),
    "twitch": ("shroud", "https://api.twitch.tv/helix/users?login={v}", "https://www.twitch.tv/p/legal/terms-of-service/", "Twitch Helix API"),
}


def fetch(url: str) -> dict[str, Any]:
    """One public GET, recorded as observed."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html;q=0.9", "Accept-Encoding": "identity"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = response.read(4096)
            return {
                "url": url,
                "status": response.status,
                "final_url": response.geturl(),
                "headers": {
                    key.lower(): value
                    for key, value in response.headers.items()
                    if key.lower() in {"content-type", "location", "retry-after", "x-ratelimit-remaining"}
                },
                "body_snippet": body.decode("utf-8", "replace"),
            }
    except urllib.error.HTTPError as error:
        body = error.read(4096) if error.fp is not None else b""
        return {
            "url": url,
            "status": error.code,
            "final_url": error.geturl(),
            "headers": {key.lower(): value for key, value in (error.headers or {}).items() if key.lower() in {"content-type", "location"}},
            "body_snippet": body.decode("utf-8", "replace"),
        }
    except Exception as error:  # transport, DNS, timeout, TLS
        return {"url": url, "status": None, "final_url": url, "headers": {}, "body_snippet": "", "error": f"{type(error).__name__}: {error}"}


def main() -> int:
    results: list[dict[str, Any]] = []
    for name, (existing, template, policy, note) in CANDIDATES.items():
        for kind, value in (("existing", existing), ("absent", ABSENT)):
            probe = fetch(template.replace("{v}", value))
            probe.update({"platform": name, "kind": kind, "handle": value})
            results.append(probe)
            print(f"{name:<14} {kind:<9} {probe['status']}", file=sys.stderr)
    payload = {
        "captured_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "captured_with": USER_AGENT,
        "absent_handle": ABSENT,
        "candidates": {name: {"existing_handle": e, "template": t, "policy_url": p, "note": n} for name, (e, t, p, n) in CANDIDATES.items()},
        "results": results,
    }
    json.dump(payload, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
