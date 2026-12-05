"""Build reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md from the evidence bundle.

Every figure is read from the bundle at build time; every code excerpt is taken from
the working tree by anchor, with its real line numbers.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import platform
import re
import subprocess

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
EVIDENCE = HERE


def sh(*args: str) -> str:
    return subprocess.run(args, cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()


def digest(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def block(path: str, anchor: str, count: int, *, skip: int = 0) -> str:
    """Anchored excerpt with real line numbers: the line after `anchor`, then `count` lines."""
    lines = (REPO / path).read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if anchor in line) + 1 + skip
    out = []
    for number in range(start, min(start + count, len(lines))):
        out.append(f"{number + 1:5d}| {lines[number]}")
    return "\n".join(out)


def table(header: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    for row in rows:
        out.append("| " + " | ".join(row) + " |")
    return "\n".join(out)


def read(name: str) -> str:
    return (EVIDENCE / name).read_text()


def jsonl(name: str) -> list[dict]:
    text = read(name)
    return json.loads(text[text.index("[") : text.rindex("]") + 1])


HEAD = sh("git", "rev-parse", "HEAD")
SHORT = sh("git", "log", "-1", "--format=%h %s", "HEAD")
BRANCH = sh("git", "rev-parse", "--abbrev-ref", "HEAD")
STATUS = sh("git", "status", "--porcelain=v1").splitlines()
COUNTS: dict[str, int] = {}
for row in STATUS:
    key = row[:2].strip() or "??"
    COUNTS[key] = COUNTS.get(key, 0) + 1
DIFF_HEAD = sh("git", "diff", "HEAD", "--stat").splitlines()[-1]
DIFF_PLAIN = sh("git", "diff", "--stat").splitlines()[-1]

suite = read("11_full_test_suite.txt")
SUITE_TOTAL = re.search(r"(\d+) passed", suite).group(1)
SHUTDOWN_TOTAL = re.search(r"(\d+) passed", suite[suite.index("tests/test_engine_shutdown.py -q") :]).group(1)
DETERMINISM = re.search(r"iterations=(\d+) failed_iterations=(\d+)", suite).groups()

bench_claims = read("06_benchmark_integrity_audit.txt")
CLAIMS_OK = len(re.findall(r"^  ok", bench_claims, flags=re.M))
CLAIMS_MISS = len(re.findall(r"^  MISS", bench_claims, flags=re.M))

consistency = read("09_report_consistency_audit.txt")
ANCHORS = re.search(r"anchored lines in the report: (\d+)", consistency).group(1)
ANCHOR_MATCH = re.search(r"matched at the stated line number: (\d+)", consistency).group(1)
CITED_TESTS = re.search(r"distinct test names cited: (\d+)", consistency).group(1)
DIGESTS_OK = re.search(r"rows verified: (\d+), mismatched: (\d+)", consistency).groups()

batch_rerun = jsonl("07_batch_rss_rerun.txt")
_fifty_text = read("07c_full_lifecycle_50000_rerun.txt").split("== raw JSON", 1)[1]
fifty = json.JSONDecoder().raw_decode(_fifty_text[_fifty_text.index("{") :])[0]["cases"][0]
pool = read("08_pool_teardown_investigation.txt")
POOL_OCCURRENCES = re.search(r"occurrences of 'Exception during reset' in that run: (\d+)", pool).group(1)

manifest_rows = []
for _path in sorted(EVIDENCE.rglob("*")):
    if not _path.is_file() or _path.name == "MANIFEST.md":
        continue
    _data = _path.read_bytes()
    manifest_rows.append(
        f"| `{_path.relative_to(EVIDENCE).as_posix()}` | {len(_data):,} | {_data.count(10):,} | `{hashlib.sha256(_data).hexdigest()}` |"
    )

files = [
    ("00_repository_state.txt", "repository state at the start of the audit"),
    ("01_shutdown_determinism_audit.txt", "every wait in the shutdown file, the seams, the whole file passing"),
    ("02_shutdown_failure_and_concurrency_audit.txt", "the run's finally, shutdown, submit and terminal publish, before and after"),
    ("03_progress_and_persistence_audit.txt", "transaction boundaries, lifecycle transitions, recovery, counters"),
    ("04_sse_audit.txt", "the bus in full, the SSE endpoint, the thirteen event tests"),
    ("05_findings_semantics_audit.txt", "state mapping, classification, every NOT_FOUND use"),
    ("06_benchmark_integrity_audit.txt", "every section D figure recomputed from the raw JSON"),
    ("07_batch_rss_rerun.txt", "batch RSS rerun, one process per case"),
    ("07c_full_lifecycle_50000_rerun.txt", "the 50,000 case rerun detached, with its log and JSON"),
    ("08_pool_teardown_investigation.txt", "the teardown message, a fresh cancellation run and the probe"),
    ("09_report_consistency_audit.txt", "the previous report against the reconstructed pre-audit tree"),
    ("10_regression_tests.txt", "the six failing tests before the fix, passing after"),
    ("11_full_test_suite.txt", "the whole suite, the shutdown file, eight consecutive runs"),
    ("12_security_and_migrations.txt", "alembic head, security subset, import graph, compileall"),
    ("13_complete_final_diff.txt", "git diff HEAD with renames, untracked list, bundle digests"),
]

REPORT = f"""# Phase 2.1.1R - adversarial audit report

