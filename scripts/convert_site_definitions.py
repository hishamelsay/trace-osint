"""Convert tracehound's JSON/API site rules into TRACE platform definitions.

tracehound describes a platform as data: an ``api`` object whose rules say how to read
the answer (``found_if``, ``match_field`` + ``items_path``, ``not_found_status``,
``status_only``, ``found_if_absent``). TRACE describes it as a :class:`Platform` with a
closed set of response shapes. This script is the bridge, and its job is to refuse
rather than to guess.

What it will not do:

* It will not invent a policy URL, a policy note or a rate-limit note. Those are facts
  about a platform's terms, so they come from ``--facts`` (a file that records the page
  each one was read from) or stay empty and the entry is reported as not loadable.
* It will not convert a platform whose terms forbid automated access. The facts file
  says so, and the definition is refused with the terms page cited.
* It will not approximate a path. Every path is either expressible in TRACE's shape
  vocabulary or the definition is refused with the reason.

Usage:

    python3 scripts/convert_site_definitions.py --sites /path/to/sites.json \\
        --facts docs/platform-facts.json --out-json docs/catalog-candidates.json \\
        --out-report docs/conversion-report.md
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

#: A path segment that names a list position rather than a mapping key.
INDEX = re.compile(r"^[0-9]+$")

#: The three facts TRACE requires about a platform's terms.
POLICY_FIELDS = ("policy_url", "policy_note", "rate_limit_note")

CONVERTED = "converted"
NEEDS_PRIMITIVE = "needs a shape TRACE does not have"
NEEDS_CAPTURE = "needs a captured existing/absent pair"
NEEDS_FACTS = "needs a fact this catalog does not hold"
REFUSED = "refused"
PROHIBITED = "refused: the terms forbid automated access"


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


def _facts_for(name: str, facts: dict[str, Any]) -> dict[str, Any]:
    """The recorded facts for one platform, from its own entry or its family's."""
    platforms = {key.casefold(): value for key, value in facts.get("platforms", {}).items()}
    if name.casefold() in platforms:
        return platforms[name.casefold()]
    for family in facts.get("families", []):
        if name in family.get("names", []):
            return family
    return {}


def _entry(site: dict[str, Any], facts: dict[str, Any], **shape: Any) -> dict[str, Any]:
    """One TRACE platform declaration, with the facts that only a person can supply."""
    api = site["api"]
    entry: dict[str, Any] = {
        "name": site["name"],
        "category": site["cat"],
        "api_template": api["url"].replace("{u}", "{value}"),
        "profile_template": site["url"].replace("{u}", "{value}"),
        "base_url": _base_url(api["url"]),
        "target_kinds": ["username"],
        "absent_http_statuses": list(api.get("not_found_status", ())),
        # Required by TRACE and never recorded in this catalog: empty rather than
        # invented, which is why a loader refuses an entry until they are filled.
        "policy_url": facts.get("policy_url", ""),
        "policy_note": facts.get("policy_note", ""),
        "rate_limit_note": facts.get("rate_limit_note", ""),
        "notes": "Converted from tracehound sites.json by scripts/convert_site_definitions.py.",
        "enabled_by_default": False,
    }
    entry.update(shape)
    return entry


def classify(site: dict[str, Any], facts: dict[str, Any]) -> Outcome:
    """Read one definition's rules and decide what can honestly be done with it."""
    api = site.get("api")
    if not api:
        return Outcome(site["name"], "", "(no api)", REFUSED,
                       "HTML definition: out of scope for this script (54 API definitions only).")
    rules = {key: value for key, value in api.items() if key != "url"}
    rule_text = json.dumps(rules, ensure_ascii=False) if rules else "(no rules: any 200 means found)"
    absent = tuple(api.get("not_found_status", ()))

    if facts.get("automated_access") == "prohibited":
        return Outcome(
            site["name"], api["url"], rule_text, PROHIBITED,
            f"The platform's terms forbid automated access ({facts.get('policy_url', '')}), so "
            "the definition is not converted: a checker that calls it would be built on a "
            "prohibition rather than on permission.",
            group="terms forbid automated access",
        )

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
        marker = _path_parts(api["found_if_absent"])
        identifier_path = list(facts.get("identifier_path", []))
        identifier_field = facts.get("identifier_field", "")
        if not identifier_field:
            return Outcome(
                site["name"], api["url"], rule_text, NEEDS_FACTS,
                f"The rule reads the marker at '{api['found_if_absent']}', which TRACE now has as "
                "json_absent_marker. The record itself has to name the handle too, and this "
                "catalog never recorded which field carries it.",
                missing=["identifier_field for the record"],
                group="found_if_absent: the record's own name field",
            )
        entry = _entry(
            site, facts,
            detection="json_absent_marker",
            identifier_path=identifier_path,
            identifier_field=identifier_field,
            absent_marker_path=marker,
        )
        return Outcome(site["name"], api["url"], rule_text, CONVERTED,
                       f"absent_marker_path={marker}, identifier_path={identifier_path}, "
                       f"identifier_field='{identifier_field}'",
                       definition=entry)

    if "match_field" in api:
        items_path = api.get("items_path", "items")
        if items_path == "":
            entry = _entry(site, facts, detection="json_object", identifier_path=(),
                           identifier_field=api["match_field"])
            return Outcome(site["name"], api["url"], rule_text, CONVERTED,
                           f"a single record, identifier_field='{api['match_field']}'",
                           definition=entry)
        entry = _entry(
            site, facts,
            detection="json_array",
            record_wrapper=_path_parts(items_path),
            identifier_field=api["match_field"],
            scan_all_records=True,
        )
        return Outcome(site["name"], api["url"], rule_text, CONVERTED,
                       f"json_array with record_wrapper={_path_parts(items_path)}, "
                       f"identifier_field='{api['match_field']}'",
                       definition=entry)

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
        last = parts[-1]
        entry = _entry(site, facts, detection="json_object",
                       identifier_path=parts[:-1], identifier_field=last)
        return Outcome(site["name"], api["url"], rule_text, CONVERTED,
                       f"identifier_path={parts[:-1]}, identifier_field='{last}'",
                       definition=entry)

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


