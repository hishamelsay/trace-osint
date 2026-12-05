"""Assemble the TRACE OSINT Phase 2.1 report PDF."""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, NextPageTemplate, PageBreak,
                                PageTemplate)

from rpt21_common import (ACCENT, CONTENT_W, MARGIN, NAVY, PAGE_H, PAGE_W, BULLETS,
                          CODE, H1, H2, H3, NumberedCanvas, P, SP, TBL, _running_header)

OUT = "/downloads/trace-osint/reports/TRACE_OSINT_Phase2.1_Report.pdf"
MONO = "<font name='Courier'>%s</font>"


def read(name: str) -> str:
    with open(os.path.join(HERE, name), encoding="utf-8") as handle:
        return handle.read()


def wrap(text: str, width: int = 110) -> str:
    """Hard-wrap for Preformatted, which never wraps by itself."""
    lines = []
    for line in text.splitlines():
        if len(line) <= width:
            lines.append(line)
            continue
        rest = line
        while len(rest) > width:
            cut = rest.rfind(" ", 0, width)
            if cut <= 0:
                cut = width
            lines.append(rest[:cut])
            rest = "    " + rest[cut:].lstrip()
        lines.append(rest)
    return "\n".join(lines)


def module_counts():
    rows = []
    for line in read("18_test_counts.txt").splitlines():
        match = re.match(r"\s+(\d+)\s+(tests/.*\.py)$", line)
        if match:
            rows.append((match.group(2), int(match.group(1))))
    return sorted(rows, key=lambda item: -item[1])


def total_tests() -> int:
    match = re.search(r"(\d+) passed", read("01_pytest_full.txt"))
    return int(match.group(1)) if match else 0


def new_test_total() -> int:
    counts = dict(module_counts())
    return sum(
        counts.get(name, 0)
        for name in (
            "tests/test_engine_pinning.py",
            "tests/test_engine_retry_after.py",
            "tests/test_engine_queue.py",
            "tests/test_engine_recovery.py",
        )
    )


def cover_page(canv, doc):
    canv.saveState()
    canv.setFillColor(NAVY)
    canv.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    canv.setFillColor(ACCENT)
    canv.rect(0, PAGE_H - 6 * mm, PAGE_W, 6 * mm, stroke=0, fill=1)
    canv.setFillColor(colors.white)
    canv.setFont("Helvetica-Bold", 30)
    canv.drawString(MARGIN, PAGE_H - 62 * mm, "TRACE OSINT")
    canv.setFont("Helvetica", 15)
    canv.setFillColor(colors.HexColor("#CFE3F7"))
    canv.drawString(MARGIN, PAGE_H - 74 * mm, "Phase 2.1 Report")
    canv.setFont("Helvetica-Bold", 12.5)
    canv.setFillColor(colors.white)
    canv.drawString(MARGIN, PAGE_H - 90 * mm, "Security, Reliability")
    canv.drawString(MARGIN, PAGE_H - 97 * mm, "and Queue Hardening")
    canv.setStrokeColor(colors.HexColor("#2B4C77"))
    canv.setLineWidth(0.8)
    canv.line(MARGIN, PAGE_H - 106 * mm, PAGE_W - MARGIN, PAGE_H - 106 * mm)
    canv.setFont("Helvetica", 9.5)
    canv.setFillColor(colors.HexColor("#E2ECF7"))
    lines = [
        "Correction report for the external technical reviewer",
        "5 December 2026   |   version 2.1",
        "",
        "%d tests, all passing   |   %d new tests   |   no new migration" % (total_tests(), new_test_total()),
        "Four corrections, no Phase 3 work",
    ]
    y = PAGE_H - 118 * mm
    for line in lines:
        canv.drawString(MARGIN, y, line)
        y -= 6 * mm
    canv.setFillColor(colors.HexColor("#122A4B"))
    canv.rect(MARGIN, 30 * mm, PAGE_W - 2 * MARGIN, 46 * mm, stroke=0, fill=1)
    canv.setFillColor(colors.HexColor("#CFE3F7"))
    canv.setFont("Helvetica", 8.6)
    box = [
        "Scope: Phase 2.1 only. Phase 3 (platform scanners) is not started.",
        "",
        "Every number in this report was produced by the command shown next to it,",
        "on this machine, from the snapshot delivered with it. Nothing contacts a",
        "real platform: every request in every test and measurement goes to a local",
        "server started by the test or script itself.",
    ]
    y = 68 * mm
    for line in box:
        canv.drawString(MARGIN + 8 * mm, y, line)
        y -= 5.4 * mm
    canv.restoreState()


