"""The approved platform catalog for username footprinting.

Selection criteria, applied to every platform in this file:

1. **Public and unauthenticated.** The check must work against a public API or
   profile page with no account, no key and no login. A platform that requires
   authentication is not checked at all.
2. **Unambiguous existence signal.** The platform must answer with a record
   that names the account, or a clean "no such account" status. A page that
   returns 200 for both cases is rejected, because it manufactures false
   positives.
3. **Policy that permits the request.** The platform publishes terms that allow
   ordinary HTTP requests to its public endpoints at a modest rate; its policy
   URL is recorded beside it so a reviewer can check the claim.
4. **No scraping of personal data beyond the account's public existence.** The
   collector records whether the handle exists, not the profile's contents.

Platforms deliberately **not** implemented are listed in
:data:`EXCLUDED_PLATFORMS` with the reason. Adding one later means adding data
here plus a test, not a new code path.

Five of the six entries below were verified end to end against the live
endpoints on 2026-12-05 (see ``phase3-evidence/platform-probes.json``). Reddit is
in the catalog but carries ``enabled_by_default=False``: its endpoint answered
403 for both an existing and an unknown handle from the build network, so it is
kept for review and deliberate use, not switched on.
"""

from __future__ import annotations

from typing import Iterable

from app.collectors.models import Platform

PLATFORMS: tuple[Platform, ...] = (
    Platform(
        name="github",
        category="code_hosting",
        api_template="https://api.github.com/users/{value}",
        profile_template="https://github.com/{value}",
        base_url="https://api.github.com",
        detection="json_object",
        identifier_field="login",
        handle_pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$",
        policy_url="https://docs.github.com/en/site-policy/github-terms/github-terms-of-service",
        policy_note=(
            "Public REST API for account records; a descriptive User-Agent is sent and the "
            "unauthenticated rate limit is respected rather than worked around."
        ),
        rate_limit_note="60 unauthenticated requests per hour per IP; 429/403 with a zero remaining count is treated as rate limited.",
        notes="A 404 means the login is not in use at that moment, not that it never existed.",
        detail_fields=(("account_type", ("type",)),),
    ),
    Platform(
        name="gitlab",
        category="code_hosting",
        api_template="https://gitlab.com/api/v4/users?username={value}",
        profile_template="https://gitlab.com/{value}",
        base_url="https://gitlab.com",
        detection="json_array",
        identifier_field="username",
        handle_pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,254}$",
        policy_url="https://about.gitlab.com/terms/",
        policy_note="Public users endpoint returns only accounts whose username matches exactly.",
        rate_limit_note="Unauthenticated requests are rate limited per IP; 429 is reported as rate limited.",
        notes="An empty list is the definitive 'no such user' answer; the API returns [] rather than 404.",
    ),
    Platform(
        name="codeberg",
        category="code_hosting",
        api_template="https://codeberg.org/api/v1/users/{value}",
        profile_template="https://codeberg.org/{value}",
        base_url="https://codeberg.org",
        detection="json_object",
        identifier_field="login",
        handle_pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,38}$",
        policy_url="https://codeberg.org/Codeberg-e-V/Codeberg-Policies/src/branch/main/README.md",
        policy_note="Gitea-compatible public API; the instance is a non-profit public forge.",
        rate_limit_note="The instance throttles per IP; 429 is reported as rate limited.",
        notes="Gitea returns 404 for an unknown user, the same shape as GitHub.",
    ),
    Platform(
        name="reddit",
        category="social",
        api_template="https://www.reddit.com/user/{value}/about.json",
        profile_template="https://www.reddit.com/user/{value}",
        base_url="https://www.reddit.com",
        detection="json_object",
        identifier_field="name",
        identifier_path=("data",),
        handle_pattern=r"^[A-Za-z0-9_-]{3,20}$",
        policy_url="https://www.redditinc.com/policies/data-api-terms",
        policy_note=(
            "Public about.json endpoint for a username; no listing of posts or comments is "
            "requested, and no authentication is used."
        ),
        rate_limit_note="Reddit throttles unauthenticated clients aggressively and may answer 403; that is reported as a blocked check, never as a negative finding.",
        notes=(
            "The account object lives under the 'data' key and carries 'name'. Observed "
            "2026-12-05: about.json answered 403 with an HTML body for both an existing and an "
            "unknown handle from a plain HTTP client, so from such a network this source records "
            "ERROR, never a negative finding."
        ),
        enabled_by_default=False,
        disabled_reason=(
            "Detection is not operational: on 2026-12-05 the endpoint answered 403 for two "
            "existing accounts and for a handle that cannot exist. Enable it only after a capture "
            "from the deployment network shows a clean existing/absent pair."
        ),
    ),
    Platform(
        name="hackernews",
        category="community",
        api_template="https://hacker-news.firebaseio.com/v0/user/{value}.json",
        profile_template="https://news.ycombinator.com/user?id={value}",
        base_url="https://hacker-news.firebaseio.com",
        detection="json_null_field",
        identifier_field="id",
        handle_pattern=r"^[A-Za-z0-9_-]{2,15}$",
        policy_url="https://github.com/HackerNews/API",
        policy_note="Official public Firebase API; an absent user is a JSON null, which is unambiguous.",
        rate_limit_note="No documented rate limit; the engine's per-host interval still applies.",
        notes="A null body is a definitive absence, an object is the account record.",
    ),
    Platform(
        name="keybase",
        category="identity",
        api_template="https://keybase.io/_/api/1.0/user/lookup.json?username={value}",
        profile_template="https://keybase.io/{value}",
        base_url="https://keybase.io",
        detection="json_null_field",
        identifier_field="username",
        identifier_path=("basics",),
        status_path=("status", "code"),
        absent_status_values=(205,),
        present_status_values=(0,),
        record_wrapper=("them",),
        handle_pattern=r"^[A-Za-z0-9_]{1,16}$",
        policy_url="https://keybase.io/docs/api/1.0",
        policy_note="Documented public lookup API; an unknown username returns them: null.",
        rate_limit_note="Keybase applies per-IP throttling; 429 is reported as rate limited.",
        notes=(
            "Returns them as an object when the account exists, and a body with status.code 205 "
            "and no 'them' key at all when it does not (observed 2026-12-05). The handle is read "
            "from them.basics.username."
        ),
    ),
)

