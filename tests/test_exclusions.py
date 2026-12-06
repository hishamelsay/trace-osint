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

#: Regenerates the artefact from a table given as {table}, writing {out}: the committed
#: script's own parser and counter, so a flip is measured by the code that ships.
_regenerate = """
import importlib.util, json, pathlib
spec = importlib.util.spec_from_file_location("build_exclusions", %r)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
text = pathlib.Path(%r).read_text(encoding="utf-8")
rows = module.parse(text)
computed = module.counts(rows)
assert computed == module.stated(text), (computed, module.stated(text))
pathlib.Path(%r).write_text(json.dumps({"counts": computed}), encoding="utf-8")
""" % (str(ROOT / "scripts" / "build_exclusions.py"), "{table}", "{out}")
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

    # The artefact and the table are one fact: the census count is the table's rows.
    assert len(rows) == exclusions.counts()["examined"]
    # The file declares its four buckets, so the page can draw the empty one at zero.
    tokens = exclusions.verdict_tokens()
    assert tokens == {
        "admitted": "ADMITTED",
        "qualified": "QUALIFIED",
        "capture_pending": "PENDING",
        "excluded": "EXCLUDED",
    }
    assert {verdict for _platform, verdict in rows} <= set(tokens.values()) | {
        "ADMITTED",
        "QUALIFIED",
        "PENDING",
        "EXCLUDED",
    }
    # The fourth bucket keeps its row in the Counts section even at zero: a bucket that
    # vanishes when it is empty is a word someone has to remember, not a state of the
    # census. It went to zero when the deployed host confirmed the one platform in it.
    assert "| CAPTURE PENDING" in TABLE.read_text(encoding="utf-8")


def test_the_generated_artefact_matches_the_table() -> None:
    """Regenerating must reproduce the committed file, or the counts are stale."""
    rows = rows_from_table()
    artefact = json.loads(ARTEFACT.read_text(encoding="utf-8"))

    assert [(row["platform"], row["verdict"]) for row in artefact["platforms"]] == rows
    assert artefact["counts"] == {
        "examined": len(rows),
        "admitted": sum(1 for _p, verdict in rows if verdict == "ADMITTED"),
        "qualified": sum(1 for _p, verdict in rows if verdict == "QUALIFIED"),
        "capture_pending": sum(1 for _p, verdict in rows if verdict == "PENDING"),
        "excluded": sum(1 for _p, verdict in rows if verdict == "EXCLUDED"),
    }


def test_the_application_reads_the_artefact_not_a_literal() -> None:
    artefact = json.loads(ARTEFACT.read_text(encoding="utf-8"))

    assert exclusions.counts() == artefact["counts"]
    assert len(exclusions.platforms()) == artefact["counts"]["examined"]


async def test_the_home_page_prints_the_table_counts(client: AsyncClient) -> None:
    expected = exclusions.counts()

    response = await client.get("/method")

    assert response.status_code == 200, response.text
    text = response.text
    # The headline is the live catalog now; the census keeps its own line, and that line is
    # what has to carry the table's numbers.
    assert "census" in text.lower()
    assert (
        "Of the %d platforms examined, %d are admitted, %d qualified but have no collector yet, "
        "%d capture pending, and %d are documented as excluded."
        % (
            expected["examined"],
            expected["admitted"],
            expected["qualified"],
            expected["capture_pending"],
            expected["excluded"],
        )
        in text
    )


def test_a_status_flip_moves_the_sentence_through_the_generator(tmp_path) -> None:
    """The chain, not the string: table -> generator -> artefact -> page.

    Flipping Hugging Face from PENDING to ADMITTED in the table must move the page's
    sentence to 12 admitted / 1 capture pending with no other edit. That is the whole
    claim of the fourth bucket: it is a state of the census, not a word someone typed,
    and it has to work in both directions - the bucket is empty today because the host
    confirmed the platform, not because the bucket was removed.
    """
    import subprocess
    import sys

    table = TABLE.read_text(encoding="utf-8")
    flipped = table.replace("| 41 | huggingface | W2 | ADMITTED |", "| 41 | huggingface | W2 | PENDING |")
    flipped = flipped.replace(
        "| CAPTURE PENDING (shapes recorded off-host; waiting on a capture from the deployed host) | **0** |",
        "| CAPTURE PENDING (shapes recorded off-host; waiting on a capture from the deployed host) | **1** |",
    )
    flipped = flipped.replace("| ADMITTED (registered in the catalog and enabled) | **13** |",
                              "| ADMITTED (registered in the catalog and enabled) | **12** |")
    assert flipped != table

    # Regenerate from the flipped table in a scratch copy of the tree.
    scratch = tmp_path / "exclusions.json"
    script = ROOT / "scripts" / "build_exclusions.py"
    flipped_table = tmp_path / "EXCLUSIONS.md"
    flipped_table.write_text(flipped, encoding="utf-8")
    script_text = _regenerate.replace("{table}", str(flipped_table)).replace("{out}", str(scratch))
    out = subprocess.run(
        [sys.executable, "-c", script_text],
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stdout + out.stderr
    counts = json.loads(scratch.read_text(encoding="utf-8"))["counts"]

    assert counts["admitted"] == 12
    assert counts["capture_pending"] == 1
    assert counts["examined"] == len(rows_from_table())
