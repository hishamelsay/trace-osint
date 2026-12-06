"""The platform counts the product prints, read from one committed artefact.

`docs/collectors/EXCLUSIONS.md` is the exclusion table: one row per platform that
was examined, with its wave and verdict. `scripts/build_exclusions.py` parses that
table into `phase3-evidence/exclusions.json`, and this module reads the JSON. The
page therefore cannot print a count the table does not contain: there is one source
and one path from it, which is the point. Two places holding the same fact
independently is how a page ends up saying 35 while the table says 88.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

#: The generated file, relative to the repository root.
RELATIVE = Path("phase3-evidence") / "exclusions.json"


def _path() -> Path:
    return Path(__file__).resolve().parents[2] / RELATIVE


@lru_cache(maxsize=1)
def payload() -> dict[str, Any]:
    """The whole artefact: counts, per-wave counts and one row per platform."""
    return json.loads(_path().read_text(encoding="utf-8"))


def counts() -> dict[str, int]:
    """How many platforms were examined, and how each of them ended up."""
    return dict(payload()["counts"])


def verdict_tokens() -> dict[str, str]:
    """The counts table's bucket names and the verdict token each one counts.

    The page draws one bar per bucket from this map, so a bucket with no rows today is
    drawn at zero instead of disappearing: the file declares its buckets, and the page
    reads the declaration rather than inferring the vocabulary from the rows it got.
    """
    return dict(payload()["verdicts"])


def platforms() -> list[dict[str, str]]:
    """One row per examined platform, in table order."""
    return list(payload()["platforms"])
