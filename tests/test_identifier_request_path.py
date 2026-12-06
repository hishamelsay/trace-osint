"""The request an email check really sends, through the worker that sends it.

The Gravatar collector's own ``url_for`` hashes the address. The worker once built the
URL from the source spec instead, which URL-encodes the raw value, so the address went
out in clear and never matched a profile. The collector's unit tests passed because
they called the collector directly. These tests go through ``SourceWorker.execute``,
the path that runs in production, and read the URL it asked for.
"""

from __future__ import annotations

import hashlib

import pytest

from app.collectors.registry import ALL_PLATFORMS, CollectorRegistry
from app.core.states import FindingState
from app.engine.models import FetchResult, SourceSpec, TargetView, TaskSpec
from app.engine.worker import SourceWorker

ADDRESS = "Some.Person@Example.org"


class RecordingManager:
    def __init__(self, status: int) -> None:
        self.status = status
        self.urls: list[str] = []

    async def fetch(self, url: str, *, label: str = "") -> FetchResult:
        self.urls.append(url)
        return FetchResult(url=url, status=self.status, body=b"", headers={}, attempts=1, elapsed_seconds=0.0)


def _task(name: str, kind: str, value: str) -> TaskSpec:
    platform = next(p for p in ALL_PLATFORMS if p.name == name)
    source = SourceSpec(
        name=name,
        host=platform.base_url.split("//", 1)[-1],
        url_template=platform.api_template,
        category=platform.category,
        base_url=platform.base_url,
    )
    return TaskSpec(index=0, target=TargetView(id=1, kind=kind, value=value), source=source)


def _worker(manager: RecordingManager) -> tuple[SourceWorker, list]:
    worker = SourceWorker(
        request_manager=manager,  # type: ignore[arg-type]
        database=None,  # type: ignore[arg-type]
        collectors=CollectorRegistry.with_identifiers(),
    )
    persisted: list = []

    async def no_mark(*args, **kwargs) -> None:
        return None

    async def keep(task, investigation_id, outcome, result, operator="x") -> None:
        persisted.append(outcome)

    worker._mark_running = no_mark  # type: ignore[method-assign]
    worker._persist = keep  # type: ignore[method-assign]
    return worker, persisted


@pytest.mark.asyncio
async def test_an_email_check_requests_the_hash_and_never_the_address() -> None:
    manager = RecordingManager(status=200)
    worker, persisted = _worker(manager)

    await worker.execute(_task("gravatar", "email", ADDRESS), investigation_id="inv")

    assert len(manager.urls) == 1
    url = manager.urls[0]
    expected = hashlib.md5(ADDRESS.strip().lower().encode()).hexdigest()
    assert url.endswith(expected + "?d=404"), url
    for leak in (ADDRESS, ADDRESS.lower(), "%40", "@", "example.org"):
        assert leak not in url, f"the address leaked into the request URL: {url}"
    assert persisted[0].state is FindingState.FOUND


@pytest.mark.asyncio
async def test_a_username_check_still_uses_the_source_spec_url() -> None:
    manager = RecordingManager(status=404)
    worker, _ = _worker(manager)

    task = _task("github", "username", "octocat")
    await worker.execute(task, investigation_id="inv")

    # The first request is the check itself; a later one is the absence control probe.
    assert manager.urls[0] == task.source.url_for("octocat")
