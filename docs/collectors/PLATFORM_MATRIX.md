# Platform selection matrix (Phase 3.1)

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

Five of these are enabled by default; reddit is in the catalog and switched off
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
