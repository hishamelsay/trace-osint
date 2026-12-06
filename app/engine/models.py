"""Value objects shared by the engine modules.

These are plain dataclasses rather than ORM rows: they describe one unit of
work and its outcome, and they never carry a database session. Persistence
happens in short-lived sessions inside the worker, so no object here can keep
a transaction open while a request is in flight.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Mapping, Sequence

from app.core.states import FindingState, VerificationStatus


def utcnow() -> datetime:
    """Timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class TaskStatus(str, Enum):
    """Lifecycle of one (target, source) unit of work.

    ``INTERRUPTED`` is a terminal state the engine never writes during a normal
    run: it is set by startup recovery on a row that was left ``running`` or
    ``pending`` by a process that stopped before the task finished. It is kept
    separate from ``failed`` so a reader can tell "the source failed" apart from
    "the engine never got an answer".
    """

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


@dataclass(frozen=True, slots=True)
class SourceSpec:
    """An approved public source the engine may contact.

    ``url_template`` may contain ``{value}``; when it does not, the engine
    appends the target as a ``q`` query parameter. ``base_url`` is kept for the
    record so a finding can point at the page it came from.
    """

    name: str
    host: str
    url_template: str
    category: str = "other"
    base_url: str | None = None

    def url_for(self, value: str) -> str:
        """Return the URL to request for one target value."""
        from urllib.parse import quote

        encoded = quote(value, safe="")
        if "{value}" in self.url_template:
            return self.url_template.replace("{value}", encoded)
        separator = "&" if "?" in self.url_template else "?"
        return f"{self.url_template}{separator}q={encoded}"


@dataclass(frozen=True, slots=True)
class TargetView:
    """A stored target, reduced to what a task needs."""

    id: int
    kind: str
    value: str


@dataclass(frozen=True, slots=True)
class TaskSpec:
    """One (target, source) pair to execute."""

    index: int
    target: TargetView
    source: SourceSpec

    @property
    def key(self) -> str:
        """Stable identifier used for logging and de-duplication."""
        return f"{self.source.name}:{self.target.kind}:{self.target.value}"


@dataclass(frozen=True, slots=True)
class TaskOutcome:
    """What actually happened to one task."""

    task: TaskSpec
    status: TaskStatus
    state: FindingState
    attempts: int = 0
    http_status: int | None = None
    error: str | None = None
    duration_seconds: float = 0.0
    bytes_received: int = 0
    # What a platform collector concluded, when one interpreted this response.
    # Left unset by the transport-only path, which records that a check ran
    # without claiming anything about the account.
    verification: VerificationStatus | None = None
    confidence: float | None = None
    evidence: str | None = None
    public_url: str | None = None
    # The signals the finding rests on, as recorded by the collector: the
    # platform's own absence signal and, when one was issued, this run's live
    # control request. Empty when no collector read the response.
    signals: tuple[str, ...] = ()
    # The collector's error class for a check that produced no answer, from the
    # closed vocabulary in ``app.collectors.detection``. None when no collector read
    # the response, or when the check did produce an answer.
    error_class: str | None = None
    # The confidence band this answer falls in (verified, likely, indeterminate),
    # recorded beside the signals so a report can print one with the other.
    band: str | None = None
    # What stated a rate limit, and how long it asked for, when the check was
    # limited. Kept as its own fact rather than folded into the error text.
    rate_limit_stated_by: str | None = None
    retry_after_seconds: int | None = None

    def result(self, *, redirect_rule: str = "refuse"):
        """This outcome in the one normalised shape every consumer reads."""
        from app.collectors.result import CheckResult, ConfidenceBand, RateLimit, band_for

        verification = self.verification or VerificationStatus.INCONCLUSIVE
        band = band_for(self.state, verification)
        if self.band is not None and self.band in {member.value for member in ConfidenceBand}:
            band = ConfidenceBand(self.band)
        return CheckResult(
            platform=self.task.source.name,
            handle=self.task.target.value,
            state=self.state,
            band=band,
            verification=verification,
            confidence=self.confidence,
            signals=self.signals,
            rate_limit=RateLimit(
                limited=self.state is FindingState.RATE_LIMITED,
                stated_by=self.rate_limit_stated_by or "none",
                retry_after_seconds=self.retry_after_seconds,
            ),
            error_class=self.error_class,
            evidence=self.evidence or "",
            public_url=self.public_url,
            http_status=self.http_status,
            redirect_rule=redirect_rule,
        )

    @property
    def succeeded(self) -> bool:
        """Whether the check ran to a real answer.

        A rate-limited or failed transport is not a success: it says nothing
        about the target, and counting it as success would misreport progress.
        """
        return self.status is TaskStatus.COMPLETED and self.state not in (
            FindingState.ERROR,
            FindingState.RATE_LIMITED,
        )


