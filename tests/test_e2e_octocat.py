"""The octocat run, end to end: twelve sources, twelve templates, twelve verdicts.

The demo defect survived 1500 tests because every one of them built sources from
catalog objects, so none of them ever went from a stored row through the registry
and the transport to a verdict. This module closes that hole, split in two so the
part that does not need the network runs on every test run:

* the deterministic half runs the real worker against the real registry rows with
  the network replaced by a transport that records the URL it is handed, and
  asserts every catalog platform is asked through its own API template. That is
  the assertion the defect would have failed;
* the live half contacts the real platforms and asserts the verdict per source for
  ``octocat`` (8 FOUND, 4 NOT_FOUND, nothing UNKNOWN, ERROR or RATE_LIMITED) and
  for a 14-character absent handle, which every platform should answer NOT_FOUND.
  It is skipped unless ``TRACE_LIVE_E2E=1`` is set, because a normal test run must
  not depend on the network or on somebody else's rate limit.

The absent handle is 14 characters on purpose: keybase caps handles at 16, and a
longer one comes back UNKNOWN for a reason that has nothing to do with the
account.

Run the live half with::

    TRACE_LIVE_E2E=1 .venv/bin/python -m pytest tests/test_e2e_octocat.py -k live -q
"""

from __future__ import annotations

import asyncio
import os
from collections import Counter
from typing import Mapping

import pytest
from sqlalchemy import select

from app.collectors.platforms import PLATFORMS, platform_by_name
from app.collectors.registry import ALL_PLATFORMS
from app.db.models import Target
from app.engine.models import TaskSpec, TargetView
from app.engine.request_manager import TransportResponse
from app.engine.timeout import Timeouts
from app.engine.worker import SourceWorker
from tests.engine_support import build_test_manager

#: The handle the demo used, and the one the verdicts below were recorded for.
HANDLE = "octocat"

#: An absent handle of 14 characters, inside every platform's length cap.
ABSENT_HANDLE = "tr4ce0s1ntzzzz"

#: The verdicts the live run produced for HANDLE: twelve answers, none of them UNKNOWN.
EXPECTED_FOUND = 8
EXPECTED_NOT_FOUND = 4
# The shipped username sources plus the verified-and-allowed ones that startup
# activates: a username run asks every source that answers for a handle.
EXPECTED_ANSWERS = 180

API = "/api/investigations"


class RecordingTransport:
    """A transport that records the URL it is handed and answers with an empty object."""

    def __init__(self) -> None:
        self.urls: list[str] = []

    async def fetch(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeouts: Timeouts,
        max_bytes: int,
    ) -> TransportResponse:
        self.urls.append(url)
        return TransportResponse(
            url=url,
            status=200,
            headers={"content-type": "application/json"},
            body=b"{}",
        )

    async def aclose(self) -> None:
        return None


def expected_url(name: str, handle: str = HANDLE) -> str:
    """The URL the catalog says this platform is asked at, built independently.

    The lookup is over the whole catalog, built-ins and imported definitions alike: a
    run asks both, so an imported platform is as much a source as a shipped one.
    """
    platform = next((item for item in ALL_PLATFORMS if item.name == name), None)
    assert platform is not None, name
    # A platform may declare a second template for its control probe; both are the
    # platform's own declared addresses, and the defect this test exists for is a
    # request built from the row's base URL instead of a declared template.
    templates = [platform.api_template]
    if getattr(platform, "probe_template", ""):
        templates.append(platform.probe_template)
    return tuple(_render(template, handle) for template in templates)


def _render(template: str, handle: str) -> str:
    if "{value}" in template:
        return template.replace("{value}", handle)
    separator = "&" if "?" in template else "?"
    return f"{template}{separator}q={handle}"


