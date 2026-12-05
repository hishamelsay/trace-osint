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
