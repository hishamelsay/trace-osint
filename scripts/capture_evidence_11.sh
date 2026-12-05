#!/usr/bin/env bash
# Capture the Phase 1.1 evidence: settings isolation, migrations, transaction
# scope, the full test run and a live HTTP smoke test. Every artefact this
# script writes is quoted in the Phase 1.1 report.
set -uo pipefail
cd "$(dirname "$0")/.."

PY=./.venv/bin/python
ALEMBIC="./.venv/bin/alembic"
OUT=phase11-evidence
MIGDB=/tmp/phase11_alembic.db
STAMPED=/tmp/phase11_stamped.db
mkdir -p "$OUT"
rm -f trace_osint.db "$MIGDB" "$STAMPED"

export TRACE_ENVIRONMENT=test
export TRACE_LOG_LEVEL=WARNING

# --- 01-04: the test suite, and the three new modules on their own
$PY -m pytest -q > "$OUT/01_pytest_full.txt" 2>&1
$PY -m pytest -q tests/test_settings_isolation.py -v > "$OUT/02_settings_isolation_tests.txt" 2>&1
$PY -m pytest -q tests/test_migrations.py -v > "$OUT/03_migration_tests.txt" 2>&1
$PY -m pytest -q tests/test_transactions.py -v > "$OUT/04_transaction_tests.txt" 2>&1

# --- 05: the migration lifecycle on a fresh database
{
  echo "\$ alembic -x url=sqlite+aiosqlite:///$MIGDB upgrade head"
  $ALEMBIC -x url=sqlite+aiosqlite:///$MIGDB upgrade head 2>&1
  echo
  echo "\$ alembic -x url=sqlite+aiosqlite:///$MIGDB current"
  $ALEMBIC -x url=sqlite+aiosqlite:///$MIGDB current 2>&1
  echo
  echo "\$ python scripts/dump_schema.py $MIGDB"
  $PY scripts/dump_schema.py "$MIGDB"
  echo
  echo "\$ alembic -x url=sqlite+aiosqlite:///$MIGDB downgrade base"
  $ALEMBIC -x url=sqlite+aiosqlite:///$MIGDB downgrade base 2>&1
  echo
  echo "\$ python scripts/dump_schema.py $MIGDB"
  $PY scripts/dump_schema.py "$MIGDB"
  echo
  echo "the database file still exists after downgrade: $(test -f "$MIGDB" && echo yes || echo no)"
} > "$OUT/05_alembic_lifecycle.txt" 2>&1

# --- 06: the migration chain
$ALEMBIC history --verbose > "$OUT/06_alembic_history.txt" 2>&1

# --- 07: adopting a database that was written before Alembic existed
$PY - "$STAMPED" <<'PYCREATE'
import asyncio
import sys

from app.db.models import Investigation
from app.db.session import Database


async def main() -> None:
    database = Database(f"sqlite+aiosqlite:///{sys.argv[1]}")
    try:
        await database.create_schema()
        async with database.transaction() as session:
            session.add(Investigation(label="written before alembic"))
            await session.flush()
    finally:
        await database.dispose()


asyncio.run(main())
PYCREATE
{
  echo "\$ python scripts/dump_schema.py $STAMPED"
  $PY scripts/dump_schema.py "$STAMPED"
  echo
  echo "\$ alembic -x url=sqlite+aiosqlite:///$STAMPED stamp head"
  $ALEMBIC -x url=sqlite+aiosqlite:///$STAMPED stamp head 2>&1
  echo
  echo "\$ alembic -x url=sqlite+aiosqlite:///$STAMPED upgrade head"
  $ALEMBIC -x url=sqlite+aiosqlite:///$STAMPED upgrade head 2>&1
  echo
  echo "\$ python scripts/dump_schema.py $STAMPED"
  $PY scripts/dump_schema.py "$STAMPED"
  echo
  echo "\$ rows kept by the adopted database"
  $PY - "$STAMPED" <<'PYROWS'
import sqlite3
import sys

connection = sqlite3.connect(sys.argv[1])
for row in connection.execute("SELECT id, label, status FROM investigations"):
    print("  investigations:", row)
connection.close()
PYROWS
} > "$OUT/07_stamp_adoption.txt" 2>&1

# --- 08: two applications in one process, different settings
$PY scripts/demo_settings_isolation.py > "$OUT/08_settings_isolation_demo.txt" 2>&1

