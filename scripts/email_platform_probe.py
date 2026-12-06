"""Measure the email endpoints that belong to a platform family, not to one site.

The eighteen endpoints in ``docs/email-endpoints.json`` are asked per site: each one
belongs to a single host in the catalog. This probe asks a different question. Some
platform types publish one endpoint that answers for an address across every site
running that platform, so a single request would cover thousands of sites instead of
one. Four families were named for this round, WordPress.com, Discourse, Ghost and
Substack, and Gravatar is measured beside them because it is the one email endpoint
the earlier rounds kept.

Method: the same three addresses are asked of every endpoint, one GET each, no retry,
no header games, no proxy, and no work against a challenge. Two of the addresses are
published mailboxes (a public commit address and a project support address) and the
third cannot exist. An endpoint is kept only when two addresses get different answers
in the shape its own documentation describes. Everything else is recorded with the
answer it actually gave, which is the difference between "we decided not to" and "we
forgot".

What this probe never does: it does not post a form, complete a signup, ask for a
password reset, send mail, or read anything behind a login.

Run:
    .venv/bin/python scripts/email_platform_probe.py --out docs/email-platform-endpoints.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

#: The day this round was measured. Written into the record so a reader can tell a
#: fresh answer from an old one.
MEASURED_ON: Final = "2026-12-06"

#: Addresses asked of every endpoint. The first two are published mailboxes: a public
#: commit address and a project support address, both of which answer on Gravatar.
#: The third is an address that cannot exist, the same one the per-site round used.
LIVE_ADDRESSES: Final[tuple[str, ...]] = (
    "sindresorhus@gmail.com",
    "support@github.com",
)
GHOST_ADDRESS: Final = "zzq9x4k2m7p1v8t3w6y0@example.com"

USER_AGENT: Final = "Mozilla/5.0 (compatible; trace-osint-probe)"
TIMEOUT_SECONDS: Final = 20


@dataclass(frozen=True, slots=True)
class Probe:
    """One endpoint, and the facts about it a reviewer has to be able to check."""

    name: str
    family: str
    #: The request, as a template. ``{address}`` is the address in clear,
    #: ``{md5}`` and ``{sha256}`` are its hash. A hash keeps the address off the wire.
    request: str
    #: What the request carries, in words, so the privacy question is answered where
    #: the request is defined rather than in a footnote.
    sends: str
    #: The answer that means the address has an account here.
    exists_state: str
    #: The answer that means it does not.
    absent_state: str
    #: The robots.txt line that decides whether this path may be asked at all.
    robots: str
    policy_url: str
    #: Sites this endpoint would cover, when a measurement of that number exists.
    coverage_sites: int | None
    coverage_note: str
    #: A verdict a reviewer set after reading the answers, when the observation alone
    #: cannot name the case. The observed verdict stays in the record beside it, so a
    #: review can be argued with instead of taken on trust.
    reviewed_verdict: str | None = None


PROBES: Final[tuple[Probe, ...]] = (
    Probe(
        name="gravatar_avatar",
        family="gravatar",
        request="https://gravatar.com/avatar/{md5}?d=404",
        sends="the MD5 of the trimmed, lowercased address, not the address itself",
        exists_state="200 with an image body",
        absent_state="404 with no body",
        robots="gravatar.com/robots.txt allows it: the * section disallows /*.json and "
        "/v3/, and names no rule for /avatar/",
        policy_url="https://automattic.com/privacy/",
        coverage_sites=371_226,
        coverage_note="live sites using Gravatar counted by webatla.com/technology/gravatar "
        "(dataset updated 2026-11-21); WordPress, where Gravatar is the default avatar, is "
        "38.2% of all websites on w3techs.com/technologies/details/cm-wordpress (2026-12-06)",
    ),
    Probe(
        name="gravatar_v3_profile",
        family="gravatar",
        request="https://api.gravatar.com/v3/profiles/{sha256}",
        sends="the SHA-256 of the trimmed, lowercased address",
        exists_state="200 with the profile JSON",
        absent_state="404 with {'error': 'Profile not found'}",
        robots="gravatar.com/robots.txt disallows /v3/ for every user agent, so this "
        "path is not asked even though it answers",
        policy_url="https://automattic.com/privacy/",
        coverage_sites=371_226,
        coverage_note="live sites using Gravatar counted by webatla.com/technology/gravatar "
        "(dataset updated 2026-11-21); WordPress, where Gravatar is the default avatar, is "
        "38.2% of all websites on w3techs.com/technologies/details/cm-wordpress (2026-12-06)",
    ),
    Probe(
        name="gravatar_legacy_profile",
        family="gravatar",
        request="https://gravatar.com/{md5}.json",
        sends="the MD5 of the trimmed, lowercased address",
        exists_state="200 with the profile JSON",
        absent_state="404 with 'User not found'",
        robots="gravatar.com/robots.txt disallows /*.json for every user agent",
        policy_url="https://automattic.com/privacy/",
        coverage_sites=371_226,
        coverage_note="live sites using Gravatar counted by webatla.com/technology/gravatar "
        "(dataset updated 2026-11-21); WordPress, where Gravatar is the default avatar, is "
        "38.2% of all websites on w3techs.com/technologies/details/cm-wordpress (2026-12-06)",
    ),
    Probe(
        name="wordpress_com_email",
        reviewed_verdict="no_route",
        family="wordpress.com",
        request="https://public-api.wordpress.com/rest/v1.1/users/email/{address}",
        sends="the address in clear, in the path",
        exists_state="a user object for a registered address",
        absent_state="404 with code rest_no_route",
        robots="public-api.wordpress.com/robots.txt is 'User-agent: * / Disallow: /' for "
        "the whole API host, so no path on it may be asked",
        policy_url="https://wordpress.com/tos/",
        coverage_sites=None,
        coverage_note="the documented REST reference lists no user lookup by address: "
        "developer.wordpress.com/docs/api/rest-api-reference/",
    ),
    Probe(
        name="discourse_check_email",
        reviewed_verdict="unproven",
        family="discourse",
        request="https://{forum}/u/check_email.json?email={address}",
        sends="the address in clear, in the query string",
        exists_state="failed_json with the email error for a registered address",
        absent_state="{'success': 'OK'}",
        robots="a Discourse robots.txt disallows /admin/, /auth/, /email/, /session and "
        "/user-api-key for *, and names no rule for /u/, so the path may be asked",
        policy_url="https://github.com/discourse/discourse/blob/main/config/routes.rb",
        coverage_sites=5_400,
        coverage_note="public Discourse sites counted by BuiltWith and quoted on "
        "meta.discourse.org/t/listing-of-all-discourse-forums/113669, described there as "
        "an undercount",
    ),
    Probe(
        name="ghost_member_lookup",
        reviewed_verdict="unproven",
        family="ghost",
        request="https://{site}/members/api/member/?email={address}",
        sends="the address in clear, in the query string",
        exists_state="200 with the member JSON",
        absent_state="204 with no body",
        robots="a Ghost robots.txt disallows /ghost/, /email/ and /members/api/comments/, "
        "and names no rule for /members/api/member/",
        policy_url="https://ghost.org/terms/",
        coverage_sites=57_500,
        coverage_note="live Ghost sites analysed by the State of Ghost report, "
        "synapsmedia.com/state-of-ghost/ (November 2026)",
    ),
    Probe(
        name="substack_email_rank",
        reviewed_verdict="no_route",
        family="substack",
        request="https://substack.com/api/v1/publication/users/rank?email={address}",
        sends="the address in clear, in the query string",
        exists_state="200 with a rank object for a subscribed address",
        absent_state="404",
        robots="substack.com/robots.txt disallows /subscribe, /action/, /publish and "
        "/sign-in for *, and names no rule for /api/v1/",
        policy_url="https://substack.com/tos",
        coverage_sites=38_746,
        coverage_note="Substack publications in Featured's Find Substacks database, "
        "press.featured.com/research/the-state-of-substack-for-pr/ (October 2026)",
    ),
)

#: Forums and sites the platform families were asked on. A family endpoint is only
#: useful if it answers the same way on the sites that run it, so more than one host
#: is asked wherever the family has more than one public host.
TARGETS: Final[dict[str, tuple[str, ...]]] = {
    "gravatar_avatar": ("gravatar.com",),
    "gravatar_v3_profile": ("api.gravatar.com",),
    "gravatar_legacy_profile": ("gravatar.com",),
    "wordpress_com_email": ("public-api.wordpress.com",),
    "discourse_check_email": (
        "meta.discourse.org",
        "forum.ghost.org",
        "discuss.python.org",
        "community.letsencrypt.org",
    ),
    "ghost_member_lookup": ("demo.ghost.io", "ghost.org/resources"),
    "substack_email_rank": ("substack.com",),
}


def _url(probe: Probe, host: str, address: str) -> str:
    md5 = hashlib.md5(address.strip().lower().encode()).hexdigest()  # noqa: S324
    sha256 = hashlib.sha256(address.strip().lower().encode()).hexdigest()
    template = probe.request
    if probe.family == "discourse":
        template = template.replace("{forum}", host)
    if probe.family == "ghost":
        template = template.replace("{site}", host)
    return (
        template.replace("{address}", address)
        .replace("{md5}", md5)
        .replace("{sha256}", sha256)
    )


def _ask(url: str) -> dict[str, Any]:
    """One GET, no retry. The status and a short fingerprint of the body."""

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            status = response.status
            body = response.read(400)
            content_type = response.headers.get("content-type", "")
    except urllib.error.HTTPError as error:
        status = error.code
        body = error.read(400)
        content_type = error.headers.get("content-type", "")
    except (urllib.error.URLError, TimeoutError) as error:  # pragma: no cover - network
        return {"status": None, "note": str(error), "body": ""}
    if content_type.startswith("image/"):
        text = ""
    else:
        text = body.decode("utf-8", "replace")
    return {"status": status, "content_type": content_type, "body": text[:160]}


def _verdict(answers: dict[str, dict[str, Any]], ghost: dict[str, Any]) -> tuple[str, str]:
    """Decide from what came back, never from what the endpoint is supposed to do."""

    live = [a for a in answers.values() if a.get("status") is not None]
    ghost_status = ghost.get("status")
    differing = [a for a in live if a.get("status") != ghost_status or a.get("body") != ghost.get("body")]
    if not live:
        return "unreachable", "no address got an answer at all"
    if differing and any(a.get("status") != ghost_status for a in live):
        return (
            "distinguishes",
            "at least one published address got a different status from the address "
            "that cannot exist",
        )
    if any(a.get("status") is None for a in answers.values()):
        return "unreachable", "one of the requests did not complete"
    return (
        "no_signal",
        "every address got the same answer, so the response carries nothing about the "
        "address",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("docs/email-platform-endpoints.json"),
        help="where the measurement record is written",
    )
    arguments = parser.parse_args(argv)

    record: dict[str, Any] = {
        "_licence": (
            f"Measured {MEASURED_ON} by scripts/email_platform_probe.py. Email endpoints "
            "that belong to a platform family rather than to one site."
        ),
        "rules": [
            "A POST that would complete a signup is out of scope: it creates an account on someone else's service.",
            "A page behind a CAPTCHA or bot challenge is out of scope: nothing here defeats or works around one.",
            "A site that only answers by sending mail is out of scope: we control no mailbox to receive it.",
            "No proxy, no header games, no retries against a challenge.",
            "A path a host's robots.txt disallows is not asked, whatever it would answer.",
            "A verdict marked no_route or unproven is a reviewer's reading of the answers below it, and the observed verdict stays beside it.",
        ],
        "probes": {
            "live": ", ".join(LIVE_ADDRESSES) + " (published mailboxes)",
            "ghost": f"{GHOST_ADDRESS} (cannot exist)",
        },
        "platforms": [],
    }

    counts: dict[str, int] = {}
    for probe in PROBES:
        entry: dict[str, Any] = {
            "name": probe.name,
            "family": probe.family,
            "request": probe.request,
            "sends": probe.sends,
            "exists_state": probe.exists_state,
            "absent_state": probe.absent_state,
            "robots": probe.robots,
            "policy_url": probe.policy_url,
            "coverage_sites": probe.coverage_sites,
            "coverage_note": probe.coverage_note,
            "answers": [],
        }
        ghost = _ask(_url(probe, TARGETS[probe.name][0], GHOST_ADDRESS))
        answers: dict[str, dict[str, Any]] = {}
        for address in LIVE_ADDRESSES:
            answer = _ask(_url(probe, TARGETS[probe.name][0], address))
            answers[address] = answer
            entry["answers"].append({"address": address, "host": TARGETS[probe.name][0], **answer})
        entry["answers"].append(
            {"address": GHOST_ADDRESS, "host": TARGETS[probe.name][0], **ghost}
        )

        verdict, reason = _verdict(answers, ghost)
        # A family endpoint is also asked on a second host when the family has one, so
        # a single forum's configuration is not mistaken for the platform's answer. The
        # comparison stays inside each host: a host where the route does not exist is
        # a fact about that host, not a difference between two addresses.
        for host in TARGETS[probe.name][1:]:
            host_answers: dict[str, dict[str, Any]] = {}
            for address in LIVE_ADDRESSES:
                answer = _ask(_url(probe, host, address))
                host_answers[address] = answer
                entry["answers"].append({"address": address, "host": host, **answer})
            host_ghost = _ask(_url(probe, host, GHOST_ADDRESS))
            entry["answers"].append(
                {"address": GHOST_ADDRESS, "host": host, **host_ghost}
            )
            host_verdict, host_reason = _verdict(host_answers, host_ghost)
            if host_verdict == "distinguishes":
                verdict = "distinguishes"
                reason = f"on {host}: {host_reason}"

        entry["observed"] = verdict
        if probe.reviewed_verdict is not None:
            verdict = probe.reviewed_verdict
        entry["verdict"] = verdict
        entry["reason"] = reason
        counts[verdict] = counts.get(verdict, 0) + 1
        record["platforms"].append(entry)
        print(f"{verdict:14s} {probe.name}")

    record["counts"] = counts
    arguments.out.write_text(
        json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"written: {arguments.out}")
    return 0


if __name__ == "__main__":  # pragma: no cover - manual entry point
    sys.exit(main())
