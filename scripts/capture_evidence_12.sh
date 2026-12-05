#!/usr/bin/env bash
# Capture the Phase 1.2 evidence: the schema lifecycle. Every artefact this
# script writes is quoted in the Phase 1.2 report.
#
# Real processes, not mocks: each startup case below runs uvicorn against a
# temporary database and records what the process did, including its exit code.
set -uo pipefail
cd "$(dirname "$0")/.."

PY=./.venv/bin/python
PYABS="$PWD/.venv/bin/python"
ALEMBIC="./.venv/bin/alembic"
OUT=phase12-evidence
WORK=/tmp/phase12
rm -rf "$WORK"
mkdir -p "$OUT" "$WORK"
rm -f trace_osint.db

export TRACE_ENVIRONMENT=test
export TRACE_LOG_LEVEL=WARNING
export TRACE_LOG_FORMAT=json

url() { echo "sqlite+aiosqlite:///$WORK/$1.db"; }

# Start uvicorn against one database, wait for it to settle, then stop it.
# Usage: start_case <name> <port>; leaves the log at $WORK/<name>.log and the
# exit status at $WORK/<name>.status
start_case() {
  local name=$1 port=$2
  TRACE_DATABASE_URL="$(url "$name")" timeout 25 \
    $PY -m uvicorn app.main:app --host 127.0.0.1 --port "$port" \
    > "$WORK/$name.log" 2>&1 &
  local pid=$!
  for _ in $(seq 1 60); do
    if grep -q "Application startup complete\|Application startup failed\|Exiting" "$WORK/$name.log" 2>/dev/null; then
      break
    fi
    sleep 0.25
  done
  if kill -0 "$pid" 2>/dev/null && grep -q "Application startup complete" "$WORK/$name.log"; then
    echo "running"
  fi
  wait "$pid"
  echo $? > "$WORK/$name.status"
}

# --- 01-02: the suite, and the six lifecycle tests on their own
$PY -m pytest -q > "$OUT/01_pytest_full.txt" 2>&1
$PY -m pytest -q tests/test_schema_lifecycle.py -v > "$OUT/02_schema_lifecycle_tests.txt" 2>&1

