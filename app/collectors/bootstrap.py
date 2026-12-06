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
  source keeps that decision across restarts.

What an existing row decides is whether the source is asked at all, its
category, and the base URL recorded on its findings. It does not decide the URL
a request goes to: the registry takes that from the platform catalog's template
(see ``app.engine.registry``), so an operator who edits ``base_url`` on a row
changes the record and not the request. Editing the row to redirect a request
has no effect, and this module does not pretend otherwise: a row whose base URL
differs from the catalog is reported as a warning at startup.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from app.collectors.models import Platform
from app.collectors.identifier_platforms import IDENTIFIER_PLATFORMS
from app.collectors.platforms import PLATFORMS

#: Everything the catalog ships, username probes and identifier sources alike. The
#: ``enabled_by_default`` flag on each entry is what decides registration.
CATALOG: tuple[Platform, ...] = PLATFORMS + IDENTIFIER_PLATFORMS
from app.core.logging import get_logger
from app.db.repositories import SourceRepository
from app.db.session import Database

logger = get_logger(__name__)


def registrable_platforms(
    platforms: Sequence[Platform] = CATALOG,
) -> tuple[Platform, ...]:
    """The catalog platforms a new installation should register."""
    return tuple(platform for platform in platforms if platform.enabled_by_default)


async def register_catalog_sources(
    database: Database, platforms: Sequence[Platform] = CATALOG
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
            if row.base_url != platform.base_url:
                # The row is a record, not a control: a differing base URL changes
                # nothing about what is contacted, so say so at startup instead of
                # leaving drift invisible.
                logger.warning(
                    "source base_url differs from the catalog; the request still uses the "
                    "catalog template",
                    extra={
                        "source": platform.name,
                        "stored_base_url": row.base_url,
                        "catalog_base_url": platform.base_url,
                    },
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


async def activate_verified_sources(
    database: Database,
    *,
    platforms: Sequence[Platform] | None = None,
    verdicts: Mapping[str, str] | None = None,
    classes: Mapping[str, str] | None = None,
    robots: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    """Register the verified platforms whose own terms allow automated fetching.

    This is the second half of registration, and it is separate from
    :func:`register_catalog_sources` on purpose: that one copies what the catalog ships
    enabled, this one adds rows for platforms the self-check verified *and* the terms
    review classed ``allow``. A platform that is verified but denied, unreviewed or
    classed unknown is not registered here, so it is never planned and never contacted.

    Idempotent, like the first half: an existing row is returned untouched, so an
    operator who disabled one of these sources keeps that decision across restarts.
    """
    from app.collectors.activation import activation_plan, read_classes, read_robots
    from app.collectors.registry import ALL_PLATFORMS
    from app.collectors.selfcheck import verdict_map

    catalog = tuple(platforms) if platforms is not None else ALL_PLATFORMS
    plan = activation_plan(
        catalog,
        verdicts if verdicts is not None else {},
        classes if classes is not None else read_classes(),
        robots if robots is not None else read_robots(),
    )
    registered: list[str] = []
    async with database.transaction() as session:
        repository = SourceRepository(session)
        for platform in plan["added"]:
            row = await repository.get_or_create(
                platform.name,
                category=platform.category,
                base_url=platform.base_url,
                notes=platform.notes or None,
            )
            registered.append(row.name)
    logger.info(
        "verified sources activated",
        extra={
            "sources": registered,
            "count": len(registered),
            "skipped": {
                key: len(names) for key, names in plan["reasons"].items() if key != "unverified"
            },
        },
    )
    return tuple(registered)
