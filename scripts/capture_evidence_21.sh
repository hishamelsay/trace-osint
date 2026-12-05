#!/usr/bin/env bash
# Capture the Phase 2.1 evidence into phase21-evidence/.
# Every file is the verbatim output of the command shown at its top.
set -uo pipefail
cd "$(dirname "$0")/.."
PY=./.venv/bin/python
OUT=phase21-evidence
export TRACE_ENVIRONMENT=test
mkdir -p "$OUT"

{
  echo "# $ $PY -m pytest -q"
  $PY -m pytest -q 2>&1
} > "$OUT/01_pytest_full.txt"

{
  echo "# the four new modules, verbose"
  echo "# $ $PY -m pytest tests/test_engine_pinning.py tests/test_engine_retry_after.py \\"
  echo "#       tests/test_engine_queue.py tests/test_engine_recovery.py -v"
  $PY -m pytest tests/test_engine_pinning.py tests/test_engine_retry_after.py \
      tests/test_engine_queue.py tests/test_engine_recovery.py -v 2>&1
} > "$OUT/02_new_tests_verbose.txt"

{
  echo "# every engine test module, verbose"
  echo "# $ $PY -m pytest tests/test_engine_network.py tests/test_engine_requests.py \\"
  echo "#       tests/test_engine_concurrency.py tests/test_engine_lifecycle.py \\"
  echo "#       tests/test_engine_pinning.py tests/test_engine_retry_after.py \\"
  echo "#       tests/test_engine_queue.py tests/test_engine_recovery.py -v"
  $PY -m pytest tests/test_engine_network.py tests/test_engine_requests.py \
      tests/test_engine_concurrency.py tests/test_engine_lifecycle.py \
      tests/test_engine_pinning.py tests/test_engine_retry_after.py \
      tests/test_engine_queue.py tests/test_engine_recovery.py -v 2>&1
} > "$OUT/03_engine_tests_verbose.txt"

{
  echo "# $ $PY scripts/engine_stress.py"
  $PY scripts/engine_stress.py 2>&1
} > "$OUT/04_stress.txt"

{
  echo "# $ $PY scripts/dns_pinning_demo.py"
  $PY scripts/dns_pinning_demo.py 2>&1
} > "$OUT/05_dns_pinning_demo.txt"

{
  echo "# the security tests for pinning, one line each"
  echo "# $ $PY -m pytest tests/test_engine_pinning.py -v"
  $PY -m pytest tests/test_engine_pinning.py -v 2>&1
} > "$OUT/06_pinning_tests.txt"

{
  echo "# the Retry-After tests, one line each"
  echo "# $ $PY -m pytest tests/test_engine_retry_after.py -v"
  $PY -m pytest tests/test_engine_retry_after.py -v 2>&1
} > "$OUT/07_retry_after_tests.txt"

{
  echo "# the bounded-scheduling tests, one line each"
  echo "# $ $PY -m pytest tests/test_engine_queue.py -v"
  $PY -m pytest tests/test_engine_queue.py -v 2>&1
} > "$OUT/08_queue_tests.txt"

{
  echo "# the startup-recovery tests, one line each"
  echo "# $ $PY -m pytest tests/test_engine_recovery.py -v"
  $PY -m pytest tests/test_engine_recovery.py -v 2>&1
} > "$OUT/09_recovery_tests.txt"

