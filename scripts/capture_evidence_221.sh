#!/usr/bin/env bash
# Evidence bundle for Phase 2.1.1: lazy task planning and batched preparation.
#
# Every file this writes is the output of the command named in it. Nothing here
# is edited by hand. The end-to-end stress numbers come from
# scripts/engine_e2e_stress.py, which is run one size at a time (a 50,000-task
# run does not belong in the same process as a 5,000-task one); its raw JSON is
# copied into this bundle unchanged.
#
#   bash scripts/capture_evidence_221.sh
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1
OUT=phase211-evidence
mkdir -p "$OUT"
PY=./.venv/bin/python

echo "== 01 full test suite"
$PY -m pytest -q > "$OUT/01_pytest_full.txt" 2>&1
tail -3 "$OUT/01_pytest_full.txt"

echo "== 02 plan tests, verbose"
$PY -m pytest tests/test_engine_plan.py -v > "$OUT/02_plan_tests.txt" 2>&1
tail -3 "$OUT/02_plan_tests.txt"

echo "== 03 end-to-end stress, raw JSON"
if [ -f /tmp/stress.json ]; then
  cp /tmp/stress.json "$OUT/03_e2e_stress.json"
else
  echo "no stress JSON at /tmp/stress.json: run scripts/engine_e2e_stress.py first" > "$OUT/03_e2e_stress.json"
fi
$PY - "$OUT/03_e2e_stress.json" > "$OUT/03_e2e_stress_table.txt" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
def line(row):
    prep = row.get("preparation") or {}
    sched = row.get("scheduling") or {}
    return (
        f"{row.get('combinations'):>7} {row.get('persistence','real'):>7} "
        f"plan={row.get('plan_seconds')}s prep={prep.get('seconds')}s "
        f"batches={prep.get('batches')} run={row.get('total_seconds')}s "
        f"plan+prep-peak={row.get('plan_prepare_peak_mib')}MiB "
        f"rss={row.get('peak_rss_mib')}MiB queue={sched.get('max_queue_depth')} "
        f"consumers={sched.get('consumers')} rows={row.get('task_rows_by_status')}"
    )
for key in ("cases", "batch_sweep", "cancellation"):
    print(f"== {key}")
    for row in data.get(key, []) or []:
        print(line(row))
    print()
print("== materialised plan comparison")
for row in data.get("materialised", []) or []:
    print(row)
PY
cat "$OUT/03_e2e_stress_table.txt"

echo "== 04 queue and scheduler tests, verbose"
$PY -m pytest tests/test_engine_queue.py -v > "$OUT/04_queue_tests.txt" 2>&1
tail -3 "$OUT/04_queue_tests.txt"

echo "== 05 preparation batch setting"
{
  echo '$ grep -n task_prepare_batch_size app/core/config.py .env.example'
  grep -n task_prepare_batch_size app/core/config.py .env.example
  echo
  echo '$ python -c "from app.core.config import Settings; print(Settings(_env_file=None).task_prepare_batch_size)"'
  $PY -c "from app.core.config import Settings; print(Settings(_env_file=None).task_prepare_batch_size)"
} > "$OUT/05_settings.txt" 2>&1
cat "$OUT/05_settings.txt"

echo "== 06 migration state"
{
  echo '$ .venv/bin/alembic heads'
  ./.venv/bin/alembic heads 2>&1 | tail -2
  echo
  echo '$ git status --porcelain app/db/schema_head.py'
  git status --porcelain app/db/schema_head.py
  echo "(empty means the generated schema head matches the committed one)"
} > "$OUT/06_migration.txt" 2>&1
cat "$OUT/06_migration.txt"

echo "== 07 import graph"
$PY scripts/import_graph.py > "$OUT/07_import_graph.txt" 2>&1
head -20 "$OUT/07_import_graph.txt"

echo "== 08 repository hygiene"
git status --porcelain > "$OUT/08_repo_hygiene.txt" 2>&1
wc -l < "$OUT/08_repo_hygiene.txt"

echo "== 09 git log"
git log --oneline -12 > "$OUT/09_git_log.txt" 2>&1
cat "$OUT/09_git_log.txt"

echo "== 10 tracked files"
{ echo "\$ git ls-files | wc -l"; git ls-files | wc -l; echo; git ls-files; } > "$OUT/10_tracked_files.txt" 2>&1
head -3 "$OUT/10_tracked_files.txt"

echo "== 11 project tree"
{ echo '$ find app tests scripts docs -type f -name "*.py" -o -name "*.md" -o -name "*.sh" | sort'; \
  find app tests scripts docs -type f \( -name "*.py" -o -name "*.md" -o -name "*.sh" \) | sort; } \
  > "$OUT/11_project_tree.txt" 2>&1
wc -l < "$OUT/11_project_tree.txt"

echo "== 12 test counts"
{
  echo '$ .venv/bin/python -m pytest --collect-only -q | tail -3'
  $PY -m pytest --collect-only -q 2>&1 | tail -3
} > "$OUT/12_test_counts.txt" 2>&1
cat "$OUT/12_test_counts.txt"

echo "== done: $(ls -1 "$OUT" | wc -l) files in $OUT"
