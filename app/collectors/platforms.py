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

A 404 is an absence only when the response is the platform's own absent-account
shape: the content type, the keys in the body and its wording all have to match
what the platform was observed to send. Every other 404 - a proxy page, a CDN
error, a WAF challenge - is recorded as ``UNKNOWN``, because a 404 alone is not
evidence that an account is absent (bitbucket, hackerone and the lemmy probe all
answered 404 for handles that exist).

Platforms deliberately **not** implemented are listed in
:data:`EXCLUDED_PLATFORMS` with the reason. Adding one later means adding data
here plus a test, not a new code path.

Twelve entries below are admitted on a live capture that showed a clean
existing/absent pair (see ``phase3-evidence/platform-probes.json``,
``phase3-evidence/platform-probes-2026-12-05T16-15-09Z.json`` and
``phase3-evidence/platform-candidates-2026-12-05T16-32-48Z.json``; the verdict
for each candidate is in ``phase3-evidence/CANDIDATE_VERDICTS.md``). Reddit is in
the catalog but carries ``enabled_by_default=False``: its endpoint answered 403
for both an existing and an unknown handle from the build network, so it is kept
for review and deliberate use, not switched on.

The seven entries admitted in Phase 3.2 were each probed twice on 2026-12-05: an
account known to exist and a handle that cannot exist. Every one of them answered
200 with a record naming the account for the first and 404 for the second. No
entry in this file is admitted on a guessed absence signal; the candidates that
failed that test are in :data:`EXCLUDED_PLATFORMS` with the response observed.
"""

from __future__ import annotations

from typing import Iterable

from app.collectors.identifier_platforms import IDENTIFIER_PLATFORMS
from app.collectors.models import Platform

PLATFORMS: tuple[Platform, ...] = (
    Platform(
        name="github",
        display_name="GitHub",
        category="code_hosting",
        api_template="https://github.com/{value}",
        profile_template="https://github.com/{value}",
        base_url="https://github.com",
        detection="html_status",
        status_discriminator_capture=(
            "Captured 2026-12-06: https://github.com/octocat and https://github.com/torvalds "
            "answered 200, and https://github.com/zzqtraceprobe9f3k2 (a handle that cannot "
            "exist) answered 404, with no redirect and no challenge on any of the three."
        ),
        # The REST endpoint is not used: it answers 403 from a shared egress address once the
        # unauthenticated allowance of 60 requests an hour is gone, which is every run from a
        # hosting provider's network. The profile page answers with a status that distinguishes
        # present from absent, and it is the address a person would look at anyway.
        identifier_field="",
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
        display_name="GitLab",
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
        display_name="Codeberg",
        category="code_hosting",
        api_template="https://codeberg.org/api/v1/users/{value}",
        profile_template="https://codeberg.org/{value}",
        base_url="https://codeberg.org",
        detection="json_object",
        identifier_field="login",
        absent_content_types=("application/json",),
        absent_body_fields=(
            ("message", r"user redirect does not exist \[name: [^\[\]]*\]"),
            ("url", r"https://codeberg\.org/api/swagger"),
        ),
        handle_pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,38}$",
        policy_url="https://codeberg.org/Codeberg-e-V/Codeberg-Policies/src/branch/main/README.md",
        policy_note="Gitea-compatible public API; the instance is a non-profit public forge.",
        rate_limit_note="The instance throttles per IP; 429 is reported as rate limited.",
        notes="Gitea returns 404 for an unknown user, the same shape as GitHub.",
    ),
    Platform(
        name="reddit",
        display_name="Reddit",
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
        display_name="Hacker News",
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
        display_name="Keybase",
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
    Platform(
        name="devto",
        display_name="dev.to",
        category="community",
        api_template="https://dev.to/api/users/by_username?url={value}",
        profile_template="https://dev.to/{value}",
        base_url="https://dev.to",
        detection="json_object",
        identifier_field="username",
        absent_content_types=("application/json",),
        absent_body_fields=(("error", r"not found"), ("status", r"404")),
        handle_pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,29}$",
        policy_url="https://dev.to/terms",
        policy_note="Public users API, no key and no login; one record per handle, no content listing.",
        rate_limit_note="The API throttles per client; 429 is reported as rate limited.",
        notes=(
            "Observed 2026-12-05: 200 with a record whose 'username' echoed the handle for an "
            "account that exists, 404 with {\"error\":\"not found\"} for one that cannot."
        ),
    ),
    Platform(
        name="dockerhub",
        display_name="Docker Hub",
        category="package_registry",
        api_template="https://hub.docker.com/v2/users/{value}/",
        profile_template="https://hub.docker.com/u/{value}",
        base_url="https://hub.docker.com",
        detection="json_object",
        identifier_field="username",
        absent_content_types=("application/json",),
        absent_body_fields=(
            ("errinfo.username", r"[A-Za-z0-9_.-]+"),
            ("message", r"User not found"),
        ),
        handle_pattern=r"^[a-z0-9][a-z0-9_-]{3,29}$",
        policy_url="https://www.docker.com/legal/docker-terms-service/",
        policy_note="Public v2 users endpoint for one account record; no repositories are listed.",
        rate_limit_note="The registry throttles per client; 429 is reported as rate limited.",
        notes=(
            "Observed 2026-12-05: 200 with a record whose 'username' echoed the handle, 404 with "
            "{\"message\":\"User not found\"} for an absent one. Handles are lower case only."
        ),
    ),
    Platform(
        name="mastodon",
        display_name="Mastodon",
        category="social",
        api_template="https://mastodon.social/api/v1/accounts/lookup?acct={value}",
        profile_template="https://mastodon.social/@{value}",
        base_url="https://mastodon.social",
        detection="json_object",
        identifier_field="username",
        absent_content_types=("application/json",),
        absent_body_fields=(("error", r"Record not found"),),
        handle_pattern=r"^[A-Za-z0-9_]{1,30}$",
        policy_url="https://mastodon.social/terms",
        policy_note="Documented public account lookup on the mastodon.social instance; no timeline is read.",
        rate_limit_note="The instance rate limits per IP; 429 is reported as rate limited.",
        notes=(
            "This is the mastodon.social instance only, not the fediverse: a handle that is absent "
            "here can exist on another instance, so NOT_FOUND means 'not on mastodon.social'. "
            "Observed 2026-12-05: 200 with 'username' matching the handle, 404 for an absent one."
        ),
    ),
    Platform(
        name="chesscom",
        display_name="Chess.com",
        category="games",
        api_template="https://api.chess.com/pub/player/{value}",
        profile_template="https://www.chess.com/member/{value}",
        base_url="https://api.chess.com",
        detection="json_object",
        identifier_field="username",
        absent_content_types=("application/json",),
        absent_body_fields=(
            ("code", r"0"),
            ("message", r'User "[^"]*" not found\.'),
        ),
        handle_pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{1,24}$",
        policy_url="https://www.chess.com/legal/user-agreement",
        policy_note="Public player profile endpoint; only the account record is requested.",
        rate_limit_note="The API asks for a descriptive User-Agent and throttles; 429 is reported as rate limited.",
        notes=(
            "Observed 2026-12-05: 200 with 'username' matching the handle, 404 with "
            "{\"code\":0,\"message\":\"User ... not found.\"} for an absent one."
        ),
    ),
    Platform(
        name="lichess",
        display_name="Lichess",
        category="games",
        api_template="https://lichess.org/api/user/{value}",
        profile_template="https://lichess.org/@/{value}",
        base_url="https://lichess.org",
        detection="json_object",
        identifier_field="username",
        absent_content_types=("application/json",),
        absent_body_fields=(("error", r"Not found"),),
        handle_pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{1,29}$",
        policy_url="https://lichess.org/terms-of-service",
        policy_note="Documented public user API; no games or messages are read.",
        rate_limit_note="Lichess publishes a per-endpoint limit and answers 429 when it is exceeded.",
        notes=(
            "Observed 2026-12-05: 200 with 'username' matching the handle, 404 with "
            "{\"error\":\"Not found\"} for an absent one."
        ),
    ),
    Platform(
        name="mixcloud",
        display_name="Mixcloud",
        category="audio",
        api_template="https://api.mixcloud.com/{value}/",
        profile_template="https://www.mixcloud.com/{value}/",
        base_url="https://api.mixcloud.com",
        detection="json_object",
        identifier_field="username",
        absent_content_types=("text/javascript",),
        absent_body_fields=(
            ("error.type", r"ResourceNotFoundException"),
            ("error.message", r"User does not exist\."),
        ),
        # Captured live 2026-12-05 (phase3-evidence/phase34): the site root answers the
        # identical body, but a bogus route under the API prefix answers
        # "Upload does not exist." against the account's "User does not exist.". The
        # declared rule pins that message, so a wrong URL cannot satisfy it and the
        # absence stays verified.
        absent_shape_shared_with_route=False,
        handle_pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{1,29}$",
        policy_url="https://www.mixcloud.com/terms/",
        policy_note="Public JSON profile endpoint; no uploads are listed.",
        rate_limit_note="The API throttles per client; 429 is reported as rate limited.",
        notes=(
            "Observed 2026-12-05: 200 with 'username' matching the handle (served as "
            "text/javascript but parsed as JSON), 404 with a ResourceNotFoundException body for "
            "an absent one."
        ),
    ),
    Platform(
        name="gitea",
        display_name="Gitea",
        category="code_hosting",
        api_template="https://gitea.com/api/v1/users/{value}",
        profile_template="https://gitea.com/{value}",
        base_url="https://gitea.com",
        detection="json_object",
        identifier_field="login",
        absent_content_types=("application/json",),
        absent_body_fields=(
            ("message", r"user not found"),
            ("url", r"https://gitea\.com/api/swagger"),
        ),
        handle_pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,38}$",
        policy_url="https://gitea.com/api/swagger",
        policy_note="Documented public API of the gitea.com instance; the same Gitea shape as codeberg.",
        rate_limit_note="The instance throttles per IP; 429 is reported as rate limited.",
        notes=(
            "The gitea.com instance only, not Gitea servers generally. Observed 2026-12-05: 200 "
            "with 'login' matching the handle, 404 with {\"message\":\"user not found\"} for an "
            "absent one."
        ),
    ),
    Platform(
        name="huggingface",
        display_name="Hugging Face",
        category="ml",
        api_template="https://huggingface.co/api/users/{value}/overview",
        profile_template="https://huggingface.co/{value}",
        base_url="https://huggingface.co",
        detection="json_object",
        identifier_field="user",
        # The route answers the same 404 for a malformed handle as for an absent one, so
        # the absence signal only means something inside Hugging Face's own handle rule.
        # 30 characters is a real handle, so the pattern allows at least that.
        handle_pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,41}$",
        policy_url="https://huggingface.co/terms-of-service",
        policy_note=(
            "Public read of one account's overview record; no listing of models, datasets or "
            "posts is requested, and no authentication is used."
        ),
        rate_limit_note="429 is reported as rate limited, never as an absence.",
        # Declared from the deployed host's own 404 on 2026-12-06, not from the capture
        # alone: the host answered application/json, 36 bytes, body digest
        # b6dd23fcee6b008d, which is the same body the off-host probe recorded. The shape
        # was undeclared because the platform was never in the catalog, not because its
        # absence could not be read, and the host is what makes that true.
        absent_content_types=("application/json",),
        absent_body_fields=(("error", r"This user does not exist"),),
        notes=(
            "Observed off-host 2026-12-06: 200 with 'user' naming the account, 404 "
            "{\"error\":\"This user does not exist\"}, and a bogus route 401 "
            "{\"error\":\"Invalid username or password.\"} - three distinct shapes, so absence "
            "is separable from a wrong route. A lowercase handle 307-redirects to its uppercase "
            "form, so the answer is compared case-insensitively. Organizations answer 404 on this "
            "route and 200 on /api/organizations/{value}/overview, so an organization is recorded "
            "as a different answer and never as Not found for a person. The deployed host "
            "re-asked both fixtures on 2026-12-06 and answered the absent handle with HTTP 404, "
            "application/json, 36 bytes, body digest b6dd23fcee6b008d - the same bytes the "
            "capture recorded - which is why the absent shape below is declared from the host's "
            "own answer, and the host then ran that rule on 2026-12-06T08:42Z: the absent handle "
            "classified as NOT_FOUND and the existing one as FOUND, verdict verified. That verdict "
            "is what admitted the platform."
        ),
    ),
    # ---------------------------------------------------------------- 2026-12-07
    # Five platforms whose answers were captured on 2026-12-07 from a hosting-provider
    # egress, an existing handle and a handle that cannot exist asked in the same
    # session (phase3-evidence/platform-captures-2026-12-07.md). Three of them answer in
    # a shape this collector could not read before this release; each shape was added
    # with its own declaration rule, its own verification signals and its own tests, so
    # none of the three is read by approximation.
    Platform(
        name="x",
        display_name="X",
        category="social",
        api_template="https://api.x.com/i/users/username_available.json?username={value}",
        profile_template="https://x.com/{value}",
        base_url="https://api.x.com",
        detection="json_status_word",
        identifier_field="",
        # The word, not the boolean beside it: the endpoint answers valid:false for a
        # taken name and valid:false for a name it will not accept, so the boolean
        # cannot tell the two apart and the reason word can.
        status_path=("reason",),
        present_status_values=("taken",),
        absent_status_values=("available",),
        absent_http_statuses=(),
        status_discriminator_capture=(
            "Captured 2026-12-07 from a hosting-provider egress, one request each, no retry: "
            "'elonmusk' answered {\"valid\":false,\"reason\":\"taken\"} and "
            "'zzq9x4k2m7p1' (a handle that cannot exist) answered "
            "{\"valid\":true,\"reason\":\"available\"}. The same endpoint answered "
            "{\"valid\":false,\"reason\":\"invalid_username\"} for a name below X's minimum "
            "length and for one above its maximum, which is why only the reason word decides "
            "and every other word is unknown."
        ),
        # Five, not four: X's own endpoint answers a 4-character name with
        # reason:"invalid_username" ("Your username must be longer than 4 characters"),
        # so a four-character handle would be sent for an answer X cannot give.
        handle_pattern=r"^[A-Za-z0-9_]{5,15}$",
        policy_url="https://x.com/en/tos",
        policy_note=(
            "One unauthenticated request per handle to the public availability endpoint; no "
            "timeline, profile body or follower data is requested, and no authentication, key "
            "or account is used."
        ),
        rate_limit_note=(
            "Unauthenticated requests are rate limited per IP; 429 is reported as rate limited "
            "and never as an absence."
        ),
        notes=(
            "The availability endpoint, not the profile page: the logged-out profile page is a "
            "JavaScript shell that answers 404 for an unknown handle, which cannot be told from "
            "a bot block. 'taken' means the name is in use at that moment; it does not say by "
            "whom, and a suspended account's name is not available."
        ),
    ),
    Platform(
        name="youtube",
        display_name="YouTube",
        category="video",
        api_template="https://www.youtube.com/@{value}",
        profile_template="https://www.youtube.com/@{value}",
        base_url="https://www.youtube.com",
        detection="html_status",
        identifier_field="",
        status_discriminator_capture=(
            "Captured 2026-12-07 from a hosting-provider egress: https://www.youtube.com/@github "
            "and https://www.youtube.com/@nasa answered 200, and "
            "https://www.youtube.com/@zzq9x4k2m7p1v8t3w6y0 answered 404, with no redirect and "
            "no challenge on any of the three."
        ),
        handle_pattern=r"^[A-Za-z0-9._-]{3,30}$",
        policy_url="https://www.youtube.com/t/terms",
        policy_note=(
            "One unauthenticated request to the public channel address a person would open; the "
            "page body is not read and no video, comment or subscriber data is collected."
        ),
        rate_limit_note=(
            "429 and the consent redirect are reported as rate limited or unknown, never as an "
            "absence."
        ),
        notes=(
            "A 404 means the handle is not a channel at that moment. YouTube also answers 200 "
            "with a consent page from some networks, which is recorded as unknown because the "
            "page does not confirm an account."
        ),
    ),
    Platform(
        name="tiktok",
        display_name="TikTok",
        category="video",
        api_template="https://www.tiktok.com/oembed?url=https://www.tiktok.com/@{value}",
        profile_template="https://www.tiktok.com/@{value}",
        base_url="https://www.tiktok.com",
        detection="html_status",
        identifier_field="",
        absent_http_statuses=(400,),
        status_discriminator_capture=(
            "Captured 2026-12-07 from a hosting-provider egress: the oembed endpoint answered "
            "200 with the author record for 'nasa' and 400 for "
            "'zzq9x4k2m7p1v8t3w6y0'. 400 is a generic client error, so this absence rests on "
            "the run's own control request as well: when the control does not get the same 400, "
            "the absence is withdrawn to unknown."
        ),
        handle_pattern=r"^[A-Za-z0-9._]{2,24}$",
        policy_url="https://www.tiktok.com/legal/page/row/terms-of-service/en",
        policy_note=(
            "One unauthenticated request to the public oembed endpoint for a profile address; it "
            "returns the author record only, and no video, comment or follower data is collected."
        ),
        rate_limit_note=(
            "The endpoint throttles per IP and may answer 403; that is reported as a blocked "
            "check, never as an absence."
        ),
        notes=(
            "400 is the weakest absence in the catalog: it is also what the endpoint answers to a "
            "malformed query. The control request is what separates the two, and without its "
            "agreement the answer is unknown."
        ),
    ),
    Platform(
        name="telegram",
        display_name="Telegram",
        category="social",
        api_template="https://t.me/{value}",
        profile_template="https://t.me/{value}",
        base_url="https://t.me",
        detection="html_marker",
        identifier_field="",
        # Both answers are HTTP 200, so the status says nothing and this block is the signal.
        present_marker="tgme_page_title",
        absent_http_statuses=(),
        status_discriminator_capture=(
            "Captured 2026-12-07 from a hosting-provider egress, one request each: "
            "https://t.me/telegram answered HTTP 200 with a tgme_page_title block, and "
            "https://t.me/zzq9x4k2m7p1v8t3w6y0 answered HTTP 200 with no such block - so the "
            "status is not the signal and the block is."
        ),
        handle_pattern=r"^[A-Za-z][A-Za-z0-9_]{3,31}$",
        policy_url="https://telegram.org/tos",
        policy_note=(
            "One unauthenticated request to the public t.me page; the body is searched for one "
            "block and nothing else is read from it - no name, bio, member count or message."
        ),
        rate_limit_note=(
            "t.me answers 429 when a network asks too often; that is reported as rate limited, "
            "never as an absence."
        ),
        notes=(
            "A public username, channel or group all carry the same title block, so a hit means "
            "the name is in use on Telegram, not that a person holds it."
        ),
    ),
    Platform(
        name="linkedin",
        display_name="LinkedIn",
        category="career",
        api_template="https://www.linkedin.com/in/{value}",
        profile_template="https://www.linkedin.com/in/{value}",
        base_url="https://www.linkedin.com",
        # Can confirm and can never deny: a name nobody holds is answered 999, which is the
        # same status a blocked request gets, so the two cannot be told apart.
        detection="html_present_only",
        identifier_field="",
        absent_http_statuses=(),
        status_discriminator_capture=(
            "Captured 2026-12-07 from a hosting-provider egress: "
            "https://www.linkedin.com/in/williamhgates answered 200 and a handle that cannot "
            "exist answered 999, the status LinkedIn also gives a blocked request, so a missing "
            "account and a refusal look the same and this platform can never produce NOT_FOUND."
        ),
        handle_pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{2,99}$",
        policy_url="https://www.linkedin.com/legal/user-agreement",
        policy_note=(
            "One unauthenticated request to a public profile address; the body is never read, "
            "and the check records only that the address resolves to a profile."
        ),
        rate_limit_note="999, 429 and 403 are reported as blocked or unknown, never as an absence.",
        notes=(
            "Held disabled. A logged-out profile request can also be answered 200 by its login "
            "wall, so a 200 is only a claim about the address, and the platform has no negative "
            "signal at all. Enable it only after a capture shows a logged-out 200 that cannot "
            "also be the wall."
        ),
        enabled_by_default=False,
        disabled_reason=(
            "Can only confirm: its answer for a name nobody holds (HTTP 999) is the same answer "
            "it gives a blocked request, so it has no negative signal, and its logged-out 200 can "
            "also be its login wall. Held until a capture shows the wall is distinguishable."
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
        "twitter",
        "The same service as x, which is admitted under its own entry: twitter is not a second "
        "platform, and asking both would double the requests for one answer.",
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
    # --- Phase 3.2 candidates: probed 2026-12-05, not admitted. -------------
    (
        "npm",
        "Blocked: the registry answered 403 with a Cloudflare 'Just a moment...' challenge page for "
        "both the existing and the absent handle (observed 2026-12-05), so no existence signal is "
        "available without defeating a bot challenge.",
    ),
    (
        "twitch",
        "Authentication required: the public users endpoint answered 401 'OAuth token is missing' "
        "for both probes (observed 2026-12-05). The catalog admits no source that needs a key.",
    ),
    (
        "hackerone",
        "The profile endpoint answered 404 for both an existing and an absent handle (observed "
        "2026-12-05); it could not be shown to distinguish the two, so it is not registered.",
    ),
    (
        "bitbucket",
        "The users endpoint answered 404 for both probes (observed 2026-12-05): the known account "
        "probe did not resolve either, so the endpoint is unverified rather than negative. Re-probe "
        "with a confirmed account before admitting.",
    ),
    (
        "lemmy",
        "The person endpoint answered 404 'couldnt_find_person' for both probes (observed "
        "2026-12-05); no distinction between existing and absent was shown.",
    ),
    (
        "codeforces",
        "Ambiguous absence: an absent handle is answered with HTTP 400 and status FAILED, not a "
        "404 or an empty record (observed 2026-12-05), so absence cannot be separated from a "
        "malformed request.",
    ),
    (
        "bluesky",
        "The handle resolution endpoint answers HTTP 400 InvalidRequest for an absent handle "
        "(observed 2026-12-05) and returns a DID rather than the requested handle, so neither the "
        "absence nor the match is clean.",
    ),
    (
        "stackoverflow",
        "The users endpoint answers 200 with an empty items list for an absent handle (a clean "
        "absence), but the record carries a display name and the endpoint is a fuzzy search, so a "
        "returned name cannot be compared to the requested handle.",
    ),
    (
        "wikipedia",
        "The users API normalises the handle (underscores become spaces) and marks absence with a "
        "'missing' key inside a 200 response (observed 2026-12-05), so neither an exact match nor a "
        "documented 404 exists.",
    ),
    (
        "duolingo",
        "The account list is nested under 'users' and absence is an empty list inside a 200 "
        "response (observed 2026-12-05). The interpreter reads a top-level record list, so this "
        "needs a shape change that was not made in this batch.",
    ),
    (
        "pypi",
        "The project page answered 200 with the same HTML shell for both probes (observed "
        "2026-12-05), so the response is not an existence signal.",
    ),
    (
        "soundcloud",
        "The profile page does distinguish (200 for an existing handle, 404 for an absent one, "
        "observed 2026-12-05), but only as an HTML application shell. A page-level hit is an "
        "unverified indicator, not an account record, and the catalog admits no indicator-only "
        "source yet.",
    ),
    (
        "vimeo",
        "The user endpoint answers 404 for an absent handle, but the record it returns for an "
        "existing one carries a numeric id and a display name and no field equal to the requested "
        "handle (observed 2026-12-05), so a returned record cannot be compared to the handle.",
    ),
)

# The lookup covers the identifier sources too: a stored source row can be one of
# them, and a caller that resolves a row to its platform must not come back empty.
_BY_NAME = {platform.name: platform for platform in PLATFORMS + IDENTIFIER_PLATFORMS}


def platform_by_name(name: str) -> Platform | None:
    """Return a catalog platform by name, case-insensitively."""
    return _BY_NAME.get(name.strip().lower())


def names(platforms: Iterable[Platform] = PLATFORMS) -> tuple[str, ...]:
    """Names of the given platforms, in catalog order."""
    return tuple(platform.name for platform in platforms)


# The identifier sources (email, phone) live beside their collectors, in
# ``app.collectors.identifier_platforms``. They are deliberately *not* part of
# ``PLATFORMS``: this tuple is the username catalog, every entry in it is a
# username probe, and a test pins its shape. The registry merges the two.