#: Platforms considered and rejected, with the reason. Kept in code so the
#: decision is reviewable and so nobody re-adds one by accident.
EXCLUDED_PLATFORMS: tuple[tuple[str, str], ...] = (
    (
        "instagram",
        "Login wall: a logged-out profile request redirected to /accounts/login (observed "
        "2026-12-05), and its terms prohibit automated collection.",
    ),
    (
        "facebook",
        "A logged-out profile page returns a generic 200 application shell for a handle that does "
        "not exist (observed 2026-12-05), so the response is not an existence signal; its terms "
        "prohibit automated collection.",
    ),
    (
        "x",
        "The API requires authentication and paid access. The logged-out page is a JavaScript "
        "shell that answered 404 for an unknown handle from a plain HTTP client (observed "
        "2026-12-05), which cannot be told apart from a bot block, so it is not a signal.",
    ),
    (
        "twitter",
        "The same service as x: no unauthenticated endpoint that distinguishes exists from "
        "not-exists.",
    ),
    (
        "tiktok",
        "An unknown handle returns a generic 200 page titled 'TikTok - Make Your Day' (observed "
        "2026-12-05), so the status is not an existence signal without bypassing protections.",
    ),
    (
        "linkedin",
        "Its terms prohibit automated access, and a plain HTTP request is answered 999 (observed "
        "2026-12-05), its bot-block status.",
    ),
    (
        "telegram",
        "t.me/<handle> returns 200 with the handle echoed in the page title for a handle that does "
        "not exist (observed 2026-12-05), so the page cannot distinguish exists from not-exists.",
    ),
    (
        "discord",
        "No public profile endpoint: the web page returns a generic 200 application shell for any "
        "user id (observed 2026-12-05), and the API requires a bot token.",
    ),
    (
        "snapchat",
        "No public profile API: add/<handle> answers a 308 redirect (observed 2026-12-05), and its "
        "terms prohibit automated access.",
    ),
)

_BY_NAME = {platform.name: platform for platform in PLATFORMS}


def platform_by_name(name: str) -> Platform | None:
    """Return a catalog platform by name, case-insensitively."""
    return _BY_NAME.get(name.strip().lower())


def names(platforms: Iterable[Platform] = PLATFORMS) -> tuple[str, ...]:
    """Names of the given platforms, in catalog order."""
    return tuple(platform.name for platform in platforms)
