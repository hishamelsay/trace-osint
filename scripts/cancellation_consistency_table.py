"""Compare the two views of a cancelled run: live progress and persisted rows.

Both views are read from the same evidence file, so the table cannot drift from
the run it describes. The comparison uses one definition for both: a task is
cancelled when it had not reached a terminal state, and progress's
``completed_tasks`` is the terminal total, so the successful count is derived as
terminal minus cancelled minus failed.

    ./.venv/bin/python scripts/cancellation_consistency_table.py phase211r-evidence/03_cancellation_stress.json
"""
import json
import sys


def main() -> int:
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    print(f"{'combinations':>13} {'run':>9} {'rows total':>11} {'rows cancelled':>15} "
          f"{'prog cancelled':>15} {'rows completed':>15} {'prog successful':>16} {'agree':>6}")
    print("-" * 112)
    all_agree = True
    for row in data.get("cancellation", []) or []:
        progress = row.get("progress") or {}
        rows = row.get("task_rows_by_status") or {}
        total = row.get("task_rows")
        cancelled = rows.get("cancelled", 0)
        completed = rows.get("completed", 0)
        failed = rows.get("failed", 0)
        derived_successful = progress.get("completed", 0) - progress.get("cancelled", 0) - progress.get("failed", 0)
        agree = (
            progress.get("total") == total
            and progress.get("cancelled") == cancelled
            and progress.get("completed") == total
            and progress.get("failed") == failed
            and derived_successful == completed
        )
        all_agree = all_agree and agree
        print(f"{row.get('combinations'):>13,} {str(row.get('total_seconds')) + ' s':>9} {total:>11,} "
              f"{cancelled:>15,} {progress.get('cancelled'):>15,} {completed:>15,} "
              f"{derived_successful:>16,} {str(agree):>6}")
    print()
    print("progress completed is the terminal total; the successful count is derived from it the")
    print("same way the snapshot derives it, so the two views are compared on one definition.")
    print(f"every row agrees: {all_agree}")
    return 0 if all_agree else 1


if __name__ == "__main__":
    raise SystemExit(main())