def section1():
    out = [H1(1, "What was corrected")]
    out.append(P(
        "Phase 2.1 answers the four issues the reviewer raised against the Phase 2 snapshot. Each one was "
        "reproduced in the code before it was changed, each one has a named test that fails without the "
        "correction, and the full suite was re-run afterwards: " + str(total_tests()) + " tests pass, including "
        "every Phase 1, 1.1, 1.2 and 2 test."))
    out.append(TBL([
        ["Directive task", "What was wrong", "What changed", "Where"],
        ["1. DNS rebinding / SSRF (critical)",
         "The policy validated a resolved address, then aiohttp resolved the name again when it opened the "
         "socket: the address that was checked was not necessarily the address connected to.",
         "The validated addresses are pinned on a custom aiohttp resolver for each hop, the connector is built "
         "with it and without DNS caching, an unpinned host is refused, and the peer address of the "
         "established connection is checked against the pinned set.",
         "Sections 3, 9"],
        ["2. Retry-After across concurrent requests",
         "acquire() returned immediately when the minimum interval was zero, so a 429's Retry-After could be "
         "ignored by the next task to the same host.",
         "The deferral is a separate per-host deadline, enforced whatever the interval, on a monotonic clock, "
         "re-read after every wake, and cancellation-safe.",
         "Sections 4, 9"],
        ["3. Bounded task scheduling",
         "The scheduler built an unbounded queue and filled it before starting any consumer.",
         "One producer into a queue bounded by the new task_queue_size setting, a fixed consumer set, and "
         "stats that prove every task ends with exactly one outcome or is counted once as abandoned.",
         "Sections 5, 9"],
        ["4. Startup recovery",
         "A crash left investigations and task rows marked running for ever.",
         "After schema verification, unfinished rows become interrupted with a stated reason, the investigation "
         "becomes failed, completed rows and findings are untouched, nothing is re-run, and the pass is "
         "idempotent.",
         "Sections 6, 9"],
    ], [30 * mm, 52 * mm, 68 * mm, CONTENT_W - 150 * mm]))
    out.append(SP(4))
    out.append(P(
        "Two facts about scope. No migration was needed: the only schema-visible change is a new value for the "
        "existing task status column, so the head stays at " + MONO % "0003_engine_tasks" + ". And nothing in "
        "this phase contacts a real platform; the engine still has no platform list, and a source is "
        "contactable only after an operator registers it.", "small"))
    return out


def section2():
    out = [H1(2, "Baseline, and the four issues reproduced first")]
    out.append(P(
        "The Phase 2 snapshot at commit " + MONO % "e187ec9" + " was the starting point: 129 tests passing, "
        "engine code complete, and the four issues the reviewer described present in it. Each issue was "
        "reproduced before any change, so the fix answers an observed behaviour rather than a description."))
    out.append(TBL([
        ["Issue", "How it was reproduced"],
        ["1. Resolution happens twice",
         MONO % "NetworkPolicy.check_destination" + " resolved and validated the host, then "
         + MONO % "AiohttpTransport" + " handed the URL to aiohttp's own connector, which resolved the same name "
         "again when it opened the connection. The validated address was never bound to the socket."],
        ["2. Retry-After can be ignored",
         MONO % "HostRateLimiter.acquire" + " began with " + MONO % "if self._interval <= 0.0: return 0.0"
         + ", so with the default " + MONO % "per_host_min_interval_seconds=0" + " a deferral set by "
         + MONO % "defer()" + " had no effect on the next request."],
        ["3. Unbounded queue",
         MONO % "TaskScheduler.run" + " created " + MONO % "asyncio.Queue()" + " with no bound and called "
         + MONO % "put_nowait" + " for every task before creating a single consumer."],
        ["4. No recovery",
         "Nothing at startup looked for investigations left in " + MONO % "running" + ". The engine's own "
         "documentation listed it as a limitation: the next run reused the rows and the investigation status "
         "had to be reset by hand."],
    ], [40 * mm, CONTENT_W - 40 * mm]))
    out.append(SP(4))
    out.append(P("The suite at that commit, verbatim:", "small"))
    out.append(CODE("$ ./.venv/bin/python -m pytest -q\n129 passed, 1 warning in 8.01s"))
    out.append(P(
        "All four corrections are additive to the Phase 2 design: the same modules keep the same "
        "responsibilities, and no Phase 1 or Phase 2 behaviour was removed. The one structural change is a new "
        "module, " + MONO % "app/engine/resolver.py" + ", which owns the pinned resolver.", "small"))
    return out


