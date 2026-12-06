"""The live control probe: an absence needs a second, live answer (2026-12-06).

An absence finding rests on a shape captured once. That is safe but brittle: when
a platform rewords its absent-account answer, every check against it silently
degrades to ``UNKNOWN``, and an operator cannot tell a real absence from a stale
capture. The control request is the fix that does not weaken the rule: in the same
run, the platform is asked the same question about a handle that cannot exist, and
the real absence stands only when that control agrees the shape is still absence.

The four cases the backlog named are here, each pinned:

* control and real both absence -> ``NOT_FOUND``, both signals recorded;
* the control does not recognise the captured signature -> ``UNKNOWN``;
* the control request fails or is blocked -> ``UNKNOWN``;
* a blocked response is never turned into ``NOT_FOUND`` by the probe.

The fixtures are the recorded captures under ``phase3-evidence/``, so the
comparison is against what the platform really sent, not against a body written to
match the detector.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import replace
from typing import Any

import pytest
from sqlalchemy import select

from app.collectors import CollectorRegistry, UsernameCollector
from app.collectors.control import (
    CONTROL_VERDICTS,
    ERROR_DISAGREES,
    ERROR_UNAVAILABLE,
    SIGNAL_CONTROL,
    SIGNAL_PLATFORM,
    ControlProbe,
    calibrate,
    control_handle,
)
from app.collectors.detection import ERROR_CLASSES
from app.collectors.models import Detection
from app.collectors.platforms import PLATFORMS, platform_by_name
from app.collectors.runner import CollectorRunner
from app.core.states import FindingState, TargetKind, VerificationStatus
from app.db.models import EngineTask
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.models import FetchResult, SourceSpec, TaskSpec, TargetView
from app.engine.worker import SourceWorker
from tests.capture_fixtures import observed
from tests.collectors_shared import collector, json_response, response

#: A platform whose captured absence is a verified 404 shape (no route ambiguity).
VERIFIED_ABSENT = "codeberg"
#: A platform whose captured absence is a 404 shape shared with its route 404, so the
#: finding is an indicator. The probe must not upgrade that claim. GitHub used to be
#: this case and is status-only now, and no catalog entry declares a shared shape, so
#: the flag is exercised on a platform built from codeberg's captured 404.
INDICATOR_ABSENT = "codeberg"
INDICATOR = replace(
    platform_by_name("codeberg"),
    name="shared_absence",
    absent_shape_shared_with_route=True,
)


def indicator() -> UsernameCollector:
    """The collector for the shared-shape platform above."""
    return UsernameCollector(INDICATOR)

BODY_MARKER = "zzmarker9f3a"


class ScriptedFetcher:
    """Answer in order, and record every URL this run was asked for."""

    def __init__(self, *answers: FetchResult | Exception) -> None:
        self._answers = list(answers)
        self.calls: list[tuple[str, str]] = []

    async def fetch(self, url: str, *, label: str = "") -> FetchResult:
        self.calls.append((url, label))
        if not self._answers:
            raise AssertionError(f"unexpected fetch: {url}")
        answer = self._answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class HandleAwareFetcher:
    """Answer the real check from a fixture and the control from a callback.

    The control URL carries a handle this process generated, so a test that wants
    to answer it has to read that handle out of the URL rather than guess it.
    """

    def __init__(self, real: FetchResult, control: Any) -> None:
        self._real = real
        self._control = control
        self.calls: list[tuple[str, str]] = []

    async def fetch(self, url: str, *, label: str = "") -> FetchResult:
        self.calls.append((url, label))
        if len(self.calls) == 1:
            return self._real
        return self._control(url)


def absent(platform: str) -> FetchResult:
    """The platform's own recorded absent-account response."""
    return observed(platform, "absent")


