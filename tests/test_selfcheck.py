"""The catalog checks itself: fixtures, tiers, the self-check and its health figure.

The item this closes: the most-used tool in this field stores a known-existing
handle per site and never a known-absent one, so it cannot check itself, and a
platform whose page changes silently turns every absence into a wrong answer. Here
every catalog entry carries a pair of reference handles with the date they were last
confirmed, the self-check re-asks both live, and a platform that no longer classifies
as the capture said drops out of the verified tier instead of being trusted.

The live half is a script (``scripts/selfcheck.py``), not a test: a normal run must
not depend on thirteen third parties staying online. These tests pin the parts that
can be pinned offline - the fixture data, the tier rule, the verdicts, the health
figure and the endpoint - against a fetcher that answers from the recorded captures.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from httpx import AsyncClient

from app.api.schemas import CatalogHealthOut
from app.collectors.fixtures import (
    ABSENT_STATE,
    EXISTS_STATE,
    FIXTURES,
    STALE_AFTER_DAYS,
    TIER_HELD,
    TIER_UNVERIFIED,
    TIER_VERIFIED,
    age_days,
    fixture_for,
    is_stale,
    tier_for,
)
from app.collectors.platforms import PLATFORMS, platform_by_name
from app.collectors.registry import CollectorRegistry
from app.collectors.selfcheck import (
    VERDICTS,
    health_from_fixtures,
    read_report,
    run_self_check,
    verdict_map,
    write_report,
)
from app.audit import record_run_finished
from app.db.repositories.audit import AuditRepository
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.core.states import FindingState, TargetKind
from app.engine.models import FetchResult, TaskOutcome, TaskStatus
from app.engine.session_health import (
    MINIMUM_CHECKS,
    SAME_ERROR_SHARE,
    error_counts,
    repeated_error_warning,
    warning_for,
)
from tests.capture_fixtures import observed
from tests.collectors_shared import json_response, response

TODAY = date(2026, 12, 7)


# --------------------------------------------------------------- the fixture data


def test_every_catalog_platform_has_a_fixture_pair() -> None:
    """Two reference handles per platform, with a date, or the catalog is a guess."""
    for platform in PLATFORMS:
        fixture = fixture_for(platform.name)
        assert fixture is not None, platform.name
        assert fixture.exists and fixture.absent, platform.name
        assert fixture.exists != fixture.absent, platform.name
        assert fixture.confirmed_on <= TODAY, platform.name
        assert fixture.source, platform.name


def test_every_fixture_handle_is_one_the_platform_accepts() -> None:
    """A fixture the platform would reject checks nothing.

    Reddit is the one exception on record: its captured absent handle is 21
    characters and the catalog's pattern caps reddit at 20, so the handle cannot be
    asked for at all. It is held (tier 3) and never checked by a run, and the
    self-check reports the mismatch rather than sending a request the platform would
    reject - which is the behaviour this test's exception documents.
    """
    registry = CollectorRegistry.default()
    for platform in PLATFORMS:
        fixture = fixture_for(platform.name)
        assert fixture is not None
        collector = registry.require(platform.name)
        for handle in (fixture.exists, fixture.absent):
            invalid = collector.invalid_reason(handle)
            if invalid is None:
                continue
            assert platform.enabled_by_default is False, (platform.name, handle, invalid)


def test_a_fixture_ages_and_goes_stale_at_the_documented_boundary() -> None:
    """The stale window is a number, not a feeling."""
    fixture = FIXTURES[0]
    confirmed = fixture.confirmed_on

    assert age_days(fixture, confirmed) == 0
    assert not is_stale(fixture, confirmed + timedelta(days=STALE_AFTER_DAYS))
    assert is_stale(fixture, confirmed + timedelta(days=STALE_AFTER_DAYS + 1))
    assert age_days(fixture, confirmed - timedelta(days=5)) == 0, "never negative"


@pytest.mark.parametrize(
    ("enabled", "verified", "days_old", "expected"),
    [
        (False, True, 1, TIER_HELD),          # held: no run checks it by default
        (True, None, 1, TIER_UNVERIFIED),     # no self-check on record
        (True, False, 1, TIER_UNVERIFIED),    # the last self-check failed
        (True, True, STALE_AFTER_DAYS + 1, TIER_UNVERIFIED),  # a stale fixture
        (True, True, 1, TIER_VERIFIED),       # the only way into tier 1
    ],
)
def test_the_tier_rule_is_what_the_document_says(
    enabled: bool, verified: bool | None, days_old: int, expected: int
) -> None:
    """The written rule, one line per case."""
    reference = TODAY + timedelta(days=days_old)
    assert (
        tier_for(
            "github",
            enabled_by_default=enabled,
            verified=verified,
            today=reference,
        )
        == expected
    )


def test_a_platform_with_no_fixture_is_never_verified() -> None:
    """No pair means nothing vouches for the rules, whatever else is true."""
    assert tier_for("not-a-platform", verified=True, today=TODAY) == TIER_UNVERIFIED


# ------------------------------------------------------------- the self-check run


class CaptureFetcher:
    """Answer from the recorded captures, and record every URL asked for."""

    def __init__(self, registry: CollectorRegistry, *, drift: set[str] | None = None,
                 blocked: set[str] | None = None) -> None:
        self._registry = registry
        self._drift = drift or set()
        self._blocked = blocked or set()
        self.urls: list[str] = []

    def _handle(self, url: str) -> str:
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        for key in ("username", "url", "q", "user", "name"):
            if key in query:
                return unquote(query[key][0])
        return unquote([segment for segment in parts.path.split("/") if segment][-1])

    async def fetch(self, url: str, *, label: str = "") -> FetchResult:
        self.urls.append(url)
        platform = url.split("//", 1)[1].split("/", 1)[0]
        name = next(
            (candidate.name for candidate in self._registry if candidate.platform.base_url.split("//", 1)[-1] == platform),
            None,
        )
        assert name is not None, url
        handle = self._handle(url)
        fixture = fixture_for(name)
        assert fixture is not None
        if name in self._blocked:
            return response(
                status=403,
                body=b"<html>Just a moment: checking your browser</html>",
                headers={"content-type": "text/html"},
                url=url,
            )
        if handle == fixture.exists or name in self._drift:
            # A record the platform would return for a handle that exists. For a
            # drifted platform the same record is what an *absent* handle now gets,
            # which is exactly the staleness the self-check has to catch.
            return response(
                status=200,
                body=json.dumps(self._record(name, handle)).encode("utf-8"),
                headers={"content-type": "application/json"},
                url=url,
            )
        return replace(observed(name, "absent"), url=url)

    def _record(self, name: str, handle: str) -> Any:
        """A record the platform would return for a handle that exists."""
        if name == "github":
            return {"login": handle, "id": 1, "type": "User"}
        if name == "gitlab":
            return [{"username": handle, "id": 1}]
        raise AssertionError(f"no record builder for {name}")


def two_platform_registry() -> CollectorRegistry:
    """The two platforms whose records this module can build by hand."""
    return CollectorRegistry([platform_by_name("github"), platform_by_name("gitlab")])


@pytest.mark.asyncio
async def test_a_clean_self_check_is_green_and_counts_every_platform() -> None:
    """Both fixtures classify as the capture said: the platform is verified."""
    registry = two_platform_registry()
    fetcher = CaptureFetcher(registry)

    report = await run_self_check(fetcher=fetcher, registry=registry, today=TODAY)

    assert report.green
    assert report.verified_platforms == ("github", "gitlab")
    assert report.platforms_checked == ("github", "gitlab")
    health = report.health()
    assert health.total == 2
    assert health.checked == 2
    assert health.verified == 2
    assert health.failed == 0 and health.blocked == 0
    assert health.tier1 == 2
    assert f"checked 2 of {len(PLATFORMS)} platforms" in report.sentence()
    # Both fixtures plus one control request per platform.
    assert len(fetcher.urls) == 6, fetcher.urls


@pytest.mark.asyncio
async def test_a_platform_that_reads_differently_is_failed_with_its_reason() -> None:
    """Rule drift is the finding that matters: reported, and out of tier 1."""
    registry = two_platform_registry()
    fetcher = CaptureFetcher(registry, drift={"github"})

    report = await run_self_check(fetcher=fetcher, registry=registry, today=TODAY)

    assert not report.green
    assert report.failed_platforms == ("github",)
    verdict = next(item for item in report.verdicts if item.platform == "github")
    assert verdict.verdict == "failed"
    assert verdict.tier == TIER_UNVERIFIED
    failed = [check for check in verdict.checks if not check.passed]
    assert len(failed) == 1
    assert failed[0].expected == ABSENT_STATE.value
    assert failed[0].observed == FindingState.FOUND.value
    assert "no longer reads this platform" in verdict.reason
    # The sentence names the fixture handle that failed, because that is what an
    # operator has to re-capture. The generated control handle never appears in it.
    assert "zzq-trace-probe-9f3k2" in verdict.reason


@pytest.mark.asyncio
async def test_a_platform_that_gives_no_answer_is_blocked_not_failed() -> None:
    """A refusal is untested, not disproved, and it says so."""
    registry = two_platform_registry()
    fetcher = CaptureFetcher(registry, blocked={"gitlab"})

    report = await run_self_check(fetcher=fetcher, registry=registry, today=TODAY)

    assert report.blocked_platforms == ("gitlab",)
    assert report.failed_platforms == ()
    verdict = next(item for item in report.verdicts if item.platform == "gitlab")
    assert verdict.verdict == "blocked"
    assert verdict.tier == TIER_UNVERIFIED
    assert "untested, not disproved" in verdict.reason


@pytest.mark.asyncio
async def test_the_report_carries_the_response_facts_and_never_the_body() -> None:
    """An operator can see what came back without the report carrying platform text."""
    registry = two_platform_registry()
    fetcher = CaptureFetcher(registry)

    report = await run_self_check(fetcher=fetcher, registry=registry, today=TODAY)

    for verdict in report.verdicts:
        for check in verdict.checks:
            assert check.body_bytes > 0
            assert len(check.body_digest) == 16
            assert check.content_type == "application/json"
            assert check.http_status == 404 or check.passed
    written = json.dumps(report.to_dict())
    assert "documentation_url" not in written  # a captured key, never copied in


def test_a_report_round_trips_through_disk(tmp_path: Path) -> None:
    """What the endpoint reads is what the run wrote."""
    report = health_from_fixtures(today=TODAY)
    path = write_report(tmp_path / "selfcheck.json", _report_with(report))

    data = read_report(path)
    assert data is not None
    assert data["health"]["checked"] == 1
    assert data["health"]["verified"] == 1
    assert data["health"]["sentence"]
    assert verdict_map(path) == {"github": "verified"}
    assert data["platforms"][0]["rule_dated"] == "2026-12-05"


def _report_with(health):  # type: ignore[no-untyped-def]
    """A minimal report shaped like a real one, for the round-trip test."""
    from app.collectors.selfcheck import FixtureCheck, PlatformVerdict, SelfCheckReport

    return SelfCheckReport(
        checked_at="2026-12-06T05:00:00+00:00",
        verdicts=(
            PlatformVerdict(
                platform="github",
                verdict="verified",
                checks=(
                    FixtureCheck(
                        platform="github",
                        handle="torvalds",
                        expected="FOUND",
                        observed="FOUND",
                        passed=True,
                        http_status=200,
                        content_type="application/json",
                        body_bytes=120,
                        body_digest="0123456789abcdef",
                    ),
                ),
                tier=TIER_VERIFIED,
                rule_fingerprint=platform_by_name("github").rule_fingerprint,
                rule_dated="2026-12-05",
                fixture_age_days=1,
                reason="Both fixtures classified as the capture said they would.",
            ),
        ),
    )


# ------------------------------------------------------------------ the endpoint


async def test_the_health_endpoint_claims_nothing_before_a_self_check(
    client: AsyncClient, app, tmp_path: Path
) -> None:
    """With no report, it reports the fixtures' age and no verification.

    The path is pointed at a file that does not exist, so the test does not depend
    on whether this checkout happens to carry a report from an earlier live run.
    """
    object.__setattr__(app.state.settings, "selfcheck_report_path", str(tmp_path / "none.json"))
    body = (await client.get("/api/catalog/health")).json()

    assert body["source"] == "fixtures-only"
    assert body["checked"] == 0
    assert body["verified"] == 0
    assert body["tier1"] == 0
    assert body["total"] == len(PLATFORMS)
    assert body["sentence"].startswith("No self-check is on record")
    assert "checked 0 of" not in body["sentence"]
    assert len(body["platforms"]) == len(PLATFORMS)
    assert all(row["verdict"] == "unchecked" for row in body["platforms"])


async def test_the_health_endpoint_reports_the_last_check(client: AsyncClient, app, tmp_path: Path) -> None:
    """With a report, the numbers are the run's own, and each fixture's age is listed."""
    settings = app.state.settings
    path = tmp_path / "selfcheck.json"
    write_report(path, _report_with(health_from_fixtures(today=TODAY)))
    object.__setattr__(settings, "selfcheck_report_path", str(path))

    body = (await client.get("/api/catalog/health")).json()

    assert body["source"] == "selfcheck-report"
    assert body["checked"] == 1
    assert body["verified"] == 1
    assert body["checked_at"] == "2026-12-06T05:00:00+00:00"
    row = next(item for item in body["platforms"] if item["platform"] == "github")
    assert row["verdict"] == "verified"
    assert row["fixture_age_days"] == 1
    assert row["rule_fingerprint"] == platform_by_name("github").rule_fingerprint
    # Every other catalog platform is still listed, with its fixture age.
    assert len(body["platforms"]) == len(PLATFORMS)
    CatalogHealthOut(**body)


async def test_each_source_row_says_which_tier_it_is_in(
    client: AsyncClient, app, tmp_path: Path
) -> None:
    """A run can select the verified tier only if the rows say what tier they are."""
    object.__setattr__(app.state.settings, "selfcheck_report_path", str(tmp_path / "none.json"))
    body = (await client.get("/api/sources")).json()

    assert "tier_1" in body
    assert body["tier_1"] == 0, "no self-check on record, so nothing is verified yet"
    assert all(item["tier"] == TIER_UNVERIFIED for item in body["items"])


# -------------------------------------------------------------- the run warning


def _outcome(state: FindingState, error_class: str | None = None) -> TaskOutcome:
    return TaskOutcome(
        task=None,  # type: ignore[arg-type]
        status=TaskStatus.FAILED,
        state=state,
        error_class=error_class,
    )


def test_the_warning_fires_when_one_class_covers_an_unusual_share() -> None:
    """Three of four unanswered checks in one class is a run-level fact."""
    outcomes = [
        _outcome(FindingState.ERROR, "client_refused"),
        _outcome(FindingState.ERROR, "client_refused"),
        _outcome(FindingState.RATE_LIMITED, "client_refused"),
        _outcome(FindingState.ERROR, "dns_failure"),
    ]

    warning = warning_for(outcomes)

    assert warning is not None
    assert "client_refused" in warning
    assert "3 of the 4" in warning
    assert "property of this run" in warning


def test_the_warning_stays_quiet_on_a_small_or_mixed_run() -> None:
    """Two failures are a coincidence, and a spread of classes says nothing."""
    assert warning_for([_outcome(FindingState.ERROR, "dns_failure")] * (MINIMUM_CHECKS - 1)) is None
    mixed = [
        _outcome(FindingState.ERROR, "dns_failure"),
        _outcome(FindingState.ERROR, "connect_timeout"),
        _outcome(FindingState.RATE_LIMITED, "rate_limited"),
        _outcome(FindingState.ERROR, "connection_reset"),
    ]
    assert warning_for(mixed) is None, "one class in four is a quarter, under the share"
    assert SAME_ERROR_SHARE == 0.30


def test_answers_are_not_counted_as_failures() -> None:
    """A run that answered is not a run that failed, whatever the state spread."""
    outcomes = [
        TaskOutcome(task=None, status=TaskStatus.COMPLETED, state=FindingState.FOUND),  # type: ignore[arg-type]
        TaskOutcome(task=None, status=TaskStatus.COMPLETED, state=FindingState.NOT_FOUND),  # type: ignore[arg-type]
        _outcome(FindingState.ERROR, "dns_failure"),
    ]

    assert error_counts(outcomes) == {"dns_failure": 1}
    assert warning_for(outcomes) is None


@pytest.mark.asyncio
async def test_the_run_entry_carries_its_warning(db: Database) -> None:
    """The warning is in the log's sentence, not only in a field nobody reads."""
    async with db.transaction() as session:
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(kind=TargetKind.USERNAME, value="alice")]
        )
        investigation_id = investigation.id

    async with db.transaction() as session:
        entry = await record_run_finished(
            AuditRepository(session),
            investigation_id=investigation_id,
            outcome="completed",
            total_tasks=4,
            completed_tasks=1,
            failed_tasks=3,
            warning="3 of the 4 checks that gave no answer ended in the same error class.",
        )

    assert "3 of the 4" in entry.summary
    assert entry.detail["warning"].startswith("3 of the 4")


