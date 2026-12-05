"""Print the schema of a SQLite database as plain text.

Used by the Phase 1.1 evidence capture to show what a migration produced and
what a downgrade left behind.

    ./.venv/bin/python scripts/dump_schema.py /tmp/example.db
"""

from __future__ import annotations

import sqlite3
import sys


def main() -> None:
    path = sys.argv[1]
    connection = sqlite3.connect(path)
    try:
        rows = connection.execute(
            "SELECT type, name, tbl_name FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        tables = [name for kind, name, _ in rows if kind == "table"]
        print("tables: " + (", ".join(tables) if tables else "(none)"))
        for kind in ("index", "trigger", "view"):
            names = [f"{name} on {table}" for k, name, table in rows if k == kind]
            if names:
                label = {"index": "indexes", "trigger": "triggers", "view": "views"}[kind]
                print(f"{label}: " + ", ".join(names))
        if "alembic_version" in tables:
            revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()
            print("alembic revision: " + (revision[0] if revision else "(empty)"))
        else:
            print("alembic revision: (no alembic_version table)")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
