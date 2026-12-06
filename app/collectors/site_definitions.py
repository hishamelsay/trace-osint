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
        "api_template": "https://example.com/api/users/{value}",
        "profile_template": "https://example.com/{value}",
        "detection": "json_object",
        "identifier_field": "username",
        "policy_url": "https://example.com/terms",
        "policy_note": "Public endpoint, no key, ordinary requests allowed.",
        "rate_limit_note": "Not published.",
        "base_url": "https://example.com",
        "target_kinds": ["username"]
      }
    ]

Three rules, all about not guessing:

* **No field is inherited from another platform.** A value is taken from the entry or
  from the dataclass's own declared default, never from the first entry in the Python
  catalog. Inheriting it would hand this platform another site's policy URL, its
  absence capture and its identifier field - a definition that reads as verified while
  describing somewhere else. A field the dataclass declares no default for has to be
  spelled out, or the entry is refused.
* **An entry that cannot be read is skipped and logged, never repaired.** A field this
  build does not read is a typo, and a typo silently dropped is a rule that never runs,
  so it refuses the entry instead of warning about it.
* **A definition loaded from JSON is a candidate, never an enabled platform.** It still
  has to pass the same self-check gate as every entry in the Python catalog, so an
  entry that asks to be enabled by default is refused.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
from pathlib import Path
from typing import Any, Iterable

from app.collectors.models import Platform

logger = logging.getLogger(__name__)

#: The variable that names the file. Unset is the normal, deployed state.
ENV = "TRACE_SITE_DEFINITIONS_JSON"

#: The reviewed catalog this build ships. It is read when no path is named, so a clean
#: clone and a fresh deployment both start from the same reviewed definitions instead of
#: needing a hand-set variable before the catalog is complete. An operator who wants a
#: different file still names it, and an empty value (``TRACE_SITE_DEFINITIONS_JSON=``)
#: still means "no imported definitions".
DEFAULT_DEFINITIONS = Path(__file__).resolve().parents[2] / "docs" / "catalog-all.json"


def _declared() -> dict[str, Any]:
    """Every field with the value the dataclass itself declares.

    Fields the dataclass declares no default for are absent from this mapping, which is
    what makes them required: there is no safe value this module could invent for a
    policy URL or an identifier field.
    """
    values: dict[str, Any] = {}
    for field in dataclasses.fields(Platform):
        if field.default is not dataclasses.MISSING:
            values[field.name] = field.default
        elif field.default_factory is not dataclasses.MISSING:  # type: ignore[misc]
            values[field.name] = field.default_factory()  # type: ignore[misc]
    return values


def _coerce(name: str, value: Any, declared: dict[str, Any]) -> Any:
    """Read one entry value in the shape the dataclass declares.

    JSON has no tuple, so a tuple field arrives as a list; it is turned back into a
    tuple here rather than left as a list that would compare unequal to every Python
    definition. A value of the wrong shape is refused instead of passed through: a
    platform built from a string where a list of statuses belongs is a platform whose
    rules never match.
    """
    if name not in declared:
        return value
    template = declared[name]
    if isinstance(template, bool):
        if not isinstance(value, bool):
            raise ValueError(f"{name} must be true or false")
        return value
    if isinstance(template, tuple):
        if not isinstance(value, (list, tuple)):
            raise ValueError(f"{name} must be a list")
        items: list[Any] = []
        for item in value:
            items.append(tuple(item) if isinstance(item, (list, tuple)) else item)
        return tuple(items)
    if isinstance(template, str) and not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    return value


def parse(entries: Iterable[Any]) -> tuple[Platform, ...]:
    """The usable definitions in ``entries``, and a warning for every one refused."""
    declared = _declared()
    known = frozenset(declared) | {
        field.name for field in dataclasses.fields(Platform)
    }
    required = sorted(set(field.name for field in dataclasses.fields(Platform)) - set(declared))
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
        # The status-only shape reads the status and never compares a field, so an entry
        # declaring it may leave identifier_field empty. Demanding a value there would
        # force a fake field name into a rule that has no field to compare.
        if entry.get("detection") == "html_status" and missing == ["identifier_field"]:
            missing = []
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
            continue
        if entry.get("enabled_by_default", False):
            logger.warning(
                "site definition asked to be enabled before the self-check ran",
                extra={"index": index, "platform": entry.get("name")},
            )
            continue
        values: dict[str, Any] = dict(declared)
        try:
            for name, value in entry.items():
                values[name] = _coerce(name, value, declared)
            # A definition read from a file is a candidate: the self-check decides
            # whether it can be enabled, never the file.
            values["enabled_by_default"] = False
            loaded.append(Platform(**values))
        except Exception as exc:  # noqa: BLE001 - a refused definition is skipped, not fatal
            logger.warning(
                "site definition was refused",
                extra={"index": index, "platform": entry.get("name"), "reason": str(exc)},
            )
    return tuple(loaded)


def load(path: str | None = None) -> tuple[Platform, ...]:
    """The platforms defined in the JSON file, or nothing when no file is named."""
    if path is not None:
        target = path
    else:
        named = os.environ.get(ENV)
        target = named if named is not None else (
            str(DEFAULT_DEFINITIONS) if DEFAULT_DEFINITIONS.exists() else ""
        )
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
