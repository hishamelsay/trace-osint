"""Email endpoints that belong to a platform family rather than to one site.

Every other email source in this build is asked per site: the eighteen endpoints in
``docs/email-endpoints.json`` each belong to one host. This module records the other
question, whether a platform *type* publishes one endpoint that answers for an address
across every site running it. If it did, one request would cover thousands of sites
instead of one, which is the only reason the question was worth a round.

The answer, measured on 2026-12-06 by :mod:`scripts.email_platform_probe` and written
out in ``docs/email-platform-endpoints.json``, is that none of the four families named
for the round answers differently for an address that has an account and one that
cannot. WordPress.com's public API has no route for an address and its robots.txt
disallows the whole host. Discourse's ``u/check_email`` answered identically on four
forums for a published mailbox and for an address that cannot exist, and its own
source shows why: the handler returns success unconditionally when the forum sets
``hide_email_address_taken``. Ghost's member lookup answers 204 on both sites asked,
because it answers about the browser's session and not about the address. Substack's
route does not exist.

Gravatar is the one endpoint that distinguishes, and it is recorded here beside them
because that is the comparison a reader wants. Two of its three paths are disallowed by
its own robots.txt, so exactly one endpoint in this catalog is enabled, the avatar path
that carries the address's hash and not the address.

Why a catalog entry for something that is not used: a disabled entry with the answer
it gave is the difference between "we decided not to" and "we forgot", which is the
same rule :mod:`app.collectors.identifier_platforms` follows.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

#: The verdict vocabulary is closed, so a reader can see every answer an entry may
#: carry. ``distinguishes`` is the only verdict that may be enabled.
#:
#: * ``distinguishes``: two addresses got answers that differ in the way the endpoint's
#:   documentation describes.
#: * ``no_route``: the path answers 404, or a framework's "no such route" body, for every
#:   address. The endpoint does not exist, which is a fact about the endpoint.
#: * ``unproven``: every address got the same answer and no address known to have an
#:   account there was available, so the positive branch was never observed. This is
#:   the honest name for "we could not tell", and it is not a quiet way of saying no.
VERDICTS: Final[tuple[str, ...]] = (
    "distinguishes",
    "no_route",
    "unproven",
    "unreachable",
)

#: The day the record was measured. An entry whose date is older than the last round
#: has not been re-checked since, and says so rather than implying it is current.
MEASURED_ON: Final = "2026-12-06"


@dataclass(frozen=True, slots=True)
class EmailEndpoint:
    """One platform-level email endpoint, with the evidence a reviewer can check."""

    name: str
    #: The platform family this endpoint belongs to, e.g. ``discourse``.
    family: str
    #: The request as a template: ``{address}`` is the address in clear, ``{md5}`` and
    #: ``{sha256}`` are its hash, ``{forum}`` and ``{site}`` are the host asked.
    request: str
    #: What goes on the wire, in words. This is the privacy answer, kept beside the
    #: request rather than in a footnote.
    sends: str
    #: The answer that means the address has an account here.
    exists_state: str
    #: The answer that means it does not.
    absent_state: str
    #: The robots.txt line that decides whether the path may be asked at all.
    robots: str
    #: Whether that line leaves this path open to a general user agent. Kept as a field
    #: rather than left inside the sentence, so the rule can be tested instead of read.
    robots_allows: bool
    policy_url: str
    #: Sites the endpoint would cover, when that number has been measured.
    coverage_sites: int | None
    #: Where the coverage number comes from, with its source.
    coverage_note: str
    verdict: str
    enabled: bool
    #: Why this entry is enabled or disabled. Never empty: an entry with no reason is
    #: an entry nobody reviewed.
    reason: str


EMAIL_ENDPOINTS: Final[tuple[EmailEndpoint, ...]] = (
    EmailEndpoint(
        name="gravatar_avatar",
        family="gravatar",
        request="https://gravatar.com/avatar/{md5}?d=404",
        sends="the MD5 of the trimmed, lowercased address, not the address itself",
        exists_state="200 with an image body",
        absent_state="404 with no body",
        robots="gravatar.com/robots.txt disallows /*.json and /v3/ and names no rule for "
        "/avatar/, so this path may be asked",
        robots_allows=True,
        policy_url="https://automattic.com/privacy/",
        coverage_sites=371_226,
        coverage_note="live sites using Gravatar counted by webatla.com/technology/gravatar "
        "(dataset updated 2026-11-21); WordPress, where Gravatar is the default avatar, is "
        "38.2% of all websites on w3techs.com/technologies/details/cm-wordpress (2026-12-06)",
        verdict="distinguishes",
        enabled=True,
        reason="Measured 2026-12-06: 200 for a published mailbox with a profile, 404 for "
        "an address that cannot exist. It is the only endpoint in this catalog that "
        "answers differently, and the request carries the address's hash rather than the "
        "address.",
    ),
    EmailEndpoint(
        name="gravatar_v3_profile",
        family="gravatar",
        request="https://api.gravatar.com/v3/profiles/{sha256}",
        sends="the SHA-256 of the trimmed, lowercased address",
        exists_state="200 with the profile JSON",
        absent_state="404 with {'error': 'Profile not found'}",
        robots="gravatar.com/robots.txt disallows /v3/ for every user agent",
        robots_allows=False,
        policy_url="https://automattic.com/privacy/",
        coverage_sites=371_226,
        coverage_note="live sites using Gravatar counted by webatla.com/technology/gravatar "
        "(dataset updated 2026-11-21); WordPress, where Gravatar is the default avatar, is "
        "38.2% of all websites on w3techs.com/technologies/details/cm-wordpress (2026-12-06)",
        verdict="distinguishes",
        enabled=False,
        reason="It answers, and robots.txt disallows the path for every user agent, so it "
        "is not asked. The profile JSON it would return carries the display name and the "
        "verified accounts, which is more than the avatar path gives and is exactly why "
        "the publisher's own robots rule is honoured instead of read past.",
    ),
    EmailEndpoint(
        name="gravatar_legacy_profile",
        family="gravatar",
        request="https://gravatar.com/{md5}.json",
        sends="the MD5 of the trimmed, lowercased address",
        exists_state="200 with the profile JSON",
        absent_state="404 with 'User not found'",
        robots="gravatar.com/robots.txt disallows /*.json for every user agent",
        robots_allows=False,
        policy_url="https://automattic.com/privacy/",
        coverage_sites=371_226,
        coverage_note="live sites using Gravatar counted by webatla.com/technology/gravatar "
        "(dataset updated 2026-11-21); WordPress, where Gravatar is the default avatar, is "
        "38.2% of all websites on w3techs.com/technologies/details/cm-wordpress (2026-12-06)",
        verdict="distinguishes",
        enabled=False,
        reason="It answers, and robots.txt disallows every .json path, so it is not asked.",
    ),
    EmailEndpoint(
        name="wordpress_com_email",
        family="wordpress.com",
        request="https://public-api.wordpress.com/rest/v1.1/users/email/{address}",
        sends="the address in clear, in the path",
        exists_state="a user object for a registered address",
        absent_state="404 with code rest_no_route",
        robots="public-api.wordpress.com/robots.txt is 'User-agent: *' followed by "
        "'Disallow: /', so no path on that host may be asked",
        robots_allows=False,
        policy_url="https://wordpress.com/tos/",
        coverage_sites=None,
        coverage_note="no published count of sites hosted on WordPress.com; not measured",
        verdict="no_route",
        enabled=False,
        reason="Measured 2026-12-06: 404 rest_no_route for a published mailbox and for an "
        "address that cannot exist, and the documented REST reference lists no user lookup "
        "by address. The API host's robots.txt also disallows every path, so the family is "
        "excluded twice over.",
    ),
    EmailEndpoint(
        name="discourse_check_email",
        family="discourse",
        request="https://{forum}/u/check_email.json?email={address}",
        sends="the address in clear, in the query string",
        exists_state="failed_json with the email error for a registered address",
        absent_state="{'success': 'OK'}",
        robots="a Discourse robots.txt disallows /admin/, /auth/, /email/, /session and "
        "/user-api-key for * and names no rule for /u/, so the path may be asked",
        robots_allows=True,
        policy_url="https://github.com/discourse/discourse/blob/main/app/controllers/users_controller.rb",
        coverage_sites=5_400,
        coverage_note="public Discourse sites counted by BuiltWith and quoted on "
        "meta.discourse.org/t/listing-of-all-discourse-forums/113669, described there as "
        "an undercount",
        verdict="unproven",
        enabled=False,
        reason="Measured 2026-12-06 on meta.discourse.org, forum.ghost.org, "
        "discuss.python.org and community.letsencrypt.org: every address, including one "
        "that cannot exist, got 200 with {'success': 'OK'}. Two readings fit that and the "
        "answer cannot say which: the forum sets hide_email_address_taken, and Discourse's "
        "handler then returns success unconditionally, or the address is not registered "
        "there. No address known to be registered on a specific forum was available, so "
        "the positive branch was never observed. Even where it answers, the answer would "
        "rest on that forum's terms, which one catalog entry cannot assert for thousands "
        "of independent hosts.",
    ),
    EmailEndpoint(
        name="ghost_member_lookup",
        family="ghost",
        request="https://{site}/members/api/member/?email={address}",
        sends="the address in clear, in the query string",
        exists_state="200 with the member JSON",
        absent_state="204 with no body",
        robots="a Ghost robots.txt disallows /ghost/, /email/ and /members/api/comments/ "
        "and names no rule for /members/api/member/",
        robots_allows=True,
        policy_url="https://ghost.org/terms/",
        coverage_sites=57_500,
        coverage_note="live Ghost sites analysed by the State of Ghost report, "
        "synapsmedia.com/state-of-ghost/ (November 2026)",
        verdict="unproven",
        enabled=False,
        reason="Measured 2026-12-06 on demo.ghost.io and on ghost.org/resources, "
        "where blog.ghost.org redirects: 204 for every "
        "address including one that cannot exist. A 204 is also what a site with no such "
        "member returns, and no address known to be a member of either site was available, "
        "so the positive branch was never observed and the route is unproven rather than "
        "wrong. Ghost's per-site terms would also have to permit the request, and one "
        "entry cannot assert that for 57,500 independent sites.",
    ),
    EmailEndpoint(
        name="substack_email_rank",
        family="substack",
        request="https://substack.com/api/v1/publication/users/rank?email={address}",
        sends="the address in clear, in the query string",
        exists_state="200 with a rank object for a subscribed address",
        absent_state="404",
        robots="substack.com/robots.txt disallows /subscribe, /action/, /publish and "
        "/sign-in for * and names no rule for /api/v1/",
        robots_allows=True,
        policy_url="https://substack.com/tos",
        coverage_sites=38_746,
        coverage_note="Substack publications in Featured's Find Substacks database, "
        "press.featured.com/research/the-state-of-substack-for-pr/ (October 2026)",
        verdict="no_route",
        enabled=False,
        reason="Measured 2026-12-06: 404 with Substack's HTML page for a published mailbox "
        "and for an address that cannot exist. The route does not exist; no other "
        "unauthenticated address lookup was found in its place.",
    ),
)


def enabled_endpoints() -> tuple[EmailEndpoint, ...]:
    """The endpoints this build may actually ask, which is the enabled ones."""

    return tuple(endpoint for endpoint in EMAIL_ENDPOINTS if endpoint.enabled)


def by_name(name: str) -> EmailEndpoint:
    """One entry by name. A missing name is a programming error, not a user answer."""

    for endpoint in EMAIL_ENDPOINTS:
        if endpoint.name == name:
            return endpoint
    raise KeyError(name)


def summary() -> dict[str, int | None]:
    """What this round measured, in the numbers the report has to state.

    ``sites_covered`` sums the measured coverage of the enabled endpoints only: a
    disabled endpoint covers nothing, whatever it would have covered.
    """

    counts: dict[str, int] = {verdict: 0 for verdict in VERDICTS}
    for endpoint in EMAIL_ENDPOINTS:
        counts[endpoint.verdict] = counts.get(endpoint.verdict, 0) + 1
    enabled = enabled_endpoints()
    covered = [endpoint.coverage_sites for endpoint in enabled if endpoint.coverage_sites]
    return {
        "measured": len(EMAIL_ENDPOINTS),
        "enabled": len(enabled),
        "distinguishes": counts["distinguishes"],
        "no_route": counts["no_route"],
        "unproven": counts["unproven"],
        "unreachable": counts["unreachable"],
        "sites_covered": sum(covered) if covered else None,
    }
