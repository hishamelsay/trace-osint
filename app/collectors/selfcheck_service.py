"""Running the catalog self-check inside the service, and storing the result.

The check is the same code the command line runs; what changes is where its answer
lives and when it runs. A deployed host has no shell and no persistent disk, so the
report cannot be a file there: it is a row, written by the service itself.

Two rules make that safe to run in a web process:

* startup never waits for the network. The check is started as a background task,
  so a host that is slow to reach thirteen platforms still answers requests;
* a failed check never erases the last good result. The previous row stays, and the
  page states its age, because a stale-but-real number is honest and a zero is a
  lie about a tool that is working.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

from app.collectors.fixtures import today_utc
from app.collectors.platforms import PLATFORMS
from app.collectors.selfcheck import (
    SelfCheckReport,
    health_from_payload,
    read_report,
    run_self_check,
)
from app.core.logging import get_logger
from app.db.repositories.selfcheck import CatalogRefreshRepository, SelfCheckRepository
from app.engine.request_manager import build_request_manager

logger = get_logger(__name__)

#: Runs started by a coverage refresh, held so they are not collected mid-run.
_BACKGROUND: set[asyncio.Task[Any]] = set()


def catalog_hosts() -> frozenset[str]:
    """The hosts the catalog's platforms live on, for the network policy."""
    hosts: set[str] = set()
    for platform in PLATFORMS:
        host = urlsplit(platform.base_url).hostname
        if host:
            hosts.add(host)
    return frozenset(hosts)


def age_hours(checked_at: str | None, *, now: datetime | None = None) -> float | None:
    """How many hours ago a stored result was produced, or None when it has no time."""
    if not checked_at:
        return None
    try:
        stamp = datetime.fromisoformat(checked_at)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    reference = now or datetime.now(timezone.utc)
    return (reference - stamp).total_seconds() / 3600.0


def is_stale(checked_at: str | None, *, max_age_hours: int, now: datetime | None = None) -> bool:
    """Whether a stored result is old enough that another run is worth doing."""
    age = age_hours(checked_at, now=now)
    if age is None:
        return True
    return age >= max_age_hours


async def run_and_store(
    database: Any,
    settings: Any,
    *,
    tier: int | None = None,
) -> SelfCheckReport:
    """Run one self-check against the live catalog and store its result.

    The default is every platform the registry knows, not one tier: the sentence a
    page prints then covers the whole catalog, so a platform that is held - reddit,
    blocked and at tier 3 - still appears in the count a reader sees. A tier-limited
    run is available, and says so in what it checked.
    """
    from app.collectors.registry import CollectorRegistry

    registry = CollectorRegistry.default()
    names = _all_names() if tier is None else _tier_names(tier)
    manager = build_request_manager(settings=settings, registry_hosts=catalog_hosts())
    try:
        report = await asyncio.wait_for(
            run_self_check(fetcher=manager, platforms=names, registry=registry),
            timeout=float(getattr(settings, "selfcheck_timeout_seconds", 120) or 120),
        )
    finally:
        with_dismissal = getattr(manager, "aclose", None)
        if with_dismissal is not None:
            await manager.aclose()
    async with database.transaction() as session:
        await SelfCheckRepository(session).store(report, tier=tier if tier is not None else 0)
    logger.info(
        "catalog self-check stored",
        extra={
            "platforms": len(report.platforms_checked),
            "green": report.green,
            "checked_at": report.checked_at,
        },
    )
    return report


def _all_names() -> list[str]:
    """Every platform in the catalog that this build can check.

    Read from the catalog rather than from the registry's own list, because the
    registry holds what a run may ask and a held platform - reddit, disabled and at
    tier 3 - is still part of what the catalog claims. A self-check that skipped it
    would print a sentence covering twelve platforms and leave a reader believing the
    catalog is twelve.
    """
    from app.collectors.registry import CollectorRegistry

    registry = CollectorRegistry.default()
    return [platform.name for platform in PLATFORMS if registry.get(platform.name) is not None]


def _tier_names(tier: int) -> list[str]:
    """The platforms that would be in this tier if the check passes."""
    from app.collectors.fixtures import tier_for
    from app.collectors.registry import CollectorRegistry

    registry = CollectorRegistry.default()
    names: list[str] = []
    for platform in PLATFORMS:
        computed = tier_for(
            platform.name,
            enabled_by_default=platform.enabled_by_default,
            verified=True,
            today=today_utc(),
        )
        if computed == tier and registry.get(platform.name) is not None:
            names.append(platform.name)
    return names


