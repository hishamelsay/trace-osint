"""The three series the statistics page prints, counted from rows (2026-12-06).

Nothing here knows about HTML, a language, or a database session. It takes rows that
were already read, counts them, and returns each series with the population it was
counted from. That split is the point: a template that counts for itself is how a
page ends up printing a number no table agrees with.

Every series carries ``total``, the denominator, and ``empty``, so the page can say
"there is nothing to draw" instead of drawing an axis over nothing. A bar's ``key``
is an identifier, not prose: the page resolves it against the catalogue, and a key
the catalogue does not hold is printed as it stands, which is what keeps the
exclusion table's own bucket names verbatim in both editions.
"""

from __future__ import annotations

from typing import Any, Sequence

#: The states that describe the check rather than the target. They are counted apart
#: from a negative result, exactly as the report counts them.
COULD_NOT_CHECK = ("UNKNOWN", "RATE_LIMITED", "ERROR")


def platform_coverage(
    rows: Sequence[dict[str, Any]],
    *,
    order: Sequence[str] = (),
    tokens: dict[str, str] | None = None,
) -> dict[str, Any]:
    """How each examined platform ended up, read from the committed exclusion table.

    The buckets are the verdict strings the file itself carries, so a renamed bucket
    follows the file instead of drifting away from it. ``order`` is the file's own
    order for the counts it keeps - admitted, qualified, excluded - and any verdict
    it does not name keeps the order the rows use.

    ``tokens`` is the file's own bucket map, ``{"capture_pending": "PENDING", ...}``.
    When it is given, every bucket it declares is drawn, at zero if it has no rows:
    a bucket that empties out is a state of the census and stays on the page, while a
    bucket the file does not declare is never invented.
    """
    declared = dict(tokens or {})
    counts: dict[str, int] = {token: 0 for token in declared.values()}
    for row in rows:
        verdict = str(row["verdict"])
        counts[verdict] = counts.get(verdict, 0) + 1
    # The counts table keys are lower case ("admitted") while the row verdicts are
    # upper ("ADMITTED"), and a status may be either - "capture_pending" is lower.
    # Matching case-insensitively keeps every status in the file's own order.
    ranked = {str(name).lower(): index for index, name in enumerate(order)}
    by_token = {token: name for name, token in declared.items()}

    def rank(verdict: str) -> int:
        name = by_token.get(verdict, verdict.lower())
        return ranked.get(name.lower(), len(ranked))

    buckets = sorted(counts, key=rank)
    return {
        "bars": [{"key": verdict, "value": counts[verdict]} for verdict in buckets],
        "total": len(rows),
        "empty": not rows,
    }


def run_outcomes(
    states: dict[str, int],
    *,
    runs: int,
    plans: int,
    skipped: int | None,
) -> dict[str, Any]:
    """Every check the stored runs recorded, by the state it ended in.

    ``skipped`` counts the pairs a run's plan left out, summed from the plan each run
    wrote when it started. It is not a finding and it is not an absence: it says the
    question was never put, and it is ``None`` when no stored run recorded a plan, so
    the page can say that rather than print a zero it did not observe.
    """
    found = int(states.get("FOUND", 0))
    not_found = int(states.get("NOT_FOUND", 0))
    could_not_check = sum(int(states.get(state, 0)) for state in COULD_NOT_CHECK)
    bars = [
        {"key": "found", "value": found},
        {"key": "not_found", "value": not_found},
        {"key": "cnc", "value": could_not_check},
    ]
    if skipped is not None:
        bars.append({"key": "stats_skipped", "value": int(skipped)})
    total = found + not_found + could_not_check
    return {
        "bars": bars,
        "total": total,
        "runs": int(runs),
        "plans": int(plans),
        "skipped": skipped,
        "empty": total == 0 and not skipped,
    }


def confidence_distribution(pairs: Sequence[tuple[float | None, int]]) -> dict[str, Any]:
    """The confidence values actually recorded on found results, counted by value.

    The values are the ones stored, not bands invented to make a chart: a reader can
    find each of these numbers on a result. A found result with no recorded value is
    counted under "not recorded" rather than dropped.
    """
    bars = []
    total = 0
    for value, count in sorted(pairs, key=lambda pair: (pair[0] is None, pair[0] or 0.0)):
        key = "not_recorded" if value is None else ("%.2f" % float(value))
        bars.append({"key": key, "value": int(count)})
        total += int(count)
    return {"bars": bars, "total": total, "empty": total == 0}
