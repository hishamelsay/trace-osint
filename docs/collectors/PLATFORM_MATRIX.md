# Platform selection matrix (Phase 3.2)

Which public platforms a username can be checked against, why each one is in or
out, and what was actually observed when the decision was checked.

Every claim in the "observed" columns comes from the capture recorded in
`phase3-evidence/platform-probes.json` (32 public GET requests - 12
existing-handle, 6 absent-handle, 6 policy-page and 8 excluded-platform - with no
authentication, captured 2026-12-05T14:34:19Z by
`scripts/capture_platform_evidence.py`). Where a claim has not been checked, it
is labelled **unverified** and is not used to justify a decision.

## Selection criteria

A platform is included only when all four hold:

1. **Public and unauthenticated.** The check works with no account, key, cookie
   or login. A platform that needs authentication is out, because the tool has
   no business holding those credentials for a footprinting check.
2. **Unambiguous existence signal.** The platform answers with a record that
   names the account, or with a clean "no such account" answer. A page that
   answers the same way for both cases is out, because it manufactures false
   positives.
3. **Policy that permits the request.** The platform publishes terms allowing
   ordinary HTTP requests to its public endpoints at a modest rate, and the
   policy URL is recorded beside the platform so a reviewer can check it.
4. **Existence only.** The check records whether the account exists. It does not
   collect profile contents, posts, followers or personal details.

## Selected platforms

Twelve of these are enabled by default; reddit is in the catalog and switched off
(see its decision below).

| Platform | Category | Endpoint | Existing handle (observed) | Absent handle (observed) | Signal |
| --- | --- | --- | --- | --- | --- |
| github | code hosting | `https://api.github.com/users/{handle}` | `200`, JSON object, `login: "torvalds"` | `404`, `{"message":"Not Found"}` | Strong: status plus a named record |
| gitlab | code hosting | `https://gitlab.com/api/v4/users?username={handle}` | `200`, JSON array, `username: "stanhu"` | `200`, `[]` | Strong: empty list is explicit |
| codeberg | code hosting | `https://codeberg.org/api/v1/users/{handle}` | `200`, JSON object, `login: "Codeberg"` | `404`, `{"message":"user redirect does not exist…"}` | Strong: status plus a named record |
| reddit | social | `https://www.reddit.com/user/{handle}/about.json` | `403`, HTML block page | `403`, HTML block page | **None observed** from a plain HTTP client; kept in the catalog, **disabled by default**, not operational |
| hackernews | community | `https://hacker-news.firebaseio.com/v0/user/{handle}.json` | `200`, JSON object, `id: "pg"` | `200`, `null` | Strong: `null` is explicit |
| keybase | identity | `https://keybase.io/_/api/1.0/user/lookup.json?username={handle}` | `200`, `them.basics.username: "max"` | `200`, `status.code: 205`, no `them` key | Strong: named record, explicit not-found code |

Rate limits and policy pages, as observed on the same capture:

| Platform | Rate-limit evidence | Policy page |
| --- | --- | --- |
| github | `x-ratelimit-limit: 60`, `x-ratelimit-remaining` counted down across the three probes | `200` |
| gitlab | no rate-limit headers returned on these requests; the documented limit is per IP (**unverified**) | `200` |
| codeberg | no rate-limit headers returned (**unverified**) | `200`, but the page currently serves a consent interstitial (`Cookie monster!` with a meta refresh), so the policy text was not read during the capture |
| reddit | every request was refused before a rate-limit header could be read | `200` (Data API Terms page) |
| hackernews | no rate-limit headers; the API is a static JSON store | `200` (the `HackerNews/API` repository page) |
| keybase | no rate-limit headers on these requests (**unverified**) | `200` |

### The reddit decision (signed off 2026-12-05)

Reddit is the one platform whose documented behaviour the capture could not
reproduce. `about.json` answered `403` with an HTML body for an existing
account, a second existing account and a handle that cannot exist. From this
network the endpoint gives no existence signal at all.

**Decision: reddit stays in the catalog and is not enabled by default.** The
catalog carries `enabled_by_default=False` with the reason, so
`scripts/register_platforms.py` does not register it on a fresh database, and a
run therefore cannot check it by accident. Its detection is not described as
operational anywhere, and it will not be until a capture from the deployment
network shows a clean existing/absent pair.

