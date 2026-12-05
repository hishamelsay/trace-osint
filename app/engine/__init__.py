"""The asynchronous investigation engine.

Modules, each with one job:

``concurrency``      global and per-host limits, with counters
``rate_limiter``     spacing between requests to one host, and ``Retry-After`` deadlines
``retry``            which failures are retried, and the backoff schedule
``timeout``          connect and total timeouts as one deadline
``network``          URL and destination safety (SSRF defence)
``resolver``         a resolver that only answers with validated addresses
``request_manager``  the only place an outbound request happens
``worker``           one (target, source) task, including its persistence
``scheduler``        bounded dispatch of a task list
``progress``         counters derived from real task outcomes
``events``           bounded fan-out for Server-Sent Events
``manager``          the run registry: submit, cancel, progress, shutdown
``models``           value objects shared by the modules above
``exceptions``       typed failures

The names below are re-exported lazily. Importing this package must not import
the facade: a repository that needs ``app.engine.models`` (the task rows store a
task status) would otherwise import the manager, which imports the repository
back, and the two would deadlock on a partially initialised module.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.engine.manager import InvestigationEngine
    from app.engine.models import SourceRegistry, SourceSpec, TaskSpec

_LAZY = {
    "InvestigationEngine": ("app.engine.manager", "InvestigationEngine"),
    "SourceRegistry": ("app.engine.models", "SourceRegistry"),
    "SourceSpec": ("app.engine.models", "SourceSpec"),
    "TaskSpec": ("app.engine.models", "TaskSpec"),
}

__all__ = ["InvestigationEngine", "SourceRegistry", "SourceSpec", "TaskSpec"]


def __getattr__(name: str) -> Any:
    """Import a re-exported name on first use."""
    try:
        module_name, attribute = _LAZY[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
    value = getattr(import_module(module_name), attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    """Include the lazy names in ``dir()``."""
    return sorted(__all__)