def reworded(platform: str) -> FetchResult:
    """The recorded absent body with a key the capture does not have.

    A shape change is exactly what a platform does when it edits its 404, and it is
    the case the probe exists for: the real answer still matches the capture (it is
    the capture), so only a live control can reveal that the signature is stale.
    """
    recorded = observed(platform, "absent")
    payload = json.loads(recorded.body)
    payload["trace_id"] = BODY_MARKER
    return replace(recorded, body=json.dumps(payload).encode("utf-8"))


def transport_failure() -> FetchResult:
    """A control request that never produced an answer."""
    return response(status=None, error="name did not resolve", error_type="ClientConnectorDNSError")


def blocked() -> FetchResult:
    """A control request answered by a challenge page instead of the platform."""
    return response(
        status=403,
        body=b"<html><body>Just a moment: checking your browser</body></html>",
        headers={"content-type": "text/html"},
    )


# --------------------------------------------------------- both signals agree


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", [VERIFIED_ABSENT, INDICATOR_ABSENT])
async def test_a_control_that_agrees_keeps_the_absence(platform: str) -> None:
    """Both answers agree the shape is absence: the finding stands, both recorded."""
    fetcher = ScriptedFetcher(absent(platform), absent(platform))

    detection = await collector(platform).check("alice", fetcher=fetcher)

    assert detection.state is FindingState.NOT_FOUND
    assert detection.detail["control_probe"] == "agrees"
    assert detection.detail["signals_agreed"] == [SIGNAL_PLATFORM, SIGNAL_CONTROL]
    assert detection.detail["control_handle"].startswith("zzq")
    assert SIGNAL_PLATFORM in detection.evidence
    assert SIGNAL_CONTROL in detection.evidence
    assert len(fetcher.calls) == 2
    assert fetcher.calls[1][0].endswith(detection.detail["control_handle"])
    assert fetcher.calls[1][1] == f"{platform}:control"


@pytest.mark.asyncio
async def test_the_agreement_does_not_upgrade_the_claim() -> None:
    """A verified absence stays verified, and an indicator stays an indicator."""
    verified = await collector(VERIFIED_ABSENT).check(
        "alice", fetcher=ScriptedFetcher(absent(VERIFIED_ABSENT), absent(VERIFIED_ABSENT))
    )
    shared = await indicator().check(
        "alice", fetcher=ScriptedFetcher(absent(INDICATOR_ABSENT), absent(INDICATOR_ABSENT))
    )

    assert verified.verification is VerificationStatus.VERIFIED
    assert verified.confidence == 0.9
    assert shared.verification is VerificationStatus.INDICATOR
    assert shared.confidence == 0.5


@pytest.mark.asyncio
async def test_a_control_handle_is_never_the_target() -> None:
    """The control asks about a different identifier, or it proves nothing."""
    fetcher = ScriptedFetcher(absent(INDICATOR_ABSENT), absent(INDICATOR_ABSENT))

    detection = await indicator().check("alice", fetcher=fetcher)

    assert detection.detail["control_handle"] != "alice"
    assert "/alice" in fetcher.calls[0][0]
    assert "/alice" not in fetcher.calls[1][0]


# ------------------------------------------------------ the signature is stale


@pytest.mark.asyncio
async def test_a_control_that_does_not_recognise_the_signature_withdraws_the_absence() -> None:
    """The platform answered, but not with the absence the capture describes."""
    fetcher = ScriptedFetcher(absent(INDICATOR_ABSENT), reworded(INDICATOR_ABSENT))

    detection = await indicator().check("alice", fetcher=fetcher)

    assert detection.state is FindingState.UNKNOWN
    assert detection.verification is VerificationStatus.INCONCLUSIVE
    assert detection.confidence is None
    assert detection.detail["error_class"] == ERROR_DISAGREES
    assert detection.detail["control_probe"] == "signature_stale"
    assert detection.detail["signals_agreed"] == [SIGNAL_PLATFORM]
    assert "not as an absence" in detection.evidence
    assert BODY_MARKER not in detection.evidence


