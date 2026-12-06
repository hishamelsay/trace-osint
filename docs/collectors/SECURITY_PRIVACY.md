# Security and privacy considerations

What the collector touches, what it refuses to touch, and which controls stop a
request from becoming something else.

> Started in Phase 3.0 and kept current: the declared-basis section was added in
> Phase 4, and the credential position below covers the identifier sources added
> with the email and phone adapters.

## What is contacted, and how

- **Public endpoints only.** The thirteen username entries take no account, API
  key, token, cookie or session: `Platform.requires_auth` is `False` for every one
  of them, and no code path adds a credential to their requests. The three
  identifier sources are the one exception, and it is written down here rather
  than implied: gravatar needs no credential, `haveibeenpwned` and
  `twilio_lookup` are key-gated through `Credentials` in
  `app/collectors/identifiers.py` (HIBP_API_KEY, TWILIO_ACCOUNT_SID,
  TWILIO_AUTH_TOKEN), and all three ship with `enabled_by_default=False`, so a
  default build holds no credential and calls none of them.
- **One request per platform per handle.** No pagination, no crawling, no
  enumeration of nearby handles, no polling loop.
- **Only the platforms that can answer for the target's kind.** A target is a
  username, an email address or a phone number, and a platform declares the
  kinds it can check. A pair the platform cannot answer for is not planned at
  all, so the value is never URL-encoded into a request to it. The thirteen
  username entries declare `username` only, so an email address or a phone number
  produces no task against any of them; the three identifier sources declare
  `email` or `phone` and ship disabled. On a default build an email or a phone
  therefore produces no request at all, because sending it to a platform that
  cannot answer would disclose the value for a transport status.
- **A descriptive User-Agent.** The application sends `TRACE_USER_AGENT`, which
  defaults to `TraceOSINT/0.1 (academic research project)`, so an operator on the
  other side can see what is happening and block it if they want. The capture
  scripts in `scripts/` send
  `trace-osint-collector-research/0.1 (public account-existence check)` instead,
  and the committed evidence records which string asked for each probe.
- **The platform sees the tool's egress address and that string.** It does not
  see the user, the investigation, or any other target.

## What is stored

| Stored | Not stored |
| --- | --- |
| the handle being checked (it is the target the user entered) | the response body |
| `state`, `verification_status`, `confidence` | display name, bio, avatar, follower counts |
| one evidence sentence naming the platform and what it answered | posts, comments, email addresses, links from the profile |
| the public profile URL | headers, cookies, or any credential |
| the timestamp of the check | anything about other targets |

The response body is parsed to classify and then discarded. A reviewer reading
the findings table sees a sentence about an account's existence, not a profile.

## The declared basis

A run has a basis or it does not happen. `POST /api/scan` asks the operator to confirm
the sentence the interface shows, word for word: "This is my own account, or the owner
agreed to this check." A request without that confirmation is refused with `400` and
the same sentence, and nothing is written; a `false` is not stored as a record of a
declined check, because the run never existed.

When the confirmation is given, the investigation stores `consent_declared` (boolean)
and `consent_declared_at` (UTC), and the audit entry says the operator **declared**
permission. The system cannot verify the declaration: it does not know whose account
the target is, and no field, sentence or log entry claims otherwise. A row with a NULL
basis is a row written before this gate existed, not a run that slipped through it.

Three paths are not gated yet, and this is recorded rather than implied: the developer
route `POST /api/investigations`, the local HTML create form, and `POST
/api/investigations/{id}/run`. The first two store an investigation with no basis; the
third starts a run for an investigation that may have none. The gate stands on
`POST /api/scan` today, which is the screen the sentence belongs to.

## Network controls

Every request goes through the engine's single HTTP path, which already
enforces:

- **Host allowlist.** Only hosts of registered sources are reachable, so a
  collector cannot be pointed at an arbitrary host.
- **DNS pinning.** The address that was validated is the address that is
  contacted, so a DNS answer cannot change between the check and the request.
- **Redirect validation.** Each hop is re-checked against the same policy, up to
  three hops by default; a redirect into an unapproved host is refused.
- **Response size cap.** A body larger than the configured maximum is not read
  into memory.
- **Timeouts, retries with backoff, a per-host interval and a concurrency
  ceiling.** A slow or hostile platform cannot stall the run or be hammered.

A collector never opens a socket of its own: `UsernameCollector.check` takes a
`Fetcher` and the engine passes its own request manager.

## What the collector will not do

- No evasion. No proxy rotation, no IP switching, no cookie replay, no header
  spoofing beyond the honest User-Agent, no captcha solving, no JavaScript
  rendering to get past a challenge.
- No authentication, so no use of the user's own accounts to see more.
- No fallback when a platform blocks the request: a `403`, a `429` or a challenge
  page is recorded as a blocked check, and the check stops there.
- No guessing. A platform whose response cannot distinguish exists from
  not-exists is excluded rather than approximated (twenty-two are, with the
  observed reason recorded).
- No breach data. `haveibeenpwned` is in the catalog with its reason and is
  switched off: holding and displaying breach records about people who did not
  ask to be in them is the question Decision AA leaves unanswered.
- No unverified platform runs by default. Twelve of the thirteen catalog entries
  were verified end to end against the live endpoints; reddit was not, so it
  carries `enabled_by_default=False` with the reason and the registration script
  skips it. Checking it takes a deliberate `--include-disabled`.

## Policy position

Each platform carries the URL of the policy that permits ordinary requests to
its public endpoints, and a note on its rate limit. The capture in
`phase3-evidence/platform-probes.json` checked that those URLs resolve. Two
caveats are recorded honestly:

- Codeberg's policy page currently answers with a consent interstitial rather
  than the text, so the policy was not read during the capture.
- Rate limits for gitlab, codeberg and keybase were not observable from the
  response headers of these requests, so the recorded notes are documentation,
  not measurement, and are marked as such.

## Threat model

| Threat | Control |
| --- | --- |
| A handle that tries to change the request (path traversal, query injection) | Handles are validated per platform and percent-encoded into the catalog's template; the URL host and path come from code, never from the handle |
| A malicious or unexpected JSON body | Parsed with the standard library, shape-checked, and never evaluated or interpolated into a command |
| A huge or endless response | Size cap and total timeout in the request manager |
| A platform impersonating another through a redirect | Each hop is validated; the response's own identifier must match the handle |
| Log injection through a platform-controlled string | Log records carry the platform name from the catalog and an exception class, not response content |
| Resource exhaustion by checking many platforms | Concurrency ceiling in the engine and in `CollectorRunner`, plus the per-host interval |
| A reviewer mistaking a match for an identification | The evidence sentence says the opposite in every `FOUND` record, and the schema has no field that could merge two platform results into one person |

## Privacy and retention

- A username is personal data even when it is public. The tool stores it because
  it is the target of the investigation, and stores the minimum needed to show
  what was checked.
- Findings live in the investigation's rows; deleting the investigation removes
  them by cascade. There is no separate archive, cache or export of response
  bodies.
- Nothing is sent anywhere except the platform being checked, and only to the
  platforms that can answer for the target's kind. There is no analytics call,
  no third-party lookup and no enrichment service.

## Limits of this document

This is an engineering statement about the code, not a legal opinion. Whether a
particular check is lawful depends on the jurisdiction and the purpose, and that
judgement belongs to the operator. What the code guarantees is narrower and
checkable: public endpoints, no credentials, no evasion, a modest request
volume, an honest identity, and a record of what was observed rather than what
was assumed.
