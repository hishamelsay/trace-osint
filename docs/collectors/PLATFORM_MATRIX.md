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
| codeberg | code hosting | `https://codeberg.org/api/v1/users/{handle}` | `200`, JSON object, `login: "Codeberg"` | `404`, `{"message":"user redirect does not exist..."}` | Strong: status plus a named record |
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
| instagram | `200` after redirect to `/accounts/login/?next=...` | Login wall; automated collection prohibited by its terms |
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
| dockerhub | package registry | `https://hub.docker.com/v2/users/{handle}/` | `200`, JSON object, `username: "tianon"` | `404`, `{"errinfo":...,"message":"User not found"}` | Strong: status plus a named record |
| mastodon | social (mastodon.social instance) | `https://mastodon.social/api/v1/accounts/lookup?acct={handle}` | `200`, JSON object, `username: "Gargron"` | `404`, `{"error":"Record not found"}` | Strong: status plus a named record |
| chesscom | games | `https://api.chess.com/pub/player/{handle}` | `200`, JSON object, `username: "hikaru"` | `404`, `{"code":0,"message":"User ... not found."}` | Strong: status plus a named record |
| lichess | games | `https://lichess.org/api/user/{handle}` | `200`, JSON object, `username: "thibault"` | `404`, `{"error":"Not found"}` | Strong: status plus a named record |
| mixcloud | audio | `https://api.mixcloud.com/{handle}/` | `200`, JSON object served as `text/javascript`, `username: "bbcradio1"` | `404`, `{"error":{"type":"ResourceNotFoundException",...}}` | Strong: status plus a named record |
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
| npm | `403` with a Cloudflare `Just a moment...` challenge, both probes | Bot challenge; no existence signal without defeating it |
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
| vimeo | `404` `... not found.` for an absent handle; the existing record carries a numeric id and a display name | No field equal to the requested handle, so a returned record cannot be compared to it |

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
| dockerhub | `404` `{"errinfo":...,"message":"User not found"}` | JSON, key `message`, wording "not found" |
| mastodon | `404` `{"error":"Record not found"}` | JSON, key `error`, wording "record not found" |
| chesscom | `404` `{"code":0,"message":"User ... not found."}` | JSON, keys `code`/`message`, wording "not found" |
| lichess | `404` `{"error":"Not found"}` | JSON, key `error`, wording "not found" |
| mixcloud | `404` `{"error":{..."User does not exist."}}` | `text/javascript` or JSON, key `error`, wording "does not exist" |
| gitea | `404` `{"message":"user not found",...}` | JSON, key `message`, wording "user not found" |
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

Two of the controls behind these verdicts were rebuilt on 2026-12-05 instead of inherited from the packs. The route control is the construction the rule states - the existing path plus a bogus segment, query dropped - and 17 of the rows below use it, re-captured beside a fresh absent answer in `phase3-evidence/phase35/route-probes.json`. The rest keep a pack probe that renamed a path segment instead of appending one, which answers whether the endpoint is registered rather than whether the absence answer belongs to the account. Separately, a tier-A row has to show that its existing record names the identifier that was probed, read from the full body in `phase3-evidence/phase35/existing-bodies.json`, because the snippets in `candidates.json` stop at 2000 bytes.

Two platforms had already been held before this wave, and a class change with no recorded reason is how a catalog drifts. Each one's earlier objection and the answer to it, if there is one:

- **codeforces** (A): Phase 3.2 held this because an absent handle is answered with HTTP 400 and status FAILED, so absence could not be separated from a malformed request. Wave 2 answers it: the 400 body carries $.comment = 'handles: User with handle <handle> not found', which names the handle that was asked about and is not the comment a malformed request gets. The detection rests on that comment string, so any other 400 answer is UNKNOWN, never an absence.
- **bitbucket** (excluded): Phase 3.2 held this because the known-account probe did not resolve, leaving the endpoint unverified. Wave 2 verified the workspaces endpoint, which answers about workspace slugs, not about user accounts; the users endpoint answers 404 with only the identifier echoed for both a real slug and an absent one, so no positive control was available for a username (captured 2026-12-05). The objection is not answered: the class change had no evidence behind it, so the platform is held.

Of the 28 platforms this wave documented, **7 are admitted**, 17 are held out pending the user's terms decision, and 4 are held out on shape. The admitted count is what the rules leave standing, not a target.

### Admitted: terms do not restrict automated access