def section3():
    out = [H1(3, "Task 1: DNS rebinding and pinned destinations")]
    out.append(P(
        "The gap is a time-of-check to time-of-use gap. A policy that validates a DNS answer and then lets the "
        "HTTP client resolve the name again has checked one address and connected to another. A name that "
        "answers with a public address for the check and a private one for the connection defeats the whole "
        "defence, and that is exactly the case a rebinding attacker arranges."))
    out.append(H2("The mechanism"))
    out.append(P("Every hop of every request now follows the same five steps:"))
    out.extend(BULLETS([
        "The policy resolves the host and checks <b>every</b> address in the answer. One private address among "
        "public ones blocks the request.",
        "The request path pins exactly that address set on " + MONO % "PinnedResolver" + " for the duration of "
        "the hop, in a " + MONO % "ContextVar" + ", so two concurrent requests for the same host cannot see "
        "each other's answer.",
        "The connector is built with that resolver and " + MONO % "use_dns_cache=False" + ", so a new "
        "connection can only be opened to a pinned address, and a host that was never pinned is refused "
        "outright rather than resolved.",
        "The peer address of the established connection is read back from the socket and compared with the "
        "pinned set before the response is used.",
        "Every redirect hop repeats steps 1 to 4, so a public URL cannot redirect the engine into the local "
        "network.",
    ]))
    out.append(P(
        "The URL keeps the original host name. That is deliberate: the " + MONO % "Host" + " header, TLS SNI "
        "and certificate verification all keep naming the host, and only the address lookup is replaced. The "
        "alternative, connecting to the IP literal and setting the header by hand, would have broken SNI and "
        "certificate verification."))
    out.append(H2("What is claimed, and what is not"))
    out.append(P(
        "The claim is: the socket is opened to an address the security policy checked. That claim is backed by "
        "the pinned resolver, which cannot answer with anything else, and by the peer check, which reads the "
        "address back from the established connection. It is not a claim that a name is safe to resolve, and "
        "this report does not make that claim."))
    out.append(P(
        "A pooled connection is not a bypass: it was opened to a pinned address, and the peer check runs on "
        "every response that uses it. Loopback stays refused in production; the exception exists only in the "
        "injected test helper, as before."))
    out.append(H2("Evidence"))
    out.append(P("The policy decisions, from " + MONO % "scripts/dns_pinning_demo.py" + " (evidence 05):", "small"))
    out.append(CODE(wrap(read("05_dns_pinning_demo.txt"))))
    out.append(P(
        "The transport-level tests in section 9 go further than the policy: one pins a name to an address that "
        "does not answer (127.0.0.2) and shows the request fails even though the system resolver would have "
        "sent it to the server listening on 127.0.0.1. That is the difference between validating a lookup and "
        "pinning a connection."))
    return out


