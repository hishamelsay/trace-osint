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
from app.db.models import Source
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


def normalise_source_selection(
    requested: Sequence[str] | None, available: Sequence[Source]
) -> list[str] | None:
    """Return the source names to check, or raise a field-level 422.

    ``None`` means the caller did not choose, and the run covers every source
    the engine can contact. A name that is not registered, or is registered but
    disabled or has no base URL, is a problem the caller must see: silently
    dropping it would make a run look complete while it checked less than was
    asked for.

    Names are matched case-insensitively and stored in the spelling the
    registry uses, so ``GitHub`` and ``github`` cannot become two different
    selections.
    """
    if requested is None:
        return None
    by_name = {source.name.casefold(): source for source in available}
    registered = ", ".join(sorted(source.name for source in available)) or "none"
    problems: list[dict[str, str]] = []
    selected: list[str] = []
    for index, name in enumerate(requested):
        source = by_name.get(name.casefold())
        if source is None:
            problems.append(
                {
                    "field": f"sources.{index}",
                    "message": f"Value error, unknown source '{name}'; registered sources are: {registered}",
                    "type": "value_error",
                }
            )
            continue
        if not source.enabled:
            problems.append(
                {
                    "field": f"sources.{index}",
                    "message": (
                        f"Value error, source '{source.name}' is registered but disabled, so it "
                        "cannot be selected"
                    ),
                    "type": "value_error",
                }
            )
            continue
        if not source.base_url:
            problems.append(
                {
                    "field": f"sources.{index}",
                    "message": (
                        f"Value error, source '{source.name}' has no base URL, so the engine "
                        "cannot contact it"
                    ),
                    "type": "value_error",
                }
            )
            continue
        selected.append(source.name)
    if problems:
        raise ValidationFailedError(problems)
    return selected