async def refresh_if_stale(
    database: Any, settings: Any, *, tier: int | None = None
) -> SelfCheckReport | None:
    """Run the check only when the stored result is older than the configured age.

    Returns the new report, or None when the stored one is still fresh or the check
    could not be completed. A failure is logged and swallowed on purpose: the caller
    is the startup path of a web service, and the previous result is still there.
    """
    max_age = int(getattr(settings, "selfcheck_max_age_hours", 24) or 24)
    try:
        async with database.transaction() as session:
            latest = await SelfCheckRepository(session).latest()
        if latest is not None and not is_stale(latest.checked_at, max_age_hours=max_age):
            logger.info(
                "catalog self-check skipped: the stored result is fresh",
                extra={"checked_at": latest.checked_at, "max_age_hours": max_age},
            )
            return None
        return await run_and_store(database, settings, tier=tier)
    except asyncio.CancelledError:  # pragma: no cover - shutdown, not a failure
        raise
    except Exception:  # noqa: BLE001 - the service keeps serving with the previous result
        logger.warning(
            "catalog self-check could not be completed; the previous result is kept",
            exc_info=True,
        )
        return None


def _as_utc(stamp: datetime) -> datetime:
    """A stored timestamp as UTC: SQLite hands back a naive one for a tz-aware column."""
    return stamp if stamp.tzinfo is not None else stamp.replace(tzinfo=timezone.utc)


async def refresh_if_uncovered(database: Any, settings: Any) -> bool:
    """Start a self-check when the stored result no longer covers the catalog.

    A row describes the catalog as it was when it ran. A platform that entered the
    catalog since then leaves the page unable to state a verdict for it, and the only
    fix is another run. Two things keep that from becoming a loop:

    * the attempt is recorded in the database before the run starts, so the guard
      survives a restart and a run that fails still counts as attempted;
    * at most one attempt per :attr:`selfcheck_coverage_retry_minutes`, which is a
      separate clock from the age-based refresh at startup.

    A gap no run could close - a catalog platform this build has no collector for -
    does not trigger anything: the page names it instead. Returns True when a run was
    started.
    """
    if not getattr(settings, "selfcheck_on_startup", True):
        return False
    if getattr(settings, "environment", "") == "test":
        # Tests never reach the network; the guard's own behaviour is tested directly.
        return False
    retry_minutes = int(
        getattr(settings, "selfcheck_coverage_retry_minutes", 60) or 60
    )
    now = datetime.now(timezone.utc)
    try:
        async with database.transaction() as session:
            payload, _source = await resolve_stored_report(session, settings)
            health = health_from_payload(payload)
            if health is not None and health.covers_catalog:
                return False
            attempts = CatalogRefreshRepository(session)
            last = await attempts.last_attempt()
            if last is not None:
                minutes = (now - _as_utc(last)).total_seconds() / 60.0
                if minutes < retry_minutes:
                    logger.info(
                        "catalog self-check refresh skipped: one was attempted recently",
                        extra={"attempted_at": _as_utc(last).isoformat(), "retry_minutes": retry_minutes},
                    )
                    return False
            await attempts.record(trigger="coverage", at=now)
        task = asyncio.create_task(
            run_and_store(database, settings), name="catalog-selfcheck-coverage"
        )
        _BACKGROUND.add(task)
        task.add_done_callback(_BACKGROUND.discard)
        logger.info("catalog self-check refresh started: the stored result does not cover the catalog")
        return True
    except asyncio.CancelledError:  # pragma: no cover - shutdown, not a failure
        raise
    except Exception:  # noqa: BLE001 - the request is answered from the stored result either way
        logger.warning(
            "catalog self-check coverage refresh could not be started; the stored result is kept",
            exc_info=True,
        )
        return False


def start_background_refresh(database: Any, settings: Any) -> asyncio.Task[Any] | None:
    """Start the stale-check refresh without blocking startup.

    The task is held on the app state by the caller so it is not collected mid-run,
    and it is cancelled on shutdown.
    """
    if not getattr(settings, "selfcheck_on_startup", True):
        return None
    if getattr(settings, "environment", "") == "test":
        # Tests never reach the network: a background run of thirteen live requests
        # would make every test that starts the app depend on the internet.
        return None
    task = asyncio.create_task(refresh_if_stale(database, settings), name="catalog-selfcheck")
    return task


def next_refresh_due(checked_at: str | None, *, max_age_hours: int) -> str | None:
    """When the stored result falls out of date, for a log line or a page."""
    if not checked_at:
        return None
    try:
        stamp = datetime.fromisoformat(checked_at)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return (stamp + timedelta(hours=max_age_hours)).isoformat()


async def resolve_stored_report(session: Any, settings: Any) -> tuple[dict[str, Any] | None, str]:
    """The newest self-check report this service can read, and where it came from.

    The stored row is the deployed service's own record; a file is what a checkout
    or a manual run leaves behind. A row wins over a file, because the row is what
    this host actually ran. With neither, the caller gets None and must say that no
    self-check is on record rather than implying one.
    """
    latest = await SelfCheckRepository(session).latest()
    if latest is not None and isinstance(latest.payload, dict):
        return latest.payload, "selfcheck-store"
    payload = read_report(getattr(settings, "selfcheck_report_path", ""))
    if payload is not None:
        return payload, "selfcheck-report"
    return None, "fixtures-only"
