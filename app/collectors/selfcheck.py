"""The self-check: ask every fixture live and see whether the catalog still agrees.

A catalog is a set of rules about what a platform's answers mean. Rules rot: a
platform rewords its 404, moves its endpoint, or starts answering behind a
challenge. The control probe catches that on a single check; the self-check catches
it for the whole catalog, on purpose, before a demonstration or a review.

What it does, per platform:

* ask the platform about the handle its fixture says exists, and require ``FOUND``;
* ask about the handle the fixture says does not exist, and require ``NOT_FOUND`` -
  which, with the control probe wired in, also requires that the platform still
  answers a handle that cannot exist with the same absence;
* record what came back: the state, the HTTP status, the media type, the body size
  and a digest of the body. Never the body itself: a finding, and this report, do
  not carry third-party text.

A platform that does not answer as the fixture says is reported, and it drops out
of the verified tier rather than being silently trusted. Three outcomes are kept
apart on purpose:

* ``verified`` - both fixtures classified as the capture said they would;
* ``failed`` - the platform answered, and the catalog read the answer differently
  from the fixture. This is rule drift, and it is the finding that matters;
* ``blocked`` - the platform did not give a usable answer at all (rate limit,
  challenge, transport failure). The rule is untested, not disproved.

``no_fixture`` covers a catalog entry the captures hold no pair for.

The report is written as JSON (``reports/selfcheck-latest.json`` by default) so the
health endpoint and the dashboard read the same numbers the run produced, and so a
reviewer can see exactly what was checked and when.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from app.collectors.control import ControlProbe
from app.collectors.fixtures import (
    ABSENT_STATE,
    EXISTS_STATE,
    STALE_AFTER_DAYS,
    TIER_UNVERIFIED,
    TIER_VERIFIED,
    PlatformFixture,
    age_days,
    fixture_for,
    tier_for,
    today_utc,
)
from app.collectors.platforms import PLATFORMS, platform_by_name
from app.collectors.registry import CollectorRegistry
from app.core.logging import get_logger
from app.core.states import FindingState

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.collectors.base import Fetcher
    from app.engine.models import FetchResult

logger = get_logger(__name__)

#: The verdicts one platform can get. Closed, like every other vocabulary here.
VERDICTS: tuple[str, ...] = ("verified", "failed", "blocked", "no_fixture")

#: Where the last self-check is kept, relative to the working directory.
DEFAULT_REPORT_PATH = "reports/selfcheck-latest.json"


def _digest(body: bytes) -> str:
    """A short digest of a response body: enough to compare, nothing to read."""
    return hashlib.sha256(body or b"").hexdigest()[:16]


def _content_type(headers: Mapping[str, str]) -> str | None:
    """The media type of a response, or None when it declared none."""
    for key, value in headers.items():
        if str(key).casefold() == "content-type":
            return str(value).split(";", 1)[0].strip().casefold() or None
    return None


#: Error classes that mean "this was not the platform answering": a page that is
#: not its answer, or its challenge. They are a block, not rule drift.
_NOT_THE_PLATFORM = frozenset({"not_json", "protected_platform"})


def _no_answer(check: "FixtureCheck") -> bool:
    """Whether this check got no usable answer from the platform.

    A rate limit, a transport failure, a challenge page or a fixture handle the
    platform would never accept all mean the rule was not tested. A readable answer
    that classified differently means it was tested and failed - which is the
    distinction between ``blocked`` and ``failed``.
    """
    state = FindingState(check.observed)
    if state in (FindingState.RATE_LIMITED, FindingState.ERROR):
        return True
    if state is FindingState.UNKNOWN and check.error_class in _NOT_THE_PLATFORM:
        return True
    # No request left this process at all: the fixture handle was refused before it
    # was sent, or the check raised before classifying.
    return check.http_status is None and not check.error_class and not check.body_digest


@dataclass(frozen=True, slots=True)
class FixtureCheck:
    """One fixture handle, asked live, beside what the fixture expected."""

    platform: str
    handle: str
    expected: str
    observed: str
    passed: bool
    http_status: int | None = None
    error_class: str | None = None
    content_type: str | None = None
    body_bytes: int = 0
    body_digest: str = ""
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "handle": self.handle,
            "expected": self.expected,
            "observed": self.observed,
            "passed": self.passed,
            "http_status": self.http_status,
            "error_class": self.error_class,
            "content_type": self.content_type,
            "body_bytes": self.body_bytes,
            "body_digest": self.body_digest,
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class PlatformVerdict:
    """What the self-check concluded about one platform."""

    platform: str
    verdict: str
    checks: tuple[FixtureCheck, ...]
    tier: int
    rule_fingerprint: str
    rule_dated: str
    fixture_age_days: int | None
    reason: str

    @property
    def verified(self) -> bool:
        return self.verdict == "verified"

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "verdict": self.verdict,
            "tier": self.tier,
            "rule_fingerprint": self.rule_fingerprint,
            "rule_dated": self.rule_dated,
            "fixture_age_days": self.fixture_age_days,
            "reason": self.reason,
            "checks": [check.to_dict() for check in self.checks],
        }


def checkable_platform_names() -> frozenset[str]:
    """The catalog platforms this build can actually ask, read from the registry.

    The catalog and the registry are two different claims: a platform can be listed
    with a fixture and still have no collector to run, which is the state a platform
    is in between being admitted and being built. A report can have no verdict for
    such a platform however often it runs, so the two are counted apart.
    """
    from app.collectors.registry import CollectorRegistry

    registry = CollectorRegistry.default()
    return frozenset(name for name in registry.names() if registry.get(name) is not None)


@dataclass(frozen=True, slots=True)
class CatalogHealth:
    """The numbers a dashboard shows about how much of the catalog is verified."""

    total: int
    checked: int
    verified: int
    failed: int
    blocked: int
    no_fixture: int
    tier1: int
    oldest_fixture_days: int | None
    newest_fixture_days: int | None
    checked_at: str | None
    #: How many of ``total`` a run contacts without an explicit decision. Stored beside
    #: the other numbers because it is counted over the same platform set they are: a
    #: count read from the catalog at render time would describe a different set as soon
    #: as the report is built for a subset. ``None`` on a report written before the
    #: number was recorded, which then says nothing rather than something wrong.
    enabled: int | None = None
    #: The rule each verdict was produced under, as (platform, fingerprint). A stored
    #: verdict is only about the rule that produced it: when the catalog's rule for a
    #: platform changes, the old verdict is not a verdict about the new one, and a page
    #: that printed it as current would be reporting a fact about code that no longer
    #: exists.
    rules: tuple[tuple[str, str], ...] = ()
    #: Which platforms this result actually has a verdict for. Carried because a stored
    #: row describes the catalog as it was when it ran: without the names, a page can
    #: report a total of 13 against a catalog of 14 and be unable to say which one it
    #: cannot speak about. Empty on a payload written before the names were kept.
    platforms: tuple[str, ...] = ()

    @property
    def _enabled_clause(self) -> str:
        """The half of the line that says how much of the catalog a run contacts.

        Omitted on a report that did not record the number, so an older row says what it
        knows instead of printing a figure nobody measured.
        """
        counted = self.enabled_current
        if counted is not None and self.enabled is not None and counted != self.enabled:
            # The set is the catalog's, and the catalog moved: say today's number.
            return f" {counted} of {self.total} are enabled."
        if self.enabled is None:
            return ""
        if self.missing_checkable:
            # The count was taken over the platforms this result names. Saying "of 14"
            # would put a figure measured over 13 under the catalog's denominator.
            if self.enabled == self.total:
                return f" All {self.total} it covers are enabled."
            return f" {self.enabled} of the {self.total} it covers are enabled."
        return f" {self.enabled} of {self.total} are enabled."

    @property
    def missing(self) -> tuple[str, ...]:
        """Catalog platforms this result has no verdict for.

        A platform added after the row was written is neither a zero nor a failure: it
        is a platform this row cannot speak about. The sentence names it rather than
        letting a total that never reaches the catalog imply it measured it.
        """
        if not self.platforms:
            return ()
        known = set(self.platforms)
        return tuple(p.name for p in PLATFORMS if p.name not in known)

    @property
    def enabled_current(self) -> int | None:
        """How many of the platforms this result covers a run contacts today.

        The stored count describes the catalog as it was when the run happened, which
        is right for a result built over a subset. When the result covers the whole
        catalog the set is the same one, so the count is read from the catalog: an
        operator enabling a platform would otherwise leave the sentence saying "12 of
        14 are enabled" beside a census that already counts thirteen admitted.
        """
        if self.missing or not self.platforms:
            return None
        return sum(
            1
            for name in self.platforms
            if (platform := platform_by_name(name)) is not None and platform.enabled_by_default
        )

    @property
    def catalog_flags_changed(self) -> bool:
        """Whether the catalog's enabled set moved since this result was written."""
        current = self.enabled_current
        return current is not None and self.enabled is not None and current != self.enabled

    @property
    def rule_changed(self) -> tuple[str, ...]:
        """Platforms whose verdict here was produced under a rule the catalog no longer has."""
        changed: list[str] = []
        for name, fingerprint in self.rules:
            if not fingerprint:
                continue
            platform = platform_by_name(name)
            if platform is None:
                continue
            if platform.rule_fingerprint != fingerprint:
                changed.append(name)
        return tuple(changed)

    @property
    def missing_checkable(self) -> tuple[str, ...]:
        """The platforms this result has no verdict for that a run could still ask."""
        checkable = checkable_platform_names()
        return tuple(name for name in self.missing if name in checkable)

    @property
    def uncheckable(self) -> tuple[str, ...]:
        """Catalog platforms this build has no collector for, so no run can have a verdict."""
        checkable = checkable_platform_names()
        return tuple(name for name in self.missing if name not in checkable)

    @property
    def covers_catalog(self) -> bool:
        """Whether this result accounts for every platform a run in this build can ask.

        A catalog platform with no collector is not a gap a refresh can close, so it
        does not count here: a page that refreshed hourly for one would be a refresh
        loop with nothing to show for it.
        """
        if not self.platforms:
            return self.total >= len(PLATFORMS)
        return (
            not self.missing_checkable
            and not self.rule_changed
            and not self.catalog_flags_changed
        )

    @property
    def _missing_clause(self) -> str:
        """What this result cannot speak about, said in the one way that is true of it.

        A platform added to the catalog after the row was written is a stale row; a
        platform the catalog holds with no collector is a missing build. Naming both
        as "no verdict yet" would promise a later run that can never deliver the
        second, and naming neither leaves a total that never reaches the catalog.
        """
        parts: list[str] = []
        stale = self.missing_checkable
        if stale:
            named = ", ".join(stale)
            verb = "it" if len(stale) == 1 else "they"
            parts.append(
                f" No verdict for {named}: this result was produced before {verb} "
                "entered the catalog."
            )
        elif not self.platforms and self.total < len(PLATFORMS):
            gap = len(PLATFORMS) - self.total
            parts.append(
                f" No verdict for {gap} {'platform' if gap == 1 else 'platforms'} in the "
                "catalog: this result does not record which platforms it covered."
            )
        changed = self.rule_changed
        if changed:
            named = ", ".join(changed)
            parts.append(
                f" No verdict under the current rule for {named}: the rule changed after "
                "this result was written."
            )
        blind = self.uncheckable
        if blind:
            named = ", ".join(blind)
            parts.append(
                f" The catalog holds {named} with no collector in this build, so no "
                f"verdict for {'it' if len(blind) == 1 else 'them'} can exist."
            )
        return "".join(parts)

    @property
    def coverage_total(self) -> int:
        """The catalog as it stands, so the checked count can reach it.

        ``total`` is the set the row was written over. Adding the platforms it has no
        verdict for, and a run could still ask, gives the catalog a reader is
        comparing it against: the denominator that keeps "checked 13 of 13" from
        being said about a catalog of 14.
        """
        return self.total + len(self.missing_checkable)

    @property
    def not_verified(self) -> int:
        """Platforms the self-check did not confirm, whatever the reason."""
        return self.total - self.verified

    @property
    def sentence(self) -> str:
        """The one line a report or a page can state without qualification.

        It says how many platforms were checked out of how many, what the verified
        tier came to, and how old the oldest fixture behind that result is. A
        reader can tell from the sentence alone whether the number is current.
        """
        if self.checked_at is None:
            # Lead with the absence of a record, not with a zero: "checked 0 of 13" reads
            # as a tool that is not ready, on a tool that will happily scan. What is true
            # is that nothing has been checked on this instance yet, and how old the
            # fixtures behind the catalog are.
            window = (
                "the catalog's platforms have not been confirmed against fixtures"
                if self.oldest_fixture_days is None
                else (
                    "the catalog's platforms were last confirmed against fixtures "
                    f"{self.oldest_fixture_days} "
                    f"{'day' if self.oldest_fixture_days == 1 else 'days'} ago"
                )
            )
            return f"No self-check is on record on this instance; {window}.{self._enabled_clause}"
        window = (
            "verified within the day"
            if self.oldest_fixture_days in (0, 1)
            else f"verified within {self.oldest_fixture_days} days"
        )
        return (
            f"checked {self.checked} of {self.coverage_total} platforms, {window}: "
            f"{self.verified} verified, {self.failed} failed, {self.blocked} blocked, "
            f"{self.no_fixture} without a fixture.{self._enabled_clause}{self._missing_clause}"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "checked": self.checked,
            "verified": self.verified,
            "failed": self.failed,
            "blocked": self.blocked,
            "no_fixture": self.no_fixture,
            "not_verified": self.not_verified,
            "enabled": self.enabled,
            "enabled_known": self.enabled is not None,
            "tier1": self.tier1,
            "oldest_fixture_days": self.oldest_fixture_days,
            "newest_fixture_days": self.newest_fixture_days,
            "stale_after_days": STALE_AFTER_DAYS,
            "checked_at": self.checked_at,
            "sentence": self.sentence,
        }