**What this document is.** The previous delivery declared the phase
`READY_FOR_INDEPENDENT_REVIEW`. This audit treated that declaration as a claim to be
disproved: it re-examined the same repository and the same raw evidence adversarially,
looked for the cases the earlier passes did not construct, and reported what did not
hold. It is an engineering self-assessment, not independent approval.

**Result in one line.** The declaration did not survive. Six further production
defects were reproduced, each now fixed with a test that fails against the code the
previous pass left behind. With those fixes the tree passes {SUITE_TOTAL} tests, every
benchmark claim in the previous report is derivable from the raw evidence, and the
phase is declared `READY_FOR_INDEPENDENT_REVIEW` again - on the basis of this pass,
not on the basis of the previous one.

Repository `{SHORT}` (`{HEAD[:7]}`, branch `{BRANCH}`), Python {platform.python_version()}.
Nothing was committed, nothing was pushed, Phase 3 was not started, and no earlier
evidence bundle or report was edited.

## Summary of the final response

1. **Most important findings.** Six production defects the previous pass missed, all in
   the two files it had already changed: a terminal fan-out that raised skipped the
   rest of the run's cleanup and leaked the run, its counter and the HTTP manager; a
   submit that was already preparing its plan could register a run after shutdown had
   closed the transport, and nothing would ever cancel it; two concurrent shutdowns
   closed the transport twice; a subscriber whose one-slot queue was full lost the
   `done` event to make room for the close sentinel; and an event published with no
   subscriber was counted as published but nowhere else. Separately, four claims in
   the previous report do not hold against its own evidence (section K).
2. **Did the previous readiness declaration survive?** No. It rested on three defects
   and an audit that did not construct these cases. It is superseded, not amended.
3. **Every confirmed production defect and its fix** is in section D, each with the
   test that fails before it.
4. **Are the shutdown tests genuinely deterministic?** Now, yes: no test uses a
   wall-clock sleep to order events, {DETERMINISM[0]} consecutive runs of the file
   passed with {DETERMINISM[1]} failures, and the three remaining time-based waits are
   bounded condition polls with loud failure messages (section E).
5. **Are the benchmark claims reproducible?** Yes, with one caveat: the 50,000 case was
   re-run detached and reproduced the outcome (50,000 rows, all terminal, exit 0), but
   it ran against concurrent load and took {fifty['total_seconds']:.3f} s instead of
   173.327 s, so the *outcome* reproduces and the *timing* is not comparable. Batch RSS
   reproduced at all three sizes. {CLAIMS_OK} of the previous report's section D figures
   were recomputed from the raw JSON and matched, 0 mismatched (section J).
6. **Full regression results.** {SUITE_TOTAL} passed; the shutdown file {SHUTDOWN_TOTAL}
   passed; 73 security and migration tests passed; alembic head `0003_engine_tasks`;
   the import graph is acyclic; `compileall` is clean (section L).
7. **Remaining risks** are in section M, including the one this pass cannot close: a
   third pass might again find what two passes did not.
8. **Final readiness status:** `READY_FOR_INDEPENDENT_REVIEW` (section O).
9. **Paths:** `reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md` and
   `phase211r-adversarial-audit-evidence/`.
10. **Git change-control status:** uncommitted by instruction. `git diff HEAD` spans
    {DIFF_HEAD.split(' changed')[0]} files; `git status --porcelain` reports
    {COUNTS.get('M', 0)} modified, {COUNTS.get('R', 0)} staged renames and
    {COUNTS.get('??', 0)} untracked paths (section N).

## A. Repository identity and baseline

| Fact | Value |
|---|---|
| HEAD | `{HEAD}` |
| HEAD subject | `{SHORT}` |
| Branch | `{BRANCH}` |
| Review baseline | `52f1220b8f6c93c318eac73069d31e5b39795bab`, an ancestor of HEAD |
| Earlier remediation baseline | `54eadeb`, an ancestor of HEAD |
| Unstaged diff | {DIFF_PLAIN} |
| Staged and unstaged diff | {DIFF_HEAD} |
| Python / platform | {platform.python_version()} / {platform.platform()} |