@pytest.mark.asyncio
async def test_a_control_read_as_an_account_withdraws_the_absence() -> None:
    """If a handle that cannot exist is read as an account, no absence is safe."""
    fetcher = HandleAwareFetcher(
        absent(INDICATOR_ABSENT),
        lambda url: json_response({"login": url.rsplit("/", 1)[-1], "id": 1}),
    )

    detection = await indicator().check("alice", fetcher=fetcher)

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["control_probe"] == "control_read_as_an_account"
    assert detection.detail["error_class"] == ERROR_DISAGREES


# --------------------------------------------------- the probe could not run


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "verdict"),
    [(transport_failure(), "control_unavailable"), (blocked(), "control_blocked")],
)
async def test_a_probe_that_cannot_answer_withdraws_the_absence(
    answer: FetchResult, verdict: str
) -> None:
    """No live confirmation means no absence, whatever the reason."""
    fetcher = ScriptedFetcher(absent(INDICATOR_ABSENT), answer)

    detection = await indicator().check("alice", fetcher=fetcher)

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["control_probe"] == verdict
    assert detection.detail["error_class"] == ERROR_UNAVAILABLE
    assert detection.detail["error_class"] in ERROR_CLASSES
    assert detection.confidence is None
    assert SIGNAL_CONTROL not in detection.detail["signals_agreed"]


@pytest.mark.asyncio
async def test_a_control_request_that_raises_withdraws_the_absence() -> None:
    """A probe that blows up is a probe that did not run, not a lost finding."""
    fetcher = ScriptedFetcher(absent(INDICATOR_ABSENT), RuntimeError("boom"))

    detection = await indicator().check("alice", fetcher=fetcher)

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["control_probe"] == "control_unavailable"
    assert "boom" not in detection.evidence


@pytest.mark.asyncio
async def test_no_control_is_issued_when_the_platform_cannot_host_one() -> None:
    """A pattern with no room for a synthetic handle is reported, not faked."""
    platform = replace(INDICATOR, handle_pattern=r"^x{1,8}$")
    registry = CollectorRegistry([platform])
    fetcher = ScriptedFetcher(absent(INDICATOR_ABSENT))

    # "xxx" passes this platform's own pattern; no "zzq..." handle can, so the
    # probe has nothing to ask about and must say so rather than send a request the
    # platform would reject.
    detection = await registry.require("shared_absence").check("xxx", fetcher=fetcher)

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["control_probe"] == "control_not_issued"
    assert detection.detail["error_class"] == ERROR_UNAVAILABLE
    assert len(fetcher.calls) == 1, "no control request may be sent"


# ------------------------------------------- a blocked answer is never absence


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answer",
    [blocked(), transport_failure(), response(status=429), response(status=500)],
)
async def test_a_blocked_real_answer_never_becomes_an_absence(answer: FetchResult) -> None:
    """The probe does not create a negative finding out of a failure to check."""
    fetcher = ScriptedFetcher(answer)

    detection = await indicator().check("alice", fetcher=fetcher)

    assert detection.state is not FindingState.NOT_FOUND
    assert detection.detail.get("control_probe") is None
    assert len(fetcher.calls) == 1, "a blocked answer needs no control"


@pytest.mark.asyncio
async def test_a_control_that_is_blocked_never_confirms_an_absence() -> None:
    """The dangerous pair: a shape match beside a control that was refused."""
    fetcher = ScriptedFetcher(absent(INDICATOR_ABSENT), blocked())

    detection = await indicator().check("alice", fetcher=fetcher)

    assert detection.state is not FindingState.NOT_FOUND


# ------------------------------------------- the probe runs where it is needed


@pytest.mark.asyncio
async def test_no_control_is_issued_for_a_hit() -> None:
    """A hit rests on the platform naming the handle; no absence is involved."""
    fetcher = ScriptedFetcher(json_response({"login": "alice", "id": 1}))

    detection = await indicator().check("alice", fetcher=fetcher)

    assert detection.state is FindingState.FOUND
    assert len(fetcher.calls) == 1
    assert "control_probe" not in detection.detail


