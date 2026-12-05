# Phase 3.2.4 execution report

Parent commit: `26c8f6b143826c6647ce8fa89ef3dffd4872e129`. Phase: 3.2.4 - the four items in the 6:56 PM directive plus
the roadmap canary. Every number below comes from a file in `phase3-evidence/phase324/`.

## (1) Live capture of the route 404, nine platforms

`scripts/capture_route_404_evidence.py` (new) asked each documented platform for an
absent account and for an absent route on the same host, live: 9 platforms,
18 requests, one run at `2026-12-05T16:58:19Z`. Raw responses in
`route-404-capture.json`, readable comparison in `ROUTE_404_COMPARISON.md`.

| platform | absent account | absent route | same leaves | same body |
| --- | --- | --- | --- | --- |
| github | 404 application/json | 404 application/json | True | False |
| codeberg | 404 application/json | 404 text/plain | False | False |
| devto | 404 application/json | 404 text/html | False | False |
| dockerhub | 404 application/json | 404 text/html | False | False |
| mastodon | 404 application/json | 404 */* | False | False |
| chesscom | 404 application/json | 404 application/json | False | False |
| lichess | 404 application/json | 404 text/html | False | False |
| mixcloud | 404 text/javascript | 404 text/javascript | True | True |
| gitea | 404 application/json | 404 text/plain | False | False |

**Identical bodies: github and mixcloud.** GitHub's two bodies are the same JSON object
(modulo whitespace), so the leaf-path sets and the leaf values agree; mixcloud's are
the same bytes. Both are declared in the catalog with
`Platform.absent_shape_shared_with_route=True`, and their absence is stored as the
weaker claim:

* state `NOT_FOUND` unchanged - the platform did answer 404 in its own shape;
* `verification=indicator`, confidence 0.5 (was `verified`, 0.9);
* `detail["absence"] = "<absence>_shared_with_route"`;
* the evidence sentence says the same host answers the same body for a route that does
  not exist, that the handle has no account at the time of the check, and that the
  answer is an indicator rather than a verified absence.

The other seven differ (`codeberg`/`gitea` answer `text/plain`; `devto`, `dockerhub`,
`mastodon`, `lichess` answer HTML; `chesscom` answers the same JSON keys with `code: 9`)
and keep `verified`, 0.9. The catalog and the capture are pinned to each other:
`tests/test_absent_shape_route_and_limits.py` reads this evidence file and fails if any
platform's flag disagrees with it.

## (2) GitHub's `documentation_url`

Captured verbatim: `https://docs.github.com/rest`, no fragment. The pattern is now the
prefix `https://docs\.github\.com/rest.*`. The relaxation is defensive only; the
captured body still classifies as GitHub's declared shape.

## (3) Deep nesting, and a row left in `running`

* `_parse_json` returns a module sentinel on `JSONDecodeError`, `UnicodeDecodeError`
  and `RecursionError`, so a body too deep to parse reads as "not JSON this collector
  can parse" and the answer is `UNKNOWN` instead of an exception leaving `interpret()`.
  `_json_leaves` stops at depth 32 and emits `<too deep to compare>`.
* `CollectorWorker.execute` wraps `_classify` in `try/except` (re-raising
  `CancelledError`). A raise is logged and turned into
  `TaskOutcome(status=FAILED, state=ERROR, error="classification failed: <ExcType>")`,
  so `_persist` always runs. Reading the code confirmed the old path left the durable
  task row in `running`; the new test asserts the row is not `running` after a
  classification failure and that only the exception class is recorded.

## (4) `UsernameCollector.check` had no kind concept

`check()` now takes `kind` (default `username`) and raises `ValueError` **before any
request is built** when `supports_kind(kind)` is false. An all-digit phone number
without a plus passes a username pattern, which is exactly how this would have leaked a
value to a platform that cannot answer for it. Tests cover the refusal, that nothing
was fetched, and that the default path is unchanged.

## Roadmap canary

There is no roadmap document in `docs/` (searched; none exists). The canary is recorded
as a later phase in `docs/collectors/DETECTION_RELIABILITY.md`, section "Later phases: a
shape-drift canary": a periodic probe of a known-existing handle on each enabled
platform, comparing the response shape with the recorded one and warning when it drifts.
Not implemented in this batch. Say if you want a standalone `docs/ROADMAP.md` instead.

## Tests and docs

* Full suite: 1457 passed, 4 skipped, 1 warning in 21.07s
* Unit subset (`-m "not integration"`): 1402 passed, 4 skipped, 55 deselected, 1 warning in 16.72s
* Collection: 1461 tests collected in 0.27s
* The project ships no linter or type checker (nothing in `requirements-dev.txt`,
  `pyproject.toml` or the venv), so there is no lint gate to report. `compileall` clean.
* Docs updated: `README.md` (test counts), `docs/collectors/DETECTION_RELIABILITY.md`,
  `docs/collectors/EDGE_CASES.md`, `docs/collectors/PLATFORM_MATRIX.md`.

## Known limits

* GitHub's bodies are identical modulo whitespace; I treat that as shared. The
  conservative reading costs GitHub 0.4 confidence and errs the right way.
* The canary is documentation only here.
* The audit log stays append-only at the application level, no DB triggers, as agreed.
