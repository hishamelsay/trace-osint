"""Ask every catalog fixture live, and report what the catalog no longer gets right.

This is the opt-in half of the self-check: it contacts the real platforms, so it is
not part of a normal test run. It uses the engine's own request manager, which means
the network policy, the per-host limits and the timeouts are the ones production
uses, and it writes its report where the health endpoint reads it.

    .venv/bin/python scripts/selfcheck.py              # every platform with a fixture
    .venv/bin/python scripts/selfcheck.py --tier 1     # only the platforms that would be tier 1
    .venv/bin/python scripts/selfcheck.py --json       # the whole report on stdout

The exit code is 0 only when every platform that was checked verified clean, so a
deployment script can gate on it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from urllib.parse import urlsplit

from app.collectors.fixtures import STALE_AFTER_DAYS, tier_for, today_utc
from app.collectors.platforms import PLATFORMS
from app.collectors.registry import CollectorRegistry
from app.collectors.selfcheck import DEFAULT_REPORT_PATH, run_self_check, write_report
from app.core.config import Settings
from app.engine.request_manager import build_request_manager


def catalog_hosts() -> frozenset[str]:
    """The hosts the catalog's platforms live on, for the network policy."""
    hosts: set[str] = set()
    for platform in PLATFORMS:
        host = urlsplit(platform.base_url).hostname
        if host:
            hosts.add(host)
    return frozenset(hosts)


def select(tier: int | None) -> list[str]:
    """The platforms to check: all with a fixture, or one tier of them.

    The tier is computed as it would be *if this check passes*, which is the useful
    reading for a selection: "check the platforms that would be tier 1".
    """
    registry = CollectorRegistry.default()
    names: list[str] = []
    for platform in PLATFORMS:
        if tier is None:
            names.append(platform.name)
            continue
        computed = tier_for(
            platform.name,
            enabled_by_default=platform.enabled_by_default,
            verified=True,
            today=today_utc(),
        )
        if computed == tier:
            names.append(platform.name)
    return [name for name in names if registry.get(name) is not None]


def print_report(report) -> None:  # type: ignore[no-untyped-def]
    """A table an operator can read, and the one-line health figure."""
    print(f"self-check at {report.checked_at}")
    print(f"{'platform':<12} {'verdict':<10} {'tier':<5} {'age':<5} checks")
    for verdict in report.verdicts:
        checks = ", ".join(
            f"{check.handle}: {check.observed} (expected {check.expected})"
            for check in verdict.checks
        ) or "-"
        age = "-" if verdict.fixture_age_days is None else str(verdict.fixture_age_days)
        print(f"{verdict.platform:<12} {verdict.verdict:<10} {verdict.tier:<5} {age:<5} {checks}")
        if verdict.verdict in {"failed", "blocked"}:
            print(f"    {verdict.reason}")
    print()
    print(report.sentence())
    if not report.green:
        print(
            "\nNot green: the platforms above did not verify. Their rules stay out of the "
            f"verified tier until a later self-check confirms them (stale after "
            f"{STALE_AFTER_DAYS} days)."
        )


async def run(args: argparse.Namespace) -> int:
    settings = Settings(_env_file=None)
    names = select(args.tier)
    if not names:
        print("no platform matches that selection", file=sys.stderr)
        return 2
    manager = build_request_manager(settings=settings, registry_hosts=catalog_hosts())
    try:
        report = await run_self_check(fetcher=manager, platforms=names)
    finally:
        await manager.aclose()
    path = write_report(args.report, report)
    if args.json:
        print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
    else:
        print_report(report)
        print(f"\nreport written to {path}")
    return 0 if report.green else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tier", type=int, default=None, help="check only this catalog tier")
    parser.add_argument("--report", default=DEFAULT_REPORT_PATH, help="where to write the report")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
