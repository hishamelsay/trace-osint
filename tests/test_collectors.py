"""The username collector layer: catalog, detection policy, registry, runner.

Every test here answers with a canned response built from the shape the
platform is documented to return. Nothing reaches the network, so a test can
assert the exact detection a real response would produce without depending on a
third party staying online or on a handle staying unclaimed.

The tests are also the place where the honesty rules are pinned down: a rate
limit, a challenge page, a server error and a rename must never be recorded as
"this account does not exist".
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import replace
from typing import Any, Mapping, Sequence

import pytest

from app.collectors import (
    EXCLUDED_PLATFORMS,
    PLATFORMS,
    CollectorRegistry,
    CollectorRunner,
    UsernameCollector,
    platform_by_name,
)
from app.collectors.detection import (
    CONFIDENCE_ABSENT,
    CONFIDENCE_CONFIRMED,
    CONFIDENCE_INDICATOR,
)
from app.collectors.models import SUPPORTED_DETECTIONS
from tests.capture_fixtures import OBSERVED, has, observed
from tests.collectors_shared import BODY_PLATFORMS, STATUS_PLATFORMS
from app.core.states import FindingState, VerificationStatus
from app.engine.models import (
    FetchResult,
    SourceSpec,
    TargetView,
    TaskSpec,
    TaskStatus,
)
from app.engine.worker import SourceWorker

# --------------------------------------------------------------------- helpers


def response(
    status: int | None = 200,
    body: bytes = b"",
    headers: Mapping[str, str] | None = None,
    *,
    error: str | None = None,
    error_type: str | None = None,
    attempts: int = 1,
    url: str = "https://example.test/check",
    requested_url: str | None = None,
) -> FetchResult:
    """One canned HTTP outcome."""
    return FetchResult(
        url=url,
        requested_url=requested_url,
        status=status,
        body=body,
        headers=dict(headers or {}),
        attempts=attempts,
        elapsed_seconds=0.01,
        error=error,
        error_type=error_type,
    )


def json_response(
    payload: Any, status: int = 200, headers: Mapping[str, str] | None = None
) -> FetchResult:
    """A canned JSON response."""
    return response(status=status, body=json.dumps(payload).encode("utf-8"), headers=headers)


def confirmed(platform: Any, handle: str = "alice") -> FetchResult:
    """The canned answer that means "this account exists", in the platform's own shape.

    A platform that reads a body answers with its own record. A status-only platform
    answers with a success status on the profile address it was asked for, which is the
    whole of what it reads.
    """
    if platform.detection in ("html_status", "html_present_only"):
        url = platform.api_template.replace("{value}", handle)
        return response(
            status=200, body=b"<html>a profile page</html>", url=url, requested_url=url
        )
    if platform.detection == "html_marker":
        url = platform.api_template.replace("{value}", handle)
        body = f'<div class="{platform.present_marker}">{handle}</div>'.encode("utf-8")
        return response(status=200, body=body, url=url, requested_url=url)
    if platform.detection == "json_status_word":
        return json_response({platform.status_path[-1]: platform.present_status_values[0]})
    return json_response(CONFIRMED_RECORDS[platform.name])


#: The account record each platform returns for a handle that exists, in that
#: platform's own shape. These are the fixtures the detection policy is tested
#: against; the field names come from the platform catalog.
CONFIRMED_RECORDS: dict[str, Any] = {
    "github": {"login": "alice", "id": 1, "type": "User"},
    "codeberg": {"login": "alice", "id": 2, "full_name": ""},
    "gitlab": [{"username": "alice", "id": 3, "name": "Alice"}],
    "reddit": {"kind": "t2", "data": {"name": "alice", "id": "abc"}},
    "hackernews": {"id": "alice", "karma": 12, "created": 1200000000},
    "keybase": {
        "status": {"code": 0, "name": "OK"},
        "them": [{"id": "abc", "basics": {"username": "alice"}}],
    },
    "devto": {"type_of": "user", "id": 1, "username": "alice", "name": "Alice"},
    "dockerhub": {"id": "abc", "uuid": "abc", "username": "alice", "full_name": "Alice"},
    "mastodon": {"id": "1", "username": "alice", "acct": "alice", "display_name": "Alice"},
    "chesscom": {"player_id": 15448422, "username": "alice", "name": "Alice"},
    "lichess": {"id": "alice", "username": "alice", "perfs": {}},
    "mixcloud": {"key": "/alice/", "username": "alice", "name": "Alice"},
    "gitea": {"id": 3, "login": "alice", "full_name": "Alice"},
    "huggingface": {"_id": "abc", "user": "alice", "type": "user"},
}

#: The body each platform returns for a handle that does not exist, where the
#: platform answers 200 rather than 404.
ABSENT_BODIES: dict[str, Any] = {
    "gitlab": [],
    "hackernews": None,
    "keybase": {"status": {"code": 205, "name": "USER_NOT_FOUND"}, "them": None},
}


class FakeFetcher:
    """A fetcher that answers from a canned map and records what it was asked."""

    def __init__(self, answers: Mapping[str, FetchResult] | None = None) -> None:
        self._answers = dict(answers or {})
        self.calls: list[tuple[str, str]] = []

    async def fetch(self, url: str, *, label: str = "") -> FetchResult:
        self.calls.append((url, label))
        if url not in self._answers:
            raise AssertionError(f"unexpected fetch: {url}")
        return self._answers[url]


def collector(name: str) -> UsernameCollector:
    """The collector for a catalog platform."""
    return CollectorRegistry.default().require(name)


def task_for(name: str, value: str = "alice", kind: str = "username") -> TaskSpec:
    """A task spec for one source, enough for the worker's classification."""
    platform = platform_by_name(name)
    source = SourceSpec(
        name=name,
        host=platform.base_url.split("//", 1)[-1] if platform else "127.0.0.1",
        url_template=platform.api_template if platform else "https://127.0.0.1/{value}",
        category=platform.category if platform else "test",
        base_url=platform.base_url if platform else None,
    )
    return TaskSpec(
        index=0,
        target=TargetView(id=1, kind=kind, value=value),
        source=source,
    )


