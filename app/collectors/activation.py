"""Which verified platforms may become sources, and which may not.

The self-check answers "does this platform's detection work". It does not answer "may
we point the scanner at it", and those are two different questions about two different
things: one is our code, the other is someone else's server. The terms review in
``docs/policy-classes.json`` answers the second one per site, with three classes:

``allow``
    the site's own terms or robots policy permit automated fetching;
``deny``
    they forbid it, so the platform stays out however well its detection works;
``unknown``
    nobody has read terms that settle it, which is not permission.

A platform with no class at all was never reviewed. It stays out for the same reason an
unknown one does: silence is not permission. So activation is the intersection of two
sets, verified and allowed, and everything else is reported as excluded with the reason
that kept it out. Nothing here contacts a site; it only decides what the startup
registration may add.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping, Sequence

from app.collectors.models import Platform

#: The per-site terms classification, as reviewed. Absent means nothing is activatable.
ACTIVATION_POLICY = Path("docs/policy-classes.json")

#: What each candidate site's own robots.txt says about our request path, measured with
#: the project's user agent. Absent means the site was never asked, which is not permission.
ROBOTS_REVIEW = Path("docs/robots-review.json")

#: The classes that permit activation. Every other value, and a missing entry, refuses.
ALLOWED = "allow"


def read_classes(path: str | Path = ACTIVATION_POLICY) -> dict[str, str]:
    """The class each reviewed site got, keyed by lower-cased name."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    classes = data.get("classes") if isinstance(data, dict) else None
    if not isinstance(classes, dict):
        return {}
    return {str(name).strip().lower(): str(value) for name, value in classes.items()}


def read_robots(path: str | Path = ROBOTS_REVIEW) -> dict[str, str]:
    """The robots verdict each candidate site got, keyed by lower-cased platform name."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    records = data.get("records") if isinstance(data, dict) else None
    if not isinstance(records, list):
        return {}
    verdicts: dict[str, str] = {}
    for record in records:
        if isinstance(record, dict) and record.get("platform"):
            verdicts[str(record["platform"]).strip().lower()] = str(record.get("verdict", ""))
    return verdicts


def activation_plan(
    platforms: Sequence[Platform],
    verdicts: Mapping[str, str],
    classes: Mapping[str, str],
    robots: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """What activation would add, and why each remaining platform stays out.

    The counts are per platform object, not per distinct name: a name that appears
    twice in the catalog is two probes and is counted twice, which is what a run does.
    """
    verified = {str(name).strip().lower() for name, verdict in verdicts.items() if verdict == "verified"}
    robots = robots or {}
    activate: list[Platform] = []
    reasons: dict[str, list[str]] = {
        "deny": [],
        "unknown": [],
        "unreviewed": [],
        "unverified": [],
        "robots": [],
        "robots_unreviewed": [],
    }
    for platform in platforms:
        key = platform.name.strip().lower()
        if key not in verified:
            reasons["unverified"].append(platform.name)
        elif key not in classes:
            reasons["unreviewed"].append(platform.name)
        elif classes[key] != ALLOWED:
            reasons["deny" if classes[key] == "deny" else "unknown"].append(platform.name)
        elif key not in robots:
            # Never asked. The terms review said the site allows fetching in general; the
            # site's own robots.txt has not answered for this path, so it stays out.
            reasons["robots_unreviewed"].append(platform.name)
        elif robots[key] != "allowed":
            # Disallowed, forbidden or unreadable. A path the site disallows is not
            # requested, and silence about it is not permission either.
            reasons["robots"].append(platform.name)
        else:
            activate.append(platform)
    shipped = [platform for platform in platforms if platform.enabled_by_default]
    shipped_names = {platform.name for platform in shipped}
    added = [platform for platform in activate if platform.name not in shipped_names]
    return {
        "activate": tuple(activate),
        "added": tuple(added),
        "shipped": len(shipped),
        # What a run asks once activation is on: the shipped sources plus the added ones.
        "total": len(shipped) + len(added),
        "reasons": {key: tuple(names) for key, names in reasons.items()},
        "counts": {
            "verified": len(verified),
            "allowed": len(activate),
            "added": len(added),
            "deny": len(reasons["deny"]),
            "unknown": len(reasons["unknown"]),
            "unreviewed": len(reasons["unreviewed"]),
            "unverified": len(reasons["unverified"]),
            "robots": len(reasons["robots"]),
            "robots_unreviewed": len(reasons["robots_unreviewed"]),
        },
    }
