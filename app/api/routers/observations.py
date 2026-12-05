"""Canonical observation endpoints.

A finding is what one run recorded. An observation is what the sources have said
about one identifier, across every run, with the history of answers that changed.
This is the endpoint that lets a reader ask "have we seen this handle before, and
did the answer change?" instead of comparing two investigations by hand.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import ObservationRepoDep, SourceRepoDep
from app.api.schemas import ObservationOut
from app.core.errors import NotFoundError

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
    return ObservationOut.from_model(observation, changes, source=source)
