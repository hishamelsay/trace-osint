"""The export: one body, two files, and a hash that ties them (2026-12-05).

Held here: the JSON is canonical, the hash in the header is the hash of the bytes, the
audit entry is written before the file is returned, an unfinished run is refused rather
than reported, and a deleted investigation exports its log instead of an empty report.
"""

from __future__ import annotations

import hashlib
import json

import pytest
from httpx import AsyncClient

from app.db.repositories import AuditRepository
from app.db.session import Database
from app.results.export import DISCLAIMER, build_body, canonical_json
from tests.test_scan_adapter import finished_scan


def test_the_body_is_canonical_so_the_same_run_hashes_the_same_way() -> None:
    """Sorted keys, fixed separators, one trailing newline: the bytes do not drift."""
    first = canonical_json({"b": 1, "a": {"y": 2, "x": [1, 2]}})
    second = canonical_json({"a": {"x": [1, 2], "y": 2}, "b": 1})

    assert first == second
    assert first.endswith(b"\n")
    assert b'"a"' in first and first.index(b'"a"') < first.index(b'"b"')


def test_the_body_carries_its_own_provenance_and_the_disclaimer() -> None:
    """A reader with only the file can say how it was made and what it does not claim."""
    body = build_body(
        {"id": "inv_1"},
        progress=None,
        plan={"skipped_pairs": 3, "not_asked_targets": 1},
        exported_at="2026-12-05T18:00:00Z",
        exported_by="operator",
        app_version="0.1",
        schema_head="0009_investigation_consent",
    )

    assert body["export"]["schema_head"] == "0009_investigation_consent"
    assert body["export"]["exported_by"] == "operator"
    assert body["not_checked"] == {
        "skipped_pairs": 3,
        "not_asked_targets": 1,
        "plan_available": True,
    }
    assert body["disclaimer"] == DISCLAIMER


async def test_the_json_export_is_the_body_and_the_header_is_its_hash(
    client: AsyncClient, db: Database
) -> None:
    """The file is the canonical body; the hash in the header recomputes from it."""
    investigation_id = await finished_scan(db)

    response = await client.get("/api/investigations/%s/export" % investigation_id)

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert "attachment" in response.headers["content-disposition"]
    digest = response.headers["x-export-sha256"]
    assert digest == hashlib.sha256(response.content).hexdigest()
    body = json.loads(response.content)
    assert body["investigation"]["id"] == investigation_id
    assert len(body["investigation"]["findings"]) == 2
    assert body["export"]["format"] == "json"


async def test_the_export_is_recorded_before_the_file_is_handed_over(
    client: AsyncClient, db: Database
) -> None:
    """The entry names the format and the hash, and it exists after one export."""
    investigation_id = await finished_scan(db)

    response = await client.get("/api/investigations/%s/export" % investigation_id)
    digest = response.headers["x-export-sha256"]

    async with db.transaction() as session:
        entry = await AuditRepository(session).latest_for_action(
            investigation_id, "investigation.exported"
        )
    assert entry is not None
    assert entry.detail["format"] == "json"
    assert entry.detail["sha256"] == digest
    assert digest in entry.summary
    assert str(entry.detail["byte_size"]) in entry.summary


async def test_the_pdf_is_a_pdf_and_is_hashed_the_same_way(client: AsyncClient, db: Database) -> None:
    """A real PDF comes back, and its own hash is what the entry records."""
    investigation_id = await finished_scan(db)

    response = await client.get("/api/investigations/%s/export?format=pdf" % investigation_id)

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/pdf")
    assert response.content.startswith(b"%PDF")
    assert len(response.content) > 2000
    digest = response.headers["x-export-sha256"]
    assert digest == hashlib.sha256(response.content).hexdigest()
    async with db.transaction() as session:
        entry = await AuditRepository(session).latest_for_action(
            investigation_id, "investigation.exported"
        )
    assert entry is not None
    assert entry.detail["format"] == "pdf"
    assert entry.detail["sha256"] == digest


@pytest.mark.parametrize("status", ["pending", "running"])
async def test_a_run_that_has_not_finished_is_refused(client: AsyncClient, status: str) -> None:
    """A report of a run that is still asking would be a snapshot pretending to be a result."""
    created = await client.post("/api/investigations", json={"targets": [{"kind": "username", "value": "octocat"}]})
    assert created.status_code == 201, created.text

    response = await client.get("/api/investigations/%s/export" % created.json()["id"])

    assert response.status_code == 409
    assert "has not finished" in response.json()["error"]["message"]


async def test_an_unknown_investigation_is_not_found(client: AsyncClient) -> None:
    """No run, no file."""
    response = await client.get("/api/investigations/inv_nope/export")

    assert response.status_code == 404


async def test_an_unknown_format_is_refused_with_the_options(client: AsyncClient, db: Database) -> None:
    """The three formats are the whole list, and the refusal says so."""
    investigation_id = await finished_scan(db)

    response = await client.get("/api/investigations/%s/export?format=docx" % investigation_id)

    assert response.status_code == 400
    assert "json, pdf or html" in response.json()["error"]["message"]
    assert response.json()["error"]["details"]["allowed"] == ["json", "pdf", "html"]


async def test_an_unknown_language_is_refused_with_the_options(client: AsyncClient, db: Database) -> None:
    """The report exists in two editions; a third is refused rather than guessed at."""
    investigation_id = await finished_scan(db)

    response = await client.get("/api/investigations/%s/export?format=pdf&lang=fr" % investigation_id)

    assert response.status_code == 400
    assert response.json()["error"]["details"]["allowed"] == ["en", "ar"]


async def test_a_deleted_investigation_exports_its_log_and_refuses_a_pdf(
    client: AsyncClient, db: Database
) -> None:
    """The rows are gone, the record is not: JSON gives the log, PDF says why it cannot."""
    investigation_id = await finished_scan(db)
    deleted = await client.delete("/api/investigations/%s" % investigation_id)
    assert deleted.status_code in (200, 204), deleted.text

    as_json = await client.get("/api/investigations/%s/export" % investigation_id)
    assert as_json.status_code == 200, as_json.text
    body = json.loads(as_json.content)
    assert body["investigation"] is None
    assert body["audit"]
    assert "deleted" in body["notice"]

    as_pdf = await client.get("/api/investigations/%s/export?format=pdf" % investigation_id)
    assert as_pdf.status_code == 400
    assert "audit log" in as_pdf.json()["error"]["message"]


def test_the_pdf_builder_never_prints_a_brace_placeholder() -> None:
    """A string with {name} must be formatted where it is used, or the text layer shows a brace."""
    import re
    from pathlib import Path

    from app.web.i18n.en import STRINGS

    source = Path("app/results/export.py").read_text()
    braced = {key for key, value in STRINGS.items() if isinstance(value, str) and re.search(r"\{[a-z_]+\}", value)}
    used = set(re.findall(r'strings\["([a-z_]+)"\]', source))

    unformatted = sorted(
        key for key in braced & used if not re.search(r'strings\["%s"\]\.format' % key, source)
    )
    assert unformatted == []
