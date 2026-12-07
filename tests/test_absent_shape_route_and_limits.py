"""Phase 3.2.4: the route-404 capture, and the three limits it exposed.

The reviewer's residual risk: if a framework-wide route 404 has the same body as a
missing-account 404, the shape cannot tell an absence from a wrong URL. The capture
in ``phase3-evidence/phase324/`` answers that per platform, and the catalog now
carries the answer in ``absent_shape_shared_with_route``. These tests pin the flag
to the capture, pin what a shared shape produces, and cover the three other defects
the same review found: a deeply nested body raising out of ``interpret()``, a
classification failure leaving the durable row in ``running``, and a collector with
no kind concept.
"""

from __future__ import annotations

from dataclasses import replace

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from app.collectors import PLATFORMS, UsernameCollector, platform_by_name
from app.collectors.detection import CONFIDENCE_INDICATOR, _json_leaves, interpret
from app.collectors.registry import CollectorRegistry
from app.core.states import FindingState, TargetKind, VerificationStatus
from app.db.models import EngineTask
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.models import SourceSpec, TargetView, TaskSpec, TaskStatus
from app.engine.worker import SourceWorker
from tests.capture_fixtures import has, observed, observed_body
from tests.collectors_shared import collector, response

CAPTURE = Path(__file__).resolve().parents[1] / "phase3-evidence" / "phase34" / "route-404-capture.json"
DOCUMENTED = tuple(
    platform
    for platform in PLATFORMS
    if platform.absent_content_types and platform.absent_body_fields
)


def leaves_of(body: str) -> dict[str, str] | None:
    try:
        return _json_leaves(json.loads(body))
    except json.JSONDecodeError:
        return None


# ---------------------------------------------------------- the capture itself


def test_the_route_404_flag_is_the_capture() -> None:
    """The catalog says a shape is shared only where the capture shows it is."""
    rows = {row["platform"]: row for row in json.loads(CAPTURE.read_text())["rows"]}

    for platform in DOCUMENTED:
        row = rows[platform.name]
        account = leaves_of(row["absent_account"]["body"] or "")
        route = leaves_of(row["absent_route"]["body"] or "")
        shared = account is not None and account == route
        assert platform.absent_shape_shared_with_route is shared, platform.name


def test_the_capture_compared_both_answers_on_the_same_host() -> None:
    from urllib.parse import urlsplit

    rows = json.loads(CAPTURE.read_text())["rows"]
    # The capture holds github's row too: it is the record of why the JSON API's 404
    # could not be read as an absence, kept after github moved to the status shape. The
    # comparison is over the platforms that still declare a body shape.
    documented = {platform.name for platform in DOCUMENTED}
    rows = [row for row in rows if row["platform"] in documented]
    assert len(rows) == len(DOCUMENTED)
    for row in rows:
        assert row["absent_account"]["status"] == 404
        account_host = urlsplit(row["absent_account"]["url"]).hostname
        route_host = urlsplit(row["absent_route"]["url"]).hostname
        assert account_host == route_host


# ------------------------------------------------- what a shared shape produces


#: A platform that declares a shared absence shape. No catalog entry declares one now -
#: GitHub was the last, and it is status-only - so the rule is exercised on a platform
#: built from codeberg's captured 404 with the flag set. Leaving the parametrisation
#: empty would have silently stopped covering the rule.
SHARED = replace(
    platform_by_name("codeberg"),
    name="shared_absence",
    absent_shape_shared_with_route=True,
)


def test_a_shared_shape_is_an_indicator_not_a_verified_absence() -> None:
    """Same body for a route 404 means the answer cannot prove an absence."""
    detection = UsernameCollector(SHARED).interpret("alice", observed("codeberg", "absent"))

    assert detection.state is FindingState.NOT_FOUND
    assert detection.verification is VerificationStatus.INDICATOR
    assert detection.confidence == 0.5
    assert detection.detail["absence"].endswith("_shared_with_route")
    assert "route that does not exist" in detection.evidence
    assert "not a verified absence" in detection.evidence


