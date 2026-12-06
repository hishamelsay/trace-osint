"""The optional JSON file of measured fixtures.

A catalog imported from a public list has no capture tree behind it. Its fixtures come
from a two-half measurement, written to a file this module reads at import time. The file
only supplies the pair to ask; the self-check still re-asks both handles live, and its
answer decides the verdict. So a bad file can never enable anything.
"""

from __future__ import annotations

import json

from app.collectors import fixtures as fixtures_module


def _load(tmp_path, monkeypatch, payload):
    path = tmp_path / "fixtures.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv(fixtures_module._FIXTURES_ENV, str(path))
    return {fixture.platform: fixture for fixture in fixtures_module._measured_fixtures()}


def test_a_measured_fixture_is_read_from_the_file(tmp_path, monkeypatch):
    measured = _load(
        tmp_path,
        monkeypatch,
        {
            "fixtures": [
                {
                    "platform": "GitHub ",
                    "exists": "torvalds",
                    "absent": "zzq9x4k2m7p1v8t3w6y0",
                    "confirmed_at": "2026-12-06",
                    "source": "two-half measurement 2026-12-06: https://github.com/",
                }
            ]
        },
    )

    assert set(measured) == {"github"}
    assert measured["github"].exists == "torvalds"
    assert measured["github"].absent == "zzq9x4k2m7p1v8t3w6y0"


def test_an_unreadable_or_partial_file_adds_nothing(tmp_path, monkeypatch):
    assert _load(tmp_path, monkeypatch, {"fixtures": [{"platform": "github"}]}) == {}
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    monkeypatch.setenv(fixtures_module._FIXTURES_ENV, str(broken))
    assert fixtures_module._measured_fixtures() == ()


def test_without_the_variable_nothing_changes(monkeypatch):
    monkeypatch.delenv(fixtures_module._FIXTURES_ENV, raising=False)
    assert fixtures_module._measured_fixtures() == ()