def section4():
    out = [H1(4, "Task 2: Retry-After across concurrent requests")]
    out.append(P(
        "A " + MONO % "Retry-After" + " is a deadline for the host, not a pause for the one task that happened "
        "to receive the 429. The limiter treated it as the latter: " + MONO % "defer()" + " pushed the host's "
        "next rate-limit slot forward, and " + MONO % "acquire()" + " returned immediately when the configured "
        "minimum interval was zero, which is the default. Any concurrent task to the same host could therefore "
        "send its request while the host was asking for quiet."))
    out.append(H2("The correction"))
    out.append(P("Two waits are now tracked separately, and both are enforced:"))
    out.extend(BULLETS([
        "The configured minimum interval between requests to one host.",
        "A per-host deferral deadline, set by " + MONO % "Retry-After" + " on any retried status (429 and 503 "
        "in the default policy), enforced whatever the interval is, including zero.",
    ]))
    out.append(P(
        "The waiting loop re-reads the deadline after every wake, so a task that is already waiting still "
        "honours a deferral that arrives while it sleeps. Deadlines are monotonic, so a wall-clock adjustment "
        "cannot shorten or extend them. Two concurrent deferrals keep the later deadline rather than letting "
        "the second shorten the first. A slot is reserved only on the way out of " + MONO % "acquire" + ", so a "
        "task cancelled while waiting leaves no reservation behind and the deadline still applies to everyone "
        "else. Requests to other hosts are untouched."))
    out.append(P("The waiting loop, verbatim from " + MONO % "app/engine/rate_limiter.py" + ":", "small"))
    out.append(CODE(wrap(
        "        waited = 0.0\n"
        "        while True:\n"
        "            async with self._lock:\n"
        "                now = self._clock()\n"
        "                ready_at = max(\n"
        "                    self._next_slot.get(host, now),\n"
        "                    self._deferred_until.get(host, now),\n"
        "                )\n"
        "                if ready_at <= now:\n"
        "                    # Reserve before returning, so the next task measures from here.\n"
        "                    self._next_slot[host] = now + self._interval\n"
        "                    return waited\n"
        "                delay = ready_at - now\n"
        "            self._waits += 1\n"
        "            self._total_wait += delay\n"
        "            try:\n"
        "                await self._sleep(delay)\n"
        "            except asyncio.CancelledError:\n"
        "                self._cancellations += 1\n"
        "                raise\n"
        "            waited += delay")))
    out.append(H2("Evidence"))
    out.append(P(
        "Nine tests in " + MONO % "tests/test_engine_retry_after.py" + " (evidence 07). Six drive the limiter "
        "with a fake monotonic clock so the assertions are exact; three run a real 429 through the request "
        "manager against the local server. The measured behaviour: after a 429 with "
        + MONO % "Retry-After: 1" + ", the next request to the same host waited at least 0.9 s, while a request "
        "to a different host on the same server completed in under 0.5 s."))
    return out


def section5():
    out = [H1(5, "Task 3: bounded task scheduling")]
    out.append(P(
        "The scheduler used to build one queue entry per (target, source) pair before the first request, from "
        "an unbounded queue. A large investigation therefore allocated the whole work list up front, and the "
        "number of queued items grew with the investigation rather than with the machine."))
    out.append(H2("The correction"))
    out.append(P(
        "One producer walks the task list and pushes into a queue bounded by " + MONO % "task_queue_size"
        + " (new setting, default 64). A fixed set of " + MONO % "min(max_concurrent_requests, len(tasks))"
        + " consumers pulls from it. When the queue is full the producer waits, so back-pressure replaces "
        "unbounded allocation. The queue bounds what is <i>waiting</i>; the concurrency controller still bounds "
        "what is <i>running</i>, and the two cannot contradict each other."))
    out.append(P(
        "Cancellation has a closed set of things to stop: the producer and the consumers. A producer blocked on "
        "a full queue is cancelled with them, so nothing is left waiting on a queue nobody drains. Every task "
        "either produces exactly one outcome or is counted exactly once as abandoned, and the two numbers "
        "always sum to the task count. " + MONO % "SchedulerStats" + " records the numbers, which is what the "
        "stress evidence prints."))
    out.append(H2("Measured"))
    out.append(P("From " + MONO % "scripts/engine_stress.py" + " (evidence 04), verbatim:", "small"))
    out.append(CODE(wrap(read("04_stress.txt"))))
    out.append(P(
        "The memory figure is the peak traced allocation of the run, measured with "
        + MONO % "tracemalloc" + " around the scheduler alone. It is reported as an order of magnitude, not as "
        "a precise cost: the point is that 5000 tasks do not cost 5000 queue entries.", "small"))
    return out


