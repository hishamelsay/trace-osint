"""One fact, one source: the platform counts the page prints and the table it comes from.

The home page used to hold its own counts while the exclusion table held the real
ones, so the page said 35 examined while the table said 88. These tests make that
impossible: the table is parsed, the generated artefact must equal it, and the page
must print what the artefact says.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from httpx import AsyncClient

from app.collectors import exclusions

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "docs" / "collectors" / "EXCLUSIONS.md"
ARTEFACT = ROOT / "phase3-evidence" / "exclusions.json"
ROW = re.compile(r"^\|\s*(\d+)\s*\|\s*([a-z0-9_.-]+)\s*\|\s*(W\d)\s*\|\s*([A-Z]+)\s*\|")


def rows_from_table() -> list[tuple[str, str]]:
    found = []
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        match = ROW.match(line)
        if match:
            found.append((match.group(2), match.group(4)))
    return found


def test_the_table_is_committed_and_parses() -> None:
    rows = rows_from_table()

    assert len(rows) == 88
    assert {verdict for _platform, verdict in rows} == {"ADMITTED", "QUALIFIED", "EXCLUDED"}


def test_the_generated_artefact_matches_the_table() -> None:
    """Regenerating must reproduce the committed file, or the counts are stale."""
    rows = rows_from_table()
    artefact = json.loads(ARTEFACT.read_text(encoding="utf-8"))

    assert [(row["platform"], row["verdict"]) for row in artefact["platforms"]] == rows
    assert artefact["counts"] == {
        "examined": len(rows),
        "admitted": sum(1 for _p, verdict in rows if verdict == "ADMITTED"),
        "qualified": sum(1 for _p, verdict in rows if verdict == "QUALIFIED"),
        "excluded": sum(1 for _p, verdict in rows if verdict == "EXCLUDED"),
    }


def test_the_application_reads_the_artefact_not_a_literal() -> None:
    artefact = json.loads(ARTEFACT.read_text(encoding="utf-8"))

    assert exclusions.counts() == artefact["counts"]
    assert len(exclusions.platforms()) == artefact["counts"]["examined"]


async def test_the_home_page_prints_the_table_counts(client: AsyncClient) -> None:
    expected = exclusions.counts()

    response = await client.get("/")

    assert response.status_code == 200, response.text
    text = response.text
    assert f"{expected['admitted']} admitted platforms - {expected['examined']} examined" in text
    assert (
        "Of the %d platforms examined, %d are admitted, %d qualified but have no collector yet, "
        "and %d are documented as excluded."
        % (
            expected["examined"],
            expected["admitted"],
            expected["qualified"],
            expected["excluded"],
        )
        in text
    )