{
  echo "# a crash, then a new process starting against the same database"
  echo "# $ $PY -   (the program is shown in the source, scripts/capture_evidence_21.sh)"
  $PY - 2>&1 <<'PY'
import asyncio
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from app.core.config import Settings
from app.core.logging import configure_logging
from app.core.states import FindingState, InvestigationStatus, TargetKind, VerificationStatus
from app.db.migrations import upgrade_to_head
from app.db.repositories.engine_tasks import EngineTaskRepository
from app.db.repositories.findings import FindingRepository, SourceRepository
from app.db.repositories.investigations import InvestigationRepository, TargetSpec
from app.db.session import Database
from app.engine.manager import InvestigationEngine
from app.engine.models import SourceRegistry, TaskStatus

configure_logging("INFO", "text")


async def main() -> None:
    directory = Path(tempfile.mkdtemp(prefix="trace-recovery-"))
    url = f"sqlite+aiosqlite:///{directory / 'recovery.db'}"
    await upgrade_to_head(url)
    database = Database(url)
    settings = Settings(_env_file=None, environment="test", database_url=url, log_level="INFO", log_format="text")

    async with database.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value=name) for name in ("alice", "bob", "carol")]
        )
        target_ids = [target.id for target in investigation.targets]
        source = await SourceRepository(session).get_or_create(
            "example", category="test", base_url="https://example.com"
        )
        tasks = EngineTaskRepository(session)
        done = await tasks.get_or_create(
            investigation_id=investigation.id, target_id=target_ids[0], source_id=source.id
        )
        await tasks.mark_running(done)
        await tasks.mark_finished(
            done,
            status=TaskStatus.COMPLETED,
            finding_state=FindingState.UNKNOWN.value,
            attempts=1,
            http_status=200,
            error=None,
        )
        running = await tasks.get_or_create(
            investigation_id=investigation.id, target_id=target_ids[1], source_id=source.id
        )
        await tasks.mark_running(running)
        await tasks.get_or_create(
            investigation_id=investigation.id, target_id=target_ids[2], source_id=source.id
        )
        await FindingRepository(session).upsert(
            investigation_id=investigation.id,
            target_id=target_ids[0],
            source=source,
            state=FindingState.UNKNOWN,
            verification_status=VerificationStatus.INCONCLUSIVE,
            evidence_summary="HTTP 200 from example in 0.010s, 2 bytes, 1 attempt(s). Written before the crash.",
            public_url="https://example.com/alice",
        )
        await investigations.set_status(investigation.id, InvestigationStatus.RUNNING)
        investigation_id = investigation.id

    async def dump(label: str) -> None:
        async with database.transaction() as session:
            record = await InvestigationRepository(session).get(investigation_id)
            rows = await EngineTaskRepository(session).list_for_investigation(investigation_id)
            findings = await FindingRepository(session).list_for_investigation(investigation_id)
        print(f"{label}: investigation {record.status}")
        for row in rows:
            print(f"  task target={row.target_id} status={row.status} error={row.error!r}")
        print(f"  findings: {len(findings)} -> {[finding.evidence_summary[:40] for finding in findings]}")

    print("== state left by the crashed process")
    await dump("before")
    print()

    print("== a new process starts: engine.start(schema_verified_revision='0003_engine_tasks')")
    engine = InvestigationEngine(settings=settings, database=database, registry=SourceRegistry(sources=()))
    await engine.start(schema_verified_revision="0003_engine_tasks")
    print("recovery report: " + json.dumps(engine.recovery.to_dict() if engine.recovery else None))
    await dump("after")
    snapshot = await engine.progress(investigation_id)
    print("progress: " + json.dumps(snapshot.to_dict()))
    await engine.shutdown()
    print()

    print("== the same process starts a second time: recovery must change nothing")
    second = InvestigationEngine(settings=settings, database=database, registry=SourceRegistry(sources=()))
    await second.start(schema_verified_revision="0003_engine_tasks")
    print("recovery report: " + json.dumps(second.recovery.to_dict() if second.recovery else None))
    await dump("after the second start")
    await second.shutdown()
    await database.dispose()


asyncio.run(main())
PY
} > "$OUT/10_recovery_log.txt"

{
  echo "# the settings the engine consumes, and where they are defined"
  grep -n "max_concurrent_requests\|per_host_max_concurrent\|request_timeout_seconds\|connect_timeout_seconds\|max_response_bytes\|retry_\|max_redirects\|per_host_min_interval_seconds\|task_queue_size\|sse_\|engine_shutdown_grace_seconds" app/core/config.py
  echo
  echo "# $ grep -c 'TRACE_' .env.example"
  grep -c "TRACE_" .env.example
} > "$OUT/11_settings.txt"

{
  echo "# the migration chain, unchanged by Phase 2.1 (no new migration)"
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
} > "$OUT/12_migration.txt"

{
  echo "# $ $PY scripts/import_graph.py"
  $PY scripts/import_graph.py 2>&1
} > "$OUT/13_import_graph.txt"

{
  echo "# nothing secret, no database and no environment file is tracked"
  echo "\$ git ls-files | grep -Ei '(^|/)(\\.env$|\\.env\\.|.*\\.db$|.*\\.sqlite3$|id_rsa|credentials)' ; echo exit=\$?"
  git ls-files | grep -Ei '(^|/)(\.env$|\.env\.(local|production|development)$|.*\.db$|.*\.sqlite3$|id_rsa|credentials)' | grep -v '\.env\.example'; echo "exit=$?"
  echo
  echo "\$ grep -rIn --include='*.py' -E '(api[_-]?key|secret|password)\\s*=\\s*[\"'\\'']' app/ | wc -l"
  grep -rIn --include='*.py' -E "(api[_-]?key|secret|password)[[:space:]]*=[[:space:]]*[\"']" app/ | wc -l
} > "$OUT/14_repo_hygiene.txt" 2>&1

{
  echo "# $ git log --oneline --stat"
  git log --oneline --stat
} > "$OUT/15_git_log.txt" 2>&1

{
  echo "# $ git ls-files"
  git ls-files
} > "$OUT/16_tracked_files.txt" 2>&1

{
  echo "# every file in the project except .venv, .git and caches"
  find . -path ./.venv -prune -o -path ./.git -prune -o -name __pycache__ -prune \
    -o -name .pytest_cache -prune -o -type f -print | sort | sed 's|^\./||'
} > "$OUT/17_project_tree.txt" 2>&1

{
  echo "# tests per module, as collected"
  $PY -m pytest --collect-only -q 2>&1 | awk -F'::' '/::/ {print $1}' | sort | uniq -c | sort -rn
  echo
  echo "# $ $PY -m pytest --collect-only -q | tail -2"
  $PY -m pytest --collect-only -q 2>&1 | tail -2
} > "$OUT/18_test_counts.txt"

echo "captured:"
wc -l "$OUT"/*.txt | tail -25
