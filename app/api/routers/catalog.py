"""The catalog's own health: what was verified, when, and what no longer holds.

A platform catalog is a set of claims about other people's services. The self-check
re-asks every fixture live; this route reports its result in the shape a dashboard
needs: how many platforms were checked, how many verified, how many failed, and how
old each fixture is. With no self-check on record it says exactly that and reports
the fixtures' age, rather than implying a verification that never happened.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import SettingsDep
from app.api.schemas import CatalogHealthOut, CatalogPlatformHealthOut
from app.collectors.fixtures import age_days, fixture_for, tier_for
from app.collectors.registry import CollectorRegistry
from app.collectors.selfcheck import health_from_fixtures, health_from_report, read_report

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
async def catalog_health(settings: SettingsDep) -> CatalogHealthOut:
    """The catalog's health, from the last self-check when there is one."""
    report = read_report(settings.selfcheck_report_path)
    health = health_from_report(settings.selfcheck_report_path)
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
        )
        for entry in report.get("platforms", [])
        if "platform" in entry
    ]
    listed = {row.platform for row in rows}
    rows.extend(
        row for row in _unchecked_platforms(verified) if row.platform not in listed
    )
    return CatalogHealthOut(
        **health.to_dict(), source="selfcheck-report", platforms=rows
    )
