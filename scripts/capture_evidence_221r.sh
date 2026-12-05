#!/usr/bin/env bash
# Evidence bundle for the Phase 2.1.1 remediation.
#
# Every file this writes is the output of the command named in it. Nothing here
# is edited by hand. The two benchmark harnesses are run through their own
# driver modes, which already isolate each case in its own process.
#
#   bash scripts/capture_evidence_221r.sh
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1
OUT=phase211r-evidence
mkdir -p "$OUT"
PY=./.venv/bin/python

echo "== 01 full test suite"
$PY -m pytest -q > "$OUT/01_pytest_full.txt" 2>&1
tail -2 "$OUT/01_pytest_full.txt"

echo "== 02 cancellation and status tests, verbose"
$PY -m pytest tests/test_engine_lifecycle.py -v -k "cancel or status_is" > "$OUT/02_cancellation_tests.txt" 2>&1
tail -3 "$OUT/02_cancellation_tests.txt"

echo "== 03 cancellation stress, progress versus rows"
if [ -f /tmp/stress_r.json ]; then
  cp /tmp/stress_r.json "$OUT/03_cancellation_stress.json"
else
  echo "no cancellation JSON at /tmp/stress_r.json: run scripts/engine_e2e_stress.py --cancel first" \
    > "$OUT/03_cancellation_stress.json"
fi
$PY - "$OUT/03_cancellation_stress.json" > "$OUT/03_cancellation_consistency.txt" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
print(f"{'combinations':>13} {'run':>10} {'progress cancelled':>19} {'rows cancelled':>15} "
      f"{'progress completed':>19} {'rows completed':>15} {'agree':>6}")
print("-" * 106)
for row in data.get("cancellation", []) or []:
    progress = row.get("progress") or {}
    rows = row.get("task_rows_by_status") or {}
    agree = (
        progress.get("cancelled") == rows.get("cancelled", 0)
        and progress.get("completed") == rows.get("completed", 0) + rows.get("failed", 0)
        and progress.get("total") == row.get("task_rows")
    )
    print(f"{row.get('combinations'):>13,} {str(row.get('total_seconds')) + ' s':>10} "
          f"{progress.get('cancelled'):>19,} {rows.get('cancelled', 0):>15,} "
          f"{progress.get('completed'):>19,} "
          f"{rows.get('completed', 0) + rows.get('failed', 0):>15,} {str(agree):>6}")
print()
print("progress completed = terminal total; rows completed + failed = the same set.")
PY
cat "$OUT/03_cancellation_consistency.txt"

echo "== 04 lazy versus materialised planning"
$PY scripts/benchmark_planning.py --all > "$OUT/04_planning_benchmark.txt" 2>&1
head -6 "$OUT/04_planning_benchmark.txt"

echo "== 05 batch preparation, one process per case"
$PY scripts/benchmark_batch_rss.py --all > "$OUT/05_batch_rss.txt" 2>&1
head -8 "$OUT/05_batch_rss.txt"

echo "== 06 plan tests, verbose"
$PY -m pytest tests/test_engine_plan.py -v > "$OUT/06_plan_tests.txt" 2>&1
tail -2 "$OUT/06_plan_tests.txt"

echo "== 07 settings and migration"
{
  echo '$ grep -n -i "task_prepare_batch_size" app/core/config.py .env.example'
  grep -n -i "task_prepare_batch_size" app/core/config.py .env.example
  echo
  echo '$ .venv/bin/alembic heads'
  ./.venv/bin/alembic heads 2>&1 | tail -2
  echo
  echo '$ git status --porcelain app/db/schema_head.py'
  git status --porcelain app/db/schema_head.py
  echo "(empty means the generated schema head matches the committed one)"
} > "$OUT/07_settings_migration.txt" 2>&1
cat "$OUT/07_settings_migration.txt"

echo "== 08 git log and hygiene"
git log --oneline -14 > "$OUT/08_git_log.txt" 2>&1
git status --porcelain > "$OUT/08_repo_hygiene.txt" 2>&1
cat "$OUT/08_git_log.txt"

echo "== 09 project tree"
{ echo '$ git ls-files | wc -l'; git ls-files | wc -l; echo; git ls-files; } > "$OUT/09_tracked_files.txt" 2>&1
{ echo '$ find app tests scripts docs -type f \( -name "*.py" -o -name "*.md" -o -name "*.sh" \) | sort'
  find app tests scripts docs -type f \( -name "*.py" -o -name "*.md" -o -name "*.sh" \) | sort; } \
  > "$OUT/09_project_tree.txt" 2>&1
head -2 "$OUT/09_tracked_files.txt"

echo "== 10 test counts and import graph"
{
  echo '$ .venv/bin/python -m pytest --collect-only -q | tail -3'
  $PY -m pytest --collect-only -q 2>&1 | tail -3
} > "$OUT/10_test_counts.txt" 2>&1
cat "$OUT/10_test_counts.txt"
$PY scripts/import_graph.py > "$OUT/10_import_graph.txt" 2>&1
head -5 "$OUT/10_import_graph.txt"

echo "== 11 evidence manifest"
$PY scripts/write_evidence_manifest.py "$OUT" > "$OUT/MANIFEST.md" 2>&1
head -12 "$OUT/MANIFEST.md"

echo "== done: $(ls -1 "$OUT" | wc -l) files in $OUT"