@dataclass(frozen=True, slots=True)
class SelfCheckReport:
    """One run of the self-check: every platform's verdict and the health it gives."""

    checked_at: str
    verdicts: tuple[PlatformVerdict, ...]
    platforms_checked: tuple[str, ...] = field(default_factory=tuple)

    @property
    def verified_platforms(self) -> tuple[str, ...]:
        return tuple(verdict.platform for verdict in self.verdicts if verdict.verified)

    @property
    def failed_platforms(self) -> tuple[str, ...]:
        return tuple(
            verdict.platform for verdict in self.verdicts if verdict.verdict == "failed"
        )

    @property
    def blocked_platforms(self) -> tuple[str, ...]:
        return tuple(
            verdict.platform for verdict in self.verdicts if verdict.verdict == "blocked"
        )

    @property
    def tier_one(self) -> tuple[str, ...]:
        return tuple(verdict.platform for verdict in self.verdicts if verdict.tier == TIER_VERIFIED)

    @property
    def green(self) -> bool:
        """Whether every platform with a fixture verified clean."""
        return all(verdict.verified for verdict in self.verdicts if verdict.checks)

    def health(self) -> CatalogHealth:
        ages = [
            verdict.fixture_age_days
            for verdict in self.verdicts
            if verdict.fixture_age_days is not None
        ]
        return CatalogHealth(
            total=len(self.verdicts),
            enabled=sum(
                1
                for name in (verdict.platform for verdict in self.verdicts)
                if (platform := platform_by_name(name)) is not None
                and platform.enabled_by_default
            ),
            checked=sum(1 for verdict in self.verdicts if verdict.checks),
            verified=len(self.verified_platforms),
            failed=len(self.failed_platforms),
            blocked=len(self.blocked_platforms),
            no_fixture=sum(1 for verdict in self.verdicts if verdict.verdict == "no_fixture"),
            tier1=len(self.tier_one),
            oldest_fixture_days=max(ages) if ages else None,
            newest_fixture_days=min(ages) if ages else None,
            checked_at=self.checked_at,
            platforms=tuple(verdict.platform for verdict in self.verdicts),
            rules=tuple((verdict.platform, verdict.rule_fingerprint) for verdict in self.verdicts),
        )

    def sentence(self) -> str:
        return self.health().sentence

    def to_dict(self) -> dict[str, Any]:
        return {
            "checked_at": self.checked_at,
            "platforms_checked": list(self.platforms_checked),
            "green": self.green,
            "sentence": self.sentence(),
            "health": self.health().to_dict(),
            "platforms": [verdict.to_dict() for verdict in self.verdicts],
        }


