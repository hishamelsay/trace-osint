"""Settings-aware request validation.

The Pydantic models in :mod:`app.api.schemas` describe the *shape* of a request
and validate without any configuration. Anything that depends on how one
particular application instance is configured - the default phone region, the
target cap - is decided here, against the settings object that instance was
built with.

Nothing in this module reads process globals: the settings object arrives as an
argument, which is what makes two applications in one process independent.
"""

from __future__ import annotations

from typing import Sequence

from app.api.schemas import TargetIn
from app.core.config import Settings
from app.core.errors import ValidationFailedError
from app.core.identifiers import normalise_for_kind
from app.db.repositories import TargetSpec


def normalise_targets(targets: Sequence[TargetIn], settings: Settings) -> list[TargetSpec]:
    """Return stored-form target specs, or raise a field-level 422.

    Every target is normalised with the calling application's
    ``default_phone_region``. All problems are collected before raising, so a
    caller sees every bad field in one response instead of fixing them one at a
    time.
    """
    specs: list[TargetSpec] = []
    problems: list[dict[str, str]] = []
    seen: dict[tuple[str, str], int] = {}
    for index, target in enumerate(targets):
        try:
            value = normalise_for_kind(
                target.kind.value, target.value, settings.default_phone_region
            )
        except ValueError as error:
            problems.append(
                {
                    "field": f"targets.{index}.value",
                    "message": f"Value error, {error}",
                    "type": "value_error",
                }
            )
            continue
        key = (target.kind.value, value)
        if key in seen:
            # Two spellings of the same identifier are one target, not two.
            problems.append(
                {
                    "field": f"targets.{index}.value",
                    "message": (
                        f"Value error, duplicate target: {target.kind.value} {value} "
                        f"(also submitted as targets.{seen[key]}.value)"
                    ),
                    "type": "value_error",
                }
            )
            continue
        seen[key] = index
        specs.append(TargetSpec(kind=target.kind, value=value))
    if problems:
        raise ValidationFailedError(problems)
    return specs
