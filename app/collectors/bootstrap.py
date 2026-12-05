"""Register the approved platform catalog as sources at startup.

A source row is what the engine reads to decide which hosts it may contact, and
the platform catalog in :mod:`app.collectors.platforms` is the reviewed list of
platforms whose detection is verified. This module is the one place that copies
the catalog into the database, so a fresh installation can run an investigation
without a manual setup step.

Two rules keep it safe to run on every start:

* it only ever registers platforms the catalog marks ``enabled_by_default``, so
  a platform whose detection is not verified (Reddit) is never switched on by
  the application itself;
* it never modifies a row that already exists, so an operator who disabled a
  source or corrected its URL keeps that decision across restarts.
"""

from __future__ import annotations

from typing import Sequence

from app.collectors.models import Platform
from app.collectors.platforms import PLATFORMS
from app.core.logging import get_logger
from app.db.repositories import SourceRepository
from app.db.session import Database

logger = get_logger(__name__)


def registrable_platforms(
    platforms: Sequence[Platform] = PLATFORMS,
) -> tuple[Platform, ...]:
    """The catalog platforms a new installation should register."""
    return tuple(platform for platform in platforms if platform.enabled_by_default)


async def register_catalog_sources(
    database: Database, platforms: Sequence[Platform] = PLATFORMS
) -> tuple[str, ...]:
    """Register every enabled catalog platform, idempotently.

    Returns the names it made sure exist, in catalog order. An existing row is
    returned untouched, so this is safe to call on every startup.
    """
    wanted = registrable_platforms(platforms)
    registered: list[str] = []
    async with database.transaction() as session:
        repository = SourceRepository(session)
        for platform in wanted:
            row = await repository.get_or_create(
                platform.name,
                category=platform.category,
                base_url=platform.base_url,
                notes=platform.notes or None,
            )
            registered.append(row.name)
    logger.info(
        "platform catalog registered",
        extra={
            "sources": registered,
            "count": len(registered),
            "skipped": [p.name for p in platforms if not p.enabled_by_default],
        },
    )
    return tuple(registered)