def worker(registry: CollectorRegistry | None = None) -> SourceWorker:
    """A worker with the collectors wired in.

    ``_classify`` never touches the database or the request manager, so the two
    collaborators are left unset here; the tests call classification directly.
    """
    return SourceWorker(
        request_manager=None,  # type: ignore[arg-type]
        database=None,  # type: ignore[arg-type]
        collectors=registry,
    )


# --------------------------------------------------------------------- catalog


def test_catalog_is_reviewable_data() -> None:
    """Every catalog entry carries what a reviewer needs to check it."""
    assert len(PLATFORMS) == 19
    names = [platform.name for platform in PLATFORMS]
    assert len(set(names)) == len(names), "platform names must be unique"
    for platform in PLATFORMS:
        assert platform.api_template.startswith("https://")
        assert "{value}" in platform.api_template
        assert platform.profile_template.startswith("https://")
        assert "{value}" in platform.profile_template
        assert platform.policy_url.startswith("https://")
        assert platform.policy_note and platform.rate_limit_note and platform.notes
        assert platform.detection in SUPPORTED_DETECTIONS
        if platform.detection == "html_status":
            # The one thing a status-only entry may not lack: the capture that shows the
            # status telling an existing account from a missing one, where anyone can
            # read it. Without it the platform could not have been built at all.
            assert platform.status_discriminator_capture, platform.name
        assert platform.requires_auth is False
        assert re.compile(platform.handle_pattern)
        if not platform.enabled_by_default:
            assert platform.disabled_reason, f"{platform.name} needs a reason for being disabled"
    # The signed-off default set: every verified platform on, and one deliberately off -
    # reddit because its endpoint is not operational. Hugging Face was the second name
    # here until the deployed host ran its declared absent shape and reported verified.
    # Adding a name to this list is a decision, not a side effect: it is the list of
    # platforms a run will not contact.
    disabled = [platform.name for platform in PLATFORMS if not platform.enabled_by_default]
    assert disabled == ["reddit", "linkedin"]
    reddit = platform_by_name("reddit")
    assert reddit is not None
    assert "403" in reddit.disabled_reason
    assert "not operational" in reddit.disabled_reason