class RecordingFetcher:
    """A fetcher that remembers the response it returned for each URL.

    The self-check needs the response facts (status, media type, size, digest) as
    well as the detection, and the collector only hands back the detection. Keeping
    the responses beside the fetcher avoids a second request and avoids teaching
    the collector about a report it does not need.
    """

    def __init__(self, inner: "Fetcher") -> None:
        self._inner = inner
        self.responses: dict[str, "FetchResult"] = {}

    async def fetch(self, url: str, *, label: str = "") -> "FetchResult":
        result = await self._inner.fetch(url, label=label)
        self.responses[url] = result
        return result


def _check(
    platform: str,
    handle: str,
    expected: FindingState,
    detection_state: FindingState,
    result: "FetchResult | None",
    error_class: str | None,
    note: str = "",
) -> FixtureCheck:
    """One fixture check, with the response facts recorded and the body left out."""
    return FixtureCheck(
        platform=platform,
        handle=handle,
        expected=expected.value,
        observed=detection_state.value,
        passed=detection_state is expected,
        http_status=result.status if result is not None else None,
        error_class=error_class,
        content_type=_content_type(result.headers) if result is not None else None,
        body_bytes=len(result.body) if result is not None else 0,
        body_digest=_digest(result.body) if result is not None else "",
        note=note,
    )