Phase 3.2.3 also removed the absent shape reddit used to declare. A shape that
was never observed is a guess, and a guessed absence signal is the one thing
this catalog does not carry; until a capture shows reddit's own absent body, any
404 from reddit is `UNKNOWN`.

The collector is not removed: disabling is a default, not a deletion. An
operator who has verified the endpoint from their own network can register it
deliberately with `--include-disabled`, and the collector will record `ERROR`
(never "not found") if the block is still there.

## Excluded platforms

Each exclusion is a decision about the response signal, not a judgement about
the site. The observed column is what a plain HTTP client received for a handle
that does not exist.

| Platform | Observed for an absent handle | Why it is out |
| --- | --- | --- |
| instagram | `200` after redirect to `/accounts/login/?next=…` | Login wall; automated collection prohibited by its terms |
| facebook | `200`, generic application shell | Same response for existing and absent handles; terms prohibit automated collection |
| x | `404`, JavaScript application shell | No unauthenticated API (auth and paid access required); a `404` from a non-browser client cannot be told apart from a bot block |
| twitter | (same service as x) | Same reason |
| tiktok | `200`, generic page titled `TikTok - Make Your Day` | Status is not an existence signal without bypassing protections |
| linkedin | `999` | Its bot-block status; terms prohibit automated access |
| telegram | `200`, page titled `Telegram: Contact @<handle>` for a handle that does not exist | The page is generated for any handle, so it cannot distinguish exists from not-exists |
| discord | `200`, generic application shell for a bogus user id | No public profile endpoint; the API requires a bot token |
| snapchat | `308` redirect to `/@<handle>` | No public profile API; terms prohibit automated access |

Two of these deserve a note, because the earlier working assumption was wrong
and the capture corrected it:

- **x** was assumed to answer `200` for unknown handles. From this client it
  answered `404` with a JavaScript shell. Neither status is usable, but the
  reason recorded in code now matches what was seen rather than what was
  remembered.
- **telegram** does answer `200` for an unknown handle, with the handle echoed
  in the title. That is exactly the ambiguous signal the criterion excludes.

## What this matrix does not claim

- It says nothing about platforms not listed. Absence from this file is not a
  judgement about them.
- It is a snapshot. Platform behaviour changes without notice; the capture
  script exists so the snapshot can be retaken and diffed.
- It does not claim any check is complete coverage of a person. A handle that
  exists on five platforms is five existence facts, not one identity.

## Phase 3.1 refresh

The capture was repeated on 2026-12-05T16:15:09Z
(`phase3-evidence/platform-probes-2026-12-05T16-15-09Z.json`) and diffed against
the Phase 3.0 capture in `phase3-evidence/CAPTURE_DIFF.md`: 32 probes, 0 drifted.
Every decision in the matrix above still rests on what the platforms answer
today. Reddit answered `403` for both the existing and the absent handle again,
which is why it stays disabled.

## Phase 3.2 expansion (2026-12-05)

Twenty further candidates were probed on 2026-12-05 with the same discipline the
first five were admitted under: one public GET to a handle known to exist and one
to a handle that cannot exist, no authentication, no retries. The capture is
`phase3-evidence/platform-candidates-2026-12-05T16-32-48Z.json` (40 probes) and
the per-candidate verdicts are in `phase3-evidence/CANDIDATE_VERDICTS.md`, built
from that capture by `scripts/build_candidate_verdicts.py` so the table and the
catalog cannot disagree.

**Seven were admitted. Thirteen were not, and none of the thirteen was
registered.** The catalog now holds thirteen entries, twelve of them enabled by
default.

### Admitted