def test_excluded_platforms_are_named_with_a_reason() -> None:
    """The rejected platforms stay documented, and none of them is collectable."""
    assert len(EXCLUDED_PLATFORMS) == 18
    registry = CollectorRegistry.default()
    for name, reason in EXCLUDED_PLATFORMS:
        assert reason.strip(), f"{name} needs a recorded reason"
        assert registry.get(name) is None
    excluded = {name for name, _ in EXCLUDED_PLATFORMS}
    assert excluded.isdisjoint({platform.name for platform in PLATFORMS})


def test_platform_lookup_is_case_insensitive() -> None:
    assert platform_by_name("GitHub") is not None
    assert platform_by_name("  reddit ") is not None
    assert platform_by_name("myspace") is None


# -------------------------------------------------------------------- registry


def test_registry_serves_every_catalog_platform() -> None:
    registry = CollectorRegistry.default()
    assert registry.names() == (
        "chesscom",
        "codeberg",
        "devto",
        "dockerhub",
        "gitea",
        "github",
        "gitlab",
        "hackernews",
        "huggingface",
        "keybase",
        "lichess",
        "linkedin",
        "mastodon",
        "mixcloud",
        "reddit",
        "telegram",
        "tiktok",
        "x",
        "youtube",
    )
    assert len(registry) == 19
    assert "github" in registry
    assert "GitLab" in registry
    assert "myspace" not in registry
    assert registry.get("github").name == "github"  # type: ignore[union-attr]
    # Disabling a platform is a default, not a removal: an explicit decision to
    # check it still has a collector behind it.
    assert registry.get("reddit") is not None
    assert registry.get("myspace") is None
    with pytest.raises(KeyError):
        registry.require("myspace")


def test_registry_does_not_discover_platforms_at_runtime() -> None:
    """An unknown name is unknown, whatever the request asks for."""
    assert CollectorRegistry.default().get("example.com") is None
    assert len(list(CollectorRegistry.default())) == 19


# ------------------------------------------------------------- handle handling


@pytest.mark.parametrize("platform", PLATFORMS, ids=lambda platform: platform.name)
def test_handle_normalisation_and_validation(platform: Any) -> None:
    instance = UsernameCollector(platform)
    assert instance.normalise("  @alice ") == "alice"
    assert instance.invalid_reason("alice") is None
    for bad in ("", "   ", "bad handle", "alice!", "a" * 300):
        assert instance.invalid_reason(bad) is not None


def test_platform_specific_handle_rules() -> None:
    """Each platform's own pattern decides, not a shared lowest common shape."""
    assert collector("reddit").invalid_reason("ab") is not None  # 3 char minimum
    assert collector("hackernews").invalid_reason("a") is not None  # 2 char minimum
    assert collector("hackernews").invalid_reason("alice") is None
    assert collector("keybase").invalid_reason("alice.doe") is not None  # no dots
    assert collector("github").invalid_reason("alice-doe") is None
    assert collector("github").invalid_reason("-alice") is not None  # cannot start with a dash


@pytest.mark.parametrize("platform", PLATFORMS, ids=lambda platform: platform.name)
def test_urls_are_built_from_the_catalog(platform: Any) -> None:
    instance = UsernameCollector(platform)
    assert instance.url_for("alice") == platform.api_template.replace("{value}", "alice")
    assert instance.profile_url("alice") == platform.profile_template.replace("{value}", "alice")


def test_handle_cannot_alter_the_request_path() -> None:
    """A handle is quoted, so it can never inject a query or a path segment."""
    url = collector("github").url_for("alice/../../etc")
    assert url == "https://github.com/alice%2F..%2F..%2Fetc"


async def test_invalid_handle_never_reaches_the_network() -> None:
    fetcher = FakeFetcher()
    detection = await collector("github").check("bad handle", fetcher=fetcher)
    assert detection.state is FindingState.UNKNOWN
    assert detection.verification is VerificationStatus.INCONCLUSIVE
    assert detection.confidence is None
    assert "Nothing was sent" in detection.evidence
    assert fetcher.calls == []


async def test_check_fetches_the_catalog_url_for_a_valid_handle() -> None:
    url = collector("github").url_for("alice")
    fetcher = FakeFetcher({url: confirmed(collector("github").platform)})
    detection = await collector("github").check("@alice", fetcher=fetcher)
    assert fetcher.calls == [(url, "github")]
    assert detection.state is FindingState.FOUND


# ------------------------------------------------------------ confirmed match


