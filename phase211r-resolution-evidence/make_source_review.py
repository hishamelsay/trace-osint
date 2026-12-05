"""Build the shutdown source review evidence file for this pass."""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path

REPO = Path('.')
OLD = '52f1220b8f6c93c318eac73069d31e5b39795bab'
OUT: list[str] = []


def emit(text: str = '') -> None:
    OUT.append(text)


def src(rel: str, rev: str | None = None) -> list[str]:
    if rev is None:
        return (REPO / rel).read_text(encoding='utf-8').splitlines()
    done = subprocess.run(['git', 'show', f'{rev}:{rel}'], capture_output=True, text=True, check=True)
    return done.stdout.splitlines()


def block(rel: str, anchor: str, rev: str | None = None) -> str:
    lines = src(rel, rev)
    hits = [i for i, line in enumerate(lines) if anchor in line]
    if not hits:
        return f'(no line containing {anchor!r} in {rel})'
    first = hits[0]
    indent = len(lines[first]) - len(lines[first].lstrip())
    last = len(lines) - 1
    for i in range(first + 1, len(lines)):
        stripped = lines[i].strip()
        if not stripped:
            continue
        current = len(lines[i]) - len(lines[i].lstrip())
        if current <= indent and (
            stripped.startswith('def ')
            or stripped.startswith('async def ')
            or stripped.startswith('class ')
            or stripped.startswith('@')
        ):
            last = i - 1
            break
    while last > first and not lines[last].strip():
        last -= 1
    body = '\n'.join(f'{i + 1:4d} | {lines[i]}' for i in range(first, last + 1))
    where = f'{rel} at {rev[:7]}' if rev else rel
    return f'# {where}, lines {first + 1}-{last + 1}\n{body}'


def section(title: str, *blocks: str) -> None:
    emit(f'\n===== {title} =====\n')
    for item in blocks:
        emit(item)
        emit('')


def main() -> int:
    emit('Phase 2.1.1R final verification - shutdown lifecycle source review')
    emit(
        f'Generated {datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")} from the working '
        f'tree of the repository (branch main, HEAD 9352bd7) with this pass uncommitted changes.'
    )
    emit()
    emit('Every excerpt is cut from the file by an anchor string, so the line numbers match the')
    emit('file that is quoted. The code at 52f1220 is the commit the directive names as the')
    emit('expected HEAD, i.e. the state before this phase fixes.')

    section('1. shutdown(): the entry point and the whole policy (working tree)',
            block('app/engine/manager.py', 'async def shutdown(self)'))
    section('2. The wait on a cancelled run (working tree)',
            block('app/engine/manager.py', 'async def _wait_for_run'))
    section('3. Removing a run from the registry (working tree)',
            block('app/engine/manager.py', 'def _forget'))
    section('4. The transport boundary (working tree)',
            block('app/engine/manager.py', 'async def _release_transport_if_idle'))
    section('5. The run own ending (working tree)',
            block('app/engine/manager.py', 'async def _execute('))
    section('6. The same tail at 52f1220, before the fix',
            block('app/engine/manager.py', 'stuck = remaining', OLD))
    section('7. The terminal event publisher (working tree)',
            block('app/engine/manager.py', 'def _publish_done'))
    section('8. The subscriber close path (working tree)',
            block('app/engine/events.py', 'def close(self)'))
    section('9. The same close path at 52f1220',
            block('app/engine/events.py', 'def close(self)', OLD))
    section('10. Worker persistence boundary (app/engine/worker.py)',
            block('app/engine/worker.py', 'async def execute('),
            block('app/engine/worker.py', 'def _classify('),
            block('app/engine/worker.py', 'async def _persist('))
    section('11. Progress reconciliation (app/engine/progress.py)',
            block('app/engine/progress.py', 'def reconcile(self'))
    section('12. Scheduler cancellation (app/engine/scheduler.py)',
            block('app/engine/scheduler.py', 'async def run('),
            block('app/engine/scheduler.py', 'async def consume('))
    section('13. The deterministic lifecycle tests (tests/test_engine_shutdown.py)',
            block('tests/test_engine_shutdown.py',
                  'async def test_shutdown_reports_a_run_that_ignores_the_grace_window'),
            block('tests/test_engine_shutdown.py',
                  'async def test_a_run_that_finishes_after_shutdown_returns_closes_the_lifecycle'),
            block('tests/test_engine_shutdown.py',
                  'async def test_a_settled_run_is_not_relabelled_by_shutdown'),
            block('tests/test_engine_shutdown.py',
                  'async def test_no_new_run_is_accepted_after_shutdown'),
            block('tests/test_engine_shutdown.py',
                  'async def test_the_transport_is_closed_only_after_every_run_has_stopped'),
            block('tests/test_engine_shutdown.py',
                  'async def test_a_closed_stream_ends_even_when_its_queue_is_full'))

    emit('\n===== What this review establishes =====\n')
    for line in [
        'shutdown() cancels each run once, waits against one shared deadline, cancels the survivors',
        'a second time, and leaves a run that is still alive registered. It never awaits a run to',
        'completion, so the run continues after shutdown() returns.',
        '',
        'A run that outlives the window is removed from _runs and given its terminal event by its',
        'own _execute coroutine, which also reconciles its counters from the persisted rows and',
        'calls _release_transport_if_idle(). The last run to end therefore closes the HTTP manager,',
        'and a second shutdown() closes it too if nobody else did: _shutdown_complete is set only',
        'when _runs is empty.',
        '',
        'At 52f1220 the tail set _shutdown_complete = True unconditionally and closed the transport',
        'only in the elif branch, so a run left alive left the transport open for the life of the',
        'process and no later shutdown() retried. It also re-persisted every run it had seen stop,',
        'including a run that had already recorded its own ending, which could relabel a completed',
        'investigation as cancelled.',
        '',
        'Nothing reconciles a stuck run while it may still write: its rows stay unfinished and the',
        'next startup recovery closes them as interrupted. No new run can start once _shutting_down',
        'is set.',
        '',
        'Subscription.close() at 52f1220 dropped the close sentinel when the queue was full, so a',
        'subscriber that had fallen behind never saw its stream end.',
    ]:
        emit(line)

    sys.stdout.write('\n'.join(OUT) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