@pytest.mark.asyncio
async def test_no_control_is_issued_for_an_answer_that_is_already_unknown() -> None:
    """A shape that is not the capture is already UNKNOWN; nothing to calibrate."""
    fetcher = ScriptedFetcher(reworded(INDICATOR_ABSENT))

    detection = await indicator().check("alice", fetcher=fetcher)

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "absent_shape_unverified"
    assert len(fetcher.calls) == 1


@pytest.mark.asyncio
async def test_one_control_covers_a_platform_for_the_whole_run() -> None:
    """The second absence in a run reuses the first control instead of re-asking."""
    fetcher = ScriptedFetcher(
        absent(INDICATOR_ABSENT), absent(INDICATOR_ABSENT), absent(INDICATOR_ABSENT)
    )
    probe = ControlProbe(fetcher)

    first = await indicator().check("alice", fetcher=fetcher, probe=probe)
    second = await indicator().check("bob", fetcher=fetcher, probe=probe)

    assert len(fetcher.calls) == 3, fetcher.calls
    assert probe.issued == ("shared_absence",)
    assert first.state is FindingState.NOT_FOUND
    assert second.state is FindingState.NOT_FOUND
    assert first.detail["control_handle"] == second.detail["control_handle"]
    assert second.detail["signals_agreed"] == [SIGNAL_PLATFORM, SIGNAL_CONTROL]


@pytest.mark.asyncio
async def test_the_runner_shares_one_control_across_a_batch() -> None:
    """A batch is one run: the platform's control is issued once for it."""
    fetcher = ScriptedFetcher(
        absent(INDICATOR_ABSENT), absent(INDICATOR_ABSENT), absent(INDICATOR_ABSENT)
    )
    runner = CollectorRunner(fetcher=fetcher, registry=CollectorRegistry([INDICATOR]))

    first = await runner.check("shared_absence", "alice")
    second = await runner.check("shared_absence", "bob")

    assert len(fetcher.calls) == 3, fetcher.calls
    assert first.state is FindingState.NOT_FOUND
    assert second.state is FindingState.NOT_FOUND
    assert second.detail["control_probe"] == "agrees"


# ----------------------------------------------------------- the handle itself


def test_the_control_handle_is_accepted_by_every_catalog_platform() -> None:
    """A handle the platform would reject would make the probe answer nothing."""
    for platform in PLATFORMS:
        generated = control_handle(platform, taken="alice", rng=random.Random(11))
        assert generated is not None, platform.name
        assert re.fullmatch(platform.handle_pattern, generated), platform.name
        assert generated.startswith("zzq")
        assert generated != "alice"
        assert re.fullmatch(r"[a-z0-9]+", generated), "keep the alphabet every pattern accepts"


def test_the_control_handle_is_deterministic_under_a_seed() -> None:
    """Two runs with the same seed ask the same question; that is what a test needs."""
    platform = INDICATOR
    first = control_handle(platform, rng=random.Random(4))
    second = control_handle(platform, rng=random.Random(4))
    third = control_handle(platform, rng=random.Random(5))

    assert first == second
    assert first != third


def test_the_control_handle_avoids_the_target_it_calibrates() -> None:
    """The control is never the identifier under test."""
    platform = INDICATOR
    taken = "zzq" + "a" * 9

    assert control_handle(platform, taken=taken, rng=random.Random(3)) != taken


# -------------------------------------------------------------- the vocabulary


def test_the_verdict_vocabulary_is_closed() -> None:
    """A verdict outside the documented set would be an unrecorded outcome."""
    assert len(CONTROL_VERDICTS) == len(set(CONTROL_VERDICTS))
    assert set(CONTROL_VERDICTS) == {
        "agrees",
        "signature_stale",
        "control_read_as_an_account",
        "control_blocked",
        "control_unavailable",
        "control_not_issued",
    }
    assert ERROR_DISAGREES in ERROR_CLASSES
    assert ERROR_UNAVAILABLE in ERROR_CLASSES