@pytest.mark.parametrize("platform", BODY_PLATFORMS, ids=lambda platform: platform.name)
def test_confirmed_match_uses_the_platforms_own_record(platform: Any) -> None:
    detection = UsernameCollector(platform).interpret(
        "alice", json_response(CONFIRMED_RECORDS[platform.name])
    )
    assert detection.state is FindingState.FOUND
    assert detection.verification is VerificationStatus.VERIFIED
    assert detection.confidence == CONFIDENCE_CONFIRMED
    assert detection.http_status == 200
    assert detection.public_url == platform.profile_template.replace("{value}", "alice")
    assert "alice" in detection.evidence
    assert "not evidence that it belongs to any particular person" in detection.evidence


def test_match_is_case_insensitive_on_the_identifier() -> None:
    """Platforms differ on case, so a case-only difference is still the account."""
    detection = collector("codeberg").interpret(
        "alice", json_response({"login": "Alice"})
    )
    assert detection.state is FindingState.FOUND


# -------------------------------------------------------------------- absence


@pytest.mark.parametrize("platform", BODY_PLATFORMS, ids=lambda platform: platform.name)
def test_a_bare_404_is_never_a_verified_absence(platform: Any) -> None:
    """A 404 with no body is a proxy or a block, not the platform saying "no account".

    Phase 3.2.1: the status alone used to be enough, which turned a WAF page into
    a verified negative finding. It is now UNKNOWN for every platform that reads a
    body. The one exception is a platform whose own definition records a capture
    showing its status discriminating, which is stated on its own below.
    """
    detection = UsernameCollector(platform).interpret("alice", response(status=404))
    assert detection.state is FindingState.UNKNOWN
    assert detection.verification is VerificationStatus.INCONCLUSIVE
    assert detection.confidence is None
    # Either the shape is not the recorded one, or the platform declares no status
    # absence at all (a page that answers 200 either way, a confirm-only platform).
    assert detection.detail["error_class"] in {
        "absent_shape_unverified",
        "unexpected_status",
    }


@pytest.mark.parametrize("platform", PLATFORMS, ids=lambda platform: platform.name)
def test_a_404_in_the_platforms_own_shape_is_a_verified_absence(platform: Any) -> None:
    """The recorded absent-account response is still a verified negative finding.

    Every platform that documents a 404 absence has that exact response in the
    capture, and this test drives the interpreter with it. A platform whose
    absence is not a 404 (gitlab, hackernews, keybase) keeps its own test.
    """
    if not platform.absent_content_types:
        pytest.skip(f"{platform.name} documents no 404 absence shape")
    if not has(platform.name, "absent"):
        pytest.skip(f"{platform.name} has no recorded absent probe")
    if OBSERVED[(platform.name, "absent")]["status"] != 404:
        pytest.skip(
            f"{platform.name} did not answer 404 for an absent handle in the capture "
            "(that is why it is not enabled)"
        )
    detection = UsernameCollector(platform).interpret(
        "alice", observed(platform.name, "absent")
    )
    assert detection.state is FindingState.NOT_FOUND
    if platform.absent_shape_shared_with_route:
        # Phase 3.2.4: the route 404 on the same host carries the same body, so the
        # answer is an indicator rather than a verified absence.
        assert detection.verification is VerificationStatus.INDICATOR
        assert detection.confidence == CONFIDENCE_INDICATOR
        assert "route that does not exist" in detection.evidence
        return
    assert detection.verification is VerificationStatus.VERIFIED
    assert detection.confidence == CONFIDENCE_ABSENT
    assert "at the time of the check" in detection.evidence


@pytest.mark.parametrize("name", sorted(ABSENT_BODIES))
def test_200_absence_bodies_are_verified_absences(name: str) -> None:
    """An empty list or a null record is the platform saying "no such account"."""
    detection = collector(name).interpret("alice", json_response(ABSENT_BODIES[name]))
    assert detection.state is FindingState.NOT_FOUND
    assert detection.verification is VerificationStatus.VERIFIED
    assert detection.confidence == CONFIDENCE_ABSENT


