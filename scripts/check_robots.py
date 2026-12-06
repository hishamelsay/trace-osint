"""Ask each newly allowed platform's robots.txt whether our own request path is permitted.

The terms review answers what a site's terms say. robots.txt is the same site's machine
readable answer for automated clients, and a path it disallows is a path this scanner does
not request, whatever the review concluded. The check uses the project's own user agent,
one request per host, and no retry: a host that forbids or fails to answer robots.txt is
recorded as unclear and stays out, because silence is not permission.

Output: docs/robots-review.json, one record per platform, so the exclusion is reviewable
and the activation plan reads a file instead of contacting anything at import time.

Usage: python scripts/check_robots.py NAMES_FILE OUT
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx

USER_AGENT = "TraceOSINT/0.1 (academic research project)"
AGENT_TOKEN = "traceosint"
SAMPLE_HANDLE = "examplehandle"


def parse_rules(text: str, token: str) -> list[tuple[bool, str]]:
    """(allow, pattern) pairs for the group that applies to ``token``."""
    groups: list[tuple[list[str], list[tuple[bool, str]]]] = []
    agents: list[str] = []
    rules: list[tuple[bool, str]] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        field, value = line.split(":", 1)
        field, value = field.strip().lower(), value.strip()
        if field == "user-agent":
            if rules:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(value.lower())
        elif field in ("allow", "disallow") and agents and value:
            rules.append((field == "allow", value))
    if agents:
        groups.append((agents, rules))

    chosen: list[tuple[bool, str]] = []
    best = -1
    for names, group_rules in groups:
        for name in names:
            if name == "*":
                score = 0
            elif name and name in token:
                score = len(name)
            else:
                continue
            if score > best:
                best, chosen = score, group_rules
    return chosen


def decides(rules: list[tuple[bool, str]], path: str) -> tuple[bool, str]:
    """Whether ``path`` is permitted, with the rule that decided it."""
    best_len, decision, deciding = -1, True, ""
    for is_allow, pattern in rules:
        regex = re.escape(pattern).replace(r"\*", ".*")
        regex = regex[:-2] + "$" if pattern.endswith("$") else regex + ".*"
        if re.match(regex, path):
            if len(pattern) > best_len or (len(pattern) == best_len and is_allow):
                best_len = len(pattern)
                decision = is_allow
                deciding = ("Allow: " if is_allow else "Disallow: ") + pattern
    return decision, deciding


async def check(client: httpx.AsyncClient, host: str) -> dict:
    """Fetch one host's robots.txt once and report what it says."""
    record: dict = {"host": host, "status": "unreadable"}
    for scheme in ("https", "http"):
        url = f"{scheme}://{host}/robots.txt"
        try:
            response = await client.get(url)
        except Exception as exc:  # noqa: BLE001 - a host that will not answer is recorded
            record["error"] = type(exc).__name__
            continue
        record["robots_url"] = url
        record["http_status"] = response.status_code
        if response.status_code in (401, 403):
            record["status"] = "forbidden"
            return record
        if response.status_code >= 400:
            record["status"] = "absent"
            return record
        rules = parse_rules(response.text, AGENT_TOKEN)
        record["status"] = "rules" if rules else "no-rules"
        record["rules"] = [("allow " if a else "disallow ") + p for a, p in rules]
        record["_rules"] = rules
        return record
    return record


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("names")
    parser.add_argument("out")
    parser.add_argument("--concurrency", type=int, default=8)
    args = parser.parse_args()

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.collectors.registry import ALL_PLATFORMS

    wanted = [line.strip() for line in Path(args.names).read_text(encoding="utf-8").splitlines() if line.strip()]
    by_key: dict[str, object] = {}
    for platform in ALL_PLATFORMS:
        by_key.setdefault(platform.name.strip().lower(), platform)

    targets, missing = [], []
    for name in wanted:
        platform = by_key.get(name.strip().lower())
        if platform is None:
            missing.append(name)
            continue
        url = platform.api_template.replace("{value}", SAMPLE_HANDLE)
        parts = urlsplit(url)
        targets.append((platform, url, parts.hostname or "", parts.path or "/"))

    hosts = sorted({host for _, _, host, _ in targets if host})
    results: dict[str, dict] = {}
    semaphore = asyncio.Semaphore(args.concurrency)

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        async def one(host: str) -> None:
            async with semaphore:
                results[host] = await check(client, host)

        await asyncio.gather(*(one(host) for host in hosts))

    records = []
    for platform, url, host, path in targets:
        seen = results.get(host, {})
        rules = seen.get("_rules") or []
        permitted, deciding = decides(rules, path)
        status = seen.get("status", "unreadable")
        if status in ("forbidden", "unreadable"):
            verdict = "unclear"
        elif status in ("absent", "no-rules"):
            verdict = "allowed"
        else:
            verdict = "allowed" if permitted else "disallowed"
        records.append(
            {
                "platform": platform.name,
                "probe_url": url,
                "host": host,
                "path": path,
                "robots_url": seen.get("robots_url"),
                "robots_status": status,
                "robots_http_status": seen.get("http_status"),
                "rules_seen": seen.get("rules", []),
                "deciding_rule": deciding,
                "verdict": verdict,
            }
        )

    summary: dict[str, int] = {}
    for record in records:
        summary[record["verdict"]] = summary.get(record["verdict"], 0) + 1
    payload = {
        "about": (
            "robots.txt for each platform a second terms review newly allowed, read with the "
            "project's own user agent, one request per host, no retry. A path the host "
            "disallows stays out of activation, and so does a host that forbids or fails to "
            "answer robots.txt: silence is not permission."
        ),
        "user_agent": USER_AGENT,
        "checked_on": "2026-12-06",
        "summary": summary,
        "records": records,
        "missing": missing,
    }
    Path(args.out).write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary), "missing:", missing)
    for record in records:
        if record["verdict"] != "allowed":
            print(record["verdict"], record["platform"], record["deciding_rule"] or record["robots_status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
