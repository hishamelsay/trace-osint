"""Derive each wave-2 candidate's tier from the probes, and write the verdict list.

The tier is computed here, from the recorded bodies, not read from the packs' own
labels: a pack's opinion is evidence to check, not a conclusion to copy. The policy
is the one the review set:

* **Tier A** - the platform distinguishes an absent account, its absent body is a
  shape that can be pinned (JSON media type, a known status, a fixed set of leaf
  paths), a bogus route under the same API prefix answers something different, and
  the existing record names the identifier that was asked about. The last part is
  what ties the absent shape to an account: without it, a pinned body could be
  describing anything. It is read from the full existing body captured in
  ``existing-bodies.json``, not from the truncated snippet in ``candidates.json``,
  because the field that names the account can sit past the 2000th byte.
* **Tier B** - the platform distinguishes by status or media type but the absent body
  is HTML with no stable JSON shape, and the bogus route differs. Admitted, but its
  absence is an indicator, and the reason is recorded.
* **Tier C** - a bogus route answers the same body as a missing account. Admitted
  only with the shared-with-route flag, at indicator confidence.
* **Excluded** - blocked, indistinguishable, no clean pair, or a signal that is only a
  page title or a redirect. The observed response is kept in the row so a reviewer can
  see why.

Writes ``phase3-evidence/phase35/candidate-verdicts.json`` and
``CANDIDATE_VERDICTS.md``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qsl, urlsplit

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "phase3-evidence" / "phase35"
SOURCE = OUT / "candidates.json"

#: Full existing-account bodies, re-captured because the snippets in candidates.json
#: stop at 2000 bytes. Absent means the identifier check cannot be decided and the
#: platform cannot be tier A.
BODIES = OUT / "existing-bodies.json"

#: Route controls re-captured with the construction the rule states, beside a fresh
#: absent answer so the two are compared as a pair.
ROUTES = OUT / "route-probes.json"

#: The bogus segment the documented construction appends.
BOGUS_SEGMENT = "zz-no-such-route-48129"

#: Where the probed identifier sits in an existing-probe URL: a query parameter, or
#: the path segment after one of these words.
IDENTIFIER_PARAMS = ("actor", "acct", "username", "usernames", "handles", "url", "login")
IDENTIFIER_SEGMENTS = (
    "users",
    "user",
    "profiles",
    "profile",
    "player",
    "workspaces",
    "workspace",
    "accounts",
    "account",
)

#: Already in the catalog: their evidence is checked, not their admission.
IN_CATALOG = {
    "github",
    "gitlab",
    "codeberg",
    "reddit",
    "hackernews",
    "keybase",
    "devto",
    "dockerhub",
    "mastodon",
    "mastodon.social",
    "chesscom",
    "chess.com",
    "lichess",
    "mixcloud",
    "gitea",
}

#: Platforms whose only signal is a page title or a redirect. Not admitted, whatever
#: the pack's own label says.
TITLE_OR_REDIRECT_ONLY = {"substack", "threads", "telegram", "roblox", "steam"}

#: Objections recorded when a platform was excluded before wave 2, and the answer
#: wave 2 has for each. A platform whose objection is not answered here is held,
#: whatever its probes say: a class change with no recorded reason is the thing this
#: table exists to prevent.
CARRIED_OBJECTIONS: dict[str, str] = {
    "codeforces": (
        "Phase 3.2 held this because an absent handle is answered with HTTP 400 and "
        "status FAILED, so absence could not be separated from a malformed request. Wave 2 "
        "answers it: the 400 body carries $.comment = 'handles: User with handle <handle> "
        "not found', which names the handle that was asked about and is not the comment a "
        "malformed request gets. The detection rests on that comment string, so any other "
        "400 answer is UNKNOWN, never an absence."
    ),
    "bitbucket": (
        "Phase 3.2 held this because the known-account probe did not resolve, leaving the "
        "endpoint unverified. Wave 2 verified the workspaces endpoint, which answers about "
        "workspace slugs, not about user accounts; the users endpoint answers 404 with only "
        "the identifier echoed for both a real slug and an absent one, so no positive "
        "control was available for a username (captured 2026-12-05). The objection is not "
        "answered: the class change had no evidence behind it, so the platform is held."
    ),
}

#: Objections that wave 2 does not answer. These are held regardless of their probes.
UNANSWERED_OBJECTIONS: frozenset[str] = frozenset({"bitbucket"})

#: Keyed by a numeric id rather than a handle: admitting one means the catalog has to
#: declare the numeric kind, and the planning layer has to route only numeric targets
#: to it.
NUMERIC_ID = {"stackoverflow", "superuser", "serverfault"}


def _status(probe: dict[str, Any] | None) -> Any:
    return (probe or {}).get("status")


def _media(probe: dict[str, Any] | None) -> str:
    return ((probe or {}).get("content_type") or "").split(";")[0].strip().casefold()


def _shape(row: dict[str, Any]) -> dict[str, Any]:
    shape = row.get("absent_shape") or {}
    if not isinstance(shape, dict):
        return {}
    return shape


def _is_json_shape(shape: dict[str, Any]) -> bool:
    family = str(shape.get("content_type_family") or "").casefold()
    if "json" in family:
        return True
    return bool(shape.get("body_is_json"))


def _leaf_paths(shape: dict[str, Any]) -> dict[str, Any]:
    paths = shape.get("leaf_paths")
    return paths if isinstance(paths, dict) and paths else {}


def _probed_identifier(url: str) -> tuple[str | None, str]:
    """The identifier the existing probe asked about, and where it was read from."""
    parts = urlsplit(url)
    if parts.query:
        query = dict(parse_qsl(parts.query))
        for key in IDENTIFIER_PARAMS:
            if key in query:
                return query[key], f"?{key}="
    segments = [segment for segment in parts.path.split("/") if segment]
    for index, segment in enumerate(segments):
        if segment.casefold() in IDENTIFIER_SEGMENTS and index + 1 < len(segments):
            value = segments[index + 1]
            return (value[:-5] if value.endswith(".json") else value), f"/{segment}/"
    if segments:
        last = segments[-1]
        return (last[:-5] if last.endswith(".json") else last), "last path segment"
    return None, "no identifier in the URL"


def _leaves(node: Any, path: str = "$") -> Iterator[tuple[str, Any]]:
    """Every leaf of a parsed body with the path that reaches it."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _leaves(value, f"{path}.{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _leaves(value, f"{path}[{index}]")
    else:
        yield path, node


def _names_identifier(body: str | None, identifier: str | None) -> tuple[bool, str | None]:
    """Whether the recorded body carries the probed identifier as a value, and where.

    The comparison is case-insensitive and covers numbers, because a platform keyed
    by a numeric id answers with the id as a number (``"user_id": 22656``), and that
    number is the identifier the probe asked about.
    """
    if not body or not identifier:
        return False, None
    try:
        document = json.loads(body)
    except ValueError:
        return False, None
    for path, value in _leaves(document):
        if isinstance(value, bool):
            continue
        if str(value).casefold() == identifier.casefold():
            return True, path
    return False, None


def _normalise_body(text: str | None, *replacements: str | None) -> str:
    """A body with the identifiers blanked out, so two answers can be compared."""
    if not text:
        return ""
    for value in replacements:
        if value:
            text = text.replace(value, "<ID>")
    return re.sub(r"\s+", " ", text).strip()


def route_matches_absent(entry: dict[str, Any]) -> bool | None:
    """Does a bogus route answer the way a missing account does?

    Same status and same media type is the first half. For a JSON answer the body
    has to match too, with the identifiers blanked: ``{"detail": "Not Found"}`` for
    both means the shape cannot tell an absence from a wrong URL. For a page, two
    404s of the same type are the same answer - a page is not a shape, and the bytes
    differ for reasons that have nothing to do with the account.
    """
    route = entry.get("route") or {}
    absent = entry.get("absent") or {}
    if route.get("status") is None or absent.get("status") is None:
        return None
    if route["status"] != absent["status"]:
        return False
    route_type = (route.get("content_type") or "").split(";")[0].strip().casefold()
    absent_type = (absent.get("content_type") or "").split(";")[0].strip().casefold()
    if route_type != absent_type:
        return False
    if "json" not in route_type:
        return True
    absent_url = entry.get("absent_url") or ""
    absent_handle = absent_url.rstrip("/").split("/")[-1].split("?")[0].split("=")[-1]
    return _normalise_body(
        route.get("body"), absent_handle, BOGUS_SEGMENT
    ) == _normalise_body(absent.get("body"), absent_handle, BOGUS_SEGMENT)


def load_routes() -> dict[str, dict[str, Any]]:
    """The re-captured route controls, by platform, or an empty map."""
    if not ROUTES.exists():
        return {}
    payload = json.loads(ROUTES.read_text())
    return {row["platform"]: row for row in payload.get("rows", [])}


def route_control(row: dict[str, Any], routes: dict[str, dict[str, Any]]) -> tuple[bool, str]:
    """(does the bogus route answer like an absent account, how the control was built).

    A re-captured control is preferred: the recorded ones came from packs that
    renamed a path segment instead of appending one, which answers a different
    question - whether the endpoint is registered rather than whether the absence
    answer is specific to the account.
    """
    fresh = routes.get(row["platform"])
    if fresh is not None:
        matches = route_matches_absent(fresh)
        if matches is not None:
            return matches, (
                "re-captured with the documented construction: the existing path plus "
                f"'{BOGUS_SEGMENT}', query dropped (route-probes.json)"
            )
    recorded = bool(row.get("route_matches_absent"))
    if (row.get("route_probe") or {}).get("url"):
        return recorded, "the pack's probe, which renamed a path segment instead of appending one"
    return recorded, "no route probe was recorded"


def load_bodies() -> dict[str, dict[str, Any]]:
    """The re-captured existing bodies, by platform, or an empty map."""
    if not BODIES.exists():
        return {}
    payload = json.loads(BODIES.read_text())
    return {row["platform"]: row for row in payload.get("rows", [])}


def identifier_check(
    row: dict[str, Any], bodies: dict[str, dict[str, Any]]
) -> tuple[bool | None, str]:
    """Does the existing record name the identifier that was probed?

    Returns ``(True, path)`` when a leaf of the recorded existing body equals the
    identifier, ``(None, why)`` when the question cannot be answered from the
    recorded evidence. Tier A cannot be granted on an unanswered question.
    """
    identifier, source = _probed_identifier(row["existing_probe"].get("url") or "")
    if not identifier:
        return None, f"no identifier could be read from the probe URL ({source})"
    body = (bodies.get(row["platform"]) or {}).get("body")
    if not body:
        return None, (
            "no full existing body was captured for this platform, and the recorded "
            "snippet is truncated"
        )
    found, path = _names_identifier(body, identifier)
    if not found:
        return None, (
            f"the captured existing body does not carry {identifier!r} as a value at any path"
        )
    return True, f"{path} = {identifier!r} (identifier read from {source})"


def classify(
    row: dict[str, Any],
    bodies: dict[str, dict[str, Any]] | None = None,
    routes: dict[str, dict[str, Any]] | None = None,
) -> tuple[str, str]:
    """Return (tier, reason) for one candidate, from the probes alone.

    ``bodies`` carries the re-captured existing bodies. Without them the identifier
    check cannot be decided, and a platform that would otherwise be tier A is
    excluded rather than admitted on a shape nobody tied to an account.
    """
    name = row["platform"]
    if not row["distinguishes"]:
        return "excluded", (
            row.get("pack_reason")
            or "the existing and the absent probe are not distinguishable"
        )
    if name in UNANSWERED_OBJECTIONS:
        return "excluded", CARRIED_OBJECTIONS[name]
    if name in TITLE_OR_REDIRECT_ONLY:
        return "excluded", (
            "the only signal is a page title or a redirect; that is not an existence signal"
        )
    matches, construction = route_control(row, routes or {})
    if matches:
        return "C", (
            "a bogus route under the same API prefix answers the same body as a missing "
            f"account, so the shape cannot tell an absence from a wrong URL ({construction})"
        )
    shape = _shape(row)
    if _is_json_shape(shape) and _leaf_paths(shape):
        names, path = identifier_check(row, bodies or {})
        if names is None:
            return "excluded", (
                "the absent body is a pinnable JSON shape, but the existing record cannot "
                "be shown to name the identifier that was probed, so the shape is not tied "
                f"to an account: {path}"
            )
        reason = (
            "the absent body is a pinnable JSON shape, the bogus route differs, and the "
            f"existing record names the identifier at {path}"
        )
        if name in NUMERIC_ID:
            reason += "; keyed by a numeric id, not a handle"
        return "A", reason
    if _status(row.get("absent_probe")) is not None and _status(
        row.get("absent_probe")
    ) != _status(row.get("existing_probe")):
        return "B", (
            "the platform distinguishes by status but the absent body is HTML with no "
            "stable JSON shape, and the bogus route differs; the absence is an indicator"
        )
    return "excluded", "no clean pair: the status does not separate the two answers"


def main() -> int:
    payload = json.loads(SOURCE.read_text())
    bodies = load_bodies()
    routes = load_routes()
    verdicts = []
    for row in payload["rows"]:
        tier, reason = classify(row, bodies, routes)
        matches_absent, construction = route_control(row, routes)
        identifier, identifier_source = _probed_identifier(
            row["existing_probe"].get("url") or ""
        )
        names, identifier_path = (
            identifier_check(row, bodies)
            if tier == "A"
            else (None, "not applicable: this tier does not claim a named record")
        )
        verdicts.append(
            {
                "platform": row["platform"],
                "tier": tier,
                "reason": reason,
                "in_catalog": row["platform"] in IN_CATALOG,
                "numeric_id": row["platform"] in NUMERIC_ID,
                "carried_objection": CARRIED_OBJECTIONS.get(row["platform"]),
                "existing_identifier": identifier,
                "existing_identifier_source": identifier_source,
                "existing_names_identifier": names,
                "existing_identifier_path": identifier_path,
                "distinguishes": row["distinguishes"],
                "existing": {
                    "url": row["existing_probe"].get("url"),
                    "status": row["existing_probe"].get("status"),
                    "content_type": row["existing_probe"].get("content_type"),
                },
                "absent": {
                    "url": row["absent_probe"].get("url"),
                    "status": row["absent_probe"].get("status"),
                    "content_type": row["absent_probe"].get("content_type"),
                },
                "route": {
                    "url": (row.get("route_probe") or {}).get("url"),
                    "status": (row.get("route_probe") or {}).get("status"),
                    "content_type": (row.get("route_probe") or {}).get("content_type"),
                },
                "route_matches_absent": matches_absent,
                "route_control_construction": construction,
                "absent_shape": row.get("absent_shape"),
                "observed": (row["absent_probe"].get("body_snippet") or "")[:300],
            }
        )
    verdicts.sort(key=lambda v: ({"A": 0, "B": 1, "C": 2}.get(v["tier"], 3), v["platform"]))
    (OUT / "candidate-verdicts.json").write_text(
        json.dumps({"source": str(SOURCE), "verdicts": verdicts}, indent=2) + "\n",
        encoding="utf-8",
    )

    counts = {
        tier: sum(1 for v in verdicts if v["tier"] == tier) for tier in ("A", "B", "C", "excluded")
    }
    new = {
        tier: [v["platform"] for v in verdicts if v["tier"] == tier and not v["in_catalog"]]
        for tier in ("A", "B", "C")
    }
    lines = [
        "# Wave-2 candidate verdicts",
        "",
        "Derived by `scripts/build_wave_verdicts.py` from the merged probes in",
        "`candidates.json` - the packs' own labels are not copied, the tier is computed",
        "from the recorded bodies.",
        "",
        "The route control is the one the rule states - the existing path plus a bogus",
        "segment, query dropped - for every platform where it was re-captured, because the",
        "recorded pack probes renamed a path segment instead of appending one, which answers",
        "whether the endpoint is registered rather than whether the absence answer belongs to",
        "the account. `route-probes.json` records those re-captures beside a fresh absent",
        "answer, and each row below says which construction its control used.",
        "",
        "A tier-A platform also has to show that its existing record names the identifier",
        "that was probed, because that is what ties the pinned absent shape to an account.",
        "The check reads the full existing body from `existing-bodies.json`, re-captured",
        "on 2026-12-05: the snippets in `candidates.json` stop at 2000 bytes, which is not",
        "always enough to reach the field that names the account.",
        "",
        f"- probed: {len(verdicts)}",
        f"- tier A: {counts['A']} ({len(new['A'])} new)",
        f"- tier B: {counts['B']} ({len(new['B'])} new)",
        f"- tier C: {counts['C']} ({len(new['C'])} new)",
        f"- excluded: {counts['excluded']}",
        "",
        "## Admitted tiers",
        "",
        "| platform | tier | in catalog | identifier the probe asked about | note |",
        "| --- | --- | --- | --- | --- |",
    ]
    for v in verdicts:
        if v["tier"] == "excluded":
            continue
        identifier = v["existing_identifier"] or "none read"
        where = v["existing_identifier_path"] or "not checked"
        lines.append(
            f"| {v['platform']} | {v['tier']} | {'yes' if v['in_catalog'] else 'new'} | "
            f"{identifier} - {where} | {v['reason']} |"
        )
    carried = [v for v in verdicts if v.get("carried_objection")]
    if carried:
        lines += ["", "## Earlier objections, and whether wave 2 answered them", ""]
        for v in carried:
            lines.append(f"- **{v['platform']}** ({v['tier']}): {v['carried_objection']}")
        lines.append("")
    lines += ["", "## Excluded, with the observed response", ""]
    lines += ["| platform | observed absent response | why it cannot be used |", "| --- | --- | --- |"]
    for v in verdicts:
        if v["tier"] != "excluded":
            continue
        observed = (
            f"{v['absent']['status']} {v['absent']['content_type'] or 'no content type'}"
        )
        lines.append(f"| {v['platform']} | {observed} | {v['reason']} |")
    (OUT / "CANDIDATE_VERDICTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"counts": counts, "new": {k: len(v) for k, v in new.items()}}, indent=1))
    print("new A:", sorted(new["A"]))
    print("new B:", sorted(new["B"]))
    print("new C:", sorted(new["C"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
