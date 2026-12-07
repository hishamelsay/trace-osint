"""Canonical observation endpoints.

A finding is what one run recorded. An observation is what the sources have said
about one identifier, across every run, with the history of answers that changed.
This is the endpoint that lets a reader ask "have we seen this handle before, and
did the answer change?" instead of comparing two investigations by hand.
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.api.deps import ObservationRepoDep, SourceRepoDep
from app.api.schemas import ObservationListOut, ObservationOut, ObservationSummaryOut
from app.core.errors import NotFoundError
from app.core.states import TargetKind
from app.web.masking import mask_identifier

router = APIRouter(prefix="/observations", tags=["observations"])


@router.get(
    "/{observation_id}",
    response_model=ObservationOut,
    summary="Read one canonical observation and its change history",
    description=(
        "The stored answer for one (source, identifier) pair, how many times it has been "
        "observed, why it carries the confidence it does, and every earlier answer that differed "
        "from it. Nothing is overwritten: a change keeps both sides."
    ),
    responses={404: {"description": "No observation with that id"}},
)
async def get_observation(
    observation_id: int,
    observations: ObservationRepoDep,
    sources: SourceRepoDep,
) -> ObservationOut:
    """Return one observation with its source and its change history."""
    observation = await observations.get_by_id(observation_id)
    if observation is None:
        raise NotFoundError("observation", str(observation_id))
    changes = list(await observations.changes_for(observation_id))
    source = await sources.get_by_id(observation.source_id)
    return ObservationOut.from_model(observation, changes, source=source).model_copy(
        update={
            "target_value": mask_identifier(observation.target_kind, observation.target_value)
        }
    )


@router.get(
    "",
    response_model=ObservationListOut,
    summary="Every source's answer for one identifier",
    description=(
        "The way into the history without already holding a finding: one identifier, every "
        "source that has answered for it, each with the number of recorded changes. A change "
        "is written only when state, verification or confidence moved, so this is not a "
        "complete record of every difference - a URL-only change leaves no row."
    ),
)
async def list_observations(
    observations: ObservationRepoDep,
    sources: SourceRepoDep,
    target_kind: TargetKind = Query(description="The kind of identifier to look up"),
    target_value: str = Query(description="The normalised identifier, as it was stored"),
) -> ObservationListOut:
    """List the stored answers for one identifier across sources."""
    stored = list(
        await observations.list_for_target(
            target_kind=target_kind.value, target_value=target_value
        )
    )
    counts = await observations.change_counts([observation.id for observation in stored])
    items = []
    for observation in stored:
        source = await sources.get_by_id(observation.source_id)
        items.append(
            ObservationSummaryOut.from_model(
                observation, source=source, change_count=counts.get(observation.id, 0)
            ).model_copy(
                update={
                    "target_value": mask_identifier(
                        observation.target_kind, observation.target_value
                    )
                }
            )
        )
    return ObservationListOut(
        target_kind=target_kind,
        target_value=target_value,
        count=len(items),
        items=items,
    )