def section6():
    out = [H1(6, "Task 4: startup recovery for interrupted investigations")]
    out.append(P(
        "A process that stops mid-run leaves an investigation marked " + MONO % "running" + " and task rows "
        "marked " + MONO % "running" + " or " + MONO % "pending" + ". Nothing in the database will ever finish "
        "them, so the next process closes them out at startup, and only after the schema revision has been "
        "verified."))
    out.append(TBL([
        ["Requirement", "How it is met"],
        ["Detect abandoned running investigations", MONO % "InvestigationRepository.list_by_status(RUNNING)" + " at startup."],
        ["Identify their unfinished task rows", MONO % "EngineTaskRepository.list_unfinished" + ": rows in pending or running."],
        ["Preserve completed task rows and findings", "Only unfinished rows are written. Findings are never touched by recovery."],
        ["Explicit reason or documented interrupted state",
         "New terminal task status " + MONO % "interrupted" + ", with a reason naming the recovery and the schema revision."],
        ["Update investigation status consistently", "The investigation becomes " + MONO % "failed" + ", so it is no longer reported as running."],
        ["Never silently discard findings", "The pass counts and logs the findings it preserved; it writes none."],
        ["Never automatically repeat completed tasks", "Recovery runs no task. A later run starts from the stored plan."],
        ["Idempotent", "Only rows still pending or running are selected, so a second startup finds nothing and changes nothing."],
        ["Runs only after schema verification",
         MONO % "engine.start(schema_verified_revision=...)" + " refuses to recover without the verified revision; the "
         "lifespan passes " + MONO % "app.state.schema_revision" + "."],
        ["Structured logs", "One warning per recovered investigation and a " + MONO % "startup recovery finished"
         + " summary with the counts."],
    ], [52 * mm, CONTENT_W - 52 * mm]))
    out.append(SP(4))
    out.append(P(
        "Progress reports the new state rather than hiding it: " + MONO % "interrupted_tasks" + " is a new "
        "additive field in the progress payload, interrupted rows count as completed (they are terminal) and "
        "never as successful. No migration was needed: the task status column already stores a string."))
    out.append(H2("Evidence"))
    out.append(P(
        "A crash state built by hand, then a new engine starting against the same database, from evidence 10:",
        "small"))
    log = read("10_recovery_log.txt")
    start = log.find("== state left by the crashed process")
    out.append(CODE(wrap(log[start:] if start > 0 else log)))
    return out


def section7():
    out = [H1(7, "Regression testing")]
    out.append(P(
        "The whole suite was run after the last change. Nothing was skipped, and no previously passing test "
        "was removed or weakened; the only test file that changed outside the four new modules is "
        + MONO % "tests/engine_support.py" + ", which gained two server routes the new tests need."))
    out.append(P("Verbatim, from evidence 01:", "small"))
    raw = [line for line in read("01_pytest_full.txt").splitlines() if not line.startswith("# $")]
    out.append(CODE(wrap("\n".join(raw).strip())))
    out.append(P(
        "The single warning is FastAPI's own OpenTelemetry deprecation, present since Phase 1. There are no "
        "failed tests, no errors, no skips and no xfails.", "small"))
    out.append(H2("Tests per module"))
    rows = [["Module", "Tests"]]
    for name, count in module_counts():
        rows.append([name, str(count)])
    rows.append(["Total", str(total_tests())])
    out.append(TBL(rows, [CONTENT_W - 26 * mm, 26 * mm]))
    out.append(SP(3))
    out.append(P(
        "New in this phase: " + MONO % "test_engine_pinning.py" + " (18), "
        + MONO % "test_engine_retry_after.py" + " (9), " + MONO % "test_engine_queue.py" + " (6) and "
        + MONO % "test_engine_recovery.py" + " (5, including one that guards the import order described below). "
        "The Phase 2 suite of 129 is unchanged and still green.", "small"))
    out.append(H2("A defect the evidence capture found"))
    out.append(P(
        "Running the recovery demonstration as a standalone program surfaced a circular import that the test "
        "suite had never hit: " + MONO % "app/db/repositories/engine_tasks.py" + " imports "
        + MONO % "app.engine.models" + ", the engine package re-exported the facade eagerly, and the facade "
        "imports the repository back. Importing the repository first therefore failed. The package now "
        "re-exports lazily, and a test imports the repository in a subprocess to keep it that way. It is "
        "reported here because the first evidence capture recorded the traceback and the second one does not."))
    return out


