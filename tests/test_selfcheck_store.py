"""The self-check result where a deployed service can actually read it.

A file on the local filesystem is not a place a host with no shell and no
persistent disk can keep a fact. These tests pin the replacement: a stored row is
what the health endpoint and the page read, a written file is still read when there
is no row, and a failed refresh keeps the previous result rather than dropping to
"checked 0 of 13".
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.collectors.selfcheck import (
    FixtureCheck,
    PlatformVerdict,
    SelfCheckReport,
    write_report,
)
from app.collectors.selfcheck_service import (
    age_hours,
    is_stale,
    refresh_if_stale,
    resolve_stored_report,
    start_background_refresh,
)
from app.db.repositories.selfcheck import SelfCheckRepository


def _verdict(name: str, *, verdict: str = "verified", tier: int = 1) -> PlatformVerdict:
    check = FixtureCheck(
        platform=name,
        handle="fixture",
        expected="FOUND",
        observed="FOUND",
        passed=verdict == "verified",
    )
    return PlatformVerdict(
        platform=name,
        verdict=verdict,
        tier=tier,
        rule_fingerprint="0123456789abcdef",
        rule_dated="2026-12-05",
        fixture_age_days=1,
        reason="" if verdict == "verified" else "the platform refused the check",
        checks=(check,),
    )


def _report(checked_at: str, *, verified: int = 12) -> SelfCheckReport:
    """A report shaped like a real run: `verified` platforms verify, one is blocked."""
    names = [f"p{index}" for index in range(13)]
    verdicts = tuple(
        _verdict(name, verdict="verified" if index < verified else "blocked")
        for index, name in enumerate(names)
    )
    return SelfCheckReport(checked_at=checked_at, verdicts=verdicts, platforms_checked=tuple(names))


async def test_a_stored_result_is_what_the_endpoint_reads(app, client) -> None:  # type: ignore[no-untyped-def]
    """The row is the deployed service's own record, and it wins over a file."""
    stamp = datetime.now(timezone.utc).isoformat()
    async with app.state.db.transaction() as session:
        await SelfCheckRepository(session).store(_report(stamp), tier=1)

    response = await client.get("/api/catalog/health")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "selfcheck-store"
    assert body["checked"] == 13
    assert "checked 13 of 13 platforms" in body["sentence"]


async def test_the_newest_row_is_the_one_reported(app, client) -> None:  # type: ignore[no-untyped-def]
    """A failed later run must not resurrect an older, better-looking result."""
    older = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    newer = datetime.now(timezone.utc).isoformat()
    async with app.state.db.transaction() as session:
        repository = SelfCheckRepository(session)
        await repository.store(_report(older, verified=13), tier=1)
        await repository.store(_report(newer, verified=11), tier=1)

    body = (await client.get("/api/catalog/health")).json()

    assert body["verified"] == 11
    assert body["checked_at"] == newer


async def test_a_written_report_is_still_read_when_there_is_no_row(app, settings, client) -> None:  # type: ignore[no-untyped-def]
    """A checkout or a manual run leaves a file; nothing that works today stops working."""
    path = Path(settings.database_url.split("///")[-1]).parent / "selfcheck.json"
    write_report(path, _report(datetime.now(timezone.utc).isoformat()))
    object.__setattr__(settings, "selfcheck_report_path", str(path))

    body = (await client.get("/api/catalog/health")).json()

    assert body["source"] == "selfcheck-report"
    assert body["checked"] == 13


async def test_with_neither_the_page_says_nothing_was_checked(app, settings, client) -> None:  # type: ignore[no-untyped-def]
    """No row and no file must read as "never checked", not as a working zero."""
    object.__setattr__(settings, "selfcheck_report_path", "/nonexistent/selfcheck.json")

    body = (await client.get("/api/catalog/health")).json()

    assert body["source"] == "fixtures-only"
    assert body["sentence"].startswith("checked 0 of")