| Platform | Keyed by | Endpoint probed | Existing handle (observed) | Absent handle (observed) | Absence shape | Bogus route (observed) | Signal |
| --- | --- | --- | --- | --- | --- | --- | --- |
| bluesky | DID (handle is mutable alias) | `https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor=bsky.app` | `200`, `application/json; charset=utf-8` | `400`, `application/json; charset=utf-8` | `400`, JSON, `$.error`: `InvalidRequest`, `$.message`: `Profile not found` | `501`, JSON, `error`: `MethodNotImplemented`, `message`: `Method Not Implemented` | Strong: a pinned JSON absence body, and the bogus route answers differently |
| codeforces | handle | `https://codeforces.com/api/user.info?handles=tourist` | `200`, `application/json;charset=UTF-8` | `400`, `application/json;charset=UTF-8` | `400`, JSON, `$.status`: `FAILED`, `$.comment`: `handles: User with handle <handle> not found` | `404`, `text/html;charset=UTF-8` | Strong: a pinned JSON absence body, and the bogus route answers differently |
| gitee | personal space address (slug) | `https://gitee.com/api/v5/users/ld` | `200`, `application/json` | `404`, `application/json` | `404`, JSON, `$.message`: `404 Not Found` | `404`, `text/html; charset=utf-8` | Strong: a pinned JSON absence body, and the bogus route answers differently |
| huggingface | username (case-insensitive per forum thread, not official doc) | `https://huggingface.co/api/users/julien-c/overview` | `200`, `application/json; charset=utf-8` | `404`, `application/json; charset=utf-8` | `404`, JSON, `$.error`: `This user does not exist` | `404`, JSON, `error`: `Sorry, we can't find the page you are looking for.` | Strong: a pinned JSON absence body, and the bogus route answers differently |
| rubygems | handle | `https://rubygems.org/api/v1/profiles/dhh.json` | `200`, `application/json; charset=utf-8` | `404`, `application/json; charset=utf-8` | `404`, JSON, `$.error`: `Not Found` | `404`, `text/html; charset=utf-8` | Strong: a pinned JSON absence body, and the bogus route answers differently |
| sourceforge | username | `https://sourceforge.net/u/beuc/` | `200`, `text/html; charset=utf-8` | `404`, `text/html; charset=utf-8` | `404`, not JSON; distinguished by HTTP status 200 vs 404 on /u/<handle>/ | `404`, `text/html; charset=utf-8` | Indicator: distinguished by HTTP status only, no stable absence body |
| write.as | collection alias | `https://write.as/matt/` | `200`, `text/html; charset=utf-8` | `404`, `text/html; charset=utf-8` | `404`, HTML; status 404 vs 200, absent title 'Page not found' | `404`, `text/html; charset=utf-8` | Indicator: distinguished by HTTP status only, no stable absence body |

What is documented about each of them, and what is not:

| Platform | Handle rule | Profile page | Terms page | Documented gaps |
| --- | --- | --- | --- | --- |
| bluesky | documented: DNS-hostname form; ASCII a-z 0-9 hyphen per label, labels separated by dots, no leading/trailing dot; handles are mutable (https://atproto.com/specs/handle) | (not stated) | https://bsky.social/about/support/tos - no clause restricting automated access was found on the recorded terms page | tos_quote, profile_url |
| codeforces | partial: No charset/length rule published; register page says handle is the username and can be changed once in first 7 days (None) | codeforces.com/profile/<handle> | https://codeforces.com/terms - no clause restricting automated access was found on the recorded terms page | handle_rule, tos_quote |
| gitee | partial: Personal space address (URL slug) is unique, changeable once. No charset/length stated on that page. (https://help.gitee.com/account/personal-namespace-settings) | https://gitee.com/XXX | https://gitee.com/terms - no clause restricting automated access was found on the recorded terms page | handle_rule, tos_quote |
| huggingface | **none published**: no charset or length rule was found | (not stated) | https://huggingface.co/terms-of-service - no clause restricting automated access was found on the recorded terms page | handle_rule, tos_quote, profile_url |
| rubygems | **none published**: no charset or length rule was found | rubygems.org/profiles/<handle> | https://rubygems.org/policies/terms-of-service - no clause restricting automated access was found on the recorded terms page | handle_rule, tos_quote |
| sourceforge | **none published**: no charset or length rule was found | (not stated) | https://slashdotmedia.com/terms-of-use/ - no clause restricting automated access was found on the recorded terms page | handle_rule, tos_quote, profile_url |
| write.as | documented: Blog alias is a unique, unchangeable slug taken from the blog name (example 'Blog for Writing' becomes blog-for-writing); each user has a collection matching their username (API docs) (https://howto.write.as/creating-a-blog) | write.as/<alias> | https://write.as/guidelines - no clause restricting automated access was found on the recorded terms page | tos_quote |

**No collector is added for these 7.** A collector needs a handle rule the platform publishes and a pinned absence shape. 11 of the 28 rows publish no handle rule at all (codewars, crates.io, deviantart, dribbble, exercism, huggingface, itch.io, kaggle, packagist, rubygems, sourceforge), and 4 publish nothing usable - no handle rule, no profile page and no stable absence body (exercism, huggingface, packagist, sourceforge). Inventing a handle pattern to fill the gap is the one thing this catalog does not do, so the entries stay here as documented candidates with their gaps named.

### Held out until the user answers: what each terms clause actually says

These 17 platforms are held out until the user answers, and the hold does not depend on the class: it was set by the user's open question, not by what the clauses say. 11 of them also answered cleanly enough that the terms are the only thing holding them out. The classes below were derived one row at a time from that row's own sentence, and only a class a quoted clause can support is used. **prohibits_automated_access 4 (codewars, flickr, kaggle, soundcloud); prohibits_without_permission 3 (dailymotion, tumblr, youtube); prohibits_automated_access_except_api 1 (vimeo); restricts_to_published_interfaces 1 (bitbucket); restricts_copying_and_use 3 (serverfault, stackoverflow, superuser); requires_written_consent 1 (goodreads); restricts_data_collection 2 (dribbble, itch.io); restricts_purpose 1 (spotify); does_not_govern 1 (deviantart).**

Only 4 of the 17 clauses prohibit the access this check would make. 5 more gate it behind a permission, a licence or a written consent, and do not say whether a call through the published interface is permitted; each names the gate and what would satisfy it. The rest restrict something else - volume, copying, purpose, collection, consent - or were read and do not govern this. Every row that does not settle the question records what its clause does say and, where there is one, what would satisfy the gate. The classification is a reading of each clause, dated 2026-12-05, and not a legal opinion. The guard in the script checks marker words and the presence of a note, not meaning: it can refuse a class the clause's words cannot support, and it cannot tell whether the reading itself is right, so a row that passes it is a row someone read and wrote down.

**bitbucket** (tier excluded) - https://www.atlassian.com/legal/acceptable-use-policy

- Read from the live page on 2026-12-05, quoted verbatim:
    - "Accessing or searching any part of our services by any means other than our publicly supported interfaces (for example, “scraping”)"
- Class: `restricts_to_published_interfaces` - the clause limits access to the platform's published interfaces.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: The clause limits access to publicly supported interfaces and does not say whether an unauthenticated API call is one. A separate bullet also prohibits collecting other people's personal information, including account names.
- Read on 2026-12-05: Bitbucket REST reference, Acceptable Use Policy (the reviewer's reading, not a quotation except where text is in quotes):
    - The REST reference publishes GET /2.0/users/{selected_user} and the anonymous rate limit is 60 requests per hour.
    - Nothing states that unauthenticated use is a publicly supported interface.
- The reading's verdict: the clause does not settle whether a keyless call counts as a publicly supported interface.

**codewars** (tier C) - https://www.codewars.com/about/terms

- Read from the live page on 2026-12-05, quoted verbatim:
    - "“Crawls,” “scrapes,” or “spiders” any page, data or portion of or relating to the Services or Content, including, for example, through the use of any robot, spider or other automatic device, process or means to access the Services for monitoring or copying any of the Content made available through the Services or for any other purpose;"
- Class: `prohibits_automated_access` - the clause prohibits automated access, with no carve-out.
- Does the clause settle whether this check is permitted? Yes: it forbids the access this check would make.
- Reviewer note: The earlier record dropped the quotation marks around each verb and cut the sentence at "process or means", which removed the part saying what is prohibited. The sentence was read from the live page on 2026-12-05 and is quoted in full.

**dailymotion** (tier A) - https://www.dailymotion.com/legal/terms

- Read from the live page on 2026-12-05, quoted verbatim:
    - "Access by means of automated processes is expressly prohibited without a prior written approval of Dailymotion."
- Class: `prohibits_without_permission` - the clause gates automated access behind the platform's prior written permission, and does not say whether a call through its published interface is permitted.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: The clause gates access: automated processes are prohibited "without a prior written approval of Dailymotion". It does not say a call through the published interface is forbidden, so it does not settle this check; what would satisfy the gate is Dailymotion's written approval, which a default run does not have.

**deviantart** (tier C) - https://www.deviantart.com/about/policy/service/

- Read from the live page on 2026-12-05, quoted verbatim:
    - "When a DeviantArt user does not consent to third party use of their Content for Artificial Intelligence Purposes, other users of the Service and third parties accessing the Site are prohibited from using such Content (labeled as "noai" and/or "noimageai") (i) to train an artificial intelligence system, (ii) as input into any previously trained artificial intelligence system, or (iii) to make available any derivative copy unless usage of that copy is subject to conditions at least as restrictive as those set out here."
    - "Users acknowledge that by uploading Content to DeviantArt, third-parties may scrape or otherwise use their works without permission."
- Class: `does_not_govern` - the clause was read and addresses something other than this check.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: Section 24 is about using Content labelled noai or noimageai to train AI systems, and it acknowledges that third parties may scrape; it does not address whether a username exists. Held on shape, not on terms.

**dribbble** (tier C) - https://dribbble.com/terms

- Read from the live page on 2026-12-05, quoted verbatim:
    - "Using any automated system, including without limitation "robots," "spiders," "offline readers," etc., to access the Website or any Services in a manner that sends more request messages to the Dribbble servers than a human can reasonably produce in the same period of time by using a conventional online web browser (except that Dribbble grants the operators of public search engines revocable permission to use spiders to copy materials from our websites for the sole purpose of and solely to the extent necessary for creating publicly available searchable indices of the materials, but not caches or archives of such materials)."
    - "Collecting or harvesting any personally identifiable information or User information, including account names and emails, from the Website or any Services."
- Class: `restricts_data_collection` - the clause prohibits collecting information about people.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: The prohibited-activities list has three items that bear on this. Item 1 forbids copying, distributing or disclosing any part of the site in any medium, by automated or non-automated scraping. Item 2 is the volume limit - more request messages than a human can reasonably produce. Item 7 forbids collecting or harvesting user information, including account names and emails. The class follows item 7, because an existence check reads an account name; the list is not a volume limit alone.
- Note on the read: items 1, 2 and 7 of the prohibited-activities list; item 1 also forbids copying or scraping in any medium.

**flickr** (tier B) - https://www.flickr.com/help/terms

- Read from the live page on 2026-12-05, quoted verbatim:
    - "scraping or otherwise using any data mining, robots or similar data gathering or extraction methods on or in connection with the Services;"
- Class: `prohibits_automated_access` - the clause prohibits automated access, with no carve-out.
- Does the clause settle whether this check is permitted? Yes: it forbids the access this check would make.

**goodreads** (tier C) - https://www.goodreads.com/api/terms

- Read from the live page on 2026-12-05, quoted verbatim:
    - "Not use the API to harvest or index Goodreads data without our explicit written consent."
- Class: `requires_written_consent` - the clause requires explicit written consent before the data may be harvested.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: The API terms require explicit written consent to harvest or index, and the API no longer issues keys, so that consent is not obtainable through it.
- Read on 2026-12-05: Goodreads API terms (the reviewer's reading, not a quotation except where text is in quotes):
    - The API no longer issues new keys.
- The reading's verdict: the written consent the clause requires is not obtainable through the API.

**itch.io** (tier B) - https://itch.io/docs/legal/terms

- Read from the live page on 2026-12-05, quoted verbatim:
    - "Soliciting, harvesting or collecting information about others;"
- Class: `restricts_data_collection` - the clause prohibits collecting information about people.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: The clause prohibits soliciting, harvesting or collecting information about others. It says nothing about automated access, so it does not settle whether this check is permitted.

**kaggle** (tier C) - https://www.kaggle.com/terms

- Read from the live page on 2026-12-05, quoted verbatim:
    - "“Crawls,” “scrapes,” or “spiders” any page, data, or portion of or relating to the Services or Content (through use of manual or automated means);"
- Class: `prohibits_automated_access` - the clause prohibits automated access, with no carve-out.
- Does the clause settle whether this check is permitted? Yes: it forbids the access this check would make.

**serverfault** (tier A) - https://stackoverflow.com/legal/terms-of-service/public

- Read from the live page on 2026-12-05, quoted verbatim:
    - "Any other downloading, copying, or storing of any public Network Content (other than Subscriber Content or content made available via the Stack Overflow API) for other than personal, noncommercial use is expressly prohibited without prior written permission from Stack Overflow or from the copyright holder identified in the copyright notice per the Creative Commons License."
- Class: `restricts_copying_and_use` - the clause restricts copying, downloading or storing public content rather than access.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: Same clause as Stack Overflow: it restricts copying and use, not access.
- Read on 2026-12-05: Stack Exchange API Terms of Use, Public Network Terms, throttle page (the reviewer's reading, not a quotation except where text is in quotes):
    - The API Terms of Use put no restriction on purpose and impose no academic or commercial condition.
    - They require visual attribution to the Stack Exchange Network and incorporation of the Public Network Terms.
    - The throttle page sets 30 requests per second per IP and a shared 10,000-per-day quota without an access_token.
- The reading's verdict: a keyless API call is throttled but not forbidden by these terms; a credentialed client is the documented route.

**soundcloud** (tier B) - https://soundcloud.com/terms-of-use

- Quoted from the recorded capture (the live page could not be read in this pass):
    - "You must not employ scraping or similar techniques to aggregate, repurpose, republish or otherwise make use of any Content."
- Class: `prohibits_automated_access` - the clause prohibits automated access, with no carve-out.
- Does the clause settle whether this check is permitted? Yes: it forbids the access this check would make.
- Reviewer note: The live page answered with a browser-compatibility notice instead of the terms on 2026-12-05, so this quote is the earlier capture's.

**spotify** (tier B) - https://developer.spotify.com/terms

- Read from the live page on 2026-12-05, quoted verbatim:
    - "using any robot, spider, site search/retrieval application, or other tool to retrieve, duplicate, or index any portion of the Spotify Service or Spotify Content (which includes playlist data) or collect information about Spotify users for any unauthorized purpose;"
- Class: `restricts_purpose` - the clause restricts the purpose the data may be used for.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: The sentence is item 1 under "Improper use" in the Developer Terms and is qualified by "for any unauthorized purpose". It does not prohibit automated access by itself; what counts as authorized is set by the developer terms.

**stackoverflow** (tier A) - https://stackoverflow.com/legal/terms-of-service/public

- Read from the live page on 2026-12-05, quoted verbatim:
    - "Any other downloading, copying, or storing of any public Network Content (other than Subscriber Content or content made available via the Stack Overflow API) for other than personal, noncommercial use is expressly prohibited without prior written permission from Stack Overflow or from the copyright holder identified in the copyright notice per the Creative Commons License."
- Class: `restricts_copying_and_use` - the clause restricts copying, downloading or storing public content rather than access.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: The clause restricts downloading, copying or storing public content outside the API and outside personal noncommercial use. It does not say whether an unauthenticated API call is permitted.
- Read on 2026-12-05: Stack Exchange API Terms of Use, Public Network Terms, throttle page (the reviewer's reading, not a quotation except where text is in quotes):
    - The API Terms of Use put no restriction on purpose and impose no academic or commercial condition.
    - They require visual attribution to the Stack Exchange Network and incorporation of the Public Network Terms.
    - The throttle page sets 30 requests per second per IP and a shared 10,000-per-day quota without an access_token.
- The reading's verdict: a keyless API call is throttled but not forbidden by these terms; a credentialed client is the documented route.

**superuser** (tier A) - https://stackoverflow.com/legal/terms-of-service/public

- Read from the live page on 2026-12-05, quoted verbatim:
    - "Any other downloading, copying, or storing of any public Network Content (other than Subscriber Content or content made available via the Stack Overflow API) for other than personal, noncommercial use is expressly prohibited without prior written permission from Stack Overflow or from the copyright holder identified in the copyright notice per the Creative Commons License."
- Class: `restricts_copying_and_use` - the clause restricts copying, downloading or storing public content rather than access.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: Same clause as Stack Overflow: it restricts copying and use, not access.
- Read on 2026-12-05: Stack Exchange API Terms of Use, Public Network Terms, throttle page (the reviewer's reading, not a quotation except where text is in quotes):
    - The API Terms of Use put no restriction on purpose and impose no academic or commercial condition.
    - They require visual attribution to the Stack Exchange Network and incorporation of the Public Network Terms.
    - The throttle page sets 30 requests per second per IP and a shared 10,000-per-day quota without an access_token.
- The reading's verdict: a keyless API call is throttled but not forbidden by these terms; a credentialed client is the documented route.

**tumblr** (tier B) - https://www.tumblr.com/policy/en/terms-of-service

- Read from the live page on 2026-12-05, quoted verbatim:
    - "You may not, without express prior written permission, do any of the following while accessing or using the Services:"
    - "(c) access or search or attempt to access or search the Services by any means (automated or otherwise) other than through our currently available, published interfaces that are provided by Tumblr (and only pursuant to those terms and conditions) or unless permitted by Tumblr's robots.txt file or other robot exclusion mechanisms;"
    - "(d) scrape the Services, and particularly scrape Content (as defined below) from the Services;"
- Class: `prohibits_without_permission` - the clause gates automated access behind the platform's prior written permission, and does not say whether a call through its published interface is permitted.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: The clause is a gate: "You may not, without express prior written permission, do any of the following", and item (c) of the same list forbids reaching the Services by any means other than Tumblr's published interfaces while item (d) prohibits scraping. It does not settle whether a call through a published interface is permitted; what would satisfy the gate is Tumblr's express prior written permission, which a default run does not have.
- Read on 2026-12-05: Tumblr API License Agreement (the reviewer's reading, not a quotation except where text is in quotes):
    - The API agreement requires an API key.
    - API agreement section 9 bars enabling anyone to "investigate, track, monitor, surveil, profile" users.
- The reading's verdict: the interface carve-out needs an API key.

**vimeo** (tier B) - https://vimeo.com/terms

- Read from the live page on 2026-12-05, quoted verbatim:
    - "Access the Services using any automated means (such as robots, botnets, or scrapers) except (1) using our APIs, in accordance with our API License Addendum and the related documentation, (2) in the case of public search engines, in accordance with our robots.txt file; or (3) with our prior written permission;"
- Class: `prohibits_automated_access_except_api` - the clause gates automated access behind the platform's own APIs and their licence, and does not say whether an unkeyed call is permitted.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: The clause gates access: automated means are prohibited "except (1) using our APIs, in accordance with our API License Addendum ... (2) public search engines ... or (3) with our prior written permission". The check calls an API, so whether it falls inside the carve-out turns on the API License Addendum, which requires an eligible account and credentials; the clause does not itself forbid the call. What would satisfy the gate is a keyed client under the Addendum, which a default run does not have.
- Read on 2026-12-05: Vimeo API License Addendum (the reviewer's reading, not a quotation except where text is in quotes):
    - The Addendum requires an eligible account and credentials.
    - Addendum 4.1 forbids using the data for profiling or data mining.
- The reading's verdict: the API carve-out is real but needs credentials and conditions this run does not meet.

**youtube** (tier B) - https://www.youtube.com/t/terms

- Read from the live page on 2026-12-05, quoted verbatim:
    - "access the Service using any automated means (such as robots, botnets or scrapers) except (a) in the case of public search engines, in accordance with YouTube’s robots.txt file; or (b) with YouTube’s prior written permission;"
- Class: `prohibits_without_permission` - the clause gates automated access behind the platform's prior written permission, and does not say whether a call through its published interface is permitted.
- Does the clause settle whether this check is permitted? No.
- Reviewer note: The clause is about automated means and carries a permission route: it prohibits them "except (a) ... public search engines ... or (b) with YouTube's prior written permission". It gates access rather than prohibiting it and does not say whether a call through the published interface is permitted; what would satisfy the gate is YouTube's prior written permission, which a default run does not have.

A keyed client would be a different proposition for the Stack Exchange sites in particular: their API terms set no restriction on purpose and impose no academic or commercial condition, which is why their row is classed as a copying restriction rather than a prohibition. Nothing in this catalog uses such a client yet.

### Held out on shape: the bogus route answers the same as a missing account

These platforms are held out on shape, not on terms: a bogus route under the same API prefix returns the same body as a missing account, so the shape cannot tell an absence from a wrong URL. crates.io is here rather than in the terms list because its recorded clause restricts excessive bulk activity rather than automated access; its class is `restricts_volume` in `terms-findings.json` and the script reads it from there.

| Platform | Keyed by | Existing (observed) | Absent (observed) | Bogus route (observed) |
| --- | --- | --- | --- | --- |
| crates.io | GitHub login (sign-in is GitHub only per crates.io/me; no rule page read) | `200`, `application/json` | `404`, `application/json` | `404`, `application/json` |
| exercism | handle | `200`, `text/html; charset=utf-8` | `404`, `text/html; charset=utf-8` | `404`, `text/html; charset=utf-8` |
| hackerrank | username | `200`, `application/json; charset=utf-8` | `404`, `application/json; charset=utf-8` | `404`, `application/json; charset=utf-8` |
| packagist | username (vendor name) | `200`, `text/html; charset=UTF-8` | `404`, `text/html; charset=UTF-8` | `404`, `text/html; charset=UTF-8` |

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
