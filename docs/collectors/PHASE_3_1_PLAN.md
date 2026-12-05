# Phase 3.1 plan - hardening the verified collectors

> **Status: executed.** Every subphase below (3.1.1 - 3.1.6) is implemented in the
> working tree, and the nine acceptance criteria are verified in
> `phase3-evidence/PHASE_3_1_VERIFICATION.md` with the run captured under
> `phase3-evidence/phase31/`. The execution report is
> `reports/PHASE_3_1_EXECUTION_REPORT.md`. The plan text is left as written, so the
> intent and the result can be compared.


Status: **executed.** The scope, the interface and the platform set below were
signed off on 2026-12-05 and are implemented in the working tree; the acceptance
criteria are verified in `phase3-evidence/PHASE_3_1_VERIFICATION.md`.

## Decisions this plan follows

| Decision | Effect on the plan |
| --- | --- |
| Initial platform set | github, gitlab, codeberg, hackernews, keybase are the verified set. Reddit stays in the catalog, `enabled_by_default=False`, and is **not described as operational** anywhere until a capture verifies it |
| Confidence model | `0.95`/`0.9` are evidence-strength scores on a fixed scale, not calibrated probabilities; no precision or recall is claimed without a ground-truth dataset |
| 3.1 scope | Harden the five verified collectors - detection accuracy, false-positive resistance, error classification, evidence quality. **No catalog expansion** until they meet the acceptance criteria below |
| Execution interface | Everything runs through the existing FastAPI investigation workflow. The engine architecture and the request-management controls stay as they are, and no independent network execution path is introduced. A CLI is ruled out |

## What Phase 3.0 left in place

- Six catalog entries with one detection policy and one registry.
- The engine storing `state`, `verification_status`, `confidence`, evidence and
  the public profile URL for a catalog source, with every other source unchanged.
- 69 tests over the collector layer, a registration script, and a repeatable
  live capture.

What it does not have yet: a fresh install does not register its sources, an
investigation cannot choose which platforms to check, and the detection policy
has been exercised against eight response classes per platform but not against
the edge cases each platform actually has.

## Workstreams

### 3.1.1 Registration and enablement, through the existing API

- Register the enabled catalog sources at startup when they are missing, and log
  which sources a run will use.
- Validate a requested source selection against the registry: an unknown name is
  a `422`, and a platform that is disabled by default is a `422` that names the
  reason, not a silent skip.
- Carry the selection into the plan so a run checks only what was asked for.

This is the only workstream that touches the API, and it adds no new route: it
extends the investigation request that already exists.

### 3.1.2 Detection accuracy per platform

Each platform gets the edge cases its own rules create, not a generic list:

- **github** - case-insensitive login, hyphens allowed inside but not at the
  edges, renamed logins, `type: "Organization"` records, reserved names.
- **gitlab** - the endpoint returns an array; a search can return a *different*
  user whose username merely contains the handle. The identifier comparison must
  be exact, and a partial match must never be a hit.
- **codeberg** - Gitea returns a 404 body with a message; the body must not be
  read as a record.
- **hackernews** - `null` body for absence, and the record is a large object; the
  `id` field is the only identifier.
- **keybase** - `them` as an object, absence as `status.code 205` with no `them`
  key, and a `status.code` that is neither 0 nor 205 (an unknown state, not an
  absence).

Deliverable per platform: a documented edge-case list, a fixture for each, and a
guard that reports `UNKNOWN` plus a warning if the documented field disappears -
a silent shape change must never be read as an answer.

### 3.1.3 False-positive resistance

- A response can only produce `FOUND` when the platform's own identifier equals
  the requested handle under that platform's case rules.
- A response can only produce `NOT_FOUND` from the platform's own absence
  signal: 404, empty array, null body, null or absent identifier.
- A test enumerates the cross-product of (shape, status) and asserts that no
  combination outside those two sets can produce a definitive state.

### 3.1.4 Error classification

Distinguish, and test, the outcomes that are currently collapsed into `ERROR`:

- policy block or challenge page (a `403` with an HTML body, a captcha marker)
- rate limit with and without `retry-after`
- DNS failure, connection reset, timeout at connect versus total
- transient `5xx` versus a persistent one
- a redirect chain that ends somewhere unapproved

Each keeps its own evidence sentence, so an operator reading the findings can
tell "the platform refused us" from "the network failed".

### 3.1.5 Evidence quality

- Every detection's evidence names the platform, the status and the identifier
  observed, in a fixed shape that a test can assert for every state.
- `detail` carries the structured facts (`identifier_matched`/`identifier_shape`, `retry_after`,
  `shape`) so nothing important lives only in prose.
- No response body text is ever copied into evidence.

### 3.1.6 Evidence refresh

Re-run `scripts/capture_platform_evidence.py` from the deployment network, diff
it against the committed capture, and update fixtures and the matrix where
something moved. Reddit's status in the catalog follows that capture and nothing
else.

## Out of scope for 3.1

- No new platforms. Expansion waits for the acceptance criteria below.
- No dashboard, no frontend.
- No email or phone collectors.
- No CLI or any second execution path.
- No cross-platform identity correlation or scoring.
- No authenticated collection, no browser rendering, no evasion.

## Acceptance criteria

The five verified collectors are "hardened" when all of these hold:

1. Each of the five has fixtures for: existing record, clean absence, renamed
   record, non-JSON `200`, wrong shape, `429`, `403`, `5xx`, transport failure,
   and an invalid handle. No platform may be missing a class.
2. A property test over (shape, status) shows that only the documented two
   signals can produce `FOUND` or `NOT_FOUND`.
3. Every platform has a written edge-case list, and each item has a test.
4. A shape change in the documented identifier field produces `UNKNOWN` and a
   warning, never a silent misreading.
5. Error classes in 3.1.4 are distinguished and tested, and each has its own
   evidence sentence.
6. Evidence text is asserted for every state, and no evidence string contains
   response body content.
7. A source selection with an unknown or disabled platform is a `422` with a
   reason, and the plan contains exactly the selected sources.
8. Reddit is still disabled by default, and the docs still say its detection is
   not operational.
9. The full suite passes, the capture has been refreshed and diffed, and the
   documentation matches the code.

## Sequencing and effort

| Order | Workstream | Why this order |
| --- | --- | --- |
| 1 | 3.1.1 registration and selection | Without it the other work cannot be exercised through the API |
| 2 | 3.1.4 error classification | Cheap, and it makes every later test more precise |
| 3 | 3.1.2 per-platform accuracy | The bulk of the work, five small pieces |
| 4 | 3.1.3 false-positive property test | Written once the per-platform rules are final |
| 5 | 3.1.5 evidence quality | Last, because it standardises what the others produce |
| 6 | 3.1.6 refresh and review | Closes the subphase |

Rough size: 3.1.1 is small (one endpoint change plus plan wiring); 3.1.2 is the
largest (five platforms, each with its own edge cases); the rest are small.

## Risks

| Risk | Handling |
| --- | --- |
| A platform changes shape mid-subphase | The capture diff and the identifier-field guard surface it; fixtures are updated in the same change |
| Tightening detection turns a real match into `UNKNOWN` | Accepted deliberately: a false negative is recoverable, a false positive is not. The evidence text says why |
| API changes ripple into the engine | The selection is validated before planning; the engine's scheduler, worker and request manager are not modified |
| Reddit gets enabled by accident | It cannot: registration skips it, the API rejects it, and a test asserts it stays disabled |

## Definition of done for 3.1

A fresh database, one investigation submitted through the existing API with an
explicit source selection, a run that checks exactly those sources, honest
findings with assertable evidence, blocked platforms reported as blocked, and
the nine acceptance criteria above verified with evidence in
`phase3-evidence/`.

## Open question for the user

One only: are the nine acceptance criteria above the right bar for "hardened",
or should any be added, dropped or made stricter before 3.1 starts?