| Platform | Category | Endpoint | Existing handle (observed) | Absent handle (observed) | Signal |
| --- | --- | --- | --- | --- | --- |
| devto | community | `https://dev.to/api/users/by_username?url={handle}` | `200`, JSON object, `username: "ben"` | `404`, `{"error":"not found","status":404}` | Strong: status plus a named record |
| dockerhub | package registry | `https://hub.docker.com/v2/users/{handle}/` | `200`, JSON object, `username: "tianon"` | `404`, `{"errinfo":…,"message":"User not found"}` | Strong: status plus a named record |
| mastodon | social (mastodon.social instance) | `https://mastodon.social/api/v1/accounts/lookup?acct={handle}` | `200`, JSON object, `username: "Gargron"` | `404`, `{"error":"Record not found"}` | Strong: status plus a named record |
| chesscom | games | `https://api.chess.com/pub/player/{handle}` | `200`, JSON object, `username: "hikaru"` | `404`, `{"code":0,"message":"User … not found."}` | Strong: status plus a named record |
| lichess | games | `https://lichess.org/api/user/{handle}` | `200`, JSON object, `username: "thibault"` | `404`, `{"error":"Not found"}` | Strong: status plus a named record |
| mixcloud | audio | `https://api.mixcloud.com/{handle}/` | `200`, JSON object served as `text/javascript`, `username: "bbcradio1"` | `404`, `{"error":{"type":"ResourceNotFoundException",…}}` | Strong: status plus a named record |
| gitea | code hosting (gitea.com instance) | `https://gitea.com/api/v1/users/{handle}` | `200`, JSON object, `login: "gitea"` | `404`, `{"message":"user not found"}` | Strong: status plus a named record |

Two of the seven are instance-scoped and the catalog entry says so: `mastodon`
covers the mastodon.social instance, not the fediverse, and `gitea` covers the
gitea.com instance, not Gitea servers generally. A `NOT_FOUND` from either means
"not on that instance".

Rate limits and policy pages for the seven were not re-observed in this capture
(the probe recorded each platform's published policy URL beside it, and the
catalog carries that URL and a rate-limit note). **Treat those two columns as
unverified for this batch** and re-check them on the next refresh.

### Excluded

Every exclusion below is a decision about the observed response, not about the
site. The middle column is what a plain HTTP client received for a handle that
cannot exist; where the existing handle is named, that is what it received too.

| Platform | Observed | Why it is out |
| --- | --- | --- |
| npm | `403` with a Cloudflare `Just a moment…` challenge, both probes | Bot challenge; no existence signal without defeating it |
| twitch | `401` `{"error":"Unauthorized","status":401,"message":"OAuth token is missing"}`, both probes | Authentication required; the catalog admits no source that needs a key |
| hackerone | `404` `{"status":404,"error":"Not Found"}`, both probes | Could not be shown to distinguish exists from not-exists |
| bitbucket | `404`, both probes (the known-account probe did not resolve either) | Endpoint unverified rather than negative; re-probe with a confirmed account |
| lemmy | `404` `{"error":"couldnt_find_person"}`, both probes | No distinction shown |
| codeforces | absent handle answered `400` `status: FAILED` | Absence cannot be separated from a malformed request |
| bluesky | absent handle answered `400` `InvalidRequest`; the record is a DID | Neither the absence nor the match is clean |
| stackoverflow | `200` with `items: []` for an absent handle (a clean absence) | The endpoint is a fuzzy search and the record carries a display name, so a returned name cannot be compared to the handle |
| wikipedia | `200` with a `missing` key for an absent handle; the handle `Jimbo_Wales` came back as `name: "Jimbo Wales"` | The API normalises the handle, so there is neither an exact match nor a documented `404` |
| duolingo | `200` with `users: []` for an absent handle | The record list is nested under `users`; the interpreter reads a top-level list, so this needs a shape change not made in this batch |
| pypi | `200` with the same HTML shell for both probes | The status is not an existence signal |
| soundcloud | `200` for an existing handle, `404` for an absent one, both HTML | It does distinguish, but only at page level. A page-level hit is an unverified indicator, not an account record, and the catalog admits no indicator-only source yet |
| vimeo | `404` `… not found.` for an absent handle; the existing record carries a numeric id and a display name | No field equal to the requested handle, so a returned record cannot be compared to it |

Three of the thirteen are worth separating from the rest, because they are not
failures of the platform:

- **soundcloud** distinguishes cleanly (`200`/`404`) and would be the strongest
  candidate for a future batch if the owner wants indicator-class sources. It is
  out today because the evidence class is different, not because the signal is
  missing.
- **stackoverflow**, **wikipedia** and **duolingo** each answer with a clean,
  documented absence on `200`, but in a shape or with a field the interpreter
  does not compare today. Each is a small, separate change: a nested record list,
  or a name that is not the handle.
- **bitbucket** was probed with an account name that did not resolve, so its
  result says nothing about the endpoint. It needs one re-probe, not a decision.