@pytest.mark.parametrize("platform", STATUS_PLATFORMS, ids=lambda platform: platform.name)
def test_a_bare_404_is_an_absence_where_the_capture_says_it_discriminates(platform: Any) -> None:
    """The other half of the rule, stated where a reader will find it.

    A bare status is not a negative signal because a proxy answers it too. It is one
    where the platform's own definition records the capture showing that status
    telling an existing account from a missing one, and the finding quotes that
    capture. A platform without it cannot be built with this shape at all.
    """
    absent_status = platform.absent_http_statuses[0]
    detection = UsernameCollector(platform).interpret("alice", response(status=absent_status))
    assert detection.state is FindingState.NOT_FOUND
    assert detection.verification is VerificationStatus.VERIFIED
    assert detection.confidence == CONFIDENCE_ABSENT
    assert detection.detail["absence"] == "status_discriminator"
    assert platform.status_discriminator_capture in detection.evidence


@pytest.mark.parametrize("platform", STATUS_PLATFORMS, ids=lambda platform: platform.name)
def test_a_success_status_on_the_profile_address_is_a_hit(platform: Any) -> None:
    """The hit is the status, and its sentence does not claim a record it never read."""
    detection = UsernameCollector(platform).interpret("alice", confirmed(platform))
    assert detection.state is FindingState.FOUND
    assert detection.verification is VerificationStatus.VERIFIED
    assert detection.confidence == CONFIDENCE_CONFIRMED
    assert detection.http_status == 200
    assert detection.public_url == platform.profile_template.replace("{value}", "alice")
    assert "alice" in detection.evidence
    assert "not evidence that it belongs to any particular person" in detection.evidence
    assert platform.status_discriminator_capture in detection.evidence
    # Nothing was read from a body, so the sentence may not describe a record.
    assert "returned its own account record" not in detection.evidence
    assert "field matches the handle" not in detection.evidence


# ------------------------------------------------------- everything else: unknown


def test_renamed_account_is_not_a_match() -> None:
    """A record naming a different handle is a rename, never a hit."""
    detection = collector("codeberg").interpret(
        "alice", json_response({"login": "alice-renamed", "id": 9})
    )
    assert detection.state is FindingState.UNKNOWN
    assert detection.verification is VerificationStatus.INCONCLUSIVE
    assert detection.confidence is None
    assert detection.detail["error_class"] == "unexpected_identifier"
    assert detection.detail["identifier_matched"] is False
    assert detection.detail["identifier_shape"] == "handle"
    # Nothing the platform returned is stored or repeated.
    assert "alice-renamed" not in detection.evidence
    assert "alice-renamed" not in json.dumps(detection.detail)


def test_non_json_200_is_inconclusive() -> None:
    detection = collector("codeberg").interpret(
        "alice", response(body=b"<html><body>challenge</body></html>")
    )
    assert detection.state is FindingState.UNKNOWN
    assert "not JSON" in detection.evidence


def test_empty_body_is_inconclusive() -> None:
    detection = collector("hackernews").interpret("alice", response(body=b""))
    assert detection.state is FindingState.UNKNOWN


def test_unexpected_shape_is_inconclusive() -> None:
    """A shape the platform does not document is never read as an answer."""
    array_where_object = collector("codeberg").interpret("alice", json_response([{"login": "alice"}]))
    object_where_array = collector("gitlab").interpret("alice", json_response({"username": "alice"}))
    for detection in (array_where_object, object_where_array):
        assert detection.state is FindingState.UNKNOWN
        assert "was expected" in detection.evidence


def test_record_without_the_identifier_field_is_inconclusive() -> None:
    detection = collector("codeberg").interpret("alice", json_response({"id": 1, "name": "Alice"}))
    assert detection.state is FindingState.UNKNOWN
    assert "'login' field" in detection.evidence


def test_redirect_status_is_not_a_signal() -> None:
    detection = collector("reddit").interpret("alice", response(status=302))
    assert detection.state is FindingState.UNKNOWN
    assert "does not treat as an existence signal" in detection.evidence


# ---------------------------------------------------------------- rate limits


def test_429_is_rate_limited() -> None:
    detection = collector("github").interpret("alice", response(status=429))
    assert detection.state is FindingState.RATE_LIMITED
    assert detection.verification is VerificationStatus.INCONCLUSIVE
    assert "not about the account" in detection.evidence