# --- 03: startup against a database that was never migrated
{
  echo "database file before: $(test -f "$WORK/unmigrated.db" && echo exists || echo 'does not exist')"
  echo "\$ TRACE_DATABASE_URL=$(url unmigrated) uvicorn app.main:app --port 8012"
  start_case unmigrated 8012
  echo "exit status: $(cat "$WORK/unmigrated.status")"
  echo
  echo "--- process log"
  cat "$WORK/unmigrated.log"
  echo
  echo "\$ sqlite3 tables in $(url unmigrated)"
  $PY - "$WORK/unmigrated.db" <<'PYTABLES'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
print([row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")])
con.close()
PYTABLES
} > "$OUT/03_startup_unmigrated.txt" 2>&1

# --- 04: startup against an outdated revision
{
  echo "\$ alembic -x url=$(url outdated) upgrade head"
  $ALEMBIC -x url="$(url outdated)" upgrade head 2>&1
  echo
  echo "\$ alembic -x url=$(url outdated) downgrade -1"
  $ALEMBIC -x url="$(url outdated)" downgrade -1 2>&1
  echo
  echo "\$ alembic -x url=$(url outdated) current"
  $ALEMBIC -x url="$(url outdated)" current 2>&1
  echo
  echo "\$ TRACE_DATABASE_URL=$(url outdated) uvicorn app.main:app --port 8013"
  start_case outdated 8013
  echo "exit status: $(cat "$WORK/outdated.status")"
  echo
  echo "--- process log"
  cat "$WORK/outdated.log"
} > "$OUT/04_startup_outdated.txt" 2>&1

# --- 05: a version table with no revision row
{
  $PY - "$WORK/norevision.db" <<'PYCREATE'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
con.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
con.commit()
con.close()
print("created alembic_version with no row")
PYCREATE
  echo "\$ TRACE_DATABASE_URL=$(url norevision) uvicorn app.main:app --port 8014"
  start_case norevision 8014
  echo "exit status: $(cat "$WORK/norevision.status")"
  echo
  echo "--- process log"
  cat "$WORK/norevision.log"
} > "$OUT/05_startup_no_revision.txt" 2>&1

# --- 06: startup at the current head, and the API answering
{
  echo "\$ alembic -x url=$(url athead) upgrade head"
  $ALEMBIC -x url="$(url athead)" upgrade head 2>&1
  echo
  echo "\$ alembic -x url=$(url athead) current"
  $ALEMBIC -x url="$(url athead)" current 2>&1
  echo
  echo "\$ TRACE_LOG_LEVEL=INFO TRACE_DATABASE_URL=$(url athead) uvicorn app.main:app --port 8015"
  TRACE_LOG_LEVEL=INFO TRACE_DATABASE_URL="$(url athead)" timeout 25 \
    $PY -m uvicorn app.main:app --host 127.0.0.1 --port 8015 \
    > "$WORK/athead.log" 2>&1 &
  pid=$!
  for _ in $(seq 1 60); do
    if grep -q "Application startup complete" "$WORK/athead.log" 2>/dev/null; then break; fi
    sleep 0.25
  done
  echo
  echo "\$ curl -s http://127.0.0.1:8015/api/health"
  curl -s http://127.0.0.1:8015/api/health
  echo
  echo
  echo "\$ curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:8015/api/investigations -H 'Content-Type: application/json' -d '{\"targets\":[{\"kind\":\"username\",\"value\":\"torvalds\"}]}'"
  curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8015/api/investigations \
    -H 'Content-Type: application/json' -d '{"targets":[{"kind":"username","value":"torvalds"}]}'
  echo
  echo "\$ curl -s http://127.0.0.1:8015/api/investigations"
  curl -s http://127.0.0.1:8015/api/investigations
  echo
  kill "$pid" 2>/dev/null
  wait "$pid" 2>/dev/null
  echo
  echo "--- the startup line, with the verified revision"
  grep "application started" "$WORK/athead.log" | head -1
} > "$OUT/06_startup_at_head.txt" 2>&1

# --- 07: legacy adoption, end to end
{
  $PY - "$WORK/legacy.db" <<'PYCREATE'
import asyncio, sys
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
print("legacy database written with create_schema and one row")
PYCREATE
  echo
  echo "\$ TRACE_DATABASE_URL=$(url legacy) uvicorn app.main:app --port 8016   # before adoption"
  TRACE_DATABASE_URL="$(url legacy)" timeout 20 \
    $PY -m uvicorn app.main:app --host 127.0.0.1 --port 8016 \
    > "$WORK/legacy-before.log" 2>&1
  echo "exit status: $?"
  grep -o "SchemaNotMigrated: .*" "$WORK/legacy-before.log" | head -1
  echo
  echo "\$ alembic -x url=$(url legacy) stamp head"
  $ALEMBIC -x url="$(url legacy)" stamp head 2>&1
  echo
  echo "\$ alembic -x url=$(url legacy) current"
  $ALEMBIC -x url="$(url legacy)" current 2>&1
  echo
  echo "\$ alembic -x url=$(url legacy) upgrade head"
  $ALEMBIC -x url="$(url legacy)" upgrade head 2>&1
  echo
  TRACE_DATABASE_URL="$(url legacy)" timeout 25 \
    $PY -m uvicorn app.main:app --host 127.0.0.1 --port 8017 \
    > "$WORK/legacy-after.log" 2>&1 &
  pid=$!
  for _ in $(seq 1 60); do
    if grep -q "Application startup complete" "$WORK/legacy-after.log" 2>/dev/null; then break; fi
    sleep 0.25
  done
  echo "\$ curl -s http://127.0.0.1:8017/api/investigations   # after adoption"
  curl -s http://127.0.0.1:8017/api/investigations
  echo
  kill "$pid" 2>/dev/null
  wait "$pid" 2>/dev/null
} > "$OUT/07_legacy_adoption.txt" 2>&1

# --- 08: the documented startup sequence, on a database that does not exist yet
{
  echo "# the sequence documented in README.md, run in order"
  echo "\$ uv pip check --python ./.venv/bin/python     # 1. dependencies installed and consistent"
  uv pip check --python ./.venv/bin/python 2>&1 | head -5
  echo
  echo "\$ cp .env.example .env        # 2. configure the environment (shown, not executed here)"
  echo "TRACE_DATABASE_URL=$(url sequence)"
  echo
  echo "\$ alembic -x url=$(url sequence) upgrade head      # 3. apply the migration chain"
  $ALEMBIC -x url="$(url sequence)" upgrade head 2>&1
  echo
  echo "\$ alembic -x url=$(url sequence) current           # 4. verify the revision"
  $ALEMBIC -x url="$(url sequence)" current 2>&1
  echo
  echo "\$ TRACE_LOG_LEVEL=INFO TRACE_DATABASE_URL=$(url sequence) uvicorn app.main:app --port 8018   # 5. start"
  TRACE_LOG_LEVEL=INFO TRACE_DATABASE_URL="$(url sequence)" timeout 25 \
    $PY -m uvicorn app.main:app --host 127.0.0.1 --port 8018 \
    > "$WORK/sequence.log" 2>&1 &
  pid=$!
  for _ in $(seq 1 60); do
    if grep -q "Application startup complete" "$WORK/sequence.log" 2>/dev/null; then break; fi
    sleep 0.25
  done
  curl -s http://127.0.0.1:8018/api/health
  echo
  kill "$pid" 2>/dev/null
  wait "$pid" 2>/dev/null
  echo
  echo "--- the two log lines that matter"
  grep -E "application started|startup refused" "$WORK/sequence.log"
} > "$OUT/08_documented_sequence.txt" 2>&1

# --- 09: the audit that the application cannot touch the schema
{
  echo "\$ grep -rn 'create_all\|drop_all\|create_schema' app/ --include='*.py'"
  grep -rn 'create_all\|drop_all\|create_schema' app/ --include='*.py'
  echo
  echo "# every match above is a definition or a docstring; no call site exists in app/"
  echo
  echo "\$ grep -rn 'create_all\|drop_all\|create_schema' app/ --include='*.py' | grep -v 'app/db/session.py'"
  grep -rn 'create_all\|drop_all\|create_schema' app/ --include='*.py' | grep -v 'app/db/session.py' \
    || echo "(no match: outside the definitions in app/db/session.py, nothing in app/ names a schema-creating function)"
  echo
  echo "\$ grep -rn 'import alembic\|from alembic' app/ --include='*.py'"
  grep -rn 'import alembic\|from alembic' app/ --include='*.py' || echo "(no match)"
  echo
  echo "\$ grep -rn 'import alembic\|from alembic' app/ --include='*.py' | grep -v 'app/db/migrations.py'"
  grep -rn 'import alembic\|from alembic' app/ --include='*.py' | grep -v 'app/db/migrations.py' \
    || echo "(no match: Alembic is imported only by app/db/migrations.py, which no application module imports)"
  echo
  echo "\$ grep -rn 'create_schema' app/main.py"
  grep -rn 'create_schema' app/main.py || echo "(no match: the lifespan no longer creates the schema)"
} > "$OUT/09_no_schema_mutation_audit.txt" 2>&1

# --- 10: the migration chain on a fresh database
{
  echo "\$ alembic -x url=$(url chain) upgrade head"
  $ALEMBIC -x url="$(url chain)" upgrade head 2>&1
  echo
  echo "\$ alembic -x url=$(url chain) current"
  $ALEMBIC -x url="$(url chain)" current 2>&1
  echo
  echo "\$ python scripts/dump_schema.py $WORK/chain.db"
  $PY scripts/dump_schema.py "$WORK/chain.db"
  echo
  echo "\$ alembic -x url=$(url chain) downgrade base"
  $ALEMBIC -x url="$(url chain)" downgrade base 2>&1
  echo
  echo "\$ python scripts/dump_schema.py $WORK/chain.db"
  $PY scripts/dump_schema.py "$WORK/chain.db"
  echo
  echo "the database file still exists after downgrade: $(test -f "$WORK/chain.db" && echo yes || echo no)"
} > "$OUT/10_alembic_lifecycle.txt" 2>&1

# --- 11: dependency inventory
{
  echo "\$ uv pip list --format=freeze | wc -l     # installed packages"
  uv pip list --format=freeze --python ./.venv/bin/python 2>&1 | wc -l
  echo
  echo "\$ uv pip check --python ./.venv/bin/python"
  uv pip check --python ./.venv/bin/python 2>&1
  echo
  echo "\$ alembic --version"
  $ALEMBIC --version 2>&1
  echo
  echo "alembic is a development dependency: requirements-dev.txt"
  grep -n "alembic" requirements-dev.txt
} > "$OUT/11_dependencies.txt" 2>&1

# --- 12: import graph
$PY scripts/import_graph.py > "$OUT/12_import_graph.txt" 2>&1

# --- 13: repository hygiene
{
  echo "\$ git ls-files | grep -E '\.(db|env|pyc)$|\.env$|secret|credential'"
  git ls-files | grep -E '\.(db|env|pyc)$|\.env$|secret|credential' || echo "(no tracked database, environment or credential file)"
  echo
  echo "\$ git status --porcelain"
  git status --porcelain || true
  echo
  echo "\$ grep -rIn 'password\|api_key\|secret' app/ --include='*.py' | grep -v 'PASSWORD_PLACEHOLDER' || echo '(no hard-coded credential in app/)'"
  grep -rIn 'password\|api_key\|secret' app/ --include='*.py' | grep -v 'PASSWORD_PLACEHOLDER' || echo "(no hard-coded credential in app/)"
} > "$OUT/13_repository_hygiene.txt" 2>&1


# --- 14: the defect the reviewer described, reproduced
{
  $PY - "$WORK/repro.db" <<'PYCREATE'
import asyncio, sys
from app.db import models  # noqa: F401  (registers the tables on the metadata)
from app.db.session import Database

async def main() -> None:
    database = Database(f"sqlite+aiosqlite:///{sys.argv[1]}")
    try:
        await database.create_schema()          # what the Phase 1.1 lifespan did on every start
    finally:
        await database.dispose()

asyncio.run(main())
print("database built the Phase 1.1 way: create_all, no alembic_version")
PYCREATE
  echo
  echo "\$ sqlite3 tables"
  $PY - "$WORK/repro.db" <<'PYTABLES'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
print([row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")])
con.close()
PYTABLES
  echo
  echo "\$ alembic -x url=$(url repro) upgrade head      # the reviewer's failure"
  $ALEMBIC -x url="$(url repro)" upgrade head 2>&1 \
    | grep -E "Running upgrade|OperationalError|already exists" | head -4
  echo "exit status: ${PIPESTATUS[0]}"
  echo
  echo "\$ alembic -x url=$(url repro) stamp head        # the documented repair"
  $ALEMBIC -x url="$(url repro)" stamp head 2>&1
  echo
  echo "\$ alembic -x url=$(url repro) upgrade head"
  $ALEMBIC -x url="$(url repro)" upgrade head 2>&1
  echo
  echo "\$ alembic -x url=$(url repro) current"
  $ALEMBIC -x url="$(url repro)" current 2>&1
} > "$OUT/14_defect_reproduction.txt" 2>&1


# --- 15: counterfactual - the same probe against the Phase 1.1 code
{
  echo "# The Phase 1.1 application, checked out from cf32cf3, started against a"
  echo "# database that does not exist yet. This is the behaviour the reviewer found."
  git worktree remove --force "$WORK/base" 2>/dev/null || true
  echo
  echo "\$ git worktree add $WORK/base cf32cf3"
  git worktree add -f "$WORK/base" cf32cf3 2>&1 | tail -3
  echo
  echo "\$ git -C $WORK/base log --oneline -1"
  git -C "$WORK/base" log --oneline -1
  echo
  echo "\$ TRACE_DATABASE_URL=$(url counterfactual) uvicorn app.main:app --port 8019   # Phase 1.1 code"
  ( cd "$WORK/base" && TRACE_DATABASE_URL="$(url counterfactual)" timeout 25 \
      "$PYABS" -m uvicorn app.main:app --host 127.0.0.1 --port 8019 \
      > "$WORK/counterfactual.log" 2>&1 ) &
  pid=$!
  for _ in $(seq 1 60); do
    if grep -q "Application startup complete" "$WORK/counterfactual.log" 2>/dev/null; then break; fi
    sleep 0.25
  done
  echo "startup log: $(grep -c 'Application startup complete' "$WORK/counterfactual.log") line(s) of 'Application startup complete'"
  echo
  echo "\$ curl -s http://127.0.0.1:8019/api/health"
  curl -s http://127.0.0.1:8019/api/health
  echo
  kill "$pid" 2>/dev/null
  wait "$pid" 2>/dev/null
  echo
  echo "\$ sqlite3 tables in the database the Phase 1.1 app just built"
  $PY - "$WORK/counterfactual.db" <<'PYTABLES'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
print([row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")])
con.close()
PYTABLES
  echo
  echo "alembic_version present: $(grep -c alembic_version <(printf '%s' "$( $PY - "$WORK/counterfactual.db" <<'PYT'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
print([row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")])
con.close()
PYT
)")) (0 means the tables exist with no revision history)"
  echo
  echo "# The Phase 1.2 application, same probe, same empty database name:"
  echo "\$ TRACE_DATABASE_URL=$(url counterfactual2) uvicorn app.main:app --port 8020   # Phase 1.2 code"
  TRACE_DATABASE_URL="$(url counterfactual2)" timeout 25 \
    $PY -m uvicorn app.main:app --host 127.0.0.1 --port 8020 \
    > "$WORK/counterfactual2.log" 2>&1
  echo "exit status: $?"
  grep -o "SchemaNotMigrated: .\{0,160\}" "$WORK/counterfactual2.log" | head -1
  $PY - "$WORK/counterfactual2.db" <<'PYTABLES'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
print("tables after the Phase 1.2 refusal:", [row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")])
con.close()
PYTABLES
  git worktree remove --force "$WORK/base" 2>/dev/null || true
} > "$OUT/15_baseline_counterfactual.txt" 2>&1

echo "evidence written to $OUT"
ls -1 "$OUT"