### What the expansion did not change

The admission rule, the closed error vocabulary, the rule that no
platform-written string is stored in a finding, the per-platform fixtures, the
FastAPI and request-manager path, and reddit's disabled state are all unchanged.
No schema change was needed: platforms are rows registered from data, and the
capture is evidence, not a table.

## Phase 3.2.1: what an absence has to look like

The 3.2 expansion admitted platforms on a clean existing/absent pair, and the
independent review of that commit found the pair was being read too loosely: any
404 counted as an absence. The catalog now carries the absent shape of every
platform that documents one - content type, body keys and wording - and the
interpreter requires all three before it records a negative finding.

| Platform | Absent response (recorded) | Shape the catalog now requires |
| --- | --- | --- |
| github | `404` `{"message":"Not Found"}` | JSON, key `message`, wording "not found" |
| codeberg | `404` `{"message":"user does not exist [id: 0]"}` | JSON, key `message`, wording "does not exist" |
| devto | `404` `{"error":"not found","status":404}` | JSON, keys `error`/`status`, wording "not found" |
| dockerhub | `404` `{"errinfo":…,"message":"User not found"}` | JSON, key `message`, wording "not found" |
| mastodon | `404` `{"error":"Record not found"}` | JSON, key `error`, wording "record not found" |
| chesscom | `404` `{"code":0,"message":"User … not found."}` | JSON, keys `code`/`message`, wording "not found" |
| lichess | `404` `{"error":"Not found"}` | JSON, key `error`, wording "not found" |
| mixcloud | `404` `{"error":{…"User does not exist."}}` | `text/javascript` or JSON, key `error`, wording "does not exist" |
| gitea | `404` `{"message":"user not found",…}` | JSON, key `message`, wording "user not found" |
| gitlab | `200` `[]` | unchanged: an empty list is the absence |
| hackernews | `200` `null` | unchanged: a null record is the absence |
| keybase | `200` `status.code: 205` | unchanged: the platform's own code is the absence |
| reddit | `403` for both probes | unchanged, and still disabled |

Anything else a platform answers with a 404 is `UNKNOWN` with
`absent_shape_unverified`. The computed per-platform result, including a foreign
404 for comparison, is `phase3-evidence/phase321/ABSENT_SHAPE_MATRIX.md`.

### Phase 3.4: the route 404, per platform, measured under the API prefix

A 404 in the platform's own shape only means "absent" if a bogus route under the same
API prefix does not answer the same body. `scripts/capture_route_404_evidence.py`
asks for both, live (`phase3-evidence/phase34/ROUTE_404_COMPARISON.md`). The 3.2.4
capture probed the site root instead and is superseded.

| Platform | Absent account | Bogus route, same prefix | Verdict |
| --- | --- | --- | --- |
| github | `404` JSON, `message` | the same JSON object | **same shape: absence is an indicator (0.5)** |
| mixcloud | `404` `User does not exist.` | `404` `Upload does not exist.` | distinct: verified (0.9) |
| devto / mastodon / lichess | `404` JSON, named key | `404` `text/html` | distinct: verified |
| codeberg / gitea | `404` JSON, `message` | `404` `text/plain` | distinct: verified |
| dockerhub | `404` `User not found` | `404` `404: Page Not Found` | distinct: verified |
| chesscom | `404` `code: 0` | `404` `code: 0`, different message | distinct: verified |

`Platform.absent_shape_shared_with_route` records the verdict, and
`tests/test_absent_shape_route_and_limits.py` fails if the catalog and the capture
disagree.

## Phase 3.6: the wave-2 platforms (2026-12-05)

This section is generated by `scripts/build_catalog_section.py` from files committed beside it: `phase3-evidence/phase35/candidate-verdicts.json` and `candidates.json` (what each endpoint answered, and the body it answered with), `phase3-evidence/phase36/inputs/platform_docs-b3f6458a.json` (the handle rule and the terms page for each platform) and `phase3-evidence/phase36/inputs/platform-probes-academic-gov-f6debfae.json` (the identifier-keyed families). The script refuses to run without them. No value below is typed by hand.

Of the 28 platforms this wave documented, **8 are admitted**, 17 are held out because their terms restrict automated access, and 3 are held out on shape. The admitted count is what the rules leave standing, not a target.