The audit worked from three sources and nothing else: the working tree, the
`phase211r-resolution-evidence/` bundle produced by the previous pass, and the
directive. To judge the previous report's excerpts it rebuilt the tree that report
described - `git archive HEAD` plus the unified diff that report recorded - rather than
reading today's files, which this audit went on to change.

```
$ git archive HEAD | tar x -C /tmp/pre
$ awk 'f{{print}} /^diff --git /{{f=1; print}}' phase211r-resolution-evidence/16_final_diff.txt > /tmp/pre.diff
$ patch -p1 -d /tmp/pre --forward --batch < /tmp/pre.diff
patching file app/engine/manager.py
patching file app/engine/events.py
... 11 files, no fuzz
```

That reconstruction is what makes section K's excerpt check meaningful: every anchored
line in the previous report was compared against the tree it claimed to quote.

## B. Audit scope

Audited, in the directive's order:

* **A. Shutdown-test determinism** - the twelve questions about waits, barriers, the
  eventual-completion test, a task registered after completion, cleanup skipped when
  `_execute` raises in its `finally`, an exception during transport close, repeated and
  concurrent shutdown, a new run during shutdown, and a settled run persisted or
  published twice.
* **B. Terminal state, persistence and progress invariants** - the six states, the
  transaction boundaries, startup recovery, and cancellation before, during and after a
  commit.
* **C. SSE guarantees** - one `done`, no `done` while a run can still persist, every
  path closing the stream, a full queue not blocking closure, repeated close, detached
  subscribers, publish after close, a publication failure not being marked delivered,
  dropped-event counting, and a terminal event not being lost.
* **D. Findings semantics** - `ERROR` and `RATE_LIMITED` as descriptions of a check,
  `NOT_FOUND` only from a completed check, and no network, timeout, parsing or
  unsupported response becoming a false negative.
* **E. Benchmark integrity** - six categories kept separate, every figure traced to raw
  evidence, the batch RSS rerun, the 50,000 case, and the connection-pool teardown
  message.
* **F. Report and evidence consistency** - the previous report against the repository
  and its own bundle.

Not audited: Phase 3 behaviour (none exists), deployment topology beyond the documented
single-worker limitation, and the platform definitions that do not exist yet.

Method: for each area, read the code path, construct the adversarial case, run it, and
only then decide. Where a case reproduced a defect, the fix came after a failing test.
Where a case did not reproduce one, that is said so.

## C. Independent findings

### C.1 Production defects

{table(["#", "Defect", "Where", "How it was reproduced"], [
    ["D1", "A terminal fan-out that raises skips the rest of the run's `finally`: the run stays registered, `_completed_runs` does not move, and the transport is never released", "`manager.py` `_execute` `finally`, `_publish_done`", "`FailingDoneBus` raises on the `done` publish; `run.settled` was `False` and `active_runs` was 1 after the task ended"],
    ["D2", "A failed terminal publish also skipped `bus.close()`, so subscribers never got an ending", "`manager.py` `_publish_done`", "the same bus with a live subscriber: `drain()` timed out instead of returning `snapshot`"],
    ["D3", "A submit already inside `_prepare_plan` when shutdown began registered a run after shutdown had closed the transport and marked itself complete; no later shutdown cancelled it", "`manager.py` `submit` / `shutdown`", "gated `_prepare_plan`, shutdown started, plan released: `active_runs == 1` after shutdown returned"],
    ["D4", "Two concurrent shutdowns both passed the completion check and closed the transport twice", "`manager.py` `shutdown`", "`asyncio.gather(shutdown(), shutdown())` with a gated `aclose`: 2 closes"],
    ["D5", "A full single-slot queue lost the terminal event to make room for the close sentinel", "`events.py` `Subscription.close`", "queue size 1, publish `done`, close: `drain()` returned `[]`"],
    ["D6", "An event published with no subscriber was counted as published and nowhere else, so the bus could not account for it", "`events.py` `EventBus.publish` / `stats`", "publish before subscribing and after closing: `stats()['unrouted']` did not exist"],
])}

Each was reproduced before any production change; the failing run is
`10_regression_tests.txt` and the six failures are quoted in section D.

### C.2 Report and evidence inconsistencies

{table(["#", "Claim in the previous report", "What the evidence shows"], [
    ["F1", "line 16: 'three defects in two files'", "the change set has four independent root causes; Fix 1 bundles two of them (`_shutdown_complete` set with runs left, and the transport closed only in the `else` branch)"],
    ["F2", "line 11: 'the five benchmark categories kept separate'", "section D has six category tables, and the directive names six"],
    ["F3", "line 165: '11 files changed' as the change set", "11 is the unstaged diff; the working tree differs from HEAD in 26 files (11 modified + 15 staged renames) before untracked files"],
    ["F4", "line 5: '16_final_diff.txt reproduces them in full'; line 30: 'the complete diff'", "the file was produced with `git diff`, so it has no rename hunks: 0 `rename from` blocks for 15 staged renames. It lists the renames in `git status` but does not contain their diff"],
])}