# --- 09: proof that no request path reads the process-wide settings
{
  echo '$ grep -rn "get_settings" app/ --include="*.py"'
  grep -rn "get_settings" app/ --include="*.py"
  echo
  echo '$ grep -rn "get_settings" app/api/ --include="*.py"   # request layer: only the dependency name'
  grep -rn "get_settings" app/api/ --include="*.py" || echo "  (no match)"
  echo
  echo '$ grep -rn "app.state.settings" app/ --include="*.py"'
  grep -rn "app.state.settings" app/ --include="*.py"
} > "$OUT/09_global_settings_audit.txt" 2>&1

# --- 10: live HTTP smoke test against a real server
$PY -m uvicorn app.main:app --host 127.0.0.1 --port 8011 --log-level info > "$OUT/server.log" 2>&1 &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null' EXIT

for _ in $(seq 1 80); do
  curl -s -o /dev/null http://127.0.0.1:8011/api/health && break
  sleep 0.25
done

{
  echo '$ curl -i http://127.0.0.1:8011/api/health'
  curl -s -i http://127.0.0.1:8011/api/health
  echo
  echo
  echo '$ curl -i -X POST http://127.0.0.1:8011/api/investigations   (three targets, default cap 5)'
  curl -s -i -X POST http://127.0.0.1:8011/api/investigations \
    -H 'Content-Type: application/json' \
    -d '{"label":"phase-1.1 smoke","targets":[{"kind":"username","value":"@Torvalds"},{"kind":"email","value":"Person@Example.COM"},{"kind":"phone","value":"01001234567"}]}'
  echo
  echo
  echo '$ curl -i -X POST http://127.0.0.1:8011/api/investigations   (six targets, above the default cap)'
  curl -s -i -X POST http://127.0.0.1:8011/api/investigations \
    -H 'Content-Type: application/json' \
    -d '{"targets":[{"kind":"username","value":"user1"},{"kind":"username","value":"user2"},{"kind":"username","value":"user3"},{"kind":"username","value":"user4"},{"kind":"username","value":"user5"},{"kind":"username","value":"user6"}]}'
  echo
  echo
  echo '$ curl -i -X POST http://127.0.0.1:8011/api/investigations   (invalid username and email)'
  curl -s -i -X POST http://127.0.0.1:8011/api/investigations \
    -H 'Content-Type: application/json' \
    -d '{"targets":[{"kind":"username","value":"ab"},{"kind":"email","value":"not-an-email"}]}'
  echo
  echo
  echo '$ curl -i http://127.0.0.1:8011/api/investigations'
  curl -s -i http://127.0.0.1:8011/api/investigations
  echo
  echo
  echo '$ curl -i http://127.0.0.1:8011/openapi.json | head -c 400'
  curl -s -i http://127.0.0.1:8011/openapi.json | head -c 400
} > "$OUT/10_http_smoke.txt" 2>&1

$PY - "$OUT/11_api_docs.png" <<'PYSHOT'
import asyncio
import sys

from playwright.async_api import async_playwright


async def main() -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox"])
        page = await browser.new_page(viewport={"width": 1280, "height": 900})
        await page.goto("http://127.0.0.1:8011/docs", wait_until="networkidle")
        await page.screenshot(path=sys.argv[1], full_page=False)
        print("screenshot:", await page.title())
        await browser.close()


asyncio.run(main())
PYSHOT

kill $SERVER_PID 2>/dev/null
wait $SERVER_PID 2>/dev/null
trap - EXIT

# --- 17: the application import graph, and a clean import of the whole app
{
  echo '$ python scripts/import_graph.py'
  $PY scripts/import_graph.py
  echo
  echo '$ python -c "import app.main"   # silent when the import succeeds'
  $PY -c "import app.main; print('import ok')"
} > "$OUT/17_import_graph.txt" 2>&1

# --- 12-14: repository state
git log --oneline --stat > "$OUT/12_git_log.txt" 2>&1
git ls-files > "$OUT/13_tracked_files.txt" 2>&1
find . -path ./.venv -prune -o -path ./.git -prune -o -name __pycache__ -prune \
  -o -name .pytest_cache -prune -o -print \
  | sort | sed 's|^\./||' > "$OUT/14_project_tree.txt" 2>&1

# --- 15: dependency inventory
{
  echo '$ uv pip list --python ./.venv/bin/python'
  uv pip list --python ./.venv/bin/python 2>&1
  echo
  echo '$ uv pip check --python ./.venv/bin/python'
  uv pip check --python ./.venv/bin/python 2>&1
} > "$OUT/15_dependencies.txt" 2>&1

echo "phase 1.1 evidence captured in $OUT"
ls -1 "$OUT"