def section8():
    out = [H1(8, "Documentation")]
    out.append(TBL([
        ["File", "What changed"],
        ["README.md", "Test count (" + str(total_tests()) + "), a hardening section for the four corrections, and "
                      + MONO % "task_queue_size" + " in the settings list."],
        ["docs/engine.md", "New sections on DNS pinning, startup recovery and bounded dispatch; the limiter and "
                           "module tables updated; the crash limitation rewritten."],
        ["docs/architecture.md", "The pinning boundary, the bounded dispatch, and the rule that recovery runs "
                                 "only after schema verification."],
        ["docs/api.md", MONO % "interrupted_tasks" + " in the progress payload, with what it means."],
        ["docs/decisions.md", "Decisions N to Q: pinning, Retry-After as a host deadline, bounded dispatch, and "
                              "interrupted as its own terminal state."],
        [".env.example", "The engine settings that had defaults but were not listed, including the new queue bound."],
    ], [34 * mm, CONTENT_W - 34 * mm]))
    return out


def section9():
    out = [H1(9, "Directive requirements, one by one")]
    out.append(P(
        "Each numbered requirement of the four tasks, with the test or evidence that answers it. Test names are "
        "exact; the verbose runs are in evidence 02, 06, 07, 08 and 09."))
    out.append(H2("Task 1 - DNS rebinding / SSRF"))
    out.append(TBL([
        ["Requirement", "Answered by"],
        ["1. The connection uses only an address the policy validated",
         MONO % "test_the_connector_uses_the_pinned_destination" + ", " + MONO % "test_a_pin_that_disagrees_with_the_system_answer_is_the_one_used"],
        ["2. A safe custom resolver or equivalent pinning",
         MONO % "app/engine/resolver.py" + " (" + MONO % "PinnedResolver" + "), "
         + MONO % "test_the_resolver_answers_only_with_the_pinned_addresses"],
        ["3. The original host name is kept for SNI and certificates",
         "The URL is unchanged; " + MONO % "test_the_connector_uses_the_pinned_destination" + " asserts the server "
         "received the name, not the address."],
        ["4. The correct Host header", "Same test: " + MONO % "server.hosts == ['localhost']" + "."],
        ["5. The same guarantees on every redirect",
         MONO % "test_every_hop_of_a_redirect_chain_is_validated" + ", "
         + MONO % "test_a_redirect_to_a_privately_resolving_host_is_refused"],
        ["6. Revalidate when establishing a new connection",
         "Each hop re-resolves and re-validates; the connector does not cache DNS "
         "(" + MONO % "use_dns_cache=False" + ")."],
        ["7. Pooled connections cannot bypass the policy",
         "A pooled connection was opened to a pinned address, and the peer check runs on every response."],
        ["8. Loopback stays off in production",
         MONO % "test_the_production_transport_is_pinned_and_keeps_loopback_off"],
        ["9. Local testing only through injected configuration",
         "The test helper builds its own policy with " + MONO % "allow_loopback=True" + "; the production factory "
         "never does."],
        ["Public answer followed by a private one is blocked",
         MONO % "test_a_public_answer_followed_by_a_private_answer_is_blocked"],
        ["Mixed public/private answers are blocked", MONO % "test_mixed_public_and_private_answers_are_blocked"],
        ["IPv4 and IPv6 destinations are validated",
         MONO % "test_public_ipv4_and_ipv6_destinations_are_accepted" + ", "
         + MONO % "test_private_ipv6_and_metadata_answers_are_blocked"],
        ["The connector uses the validated destination",
         MONO % "test_the_connector_uses_the_pinned_destination" + ", "
         + MONO % "test_the_peer_address_is_checked_against_the_pinned_set"],
    ], [58 * mm, CONTENT_W - 58 * mm]))
    out.append(SP(3))
    out.append(H2("Task 2 - Retry-After"))
    out.append(TBL([
        ["Requirement", "Answered by"],
        ["Enforced independently of the minimum interval",
         MONO % "test_a_deferral_is_respected_when_the_minimum_interval_is_zero"],
        ["All later requests to the host respect it", MONO % "test_a_second_concurrent_request_cannot_pass_the_deadline"],
        ["Other hosts stay independent", MONO % "test_another_host_is_not_delayed_by_a_deferral"],
        ["Monotonic time for deadlines", "The limiter's clock is " + MONO % "time.monotonic" + "; the tests drive it explicitly."],
        ["Concurrent deferrals are safe", MONO % "test_two_deferrals_keep_the_later_deadline"],
        ["Cancellation during a wait is safe",
         MONO % "test_cancellation_during_a_rate_limit_wait_does_not_corrupt_the_limiter"],
        ["A 429 with Retry-After is honoured end to end",
         MONO % "test_a_429_defers_the_host_through_the_request_manager" + ", "
         + MONO % "test_a_503_with_retry_after_also_defers_the_host"],
    ], [58 * mm, CONTENT_W - 58 * mm]))
    out.append(SP(3))
    out.append(H2("Task 3 - bounded scheduling"))
    out.append(TBL([
        ["Requirement", "Answered by"],
        ["A configurable bounded queue", MONO % "task_queue_size" + " in Settings; " + MONO % "test_a_large_task_collection_stays_bounded"],
        ["Producer/consumer dispatch", MONO % "TaskScheduler.run" + ": one producer, a fixed consumer set."],
        ["Consumer count stays bounded", MONO % "stats.consumers == 4" + " in the same test, at 500 tasks."],
        ["Cancellation leaves no blocked producer or consumer",
         MONO % "test_cancellation_leaves_no_blocked_producer_or_consumer"],
        ["Every task gets exactly one terminal outcome", "Outcomes plus abandoned equal the task count, in the "
         "stress evidence and in the cancellation test."],
        ["No task per target/source combination", MONO % "test_no_asyncio_task_is_created_per_unit_of_work"],
        ["Accurate progress accounting", MONO % "test_progress_accounting_matches_the_outcomes"],
        ["Stress measurements", "Evidence 04: 5000 tasks, and 200 real requests with the peak in flight measured "
                                "at the server."],
    ], [58 * mm, CONTENT_W - 58 * mm]))
    out.append(SP(3))
    out.append(H2("Task 4 - startup recovery"))
    out.append(TBL([
        ["Requirement", "Answered by"],
        ["Detect abandoned investigations, identify unfinished rows",
         MONO % "test_startup_recovery_closes_an_interrupted_investigation"],
        ["Preserve completed rows and findings, create no duplicates", "The same test compares the finding set "
         "before and after recovery."],
        ["Never repeat completed tasks", "Recovery executes nothing; only bookkeeping is written."],
        ["Idempotent", MONO % "test_recovery_is_idempotent"],
        ["Only after schema verification",
         MONO % "test_recovery_does_not_run_without_a_verified_schema_revision"],
        ["A finished investigation is left alone", MONO % "test_recovery_leaves_a_finished_investigation_alone"],
        ["Structured logs", "Evidence 10: the warning per investigation and the summary line."],
        ["A crash, then a new instance on the same database", "Evidence 10, plus the four tests above."],
    ], [58 * mm, CONTENT_W - 58 * mm]))
    return out


