#!/usr/bin/env bash
# Capture the verification evidence for Phase 3.1 (collector hardening).
#
# Everything here is offline and repeatable: the suite, the per-file counts, the
# generated schema head, the migration chain, and the state of the working tree.
# The live platform capture is deliberately not run here - it contacts third
# parties, so it stays a manual step (see docs/collectors/TESTING.md).
set -euo pipefail
cd "$(dirname "$0")/.."

OUT=phase3-evidence/phase31
mkdir -p "$OUT"

echo "== suite"
./.venv/bin/python -m pytest -q > "$OUT/pytest_full.txt" 2>&1 || {
  echo "the suite failed; see $OUT/pytest_full.txt"
  tail -30 "$OUT/pytest_full.txt"
  exit 1
}
tail -3 "$OUT/pytest_full.txt"

echo "== unit subset"
./.venv/bin/python -m pytest -q -m "not integration" > "$OUT/pytest_unit.txt" 2>&1 || true
tail -2 "$OUT/pytest_unit.txt"

echo "== per-file test counts"
: > "$OUT/test_counts.txt"
total=0
for file in tests/test_*.py; do
  count=$(./.venv/bin/python -m pytest "$file" --collect-only -q 2>/dev/null | grep -c "::" || true)
  printf '%s %s\n' "$count" "$file" >> "$OUT/test_counts.txt"
  total=$((total + count))
done
printf '%s %s\n' "$total" "TOTAL" >> "$OUT/test_counts.txt"
cat "$OUT/test_counts.txt"

echo "== schema head and migration chain"
./.venv/bin/python scripts/write_schema_head.py > "$OUT/schema_head.txt" 2>&1
cat "$OUT/schema_head.txt"
./.venv/bin/alembic heads > "$OUT/alembic_heads.txt" 2>&1
cat "$OUT/alembic_heads.txt"

echo "== working tree"
git rev-parse HEAD > "$OUT/head_commit.txt"
git status --porcelain > "$OUT/git_status.txt"
git diff --stat > "$OUT/diff_stat.txt"
wc -l < "$OUT/git_status.txt" | tr -d ' ' | xargs -I{} echo "changed paths: {}"

echo "evidence written to $OUT"
