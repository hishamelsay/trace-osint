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

from app.api.deps import SourceRepoDep
from app.api.schemas import SourceEntryOut, SourceListOut
from app.collectors.registry import CollectorRegistry
from app.core.states import TargetKind

router = APIRouter(prefix="/sources", tags=["sources"])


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
async def list_sources(repository: SourceRepoDep) -> SourceListOut:
    """Every registered platform, and the two counts a page shows."""
    registry = CollectorRegistry.default()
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
        )
        for row in rows
    ]
    return SourceListOut(
        items=items,
        registered=len(items),
        admitted=sum(1 for item in items if item.enabled),
    )
