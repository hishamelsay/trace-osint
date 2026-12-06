"""A live control request beside every captured absence.

An absence finding rests on a signature captured once: the status, the media type,
the key set and the wording a platform was observed to send for an account that
does not exist. A signature is a photograph of a page, and pages change. When one
changes, the collector stops producing negative findings and every check against
that platform degrades to ``UNKNOWN`` - safe, but silent: an operator cannot tell
"this account does not exist" from "this platform reworded its 404", because both
look like a shape that no longer matches the capture.

The control request closes that gap without weakening the rule. In the same run as
a real check, and only when that check produced an absence, the collector asks the
same platform the same question about a handle this process generated and that
cannot belong to anyone. The control's answer is read by the same interpreter as
the real one, so the comparison is against the platform's own rules rather than
against a second opinion:

* the control answers with the absence the capture describes: the signature is
  still live, and the real absence stands with both signals recorded;
* the control answers differently, or is read as an account record: the signature
  is stale, and the real answer is withdrawn to ``UNKNOWN`` with the disagreement
  recorded. A shape that no longer describes absence cannot support an absence;
* the control is blocked, rate limited or never answered: this run has no live
  confirmation, so the real answer is withdrawn the same way. A probe that failed
  proves nothing, and a failed probe is never allowed to become evidence for an
  absence.

The captured signature stays the primary signal. The probe is a cross-check, never
a substitute: it can confirm an absence the capture already produced, or withdraw
it, and it never creates a ``NOT_FOUND`` of its own. ``NOT_FOUND`` is therefore
only reported when the real response and the control both agree the shape is an
absence.

One control is issued per platform per run, not per check: a run of five targets
against one platform asks the control question once, and every finding in that run
records that same live confirmation. That keeps the added traffic to one request
per platform per run, which is what the rate-limit policy (Decision D) can carry,
and it keeps a run's findings consistent with each other.
"""

from __future__ import annotations

import asyncio
import random
import re
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Callable, Final

from app.collectors.models import Detection, Platform
from app.core.logging import get_logger
from app.core.states import FindingState, VerificationStatus

if TYPE_CHECKING:  # pragma: no cover - typing only; importing base here would be a cycle
    from app.collectors.base import Fetcher, UsernameCollector

logger = get_logger(__name__)

#: Handles are built from this alphabet so every pattern in the catalog accepts
#: them, and they carry this prefix so a reader can tell a control handle from a
#: target at a glance. Nine random characters over a 36-symbol alphabet is about
#: 1e14 combinations: a collision with a real account is not a practical risk.
_ALPHABET: Final[str] = "abcdefghijklmnopqrstuvwxyz0123456789"
_PREFIX: Final[str] = "zzq"
_SUFFIX_LENGTH: Final[int] = 9
_MAX_CANDIDATES: Final[int] = 64

#: What the control's own answer says about the captured absence signature. Closed
#: on purpose: a new outcome gets a name here, in one reviewable place, and
#: ``tests/test_control_probe.py`` pins the set.
CONTROL_VERDICTS: Final[tuple[str, ...]] = (
    "agrees",
    "signature_stale",
    "control_read_as_an_account",
    "control_blocked",
    "control_unavailable",
    "control_not_issued",
)

#: The signals a finding can rest on, as recorded in ``detail["signals_agreed"]``.
#: ``SIGNAL_PLATFORM`` is the captured (or otherwise documented) absence signal
#: that produced the answer; ``SIGNAL_CONTROL`` is this run's control request.
SIGNAL_PLATFORM: Final[str] = "platform_absence_signal"
SIGNAL_CONTROL: Final[str] = "live_control_probe"

#: Error classes for an absence the probe withdrew. They are members of
#: ``ERROR_CLASSES`` in ``detection.py``, so the vocabulary stays closed and a
#: reader can look the reason up in one place.
ERROR_DISAGREES: Final[str] = "control_probe_disagrees"
ERROR_UNAVAILABLE: Final[str] = "control_probe_unavailable"

