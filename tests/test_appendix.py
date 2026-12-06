"""The report appendix: every source, what it answered, and the ones never asked.

The appendix is what makes the limitations section real. These tests pin that a
source the run never touched still appears, that a source that is in the catalog
but not admitted says so, and that a source which has rows but is no longer in the
catalog is not silently dropped.
"""

from __future__ import annotations

import pytest

from app.results.appendix import APPENDIX_STATES, AppendixRow, build_appendix, summarise

CATALOG = [
    {"name": "github", "category": "code_hosting", "enabled": True},
    {"name": "mastodon", "category": "social", "enabled": True},
    {"name": "reddit", "category": "social", "enabled": False},
]


def test_every_catalog_source_appears_whether_or_not_it_was_asked() -> None:
    """A reader asking "what did you ask" must see the ones that were never asked."""
    rows = build_appendix(
        task_rows=[
            {"source": "github", "category": "code_hosting", "status": "completed", "finding_state": "FOUND"},
        ],
        catalog=CATALOG,
    )

    by_source = {row.source: row for row in rows}
    assert set(by_source) == {"github", "mastodon", "reddit"}
    assert by_source["github"].state == "answered"
    assert by_source["mastodon"].state == "not_asked"
    assert by_source["mastodon"].checks == 0


def test_a_platform_that_is_not_admitted_says_so() -> None:
    """Disabled is its own state: no run asks it, and the appendix says why."""
    rows = build_appendix(task_rows=[], catalog=CATALOG)

    reddit = next(row for row in rows if row.source == "reddit")
    assert reddit.state == "disabled"
    assert "not admitted" in reddit.reason


def test_a_check_that_gave_no_answer_is_not_reported_as_an_answer() -> None:
    """UNKNOWN, RATE_LIMITED and ERROR are not findings, so the source gave no answer."""
    for finding_state in ("UNKNOWN", "RATE_LIMITED", "ERROR"):
        rows = build_appendix(
            task_rows=[
                {
                    "source": "github",
                    "category": "code_hosting",
                    "status": "completed",
                    "finding_state": finding_state,
                }
            ],
            catalog=CATALOG,
        )
        assert next(row for row in rows if row.source == "github").state == "no_answer"


def test_a_check_that_did_not_complete_is_a_failure() -> None:
    """A cancelled or interrupted check is not the platform declining to answer."""
    rows = build_appendix(
        task_rows=[
            {"source": "github", "category": "code_hosting", "status": "cancelled", "finding_state": None}
        ],
        catalog=CATALOG,
    )

    assert next(row for row in rows if row.source == "github").state == "failed"


def test_a_source_with_rows_that_left_the_catalog_still_appears() -> None:
    """Dropping it would hide a platform the run really did ask."""
    rows = build_appendix(
        task_rows=[
            {"source": "old_platform", "category": "social", "status": "completed", "finding_state": "FOUND"}
        ],
        catalog=CATALOG,
    )

    assert any(row.source == "old_platform" and row.state == "answered" for row in rows)


def test_every_row_carries_the_states_it_saw() -> None:
    """A source that answered one handle and gave no answer on another says both."""
    rows = build_appendix(
        task_rows=[
            {"source": "github", "category": "code_hosting", "status": "completed", "finding_state": "FOUND"},
            {"source": "github", "category": "code_hosting", "status": "completed", "finding_state": "UNKNOWN"},
        ],
        catalog=CATALOG,
    )

    github = next(row for row in rows if row.source == "github")
    assert github.state == "answered"
    assert github.checks == 2
    assert github.states == ("FOUND", "UNKNOWN")


def test_the_summary_counts_every_state() -> None:
    """The sentence above the appendix is derived from the rows, not typed twice."""
    rows = build_appendix(
        task_rows=[
            {"source": "github", "category": "code_hosting", "status": "completed", "finding_state": "FOUND"}
        ],
        catalog=CATALOG,
    )

    sentence = summarise(rows)

    assert "3 sources" in sentence
    assert "1 answered" in sentence
    assert "1 were not asked" in sentence
    assert "1 are not admitted" in sentence


def test_an_invented_appendix_state_is_refused() -> None:
    """The states are closed, so a report cannot print one nobody defined."""
    with pytest.raises(ValueError, match="not one of"):
        AppendixRow(source="github", category="x", state="probably", reason="", checks=0, states=())

    assert "not_asked" in APPENDIX_STATES


def test_the_rows_serialise_without_any_response_text() -> None:
    """Every value is a closed state or a name, so no platform text can reach a report."""
    rows = build_appendix(task_rows=[], catalog=CATALOG)

    payload = rows[0].to_dict()

    assert set(payload) == {"source", "category", "state", "reason", "checks", "states"}
    assert payload["state"] in APPENDIX_STATES


async def test_the_endpoint_names_every_catalog_source(client, app) -> None:  # type: ignore[no-untyped-def]
    """The appendix is served, and it lists the catalog even for a run that asked nothing."""
    created = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "username", "value": "octocat"}]},
    )
    assert created.status_code in (200, 201), created.text
    investigation_id = created.json()["id"]

    response = await client.get(f"/api/investigations/{investigation_id}/appendix")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] >= 1
    assert body["summary"].endswith("are not admitted.") or "sources in the appendix" in body["summary"]
    states = {row["state"] for row in body["items"]}
    assert states <= {"answered", "no_answer", "failed", "not_asked", "disabled"}


async def test_the_endpoint_is_a_404_for_a_run_that_does_not_exist(client) -> None:  # type: ignore[no-untyped-def]
    """A missing run gets the same refusal as every other read."""
    response = await client.get("/api/investigations/does-not-exist/appendix")

    assert response.status_code == 404