### Admitted: terms do not restrict automated access

| Platform | Keyed by | Endpoint probed | Existing handle (observed) | Absent handle (observed) | Absence shape | Bogus route (observed) | Signal |
| --- | --- | --- | --- | --- | --- | --- | --- |
| bluesky | DID (handle is mutable alias) | `https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor=bsky.app` | `200`, `application/json; charset=utf-8` | `400`, `application/json; charset=utf-8` | `400`, JSON, `$.error`: `InvalidRequest`, `$.message`: `Profile not found` | `501`, JSON, `error`: `MethodNotImplemented`, `message`: `Method Not Implemented` | Strong: a pinned JSON absence body, and the bogus route answers differently |
| codeforces | handle | `https://codeforces.com/api/user.info?handles=tourist` | `200`, `application/json;charset=UTF-8` | `400`, `application/json;charset=UTF-8` | `400`, JSON, `$.status`: `FAILED`, `$.comment`: `handles: User with handle <handle> not found` | `404`, `text/html;charset=UTF-8` | Strong: a pinned JSON absence body, and the bogus route answers differently |
| gitee | personal space address (slug) | `https://gitee.com/api/v5/users/ld` | `200`, `application/json` | `404`, `application/json` | `404`, JSON, `$.message`: `404 Not Found` | `404`, `text/html; charset=utf-8` | Strong: a pinned JSON absence body, and the bogus route answers differently |
| huggingface | username (case-insensitive per forum thread, not official doc) | `https://huggingface.co/api/users/julien-c/overview` | `200`, `application/json; charset=utf-8` | `404`, `application/json; charset=utf-8` | `404`, JSON, `$.error`: `This user does not exist` | `404`, JSON, `error`: `Sorry, we can't find the page you are looking for.` | Strong: a pinned JSON absence body, and the bogus route answers differently |
| packagist | username (vendor name) | `https://packagist.org/users/fabpot/` | `200`, `text/html; charset=UTF-8` | `404`, `text/html; charset=UTF-8` | `404`, not JSON; status 200 vs 404 on /users/<handle>/ | `404`, `text/html; charset=UTF-8` | Indicator: distinguished by HTTP status only, no stable absence body |
| rubygems | handle | `https://rubygems.org/api/v1/profiles/dhh.json` | `200`, `application/json; charset=utf-8` | `404`, `application/json; charset=utf-8` | `404`, JSON, `$.error`: `Not Found` | `404`, `text/html; charset=utf-8` | Strong: a pinned JSON absence body, and the bogus route answers differently |
| sourceforge | username | `https://sourceforge.net/u/beuc/` | `200`, `text/html; charset=utf-8` | `404`, `text/html; charset=utf-8` | `404`, not JSON; distinguished by HTTP status 200 vs 404 on /u/<handle>/ | `404`, `text/html; charset=utf-8` | Indicator: distinguished by HTTP status only, no stable absence body |
| write.as | collection alias | `https://write.as/matt/` | `200`, `text/html; charset=utf-8` | `404`, `text/html; charset=utf-8` | `404`, HTML; status 404 vs 200, absent title 'Page not found' | `404`, `text/html; charset=utf-8` | Indicator: distinguished by HTTP status only, no stable absence body |

What is documented about each of them, and what is not:

| Platform | Handle rule | Profile page | Terms page | Documented gaps |
| --- | --- | --- | --- | --- |
| bluesky | documented: DNS-hostname form; ASCII a-z 0-9 hyphen per label, labels separated by dots, no leading/trailing dot; handles are mutable (https://atproto.com/specs/handle) | (not stated) | https://bsky.social/about/support/tos - no automation clause found | tos_quote, profile_url |
| codeforces | partial: No charset/length rule published; register page says handle is the username and can be changed once in first 7 days (None) | codeforces.com/profile/<handle> | https://codeforces.com/terms - no automation clause found | handle_rule, tos_quote |
| gitee | partial: Personal space address (URL slug) is unique, changeable once. No charset/length stated on that page. (https://help.gitee.com/account/personal-namespace-settings) | https://gitee.com/XXX | https://gitee.com/terms - no automation clause found | handle_rule, tos_quote |
| huggingface | **none published**: no charset or length rule was found | (not stated) | https://huggingface.co/terms-of-service - no automation clause found | handle_rule, tos_quote, profile_url |
| packagist | **none published**: no charset or length rule was found | (not stated) | https://packagist.org/apidoc - no automation clause found | handle_rule, tos_quote, profile_url |
| rubygems | **none published**: no charset or length rule was found | rubygems.org/profiles/<handle> | https://rubygems.org/policies/terms-of-service - no automation clause found | handle_rule, tos_quote |
| sourceforge | **none published**: no charset or length rule was found | (not stated) | https://slashdotmedia.com/terms-of-use/ - no automation clause found | handle_rule, tos_quote, profile_url |
| write.as | documented: Blog alias is a unique, unchangeable slug taken from the blog name (example 'Blog for Writing' becomes blog-for-writing); each user has a collection matching their username (API docs) (https://howto.write.as/creating-a-blog) | write.as/<alias> | https://write.as/guidelines - no automation clause found | tos_quote |

**No collector is added for these 8.** A collector needs a handle rule the platform publishes and a pinned absence shape. 11 of the 28 rows publish no handle rule at all (codewars, crates.io, deviantart, dribbble, exercism, huggingface, itch.io, kaggle, packagist, rubygems, sourceforge), and 4 publish nothing usable - no handle rule, no profile page and no stable absence body (exercism, huggingface, packagist, sourceforge). Inventing a handle pattern to fill the gap is the one thing this catalog does not do, so the entries stay here as documented candidates with their gaps named.

### Held out until the user answers: terms restrict automated access

These 17 platforms each publish a clause that restricts automated access; 14 of them also answered cleanly enough to be admitted on shape. **9 prohibit automated access outright, 7 permit it only through a credentialed official API with conditions a default run does not meet, and 1 is held out on a recorded section heading whose clause has not been read.** None of them is admitted until the user decides. The clause is quoted from the recorded capture, with the page it came from; anything the capture elided is marked outside the quotation, and the four carve-out documents that were read by hand are recorded as a reading, not as a quotation.

**bitbucket** (tier A) - https://www.atlassian.com/legal/acceptable-use-policy

- "Accessing or searching any part of our services by any means other than our publicly supported interfaces (for example, "scraping")"
- Held out: automated access is permitted only through a credentialed official API.
- Read on 2026-12-05: Bitbucket REST reference, Acceptable Use Policy (the reviewer's reading, not a quotation except where text is in quotes):
    - The REST reference publishes GET /2.0/users/{selected_user} and the anonymous rate limit is 60 requests per hour.
    - Nothing states that unauthenticated use is a publicly supported interface.
    - A separate acceptable-use bullet prohibits "collecting or gathering other people's personal information (including account names or information)".
- The reading's verdict: ambiguous: an endpoint exists, but the permission is not stated.

**codewars** (tier A) - https://www.codewars.com/about/terms

- "Crawls, scrapes, or spiders any page, data or portion of or relating to the Services or Content, including, for example, through the use of any robot, spider or other automatic device, process or means"
- Held out: the clause prohibits automated access outright.

**dailymotion** (tier A) - https://www.dailymotion.com/legal/terms

- "Access by means of automated processes (e.g. robots, botnets, scrapers, etc.) endangers the proper functioning of our Service"
- The recorded capture elides part of this sentence with "..."; only the text above was captured.
- Recorded clause reference: clause 2.6.
- Held out: the clause prohibits automated access outright.

**deviantart** (tier C) - https://www.deviantart.com/about/policy/service/

- The capture records a section heading, **"Data Scraping & Machine Learning Activities"**, and no operative sentence. It is held out on the heading alone; the clause itself has not been read.

**dribbble** (tier C) - https://dribbble.com/terms

- "Using any automated system, including without limitation "robots," "spiders," "offline readers," etc., to access the Website or any Services in a manner that sends more request messages to the Dribbble servers than a human can reasonably produce"
- Held out: the clause prohibits automated access outright.
- The recorded clause is qualified by volume (more requests than a human can reasonably produce); it is held out as written.

**flickr** (tier B) - https://www.flickr.com/help/terms

- "scraping or otherwise using any data mining, robots or similar data gathering or extraction methods on or in connection with the Services"
- Held out: the clause prohibits automated access outright.

**goodreads** (tier C) - https://www.goodreads.com/api/terms

- "Not use the API to harvest or index Goodreads data without our explicit written consent."
- Held out: automated access is permitted only through a credentialed official API.
- The recorded clause is the API terms: harvesting or indexing requires explicit written consent.

**itch.io** (tier B) - https://itch.io/docs/legal/terms

- "Soliciting, harvesting or collecting information about others;"
- Held out: the clause prohibits automated access outright.
- The recorded text is one item of a prohibited-conduct list.

**kaggle** (tier B) - https://www.kaggle.com/terms

- "Crawls," "scrapes," or "spiders" any page, data, or portion of or relating to the Services or Content (through use of manual or automated means);
- Held out: the clause prohibits automated access outright.

**serverfault** (tier A) - https://stackoverflow.com/legal/terms-of-service/public

- "Any other downloading, copying, or storing of any public Network Content (other than Subscriber Content or content made available via the Stack Overflow API) for other than personal, noncommercial use is expressly prohibited without prior written permission from Stack Overflow or from the copyright holder"
- Held out: automated access is permitted only through a credentialed official API.
- Read on 2026-12-05: Stack Exchange API Terms of Use, Public Network Terms, throttle page (the reviewer's reading, not a quotation except where text is in quotes):
    - The API Terms of Use put no restriction on purpose and impose no academic or commercial condition.
    - They require visual attribution to the Stack Exchange Network and incorporation of the Public Network Terms.
    - The throttle page sets 30 requests per second per IP and a shared 10,000-per-day quota without an access_token.
- The reading's verdict: no keyless existence lookup; a credentialed API path is possible later.

**soundcloud** (tier B) - https://soundcloud.com/terms-of-use

- "You must not employ scraping or similar techniques to aggregate, repurpose, republish or otherwise make use of any Content."
- Held out: the clause prohibits automated access outright.

**spotify** (tier B) - https://developer.spotify.com/terms

- "using any robot, spider, site search/retrieval application, or other tool to retrieve, duplicate, or index any portion of the Spotify Service or Spotify Content (which includes playlist data) or collect information about Spotify users for any unauthorized purpose"
- Held out: the clause prohibits automated access outright.

**stackoverflow** (tier A) - https://stackoverflow.com/legal/terms-of-service/public

- "Any other downloading, copying, or storing of any public Network Content (other than Subscriber Content or content made available via the Stack Overflow API) for other than personal, noncommercial use is expressly prohibited without prior written permission from Stack Overflow or from the copyright holder"
- Held out: automated access is permitted only through a credentialed official API.
- Read on 2026-12-05: Stack Exchange API Terms of Use, Public Network Terms, throttle page (the reviewer's reading, not a quotation except where text is in quotes):
    - The API Terms of Use put no restriction on purpose and impose no academic or commercial condition.
    - They require visual attribution to the Stack Exchange Network and incorporation of the Public Network Terms.
    - The throttle page sets 30 requests per second per IP and a shared 10,000-per-day quota without an access_token.
- The reading's verdict: no keyless existence lookup; a credentialed API path is possible later.

**superuser** (tier A) - https://stackoverflow.com/legal/terms-of-service/public

- "Any other downloading, copying, or storing of any public Network Content (other than Subscriber Content or content made available via the Stack Overflow API) for other than personal, noncommercial use is expressly prohibited without prior written permission from Stack Overflow or from the copyright holder"
- Held out: automated access is permitted only through a credentialed official API.
- Read on 2026-12-05: Stack Exchange API Terms of Use, Public Network Terms, throttle page (the reviewer's reading, not a quotation except where text is in quotes):
    - The API Terms of Use put no restriction on purpose and impose no academic or commercial condition.
    - They require visual attribution to the Stack Exchange Network and incorporation of the Public Network Terms.
    - The throttle page sets 30 requests per second per IP and a shared 10,000-per-day quota without an access_token.
- The reading's verdict: no keyless existence lookup; a credentialed API path is possible later.

**tumblr** (tier B) - https://www.tumblr.com/policy/en/terms-of-service

- "access or search or attempt to access or search the Services by any means (automated or otherwise) other than through our currently available, published interfaces"
- Recorded clause reference: clause under 'Limitations on Automated Use'.
- Held out: automated access is permitted only through a credentialed official API.
- Read on 2026-12-05: Tumblr API agreement, Terms of Service (the reviewer's reading, not a quotation except where text is in quotes):
    - The API agreement requires an API key.
    - Clause (d) prohibits scraping with no carve-out.
    - API agreement section 9 bars enabling anyone to "investigate, track, monitor, surveil, profile" users.
- The reading's verdict: no keyless existence lookup.

**vimeo** (tier B) - https://vimeo.com/terms

- "Access the Services using any automated means (such as robots, botnets, or scrapers) except (1) using our APIs"
- "(2) in the case of public search engines, in accordance with our robots.txt file; or (3) with our prior written permission"
- The recorded capture elides part of this sentence with "..."; only the text above was captured.
- Held out: automated access is permitted only through a credentialed official API.
- Read on 2026-12-05: Vimeo Developer Addendum (the reviewer's reading, not a quotation except where text is in quotes):
    - The Developer Addendum requires an eligible account and credentials.
    - Addendum 4.1 forbids using the data for profiling or data mining.
- The reading's verdict: no keyless existence lookup.

**youtube** (tier B) - https://www.youtube.com/t/terms

- "access the Service using any automated means (such as robots, botnets or scrapers) except (a) in the case of public search engines, in accordance with YouTube's robots.txt file; or (b) with YouTube's prior written permission"
- Held out: the clause prohibits automated access outright.

A credentialed API path is possible later for the Stack Exchange sites in particular: their terms set no restriction on purpose and impose no academic or commercial condition, so a keyed client that attributes the network and honours the throttle would be a different proposition from a keyless check. Nothing in this catalog uses it yet, and none of the above is a legal opinion: it records what the pages say and who read them.

### Held out on shape: the bogus route answers the same as a missing account

These three publish no automation clause, but a bogus route under the same API prefix returns the same body as a missing account, so the shape cannot tell an absence from a wrong URL. crates.io is here rather than in the terms list because its recorded clause restricts excessive bulk activity, not automated access; its class is recorded as `restricts_excess_only` in `terms-findings.json` and the script reads it from there.

| Platform | Keyed by | Existing (observed) | Absent (observed) | Bogus route (observed) |
| --- | --- | --- | --- | --- |
| crates.io | GitHub login (sign-in is GitHub only per crates.io/me; no rule page read) | `200`, `application/json` | `404`, `application/json` | `404`, `application/json` |
| exercism | handle | `200`, `text/html; charset=utf-8` | `404`, `text/html; charset=utf-8` | `404`, `text/html; charset=utf-8` |
| hackerrank | username | `200`, `application/json; charset=utf-8` | `404`, `application/json; charset=utf-8` | `404`, `application/json; charset=utf-8` |

### Not in the handle model: the identifier-keyed families

The academic, company-register and open-data platforms are keyed by an identifier, not a username: an ORCID iD, a DOI, a company number, a filing accession number or an opaque id. None of them can be asked "does this handle exist", so none is forced into the handle model, and no new kind was invented to hold them. They are recorded here as a family with what each one answered, so a later phase can decide whether an identifier-keyed check is worth building at all.

| Platform | Identifier | Kind | Existing | Absent | Distinguishes |
| --- | --- | --- | --- | --- | --- |
| orcid | ORCID iD | numeric_id | `200` | `404` | yes |
| researchgate | profile slug | person_handle | `403` | `(not stated)` | no |
| academia.edu | profile id / name slug | numeric_id | `403` | `(not stated)` | no |
| semanticscholar | authorId | numeric_id | `200` | `404` | yes |
| dblp | dblp person id (pid) | opaque_id | `202` | `(not stated)` | no |
| arxiv | arXiv author identifier slug / author-name query | opaque_id | `200` | `404` | yes |
| opencorporates | jurisdiction code + company number | company_id | `200` | `404` | yes |
| companieshouse | company number | company_id | `200` | `404` | yes |
| sec_edgar | CIK | numeric_id | `200` | `404` | yes |
| gleif | LEI (Legal Entity Identifier) | company_id | `200` | `404` | yes |
| open_canada | CKAN username or user UUID | person_handle | `403` | `403` | no |

The same applies inside the wave: the Stack Exchange sites (stackoverflow, superuser, serverfault) are keyed by numeric user id, goodreads by numeric user id and spotify by an opaque user id. They appear above only in the terms list, never as handle-keyed sources.
