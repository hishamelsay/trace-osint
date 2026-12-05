"""The catalog section is generated, and can be regenerated from a clone.

Round 7's reviewer could not rebuild the section from the repository: the script read
two files from a scratch directory, so the document could only be edited by hand. The
inputs are committed now, and this test fails if the committed section stops matching
what the script produces from them - which is what "generated" has to mean.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_catalog_section.py"
SECTION = ROOT / "phase3-evidence" / "phase36" / "catalog-section.md"
MATRIX = ROOT / "docs" / "collectors" / "PLATFORM_MATRIX.md"
INPUTS = (
    "phase3-evidence/phase35/candidate-verdicts.json",
    "phase3-evidence/phase35/candidates.json",
    "phase3-evidence/phase35/existing-bodies.json",
    "phase3-evidence/phase35/route-probes.json",
    "phase3-evidence/phase36/inputs/platform_docs-b3f6458a.json",
    "phase3-evidence/phase36/inputs/platform-probes-academic-gov-f6debfae.json",
    "phase3-evidence/phase36/inputs/terms-findings.json",
    "phase3-evidence/phase36/inputs/clause-reads.json",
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


def _check(rows: list[dict], quotes: dict[str, str], module: object | None = None) -> None:
    """Run the classification guard over synthetic rows."""
    module = module or _script()
    classified = {row["platform"]: row for row in rows}
    docs = {
        row["platform"]: {"tos": {"url": "https://example.test/terms", "quote": ""}}
        for row in rows
    }
    reads = {name: {"quotes": [quote], "_read_on": "2026-12-05"} for name, quote in quotes.items()}
    classes = {**{name: name for name in module.RULES}, "does_not_govern": "d", "no_clause_found": "n"}
    module.check_classification(classified, classes, docs, reads, tuple(classified))


def _row(**fields: object) -> dict:
    row: dict = {
        "platform": "demo",
        "class": "does_not_govern",
        "settles_access_question": False,
        "clause_source": "live_read",
        "reviewer_note": "read, and it addresses something else",
    }
    row.update(fields)
    return row


def test_a_volume_clause_cannot_be_classed_as_a_prohibition() -> None:
    """A quote that reads as an excess limit is not an outright prohibition."""
    with pytest.raises(SystemExit) as error:
        _check(
            [_row(**{"class": "prohibits_automated_access", "settles_access_question": True})],
            {"demo": "Excessive automated requests will be blocked."},
        )
    assert "volume or excess limit" in str(error.value)


def test_a_row_with_a_quoted_clause_cannot_be_no_clause_found() -> None:
    with pytest.raises(SystemExit) as error:
        _check([_row(**{"class": "no_clause_found"})], {"demo": "Something is quoted here."})
    assert "no_clause_found" in str(error.value)


def test_a_reviewer_note_does_not_excuse_a_failed_check() -> None:
    """A note is a reason for a judgment, not a switch that turns a check off."""
    with pytest.raises(SystemExit) as error:
        _check(
            [_row(**{"class": "restricts_purpose"})],
            {"demo": "This clause says nothing about access."},
        )
    assert "does not excuse a failed check" in str(error.value)


def test_an_exemption_has_to_be_one_the_script_records() -> None:
    with pytest.raises(SystemExit) as error:
        _check(
            [
                _row(
                    **{
                        "class": "restricts_purpose",
                        "exemption": {"name": "trust me", "justification": "because"},
                    }
                )
            ],
            {"demo": "This clause says nothing about access."},
        )
    assert "unknown exemption" in str(error.value)


def test_a_recorded_exemption_with_its_justification_is_allowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _script()
    monkeypatch.setitem(
        module.EXEMPTIONS,
        "demo-exception",
        {"rows": ("demo",), "clause": "the words it covers", "why": "the check cannot apply"},
    )
    rows = [
        _row(
            **{
                "class": "restricts_purpose",
                "exemption": {"name": "demo-exception", "justification": "read by hand"},
            }
        )
    ]
    _check(rows, {"demo": "This clause says nothing about access."}, module)


def test_an_exemption_fits_only_the_row_it_was_written_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _script()
    monkeypatch.setitem(
        module.EXEMPTIONS,
        "demo-exception",
        {"rows": ("somewhere-else",), "clause": "the words it covers", "why": "read by hand"},
    )
    rows = [
        _row(
            **{
                "class": "restricts_purpose",
                "exemption": {"name": "demo-exception", "justification": "read by hand"},
            }
        )
    ]
    with pytest.raises(SystemExit) as error:
        _check(rows, {"demo": "This clause says nothing about access."}, module)
    assert "fits the row it was written for" in str(error.value)


def test_a_documented_judgment_is_allowed() -> None:
    _check([_row()], {"demo": "This clause says nothing about access."})


def test_markers_match_words_not_substrings() -> None:
    """"bot" inside "both" is not an automation marker; "robots" still is."""
    with pytest.raises(SystemExit):
        _check(
            [_row(**{"class": "prohibits_automated_access", "settles_access_question": True})],
            {"demo": "Both parties agree to the terms."},
        )
    _check(
        [_row(**{"class": "prohibits_automated_access", "settles_access_question": True})],
        {"demo": "Automated agents, robots and spiders are prohibited."},
    )


def test_an_outright_prohibition_cannot_be_filed_under_a_weaker_class() -> None:
    with pytest.raises(SystemExit) as error:
        _check(
            [_row(**{"class": "restricts_purpose"})],
            {"demo": "Automated access to the Services is prohibited."},
        )
    assert "weaker class" in str(error.value)


def test_a_permission_gate_cannot_settle_the_question() -> None:
    with pytest.raises(SystemExit) as error:
        _check(
            [
                _row(
                    **{
                        "class": "prohibits_without_permission",
                        "settles_access_question": True,
                        "reviewer_note": "a gate, not a prohibition",
                    }
                )
            ],
            {"demo": "Automated access is prohibited without our prior written permission."},
        )
    assert "cannot settle" in str(error.value)


def test_only_a_prohibition_class_can_settle_the_access_question() -> None:
    with pytest.raises(SystemExit) as error:
        _check(
            [_row(**{"class": "restricts_volume", "settles_access_question": True})],
            {"demo": "Excessive automated requests will be blocked."},
        )
    assert "cannot settle" in str(error.value)


def test_a_carve_out_does_not_switch_the_weaker_class_rule_off() -> None:
    """A permission or consent clause is still a prohibition, so it is not a purpose class."""
    with pytest.raises(SystemExit) as error:
        _check(
            [_row(**{"class": "restricts_purpose"})],
            {"demo": "Using bots for any purpose except with our approval is prohibited."},
        )
    assert "weaker class" in str(error.value)


def test_a_prohibition_without_automation_words_cannot_be_a_weaker_class() -> None:
    with pytest.raises(SystemExit) as error:
        _check(
            [_row(**{"class": "restricts_data_collection"})],
            {"demo": "Copying member data for any purpose is prohibited without our consent."},
        )
    assert "weaker class" in str(error.value)


def test_plural_and_compound_bot_forms_are_matched() -> None:
    _check(
        [_row(**{"class": "prohibits_automated_access", "settles_access_question": True})],
        {"demo": "You may not use bots or botnets to access the Services."},
    )
    with pytest.raises(SystemExit):
        _check(
            [_row(**{"class": "restricts_purpose"})],
            {"demo": "You may not use bots to access the Services."},
        )


def test_an_api_gate_cannot_settle_the_question() -> None:
    with pytest.raises(SystemExit) as error:
        _check(
            [
                _row(
                    **{
                        "class": "prohibits_automated_access_except_api",
                        "settles_access_question": True,
                        "reviewer_note": "the API carve-out is a gate",
                    }
                )
            ],
            {"demo": "Access by automated means is prohibited except through our APIs."},
        )
    assert "cannot settle" in str(error.value)
