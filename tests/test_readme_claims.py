"""The README prints values the code owns: fail when a printed value drifts.

A revision or a version count typed into prose goes stale the next time the thing
it counts changes, and nobody notices until a reader follows the line and gets an
error. These tests read the README and compare each printed value with its source.
"""

from __future__ import annotations

import re
from pathlib import Path

from app.db.schema_head import SCHEMA_HEAD

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def test_every_printed_schema_head_is_the_exported_head() -> None:
    printed = re.findall(r"([0-9A-Za-z_]+) \(head\)", README)

    assert printed, "the README no longer prints a schema head; restore the line or delete this test"
    assert set(printed) == {SCHEMA_HEAD}, (
        "the README prints %s but app/db/schema_head.py exports %s"
        % (sorted(set(printed)), SCHEMA_HEAD)
    )


def test_the_printed_migration_count_is_the_number_of_versions() -> None:
    versions = list((ROOT / "migrations" / "versions").glob("*.py"))
    printed = re.findall(r"(\d+) versions", README)

    assert printed, "the README no longer prints a migration count; restore the line or delete this test"
    assert set(printed) == {str(len(versions))}, (
        "the README prints %s versions but migrations/versions holds %d"
        % (sorted(set(printed)), len(versions))
    )