def _reason(verdict: str, checks: Sequence[FixtureCheck]) -> str:
    """A sentence a reader can act on, without any response text in it."""
    failures = [check for check in checks if not check.passed]
    if verdict == "verified":
        return "Both fixtures classified as the capture said they would."
    if verdict == "no_fixture":
        return (
            "The captures hold no existing/absent pair for this platform, so nothing "
            "vouches for its rules."
        )
    first = failures[0] if failures else None
    if first is None:  # pragma: no cover - a verdict without a failed check is a bug
        return "The platform was not checked."
    detail = (
        f"the handle '{first.handle}' was expected to classify as {first.expected} and "
        f"classified as {first.observed}"
    )
    if first.http_status is not None:
        detail += f" (HTTP {first.http_status}"
        detail += f", {first.error_class})" if first.error_class else ")"
    elif first.error_class:
        detail += f" (no response, {first.error_class})"
    note = f" {first.note}" if first.note else ""
    if verdict == "blocked":
        return (
            f"The platform gave no usable answer: {detail}.{note} The rule is untested, not "
            "disproved, and the platform drops out of the verified tier until a later "
            "self-check can ask again."
        )
    return (
        f"The catalog no longer reads this platform the way the capture did: {detail}.{note} "
        "The rule is stale and has to be re-captured before it is trusted again."
    )


