# Collector architecture (Phase 3.0)

How a username check is structured, where it sits in the engine, and the one
rule that keeps it safe: the collector never makes an HTTP request itself.

> Written in Phase 3.0, when the catalog held six entries. The layer has since
> gained the identifier sources, the absent-shape verdict policy in `detection.py`
> and startup registration. The module table below is current; the policy itself is
> in `DETECTION_RELIABILITY.md`.

## Modules

`app/collectors/` is a self-contained layer. It depends on `app.core.states` and
`app.engine.models` (for the `FetchResult` value object) and on nothing else in
the application; the engine depends on it, never the other way round.

| Module | Responsibility |
| --- | --- |
| `models.py` | `Platform` (the full description of a source) and `Detection` (the answer to one check) |
| `platforms.py` | The username catalog: thirteen approved entries, twenty-two excluded ones with reasons |
| `identifier_platforms.py` | The three identifier sources (email and phone), each disabled by default with the reason beside it |
| `identifiers.py` | The key-gated collectors for those three, and the patterns an email address and a phone number have to match |
| `bootstrap.py` | Copies the enabled catalog into the `sources` table at startup, skipping disabled entries and never modifying an existing row |
| `detection.py` | The whole detection policy: one function from (platform, handle, response) to `Detection` |
| `base.py` | `UsernameCollector`: handle normalisation, per-platform validation, URL construction, delegation to the interpreter |
| `registry.py` | `CollectorRegistry`: name -> collector, built from the catalog, never from a request |
| `runner.py` | `CollectorRunner`: bounded, cancellable execution of many checks for paths outside the engine |
| `__init__.py` | The public surface of the layer |

## Data flow

```
investigation (targets x selected sources)
        |
        v
app.engine.plan --> app.engine.scheduler --> app.engine.worker.SourceWorker
                                                   |
                                    request_manager.fetch(url)      <- the only HTTP path
                                    (allowlist, DNS pinning, retries,
                                     per-host interval, timeouts,
                                     concurrency ceiling, size cap)
                                                   |
                                          FetchResult (status, headers, body)
                                                   |
                              +--------------------+---------------------+
                              | collector exists for the source name      | no collector
                              | and the target is a username              |
                              v                                          v
                  CollectorRegistry.get(name)                classify_transport_status(status)
                              |                                          |
                              v                                          v
                  detection.interpret(platform,               "a request ran; it is not an
                  handle, result)                              account verdict"
                              |                                          |
                              +--------------------+---------------------+
                                                   v
                                              TaskOutcome
                              (state, verification, confidence, evidence, public_url)
                                                   |
                                                   v
                              FindingRepository.upsert(...)  ->  findings row
                                                   |
                                                   v
                                     progress snapshot + SSE events
```

## Two paths, one unchanged

- **Catalog platform.** The source name matches a platform in the registry and
  the target is a username, so the response is interpreted by the platform's own
  rules: a named record is a confirmed match, a clean absence is a confirmed
  absence, and everything else is inconclusive.
- **Any other source.** The behaviour is exactly what every earlier phase did:
  the transport status decides the state, verification stays `INCONCLUSIVE`,
  confidence stays empty, and the evidence text says that a request ran. Sources
  named `ok`, `slow`, `local` and so on are untouched, which is why the existing
  engine tests still describe the old contract.

The switch is on the source *name* plus the target *kind*, both of which come
from stored rows. Nothing in a request can select a collector.

## Why the collector does not fetch

The engine's request manager already enforces the network policy: an allowlist
of hosts, DNS pinning so a resolved address cannot change under the request,
bounded retries with backoff, a per-host interval, timeouts, a concurrency
ceiling and a response size cap. A collector with its own HTTP client would
bypass every one of those.

So `UsernameCollector.check(fetcher=...)` takes a `Fetcher` protocol with a single
`fetch` method. Inside the engine, the worker fetches and then calls
`interpret`; outside the engine, `CollectorRunner` hands the same protocol to a
check. One request path, one policy.

## Extension rule

Adding a platform is a data change plus a test:

1. Add a `Platform` entry to `platforms.py` with its endpoint, response shape,
   identifier field, handle pattern, policy URL and rate-limit note.
2. Run `scripts/capture_platform_evidence.py` and record the real responses.
3. Add the confirmed and absent fixtures for that shape to
   `tests/test_collectors.py`.
4. Register the source with `python -m scripts.register_platforms`.

No new code path, no per-platform branching outside the catalog data. The four
response shapes (`json_object`, `json_array`, `json_null_field`, `page`) cover
every platform currently approved; a platform that needs a fifth shape is a
design decision, not a quick addition.

## Concurrency

Two ceilings exist and they are not the same one:

- The engine's scheduler and the request manager's `ConcurrencyController`
  govern a real investigation, including per-host limits.
- `CollectorRunner` has its own semaphore for work outside a stored
  investigation: a test, a benchmark, an offline job. It is **not** an execution
  surface for users. The only user-facing path is the existing FastAPI
  investigation workflow, so there is exactly one network execution path and one
  set of controls (signed off 2026-12-05; a CLI was considered and ruled out).

Both are enforced with a measured test, not with a comment: the runner test
records the peak number of requests in flight and asserts it equals the ceiling.

## Where the catalog lives at runtime

`InvestigationEngine.__init__` builds one `CollectorRegistry.default()` and hands
it to every `SourceWorker`. The catalog is static code, so there is nothing to
refresh, and a source registered in the database does not become collectable
until a collector exists for its name.

Which platforms a fresh installation actually checks is decided by
`Platform.enabled_by_default`: twelve of the thirteen are on, reddit is off with
its reason recorded, and both `app/collectors/bootstrap.py` and
`scripts/register_platforms.py` skip the disabled entry unless an operator asks
for it explicitly. The registry still serves every catalog entry, so disabling is
a default rather than a removal.