@pytest.mark.parametrize(
    "name", [p.name for p in DOCUMENTED if not p.absent_shape_shared_with_route]
)
def test_a_distinct_route_404_keeps_the_verified_absence(name: str) -> None:
    detection = collector(name).interpret("alice", observed(name, "absent"))

    assert detection.state is FindingState.NOT_FOUND
    assert detection.verification is VerificationStatus.VERIFIED
    assert detection.confidence == 0.9


# ------------------------------------------------------------ the three limits


def nested(depth: int) -> bytes:
    """A body nested `depth` levels deep, written as bytes.

    Built by concatenation rather than by json.dumps: the point of the test is a body
    the interpreter has to bound, and encoding a 2000-level dict recurses in the
    standard library before the code under test ever sees it.
    """
    return b'{"a":' * depth + b'"leaf"' + b"}" * depth


def test_a_deeply_nested_404_body_is_unknown_and_does_not_raise() -> None:
    result = response(
        status=404, body=nested(2000), headers={"content-type": "application/json"}
    )

    detection = collector("lichess").interpret("alice", result)

    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "absent_shape_unverified"


def test_a_deeply_nested_200_body_is_unknown_and_does_not_raise() -> None:
    result = response(status=200, body=nested(2000), headers={"content-type": "application/json"})

    detection = collector("github").interpret("alice", result)

    assert detection.state is FindingState.UNKNOWN


@pytest.mark.asyncio
async def test_a_classification_failure_does_not_leave_the_task_running(db: Database) -> None:
    """A raise after the response must end the row, not strand it in `running`."""

    class Exploding:
        def normalise(self, handle: str) -> str:
            return handle

        def interpret(self, handle: str, result: Any) -> Any:
            raise RuntimeError("boom")

    class Registry:
        def get(self, name: str) -> Exploding:
            return Exploding()

        def supports_kind(self, name: str, kind: str) -> bool:
            return True

    class OneResponse:
        async def fetch(self, url: str, *, label: str = ""):  # type: ignore[no-untyped-def]
            return response(status=200, body=b'{"login": "alice"}')

    worker = SourceWorker(
        request_manager=OneResponse(),  # type: ignore[arg-type]
        database=db,
        collectors=Registry(),  # type: ignore[arg-type]
    )
    async with db.transaction() as session:
        investigation = await InvestigationRepository(session).create(
            [TargetSpec(kind=TargetKind.USERNAME, value="alice")]
        )
        investigation_id = investigation.id
        target_id = investigation.targets[0].id

    task = TaskSpec(
        index=0,
        target=TargetView(id=target_id, kind=TargetKind.USERNAME.value, value="alice"),
        source=SourceSpec(
            name="github",
            host="api.github.com",
            url_template="https://api.github.com/users/{value}",
            category="code_hosting",
        ),
    )
    outcome = await worker.execute(task, investigation_id=investigation_id)

    assert outcome.status is TaskStatus.FAILED
    assert outcome.state is FindingState.ERROR
    assert outcome.error == "classification failed: RuntimeError"
    assert "boom" not in (outcome.error or "")
    assert "could not classify" in (outcome.evidence or "")

    async with db.transaction() as session:
        rows = (
            await session.scalars(
                select(EngineTask).where(EngineTask.investigation_id == investigation_id)
            )
        ).all()
    assert len(rows) == 1
    assert rows[0].status == TaskStatus.FAILED.value
    assert rows[0].finished_at is not None


@pytest.mark.asyncio
async def test_a_collector_refuses_a_kind_it_cannot_check() -> None:
    """No request is made for a phone number, even without a plus."""
    calls: list[str] = []

    class Recording:
        async def fetch(self, url: str, *, label: str = ""):  # type: ignore[no-untyped-def]
            calls.append(url)
            return response(status=200, body=b"{}")

    with pytest.raises(ValueError, match="cannot check a phone target"):
        await collector("github").check("201001234567", fetcher=Recording(), kind="phone")

    assert calls == []


def test_the_check_default_stays_a_username() -> None:
    """The guard does not change the existing username path."""
    assert CollectorRegistry.default().require("github").supported_target_kinds == ("username",)
    assert has("github", "absent")
    assert observed_body("github", "absent")


# ------------------------------------------- an absence status that is not 404


