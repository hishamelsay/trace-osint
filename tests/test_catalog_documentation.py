"""The catalog section is generated, and can be regenerated from a clone.

Round 7's reviewer could not rebuild the section from the repository: the script read
two files from a scratch directory, so the document could only be edited by hand. The
inputs are committed now, and this test fails if the committed section stops matching
what the script produces from them - which is what "generated" has to mean.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_catalog_section.py"
SECTION = ROOT / "phase3-evidence" / "phase36" / "catalog-section.md"
MATRIX = ROOT / "docs" / "collectors" / "PLATFORM_MATRIX.md"
INPUTS = (
    "phase3-evidence/phase35/candidate-verdicts.json",
    "phase3-evidence/phase35/candidates.json",
    "phase3-evidence/phase36/inputs/platform_docs-b3f6458a.json",
    "phase3-evidence/phase36/inputs/platform-probes-academic-gov-f6debfae.json",
    "phase3-evidence/phase36/inputs/terms-findings.json",
)


def _script():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("build_catalog_section", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_input_the_script_reads_is_committed() -> None:
    for relative in INPUTS:
        assert (ROOT / relative).exists(), f"{relative} is missing from the repository"


def test_the_committed_section_is_what_the_script_produces(tmp_path: Path) -> None:
    module = _script()
    output = tmp_path / "catalog-section.md"
    module.OUT = output
    module.main()

    assert output.read_text() == SECTION.read_text(), (
        "phase3-evidence/phase36/catalog-section.md is stale: run "
        "scripts/build_catalog_section.py and commit the result"
    )


def test_the_matrix_carries_the_generated_section_verbatim() -> None:
    section = SECTION.read_text().strip()
    assert section in MATRIX.read_text(), (
        "docs/collectors/PLATFORM_MATRIX.md does not carry the generated section"
    )


def test_the_script_refuses_to_run_without_its_evidence(tmp_path: Path) -> None:
    module = _script()
    module.DOCS = tmp_path / "missing.json"
    try:
        module.main()
    except FileNotFoundError as error:
        assert "missing" in str(error)
    else:  # pragma: no cover - the guard is the point of the test
        raise AssertionError("the script built a section from evidence it does not have")