def _tier(platform: str, enabled_by_default: bool, verdict: str, fixture: PlatformFixture | None, today: date) -> int:
    """The tier this platform earns from this run's verdict."""
    verified = True if verdict == "verified" else (False if verdict in {"failed", "blocked"} else None)
    return tier_for(platform, enabled_by_default=enabled_by_default, verified=verified, today=today)


async def run_self_check(
    *,
    fetcher: "Fetcher",
    registry: CollectorRegistry | None = None,
    platforms: Sequence[str] | None = None,
    today: date | None = None,
    checked_at: datetime | None = None,
    rng: random.Random | None = None,
) -> SelfCheckReport:
    """Check every fixture against its platform, and report what still holds.

    ``fetcher`` is the caller's HTTP layer, so the network policy, the rate limits
    and the timeouts are the ones the engine uses. One :class:`ControlProbe` covers
    the whole run, so each platform's absence is cross-checked once.
    """
    registry = registry or CollectorRegistry.default()
    names = list(platforms) if platforms is not None else list(registry.names())
    reference = today if today is not None else today_utc()
    stamp = (checked_at or datetime.now(timezone.utc)).isoformat()
    probe = ControlProbe(fetcher, rng=rng)
    recorder = RecordingFetcher(fetcher)

    verdicts: list[PlatformVerdict] = []
    checked: list[str] = []
    for name in names:
        collector = registry.get(name)
        platform = collector.platform if collector is not None else None
        fixture = fixture_for(name)
        if collector is None or platform is None or fixture is None:
            verdicts.append(
                PlatformVerdict(
                    platform=name,
                    verdict="no_fixture",
                    checks=(),
                    tier=TIER_UNVERIFIED,
                    rule_fingerprint=platform.rule_fingerprint if platform is not None else "",
                    rule_dated=fixture.confirmed_at if fixture is not None else "",
                    fixture_age_days=age_days(fixture, reference) if fixture is not None else None,
                    reason=_reason("no_fixture", ()),
                )
            )
            continue

        checks: list[FixtureCheck] = []
        for handle, expected in ((fixture.exists, EXISTS_STATE), (fixture.absent, ABSENT_STATE)):
            invalid = collector.invalid_reason(collector.normalise(handle))
            if invalid is not None:
                checks.append(
                    FixtureCheck(
                        platform=name,
                        handle=handle,
                        expected=expected.value,
                        observed=FindingState.UNKNOWN.value,
                        passed=False,
                        note=f"the fixture handle is not valid for this platform: {invalid}",
                    )
                )
                continue
            try:
                detection = await collector.check(
                    handle, fetcher=recorder, label=f"{name}:selfcheck", probe=probe
                )
            except Exception as exc:  # noqa: BLE001 - one platform must not stop the run
                logger.warning(
                    "self-check raised",
                    extra={"platform": name, "error": type(exc).__name__},
                )
                checks.append(
                    FixtureCheck(
                        platform=name,
                        handle=handle,
                        expected=expected.value,
                        observed=FindingState.ERROR.value,
                        passed=False,
                        note=f"the check raised {type(exc).__name__} before classifying",
                    )
                )
                continue
            result = recorder.responses.get(collector.url_for(collector.normalise(handle)))
            checks.append(
                _check(
                    name,
                    handle,
                    expected,
                    detection.state,
                    result,
                    detection.detail.get("error_class"),
                )
            )

        failures = [check for check in checks if not check.passed]
        if not failures:
            verdict = "verified"
        elif all(_no_answer(check) for check in failures):
            verdict = "blocked"
        else:
            verdict = "failed"
        checked.append(name)
        verdicts.append(
            PlatformVerdict(
                platform=name,
                verdict=verdict,
                checks=tuple(checks),
                tier=_tier(name, platform.enabled_by_default, verdict, fixture, reference),
                rule_fingerprint=platform.rule_fingerprint,
                rule_dated=fixture.confirmed_at,
                fixture_age_days=age_days(fixture, reference),
                reason=_reason(verdict, checks),
            )
        )

    report = SelfCheckReport(
        checked_at=stamp, verdicts=tuple(verdicts), platforms_checked=tuple(checked)
    )
    logger.info(
        "self-check finished",
        extra={"checked": len(checked), "verified": len(report.verified_platforms)},
    )
    return report