def build(sites: list[dict[str, Any]], facts: dict[str, Any]) -> tuple[list[Outcome], dict[str, Any], int]:
    """Classify the API definitions, and count the HTML ones this script does not touch."""
    html = sum(1 for site in sites if not site.get("api"))
    outcomes = [classify(site, _facts_for(site["name"], facts)) for site in sites if site.get("api")]
    definitions = [outcome.definition for outcome in outcomes if outcome.definition]
    payload = {
        "_comment": (
            "Candidates converted from tracehound's catalog. Every entry is a candidate: "
            "TRACE's self-check decides whether it may be enabled. An entry whose "
            "policy_url, policy_note or rate_limit_note is empty is refused by the loader "
            "until someone fills it in from the platform's own terms."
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
    loadable = [
        entry for entry in payload["platforms"]
        if all(entry.get(name) for name in POLICY_FIELDS)
    ]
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
        f"| of those, complete enough to load today | {len(loadable)} |",
        f"| {NEEDS_FACTS} | {counts.get(NEEDS_FACTS, 0)} |",
        f"| {NEEDS_CAPTURE} | {counts.get(NEEDS_CAPTURE, 0)} |",
        f"| {PROHIBITED} | {counts.get(PROHIBITED, 0)} |",
        f"| {REFUSED} | {counts.get(REFUSED, 0)} |",
        f"| **total API definitions** | **{len(outcomes)}** |",
        "",
        "## Converted",
        "",
        "| Definition | Rule | How it maps | Loadable |",
        "|---|---|---|---|",
    ]
    for outcome in converted:
        rule = outcome.rule.replace("|", "\\|")
        reason = outcome.reason.replace("|", "\\|")
        complete = outcome.definition is not None and all(
            outcome.definition.get(name) for name in POLICY_FIELDS
        )
        lines.append(f"| {outcome.name} | `{rule}` | {reason} | {'yes' if complete else 'not yet'} |")
    lines += ["", "## Refused or blocked", "", "| Definition | Rule | Outcome | Why |", "|---|---|---|---|"]
    for outcome in blocked:
        rule = outcome.rule.replace("|", "\\|")
        reason = outcome.reason.replace("|", "\\|")
        lines.append(f"| {outcome.name} | `{rule}` | {outcome.status} | {reason} |")
    lines += ["", "## What a converted entry still needs", ""]
    if converted:
        pending = [outcome.name for outcome in converted if outcome.definition and not all(
            outcome.definition.get(name) for name in POLICY_FIELDS
        )]
        lines.append(
            f"TRACE requires `policy_url`, `policy_note` and `rate_limit_note` on every "
            f"platform. {len(loadable)} of {len(converted)} converted entries carry all three, "
            "each read from the page recorded in `docs/platform-facts.json`. The rest carry "
            "them empty on purpose, because no page was read for them: "
            + (", ".join(pending) if pending else "none")
            + ". A loader refuses an entry until they are filled in."
        )
        lines.append("")
        lines.append(
            "Every converted entry is a **candidate**: TRACE enables a platform only after a "
            "capture shows one handle that exists and one that cannot, which is also what "
            "settles the one semantic difference - tracehound asks whether a field is present, "
            "TRACE additionally requires it to equal the handle, so a record naming a different "
            "account comes back unknown instead of found."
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
    parser.add_argument("--facts", default="", help="path to the recorded platform facts")
    parser.add_argument("--out-json", default="catalog-candidates.json")
    parser.add_argument("--out-report", default="conversion-report.md")
    args = parser.parse_args()

    payload_in = json.loads(Path(args.sites).read_text(encoding="utf-8"))
    sites = payload_in["sites"] if isinstance(payload_in, dict) else payload_in
    facts = json.loads(Path(args.facts).read_text(encoding="utf-8")) if args.facts else {}
    active = [site for site in sites if not site.get("quarantined")]
    outcomes, payload, html = build(active, facts)
    Path(args.out_json).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    Path(args.out_report).write_text(report(outcomes, payload, html) + "\n", encoding="utf-8")
    counts = _counts(outcomes)
    print(f"read {len(active)} active definitions ({len(outcomes)} API, {html} HTML)")
    for status, count in sorted(counts.items()):
        print(f"  {status}: {count}")
    loadable = sum(
        1 for entry in payload["platforms"] if all(entry.get(name) for name in POLICY_FIELDS)
    )
    print(f"  complete enough to load: {loadable}")


if __name__ == "__main__":
    main()
