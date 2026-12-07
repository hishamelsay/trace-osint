"""Typed application configuration.

Values are validated when the settings object is built, so a bad limit or
timeout fails at startup instead of during a request. Nothing reads
``os.environ`` directly.

:func:`get_settings` is the composition root's loader: it runs once, when the
process default application is built. Request handling never calls it. A
request receives the settings object of the application instance serving it,
through ``app.state.settings`` (see :mod:`app.api.deps`), so two applications
with different settings stay independent inside one process.

Credentials never live in source: they belong in a git-ignored ``.env`` file
(see ``.env.example``) and are loaded here.
"""

from __future__ import annotations

from pathlib import Path

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
LogFormat = Literal["json", "text"]
Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    """Application settings sourced from environment variables.

    Environment variables use the ``TRACE_`` prefix, for example
    ``TRACE_DATABASE_URL`` or ``TRACE_MAX_CONCURRENT_REQUESTS``.
    """

    model_config = SettingsConfigDict(
        env_prefix="TRACE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    # --- identity
    app_name: str = "TRACE OSINT"
    app_version: str = "1.0.0"
    environment: Environment = "development"
    debug: bool = False
    api_prefix: str = "/api"

    # --- persistence
    database_url: str = "sqlite+aiosqlite:///./trace_osint.db"
    database_echo: bool = False

    # --- logging
    log_level: LogLevel = "INFO"
    log_format: LogFormat = "json"

    # --- asynchronous engine limits (consumed by app/engine/)
    max_concurrent_requests: int = Field(default=20, ge=1, le=25)
    per_host_max_concurrent: int = Field(default=2, ge=1, le=10)
    request_timeout_seconds: float = Field(default=8.0, gt=0, le=60)
    connect_timeout_seconds: float = Field(default=5.0, gt=0, le=30)
    #: How long one check may wait for its turn at a host - the per-host permit and a
    #: ``Retry-After`` deferral - before it is recorded as a failure instead. A wait
    #: with no ceiling leaves the task pending and the run open with nothing to show.
    host_permit_timeout_seconds: float = Field(default=20.0, gt=0, le=300)
    #: The most of one response body the transport will read. 512 KB was enough for a JSON
    #: lookup and too small for a platform that answers with its own page: YouTube's
    #: channel page measured 2,817,869 bytes for @github and 2,000,531 for @nasa on
    #: 2026-12-07, so every real channel was recorded as a size error and the platform
    #: could only ever report an absence. The cap is a guard against an unbounded body, not
    #: a statement about how big an honest answer is.
    max_response_bytes: int = Field(default=4_194_304, ge=1024)
    user_agent: str = "TraceOSINT/0.1 (academic research project)"

    # --- retry policy (consumed by the engine in Phase 2)
    retry_max_attempts: int = Field(default=2, ge=0, le=5)
    retry_base_backoff_seconds: float = Field(default=0.5, ge=0)
    retry_max_backoff_seconds: float = Field(default=8.0, ge=0)
    retry_statuses: list[int] = Field(default_factory=lambda: [429, 500, 502, 503, 504])

    # --- engine transport safety (Phase 2)
    max_redirects: int = Field(default=3, ge=0, le=10)
    per_host_min_interval_seconds: float = Field(default=0.0, ge=0.0, le=60.0)

    # --- bounded task dispatch (Phase 2.1)
    task_queue_size: int = Field(default=64, ge=1, le=10_000)

    # --- lazy planning and batched preparation (Phase 2.1.1)
    task_prepare_batch_size: int = Field(default=500, ge=1, le=5_000)

    # --- live progress and events (Phase 2)
    sse_heartbeat_seconds: float = Field(default=15.0, gt=0, le=120)
    sse_queue_size: int = Field(default=64, ge=1, le=1024)
    sse_max_subscribers: int = Field(default=8, ge=1, le=64)
    engine_shutdown_grace_seconds: float = Field(default=5.0, ge=0, le=60)

    # --- platform catalog (Phase 3.1)
    #: Register the enabled platform catalog as sources when the application
    #: starts. Idempotent, and it never re-enables a source an operator turned
    #: off. A deployment that registers sources by hand can turn it off.
    register_catalog_sources: bool = True
    #: Also register the platforms the self-check verified whose own terms allow
    #: automated fetching. Registration only: nothing here contacts a site. It is on
    #: by default on this branch so the number the pages print is the number a run
    #: asks; a deployment can turn it off and keep the shipped sources alone.
    activate_verified_sources: bool = True
    #: Where the last catalog self-check wrote its report. The health endpoint and
    #: the pages read it; with no report they report the fixtures' age and claim
    #: nothing as verified.
    #: The report the pages read. It defaults to the measurement this build ships, so a
    #: clean clone and a fresh deployment report the same verified count without a
    #: hand-set variable; a deployment that runs its own self-check points this at it.
    selfcheck_report_path: str = str(
        Path(__file__).resolve().parents[2] / "docs" / "selfcheck-report.json"
    )
    #: Whether the service runs the catalog self-check itself when its stored result
    #: is older than :attr:`selfcheck_max_age_hours`. Off on a checkout with no
    #: network; on in a deployment, which has no shell to run the script from.
    selfcheck_on_startup: bool = True
    #: How old a stored self-check result may be before startup runs another one.
    selfcheck_max_age_hours: int = 24
    #: How long one self-check may take before it is abandoned and the previous
    #: result is kept.
    selfcheck_timeout_seconds: int = 120
    #: The shortest gap between two coverage-triggered self-check runs, in minutes.
    #: Each attempt is recorded in the database before the run starts, so the guard
    #: survives a restart: a deploy is exactly when a burst of requests arrives, and
    #: an in-memory guard would read "never attempted" at that moment.
    selfcheck_coverage_retry_minutes: int = 60
    #: The token that allows a manual self-check over HTTP. Empty means the trigger
    #: does not exist: an unset token must never mean "anyone may run it".
    selfcheck_trigger_token: str = ""

    # --- investigation input rules
    max_targets_per_investigation: int = Field(default=5, ge=1, le=20)
    default_phone_region: str = "EG"
    request_id_header: str = "X-Request-ID"

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalise_log_level(cls, value: object) -> object:
        """Accept ``info`` as well as ``INFO`` from the environment."""
        return str(value).upper()

    @field_validator("database_url")
    @classmethod
    def _require_async_driver(cls, value: str) -> str:
        """Reject synchronous DSNs, which cannot work with the async engine."""
        allowed = ("sqlite+aiosqlite://", "postgresql+asyncpg://")
        if not value.startswith(allowed):
            raise ValueError(
                f"database_url must use an async driver, one of {allowed}; got {value!r}"
            )
        return value

    @field_validator("default_phone_region")
    @classmethod
    def _validate_region(cls, value: str) -> str:
        """Phone region codes are two upper-case letters (ISO 3166-1 alpha-2)."""
        region = value.strip().upper()
        if len(region) != 2 or not region.isalpha():
            raise ValueError(f"default_phone_region must be a two-letter country code, got {value!r}")
        return region

    @model_validator(mode="after")
    def _check_consistency(self) -> "Settings":
        """Cross-field rules that would otherwise fail silently at runtime."""
        if self.retry_max_backoff_seconds < self.retry_base_backoff_seconds:
            raise ValueError("retry_max_backoff_seconds must be >= retry_base_backoff_seconds")
        if self.per_host_max_concurrent > self.max_concurrent_requests:
            raise ValueError("per_host_max_concurrent cannot exceed max_concurrent_requests")
        return self

    @property
    def is_sqlite(self) -> bool:
        """Whether the configured database is SQLite."""
        return self.database_url.startswith("sqlite")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings object (cached).

    Composition root only. Anything that runs per request must use the settings
    of its own application instance instead, so that tests and multi-instance
    processes cannot inherit a stale global.
    """
    return Settings()