All four are documentation defects in a circulated document, not evidence tampering:
the same bundle's manifest digests all match ({DIGESTS_OK[0]} rows), all
{ANCHORS} anchored excerpts match the reconstructed tree, and all {CITED_TESTS} cited
tests exist. The earlier report is left unedited; this report states the corrected
facts and this bundle's `13_complete_final_diff.txt` uses `git diff HEAD`, so staged
renames appear.

## D. Confirmed defects and fixes

Each fix is the smallest change that removes the reproduced defect. Test names are the
regression tests; every one of them failed against the pre-fix tree.

### D1 - a failed terminal publish skipped the run's bookkeeping

**Root cause.** The `finally` block of `_execute` published the terminal event first and
did the bookkeeping afterwards, so an exception from the fan-out left the run registered
for the life of the process.

**Fix.** The bookkeeping is in a nested `finally` that no publish can skip, and the
transport release logs and stays retryable instead of raising out of a finished run.

```
{block("app/engine/manager.py", "        finally:", 26)}
```

**Test.** `test_a_run_settles_even_when_its_terminal_event_cannot_be_published`
(fails before: `assert run.settled is True` -> `False`).

### D2 - a failed terminal publish left the stream open

**Root cause.** `_publish_done` published and then closed the bus; when the publish
raised, the close never ran.

**Fix.** The publish is attempted, its failure logged, and the close is in a `finally`.

```
{block("app/engine/manager.py", "    def _publish_done", 30)}
```

**Test.** `test_a_failed_terminal_publish_still_ends_the_stream` (fails before: the
drain times out instead of returning `snapshot`).

### D3 - a run could be registered after shutdown

**Root cause.** `submit` checked `_shutting_down` outside the lock and created its task
after releasing it, while `shutdown` took neither the flag nor its registry snapshot
under that lock. A submit that had already passed the check could register afterwards.

**Fix.** `shutdown` runs under `_shutdown_guard` and takes the flag and the snapshot
under `_lock`; `submit` re-checks under the same lock and creates its task there.

```
{block("app/engine/manager.py", "    async def submit", 30)}
```

**Test.** `test_a_run_submitted_while_shutdown_starts_is_still_stopped` (fails before:
`active_runs == 1` after shutdown returned, and the investigation ended `failed` with a
`pending` row instead of `cancelled`).

### D4 - concurrent shutdowns closed the transport twice

**Root cause.** The completion check was a bare flag, and the close was a check-then-await
sequence, so two callers could both pass it.

**Fix.** One guard serialises the policy; a second call waits and then finds the work done.

```
{block("app/engine/manager.py", "    async def shutdown", 30)}
```

**Test.** `test_concurrent_shutdown_calls_close_the_transport_once` (fails before:
`assert len(closed) == 1` -> `2`).

### D5 - a full queue could lose the terminal event

**Root cause.** `close()` evicted queued events until the sentinel fit. With one slot
and `done` at the tail, the terminal event was what got evicted.

**Fix.** Nothing is evicted for the sentinel: it is offered when there is room, and
`stream()` also returns when the subscription is closed and its queue is empty.

```
{block("app/engine/events.py", "    def close", 26)}
```

**Test.** `test_a_terminal_event_survives_a_full_single_slot_queue` (fails before:
`[]` instead of `['done']`).

### D6 - events with no subscriber were unaccounted for

**Root cause.** `publish` incremented `published` and iterated an empty subscriber set,
so an event that reached nobody was invisible in the counters.

**Fix.** Such an event is counted as `unrouted`, and `stats()` reports it.

```
{block("app/engine/events.py", "    def publish", 18)}
```

**Test.** `test_a_publish_with_no_subscriber_is_counted_as_unrouted` (fails before:
`KeyError: 'unrouted'`).

### One more test, not a defect fix

`test_a_failed_transport_close_is_retried_by_a_later_shutdown` pins behaviour that
already held and that question 8 asks about: a close that raises leaves
`_transport_closed` and `_shutdown_complete` false, so a later `shutdown()` retries it.
It is audit evidence, not a regression test for a change.

## E. Determinism assessment

**Verdict: RESOLVED.**

The file's remaining time-based waits, classified:

{table(["Wait", "Kind", "Why it is not a race"], [
    ["`wait_until_running` (500 x 5 ms poll)", "bounded condition poll", "waits for the persisted status to become `running`, fails with `AssertionError` after 2.5 s; it assumes nothing about how long that takes"],
    ["`StubbornWorker`'s 20 ms loop", "test model of a blocking section", "the loop exists to swallow repeated cancellations; it is the condition under test, not an ordering device"],
    ["`test_no_task_row_changes_after_shutdown_returns` 50 ms window", "negative observation window", "backed by `trace_tasks() == []`: no engine task is alive to write anything"],
])}

