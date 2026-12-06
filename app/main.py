"""Application factory and process lifecycle.

``create_app`` builds a fully wired FastAPI application from a settings
object, which is what makes the app testable: a test passes its own settings
pointing at a temporary database and gets an independent application.
"""

from __future__ import annotations

from pathlib import Path

import time
import asyncio
from contextlib import asynccontextmanager, suppress
from typing import AsyncIterator

from fastapi import FastAPI

from app import __version__
from app.api.middleware import RequestContextMiddleware
from app.api.routers import (
    audit,
    catalog,
    export,
    health,
    investigations,
    observations,
    scan,
    sources,
)
from app.collectors.bootstrap import activate_verified_sources, register_catalog_sources
from app.collectors.selfcheck import verdict_map
from app.collectors.selfcheck_service import start_background_refresh
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.db.schema_guard import SchemaNotMigrated, verify_schema
from app.db.session import Database
from app.engine.init import create_engine

DESCRIPTION = """
TRACE OSINT is an asynchronous, passive-OSINT investigation service.

It checks an identifier against the admitted public platforms and reports, per
platform, one of five states: FOUND, NOT_FOUND, UNKNOWN, RATE_LIMITED or ERROR.
Each platform is asked directly, once per identifier. A plan records the pairs
that cannot be asked instead of hiding them, and a run whose every target kind
no admitted platform can answer for is refused rather than created empty.

Runs execute on an asynchronous engine with bounded global and per-host
concurrency, an SSRF-safe request manager, retries with backoff and Retry-After
handling, a task lifecycle with cancellation, durable progress and Server-Sent
Events. Results export as HTML and PDF, and every action is written to an
append-only audit log.

This build admits twelve username platforms. Email and phone checks are
implemented as key-gated adapters (Gravatar, Have I Been Pwned, Twilio Lookup)
and ship disabled: GET /api/sources/catalog lists every platform with its status
and the reason it is in that state. No adapter can report an absence as
NOT_FOUND.
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application.

    ``settings`` is the single source of configuration for the instance being
    built. When it is omitted the process default is loaded once, at this
    composition root; nothing downstream reads that global again.
    """
    resolved = settings or get_settings()
    configure_logging(resolved.log_level, resolved.log_format)
    logger = get_logger("app.main")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Verify the schema revision on startup, dispose the engine on shutdown.

        Alembic owns the schema (see :mod:`app.db.schema_guard`). The application
        never creates, migrates or stamps it: it reads the revision the database
        records and refuses to start unless that revision is the head this code
        ships. A refusal names the state, the current and expected revisions, and
        the command that fixes it.

        Once the revision is verified, the engine closes out anything a previous
        process left marked as running, so a crash cannot leave an investigation
        stuck in ``running`` for ever.
        """
        database = Database(resolved.database_url, echo=resolved.database_echo)
        app.state.db = database
        try:
            revision = await verify_schema(database)
        except SchemaNotMigrated as refusal:
            await database.dispose()
            logger.error(
                "startup refused: database is not at the expected schema revision",
                extra={
                    "schema_state": refusal.state.value,
                    "schema_revision": refusal.current,
                    "schema_head": refusal.report.head,
                    "database_dialect": database.dialect,
                    "environment": resolved.environment,
                },
            )
            raise
        app.state.schema_revision = revision
        # The catalog is registered after the revision check, for the same
        # reason recovery runs there: nothing may write through a schema this
        # code does not expect. Registration is idempotent and never touches a
        # row an operator already decided on.
        app.state.catalog_sources = (
            await register_catalog_sources(database) if resolved.register_catalog_sources else ()
        )
        # The verified platforms whose own terms allow automated fetching join the
        # sources here, and only when the deployment asked for it. A row is all this
        # adds: what a run may contact is still decided by the registry.
        app.state.activated_sources = (
            await activate_verified_sources(
                database, verdicts=verdict_map(resolved.selfcheck_report_path)
            )
            if resolved.register_catalog_sources and resolved.activate_verified_sources
            else ()
        )
        engine = create_engine(settings=resolved, database=database)
        app.state.engine = engine
        # Recovery runs here and only here: after the revision check above, so a
        # repair can never write through a schema this code does not expect.
        await engine.start(schema_verified_revision=revision)
        app.state.started_at = time.monotonic()
        # The catalog's own health is refreshed off the request path: a host that is
        # slow to reach thirteen platforms must still answer requests. The task is
        # held on the app state so it is not collected, and cancelled on shutdown.
        app.state.selfcheck_task = start_background_refresh(database, resolved)
        logger.info(
            "application started",
            extra={
                "environment": resolved.environment,
                "database_dialect": database.dialect,
                "schema_revision": revision,
                "catalog_sources": list(app.state.catalog_sources),
                "version": resolved.app_version,
            },
        )
        try:
            yield
        finally:
            task = getattr(app.state, "selfcheck_task", None)
            if task is not None and not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            await engine.shutdown()
            await database.dispose()
            logger.info("application stopped")

    app = FastAPI(
        title=resolved.app_name,
        version=resolved.app_version or __version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url=None,
        openapi_url="/openapi.json",
    )
    app.add_middleware(RequestContextMiddleware, header_name=resolved.request_id_header)
    # The settings object travels with the application instance. Dependencies and
    # request-time validation read it from here, never from the process cache, so
    # two applications built with different settings cannot see each other's.
    app.state.settings = resolved
    register_exception_handlers(app)
    app.include_router(health.router, prefix=resolved.api_prefix)
    app.include_router(audit.router, prefix=resolved.api_prefix)
    app.include_router(observations.router, prefix=resolved.api_prefix)
    app.include_router(investigations.router, prefix=resolved.api_prefix)
    app.include_router(sources.router, prefix=resolved.api_prefix)
    app.include_router(catalog.router, prefix=resolved.api_prefix)
    app.include_router(scan.router, prefix=resolved.api_prefix)
    app.include_router(export.router, prefix=resolved.api_prefix)

    # The server-rendered pages and their one stylesheet. They read the same
    # repositories as the API, so a page cannot show what the API would not report.
    from fastapi.staticfiles import StaticFiles

    from app.web import pages

    app.include_router(pages.router)
    @app.get(resolved.api_prefix, include_in_schema=False)
    async def api_index() -> dict[str, str]:
        """Where the JSON API starts, for a caller that landed on the host root."""
        return {
            "app": resolved.app_name,
            "version": resolved.app_version,
            "api": resolved.api_prefix,
            "docs": "/docs",
        }

    app.mount(
        "/static",
        StaticFiles(directory=str(Path(__file__).resolve().parent / "web" / "static")),
        name="static",
    )

    return app


app = create_app()