def section10():
    out = [H1(10, "Known limitations after 2.1")]
    out.append(TBL([
        ["Limitation", "Detail", "Path forward"],
        ["Pinning is per hop, not per connection pool entry",
         "A pooled connection is reused only for the host it was opened to, and its peer is re-checked on every "
         "response. A new connection is pinned from a fresh resolution.",
         "Nothing to change for this phase; a per-connection audit log would make the reuse visible."],
        ["Recovery repairs bookkeeping, not data",
         "A crash between writing a finding and writing its task row cannot be reconstructed from the engine's "
         "own record. The finding that exists is kept as written.",
         "A single-transaction write of both rows, or an outbox, when the database allows it."],
        ["A recovered run is not resumed",
         "The investigation becomes failed and the plan stays as it was. A later run starts the plan again from "
         "the beginning.",
         "A resume mode that skips rows already completed, when the scanners exist."],
        ["The event bus is in process",
         "Two uvicorn workers do not share it, so the engine is specified for a single worker.",
         "A shared broker (documented upgrade path, unchanged from Phase 2)."],
        ["SQLite single writer",
         "Persistence steps are short, but writes serialise across processes.",
         "PostgreSQL, already supported by the settings and the models."],
        ["One request per task",
         "Pagination, multi-step platform flows and authenticated sessions are not modelled.",
         "Platform integration phase."],
        ["No CI pipeline",
         "The suite runs from the README command on the delivered machine.",
         "Add a pipeline when there is more than one contributor."],
    ], [40 * mm, 68 * mm, CONTENT_W - 108 * mm]))
    return out