def health_from_fixtures(
    platforms: Sequence[str] | None = None, *, today: date | None = None
) -> CatalogHealth:
    """The health a page can show before any self-check has run.

    Nothing is claimed as verified: the numbers are the catalog's size and the age
    of the fixtures behind it, which is exactly what is known.
    """
    registry = CollectorRegistry.default()
    names = list(platforms) if platforms is not None else list(registry.names())
    reference = today if today is not None else today_utc()
    ages = [
        age_days(fixture, reference)
        for fixture in (fixture_for(name) for name in names)
        if fixture is not None
    ]
    return CatalogHealth(
        total=len(names),
        enabled=sum(
            1
            for name in names
            if (platform := platform_by_name(name)) is not None and platform.enabled_by_default
        ),
        checked=0,
        verified=0,
        failed=0,
        blocked=0,
        no_fixture=sum(1 for name in names if fixture_for(name) is None),
        tier1=0,
        oldest_fixture_days=max(ages) if ages else None,
        newest_fixture_days=min(ages) if ages else None,
        checked_at=None,
    )


def write_report(path: str | Path, report: SelfCheckReport) -> Path:
    """Write one report as JSON, creating the directory when it is missing."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report.to_dict(), indent=2, sort_keys=True) + "\n")
    return target


def read_report(path: str | Path) -> dict[str, Any] | None:
    """The last written report, or None when there is none this process can read."""
    target = Path(path)
    try:
        data = json.loads(target.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or "health" not in data:
        return None
    return data


def health_from_report(path: str | Path) -> CatalogHealth | None:
    """The health a written report holds, or None when there is no readable report."""
    return health_from_payload(read_report(path))


def _enabled_among(names: Any) -> int | None:
    """How many of these catalog entries a run contacts without an explicit decision.

    A report written before the count was stored still names the platforms it checked,
    so the number is counted over exactly that set rather than over the whole catalog or
    not at all. Without the names there is nothing to count, and the line says nothing
    rather than something nobody measured.
    """
    if not isinstance(names, (list, tuple)) or not names:
        return None
    counted = 0
    for name in names:
        platform = platform_by_name(str(name))
        if platform is not None and platform.enabled_by_default:
            counted += 1
    return counted


def names_from_payload(data: dict[str, Any]) -> tuple[str, ...]:
    """The platforms a stored report has a verdict for, in either shape it was kept.

    A payload written after the names were recorded carries them under
    ``platforms_checked``. One written before that still carries the per-platform
    verdicts under ``platforms``, so the names are recoverable from the row that is
    already stored rather than needing a column of their own: the report is one
    document, and the names live in it.
    """
    recorded = data.get("platforms_checked")
    if recorded:
        return tuple(str(name) for name in recorded)
    return tuple(
        str(entry["platform"])
        for entry in data.get("platforms") or ()
        if isinstance(entry, dict) and "platform" in entry
    )


def health_from_payload(data: dict[str, Any] | None) -> CatalogHealth | None:
    """The health a report payload holds, whether it came from a file or a row.

    A stored result and a written file are the same report, so the reading lives in
    one place: the database is where a deployed service keeps it, and the file is
    what a checkout or a manual run leaves behind.
    """
    if data is None:
        return None
    health = data.get("health")
    if not isinstance(health, dict):
        return None
    names = names_from_payload(data)
    try:
        return CatalogHealth(
            total=int(health["total"]),
            checked=int(health["checked"]),
            verified=int(health["verified"]),
            failed=int(health["failed"]),
            blocked=int(health["blocked"]),
            no_fixture=int(health["no_fixture"]),
            enabled=(
                int(health["enabled"])
                if health.get("enabled") is not None
                else _enabled_among(names)
            ),
            tier1=int(health["tier1"]),
            oldest_fixture_days=health.get("oldest_fixture_days"),
            newest_fixture_days=health.get("newest_fixture_days"),
            checked_at=health.get("checked_at"),
            platforms=names,
            rules=tuple(
                (str(entry["platform"]), str(entry.get("rule_fingerprint", "")))
                for entry in data.get("platforms") or ()
                if isinstance(entry, dict) and "platform" in entry
            ),
        )
    except (KeyError, TypeError, ValueError):
        return None


def verdict_map(path: str | Path) -> dict[str, str]:
    """The verdict each platform got in the last report, by platform name."""
    data = read_report(path)
    if data is None:
        return {}
    return {
        str(entry["platform"]): str(entry.get("verdict", ""))
        for entry in data.get("platforms", [])
        if "platform" in entry
    }