@pytest.mark.parametrize(
    "headers",
    [{"x-ratelimit-remaining": "0"}, {"retry-after": "60"}, {"Retry-After": "60"}],
    ids=["remaining-zero", "retry-after", "retry-after-capitalised"],
)
def test_403_with_rate_limit_headers_is_rate_limited(headers: Mapping[str, str]) -> None:
    """GitHub answers 403, not 429, when the hourly allowance is gone."""
    detection = collector("github").interpret("alice", response(status=403, headers=headers))
    assert detection.state is FindingState.RATE_LIMITED


def test_403_without_rate_limit_headers_is_an_error() -> None:
    detection = collector("reddit").interpret("alice", response(status=403))
    assert detection.state is FindingState.ERROR
    assert detection.verification is VerificationStatus.INCONCLUSIVE
    assert "did not answer whether the account exists" in detection.evidence


@pytest.mark.parametrize("status", [401, 500, 502, 503])
def test_refusals_and_server_failures_are_errors(status: int) -> None:
    detection = collector("github").interpret("alice", response(status=status))
    assert detection.state is FindingState.ERROR
    assert detection.verification is VerificationStatus.INCONCLUSIVE


# ------------------------------------------------------------------ transport


def test_transport_failure_is_an_error_not_an_absence() -> None:
    detection = collector("github").interpret(
        "alice",
        response(status=None, error="connection reset", error_type="transport", attempts=3),
    )
    assert detection.state is FindingState.ERROR
    assert "3 attempt(s)" in detection.evidence
    assert "not a statement about whether the account exists" in detection.evidence


def test_exhausted_retries_on_a_rate_limit_status_are_rate_limited() -> None:
    detection = collector("github").interpret(
        "alice", response(status=None, error="429 after retries", error_type="status", attempts=2)
    )
    assert detection.state is FindingState.RATE_LIMITED


# --------------------------------------------------------------------- runner


async def test_runner_checks_every_catalog_platform() -> None:
    answers = {
        collector(platform.name).url_for("alice"): confirmed(platform)
        for platform in PLATFORMS
    }
    runner = CollectorRunner(fetcher=FakeFetcher(answers))
    results = await runner.check_all("alice")
    assert set(results) == {platform.name for platform in PLATFORMS}
    assert all(detection.state is FindingState.FOUND for detection in results.values())


async def test_runner_reports_an_unregistered_platform_without_requesting() -> None:
    fetcher = FakeFetcher()
    detection = await CollectorRunner(fetcher=fetcher).check("myspace", "alice")
    assert detection.state is FindingState.UNKNOWN
    assert "No collector is registered" in detection.evidence
    assert fetcher.calls == []


async def test_runner_isolates_a_platform_that_raises() -> None:
    class Exploding(FakeFetcher):
        async def fetch(self, url: str, *, label: str = "") -> FetchResult:
            if label == "reddit":
                raise RuntimeError("boom")
            return await super().fetch(url, label=label)

    answers = {
        collector(name).url_for("alice"): confirmed(collector(name).platform)
        for name in ("github", "gitlab")
    }
    runner = CollectorRunner(fetcher=Exploding(answers))
    results = await runner.check_all("alice", ["github", "reddit", "gitlab"])
    assert results["github"].state is FindingState.FOUND
    assert results["gitlab"].state is FindingState.FOUND
    assert results["reddit"].state is FindingState.ERROR
    assert "RuntimeError" in results["reddit"].evidence


async def test_runner_respects_its_concurrency_ceiling() -> None:
    """No more than the configured number of checks are ever in flight."""
    in_flight = 0
    peak = 0

    class Slow(FakeFetcher):
        async def fetch(self, url: str, *, label: str = "") -> FetchResult:
            nonlocal in_flight, peak
            in_flight += 1
            peak = max(peak, in_flight)
            try:
                await asyncio.sleep(0.01)
                return confirmed(collector(label).platform)
            finally:
                in_flight -= 1

    runner = CollectorRunner(fetcher=Slow(), max_concurrency=2)
    await runner.check_all("alice")
    assert peak == 2


async def test_runner_rejects_a_useless_ceiling() -> None:
    with pytest.raises(ValueError):
        CollectorRunner(fetcher=FakeFetcher(), max_concurrency=0)


