# Unified result schema (Phase 3.0)

One shape for a check result, whichever platform produced it, and one mapping
into the findings table that already exists. Nothing new is stored, nothing is
invented per platform, and the schema cannot express an identity claim.

## The `Detection` object

Produced by `app/collectors/detection.py` for every response, including failures.

| Field | Type | Meaning |
| --- | --- | --- |
| `state` | `FindingState` | `FOUND`, `NOT_FOUND`, `UNKNOWN`, `RATE_LIMITED`, `ERROR` |
| `verification` | `VerificationStatus` | `verified`, `indicator`, `inconclusive` |
| `confidence` | `float \| None` | an evidence-strength score for existence (`0.95` platform record, `0.9` clean absence), **not** a calibrated probability; `None` when there is no evidence |
| `evidence` | `str` | One sentence a reviewer can read, naming the platform and what it answered |
| `public_url` | `str \| None` | The public profile URL for the handle, never the API URL |
| `http_status` | `int \| None` | The status the platform answered, `None` when no response arrived |
| `detail` | `Mapping[str, Any]` | Structured extras, e.g. `{"identifier_matched": false, "identifier_shape": "handle", "returned_count": 1}` |

`Detection.is_definitive` is true only for `FOUND` and `NOT_FOUND`: those are
statements about the target. The other three states describe the check.

## `TaskOutcome`

The engine's per-task result gained four optional fields, so a collector's
verdict survives the trip to storage:

| Field | Set by |
| --- | --- |
| `verification` | the collector, or left `None` on the transport-only path |
| `confidence` | the collector, or left `None` |
| `evidence` | the collector's sentence, or left `None` |
| `public_url` | the collector's profile URL, or left `None` |

A `None` in any of them is the honest "this path did not decide that", and it is
what keeps every non-catalog source byte-for-byte identical to the previous
phase's behaviour.

## Mapping to the findings row

`FindingRepository.upsert` is unchanged; the worker now passes the collector's
values instead of hard-coding `INCONCLUSIVE`.

| Findings column | Comes from | Note |
| --- | --- | --- |
| `state` | `outcome.state.value` | |
| `verification_status` | `outcome.verification.value`, else `inconclusive` | |
| `confidence` | `outcome.confidence` | `NULL` unless the collector decided |
| `evidence_summary` | `outcome.evidence`, else the transport sentence | required for a definitive state |
| `public_url` | `outcome.public_url`, else the fetched URL | the profile page, not the API endpoint |
| `collected_at` | the row's own timestamp | time of the observation |
| `target_id`, `source_id`, `investigation_id` | the task | unchanged |

## Invariants

| Invariant | Enforced by | Test |
| --- | --- | --- |
| A definitive state always carries evidence text | `FindingRepository.add`/`upsert` raise on an empty summary | `tests/test_repositories.py` |
| `confidence` is within `0.0`-`1.0` | the repository, plus a database `CHECK` constraint | `tests/test_repositories.py`, `tests/test_migrations.py` |
| A rate limit or a server failure is never stored as absence | `detection.interpret` returns `RATE_LIMITED`/`ERROR` for those responses | `tests/test_collectors.py` |
| A check that was refused is not counted as progress | `TaskOutcome.succeeded` excludes `ERROR` and `RATE_LIMITED` | `tests/test_collectors.py` |
| A handle that fails validation never reaches the network | `UsernameCollector.check` returns before fetching | `tests/test_collectors.py` |
| A renamed account is never a match | the identifier comparison in `_match_identifier` | `tests/test_collectors.py` |
| The same (target, source) pair cannot produce two rows | unique constraint, `upsert` | `tests/test_repositories.py` |
| A non-catalog source keeps the old classification | `SourceWorker._classify` returns before any detection work | `tests/test_collectors.py`, existing engine tests |

## Example rows

A confirmed match (github):

```json
{
  "state": "FOUND",
  "verification_status": "verified",
  "confidence": 0.95,
  "evidence_summary": "github returned its own account record for 'alice' (HTTP 200). The account exists; this is not evidence that it belongs to any particular person.",
  "public_url": "https://github.com/alice"
}
```

A confirmed absence (hackernews, `null` body):

```json
{
  "state": "NOT_FOUND",
  "verification_status": "verified",
  "confidence": 0.9,
  "evidence_summary": "hackernews returned a null record for this handle. The account does not exist there at the time of the check.",
  "public_url": "https://news.ycombinator.com/user?id=alice"
}
```

A blocked check (reddit, `403`):

```json
{
  "state": "ERROR",
  "verification_status": "inconclusive",
  "confidence": null,
  "evidence_summary": "reddit refused the request (HTTP 403). The platform did not answer whether the account exists, so no conclusion is recorded.",
  "public_url": "https://www.reddit.com/user/alice"
}
```

A rename (github answering a different login):

```json
{
  "state": "UNKNOWN",
  "verification_status": "inconclusive",
  "confidence": null,
  "evidence_summary": "github returned a record naming a different handle when 'alice' was requested. A record naming a different handle is not a match: it may be a rename, a case the platform folds, or a different account. Whether 'alice' exists is unknown.",
  "public_url": "https://github.com/alice",
  "detail": {"identifier_matched": false, "identifier_shape": "handle", "returned_count": 1}
}
```

## What the schema deliberately cannot express

- No field links two platform results to one person. Cross-platform correlation
  is a human judgement, and there is nowhere to write it.
- No profile data: no display name, avatar, bio, follower count, post or email.
  The body is read to classify and then discarded; only the sentence above is
  kept.
- No score of "how likely this is the same person". `confidence` would be the
  obvious place to smuggle one in, which is why its meaning is stated in the
  docstring, the docs and the evidence text itself: it is an evidence-strength
  score, not a calibrated probability.
- No field for a finding produced by guessing. A platform with no unambiguous
  signal is excluded rather than approximated.