def _status_platform(**overrides: object):
    """A platform whose absence is a 400, as codeforces and bluesky answer."""
    from app.collectors.models import Platform

    fields = dict(
        name="rejects-with-400",
        category="developer",
        api_template="https://api.example.test/users/{value}",
        profile_template="https://example.test/{value}",
        base_url="https://api.example.test",
        detection="json_object",
        identifier_field="username",
        absent_http_statuses=(400,),
        absent_content_types=("application/json",),
        absent_body_fields=(("error", r"handle not found"),),
        handle_pattern=r"^[A-Za-z0-9_]{1,30}$",
        policy_url="https://example.test/terms",
        policy_note="Documented public lookup.",
        rate_limit_note="Throttled per client.",
    )
    fields.update(overrides)
    return Platform(**fields)  # type: ignore[arg-type]


def test_a_declared_400_is_an_absence_only_in_the_platforms_shape() -> None:
    """codeforces and bluesky reject an unknown handle with 400, not 404.

    The status has to be declared, and the body still has to match: a 400 with
    somebody else's body is not an absence.
    """
    from app.collectors.detection import interpret
    from app.core.states import FindingState
    from tests.collectors_shared import response

    platform = _status_platform()
    declared = interpret(
        platform,
        "nobody",
        response(
            status=400,
            body=b'{"error": "handle not found"}',
            headers={"content-type": "application/json"},
        ),
    )
    assert declared.state is FindingState.NOT_FOUND
    assert declared.detail["absence"] == "documented_404_body"

    foreign = interpret(
        platform,
        "nobody",
        response(
            status=400,
            body=b'{"error": "bad request syntax"}',
            headers={"content-type": "application/json"},
        ),
    )
    assert foreign.state is FindingState.UNKNOWN


def test_a_404_is_not_an_absence_when_the_platform_declares_400() -> None:
    """The declared set is what counts: an undeclared status is not read as absence."""
    from app.collectors.detection import interpret
    from app.core.states import FindingState
    from tests.collectors_shared import response

    detection = interpret(
        _status_platform(),
        "nobody",
        response(
            status=404,
            body=b'{"error": "handle not found"}',
            headers={"content-type": "application/json"},
        ),
    )
    assert detection.state is FindingState.UNKNOWN
    assert detection.detail["error_class"] == "unexpected_status"


def test_a_non_404_absence_status_has_to_be_the_one_its_capture_recorded() -> None:
    """404 is the default, and a platform that reads another status says so with evidence.

    Every platform but TikTok declares 404 as its absence. TikTok's oembed endpoint answers
    400 for a handle nobody holds, so 400 is what its declared set holds - and the status
    has to appear in the capture the declaration names, because a bare status is only a
    signal when a recorded pair shows the platform using it that way.
    """
    from app.collectors import PLATFORMS

    # An empty set is a platform that never reads a status as an absence at all, which
    # is a different claim and is covered by its own shape's tests.
    others = {
        platform.name: platform.absent_http_statuses
        for platform in PLATFORMS
        if platform.absent_http_statuses and platform.absent_http_statuses != (404,)
    }
    assert set(others) == {"tiktok"}, others
    for platform in PLATFORMS:
        for status in platform.absent_http_statuses:
            if status != 404:
                assert str(status) in platform.status_discriminator_capture, platform.name


def test_the_page_shape_is_refused_and_a_page_records_nothing() -> None:
    """The page branch was right on type and wrong on content.

    ``handle.casefold() in body`` reported FOUND for a page saying "alice does not
    exist", and matched "al" inside any word. The shape is refused when a platform is
    built, and a platform built around the model records nothing from a page.
    """
    with pytest.raises(ValueError, match="does not support"):
        dataclasses.replace(PLATFORMS[0], detection="page")

    platform = dataclasses.replace(PLATFORMS[0], detection="json_object")
    object.__setattr__(platform, "detection", "page")
    detection = interpret(
        platform, "alice", response(body=b"<html><body>Sorry, alice does not exist.</body></html>")
    )
    assert detection.state is FindingState.UNKNOWN
    assert detection.confidence is None
    assert detection.detail["error_class"] == "page_shape_unverified"
    assert "cannot tell an account that exists" in detection.evidence
