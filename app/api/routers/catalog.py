"""The catalog's own health: what was verified, when, and what no longer holds.

A platform catalog is a set of claims about other people's services. The self-check
re-asks every fixture live; this route reports its result in the shape a dashboard
needs: how many platforms were checked, how many verified, how many failed, and how
old each fixture is. With no self-check on record it says exactly that and reports
the fixtures' age, rather than implying a verification that never happened.
"""

from __future__ import annotations

from fastapi import APIRouter

import secrets

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from app.api.deps import SessionDep, SettingsDep
from app.api.schemas import (
    CatalogFixtureCheckOut,
    CatalogHealthOut,
    CatalogPlatformHealthOut,
)
from app.collectors.fixtures import age_days, fixture_for, tier_for
from app.collectors.registry import CollectorRegistry
from app.collectors.selfcheck import health_from_fixtures, health_from_payload
from app.collectors.selfcheck_service import (
    refresh_if_uncovered,
    resolve_stored_report,
    run_and_store,
)

router = APIRouter(prefix="/catalog", tags=["catalog"])


def _unchecked_platforms(verified: dict[str, bool | None] | None = None) -> list[CatalogPlatformHealthOut]:
    """Every catalog platform, with the age of its fixture and no verdict."""
    verified = verified or {}
    registry = CollectorRegistry.default()
    rows: list[CatalogPlatformHealthOut] = []
    for name in registry.names():
        collector = registry.get(name)
        fixture = fixture_for(name)
        enabled = collector.platform.enabled_by_default if collector is not None else True
        rows.append(
            CatalogPlatformHealthOut(
                platform=name,
                tier=tier_for(name, enabled_by_default=enabled, verified=verified.get(name)),
                verdict="unchecked",
                fixture_age_days=age_days(fixture) if fixture is not None else None,
                rule_fingerprint=(
                    collector.platform.rule_fingerprint if collector is not None else ""
                ),
                rule_dated=fixture.confirmed_at if fixture is not None else "",
                reason=(
                    "The captures hold no fixture pair for this platform."
                    if fixture is None
                    else "No self-check has run since this report was written."
                ),
            )
        )
    return rows


@router.get(
    "/health",
    response_model=CatalogHealthOut,
    summary="How much of the platform catalog is verified",
    description=(
        "The last self-check's result: platforms checked, verified, failed and blocked, the "
        "verified-tier count, and the age of every fixture behind them. 'source' says whether "
        "a self-check report was read or only the fixtures were available."
    ),
)
async def catalog_health(
    request: Request, settings: SettingsDep, session: SessionDep
) -> CatalogHealthOut:
    """The catalog's health, from the last self-check when there is one.

    The stored row is read first: on a host with no shell and no persistent disk it
    is the only place a self-check result can live. A written report is read next,
    so a checkout or a manual run still shows up, and with neither the endpoint says
    that no self-check is on record rather than implying one.
    """
    report, source = await resolve_stored_report(session, settings)
    health = health_from_payload(report)
    if health is None or not health.covers_catalog:
        # The stored result cannot speak for the whole catalog: a platform entered it
        # since the last run. Ask for another run, at most once an hour, and answer
        # this request from the result that is stored rather than waiting for it.
        await refresh_if_uncovered(request.app.state.db, settings)
    if report is None or health is None:
        fallback = health_from_fixtures()
        return CatalogHealthOut(
            **fallback.to_dict(), source="fixtures-only", platforms=_unchecked_platforms()
        )

    verified = {
        entry["platform"]: entry["verdict"] == "verified"
        for entry in report.get("platforms", [])
        if "platform" in entry and "verdict" in entry
    }
    rows = [
        CatalogPlatformHealthOut(
            platform=entry["platform"],
            tier=int(entry.get("tier", 2)),
            verdict=str(entry.get("verdict", "unchecked")),
            fixture_age_days=entry.get("fixture_age_days"),
            rule_fingerprint=str(entry.get("rule_fingerprint", "")),
            rule_dated=str(entry.get("rule_dated", "")),
            reason=str(entry.get("reason", "")),
            checks=[
                CatalogFixtureCheckOut(**check)
                for check in entry.get("checks") or ()
                if isinstance(check, dict) and "handle" in check
            ],
        )
        for entry in report.get("platforms", [])
        if "platform" in entry
    ]
    listed = {row.platform for row in rows}
    rows.extend(
        row for row in _unchecked_platforms(verified) if row.platform not in listed
    )
    return CatalogHealthOut(**health.to_dict(), source=source, platforms=rows)


@router.post(
    "/selfcheck",
    include_in_schema=False,
    summary="Run the catalog self-check now",
)
async def trigger_selfcheck(
    request: Request,
    settings: SettingsDep,
    session: SessionDep,
    x_selfcheck_token: str | None = Header(default=None),
):
    """Run one self-check and store it, for an operator with the token.

    The route answers 404 to anyone without the token, including callers who send
    the wrong one, and it is left out of the OpenAPI document: an unauthenticated
    caller learns nothing about it, which is the point of a trigger on a public
    deployment. A token that was never configured means the trigger does not exist,
    because an unset token must never mean "anyone may run it".
    """
    configured = getattr(settings, "selfcheck_trigger_token", "") or ""
    if not configured or not x_selfcheck_token or not secrets.compare_digest(
        x_selfcheck_token, configured
    ):
        return JSONResponse(status_code=404, content={"error": "Not Found"})
    # Every platform with a fixture by default, so the stored sentence covers the
    # whole catalog; ?tier=N narrows it to one tier when that is what an operator wants.
    tier = request.query_params.get("tier")
    report = await run_and_store(
        request.app.state.db, settings, tier=int(tier) if tier and tier.isdigit() else None
    )
    return {
        "checked_at": report.checked_at,
        "green": report.green,
        "sentence": report.sentence(),
        "health": report.health().to_dict(),
    }