def test_calibrate_leaves_a_non_absence_alone() -> None:
    """A hit or an unknown is returned as it was: there is nothing to calibrate."""
    hit = Detection(
        state=FindingState.FOUND,
        verification=VerificationStatus.VERIFIED,
        confidence=0.95,
        evidence="The platform's own record names the handle.",
    )

    assert calibrate(hit, None, control_handle=None) is hit


# --------------------------------------------------- the engine applies it too


def task_for(platform: str, value: str = "alice") -> TaskSpec:
    """A task spec for one catalog platform, as the engine would build it."""
    catalog = platform_by_name(platform)
    assert catalog is not None
    return TaskSpec(
        index=0,
        target=TargetView(id=1, kind=TargetKind.USERNAME.value, value=value),
        source=SourceSpec(
            name=platform,
            host=catalog.base_url.split("//", 1)[-1],
            url_template=catalog.api_template,
            category=catalog.category,
            base_url=catalog.base_url,
        ),
    )


class ManagerAnswering:
    """A request manager stand-in: answers each URL from a map, else the default."""

    def __init__(self, default: FetchResult, overrides: dict[str, FetchResult] | None = None):
        self._default = default
        self._overrides = dict(overrides or {})
        self.urls: list[str] = []

    async def fetch(self, url: str, *, label: str = "") -> FetchResult:
        self.urls.append(url)
        for fragment, answer in self._overrides.items():
            if fragment in url:
                return replace(answer, url=url)
        return replace(self._default, url=url)


async def investigation_with_target(database: Database, value: str = "alice") -> tuple[str, int]:
    """An investigation and the target id the worker's task points at."""
    async with database.transaction() as session:
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(kind=TargetKind.USERNAME, value=value)]
        )
        return investigation.id, investigation.targets[0].id


@pytest.mark.asyncio
async def test_the_engine_records_which_signals_agreed(db: Database) -> None:
    """A run's stored finding carries both signals, not just the captured one."""
    investigation_id, target_id = await investigation_with_target(db)
    manager = ManagerAnswering(absent(VERIFIED_ABSENT))
    worker = SourceWorker(
        request_manager=manager,  # type: ignore[arg-type]
        database=db,
        collectors=CollectorRegistry.default(),
    )
    task = task_for(VERIFIED_ABSENT)
    task = replace(task, target=TargetView(id=target_id, kind="username", value="alice"))

    outcome = await worker.execute(task, investigation_id=investigation_id)

    assert outcome.state is FindingState.NOT_FOUND
    assert outcome.signals == (SIGNAL_PLATFORM, SIGNAL_CONTROL)
    assert SIGNAL_CONTROL in (outcome.evidence or "")
    assert len(manager.urls) == 2
    assert "zzq" in manager.urls[1]

    async with db.transaction() as session:
        finding = await session.scalar(
            select(EngineTask).where(EngineTask.investigation_id == investigation_id)
        )
    assert finding is not None


@pytest.mark.asyncio
async def test_the_engine_withdraws_an_absence_the_control_does_not_confirm(db: Database) -> None:
    """Through the engine, a stale control ends as UNKNOWN with its reason stored."""
    investigation_id, target_id = await investigation_with_target(db)
    manager = ManagerAnswering(
        absent(VERIFIED_ABSENT), overrides={"zzq": reworded(VERIFIED_ABSENT)}
    )
    worker = SourceWorker(
        request_manager=manager,  # type: ignore[arg-type]
        database=db,
        collectors=CollectorRegistry.default(),
    )
    task = task_for(VERIFIED_ABSENT)
    task = replace(task, target=TargetView(id=target_id, kind="username", value="alice"))

    outcome = await worker.execute(task, investigation_id=investigation_id)

    assert outcome.state is FindingState.UNKNOWN
    assert outcome.verification is VerificationStatus.INCONCLUSIVE
    assert outcome.confidence is None
    assert outcome.signals == (SIGNAL_PLATFORM,)
    assert "not as an absence" in (outcome.evidence or "")
