"""Convert tracehound's JSON/API site rules into TRACE platform definitions.

tracehound describes a platform as data: an ``api`` object whose rules say how to read
the answer (``found_if``, ``match_field`` + ``items_path``, ``not_found_status``,
``status_only``, ``found_if_absent``). TRACE describes it as a :class:`Platform` with a
closed set of response shapes (``json_object``, ``json_array``, ``json_null_field``,
``html_status``). This script is the bridge, and its job is to refuse rather than to
guess: every entry is either converted with a mapping that can be stated, or refused
with the reason, and the report says which.

Three things it will not do:

* It will not invent a policy URL, a policy note or a rate-limit note. Those are facts
  about a platform's terms that tracehound never recorded, so an entry that lacks them
  is written incomplete and reported as not loadable until someone fills them in.
* It will not convert "any 200 means the account exists". TRACE refuses that shape on
  purpose, and 16 of the 54 API definitions are exactly that shape.
* It will not approximate a path. TRACE's ``_dig`` follows mapping keys only, so a rule
  whose path carries a list index (``result.0.handle``) has no honest equivalent.

Usage:

    python3 scripts/convert_site_definitions.py --sites /path/to/sites.json \\
        --out-json catalog-candidates.json --out-report conversion-report.md
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

#: A path segment that is an array index rather than a mapping key.
INDEX = re.compile(r"^[0-9]+$")

#: The three facts TRACE requires about a platform's terms and this catalog never held.
POLICY_FIELDS = ("policy_url", "policy_note", "rate_limit_note")

CONVERTED = "converted"
NEEDS_PRIMITIVE = "needs a primitive TRACE does not have"
NEEDS_CAPTURE = "needs a captured existing/absent pair"
REFUSED = "refused"


@dataclass
class Outcome:
    """What happened to one definition."""

    name: str
    api: str
    rule: str
    status: str
    reason: str = ""
    definition: dict[str, Any] | None = None
    missing: list[str] = field(default_factory=list)
    group: str = ""


def _path_parts(path: str) -> list[str]:
    return [part for part in path.split(".") if part]


def _base_url(api_url: str) -> str:
    """The scheme and host of an API template, which is a fact and not a guess."""
    match = re.match(r"^(https?://[^/]+)", api_url)
    return match.group(1) if match else ""


def _entry(site: dict[str, Any], *, detection: str, identifier_path: tuple[str, ...],
           identifier_field: str, absent_statuses: Iterable[int] = ()) -> dict[str, Any]:
    api = site["api"]
    return {
        "name": site["name"],
        "category": site["cat"],
        "api_template": api["url"].replace("{u}", "{value}"),
        "profile_template": site["url"].replace("{u}", "{value}"),
        "base_url": _base_url(api["url"]),
        "detection": detection,
        "identifier_path": list(identifier_path),
        "identifier_field": identifier_field,
        "target_kinds": ["username"],
        "absent_http_statuses": list(absent_statuses),
        # TRACE requires these three and this catalog never recorded them. Left empty
        # on purpose: an invented policy URL would be evidence that does not exist.
        "policy_url": "",
        "policy_note": "",
        "rate_limit_note": "",
        "notes": "Converted from tracehound sites.json by scripts/convert_site_definitions.py.",
        "enabled_by_default": False,
    }


def classify(site: dict[str, Any]) -> Outcome:
    """Read one definition's rules and decide what can honestly be done with it."""
    api = site.get("api")
    if not api:
        return Outcome(site["name"], "", "(no api)", REFUSED,
                       "HTML definition: out of scope for this script (54 API definitions only).")
    rules = {key: value for key, value in api.items() if key != "url"}
    rule_text = json.dumps(rules, ensure_ascii=False) if rules else "(no rules: any 200 means found)"
    absent = tuple(api.get("not_found_status", ()))

    if not rules:
        return Outcome(
            site["name"], api["url"], rule_text, REFUSED,
            "No rule: the definition treats any HTTP 200 as an existing account. TRACE "
            "refuses a shape that cannot name the account, so there is nothing to convert.",
            group="no rule: any 200 means found",
        )

    if "status_only" in api:
        return Outcome(
            site["name"], api["url"], rule_text, NEEDS_CAPTURE,
            "The rule reads the status only, which maps onto html_status. TRACE refuses an "
            "html_status platform without a capture showing the status tells an existing "
            "account from a missing one, and that capture does not exist here.",
            missing=["status_discriminator_capture"],
            group="status_only: needs a capture",
        )

    if "found_if_absent" in api:
        return Outcome(
            site["name"], api["url"], rule_text, NEEDS_PRIMITIVE,
            "The rule says 'this field is absent, so the account exists'. None of TRACE's "
            "four shapes can express a field that has to be missing.",
            missing=["found_if_absent"],
            group="found_if_absent: no such shape",
        )

    if "match_field" in api:
        items_path = api.get("items_path", "items")
        if items_path == "":
            # A single object that names the account: TRACE reads this directly.
            entry = _entry(site, detection="json_object", identifier_path=(),
                           identifier_field=api["match_field"], absent_statuses=absent)
            return Outcome(site["name"], api["url"], rule_text, CONVERTED,
                           f"a single record, identifier_field='{api['match_field']}'",
                           definition=entry)
        return Outcome(
            site["name"], api["url"], rule_text, NEEDS_PRIMITIVE,
            f"The rule matches inside the list at '{items_path}'. TRACE's json_array reads a "
            "bare list and its record_wrapper is applied to objects only, so a wrapped list "
            "has no equivalent.",
            missing=["record_wrapper for arrays"],
            group="match_field inside a wrapped list",
        )

    if "found_if" in api:
        path = api["found_if"]
        parts = _path_parts(path)
        if not parts:
            return Outcome(
                site["name"], api["url"], rule_text, REFUSED,
                "The rule tests the whole body for truthiness. That is not an identifier, so "
                "there is no field for TRACE to compare the handle with.",
                group="found_if on the whole body",
            )
        if any(INDEX.match(part) for part in parts):
            return Outcome(
                site["name"], api["url"], rule_text, NEEDS_PRIMITIVE,
                f"The path '{path}' carries a list index. TRACE's _dig follows mapping keys "
                "only, so this path cannot be expressed as identifier_path.",
                missing=["list indices in identifier_path"],
                group="found_if path with a list index",
            )
        last = parts[-1]
        entry = _entry(site, detection="json_object", identifier_path=tuple(parts[:-1]),
                       identifier_field=last, absent_statuses=absent)
        return Outcome(
            site["name"], api["url"], rule_text, CONVERTED,
            f"identifier_path={parts[:-1]}, identifier_field='{last}'",
            definition=entry,
        )

    if set(rules) <= {"not_found_status"}:
        return Outcome(
            site["name"], api["url"], rule_text, REFUSED,
            "The rule names only the statuses that mean absent, and never says what means "
            "present, so what is left is 'any other status means found' - a 200 on an error "
            "page included.",
            group="not_found_status alone: found is undefined",
        )

    return Outcome(site["name"], api["url"], rule_text, REFUSED,
                   "No rule this script knows how to read.", group="unrecognised rule")