#: One fixed sentence per verdict. The control's own response text is never stored,
#: so these are the only words a withdrawn finding can carry about it.
_REASONS: Final[dict[str, str]] = {
    "signature_stale": (
        "it was answered, but not with the absence the capture describes, so the captured "
        "signature no longer describes this platform's absent answer"
    ),
    "control_read_as_an_account": (
        "it was read as an account record, so on this platform an absence can no longer be "
        "told from a hit"
    ),
    "control_blocked": (
        "it was refused, challenged or rate limited, so this run has no live confirmation "
        "that the shape is still an absence"
    ),
    "control_unavailable": (
        "it never produced an answer, so this run has no live confirmation that the shape is "
        "still an absence"
    ),
    "control_not_issued": (
        "no control request was issued in this run, so this run has no live confirmation "
        "that the shape is still an absence"
    ),
}

#: Verdicts that mean the control answered, and answered differently from the
#: capture. Everything else is a probe that could not run or could not be read.
_DISAGREEMENTS: Final[frozenset[str]] = frozenset(
    {"signature_stale", "control_read_as_an_account"}
)

#: Error classes on a control detection that mean the platform refused to answer,
#: as opposed to failing to reach it. The split matters: a block is a policy fact an
#: operator can act on, an unreachable host is an infrastructure fact.
_BLOCKED_CLASSES: Final[frozenset[str]] = frozenset(
    {"client_refused", "policy_block", "network_blocked", "redirect_blocked", "rate_limited"}
)


def control_handle(
    platform: Platform, *, taken: str = "", rng: random.Random | None = None
) -> str | None:
    """A handle this platform's own pattern accepts and that cannot be anyone's.

    ``taken`` is the real handle of the check being calibrated: the control must
    never be the same identifier, or the comparison would be a check of the target
    against itself. Returns ``None`` when no candidate satisfies the platform's
    pattern - a platform whose rules leave no room for a synthetic handle cannot be
    calibrated, and that is reported rather than papered over.
    """
    pattern = re.compile(platform.handle_pattern)
    generator: Any = rng if rng is not None else random.SystemRandom()
    taken_key = taken.strip().casefold()
    for _ in range(_MAX_CANDIDATES):
        candidate = _PREFIX + "".join(generator.choice(_ALPHABET) for _ in range(_SUFFIX_LENGTH))
        if candidate.casefold() == taken_key:
            continue
        if pattern.fullmatch(candidate):
            return candidate
    return None


def _verdict_for(control: Detection) -> str:
    """What one control detection says about the captured absence signature."""
    if control.state is FindingState.NOT_FOUND:
        return "agrees"
    if control.state is FindingState.FOUND:
        return "control_read_as_an_account"
    error_class = str(control.detail.get("error_class") or "")
    if control.state is FindingState.RATE_LIMITED or error_class in _BLOCKED_CLASSES:
        return "control_blocked"
    if control.state is FindingState.ERROR:
        return "control_unavailable"
    # The platform answered and the answer was readable, but it was not the absence
    # the capture describes. That is exactly the staleness this probe exists for.
    return "signature_stale"


def _error_class_for(verdict: str) -> str:
    """The error class a withdrawn absence carries for this verdict."""
    return ERROR_DISAGREES if verdict in _DISAGREEMENTS else ERROR_UNAVAILABLE


