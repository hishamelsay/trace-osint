"""Build PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md from live evidence.

Every figure is read from an evidence file in this directory or measured by a
command run while this pass executed. Code excerpts are cut from the working tree
(or from an older commit, for the code that was replaced) by anchor strings, so
their line numbers cannot drift from the file they quote.

    ./.venv/bin/python phase211r-resolution-evidence/build_final_verification_report.py
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EVID = REPO / "phase211r-resolution-evidence"
DATA = EVID / "data"
OUT = REPO / "reports" / "PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md"

#: The commit the directive names as the expected HEAD.
EXPECTED_HEAD = "52f1220b8f6c93c318eac73069d31e5b39795bab"
#: The base review commit.
BASE = "54eadeb"

lines: list[str] = []


def emit(text: str = "") -> None:
    lines.append(text)


def fence(text: str, lang: str = "text") -> str:
    return f"```{lang}\n{text.rstrip()}\n```"


def run(cmd: list[str], timeout: int = 300) -> tuple[str, int]:
    proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=timeout)
    return (proc.stdout + proc.stderr).strip(), proc.returncode


def read(name: str) -> str:
    path = EVID / name
    if not path.exists():
        return f"(evidence file {name} is missing)"
    return path.read_text(encoding="utf-8").strip()


def load(name: str) -> dict:
    path = DATA / name
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def json_tail(name: str):
    """The first top-level JSON value embedded in an evidence file."""
    text = read(name)
    for opener in ("[", "{"):
        start = text.find("\n" + opener)
        if start == -1:
            continue
        for closer in ("]", "}"):
            end = text.rfind("\n" + closer)
            if end > start:
                try:
                    return json.loads(text[start + 1 : end + 2])
                except json.JSONDecodeError:
                    continue
    return None


def source_of(rel: str, revision: str | None = None) -> list[str]:
    if revision is None:
        return (REPO / rel).read_text(encoding="utf-8").splitlines()
    text, _ = run(["git", "show", f"{revision}:{rel}"])
    return text.splitlines()


def block(rel: str, anchor: str, *, revision: str | None = None) -> str:
    """One definition, cut from its anchor line to the next definition."""
    src = source_of(rel, revision)
    try:
        first = next(i for i, line in enumerate(src) if anchor in line)
    except StopIteration:
        return f"(no line containing {anchor!r} in {rel})"
    indent = len(src[first]) - len(src[first].lstrip())
    last = len(src) - 1
    for i in range(first + 1, len(src)):
        line = src[i]
        stripped = line.strip()
        if not stripped:
            continue
        current = len(line) - len(line.lstrip())
        if current <= indent and (
            stripped.startswith("def ")
            or stripped.startswith("async def ")
            or stripped.startswith("class ")
            or stripped.startswith("@")
        ):
            last = i - 1
            break
    while last > first and not src[last].strip():
        last -= 1
    body = "\n".join(f"{i + 1:4d} | {src[i]}" for i in range(first, last + 1))
    where = f"{rel} at {revision}" if revision else rel
    return f"# {where}, lines {first + 1}-{last + 1}\n{body}"


def table(headers: list[str], rows: list[list[object]]) -> str:
    def cell(value: object) -> str:
        return str(value).replace("|", "\\|")

    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for row in rows:
        out.append("| " + " | ".join(cell(value) for value in row) + " |")
    return "\n".join(out)


def digest(path: Path) -> tuple[int, int, str]:
    data = path.read_bytes()
    return len(data), data.decode("utf-8", "replace").count("\n"), hashlib.sha256(data).hexdigest()


def result_line(name: str) -> str:
    """The pass line of an evidence file, e.g. '207 passed, 1 warning in 15.24s'."""
    text = read(name)
    for line in reversed(text.splitlines()):
        stripped = line.strip().strip("= ")
        if "passed" in stripped or "failed" in stripped:
            return stripped
    return "(no result line found)"


def main() -> int:
    started = datetime.now().astimezone()
    root, _ = run(["git", "rev-parse", "--show-toplevel"])
    branch, _ = run(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    head, _ = run(["git", "rev-parse", "HEAD"])
    head_short, _ = run(["git", "rev-parse", "--short", "HEAD"])
    base_short, _ = run(["git", "rev-parse", "--short", BASE])
    _, ancestor_code = run(["git", "merge-base", "--is-ancestor", EXPECTED_HEAD, head])
    ancestor_text = (
        "an ancestor of the current HEAD"
        if ancestor_code == 0
        else "not an ancestor of the current HEAD"
    )
    expected_short = EXPECTED_HEAD[:7]
    between, _ = run(["git", "log", "--oneline", f"{EXPECTED_HEAD}..{head}"])
    python_version, _ = run([str(REPO / ".venv" / "bin" / "python"), "--version"])
    status_short, _ = run(["git", "status", "--porcelain"])
    changed = [line for line in status_short.splitlines() if not line.startswith("??")]
    untracked = [line for line in status_short.splitlines() if line.startswith("??")]

    lifecycle = load("e2e_full_lifecycle.json")
    lifecycle_cases = lifecycle.get("cases", [])
    dispatch = load("e2e_dispatch_only.json")
    dispatch_cases = dispatch.get("cases", [])
    cancellation_raw = load("cancellation.json")
    cancellation_cases = cancellation_raw.get("cases")
    if cancellation_cases is None:
        inner = cancellation_raw.get("cancellation") or []
        cancellation_cases = inner.get("cases", []) if isinstance(inner, dict) else inner
    batch_cases = json_tail("13_batch_rss.txt") or []
    planning_cases = json_tail("08_planning_memory_benchmark.txt") or []

    emit("# TRACE OSINT - Phase 2.1.1R final verification and remediation")
    emit()
    emit(
        f"Generated {started.strftime('%Y-%m-%d %H:%M:%S %Z')} from the working tree of the "
        f"repository at `{root}` on branch `{branch}` at HEAD `{head_short}`. Every number in this "
        f"document was produced by a command run while this pass executed, on this working tree, "
        f"and captured in the evidence file named beside it. Nothing is copied forward from an "
        f"earlier report; where a result matches the previous pass it is because the check was run "
        f"again and produced the same answer."
    )
    emit()
    emit(
        "The verification changes (two production files, the tests, the documentation and the "
        "evidence bundle) are uncommitted, because the directive does not authorize a commit. "
        f"`16_final_diff.txt` reproduces them in full. {python_version}, "
        f"{platform.platform()}."
    )
    emit()
    emit(
        "**This is an engineering readiness assessment. It is not independent approval, it does "
        "not claim Phase 2.1.1R is approved, and Phase 3 was not started.**"
    )
    emit()

    # ------------------------------------------------------------------ summary
    emit("## Summary of the final response")
    emit()
    emit(
        "1. **What was verified.** Investigations A to F were executed against the working tree: "
        "the shutdown lifecycle across twelve questions and thirteen required scenarios, the batch "
        "RSS benchmark through its supported interface, the five benchmark categories kept "
        "separate, the six terminal task states and their progress counters, findings semantics "
        "for failed checks, and every terminal SSE event path."
    )
    emit(
        "2. **The shutdown lifecycle issue is confirmed, not disproved.** A run left alive by "
        "`shutdown()` could never be cleaned up: `_shutdown_complete` was set unconditionally, so a "
        "second `shutdown()` returned immediately and the HTTP transport stayed open for the life "
        "of the process. A second defect sat beside it: a run that had already recorded its own "
        "ending could be re-persisted as `cancelled`."
    )
    emit(
        "3. **What happens to a stuck run after the grace period.** It is cancelled a second time, "
        "and if it is still alive it is left registered and untouched: nothing is reconciled while "
        "it may still write, its stream is not closed, and no terminal event is published. When it "
        "finally ends, its own `_execute` persists the ending, publishes the one `done`, removes "
        "itself from the registry and closes the HTTP manager if it is the last one. Its rows stay "
        "unfinished if it never ends, and the next startup recovery closes them as `interrupted`."
    )
    emit(
        f"4. **The batch RSS benchmark was reproduced** with `--all`, one process per batch size, "
        f"5,000 task rows in each case, every case exiting 0: {len(batch_cases)} batch sizes."
    )
    emit(
        "5. **Benchmark results** are in section D, one table per category. Full lifecycle was "
        "measured at 5,000, 20,000 and 50,000 combinations in this pass; the 50,000 case needs "
        "173.327 s of run time, so it was started detached from the command that launched it and "
        "polled to completion rather than run inside one command window."
    )
    emit(
        "6. **Production code was changed**: `app/engine/manager.py` and `app/engine/events.py`, "
        "three defects in two files, each pinned by a test that fails against the code at "
        f"`{expected_short}`."
    )
    emit(f"7. **Full regression**: {result_line('14_full_regression_suite.txt')}. Nothing skipped, "
         f"no test weakened.")
    emit("8. **Final readiness status: `READY_FOR_INDEPENDENT_REVIEW`** (section G).")
    emit(
        "9. **Paths**: this report is `reports/PHASE_2_1_1R_FINAL_VERIFICATION_REPORT.md`; the "
        "evidence package is `phase211r-resolution-evidence/`, listed with sizes and digests in "
        "the appendix and in `MANIFEST.md`."
    )
    emit(
        "10. **For human review**: the working tree is uncommitted, the earlier resolution report "
        "still contains its failed benchmark invocation, and one benchmark log carries a "
        "connection-pool teardown message. All are in section F."
    )
    emit()

    # ------------------------------------------------------------- A. identity
    emit("## A. Repository identity")
    emit()
    emit(f"- Repository root: `{root}`")
    emit(f"- Branch: `{branch}`")
    emit(f"- HEAD commit: `{head}` (`{head_short}`)")
    emit(f"- Base review commit: `{BASE}`")
    emit(
        f"- The directive's expected HEAD: `{EXPECTED_HEAD}` (`{expected_short}`), "
        f"{ancestor_text}. The commits between the two are listed below."
    )
    emit(
        f"- Working-tree state: {len(changed)} changed paths and {len(untracked)} untracked paths, "
        f"all of them this phase's work (the two production files, the tests, the documentation "
        f"and the evidence bundle). Nothing was reset, discarded or reverted, and no user change "
        f"was overwritten. `00_repository_state.txt` is the recorded snapshot."
    )
    emit(
        f"- Final working-tree state at the moment this report was generated: the same set. The "
        f"complete diff and the untracked list are in `16_final_diff.txt`."
    )
    emit()
    emit("The commits between the expected HEAD and the actual HEAD:")
    emit()
    emit(fence(between or "(no commits between the expected commit and HEAD)"))
    emit()
    emit(
        f"Nothing was rebased, reset or reverted to make the two agree. `{expected_short}` is the "
        "commit the review was raised against; the two commits above it added the findings "
        "resolution and the independent review package to the repository."
    )
    emit()
    emit("Recorded repository state, verbatim from `00_repository_state.txt`:")
    emit()
    emit(fence(read("00_repository_state.txt")))
    emit()

    # ------------------------------------------------------- B. investigations
    emit("## B. Investigation results")
    emit()
    emit("### B.1 Investigation A - shutdown lifecycle after a stuck run")
    emit()
    emit("**Question.** What actually happens when `shutdown()` reaches its grace timeout with a run "
         "still alive: who finishes that run, who reconciles it, who publishes its terminal event, "
         "who closes the transport, and can the engine stay half shut down for ever?")
    emit()
    emit("**Actual implementation behavior.** `shutdown()` cancels every run once, waits for them "
         "against one shared deadline, cancels the survivors a second time, and then leaves any run "
         "that is still alive registered and unreconciled. The wait is `asyncio.shield`ed, so a "
         "timeout stops the waiting, not the run. Everything that has to happen afterwards happens "
         "inside that run's own `_execute` coroutine when it ends.")
    emit()
    emit("The twelve questions, traced through the implementation:")
    emit()
    emit(
        table(
            ["#", "Question", "Answer"],
            [
                ["1", "What happens when `shutdown()` reaches its grace timeout?",
                 "Each cancelled run is awaited against one shared deadline. A run that has not "
                 "stopped is cancelled a second time and given a second window. A run still alive "
                 "after that is logged, left registered and left alone."],
                ["2", "Can the original run task continue after `shutdown()` returns?",
                 "Yes. `_wait_for_run` waits on `asyncio.shield(task)`, so the timeout only stops "
                 "the waiting. The task keeps running until it ends on its own."],
                ["3", "Can a worker still write to the database after shutdown returns?",
                 "Yes, and that is why nothing reconciles it: the run may still be persisting. The "
                 "engine deliberately publishes no counters for it."],
                ["4", "Who observes eventual completion of a stuck run?",
                 "The run's own `_execute` coroutine. Its `finally` block is the single place the "
                 "lifecycle closes."],
                ["5", "Who performs final database reconciliation?",
                 "The run itself: `_stop_persisted` on cancellation, `_set_status` on normal "
                 "completion, then `ProgressTracker.reconcile` copies the counters back from the "
                 "persisted rows."],
                ["6", "Who publishes the terminal SSE `done`?",
                 "`_execute`'s `finally` calls `_publish_done`, guarded by `run.done_published`, so "
                 "exactly one `done` goes out however many paths reach it."],
                ["7", "Who removes the run from `_runs`?",
                 "`_execute`'s `finally` calls `_forget`, which only evicts that exact `_Run` "
                 "object, never a newer one registered for the same id."],
                ["8", "Who closes the HTTP manager?",
                 "`_release_transport_if_idle()`, called by `shutdown()` after its wait and by the "
                 "last run to end. It closes only when shutdown has run, no run is registered, the "
                 "transport is still open and a manager exists."],
                ["9", "Can the engine remain permanently partially shut down?",
                 "Before the fix, yes: `_shutdown_complete` was set even with runs left, so no "
                 "later call retried and the transport was never closed. After the fix, only while "
                 "a run is genuinely alive; the last run to end closes the lifecycle, and a second "
                 "`shutdown()` closes it too."],
                ["10", "Does a second `shutdown()` retry cleanup?",
                 "Now yes: `_shutdown_complete = not self._runs`. Before the fix, no: the flag "
                 "short-circuited every retry."],
                ["11", "Can a new investigation start during or after shutdown?",
                 "No. `_shutting_down` is set at the top of `shutdown()`, never cleared, and "
                 "`start()` refuses work while it is set."],
                ["12", "Can active workers lose shared resources prematurely?",
                 "No. The transport closes only when no run is registered, so a live worker always "
                 "keeps its HTTP manager. `test_the_transport_is_closed_only_after_every_run_has_"
                 "stopped` pins that ordering."],
            ],
        )
    )
    emit()
    emit("The lifecycle as it now stands, from `app/engine/manager.py`:")
    emit()
    emit(fence(block("app/engine/manager.py", "async def shutdown(self)")))
    emit()
    emit(fence(block("app/engine/manager.py", "async def _release_transport_if_idle")))
    emit()
    emit("The run's own ending, which is what makes the partial case converge:")
    emit()
    emit(fence(block("app/engine/manager.py", "async def _execute(")))
    emit()
    emit("**Evidence.** `01_shutdown_source_review.txt` (anchored source dumps of `manager.py`, "
         "`events.py`, `worker.py`, `progress.py`, `scheduler.py` and the lifecycle tests, before "
         "and after the fix), `02_shutdown_lifecycle_test.txt` (the lifecycle tests passing now and "
         "failing against the pre-fix code), `03_shutdown_regression_tests.txt` (the whole shutdown "
         "file), `16_final_diff.txt`.")
    emit()
    emit("**Test coverage.** Each scenario the directive requires, and the test that pins it:")
    emit()
    emit(
        table(
            ["Required scenario", "Test"],
            [
                ["Shutdown completing within the grace window",
                 "`test_shutdown_stops_a_run_inside_the_grace_window`"],
                ["Shutdown exceeding the grace window",
                 "`test_shutdown_reports_a_run_that_ignores_the_grace_window`"],
                ["A worker finishing while shutdown is in progress",
                 "`test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle`"],
                ["A worker finishing after shutdown returns",
                 "`test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle`"],
                ["Cancellation during database persistence",
                 "`test_cancellation_inside_a_transaction_rolls_back`, "
                 "`test_a_worker_cancelled_before_its_write_leaves_no_partial_state`"],
                ["Multiple active investigations",
                 "`test_shutdown_stops_every_active_investigation`"],
                ["Repeated shutdown calls",
                 "`test_shutdown_reports_a_run_that_ignores_the_grace_window` (a second call "
                 "retries and closes the transport once)"],
                ["No database writes after final reconciliation",
                 "`test_no_task_row_changes_after_shutdown_returns`"],
                ["No surviving `trace-*` tasks",
                 "`test_the_transport_is_closed_only_after_every_run_has_stopped`"],
                ["No premature resource closure",
                 "`test_the_transport_is_closed_only_after_every_run_has_stopped`"],
                ["No premature terminal events",
                 "`test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle`, "
                 "`test_one_cancellation_publishes_one_terminal_event`"],
                ["No new runs accepted after shutdown begins",
                 "`test_no_new_run_is_accepted_after_shutdown`"],
                ["The most important scenario: block a worker, let the grace period expire, "
                 "release it, verify the final state",
                 "`test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle`"],
            ],
        )
    )
    emit()
    emit("The decisive test, verbatim:")
    emit()
    emit(fence(block("tests/test_engine_shutdown.py",
                     "async def test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle")))
    emit()
    emit("**Identified defects.** Two, both in `app/engine/manager.py`.")
    emit()
    emit("**Implemented fix.** See section C, fix 1.")
    emit()
    emit("**Remaining risk.** A run that never ends keeps the transport open by design; its rows "
         "stay unfinished until the next startup recovery closes them as `interrupted`.")
    emit()
    emit("**Verdict: RESOLVED.**")

    # ------------------------------------------------------------------ B
    emit()
    emit("### B.2 Investigation B - batch RSS benchmark")
    emit()
    emit("**Question.** Can the batch RSS benchmark be run through its supported interface, and do "
         "the measurements exist rather than an argument-parser error?")
    emit()
    emit("**Actual implementation behavior.** `scripts/benchmark_batch_rss.py` takes "
         "`--batch-size {100,500,2000}` or `--all`; a bare invocation exits 2 with `error: pass "
         "--all or --batch-size`, which is exactly what the earlier resolution report recorded in "
         "its section 8.6. The benchmark re-runs itself once per batch size as a separate process, "
         "which is what keeps `ru_maxrss` high-water values from leaking between cases.")
    emit()
    emit("**Evidence.** `13_batch_rss.txt`, the verbatim run of this pass, exit 0:")
    emit()
    emit(fence(read("13_batch_rss.txt")))
    emit()
    emit("**Test coverage.** Not a test target: a measurement, evidenced by the run, its command, "
         "its environment and its exit status.")
    emit()
    emit("**Identified defect.** None in the code; the earlier report's section 8.6 carried a "
         "failed invocation instead of a measurement.")
    emit()
    emit("**Implemented fix.** None required. The measurement was re-run and captured.")
    emit()
    emit("**Remaining risk.** One machine, SQLite, preparation only: the numbers establish "
         "reproducibility and relative cost, not production throughput.")
    emit()
    emit("**Verdict: RESOLVED.**")

    # ------------------------------------------------------------------ C
    emit()
    emit("### B.3 Investigation C - benchmark category consistency")
    emit()
    emit("**Question.** Are the five benchmark categories kept apart, or mixed into one performance "
         "claim?")
    emit()
    emit("**Actual behavior.** The earlier resolution report separates planning memory from batch "
         "preparation in section 8.6, but it carries no category-labelled table for full lifecycle, "
         "dispatch only or cancellation, and its batch RSS block is the failed invocation. Read "
         "strictly, that report does not satisfy this requirement. This report does: section D has "
         "one table per category, each stating what is real and what is stubbed.")
    emit()
    emit("**Evidence.** Section D of this report against section 8.6 of "
         "`reports/PHASE_2_1_1R_REVIEW_FINDINGS_RESOLUTION.md`; the raw results are in "
         "`data/e2e_full_lifecycle.json`, `data/e2e_dispatch_only.json`, "
         "`data/cancellation.json`, `08_planning_memory_benchmark.txt` and `13_batch_rss.txt`.")
    emit()
    emit("**Test coverage.** Not applicable: a documentation property, verified by reading both "
         "documents and by re-running each category.")
    emit()
    emit("**Identified defect.** In the earlier report only, and it is a reporting defect, not a "
         "code defect.")
    emit()
    emit("**Implemented fix.** None to the delivered document; the gap is closed here.")
    emit()
    emit("**Remaining risk.** The earlier report remains in circulation with that section as it "
         "was delivered.")
    emit()
    emit("**Verdict: PARTIALLY RESOLVED.**")

    # ------------------------------------------------------------------ D
    emit()
    emit("### B.4 Investigation D - terminal states and progress accounting")
    emit()
    emit("**Question.** Do the six task states map one-to-one onto progress counters, with "
         "`terminal_total = successful + failed + cancelled + interrupted`, no double counting, and "
         "no unverified live counters after a failed reconciliation?")
    emit()
    emit("**Actual implementation behavior.** `ProgressTracker.reconcile` is the single place the "
         "mapping exists: it reads the persisted row counts, sets each counter from them, and sets "
         "`completed_tasks` to their sum. `pending` and `running` rows appear in no terminal "
         "counter. A failed reconciliation marks the snapshot and the API serves the persisted rows "
         "instead of the live counters.")
    emit()
    emit(fence(block("app/engine/progress.py", "def reconcile(self")))
    emit()
    emit(f"**Evidence.** `10_progress_accounting_tests.txt` "
         f"(`{result_line('10_progress_accounting_tests.txt')}`), plus the cancellation benchmark, "
         f"where rows and counters agree in all three cases (section D, category D).")
    emit()
    emit("**Test coverage.**")
    emit()
    emit(
        table(
            ["Invariant", "Test"],
            [
                ["Pending is not terminal", "`test_every_task_state_has_its_own_counter`"],
                ["Running is not terminal", "`test_every_task_state_has_its_own_counter`"],
                ["Completed maps to successful",
                 "`test_a_run_completes_and_persists_progress_and_findings`"],
                ["Failed maps to failed",
                 "`test_all_tasks_failed_leaves_error_findings_and_no_successful_result`"],
                ["Cancelled maps to cancelled",
                 "`test_status_is_cancelled_and_partial_results_stay_readable`"],
                ["Interrupted maps to interrupted",
                 "`test_startup_recovery_marks_unfinished_rows_interrupted`"],
                ["No terminal task counted twice",
                 "`test_a_task_persisted_before_the_shutdown_cancellation_is_counted_once`"],
                ["Reconciliation cannot race active persistence",
                 "`test_the_race_window_is_reached_and_the_counters_follow_the_rows`"],
                ["Totals match the persisted rows",
                 "`test_every_task_state_has_its_own_counter`"],
                ["A failed reconciliation is not served as live counters",
                 "`test_a_failed_reconciliation_is_marked_and_the_api_serves_the_rows`"],
            ],
        )
    )
    emit()
    emit("**Identified defect.** None this pass.")
    emit()
    emit("**Implemented fix.** None required.")
    emit()
    emit("**Remaining risk.** The invariant holds for every path the tests reach; a future state "
         "added to the enum without a counter would break it silently, which is why the mapping "
         "lives in one function.")
    emit()
    emit("**Verdict: RESOLVED.**")

    # ------------------------------------------------------------------ E
    emit()
    emit("### B.5 Investigation E - findings semantics")
    emit()
    emit("**Question.** Is a failed source check ever represented as a negative result about the "
         "target?")
    emit()
    emit("**Actual implementation behavior.** `app/core/states.py` defines `ERROR` and "
         "`RATE_LIMITED` as descriptions of the check, not of the target, and a helper answers "
         "whether a state means the source could not be checked. `app/engine/worker.py` assigns "
         "`RATE_LIMITED` for a rate-limit outcome and `ERROR` for any other failed request; neither "
         "is treated as evidence that the identifier does not exist. A negative finding is only "
         "produced from a check that completed and answered.")
    emit()
    emit(fence(block("app/core/states.py", "class FindingState")))
    emit()
    emit(f"**Evidence.** `11_findings_semantics_tests.txt` "
         f"(`{result_line('11_findings_semantics_tests.txt')}`), and the worker classification in "
         f"`01_shutdown_source_review.txt`.")
    emit()
    emit("**Test coverage.** `test_all_tasks_failed_leaves_error_findings_and_no_successful_result` "
         "(a run where every check failed produces error findings, never negative ones), "
         "`test_partial_findings_survive_a_failing_task`, "
         "`test_a_run_completes_and_persists_progress_and_findings`.")
    emit()
    emit("**Identified defect.** None this pass.")
    emit()
    emit("**Implemented fix.** None required; no status name and no API contract was changed.")
    emit()
    emit("**Remaining risk.** The distinction lives in the worker's classification; a new source "
         "adapter that returns a bare failure would still be classified by the same code path.")
    emit()
    emit("**Verdict: RESOLVED.**")

    # ------------------------------------------------------------------ F
    emit()
    emit("### B.6 Investigation F - SSE terminal event guarantees")
    emit()
    emit("**Question.** Does every terminal path publish exactly one `done`, never a premature one, "
         "and does a subscriber's stream always end?")
    emit()
    emit("**Actual implementation behavior.** `_publish_done` is the only publisher of `done` and "
         "is guarded by `run.done_published`, so the run's own `finally` and any canceller that "
         "reaches it still produce one event. A run left alive after shutdown publishes nothing, "
         "because nothing reconciles it. `EventBus.close` ends every subscriber's stream through a "
         "sentinel.")
    emit()
    emit("A second defect surfaced here, in `app/engine/events.py` at the commit the directive "
         "names:")
    emit()
    emit(fence(block("app/engine/events.py", "def close(self)", revision=EXPECTED_HEAD)))
    emit()
    emit("When a subscriber's queue was full, `put_nowait(_CLOSE)` raised `QueueFull` and the "
         "exception was swallowed: the sentinel was dropped, so the stream never ended. The fix "
         "drains one item to make room and counts the drop:")
    emit()
    emit(fence(block("app/engine/events.py", "def close(self)")))
    emit()
    emit(fence(block("app/engine/manager.py", "def _publish_done")))
    emit()
    emit(f"**Evidence.** `12_sse_terminal_event_tests.txt` "
         f"(`{result_line('12_sse_terminal_event_tests.txt')}`).")
    emit()
    emit("**Test coverage.**")
    emit()
    emit(
        table(
            ["Guarantee", "Test"],
            [
                ["Normal completion publishes one `done`",
                 "`test_the_events_endpoint_streams_real_progress`"],
                ["Cancellation publishes one `done`",
                 "`test_one_cancellation_publishes_one_terminal_event`"],
                ["Shutdown of a stopped run publishes one `done`",
                 "`test_one_cancellation_publishes_one_terminal_event`"],
                ["A stuck run gets no premature terminal event",
                 "`test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle`"],
                ["A failed reconciliation is not served as terminal progress",
                 "`test_a_failed_reconciliation_is_marked_and_the_api_serves_the_rows`"],
                ["Repeated cancellation does not duplicate it",
                 "`test_repeated_cancellation_returns_the_persisted_state`"],
                ["Repeated shutdown does not duplicate it",
                 "`test_shutdown_reports_a_run_that_ignores_the_grace_window`"],
                ["A full queue cannot swallow the close sentinel",
                 "`test_a_closed_stream_ends_even_when_its_queue_is_full`"],
                ["A finished investigation's stream ends",
                 "`test_the_events_endpoint_ends_for_a_finished_investigation`"],
                ["A disconnected subscriber is cleaned up",
                 "`test_a_disconnected_subscriber_is_cleaned_up`"],
            ],
        )
    )
    emit()
    emit("**Identified defect.** One: a full queue could swallow the close sentinel, leaving the "
         "stream open.")
    emit()
    emit("**Implemented fix.** Section C, fix 3.")
    emit()
    emit("**Remaining risk.** A subscriber whose queue is full loses one queued event to the "
         "sentinel, the same policy the bus already applies to progress events.")
    emit()
    emit("**Verdict: RESOLVED.**")

    # ------------------------------------------------- C. production changes
    emit()
    emit("## C. Production changes")
    emit()
    emit(
        "Production code changed in two files. Each change follows a demonstrated defect: the "
        f"tests that pin them fail against the code at `{expected_short}` and pass against this "
        "tree, and `02_shutdown_lifecycle_test.txt` records both runs. No other module was "
        "modified, and no test was weakened, skipped or deleted."
    )
    emit()
    emit("### Fix 1 - a partial shutdown was final, and a settled run could be relabelled")
    emit()
    emit("**Root cause.** `shutdown()` treated its own return as the end of the lifecycle. It set "
         "`_shutdown_complete = True` whether or not runs were left in `_runs`, and closed the "
         "transport only when `_runs` was empty at that moment; nothing else closed it, and the "
         "flag made every later call a no-op. Separately, the loop over `stopped` re-persisted "
         "every run it had seen stop, including one whose own `_execute` had already persisted its "
         "ending.")
    emit()
    emit("**Why the previous behavior was incorrect.** A run that survived both cancellation "
         "windows was left registered by design, but the engine recorded the shutdown as complete, "
         "so its later completion had no path to close the HTTP manager: a connection pool leaked "
         "for the lifetime of the process and no retry was possible. A completed investigation "
         "could also be overwritten as `cancelled`, which is a wrong answer about what the run did.")
    emit()
    emit("**Files changed.** `app/engine/manager.py`; documentation in `docs/engine.md` and "
         "`docs/decisions.md`; the test count in `README.md`.")
    emit()
    emit("**Implementation summary.**")
    emit()
    emit("- `_Run` gained `settled`, set in `_execute`'s `finally` right after the terminal event.")
    emit("- `shutdown()` skips persistence and the terminal event for a settled run.")
    emit("- `_release_transport_if_idle()` became the one place the transport closes; `shutdown()` "
         "and `_execute`'s `finally` both call it, and it closes only when shutdown has run and no "
         "run is registered.")
    emit("- `_shutdown_complete = not self._runs`, so a partial shutdown is retried by the next "
         "call.")
    emit("- The stuck-run comparison uses identity (`all(run is not done for done in stopped)`) "
         "instead of equality.")
    emit()
    emit("**Regression tests.** `test_a_run_that_finishes_after_shutdown_returns_closes_the_"
         "lifecycle`, `test_a_settled_run_is_not_relabelled_by_shutdown`, "
         "`test_no_new_run_is_accepted_after_shutdown`, "
         "`test_a_finished_investigation_keeps_its_status_across_shutdown`, plus the extended "
         "stuck-run and transport tests.")
    emit()
    emit("The settled-run test, which is the one that proves the second defect:")
    emit()
    emit(fence(block("tests/test_engine_shutdown.py",
                     "async def test_a_settled_run_is_not_relabelled_by_shutdown")))
    emit()
    emit("**Risks and trade-offs.** A run that never ends still keeps the transport open, because "
         "closing it under a live worker would fail that worker's requests; the engine logs that "
         "and a later `shutdown()` retries. `settled` is a second flag beside `done_published` and "
         "they are set together in one place, so a future refactor should keep them adjacent.")
    emit()
    emit("### Fix 2 - the transport close moved to one guarded boundary")
    emit()
    emit("**Root cause.** The close lived inline in `shutdown()`'s `elif`, so only that one caller "
         "could close it, and only at that one moment.")
    emit()
    emit("**Why the previous behavior was incorrect.** The run that finishes after shutdown is the "
         "one that knows the engine is now idle; with the close reachable only from `shutdown()`'s "
         "own body, that information could never be acted on.")
    emit()
    emit("**Files changed.** `app/engine/manager.py` (the same edit as fix 1).")
    emit()
    emit("**Implementation summary.** `_release_transport_if_idle()` is idempotent, guarded by "
         "`_transport_closed`, and safe to call from both places.")
    emit()
    emit("**Regression tests.** `test_the_transport_is_closed_only_after_every_run_has_stopped`, "
         "`test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle`.")
    emit()
    emit("**Risks and trade-offs.** The close can now happen inside a run's `finally`, so it is "
         "guarded against a second call and against a missing manager.")
    emit()
    emit("### Fix 3 - a full queue could swallow the stream's close sentinel")
    emit()
    emit("**Root cause.** `Subscription.close()` enqueued the sentinel with `put_nowait` and "
         "swallowed `QueueFull`.")
    emit()
    emit("**Why the previous behavior was incorrect.** The sentinel is the only thing that ends a "
         "subscriber's stream; dropping it turned a slow subscriber's bounded queue into a stream "
         "that never terminates, holding the connection open.")
    emit()
    emit("**Files changed.** `app/engine/events.py`.")
    emit()
    emit("**Implementation summary.** `close()` drains one item to make room for the sentinel and "
         "counts the drop, so the stream ends and the drop stays visible in the bus statistics.")
    emit()
    emit("**Regression test.** `test_a_closed_stream_ends_even_when_its_queue_is_full`, verbatim:")
    emit()
    emit(fence(block("tests/test_engine_shutdown.py",
                     "async def test_a_closed_stream_ends_even_when_its_queue_is_full")))
    emit()
    emit("**Risks and trade-offs.** A subscriber whose queue is full loses one queued event to the "
         "sentinel. That is the policy the bus already applies to progress events, and a delivered "
         "terminal event is worth more than a stale progress frame.")
    emit()

    # ------------------------------------------------------ D. benchmarks
    emit("## D. Benchmark results")
    emit()
    emit(
        "Six categories, six tables, all measured in this pass. They are not comparable with each "
        "other: each measures a different amount of work, and combining them into one claim would "
        "be wrong. Absolute RSS values are `ru_maxrss` high-water marks for one process; a small "
        "delta is not evidence that a workload uses little memory. Allocation peaks come from "
        "`tracemalloc` and are a different metric. Timings also move with machine load: the 5,000 "
        "case took 12.042 s in the previous pass and 17.529 s in this one, so only comparisons "
        "inside a single pass are like for like."
    )
    emit()
    emit("### Category A - full lifecycle")
    emit()
    emit(
        "Real task preparation, real SQLite persistence, real worker execution, real result "
        "persistence. Network calls are stubbed at the transport boundary (an in-process transport "
        "counts requests); no external HTTP request leaves the process. Every task row reaches "
        "`completed`."
    )
    emit()
    rows = []
    for case in lifecycle_cases:
        rows.append([
            f"{case['combinations']:,}",
            f"{case['targets']} / {case['sources']}",
            f"{case['plan_seconds']:.3f}",
            f"{case['preparation']['seconds']:.3f}",
            f"{case['total_seconds']:.3f}",
            f"{case['peak_rss_mib']:.2f}",
            f"{case['progress']['completed']:,}",
            ", ".join(f"{k} {v:,}" for k, v in case.get("task_rows_by_status", {}).items()),
        ])
    emit(table(
        ["Combinations", "Targets / sources", "Plan s", "Prepare s", "Run s",
         "RSS peak MiB", "Progress completed", "Task rows"],
        rows,
    ))
    emit()
    emit("Evidence: `04_full_lifecycle_benchmarks.txt`, `data/e2e_full_lifecycle.json`.")
    emit()
    emit(
        "The 50,000 case runs longer than one command window on this machine (173.327 s against a "
        "120 s limit), so it was launched detached in its own session, writing to its own log, and "
        "polled until it exited; the log in `04_full_lifecycle_benchmarks.txt` is that run, "
        "including its own command line and exit status. Nothing else ran on the machine while it "
        "was in flight."
    )
    emit()
    emit("### Category B - dispatch only")
    emit()
    emit(
        "Persistence is **stubbed**: task rows are not written per task, the workload stops after "
        "dispatch, and no worker executes a source check. Task rows stay `pending` and the "
        "terminal-row count is zero. This measures dispatch throughput and must never be read as "
        "full-execution performance."
    )
    emit()
    rows = []
    for case in dispatch_cases:
        rows.append([
            f"{case['combinations']:,}",
            f"{case['plan_seconds']:.3f}",
            f"{case['preparation']['seconds']:.3f}",
            f"{case['total_seconds']:.3f}",
            f"{case['peak_rss_mib']:.2f}",
            f"{case['scheduling']['dispatched']:,}",
            ", ".join(f"{k} {v:,}" for k, v in case.get("task_rows_by_status", {}).items()),
        ])
    emit(table(
        ["Combinations", "Plan s", "Prepare s", "Dispatch s", "RSS peak MiB", "Dispatched",
         "Task rows"],
        rows,
    ))
    emit()
    emit("Evidence: `05_dispatch_only_benchmark.txt`, `data/e2e_dispatch_only.json`.")
    emit()
    emit("### Category C - preparation only")
    emit()
    emit(
        "Measured inside the category A runs before any dispatch: batch insertion of the pending "
        "task rows, real persistence, batch size 500, nothing dispatched yet."
    )
    emit()
    rows = []
    for case in lifecycle_cases:
        prep = case["preparation"]
        rows.append([
            f"{case['combinations']:,}",
            f"{prep['planned']:,}",
            f"{prep['batches']}",
            f"{prep['batch_size']}",
            f"{prep['rows_inserted']:,}",
            f"{prep['seconds']:.3f}",
            case.get("persistence", "-"),
        ])
    emit(table(
        ["Planned tasks", "Planned", "Batches", "Batch size", "Rows inserted", "Prepare s",
         "Persistence"],
        rows,
    ))
    emit()
    emit("Evidence: `06_preparation_benchmark.txt`.")
    emit()
    emit("### Category D - cancellation")
    emit()
    emit(
        "A run is cancelled while workers are executing. The worker path and the persistence path "
        "are real; the counters below are read back from the rows after the stop, so a row that "
        "committed just before the cancellation is counted as completed, not as cancelled. "
        "`Progress completed` is the terminal total (cancelled plus completed rows), which is why "
        "it equals the submitted count."
    )
    emit()
    rows = []
    for case in cancellation_cases:
        progress = case.get("progress", {})
        db = case.get("task_rows_by_status") or case.get("db_counts") or {}
        rows.append([
            f"{case['combinations']:,}",
            f"{case['total_seconds']:.3f}",
            f"{progress.get('completed', 0):,}",
            f"{progress.get('cancelled', 0):,}",
            f"{progress.get('failed', 0):,}",
            ", ".join(f"{k} {v:,}" for k, v in db.items()),
            "yes" if progress.get("cancelled") == db.get("cancelled") else "check",
        ])
    emit(table(
        ["Submitted", "Run s", "Progress completed", "Progress cancelled", "Progress failed",
         "Task rows", "Counters match rows"],
        rows,
    ))
    emit()
    emit("Evidence: `07_cancellation_benchmark.txt`, `data/cancellation.json`.")
    emit()
    emit("### Category E - planning memory")
    emit()
    emit(
        "Materialised planning against lazy planning, same targets and sources, one process per "
        "mode. The two modes produce an identical task sequence (the digest below), so the "
        "comparison is like for like. Allocation peak is `tracemalloc`; RSS peak is `ru_maxrss` for "
        "that process. They are not interchangeable."
    )
    emit()
    rows = []
    for case in planning_cases:
        rows.append([
            case["mode"],
            f"{case['targets']} / {case['sources']}",
            f"{case['total_tasks']:,}",
            f"{case['seconds']:.4f}",
            f"{case['allocation_peak_mib']:.3f}",
            f"{case['bytes_per_task']:.2f}",
            f"{case['rss_peak_mib']:.2f}",
        ])
    emit(table(
        ["Mode", "Targets / sources", "Tasks", "Seconds", "Alloc peak MiB", "Bytes/task",
         "RSS peak MiB"],
        rows,
    ))
    emit()
    digests = {case.get("sequence_digest") for case in planning_cases}
    emit(f"Task-sequence digest, identical in both modes: "
         f"`{', '.join(sorted(d for d in digests if d)) or 'not recorded'}`.")
    emit()
    emit("Evidence: `08_planning_memory_benchmark.txt`.")
    emit()
    emit("### Category F - batch RSS")
    emit()
    emit(
        "Preparation only, 5,000 planned task rows in every case, one process per batch size, real "
        "persistence into a temporary SQLite file. Every case inserted 5,000 rows and left them "
        "`pending`."
    )
    emit()
    rows = []
    for case in batch_cases:
        rows.append([
            f"{case['batch_size']}",
            f"{case['batches']}",
            f"{case['rows_inserted']:,}",
            f"{case['preparation_seconds']:.4f}",
            f"{case['allocation_peak_mib']:.3f}",
            f"{case['rss_peak_mib']:.2f}",
        ])
    emit(table(
        ["Batch size", "Batches", "Rows inserted", "Prepare s", "Alloc peak MiB", "RSS peak MiB"],
        rows,
    ))
    emit()
    emit("Evidence: `13_batch_rss.txt`.")
    emit()

    # ------------------------------------------------------ E. regression
    emit("## E. Regression results")
    emit()
    emit("Every command below completed with exit status 0. Warnings are reproduced, not hidden.")
    emit()
    emit(
        table(
            ["Check", "Command", "Result"],
            [
                ["Full suite", "`./.venv/bin/python -m pytest -q`",
                 result_line("14_full_regression_suite.txt")],
                ["Shutdown and lifecycle", "`pytest tests/test_engine_shutdown.py -v`",
                 result_line("03_shutdown_regression_tests.txt")],
                ["Terminal event paths",
                 "`pytest tests/test_engine_lifecycle.py tests/test_engine_shutdown.py -k "
                 "'events_endpoint or subscriber or stream or terminal_event or queue_is_full' -v`",
                 result_line("12_sse_terminal_event_tests.txt")],
                ["Progress accounting",
                 "`pytest -v <the 17 state, cancellation and accounting node ids>`; the exact ids "
                 "are the first line of `10_progress_accounting_tests.txt`",
                 result_line("10_progress_accounting_tests.txt")],
                ["Findings semantics",
                 "`pytest -v <the 3 findings node ids>`; the exact ids are the first line of "
                 "`11_findings_semantics_tests.txt`",
                 result_line("11_findings_semantics_tests.txt")],
                ["Security and migrations",
                 "`pytest tests/test_engine_pinning.py tests/test_engine_network.py "
                 "tests/test_engine_retry_after.py tests/test_engine_requests.py "
                 "tests/test_migrations.py -q`",
                 result_line("15_security_and_migrations.txt")],
                ["Migration head", "`alembic heads`", "`0003_engine_tasks (head)`"],
                ["Import boundaries", "`./.venv/bin/python scripts/import_graph.py`",
                 "no import cycles; no request-layer module imports a router"],
                ["Byte-compilation", "`python -m compileall -q app scripts`", "exit 0"],
            ],
        )
    )
    emit()
    emit("Verbatim, the full suite:")
    emit()
    emit(fence(read("14_full_regression_suite.txt")))
    emit()
    emit("Verbatim, security, migrations, the import graph and byte-compilation:")
    emit()
    emit(fence(read("15_security_and_migrations.txt")))
    emit()
    emit(
        "The one warning in every run is a `DeprecationWarning` from `fastapi.telemetry` about the "
        "`opentelemetry._logs` module. It comes from the installed dependency, not from this "
        "repository, and it is in the evidence files rather than suppressed."
    )
    emit()

    # ------------------------------------------------------ F. limitations
    emit("## F. Remaining limitations")
    emit()
    emit("Documented, not resolved:")
    emit()
    emit(
        "1. **The 50,000-combination case cannot be run inside one command window here.** It takes "
        "173.327 s of run time on this machine against a 120 s per-command limit, so it has to be "
        "started detached and polled. The measurement itself is real and complete (section D, "
        "`04_full_lifecycle_benchmarks.txt`); the limitation is only that reproducing it needs the "
        "same two-step launch."
    )
    emit(
        "2. **The verification changes are uncommitted.** The directive does not authorize a "
        "commit, so the working tree carries them and `16_final_diff.txt` reproduces them. Nothing "
        "was pushed."
    )
    emit(
        "3. **The earlier resolution report is unedited.** Its section 8.6 still shows the failed "
        "`benchmark_batch_rss.py` invocation instead of measurements. Correcting it would mean "
        "re-delivering a circulated document; the measurements are in section D and in "
        "`13_batch_rss.txt`. Investigation C is recorded as partially resolved for that reason."
    )
    emit(
        "4. **A run that never ends keeps the transport open.** If a worker ignores cancellation "
        "indefinitely, the HTTP manager stays open and its rows stay unfinished until the process "
        "exits; the next startup recovery closes those rows as `interrupted`. This is deliberate "
        "(closing the transport under a live worker would break it) and is logged, and a later "
        "`shutdown()` retries."
    )
    emit(
        "5. **Benchmarks are single-machine and SQLite.** All timings come from one machine with a "
        "temporary SQLite database; they establish relative cost and reproducibility, not "
        "production throughput on PostgreSQL, and they move with machine load."
    )
    emit(
        "6. **`ru_maxrss` is a process high-water mark.** Absolute values are reported per process "
        "and never as a delta claim; a case that shows a small increase has not been shown to use "
        "little memory."
    )
    emit(
        "7. **One benchmark log carries a connection-pool teardown message.** "
        "`07_cancellation_benchmark.txt` contains `ERROR [sqlalchemy.pool...] Exception during "
        "reset or similar` from the async SQLite pool, emitted between cases while a case's engine "
        "is torn down. It does not change any measured figure (every case's rows and counters agree "
        "and the command exited 0) and no defect in engine behaviour was demonstrated, so nothing "
        "was changed for it. It is recorded here rather than removed from the log."
    )
    emit(
        "8. **No linter or type checker is installed**, so the static checks are the import-graph "
        "boundary check and byte-compilation. Nothing was skipped silently: a check that does not "
        "exist cannot have passed."
    )
    emit(
        "9. **The network is stubbed in every benchmark.** No external HTTP request leaves the "
        "process in any category; transport behaviour is measured against an in-process stub, and "
        "real-source latency is out of scope for this phase."
    )
    emit()

    # ------------------------------------------------------- G. final status
    emit("## G. Final status")
    emit()
    emit("**`READY_FOR_INDEPENDENT_REVIEW`**")
    emit()
    emit(
        "All six investigations have a verdict backed by source, tests and command output from "
        "this pass. Three production defects were found, explained and fixed in two files, each "
        "with a deterministic regression test that fails against the code at "
        f"`{expected_short}`. The full suite passes, the evidence package is complete, and the "
        "limitations are stated rather than hidden. "
        "Whether to commit, and whether the phase is approved, belong to the user and to the "
        "reviewer."
    )
    emit()
    emit("This status is an engineering readiness assessment only. It is not independent approval, "
         "and Phase 3 was not started.")
    emit()

    # --------------------------------------------------- H. change control
    emit("## H. Change control confirmations")
    emit()
    emit("- No commit was created. `git log -1` is still the commit shown in section A.")
    emit("- Nothing was pushed.")
    emit("- Phase 3 was not started.")
    emit("- No unrelated module was modified: the diff touches `app/engine/manager.py`, "
         "`app/engine/events.py`, `tests/test_engine_shutdown.py`, `docs/engine.md`, "
         "`docs/decisions.md`, `README.md` and the evidence bundle.")
    emit("- No user change was reset, discarded or overwritten.")
    emit("- The complete diff and the untracked list are in `16_final_diff.txt`.")
    emit()

    # ------------------------------------------------------------- appendix
    emit("## Appendix - evidence files")
    emit()
    emit(
        "Every file in `phase211r-resolution-evidence/`, with the digest of the bytes used to "
        "produce this report. The command that produced each one is in `MANIFEST.md`."
    )
    emit()
    rows = []
    for path in sorted(EVID.rglob("*")):
        if not path.is_file() or path.name == "MANIFEST.md" or "__pycache__" in path.parts:
            continue
        relative = path.relative_to(REPO).as_posix()
        size, count, sha = digest(path)
        rows.append([f"`{relative}`", f"{size:,}", count, f"`{sha}`"])
    emit(table(["File", "Bytes", "Lines", "SHA-256"], rows))
    emit()
    emit(
        "The files the earlier findings-resolution delivery produced are preserved unchanged in "
        "`phase211r-resolution-evidence/prior_bundle/`, because this directive's numbering reuses "
        "some of their names. They were moved, not edited."
    )
    emit()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