def build(sites: list[dict[str, Any]]) -> tuple[list[Outcome], dict[str, Any], int]:
    """Classify the API definitions, and count the HTML ones this script does not touch."""
    html = sum(1 for site in sites if not site.get("api"))
    outcomes = [classify(site) for site in sites if site.get("api")]
    definitions = [outcome.definition for outcome in outcomes if outcome.definition]
    payload = {
        "_comment": (
            "Candidates converted from tracehound's catalog. Every entry is a candidate: "
            "TRACE's self-check decides whether it may be enabled. Entries carry an empty "
            "policy_url/policy_note/rate_limit_note because this catalog never recorded "
            "them, so a loader that requires them will refuse every entry until they are "
            "filled in from the platform's own terms."
        ),
        "platforms": definitions,
    }
    return outcomes, payload, html


def _counts(outcomes: list[Outcome]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for outcome in outcomes:
        counts[outcome.status] = counts.get(outcome.status, 0) + 1
    return counts


def report(outcomes: list[Outcome], payload: dict[str, Any], html: int) -> str:
    counts = _counts(outcomes)
    converted = [outcome for outcome in outcomes if outcome.status == CONVERTED]
    blocked = [outcome for outcome in outcomes if outcome.status != CONVERTED]
    lines = [
        "# Conversion report: tracehound API definitions to TRACE platforms",
        "",
        f"Read from `sites.json`: **{len(outcomes) + html}** active definitions, of which "
        f"**{len(outcomes)}** talk to a JSON API and **{html}** read an HTML page. This script "
        "covers the API ones; the HTML ones are a separate job and are not counted below.",
        "",
        "| Outcome | Count |",
        "|---|---|",
        f"| converted | {counts.get(CONVERTED, 0)} |",
        f"| {NEEDS_PRIMITIVE} | {counts.get(NEEDS_PRIMITIVE, 0)} |",
        f"| {NEEDS_CAPTURE} | {counts.get(NEEDS_CAPTURE, 0)} |",
        f"| {REFUSED} | {counts.get(REFUSED, 0)} |",
        f"| **total API definitions** | **{len(outcomes)}** |",
        "",
        "## Converted",
        "",
        "| Definition | Rule | How it maps |",
        "|---|---|---|",
    ]
    for outcome in converted:
        rule = outcome.rule.replace("|", "\\|")
        reason = outcome.reason.replace("|", "\\|")
        lines.append(f"| {outcome.name} | `{rule}` | {reason} |")
    lines += ["", "## Refused or blocked", "", "| Definition | Rule | Outcome | Why |", "|---|---|---|---|"]
    for outcome in blocked:
        rule = outcome.rule.replace("|", "\\|")
        reason = outcome.reason.replace("|", "\\|")
        lines.append(f"| {outcome.name} | `{rule}` | {outcome.status} | {reason} |")
    lines += ["", "## What the converted entries still need", ""]
    if converted:
        lines.append(
            f"All {len(converted)} converted entries carry empty `policy_url`, `policy_note` and "
            "`rate_limit_note`. Those are facts about each platform's terms and tracehound never "
            "recorded them, so they are empty rather than invented. A loader that requires them "
            "will refuse every entry until they are filled in from the platform's own terms."
        )
        lines.append("")
        lines.append(
            "They are also **candidates**: TRACE enables a platform only after a capture shows "
            "one handle that exists and one that cannot. Where tracehound's rule asks whether a "
            "field is present and TRACE requires it to equal the handle, that capture is what "
            "settles it, and a field that does not carry the handle simply never gets enabled."
        )
    else:
        lines.append("Nothing was converted.")
    lines += ["", "## Blocked, grouped by what would unblock them", ""]
    groups: dict[str, list[str]] = {}
    for outcome in blocked:
        key = outcome.group or outcome.status
        groups.setdefault(key, []).append(outcome.name)
    for key in sorted(groups):
        lines.append(f"- **{key}** ({len(groups[key])}): {', '.join(groups[key])}")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sites", required=True, help="path to tracehound's sites.json")
    parser.add_argument("--out-json", default="catalog-candidates.json")
    parser.add_argument("--out-report", default="conversion-report.md")
    args = parser.parse_args()

    payload_in = json.loads(Path(args.sites).read_text(encoding="utf-8"))
    sites = payload_in["sites"] if isinstance(payload_in, dict) else payload_in
    active = [site for site in sites if not site.get("quarantined")]
    outcomes, payload, html = build(active)
    Path(args.out_json).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    Path(args.out_report).write_text(report(outcomes, payload, html) + "\n", encoding="utf-8")
    counts = _counts(outcomes)
    print(f"read {len(active)} active definitions ({len(outcomes)} API, {html} HTML)")
    for status, count in sorted(counts.items()):
        print(f"  {status}: {count}")


if __name__ == "__main__":
    main()
