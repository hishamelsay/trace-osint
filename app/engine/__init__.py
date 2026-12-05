"""The asynchronous investigation engine.

Modules, each with one job:

``concurrency``      global and per-host limits, with counters
``rate_limiter``     minimum spacing between requests to one host
``retry``            which failures are retried, and the backoff schedule
``timeout``          connect and total timeouts as one deadline
``network``          URL and destination safety (SSRF defence)
``request_manager``  the only place an outbound request happens
``worker``           one (target, source) task, including its persistence
``scheduler``        bounded dispatch of a task list
``progress``         counters derived from real task outcomes
``events``           bounded fan-out for Server-Sent Events
``manager``          the run registry: submit, cancel, progress, shutdown
``models``           value objects shared by the modules above
``exceptions``       typed failures
"""

from app.engine.manager import InvestigationEngine
from app.engine.models import SourceRegistry, SourceSpec, TaskSpec

__all__ = ["InvestigationEngine", "SourceRegistry", "SourceSpec", "TaskSpec"]