def test_the_verdict_vocabulary_is_closed() -> None:
    """A verdict outside the documented set would be an unrecorded outcome."""
    assert VERDICTS == ("verified", "failed", "blocked", "no_fixture")


async def test_the_create_page_states_the_catalog_health(client: AsyncClient, app, tmp_path: Path) -> None:
    """The page says what was verified, in the same words as the endpoint."""
    settings = app.state.settings
    path = tmp_path / "selfcheck.json"
    write_report(path, _report_with(health_from_fixtures(today=TODAY)))
    object.__setattr__(settings, "selfcheck_report_path", str(path))

    # The sentence about the catalog's health sits on the method page, next to the numbers
    # it qualifies; the landing page keeps four counts and nothing else.
    page = await client.get("/method")

    assert page.status_code == 200, page.text
    assert 'id="catalog-health"' in page.text
    # The same words as the endpoint, so the page cannot drift from the API.
    body = (await client.get("/api/catalog/health")).json()
    assert body["sentence"] in page.text


@pytest.mark.asyncio
async def test_the_sentence_states_how_much_of_the_catalog_a_run_contacts() -> None:
    """The line says how many platforms a run contacts, counted over its own set.

    The count is stored beside the other numbers rather than read from the catalog when
    the line is drawn: a report built for a subset would otherwise print the whole
    catalog's figure beside the subset's total, which is two facts from two places.
    """
    registry = two_platform_registry()
    report = await run_self_check(fetcher=CaptureFetcher(registry), registry=registry, today=TODAY)
    subset = report.health().sentence
    # The count reaches the catalog it is being read against, not the subset it was
    # written over, and the platforms it cannot speak about are named rather than
    # left as a gap between a checked count and a total.
    assert f"checked 2 of {len(PLATFORMS)} platforms" in subset
    assert "No verdict for" in subset
    assert "it covers are enabled" in subset or "it covers is enabled" in subset

    # And over the whole catalog, the line separates the one held entry from the rest.
    names = tuple(platform.name for platform in PLATFORMS)
    whole = health_from_fixtures(platforms=names, today=TODAY)
    enabled = sum(1 for platform in PLATFORMS if platform.enabled_by_default)
    assert whole.total == len(names)
    assert whole.sentence.endswith(f"{enabled} of {whole.total} are enabled.")
    assert enabled < whole.total, "the catalog keeps a disabled entry, so the two differ"