async def test_runner_propagates_cancellation() -> None:
    started = asyncio.Event()

    class Hanging(FakeFetcher):
        async def fetch(self, url: str, *, label: str = "") -> FetchResult:
            started.set()
            await asyncio.sleep(30)
            raise AssertionError("unreachable")

    runner = CollectorRunner(fetcher=Hanging())
    task = asyncio.create_task(runner.check("github", "alice"))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


# ------------------------------------------------------- engine normalisation


def test_worker_records_the_collectors_verdict_for_a_catalog_source() -> None:
    """A catalog source produces a real finding, not just "a request ran"."""
    outcome = worker(CollectorRegistry.default())._classify(
        task_for("github"), confirmed(collector("github").platform), 0.2
    )
    assert outcome.status is TaskStatus.COMPLETED
    assert outcome.state is FindingState.FOUND
    assert outcome.verification is VerificationStatus.VERIFIED
    assert outcome.confidence == CONFIDENCE_CONFIRMED
    assert outcome.evidence and "github" in outcome.evidence
    assert outcome.public_url == "https://github.com/alice"
    assert outcome.http_status == 200


def test_worker_records_a_verified_absence_for_a_catalog_source() -> None:
    """A platform whose route 404 differs keeps a verified absence through the worker.

    GitHub and mixcloud are excluded here on purpose: Phase 3.2.4's capture shows
    the same host answers their route 404 with the same body, so their absence is
    an indicator (see ``test_a_shared_absence_shape_is_an_indicator_through_the_worker``).
    """
    outcome = worker(CollectorRegistry.default())._classify(
        task_for("lichess"), observed("lichess", "absent"), 0.1
    )
    assert outcome.status is TaskStatus.COMPLETED
    assert outcome.state is FindingState.NOT_FOUND
    assert outcome.verification is VerificationStatus.VERIFIED


def test_a_shared_absence_shape_is_an_indicator_through_the_worker() -> None:
    """The weaker claim survives the trip out of the collector.

    GitHub used to be this case: its REST route 404 carried the same body as its
    absent-account 404. It is status-only now, and no catalog entry declares a shared
    shape, so the flag is exercised on a platform built from codeberg's captured 404
    with the flag set. The claim the collector must not upgrade is the same one.
    """
    shared = replace(
        platform_by_name("codeberg"),
        name="shared_absence",
        absent_shape_shared_with_route=True,
    )
    outcome = worker(CollectorRegistry([shared]))._classify(
        task_for("shared_absence"), observed("codeberg", "absent"), 0.1
    )
    assert outcome.status is TaskStatus.COMPLETED
    assert outcome.state is FindingState.NOT_FOUND
    assert outcome.verification is VerificationStatus.INDICATOR
    assert outcome.confidence == CONFIDENCE_INDICATOR


def test_worker_marks_a_rate_limited_catalog_check_as_failed() -> None:
    """A blocked check is not progress: it must not count as a success."""
    outcome = worker(CollectorRegistry.default())._classify(
        task_for("github"), response(status=429), 0.1
    )
    assert outcome.status is TaskStatus.FAILED
    assert outcome.state is FindingState.RATE_LIMITED
    assert outcome.succeeded is False


def test_worker_uses_the_normalised_handle() -> None:
    outcome = worker(CollectorRegistry.default())._classify(
        task_for("github", value="@alice"), confirmed(collector("github").platform), 0.1
    )
    assert outcome.state is FindingState.FOUND


def test_non_catalog_sources_keep_the_transport_only_path() -> None:
    """Sources the catalog does not know behave exactly as they did before."""
    outcome = worker(CollectorRegistry.default())._classify(
        task_for("local"), json_response({"anything": True}), 0.1
    )
    assert outcome.status is TaskStatus.COMPLETED
    assert outcome.verification is None
    assert outcome.confidence is None
    assert outcome.evidence is None
    assert outcome.public_url is None


def test_a_catalog_source_only_uses_the_collector_for_usernames() -> None:
    """A different target kind on the same source keeps the old behaviour."""
    outcome = worker(CollectorRegistry.default())._classify(
        task_for("github", kind="email", value="alice@example.com"),
        confirmed(collector("github").platform),
        0.1,
    )
    assert outcome.verification is None


def test_worker_without_a_registry_is_unchanged() -> None:
    outcome = worker(None)._classify(
        task_for("github"), confirmed(collector("github").platform), 0.1
    )
    assert outcome.verification is None
    assert outcome.confidence is None
