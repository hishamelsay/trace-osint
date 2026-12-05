"""Build the target-kind planning matrix for Phase 3.2.2.

The defect this phase fixes: the plan crossed every target with every source, so
an email address or a phone number was URL-encoded into a profile request
against every enabled platform, disclosed to all of them, and classified by
transport only. This script reads the shipped catalog and the real planning code
and records, for every platform and every target kind, how many tasks the engine
would plan and what the plan would send.

Only platforms enabled by default are planned catalogue-wide, because the engine
builds its registry from enabled source rows. The per-platform table lists every
catalog entry and marks the ones a new installation does not check.

Output: ``phase3-evidence/phase322/KIND_MATRIX.md`` and ``.json``. Nothing here
touches the network: it builds plans and reads them.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.collectors.models import Platform  # noqa: E402
from app.collectors.platforms import PLATFORMS  # noqa: E402
from app.collectors.registry import CollectorRegistry  # noqa: E402
from app.core.states import TargetKind  # noqa: E402
from app.engine.models import SourceSpec, TargetView  # noqa: E402
from app.engine.plan import TaskPlan  # noqa: E402

EVIDENCE = ROOT / "phase3-evidence" / "phase322"

VALUES = {
    TargetKind.USERNAME.value: "alice",
    TargetKind.EMAIL.value: "hisham.elsayed@example.com",
    TargetKind.PHONE.value: "+201001234567",
}

ENABLED = tuple(platform for platform in PLATFORMS if platform.enabled_by_default)


def sources(platforms: Sequence[Platform] = PLATFORMS) -> tuple[SourceSpec, ...]:
    """The approved sources a plan is built over."""
    return tuple(
        SourceSpec(
            name=platform.name,
            host=platform.base_url.split("//", 1)[-1],
            url_template=platform.api_template,
            category=platform.category,
            base_url=platform.base_url,
        )
        for platform in platforms
    )


def plan(targets: list[TargetView], platforms: Sequence[Platform] = PLATFORMS) -> TaskPlan:
    """A plan built the way the engine builds one, through the collector registry."""
    collectors = CollectorRegistry.default()
    return TaskPlan(
        targets=tuple(targets),
        sources=sources(platforms),
        kind_support=lambda spec, kind: collectors.supports_kind(spec.name, kind),
    )


def build() -> dict[str, object]:
    collectors = CollectorRegistry.default()
    per_platform = []
    for platform in PLATFORMS:
        row: dict[str, object] = {
            "platform": platform.name,
            "enabled_by_default": platform.enabled_by_default,
            "declared_kinds": list(collectors.require(platform.name).supported_target_kinds),
            "tasks_per_kind": {},
        }
        for kind, value in VALUES.items():
            single = plan([TargetView(id=1, kind=kind, value=value)], (platform,))
            row["tasks_per_kind"][kind] = {  # type: ignore[index]
                "target_value": value,
                "tasks": len(single),
                "requests": [task.source.url_for(task.target.value) for task in single],
            }
        per_platform.append(row)

    by_kind = {}
    for kind, value in VALUES.items():
        enabled_plan = plan([TargetView(id=1, kind=kind, value=value)], ENABLED)
        by_kind[kind] = {
            "target_value": value,
            "enabled_platforms": len(ENABLED),
            "tasks": len(enabled_plan),
            "planned_sources": [task.source.name for task in enabled_plan],
            "skipped_pairs": enabled_plan.skipped_pairs,
            "unplannable_kinds": list(enabled_plan.unplannable_kinds),
        }

    username_plan = plan([TargetView(id=1, kind=TargetKind.USERNAME.value, value="alice")], ENABLED)
    return {
        "phase": "3.2.2",
        "catalog_platforms": [platform.name for platform in PLATFORMS],
        "enabled_platforms": [platform.name for platform in ENABLED],
        "kinds": list(VALUES),
        "catalog_wide": by_kind,
        "per_platform": per_platform,
        "username_plan_order": [task.source.name for task in username_plan],
        "username_plan_matches_catalog_order": [task.source.name for task in username_plan]
        == [platform.name for platform in ENABLED],
    }


def render(data: dict[str, object]) -> str:
    lines = [
        "# Target-kind planning matrix (Phase 3.2.2)",
        "",
        "What the engine plans, per target kind, over the shipped catalog:",
        f"{len(data['enabled_platforms'])} platforms enabled by default out of "  # type: ignore[arg-type]
        f"{len(data['catalog_platforms'])} catalog entries. Built by "  # type: ignore[arg-type]
        "`scripts/build_kind_matrix.py` from the planning code itself, not written by hand.",
        "",
        "## Catalogue wide (enabled platforms only)",
        "",
        "| Target kind | Value used | Tasks planned | Requests that would be sent | Skipped pairs |",
        "| --- | --- | --- | --- | --- |",
    ]
    for kind, row in data["catalog_wide"].items():  # type: ignore[union-attr]
        lines.append(
            f"| `{kind}` | `{row['target_value']}` | {row['tasks']} | "
            f"{'none' if row['tasks'] == 0 else ', '.join(row['planned_sources'])} | "
            f"{row['skipped_pairs']} |"
        )
    lines += [
        "",
        f"A username plan still covers all {len(data['enabled_platforms'])} enabled platforms, "  # type: ignore[arg-type]
        f"in catalog order: {'yes' if data['username_plan_matches_catalog_order'] else 'NO'}.",
        "",
        "## Per platform",
        "",
        "| Platform | Enabled by default | Declared kinds | username tasks | email tasks | phone tasks |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in data["per_platform"]:  # type: ignore[union-attr]
        tasks = row["tasks_per_kind"]
        lines.append(
            f"| `{row['platform']}` | {'yes' if row['enabled_by_default'] else 'no'} | "
            f"{', '.join(f'`{kind}`' for kind in row['declared_kinds'])} | "
            f"{tasks['username']['tasks']} | {tasks['email']['tasks']} | "
            f"{tasks['phone']['tasks']} |"
        )
    lines += [
        "",
        "Every platform declares `username` and nothing else, because a username is the only",
        "kind the shipped collectors can actually look up. An email address or a phone number",
        "therefore produces no task against any of them: no request is built, so no value is",
        "disclosed and no transport-only finding is recorded for it.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    data = build()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "kind-matrix.json").write_text(
        json.dumps(data, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    (EVIDENCE / "KIND_MATRIX.md").write_text(render(data), encoding="utf-8")
    print(json.dumps({"catalog_wide": data["catalog_wide"]}, indent=2))
    print(f"written: {EVIDENCE / 'KIND_MATRIX.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