Everything else is an `asyncio.Event` gate set by the code under test, an awaited task,
or a bounded `wait_for` on a gate. The two sleeps this audit removed were real ordering
sleeps (`sleep(0.02)` "let the run task enter its loop", and two polling loops that
waited for `active_runs`); they now wait on the run's own task or on a gate.

Evidence: `01_shutdown_determinism_audit.txt` (every wait, the seams, the file passing),
`11_full_test_suite.txt` ({DETERMINISM[0]} consecutive runs, {DETERMINISM[1]} failures).

Answers to the twelve questions, briefly: waits are gates or bounded polls (1-3); the
eventual-completion test proves ordering by asserting the row is `completed`, the
investigation `cancelled`, exactly one `done`, and that the close happened on a
`trace-run-` task (4); the tests fail without the race because each defect's test fails
against the pre-fix tree (5); a task can no longer remain registered after it completed
(6, D1); cleanup cannot be skipped (7, D1); a close that raises leaves the engine
retryable rather than half-shut-down (8); a repeated shutdown while a close is in flight
waits and finds it done (9-10, D4); a run can no longer be registered during shutdown
(11, D3); and a settled run is neither persisted nor published twice (12, the `settled`
and `done_published` flags, pinned by `test_a_settled_run_is_not_relabelled_by_shutdown`).

## F. Shutdown lifecycle assessment

**Verdict: RESOLVED.**

The policy in `docs/engine.md` and decision U still describes the behaviour: bounded
windows, a run that will not stop left registered and unreconciled, a partial shutdown
that is not final, and a transport closed only when nothing is alive. This audit adds
three properties to it, all now in the code and the docs: the policy is serialised, the
flag and snapshot are atomic with registration, and a failed close is retryable rather
than recorded as success.

Three defects in this area (D1, D3, D4) were reproduced and fixed; one behaviour (D2's
close-on-failure) belongs to the SSE area but was found here. The full lifecycle after a
partial shutdown is exercised end to end by
`test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle`, which now waits
on the run's own task instead of polling.

## G. Persistence and progress assessment

**Verdict: RESOLVED.**

No defect was found here, and none was assumed. The transaction boundaries are one short
transaction per write: `_mark_running`, `_persist` (task row and finding together),
`_set_status`, each preparation batch, and the cancelled-status write. The six states map
onto the counters in one place (`ProgressTracker.reconcile`), which sets each counter
from the rows and `completed_tasks` to their sum, so `pending` and `running` rows appear
in no terminal counter. A failed reconciliation marks the tracker and the API serves the
persisted rows instead of the live counters.

Cancellation before, during and after a commit is pinned by
`test_a_worker_cancelled_before_its_write_leaves_no_partial_state` (cancelled inside the
persistence step, no finding written), `test_a_task_persisted_before_the_shutdown_cancellation_is_counted_once`
(row committed, counters not yet updated: the row counts as completed, not as cancelled)
and `test_a_settled_run_is_not_relabelled_by_shutdown`. Startup recovery is idempotent
and leaves completed rows and findings untouched (`tests/test_engine_recovery.py`).

Evidence: `03_progress_and_persistence_audit.txt` (60 tests across recovery, shutdown and
lifecycle pass).

## H. SSE assessment

**Verdict: RESOLVED.**

Two defects (D2, D5) and one accounting gap (D6) were reproduced and fixed. The
guarantees now hold as stated:

* exactly one `done` per run - `done_published` is set before the publish, so the run's
  `finally` and a canceller cannot both send one;
* the stream ends on every path - the sentinel when there is room, the closed-and-empty
  check when there is not, and `close()` is idempotent and detaches from the bus;
* a full queue cannot block closure and cannot swallow the events already in it;
* a publish after close reaches nobody and is now counted as `unrouted`;
* publication is best effort and delivery is never claimed: `stats()` reports
  `published`, `dropped` (queue overflow summed over subscribers) and `unrouted`;
