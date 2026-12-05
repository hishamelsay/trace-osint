#!/usr/bin/env bash
# Capture the Phase 2 evidence into phase2-evidence/.
# Every file is the verbatim output of the command shown at its top.
set -uo pipefail
cd "$(dirname "$0")/.."
PY=./.venv/bin/python
OUT=phase2-evidence
export TRACE_ENVIRONMENT=test

{
  echo "# $ $PY -m pytest -q"
  $PY -m pytest -q 2>&1
} > "$OUT/01_pytest_full.txt"

{
  echo "# $ $PY -m pytest tests/test_engine_network.py tests/test_engine_requests.py \\"
  echo "#       tests/test_engine_concurrency.py tests/test_engine_lifecycle.py -v"
  $PY -m pytest tests/test_engine_network.py tests/test_engine_requests.py \
      tests/test_engine_concurrency.py tests/test_engine_lifecycle.py -v 2>&1
} > "$OUT/02_engine_tests_verbose.txt"

{
  echo "# $ $PY scripts/engine_benchmark.py bench"
  $PY scripts/engine_benchmark.py bench 2>&1 | grep -v "alembic.runtime.migration"
} > "$OUT/03_benchmark.txt"

{
  echo "# $ $PY scripts/engine_benchmark.py sse"
  $PY scripts/engine_benchmark.py sse 2>&1 | grep -v "alembic.runtime.migration"
} > "$OUT/04_sse_stream.txt"

{
  echo "# $ $PY scripts/engine_benchmark.py persist"
  $PY scripts/engine_benchmark.py persist 2>&1 | grep -v "alembic.runtime.migration"
} > "$OUT/05_persistence.txt"

{
  echo "# the tests that prove retries, timeouts, cancellation, redirects and cleanup"
  echo "# $ $PY -m pytest -v -k 'retry or timeout or oversized or cancel or redirect or subscriber or blocked'"
  $PY -m pytest -v -k "retry or timeout or oversized or cancel or redirect or subscriber or blocked" 2>&1
} > "$OUT/06_retry_timeout_cancel.txt"

{
  echo "# the security tests, one line each"
  echo "# $ $PY -m pytest tests/test_engine_network.py -v"
  $PY -m pytest tests/test_engine_network.py -v 2>&1
} > "$OUT/07_ssrf_tests.txt"

{
  echo "# the settings the engine consumes, and where they are defined"
  grep -n "max_concurrent_requests\|per_host_max_concurrent\|request_timeout_seconds\|connect_timeout_seconds\|max_response_bytes\|retry_\|max_redirects\|per_host_min_interval_seconds\|sse_\|engine_shutdown_grace_seconds" app/core/config.py
  echo
  echo "# $ grep -c 'TRACE_' .env.example"
  grep -c "TRACE_" .env.example
} > "$OUT/08_settings.txt"

{
  echo "# a fresh database, migrated, with the engine table"
  TMP=$(mktemp -d)
  echo "\$ $PY -m alembic -x url=sqlite+aiosqlite:///$TMP/ev.db upgrade head"
  $PY -m alembic -x url="sqlite+aiosqlite:///$TMP/ev.db" upgrade head 2>&1
  echo
  echo "\$ $PY -m alembic -x url=sqlite+aiosqlite:///$TMP/ev.db current"
  $PY -m alembic -x url="sqlite+aiosqlite:///$TMP/ev.db" current 2>&1
  echo
  echo "\$ $PY scripts/dump_schema.py $TMP/ev.db   # tables and columns"
  $PY scripts/dump_schema.py "$TMP/ev.db" 2>&1
  rm -rf "$TMP"
} > "$OUT/09_migration.txt"

{
  echo "# $ $PY scripts/import_graph.py"
  $PY scripts/import_graph.py 2>&1
} > "$OUT/10_import_graph.txt"

{
  echo "# nothing secret, no database and no environment file is tracked"
  echo "\$ git ls-files | grep -Ei '(^|/)(\\.env$|\\.env\\.|.*\\.db$|.*\\.sqlite3$|id_rsa|credentials)' ; echo exit=\$?"
  git ls-files | grep -Ei '(^|/)(\.env$|\.env\.(local|production|development)$|.*\.db$|.*\.sqlite3$|id_rsa|credentials)' | grep -v '\.env\.example'; echo "exit=$?"
  echo
  echo "\$ grep -rIn --include='*.py' -E '(api[_-]?key|secret|password)\\s*=\\s*[\"'\\'']' app/ | wc -l"
  grep -rIn --include='*.py' -E "(api[_-]?key|secret|password)[[:space:]]*=[[:space:]]*[\"']" app/ | wc -l
} > "$OUT/11_repo_hygiene.txt" 2>&1

{
  echo "# $ git log --oneline --stat"
  git log --oneline --stat
} > "$OUT/12_git_log.txt" 2>&1

{
  echo "# $ git ls-files"
  git ls-files
} > "$OUT/13_tracked_files.txt" 2>&1

{
  echo "# every file in the project except .venv, .git and caches"
  find . -path ./.venv -prune -o -path ./.git -prune -o -name __pycache__ -prune \
    -o -name .pytest_cache -prune -o -type f -print | sort | sed 's|^\./||'
} > "$OUT/14_project_tree.txt" 2>&1

{
  echo "# tests per module, as collected"
  $PY -m pytest --collect-only -q 2>&1 | sed -n '1,200p' | awk -F'::' '/::/ {print $1}' | sort | uniq -c | sort -rn
  echo
  echo "# $ $PY -m pytest --collect-only -q | tail -2"
  $PY -m pytest --collect-only -q 2>&1 | tail -2
} > "$OUT/15_test_counts.txt"

echo "captured:"
wc -l "$OUT"/*.txt | tail -20