@pytest.mark.asyncio
async def test_every_catalog_source_is_asked_through_its_template(app, client, db, settings) -> None:
    """Stored rows in, template URLs at the transport out - the defect's own test."""
    registry = await app.state.engine._load_registry()
    # Registered sources include gravatar, which answers for email and is therefore
    # never planned for a username run: the plan below still has EXPECTED_ANSWERS pairs.
    assert len(registry.sources) == EXPECTED_ANSWERS + 1

    created = await client.post(
        API, json={"targets": [{"kind": "username", "value": HANDLE}]}
    )
    assert created.status_code == 201, created.text
    investigation_id = created.json()["id"]
    async with db.transaction() as session:
        target = (
            await session.execute(
                select(Target).where(Target.investigation_id == investigation_id)
            )
        ).scalars().first()
    assert target is not None

    recorder = RecordingTransport()
    manager = build_test_manager(
        settings=settings,
        hosts=tuple(spec.host for spec in registry.sources),
        allow_loopback=False,
        transport=recorder,
    )
    worker = SourceWorker(request_manager=manager, database=db)
    # Only the sources that declare they answer for a username: gravatar is registered
    # for email, and handing it a handle would be the defect this test exists to catch.
    from app.collectors.registry import CollectorRegistry

    collectors = CollectorRegistry.with_identifiers()
    asked = [
        spec for spec in registry.sources if collectors.supports_kind(spec.name, "username")
    ]
    assert len(asked) == EXPECTED_ANSWERS
    for index, spec in enumerate(asked):
        await worker.execute(
            TaskSpec(
                index=index,
                target=TargetView(id=target.id, kind="username", value=HANDLE),
                source=spec,
            ),
            investigation_id=investigation_id,
        )

    # One request per source, each at that source's own catalog template.
    assert len(recorder.urls) == EXPECTED_ANSWERS, recorder.urls
    # Two sources can live on one host (a built-in and an imported definition), so a
    # host maps to every name that owns it and the URL has to be one of their declared
    # templates. A URL built from a row's base URL matches none of them.
    by_host: dict[str, list[str]] = {}
    for spec in registry.sources:
        by_host.setdefault(spec.host, []).append(spec.name)
    for url in recorder.urls:
        host = url.split("//", 1)[1].split("/", 1)[0].split("?", 1)[0]
        names = by_host.get(host) or [
            name
            for owner, owned in by_host.items()
            if host.endswith(f".{owner}")
            for name in owned
        ]
        assert names, f"{url} was requested for a host no source owns"
        assert any(url in expected_url(name) for name in names), f"{host} was asked at {url}"
    assert "https://github.com/octocat" in recorder.urls

    # And no platform was asked at its base URL, which is the exact shape of the defect.
    base_urls = {platform.base_url for platform in PLATFORMS}
    assert not base_urls & set(recorder.urls), recorder.urls


def verdicts_by_source(detail: Mapping) -> dict[str, str]:
    """The state each source answered with, from one investigation detail."""
    verdicts: dict[str, str] = {}
    for finding in detail.get("findings") or []:
        source = finding.get("source") or {}
        name = source.get("name") if isinstance(source, Mapping) else None
        if name:
            verdicts[name] = finding.get("state")
    return verdicts


async def run_and_wait(client, handle: str, *, attempts: int = 90) -> dict:
    """Create one investigation, run it, and return the detail once it is terminal."""
    created = await client.post(API, json={"targets": [{"kind": "username", "value": handle}]})
    assert created.status_code == 201, created.text
    investigation_id = created.json()["id"]
    started = await client.post(f"{API}/{investigation_id}/run")
    assert started.status_code in (200, 202), started.text
    for _ in range(attempts):
        await asyncio.sleep(2)
        detail = (await client.get(f"{API}/{investigation_id}")).json()
        if detail.get("status") in {"completed", "failed", "cancelled", "partial"}:
            return detail
    raise AssertionError(f"the run for {handle!r} did not finish within the wait")


@pytest.mark.skipif(
    os.environ.get("TRACE_LIVE_E2E") != "1",
    reason="contacts the real platforms; set TRACE_LIVE_E2E=1 to run the live half",
)
@pytest.mark.asyncio
async def test_the_live_octocat_run_returns_the_recorded_verdicts(app, client) -> None:
    """Twelve real answers for octocat, and NOT_FOUND for an absent handle."""
    detail = await run_and_wait(client, HANDLE)
    verdicts = verdicts_by_source(detail)
    assert len(verdicts) == EXPECTED_ANSWERS, verdicts
    counts = Counter(verdicts.values())
    assert counts.get("FOUND") == EXPECTED_FOUND, verdicts
    assert counts.get("NOT_FOUND") == EXPECTED_NOT_FOUND, verdicts
    unreadable = {
        state: count
        for state, count in counts.items()
        if state in {"UNKNOWN", "ERROR", "RATE_LIMITED"}
    }
    assert not unreadable, f"the run did not read these answers: {verdicts}"

    absent = verdicts_by_source(await run_and_wait(client, ABSENT_HANDLE))
    assert len(absent) == EXPECTED_ANSWERS, absent
    not_absent = {name: state for name, state in absent.items() if state != "NOT_FOUND"}
    assert not not_absent, f"an absent handle was not reported absent: {not_absent}"