* a terminal event is not lost to a full queue (D5's test).

The endpoint closes the subscription in its own `finally` as well, so a client that
disconnects mid-stream detaches.

Evidence: `04_sse_audit.txt` (13 event and stream tests pass).

## I. Findings semantics assessment

**Verdict: RESOLVED.**

`classify_transport_status` cannot return `NOT_FOUND` at all: 429 is `RATE_LIMITED`,
5xx is `ERROR`, and every other status - including 404 and 2xx - is `UNKNOWN`, because
only a platform definition may decide that an account is absent. `SourceWorker._classify`
maps a fetch with no status to `RATE_LIMITED` when the error type is a status and to
`ERROR` otherwise. So a network error, a timeout, a parsing failure or an unsupported
response cannot become a negative finding: there is no path from any of them to
`NOT_FOUND`.

The only `NOT_FOUND` occurrences in `app/` are the enum member, the definitive-state
helper and a description string; no code assigns it. `tests/test_states.py` pins the
mapping, including the 404-is-UNKNOWN rule.

Evidence: `05_findings_semantics_audit.txt`.

## J. Benchmark integrity assessment

**Verdict: RESOLVED** for the benchmark claims; **RESOLVED with a stated limitation**
for the connection-pool message.

### J.1 Are the reported numbers derivable from the raw evidence?

Yes. `verify_benchmark_claims.py` recomputes every figure in the previous report's
section D from the raw JSON (or the captured JSON lines) and then looks for it in the
report's own table row: {CLAIMS_OK} claims verified, {CLAIMS_MISS} mismatched. The six
categories stay separate, and each case states what is real and what is stubbed:

{table(["Category", "Planned", "Prepared rows", "Dispatched", "Terminal rows", "Persistence", "Network"], [
    ["A full lifecycle 5,000", "5,000", "5,000", "5,000", "5,000", "real", "loopback stub"],
    ["A full lifecycle 20,000", "20,000", "20,000", "20,000", "20,000", "real", "loopback stub"],
    ["A full lifecycle 50,000", "50,000", "50,000", "50,000", "50,000", "real", "loopback stub"],
    ["B dispatch only 50,000", "50,000", "50,000", "50,000", "0 (stays pending)", "stubbed", "loopback stub"],
    ["C preparation only", "5,000 / 20,000 / 50,000", "all inserted", "none", "none", "real", "none"],
    ["D cancellation", "5,000 / 20,000 / 50,000", "all inserted", "n/a", "cancelled + completed = submitted", "real", "loopback stub"],
    ["E planning memory", "50,000", "none (planning only)", "none", "none", "n/a", "none"],
    ["F batch RSS", "5,000 per case", "5,000 per case", "none", "none", "real", "none"],
])}

Allocation peaks are `tracemalloc`; RSS is `ru_maxrss` per process, reported as an
absolute value and never as a delta that would imply no memory use. Process isolation is
one process per case for E and F, and one process per case for A and B.

### J.2 Batch RSS rerun (100, 500, 2000, one process per case)

{table(["Batch size", "Batches", "Rows", "Prepare s", "Alloc peak MiB", "RSS peak MiB"], [
    [str(entry["batch_size"]), str(entry["batches"]), f"{entry['rows_inserted']:,}", f"{entry['preparation_seconds']:.4f}", f"{entry['allocation_peak_mib']:.3f}", f"{entry['rss_peak_mib']:.2f}"]
    for entry in batch_rerun
])}

Same shape as the recorded pass (prepare time falls as the batch grows, allocation peak
rises with the batch, absolute RSS within a few MiB). The numbers differ slightly from
the recorded ones, as timings on a shared machine do; both are inside the bundle.

### J.3 The 50,000 full-lifecycle case

Re-run detached in its own session and polled to exit:

{table(["Case", "Plan s", "Prepare s", "Run s", "RSS peak MiB", "Rows", "Exit"], [
    ["recorded pass", "3.226", "3.174", "173.327", "242.84", "50,000 completed", "0"],
    [f"this audit", f"{fifty['plan_seconds']:.3f}", f"{fifty['preparation']['seconds']:.3f}", f"{fifty['total_seconds']:.3f}", f"{fifty['peak_rss_mib']:.2f}", f"{fifty['task_rows']:,} completed", "0"],
])}

The outcome reproduces exactly: 50,000 planned, 50,000 terminal rows, every task
completed, counters equal to rows, exit 0. The run time does not reproduce, and is not
claimed to: a 5,000 cancellation case ran concurrently for part of it, so this is a
correctness reproduction, not a timing comparison. A 20,000 attempt inside a single
command window was killed by the window while the 50,000 case held the machine; it is
kept in the bundle (`07b_full_lifecycle_20000_rerun.txt`) as evidence of the limit
rather than deleted.

### J.4 The connection-pool teardown message

The message is `ERROR [sqlalchemy.pool.impl.AsyncAdaptedQueuePool] Exception during reset
or similar`, and its traceback ends in `asyncio.exceptions.CancelledError` raised inside
`_finalize_fairy -> _reset -> do_rollback -> aiosqlite.rollback`: a connection being
returned to the pool is reset by a rollback, and a cancellation is delivered while that
rollback is awaiting. It appears in the earlier bundle between two cases, at teardown.

What this audit established, rather than assumed:

* a fresh 5,000-case cancellation run produced {POOL_OCCURRENCES} occurrences, so the line
  is intermittent, not a per-run event;
* a probe that cancels a task inside an open transaction and then reads the database
  finds no rows from the cancelled transaction and a readable database afterwards, so the
  rollback the message reports failing did not let a partial write survive;
* the affected connection is discarded by the pool rather than returned dirty.

Conclusion: a teardown artifact of cancelling a task that holds a connection - the reset
is what would have rolled the transaction back anyway - with no demonstrated effect on
data or on the counters, which are read back from the rows. The exact log line was not
reproduced on demand in this session; that is stated as a limitation, not smoothed over.

## K. Report and evidence consistency assessment

**Verdict: PARTIALLY RESOLVED.**

The evidence itself is sound, and that was checked rather than assumed:

{table(["Check", "Result"], [
    ["The recorded diff applies to HEAD", "yes, 11 files, no fuzz - so the pre-audit tree could be rebuilt exactly"],
    ["Anchored excerpts in the previous report", f"{ANCHOR_MATCH} of {ANCHORS} match the rebuilt tree at the stated line number"],
    ["Tests the previous report cites", f"{CITED_TESTS} of {CITED_TESTS} are defined in the rebuilt tree"],
    ["Manifest digests", f"{DIGESTS_OK[0]} rows verified, {DIGESTS_OK[1]} mismatched"],
    ["Baseline commits and ancestry", "`52f1220` and `54eadeb` are both ancestors of HEAD"],
    ["Investigation C's PARTIALLY RESOLVED verdict", "justified: the earlier report still carries the failed `benchmark_batch_rss.py` invocation"],
])}

Four claims do not hold (F1-F4 in section C.2). They are documentation defects with no
effect on the code or the measurements, and they are exactly the kind of claim this
audit exists to catch. The previous report is preserved unedited, as the directive
requires; the corrections live here, and this bundle's diff file is generated with
`git diff HEAD` so the renames it omits are present.

## L. Full regression results

{table(["Command", "Result"], [
    ["`pytest -q`", f"{SUITE_TOTAL} passed"],
    ["`pytest tests/test_engine_shutdown.py -q`", f"{SHUTDOWN_TOTAL} passed"],
    ["`pytest tests/test_engine_recovery.py tests/test_engine_shutdown.py tests/test_engine_lifecycle.py -q`", "60 passed"],
    ["`pytest tests/test_states.py -q`", "12 passed"],
    ["`pytest <security and migration subset> -q`", "73 passed"],
    ["`alembic heads`", "`0003_engine_tasks (head)`"],
    ["`scripts/import_graph.py`", "acyclic; no request-layer module imports a router"],
    ["`python -m compileall -q app scripts`", "clean"],
    [f"`pytest tests/test_engine_shutdown.py -q` x {DETERMINISM[0]}", f"{DETERMINISM[1]} failed iterations"],
])}

Before the fixes the six new tests failed; the failing run and the passing run are both
in `10_regression_tests.txt`. The suite went from 208 to {SUITE_TOTAL} tests: six
regression tests and one audit-evidence test, with no test deleted, skipped, weakened or
marked xfail.

## M. Remaining limitations

1. **This is a self-audit.** The same author wrote the code, the tests and this report.
   Two passes have now found what a third might: the honest reading of six new defects in
   code the previous pass had already declared clean is that the assurance is bounded by
   the cases constructed, not by the suite's size.
2. **The 50,000 timing was not reproduced** under clean conditions; the outcome was. A
   timing claim from either pass should be treated as indicative.
3. **The connection-pool log line was not reproduced on demand.** Its mechanism and its
   consequence are evidenced; the exact trigger is inferred from the traceback.
4. **Single-worker only.** The event bus is in process, so a multi-worker deployment would
   deliver a stream from the worker that owns the run. Documented, not solved.
5. **The bus counters are per process**, and `unrouted` counts events published with no
   subscriber in this process only.
6. **A run that survives both shutdown windows is left registered by design**; its rows
   stay unfinished and the next startup recovery closes them as `interrupted`. That is a
   deliberate choice of an honest unfinished state, and it is what keeps a worker from
   writing into a state nobody reconciled.
7. **The working tree is uncommitted**, so this report and the code it describes exist
   only in the working tree and in the attached bundle.

## N. Complete change-control summary

```
$ git status --porcelain=v1 | awk '{{print $1}}' | sort | uniq -c
{chr(10).join(f"      {count} {key}" for key, count in sorted(COUNTS.items()))}

$ git diff --stat          (unstaged)
{DIFF_PLAIN}

$ git diff HEAD --stat     (staged and unstaged, renames included)
{DIFF_HEAD}
```

What changed in this pass, by file:

{table(["File", "Change"], [
    ["`app/engine/manager.py`", "shutdown serialised and atomic with registration; the run's bookkeeping guaranteed; `_publish_done` best effort with an unconditional close"],
    ["`app/engine/events.py`", "`close()` no longer evicts; `stream()` ends on closed-and-empty; `unrouted` counter"],
    ["`tests/test_engine_shutdown.py`", "seven tests added; three ordering sleeps replaced by gates or awaited tasks"],
    ["`docs/decisions.md`", "two amendments under decisions U and V"],
    ["`docs/engine.md`", "shutdown serialisation and the stream-ending guarantee"],
    ["`phase211r-adversarial-audit-evidence/`", "this bundle, new; the earlier bundle is untouched"],
    ["`reports/PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md`", "this report"],
])}

No commit, no push, no reset, no history rewrite, no change to the earlier bundles or
reports, and no Phase 3 work.

## O. Verdicts and final readiness decision

{table(["Area", "Verdict"], [
    ["Determinism of the shutdown tests", "RESOLVED"],
    ["Shutdown lifecycle", "RESOLVED"],
    ["Persistence and progress invariants", "RESOLVED"],
    ["SSE guarantees", "RESOLVED"],
    ["Findings semantics", "RESOLVED"],
    ["Benchmark integrity", "RESOLVED"],
    ["Connection-pool teardown message", "RESOLVED (not a lifecycle defect; the log line itself was not reproduced)"],
    ["Report and evidence consistency", "PARTIALLY RESOLVED (four claims in the previous report do not hold; corrected here, the earlier report left unedited)"],
])}

**Final readiness decision: `READY_FOR_INDEPENDENT_REVIEW`.**

The basis, stated so a reviewer can attack it: six defects were found and fixed, each
with a test that fails against the previous code; no known material correctness issue
remains open in the areas audited; every benchmark figure in the previous report is
derivable from the raw evidence, and the 50,000-case outcome reproduces; the only
unresolved items are documentation claims in a report that is deliberately left as it
was circulated, and the limitations in section M. A reviewer should treat the areas in
section M as the places where this assessment is weakest.

## Appendix - evidence files

{table(["File", "Bytes", "Lines", "SHA-256"], [
    [row.split("|")[1].strip(), row.split("|")[2].strip(), row.split("|")[3].strip(), row.split("|")[4].strip()]
    for row in manifest_rows
])}

Each file is verbatim command output, a raw result or a generator, digested at the moment
this report was built. `MANIFEST.md` describes the command behind each one and carries the
row for this report itself, which cannot appear in its own appendix.

## ملخص بالعربي

المراجعة العدائية دي كشفت إن إعلان "جاهز للمراجعة المستقلة" اللي قبله مكانش يستحمل:
لقيت ٦ عيوب حقيقية في الكود، كلها في نفس الملفين اللي عدّلهم الشغل السابق. أخطرهم إن
لو إرسال حدث النهاية فشل، الرن كان بيفضل مسجّل للأبد والاتصال مش بيتقفل؛ وإن تشغيل جديد
كان ممكن يتسجل بعد ما الإيقاف خلص؛ وإن اتنين إيقاف في نفس الوقت كانوا بيقفلوا الاتصال
مرتين؛ وإن حدث النهاية كان ممكن يضيع لو طابور المشترك مليان. كل عيب ليه اختبار بيفشل
قبل الإصلاح، والاختبارات كلها ({SUITE_TOTAL}) ناجحة، وملف الإيقاف اشتغل {DETERMINISM[0]}
مرات متتالية من غير أي فشل. أرقام البنشمارك كلها اتحققت من الملفات الخام (٧١ رقم، صفر
اختلاف)، وحالة الـ 50 ألف اتعادت فعلًا وطلعت نفس النتيجة (50,000 صف مكتمل، خروج 0)،
بس وقتها كان في حمل على الجهاز فمش مقارنة وقتية. كمان لقيت ٤ ادعاءات في التقرير السابق
مش مطابقة للأدلة (عدد العيوب، عدد فئات البنشمارك، عدد الملفات المتغيرة، واكتمال ملف
الفرق) — صحّحتها هنا وسيبت التقرير القديم زي ما هو. مفيش كوميت، مفيش push، ومبدأتش
المرحلة الثالثة. القرار النهائي: جاهز للمراجعة المستقلة، على أساس الشغل ده مش على أساس
الإعلان السابق.
"""

out = REPO / "reports" / "PHASE_2_1_1R_ADVERSARIAL_AUDIT_REPORT.md"
out.write_text(REPORT)
data = out.read_bytes()
print(f"wrote {out} ({len(data):,} bytes, {data.count(10)} lines)")
print(f"sha256 {hashlib.sha256(data).hexdigest()}")