async def test_a_stale_row_is_replaced_and_a_fresh_one_is_left_alone(app, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Startup runs the check only when the stored result is old enough."""
    calls: list[int] = []

    async def fake_run(database, settings, *, tier=None):  # type: ignore[no-untyped-def]
        calls.append(tier)
        return _report(datetime.now(timezone.utc).isoformat())

    monkeypatch.setattr("app.collectors.selfcheck_service.run_and_store", fake_run)

    fresh = datetime.now(timezone.utc).isoformat()
    async with app.state.db.transaction() as session:
        await SelfCheckRepository(session).store(_report(fresh), tier=1)
    assert await refresh_if_stale(app.state.db, app.state.settings) is None
    assert calls == []

    # Only the old result, so the newest row is the stale one.
    from sqlalchemy import delete

    from app.db.models import SelfCheckResult

    old = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    async with app.state.db.transaction() as session:
        await session.execute(delete(SelfCheckResult))
        await SelfCheckRepository(session).store(_report(old), tier=1)
    assert await refresh_if_stale(app.state.db, app.state.settings) is not None
    # The refresh checks every platform with a fixture, so the sentence a page prints
    # covers the whole catalog including the platform that is held.
    assert calls == [None]


async def test_a_failed_refresh_keeps_the_previous_result(app, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A stale-but-real number is honest; a zero is a lie about a working tool."""
    # Only the old result, so the newest row is the stale one.
    from sqlalchemy import delete

    from app.db.models import SelfCheckResult

    old = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    async with app.state.db.transaction() as session:
        await session.execute(delete(SelfCheckResult))
        await SelfCheckRepository(session).store(_report(old), tier=1)

    async def broken(database, settings, *, tier=None):  # type: ignore[no-untyped-def]
        raise RuntimeError("the network is gone")

    monkeypatch.setattr("app.collectors.selfcheck_service.run_and_store", broken)

    assert await refresh_if_stale(app.state.db, app.state.settings) is None

    async with app.state.db.transaction() as session:
        latest = await SelfCheckRepository(session).latest()
    assert latest is not None and latest.checked_at == old


async def test_the_trigger_does_not_exist_without_a_configured_token(app, client) -> None:  # type: ignore[no-untyped-def]
    """An unset token must never mean "anyone may run it", and the route stays hidden."""
    response = await client.post("/api/catalog/selfcheck")

    assert response.status_code == 404


async def test_the_trigger_is_a_404_for_the_wrong_token(app, settings, client) -> None:  # type: ignore[no-untyped-def]
    """A wrong token gets the same answer as no token: the route does not advertise itself."""
    object.__setattr__(settings, "selfcheck_trigger_token", "s3cret")

    response = await client.post("/api/catalog/selfcheck", headers={"x-selfcheck-token": "guess"})

    assert response.status_code == 404


async def test_the_trigger_runs_and_stores_with_the_token(app, settings, client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """An operator with the token forces one run without shell access."""
    object.__setattr__(settings, "selfcheck_trigger_token", "s3cret")

    async def fake_run(database, settings, *, tier=None):  # type: ignore[no-untyped-def]
        report = _report(datetime.now(timezone.utc).isoformat())
        async with database.transaction() as session:
            await SelfCheckRepository(session).store(report, tier=tier)
        return report

    monkeypatch.setattr("app.api.routers.catalog.run_and_store", fake_run)

    response = await client.post("/api/catalog/selfcheck", headers={"x-selfcheck-token": "s3cret"})

    assert response.status_code == 200, response.text
    assert response.json()["health"]["checked"] == 13
    async with app.state.db.transaction() as session:
        assert await SelfCheckRepository(session).latest() is not None


def test_the_trigger_is_not_in_the_openapi_document() -> None:
    """The route is left out of the schema, so an unauthenticated caller cannot find it."""
    from app.main import create_app
    from app.core.config import Settings

    app = create_app(Settings(_env_file=None, environment="test", log_level="WARNING"))
    paths = app.openapi()["paths"]

    assert "/api/catalog/selfcheck" not in paths
    assert "/api/catalog/health" in paths


def test_age_and_staleness_are_read_from_the_recorded_time() -> None:
    """The age is what lets the page say "verified 2 days ago" instead of a zero."""
    now = datetime(2026, 12, 6, tzinfo=timezone.utc)
    two_days = (now - timedelta(days=2)).isoformat()

    assert round(age_hours(two_days, now=now) or 0) == 48
    assert is_stale(two_days, max_age_hours=24, now=now)
    assert not is_stale(two_days, max_age_hours=72, now=now)
    assert is_stale(None, max_age_hours=24, now=now)


async def test_startup_does_not_run_the_check_in_a_test_environment(app) -> None:  # type: ignore[no-untyped-def]
    """Tests never reach the network, and the guard is explicit rather than implied."""
    assert start_background_refresh(app.state.db, app.state.settings) is None


def test_a_report_written_before_the_count_still_states_it() -> None:
    """The enabled count is counted over the platforms the report itself names.

    A stored row from before the number was recorded still carries its platform list, so
    the line can say how many of them a run contacts without counting over the whole
    catalog (a different set) or printing nothing (a worse line than the old one).
    """
    from app.collectors.selfcheck import health_from_payload

    payload = {
        "platforms_checked": ["github", "gitlab", "reddit"],
        "health": {
            "total": 3,
            "checked": 3,
            "verified": 3,
            "failed": 0,
            "blocked": 0,
            "no_fixture": 0,
            "tier1": 3,
            "oldest_fixture_days": 1,
            "newest_fixture_days": 1,
            "checked_at": "2026-12-06T04:00:00+00:00",
        },
    }
    health = health_from_payload(payload)
    assert health is not None
    # reddit is in the catalog held, so two of these three are contacted.
    assert health.enabled == 2
    assert health.sentence.endswith("2 of 3 are enabled.")


def test_a_report_with_neither_the_count_nor_the_names_says_nothing() -> None:
    """No number is better than a number nobody measured."""
    from app.collectors.selfcheck import health_from_payload

    payload = {
        "health": {
            "total": 3,
            "checked": 3,
            "verified": 3,
            "failed": 0,
            "blocked": 0,
            "no_fixture": 0,
            "tier1": 3,
            "oldest_fixture_days": 1,
            "newest_fixture_days": 1,
            "checked_at": "2026-12-06T04:00:00+00:00",
        }
    }
    health = health_from_payload(payload)
    assert health is not None
    assert health.enabled is None
    assert "enabled" not in health.sentence