@dataclass(slots=True)
class ProgressSnapshot:
    """Real progress of one investigation run.

    Every number is derived from task outcomes, never estimated: ``completed``
    counts finished tasks, ``successful`` counts those that produced an answer,
    ``failed`` counts transport and rate-limit failures.
    """

    investigation_id: str
    status: str
    total_tasks: int = 0
    completed_tasks: int = 0
    successful_tasks: int = 0
    failed_tasks: int = 0
    cancelled_tasks: int = 0
    interrupted_tasks: int = 0
    #: Pairs the plan left out because the source cannot answer for that target kind.
    #: They were never sent, so they are not failures and never enter the totals above.
    skipped_pairs: int = 0
    #: Targets no approved source can check at all, so nothing was asked about them.
    not_asked_targets: int = 0
    current_source: str | None = None
    started_at: datetime | None = None
    last_update: datetime = field(default_factory=utcnow)
    #: The run-level warning, when one holds: an unusual share of the checks so far
    #: ended in the same error class. None until one does, and None again if the
    #: share falls back, so the field describes the run now rather than once.
    warning: str | None = None

    @property
    def progress_percent(self) -> int:
        """Completed share of the run, 0-100."""
        if self.total_tasks <= 0:
            return 100 if self.status in {"completed", "failed", "cancelled"} else 0
        return int(round(100 * self.completed_tasks / self.total_tasks))

    def to_dict(self) -> dict[str, object]:
        """JSON-ready view, used by the progress endpoint and the event stream."""
        return {
            "investigation_id": self.investigation_id,
            "status": self.status,
            "total_tasks": self.total_tasks,
            "completed_tasks": self.completed_tasks,
            "successful_tasks": self.successful_tasks,
            "failed_tasks": self.failed_tasks,
            "cancelled_tasks": self.cancelled_tasks,
            "interrupted_tasks": self.interrupted_tasks,
            "skipped_pairs": self.skipped_pairs,
            "not_asked_targets": self.not_asked_targets,
            "current_source": self.current_source,
            "warning": self.warning,
            "progress_percent": self.progress_percent,
            "last_update": self.last_update.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
        }


@dataclass(frozen=True, slots=True)
class FetchResult:
    """The outcome of one HTTP request after retries and rate limiting."""

    #: The final address the answer came from, after any redirects that were followed.
    url: str
    status: int | None
    body: bytes
    headers: Mapping[str, str]
    attempts: int
    elapsed_seconds: float
    redirects: tuple[str, ...] = ()
    #: The address the request was made with, before any redirect. ``url`` alone cannot
    #: answer "did we end up where we asked", because it is the answer to "where did we
    #: end up": a caller that compares it against a template read a second time is asking
    #: a different question from the one the check is named after.
    requested_url: str | None = None
    error: str | None = None
    error_type: str | None = None

    @property
    def ok(self) -> bool:
        """Whether a response arrived, whatever its status code."""
        return self.status is not None and self.error is None


@dataclass(frozen=True, slots=True)
class SourceRegistry:
    """The approved sources the engine may contact, and their hosts."""

    sources: Sequence[SourceSpec]

    @property
    def hosts(self) -> frozenset[str]:
        """Hosts of every approved source."""
        return frozenset(source.host for source in self.sources)

    def get(self, name: str) -> SourceSpec | None:
        """Return an approved source by name."""
        for source in self.sources:
            if source.name == name:
                return source
        return None

    def __iter__(self):  # type: ignore[override]
        return iter(self.sources)

    def __len__(self) -> int:
        return len(self.sources)