def calibrate(
    detection: Detection,
    control: Detection | None,
    *,
    control_handle: str | None = None,
    verdict: str | None = None,
) -> Detection:
    """Apply a control answer to one absence finding.

    A detection that is not an absence is returned untouched: a ``FOUND`` rests on
    the platform naming the handle, which no absence signature can affect, and an
    ``UNKNOWN`` is already not a negative finding. For an absence, only an agreeing
    control keeps the state; every other outcome withdraws it to ``UNKNOWN`` with
    the reason and the agreed signals recorded.

    ``verdict`` is passed by :class:`ControlProbe` for the outcomes that never
    produced a detection at all - a request that raised, or a platform that could
    not host a synthetic handle - so the reason recorded is the true one rather
    than a default.
    """
    if detection.state is not FindingState.NOT_FOUND:
        return detection

    if verdict is None:
        verdict = (
            "control_not_issued"
            if control is None or control_handle is None
            else _verdict_for(control)
        )
    detail = dict(detection.detail)
    detail["control_probe"] = verdict
    if control_handle is not None:
        detail["control_handle"] = control_handle

    if verdict == "agrees":
        detail["signals_agreed"] = [SIGNAL_PLATFORM, SIGNAL_CONTROL]
        return replace(
            detection,
            evidence=(
                f"{detection.evidence.rstrip()} A live control request for the handle "
                f"'{control_handle}', which this run generated and which cannot belong to "
                "anyone, was answered with the same absence, so the captured signal still "
                f"describes this platform's absent answer. Both signals agree: "
                f"{SIGNAL_PLATFORM} and {SIGNAL_CONTROL}."
            ),
            detail=detail,
        )

    detail["error_class"] = _error_class_for(verdict)
    detail["signals_agreed"] = [SIGNAL_PLATFORM]
    asked = (
        "the live control request for a handle that cannot exist"
        if control_handle is None
        else f"the live control request for the handle '{control_handle}'"
    )
    return replace(
        detection,
        state=FindingState.UNKNOWN,
        verification=VerificationStatus.INCONCLUSIVE,
        confidence=None,
        evidence=(
            f"{detection.evidence.rstrip()} The platform's captured absence signal matched, "
            f"but {asked} did not confirm it: {_REASONS[verdict]}. Because the two signals "
            "disagree, the answer is recorded as unknown, not as an absence."
        ),
        detail=detail,
    )


class ControlProbe:
    """Issue the control request once per platform per run, and apply its answer.

    One instance belongs to one run: the engine's worker holds one for the life of
    an investigation, and the standalone runner holds one for the life of a batch.
    The first absence a platform produces triggers that platform's control; later
    absences in the same run reuse it, so a finding never claims a confirmation
    this run did not make, and the platform is not asked the same question once per
    target.
    """

    def __init__(self, fetcher: "Fetcher", *, rng: random.Random | None = None) -> None:
        self._fetcher = fetcher
        self._rng = rng
        self._controls: dict[str, tuple[Detection | None, str | None, str]] = {}

    @property
    def issued(self) -> tuple[str, ...]:
        """Platforms this run has issued a control request for."""
        return tuple(sorted(self._controls))

    def forget(self) -> None:
        """Drop every control answer, so the next absence issues a fresh request."""
        self._controls.clear()

    async def calibrate(
        self,
        collector: "UsernameCollector",
        handle: str,
        detection: Detection,
        *,
        url_for: "Callable[[str], str] | None" = None,
    ) -> Detection:
        """Calibrate one detection against this run's control for its platform.

        ``url_for`` builds the control URL the same way the real request was built.
        The engine passes the source row's own template, because the row - not the
        catalog - says where that platform is being asked (Decision Y); defaulting
        to the collector's template would send the control somewhere the real check
        never went.
        """
        if detection.state is not FindingState.NOT_FOUND:
            return detection
        platform = collector.platform.name
        if platform not in self._controls:
            self._controls[platform] = await self._control_for(
                collector, handle, url_for or collector.url_for
            )
        control, generated, verdict = self._controls[platform]
        return calibrate(
            detection, control, control_handle=generated, verdict=verdict or None
        )

    async def _control_for(
        self,
        collector: "UsernameCollector",
        handle: str,
        url_for: "Callable[[str], str]",
    ) -> tuple[Detection | None, str | None, str]:
        """Fetch and interpret the control response for one platform.

        The third element is the verdict for the outcomes that never produced a
        detection - no synthetic handle was possible, or the request raised - so the
        finding records what actually happened instead of a generic reason.
        """
        candidate = control_handle(collector.platform, taken=handle, rng=self._rng)
        if candidate is None:
            logger.warning(
                "no control handle could be generated for a platform",
                extra={"platform": collector.platform.name},
            )
            return None, None, "control_not_issued"
        try:
            result = await self._fetcher.fetch(
                url_for(candidate), label=f"{collector.name}:control"
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - a failed probe must not lose the real answer
            # The probe is an extra request; if it cannot be made, the real finding
            # is still withdrawn honestly rather than dropped or turned into an
            # absence. The exception class is recorded and its message is not,
            # because it can carry text from outside this process.
            logger.warning(
                "control request raised",
                extra={"platform": collector.platform.name, "error": type(exc).__name__},
            )
            return None, candidate, "control_unavailable"
        return collector.interpret(candidate, result), candidate, ""
