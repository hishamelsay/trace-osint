"""The registered platforms.

A page needs this for two things it cannot get anywhere else: the count of
platforms the system can actually contact, which must come from the catalog rather
than from a number in a template, and the list of platforms a limited run did not
ask. Each entry says which kinds of identifier the platform can answer for, using
the same rule the planner applies, so a form can warn before a run instead of after
it.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import SettingsDep, SourceRepoDep
from app.api.schemas import SourceEntryOut, SourceListOut
from app.collectors.fixtures import tier_for
from app.collectors.registry import CollectorRegistry
from app.collectors.selfcheck import verdict_map
from app.core.states import TargetKind

router = APIRouter(prefix="/sources", tags=["sources"])


@router.get(
    "/catalog",
    summary="Every platform in the catalog, including the ones that ship disabled",
    description=(
        "The source list answers what this build will contact. This answers what is in "
        "the catalog and why each entry is in the state it is in, including a platform "
        "that ships disabled and the reason, so 'we decided not to' never looks like "
        "'this does not exist'."
    ),
)
async def catalog() -> list[dict[str, str]]:
    """Every catalog platform with the status this build reports for it."""
    return CollectorRegistry.with_identifiers().catalog_status()


@router.get(
    "",
    response_model=SourceListOut,
    summary="List the registered platforms",
    description=(
        "Every source row, with whether it is enabled and which target kinds it can answer "
        "for. 'registered' counts the rows; 'admitted' counts the ones the engine will "
        "contact, which is the number a page should show as the size of the platform list."
    ),
)
async def list_sources(repository: SourceRepoDep, settings: SettingsDep) -> SourceListOut:
    """Every registered platform, the two counts a page shows, and each row's tier."""
    registry = CollectorRegistry.default()
    verdicts = verdict_map(settings.selfcheck_report_path)
    rows = await repository.list()
    items = [
        SourceEntryOut(
            id=row.id,
            name=row.name,
            category=row.category,
            enabled=row.enabled,
            kinds=[
                kind.value
                for kind in TargetKind
                if registry.supports_kind(row.name, kind.value)
            ],
            # The tier is computed from the fixture and the last self-check, so a
            # platform drops out of the verified tier the moment either says so.
            tier=tier_for(
                row.name,
                enabled_by_default=row.enabled,
                verified=verdicts.get(row.name) == "verified" if row.name in verdicts else None,
            ),
        )
        for row in rows
    ]
    return SourceListOut(
        items=items,
        registered=len(items),
        admitted=sum(1 for item in items if item.enabled),
        tier_1=sum(1 for item in items if item.tier == 1),
    )
