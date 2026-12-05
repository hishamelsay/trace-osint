"""Write ``app/db/schema_head.py`` from the migration chain.

The running application has to know which revision it expects, but Alembic is a
development dependency: production installs the runtime requirements only. This
script copies the head and the known revisions out of ``migrations/`` into a
small generated module, so the startup check needs no Alembic import.

Run it after adding or editing a migration:

    ./.venv/bin/python scripts/write_schema_head.py

``tests/test_schema_lifecycle.py`` asserts the generated values still match the
chain, so a forgotten run fails the suite instead of reaching a database.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from alembic.config import Config  # noqa: E402
from alembic.script import ScriptDirectory  # noqa: E402

TARGET = PROJECT_ROOT / "app" / "db" / "schema_head.py"

TEMPLATE = '''"""The schema revision this code expects - generated, do not edit.

Written by ``scripts/write_schema_head.py`` from the migration chain in
``migrations/``. Keeping it generated is what lets the application verify the
database revision at startup without importing Alembic, which stays a
development dependency.
"""

from __future__ import annotations

SCHEMA_HEAD = "{head}"

#: Every revision in the chain, oldest first.
KNOWN_REVISIONS: tuple[str, ...] = {revisions}
'''


def main() -> int:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    script = ScriptDirectory.from_config(config)
    head = script.get_current_head()
    if head is None:
        print("the migration chain is empty; nothing written", file=sys.stderr)
        return 1
    revisions = tuple(revision.revision for revision in script.walk_revisions())
    ordered = tuple(reversed(revisions))
    rendered = TEMPLATE.format(
        head=head,
        revisions="(" + ", ".join(f'"{revision}"' for revision in ordered) + ("," if len(ordered) == 1 else "") + ")",
    )
    TARGET.write_text(rendered, encoding="utf-8")
    print(f"wrote {TARGET.relative_to(PROJECT_ROOT)}: head {head}, {len(ordered)} revisions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
