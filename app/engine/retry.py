"""Retry policy: which failures are retried, and how long to wait.

Only temporary conditions are retried: the configured transient statuses (429,
500, 502, 503, 504 by default) and network failures that never produced a
response. A permanent client error is returned as-is on the first attempt, and
a cancellation is never retried - it propagates immediately.

Backoff is exponential with full jitter, capped by ``retry_max_backoff_seconds``.
A valid ``Retry-After`` header overrides the computed delay, and a value above
the ceiling below ends the retries instead of sleeping: a source that asks for
an implausible wait is treated as a rate limit, not as a request to block a
worker for hours.
"""

from __future__ import annotations

import email.utils
import random
import time
from dataclasses import dataclass, field
from datetime import timezone
from typing import Protocol

#: A ``Retry-After`` larger than this ends the retries rather than sleeping.
MAX_RETRY_AFTER_SECONDS = 300.0


class RandomSource(Protocol):
    """The part of ``random.Random`` the policy uses."""

    def uniform(self, a: float, b: float) -> float: ...


def parse_retry_after(value: str | None, *, now: float | None = None) -> float | None:
    """Parse a ``Retry-After`` header into seconds, or return None.

    Both forms are accepted: delay-seconds (``120``) and an HTTP-date.
    """
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    if text.isdigit():
        return float(text)
    try:
        parsed = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    reference = time.time() if now is None else now
    return max(0.0, parsed.timestamp() - reference)


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """How many attempts a request gets, and how long to wait between them."""

    max_attempts: int = 2
    base_backoff_seconds: float = 0.5
    max_backoff_seconds: float = 8.0
    retry_statuses: frozenset[int] = frozenset({429, 500, 502, 503, 504})
    random_source: RandomSource = field(default_factory=random.Random)

    @classmethod
    def from_settings(cls, settings: object) -> "RetryPolicy":
        """Build the policy from the application settings."""
        return cls(
            max_attempts=int(getattr(settings, "retry_max_attempts")),
            base_backoff_seconds=float(getattr(settings, "retry_base_backoff_seconds")),
            max_backoff_seconds=float(getattr(settings, "retry_max_backoff_seconds")),
            retry_statuses=frozenset(int(code) for code in getattr(settings, "retry_statuses")),
        )

    @property
    def total_attempts(self) -> int:
        """Attempts in total: the first try plus the retries."""
        return self.max_attempts + 1

    def should_retry_status(self, status: int) -> bool:
        """Whether a response status is worth another attempt."""
        return status in self.retry_statuses

    def backoff(self, attempt: int, *, retry_after: float | None = None) -> float | None:
        """Seconds to wait before the next attempt, or None to stop retrying.

        ``attempt`` is the number of the attempt that just failed, starting at 1.
        """
        if retry_after is not None:
            if retry_after > MAX_RETRY_AFTER_SECONDS:
                return None
            return retry_after
        ceiling = min(self.max_backoff_seconds, self.base_backoff_seconds * (2 ** (attempt - 1)))
        if ceiling <= 0.0:
            return 0.0
        return self.random_source.uniform(0.0, ceiling)
