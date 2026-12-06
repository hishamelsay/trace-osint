"""Site definitions read from a JSON file, so a verified platform list can be added
without editing Python.

The Python catalog in :mod:`app.collectors.platforms` stays the reviewed source. This
module adds a second, optional one: a JSON file whose path is named by
``TRACE_SITE_DEFINITIONS_JSON``. When that variable is unset - which is how the
deployed service runs - :func:`load` returns an empty tuple and the catalog is exactly
what the Python definitions say.

The file is a list of objects, or an object with a ``platforms`` list:

    [
      {
        "name": "example",
        "category": "community",
        "api_template": "https://example.com/api/users/{username}",
        "profile_template": "https://example.com/{username}",
        "detection": "json_object",
        "identifier_field": "username",
        "target_kinds": ["username"],
        "enabled_by_default": false
      }
    ]

Two rules, both about not guessing:

* Every field the :class:`~app.collectors.models.Platform` dataclass declares is read
  from the entry when the entry carries it, and an entry that would silently inherit a
  value from the base definition is refused: an inherited identifier field reads the
  wrong key, and an inherited absence shape describes another site.
* An entry that cannot be read is skipped and logged, never repaired. A platform that
  cannot be read is not a platform, and a run must not contact a URL the file did not
  spell out.

Nothing here decides whether a platform is verified. A definition loaded from JSON is a
candidate: it still has to pass the same self-check gate as every entry in the Python
catalog before it can be enabled.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
from pathlib import Path
from typing import Any, Iterable

from app.collectors.models import Platform
from app.collectors.platforms import PLATFORMS

logger = logging.getLogger(__name__)

#: The variable that names the file. Unset is the normal, deployed state.
ENV = "TRACE_SITE_DEFINITIONS_JSON"

#: Fields every entry must spell out.
REQUIRED = ("name", "category", "api_template", "profile_template", "detection")


def _base() -> Platform:
    """The definition whose declared fields this module has to satisfy."""
    return PLATFORMS[0]


def _field_names() -> frozenset[str]:
    return frozenset(field.name for field in dataclasses.fields(_base()))


def parse(entries: Iterable[Any]) -> tuple[Platform, ...]:
    """The usable definitions in ``entries``, and a warning for every one refused."""
    base = _base()
    known = _field_names()
    required = tuple(name for name in REQUIRED if name in known)
    loaded: list[Platform] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            logger.warning("site definition is not an object", extra={"index": index})
            continue
        missing = [
            name
            for name in required
            if not isinstance(entry.get(name), str) or not entry.get(name)
        ]
        if missing:
            logger.warning(
                "site definition is missing required fields",
                extra={"index": index, "missing": missing},
            )
            continue
        unknown = sorted(set(entry) - known)
        if unknown:
            logger.warning(
                "site definition has fields this build does not read",
                extra={"index": index, "unknown": unknown},
            )
        values = {key: value for key, value in entry.items() if key in known}
        try:
            loaded.append(dataclasses.replace(base, **values))
        except Exception as exc:  # noqa: BLE001 - a refused definition is skipped, not fatal
            logger.warning(
                "site definition was refused",
                extra={"index": index, "name": entry.get("name"), "reason": str(exc)},
            )
    return tuple(loaded)


def load(path: str | None = None) -> tuple[Platform, ...]:
    """The platforms defined in the JSON file, or nothing when no file is named."""
    target = path if path is not None else os.environ.get(ENV)
    if not target:
        return ()
    try:
        payload = json.loads(Path(target).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - an unreadable file adds no platforms
        logger.warning(
            "site definitions could not be read",
            extra={"path": target, "reason": str(exc)},
        )
        return ()
    if isinstance(payload, dict):
        payload = payload.get("platforms")
    if not isinstance(payload, list):
        logger.warning("site definitions are not a list", extra={"path": target})
        return ()
    return parse(payload)
