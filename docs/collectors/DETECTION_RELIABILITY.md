# Detection reliability assessment (Phase 3.1)

What the collector is allowed to conclude from a response, how strong that
conclusion is, and where it can still be wrong.

The governing rule: **a response that does not answer the question is never
recorded as an answer.** A block, a challenge page, a rate limit, a server error
and a transport failure all mean "no information about the account", and they are
stored that way.

> **Status.** This document was written in Phase 3.1, when the catalog held six
> entries. The sections through "Failure classification (Phase 3.1)" describe that
> phase and its capture, and they are kept as the record of it. The policy in force
> is the one in the Phase 3.2.1, 3.2.3 and 3.4 sections below and in
> `app/collectors/detection.py`. The decision table and the confidence model in this
> file have been corrected to match it, and the catalog now holds thirteen entries,
> twelve of them enabled.

## The three fields

| Field | Question it answers | Values |
| --- | --- | --- |
| `state` | What did the platform say about this handle? | `FOUND`, `NOT_FOUND`, `UNKNOWN`, `RATE_LIMITED`, `ERROR` |
| `verification_status` | How well is that supported? | `VERIFIED` (the platform itself answered), `INDICATOR` (a page suggests it), `INCONCLUSIVE` (nothing usable) |
| `confidence` | How strong is the evidence for existence at that moment? | `0.95` confirmed record, `0.9` verified absence, `0.5` a weaker indicator (an absence the platform's own bogus route also answers, or a page-level hit), `0.6` a page-level absence marker, `null` otherwise |

`confidence` is about the evidence for **existence**. It is not the probability
that the account belongs to a particular person, and no field in the schema
carries that claim.

### The confidence model (signed off 2026-12-05)

`0.95` and `0.9` are **evidence-strength scores on a fixed, documented scale,
not calibrated probabilities.**

| Score | What it encodes |
| --- | --- |
| `0.95` | the platform's own API record named this handle |
| `0.9` | the platform's own clean absence answer, verified: an empty array, a null record, a platform status code, or a `404` in the absent shape the catalog records and that the platform's own bogus-route answer does not share |
| `0.6` | a page-level not-found marker (reserved; no catalog platform uses it) |
| `0.5` | an absence in the platform's own `404` shape that its bogus-route answer also returns (github), or a page that mentions the handle (reserved; no catalog platform uses it) |
| `null` | no evidence either way |

What these numbers do not mean:

- They are not "95% likely this account is real", and they are certainly not
  "95% likely this is the person".
- They are not calibrated against any dataset. No labelled ground truth exists
  for these platforms, so a calibration claim would be invented.
- They are not comparable across platforms in a statistical sense. They record
  which class of evidence produced the finding.
- **No measured precision or recall is claimed anywhere in this project.** The
  capture verifies response shapes and the two end states per platform; it is
  not an evaluation against ground truth.

## The decision table

This is the complete policy, as implemented in `app/collectors/detection.py` and
pinned by `tests/test_collectors.py`.

| Response | `state` | `verification_status` | `confidence` |
| --- | --- | --- | --- |
| no response (transport failure) | `ERROR` | `INCONCLUSIVE` | - |
| no response, retries exhausted on a rate-limit status | `RATE_LIMITED` | `INCONCLUSIVE` | - |
| `429` | `RATE_LIMITED` | `INCONCLUSIVE` | - |
| `403` with `x-ratelimit-remaining: 0` or `retry-after` | `RATE_LIMITED` | `INCONCLUSIVE` | - |
| `401`, or `403` without rate-limit headers | `ERROR` | `INCONCLUSIVE` | - |
| `500` and above | `ERROR` | `INCONCLUSIVE` | - |
| `404` in the platform's declared absent shape, distinct from its bogus-route answer | `NOT_FOUND` | `VERIFIED` | `0.9` |
| `404` in the declared shape, but the platform's own bogus route answers the same body (github) | `NOT_FOUND` | `INDICATOR` | `0.5` |
| any other `404`: bare, HTML, a proxy or block page, or the right keys with the wrong wording | `UNKNOWN` | `INCONCLUSIVE` | - (`absent_shape_unverified`) |
| any other status (3xx, other 2xx) | `UNKNOWN` | `INCONCLUSIVE` | - |
| `200`, body is not JSON | `UNKNOWN` | `INCONCLUSIVE` | - |
| `200`, JSON array, empty | `NOT_FOUND` | `VERIFIED` | `0.9` |
| `200`, JSON null body, or null/absent identifier field | `NOT_FOUND` | `VERIFIED` | `0.9` |
| `200`, record names this handle | `FOUND` | `VERIFIED` | `0.95` |
| `200`, record names a different handle | `UNKNOWN` | `INCONCLUSIVE` | - (`detail.returned_identifier`) |
| `200`, record has no usable identifier field | `UNKNOWN` | `INCONCLUSIVE` | - |
| `200`, JSON of the wrong shape | `UNKNOWN` | `INCONCLUSIVE` | - |
| `200`, page with a not-found marker | `NOT_FOUND` | `INDICATOR` | `0.6` |
| `200`, page mentioning the handle | `FOUND` | `INDICATOR` | `0.5` |
| handle fails the platform's own pattern | `UNKNOWN` | `INCONCLUSIVE` | - (no request is made) |

The three `404` rows are the Phase 3.2.1 rule, set out in full below. The single
`404 -> NOT_FOUND, verified, 0.9` row this table carried in Phase 3.1 was the
defect that rule fixed: it read any 404 as a verified absence.

No catalog platform uses the `page` shape. It exists for a future platform whose
only signal is HTML, and it is capped at `INDICATOR` precisely because a page
cannot prove existence the way an API record can.

## Measured reliability (Phase 3.1, the six-entry catalog)

Observed on 2026-12-05 (`phase3-evidence/platform-probes.json`), one existing and
one impossible handle per platform, plain HTTP client, no authentication.

| Platform | Existing handle | Absent handle | What the collector records | Verdict |
| --- | --- | --- | --- | --- |
| github | `200` + `login` | `404` | `FOUND 0.95` / `NOT_FOUND 0.9` | verified against live responses |
| gitlab | `200` + `username` in an array | `200` + `[]` | `FOUND 0.95` / `NOT_FOUND 0.9` | verified against live responses |
| codeberg | `200` + `login` | `404` | `FOUND 0.95` / `NOT_FOUND 0.9` | verified against live responses |
| hackernews | `200` + `id` | `200` + `null` | `FOUND 0.95` / `NOT_FOUND 0.9` | verified against live responses |
| keybase | `200` + `them.basics.username` | `200` + `status.code 205`, no `them` | `FOUND 0.95` / `NOT_FOUND 0.9` | verified against live responses |
| reddit | `403` + HTML | `403` + HTML | `ERROR`, inconclusive, for both | **no usable signal** from this network; disabled by default and not operational |

Five of the six platforms answered exactly the way the catalog says, including
the two shapes that are easy to get wrong: Hacker News answers `null` as the
whole body, and Keybase answers a not-found code with the record key missing
entirely. Both are now covered by fixtures taken from the observed bodies.

The capture above is the Phase 3.1 one and covers the six entries that existed
then. The seven entries admitted in Phase 3.2 and the wave-2 candidates each have
their own recorded pair and verdict in `PLATFORM_MATRIX.md`, and the absent shape
of every entry is measured in `phase3-evidence/phase321/ABSENT_SHAPE_MATRIX.md`.

Reddit's result is the reason the assessment matters: a collector that treated a
`403` as "not found" would have produced two confident false negatives per check
against a live platform. It records `ERROR` instead.

## False positives

A false positive is a `FOUND` for an account that does not exist, or that is not
the one asked about.

| Mechanism | Mitigation | Residual risk |
| --- | --- | --- |
| A `200` challenge or error page read as a profile | Body must parse as JSON of the documented shape, and the identifier field must name the handle | Low |
| A redirect to a login or a different profile | The identifier must equal the requested handle; a different one is `UNKNOWN` with the returned identifier recorded | Low |
| A platform answering `200` for any handle | Excluded from the catalog: telegram, tiktok, discord, facebook, instagram were observed doing exactly this | Low, because those platforms are out |
| Case differences (`Alice` vs `alice`) | Compared case-insensitively, because platforms treat handles as case-insensitive | Negligible |
| A handle that was renamed and now belongs to someone else | Cannot be detected from a single check; the platform returns the new owner's record | **Real**, unfixable at this layer |
| Two different people using the same handle on different platforms | Not a collector question: the output is one existence fact per platform checked - thirteen in the current catalog - and never a claim that they are one person | **Real**, and the schema has no field that could merge them |

## False negatives

A false negative is `NOT_FOUND` for an account that exists, or `UNKNOWN` where a
definite answer was possible.

| Mechanism | Mitigation | Residual risk |
| --- | --- | --- |
| Account deleted, suspended or made private | Nothing to mitigate: `404` means "not there at the time of the check", and the evidence says so | **Real**, and correctly reported |
| Rate limit or block | Recorded as `RATE_LIMITED`/`ERROR`, never as absence | Low |
| Wrong spelling, or a platform-specific alias | Validation runs first and refuses a handle the platform cannot have | Low |
| A platform that requires authentication for the check | Excluded by the selection criteria | Low |
| Platform-side inconsistency (cached `404` right after signup) | Re-checking later is the only remedy | Low |
| Reddit from a blocked network | The result is `ERROR`, so the operator sees "unknown", not "absent" | **Real**, documented |

## What the reliability assessment does not claim

- No precision or recall figure is claimed for the catalog. The capture
  verifies the response shapes and the two end states per platform; it is not a
  statistical evaluation against a ground-truth dataset, and presenting one
  number as if it were would be fabricated precision.
- No claim is made about behaviour from a different network, at a different rate,
  or with a different client. Reddit already shows that the network changes the
  answer.
- No claim is made that a `FOUND` identifies a person. It identifies an account
  that exists at the time of the check.

## Failure classification (Phase 3.1)

The five states are the project's fixed vocabulary, so the *reason* a check
produced no answer lives beside them: every non-definitive detection carries
`detail.error_class` from one closed list in `app/collectors/detection.py`
(`ERROR_CLASSES`). It separates the cases that need different responses from an
operator - a DNS failure from a rate limit, a connect timeout from a total one, a
transient `5xx` from one that survived the retry budget, a network-policy block
from a redirect the policy refuses - while the stored state stays small.

Two rules go with it:

* **No two classes share an evidence sentence.** A reader can tell the situations
  apart from the finding text alone; `tests/test_collector_errors.py` asserts it,
  and asserts that every class is reachable and that none is invented at a call
  site.
* **No response text is stored, with no exception clause.** A sentence says what
  was observed and what it does not prove. Structured facts go in `detail` as
  short, fixed-vocabulary values: a record naming a different account leaves
  whether the identifier matched, whether it was handle-shaped and how many came
  back - never the identifier. A value copied from a record is kept only when it
  is a token from a known vocabulary, so a body cannot smuggle text into a
  finding.

The per-platform lists are in `EDGE_CASES.md`; the shape-change guard (a record
that loses its identifier field is `UNKNOWN` plus a warning, never an absence) is
covered there and in `tests/test_collector_edge_cases.py`.

## Phase 3.2.1: a 404 is not an absence signal

The independent review of `cd8b870` found the defect that matters most in this
layer: any HTTP 404 was stored as `NOT_FOUND`, verified, confidence 0.9, with no
check of the body, the content type or the shape. A WAF page, a CDN error, an
nginx "upstream gone" page and a Cloudflare challenge all come back as 404, and
all of them were being stored as "this account does not exist, verified".

The project's own capture shows why that is wrong: bitbucket, hackerone and the
lemmy probe all answered 404 for handles that exist.

**The rule now.** A 404 is a negative finding only when the response is the
platform's own absent-account shape, declared per platform in the catalog:

* the media type, parsed to the part before the `;`, has to equal one the
  platform uses for that response (`absent_content_types`),
* the body has to parse as JSON whose set of leaf paths equals the captured set
  exactly (`absent_body_fields`) - an extra key is a different shape, not a
  match,
* and each declared value has to fullmatch its pattern from end to end, matched
  case-insensitively at most and never stored.

Every other 404 - bare, HTML, JSON from a proxy, or the right keys with the wrong
wording - is `UNKNOWN` with `error_class = absent_shape_unverified`, and the
observation is recorded so an operator can see the shape changed. A platform that
declares no absent shape at all can never produce a negative finding from a 404.

The evidence score for a shape-verified absence is unchanged at 0.9: the class of
evidence is the same, what changed is that it is now actually checked.
`phase3-evidence/phase321/ABSENT_SHAPE_MATRIX.md` shows the result for all
thirteen catalog entries, computed from the catalog and the capture by
`scripts/build_absent_shape_matrix.py`.

### Phase 3.2.3: the rule is structural, and that was the whole defect

The review of `5908919` read the code instead of the tests and found that all
three checks were textual, so the rule was weaker than its own docstring:

* the wording was `re.search`ed over the whole body, so a gateway body saying
  "not found" anywhere passed;
* only the presence of the declared keys was tested, so a backend error body with
  one overlapping key passed;
* the non-JSON branch accepted the wording with no key requirement at all, so an
  HTML block page with a lying `application/json` header passed;
* the content type was a substring test, so `text/html; application/json` passed;
* `Retry-After` used `str.isdigit`, which is true for `^2` and for Arabic-Indic
  digits, and `int` then raised out of the interpreter;
* reddit declared an absent shape although its probe was a 403 with an HTML body,
  which is a guessed signal in a catalog that forbids them.

What changed: the rule now parses the media type and compares it for equality;
requires the body to parse as JSON; compares the body's leaf paths with the
declared paths for equality; and fullmatches each declared value from end to end.
There is no text fallback. Reddit declares no absent shape until its absence is
captured. `Retry-After` accepts `^[0-9]{1,6}$` and nothing else.

Every bypass above is a test in `tests/test_absent_shape_rule.py`, written with
the words a real gateway, proxy or backend error uses rather than a fixture that
happens to avoid them. The per-platform measurement is
`phase3-evidence/phase323/ABSENT_SHAPE_STRICTNESS.md`.

Three smaller defects were fixed in the same pass, all of them variants of the
same rule (no platform-written text in a finding, no guessed label):

* **`Retry-After`** was stored verbatim, in the evidence and in
  `detail["retry_after"]`. It is now parsed into `retry_after_seconds` (ASCII
  digits only, `^[0-9]{1,6}$`), or recorded as the fixed label `"unreadable"`.
  The header value is never kept.
* **Transport failures** copied the client's error message into the evidence.
  They now record the failure class and a fixed sentence per class
  (`TRANSPORT_REASONS`); the message is used only to classify, never stored.
* **A spent retry budget with no parseable status** was labelled `RATE_LIMITED`.
  It is now `UNKNOWN`: a rate limit is recorded only when a 429 was observed.

## Phase 3.4: the route probe, measured properly

Phase 3.2.4 asked each platform for a missing account and for a missing route, but the
route probe was the site root. That only proves "not shared with the root", and for a
platform whose API lives under a prefix (`/api/users/...`, `/api/v1/...`) it says
nothing about the prefix that matters. `scripts/capture_route_404_evidence.py` now
probes a bogus segment under the same API prefix - the account URL's path plus one
undefined segment, with any query dropped, because appending to `?acct={value}` only
repeats the absence lookup with a different value - and captures the site root beside
it for comparison. The new capture is `phase3-evidence/phase34/`; the 3.2.4 capture is
left untouched as the record of what was measured then.

| Platform | Absent account | Bogus route, same prefix | Verdict |
| --- | --- | --- | --- |
| github | `404` JSON, `message` | the same JSON object, whitespace only | **shared: indicator (0.5)** |
| codeberg / gitea | `404` JSON | `404` `text/plain` `404 page not found` | distinct: verified |
| devto | `404` `{"error":"not found","status":404}` | `404` `text/html` | distinct: verified |
| dockerhub | `404` `User not found` | `404` `404: Page Not Found` | distinct: verified |
| mastodon | `404` `Record not found` | `404` `text/html` | distinct: verified |
| chesscom | `404` `code: 0` | `404` `code: 0`, different message | distinct: verified |
| lichess | `404` JSON | `404` `text/html` | distinct: verified |
| mixcloud | `404` `User does not exist.` | `404` `Upload does not exist.` | distinct: verified |

Two corrections follow from the proper probe. **mixcloud is no longer an indicator**: the
site root answers the identical body, but a bogus route under the API prefix answers
`Upload does not exist.` against the account's `User does not exist.`, and the declared
rule pins that message, so a wrong URL cannot satisfy it. **GitHub remains an indicator**
- its route body is the same JSON object. The catalog flag and the capture are pinned to
each other by `tests/test_absent_shape_route_and_limits.py`, which recomputes the verdict
from the recorded bodies.

### The three limits closed in the same phase

* **The confidence explanation is composed from the row.** It used to name a class from
  the score alone, so a GitHub absence at 0.50 was explained as "a page mentioned the
  identifier" and a confirmed hit at 0.90 as "the documented absence signal". It now
  takes the state, the verification, the stored evidence sentence and the platform, and
  quotes the evidence sentence it used. A result with no evidence sentence says the
  evidence is missing; a score that matches no documented class is reported as a
  disagreement. Omitting the evidence is a `TypeError`, not a plausible paragraph.
* **Append-only is enforced in the database.** Migration 0006 adds triggers that refuse
  every update to `audit_log` except the one redaction that writes the fixed tombstone,
  and refuse every delete. A bulk `UPDATE` through the session, which skipped the ORM
  guard, now fails. The redaction may only write the fixed sentence and must clear the
  subject and detail.
* **Deletion reaches the change history.** A deleted run's earlier answer no longer
  survives in another investigation's change row: `finding_changes.previous_investigation_id`
  records which run wrote the earlier values, and a deletion clears that run's state,
  score, evidence, URL and timestamp, marks the row `previous_redacted_at`, and removes
  the change rows the deleted run recorded itself.

A rollback must not destroy the log: the 0005 downgrade now refuses while `audit_log`
holds rows and says how many.

## Phase 3.2.4: the route 404, and the limits of a shape

The review's residual risk was that a framework-wide route 404 might carry the same
body as a missing-account 404, which would make the shape unable to tell an absence
from a wrong URL. `scripts/capture_route_404_evidence.py` asked each of the nine
documented platforms for both, live, on the same host, and the comparison is
`phase3-evidence/phase324/ROUTE_404_COMPARISON.md`.

Seven platforms answer differently (a different body, or a different content type:
`text/plain`, `text/html`, or a `Resource not found` object). **GitHub and mixcloud
answer the same body for a route that does not exist.** For those two, the shape
cannot prove an absence, so the catalog declares
`absent_shape_shared_with_route=True` and the absence is recorded as the weaker
claim: `NOT_FOUND` with `verification=indicator`, confidence 0.5, and an evidence
sentence that says the same host answers the same body for a route that does not
exist. Every other platform keeps `verified`, 0.9.

GitHub's `documentation_url` was captured verbatim
(`https://docs.github.com/rest`, no fragment) and the declared pattern is now a
prefix match on that path, so a documentation link that gains a suffix does not cost
every GitHub absence.

Three limits found in the same review are closed:

* a deeply nested JSON body raised `RecursionError` out of `interpret()`; the parse
  now treats it as "not JSON this collector can read", and the leaf walk stops at
  depth 32, so the answer is `UNKNOWN` rather than a lost finding;
* a classification failure after a response left the durable task row in `running`;
  the worker now persists a `failed` task with an `ERROR` finding whose evidence
  says the response could not be classified, and records the exception class only;
* `UsernameCollector.check` had no kind concept, so an all-digit phone number
  without a plus would have been requested if the standalone runner were wired in;
  `check(kind=...)` now refuses a kind the platform does not declare before any
  request is built.

### Later phases: a shape-drift canary

The open risk this phase cannot close by construction is silent shape drift: a
platform rewords its absence, the rule goes `UNKNOWN`, and nobody notices until a
run produces no negative findings. The planned answer is a periodic canary that
probes a known-existing handle on each enabled platform, compares the response shape
with the recorded one, and raises a warning when the shape changes. It belongs with
the scheduled-work phase, not this batch, and it is recorded here so it is not lost.

## Phase 5: the catalog checks itself (2026-12-06)

The rules above describe what an answer means. They say nothing about whether the
platform still answers that way, and that is the failure mode this field is known
for: a reviewed platform changes its page, the capture stops matching, and every
absence either silently degrades to `UNKNOWN` or - worse, in tools that trust a
status code - keeps being reported as an absence long after the shape changed.

Two mechanisms close it, and they are different sizes of the same idea.

**Per check: the live control probe.** When a check produces an absence, the same
run asks the same platform about a generated handle that cannot exist. The control's
answer is read by the same interpreter. Only when it agrees does the absence stand;
otherwise the finding becomes `UNKNOWN` with `control_probe_disagrees` (the platform
answered differently) or `control_probe_unavailable` (blocked, rate limited,
unreachable, or never issued). The finding records which signals agreed in
`detail.signals_agreed` and in its evidence sentence. One control per platform per
run: see Decision AB.

**Per catalog: the self-check.** Every platform carries a fixture pair - one handle
known to exist, one known not to - with the date it was last confirmed, generated
from the captures by `scripts/build_fixtures_table.py`. `scripts/selfcheck.py`
re-asks both live and reports one verdict per platform:

| Verdict | What it means | Tier |
| --- | --- | --- |
| `verified` | both fixtures classified as the capture said they would | 1, while the fixture is under 30 days old |
| `failed` | the platform answered and the catalog read it differently: the rule is stale | 2 |
| `blocked` | no usable answer: rate limit, challenge, transport failure, or a fixture handle the platform would reject | 2 |
| `no_fixture` | the captures hold no pair for this platform | 2 |

A held platform (not enabled by default) is tier 3 whatever its fixture says. The
last run's report is `reports/selfcheck-latest.json`; `GET /api/catalog/health`
serves it, and with no report it reports the fixtures' age and `checked 0 of M`
rather than implying a verification.

**The first live run, 2026-12-06.** Thirteen platforms asked, thirty-nine requests
(two fixtures plus one control each). Twelve verified clean. Reddit was blocked:
HTTP 403 with `rate_limited` for the existing handle, and its captured absent handle
is 21 characters against a 20-character pattern, so that half of its fixture cannot
be sent at all. It is held at tier 3, and the run says so rather than counting it as
verified. That is the honest shape of a self-check: it reports what it could not
ask as clearly as what it confirmed.

**What the self-check does not claim.** It does not measure precision or recall: two
handles per platform is a liveness test for the rule, not an evaluation against
ground truth. A platform can pass with a stale fixture and still answer differently
tomorrow, which is why the tier expires after 30 days and why the control probe runs
on every absence rather than once.