def section11():
    out = [H1(11, "Reproducing every number")]
    out.append(P("From the root of the snapshot, with the pinned virtual environment:", "small"))
    out.append(CODE(wrap(
        "# the whole suite\n"
        "./.venv/bin/python -m pytest -q\n"
        "\n"
        "# the four new modules, verbose\n"
        "./.venv/bin/python -m pytest tests/test_engine_pinning.py tests/test_engine_retry_after.py \\\n"
        "    tests/test_engine_queue.py tests/test_engine_recovery.py -v\n"
        "\n"
        "# the stress measurements (queue depth, consumers, peak in flight, memory, cancellation)\n"
        "./.venv/bin/python scripts/engine_stress.py\n"
        "\n"
        "# the pinning decisions\n"
        "./.venv/bin/python scripts/dns_pinning_demo.py\n"
        "\n"
        "# everything above, into phase21-evidence/\n"
        "./scripts/capture_evidence_21.sh")))
    out.append(P("Git history of this phase, verbatim from evidence 15:", "small"))
    log = read("15_git_log.txt").splitlines()
    commits = [line for line in log if line and not line.startswith(" ") and not line.startswith("---")]
    head = "\n".join(commits[:8])
    out.append(CODE(wrap(head)))
    out.append(P(
        "The evidence files were captured after the Phase 2.1 code commit and before the bookkeeping commit that "
        "adds them, so that last commit cannot appear in its own git log. The snapshot's HEAD is one commit "
        "later than the newest entry above.", "small"))
    return out


def appendices():
    out = [PageBreak(), H1("A", "Stress output, verbatim")]
    out.append(CODE(wrap(read("04_stress.txt"))))
    out.append(SP(4))
    out.append(H1("B", "Recovery log, verbatim"))
    out.append(CODE(wrap(read("10_recovery_log.txt"))))
    out.append(SP(4))
    out.append(H1("C", "Settings and migration"))
    out.append(CODE(wrap(read("11_settings.txt"))))
    out.append(SP(3))
    out.append(CODE(wrap(read("12_migration.txt"))))
    out.append(SP(4))
    out.append(H1("D", "Repository hygiene"))
    out.append(CODE(wrap(read("14_repo_hygiene.txt"))))
    return out


def main() -> None:
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    doc = BaseDocTemplate(
        OUT, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=19 * mm, bottomMargin=18 * mm,
        title="TRACE OSINT - Phase 2.1 Report: Security, Reliability and Queue Hardening",
        author="TRACE OSINT implementation team",
        subject="Phase 2.1: DNS pinning, Retry-After deferral, bounded dispatch and startup recovery",
        creator="ReportLab",
    )
    frame = Frame(MARGIN, 18 * mm, PAGE_W - 2 * MARGIN, PAGE_H - 37 * mm, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[frame], onPage=cover_page),
        PageTemplate(id="main", frames=[frame], onPage=_running_header),
    ])
    story = [NextPageTemplate("main"), PageBreak()]
    for builder in (section1, section2, section3, section4, section5, section6, section7,
                    section8, section9, section10, section11):
        story += builder()
    story += appendices()
    doc.build(story, canvasmaker=NumberedCanvas)
    print("wrote", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
