"""The sample report: what the product produces, without running a scan (2026-12-06).

A reviewer who cannot run the project had no way to see a finished report. This
module holds one, built the way a real one is built: a body from
:func:`app.results.export.build_body`, rendered by the same PDF builder and the
same HTML template as any investigation. Nothing here is a special case in the
renderers; the only difference is the body, and the ``sample`` mark it carries,
which every rendering prints above the first result.

The handle is a placeholder this project reserves for its sample report. It does
not belong to a real person, and nothing on the page is a check of any account:
the answers below are sample data, recorded here so the page shows what a real
run produces. The page says both of those things itself, in the band at the top,
in whichever language it is shown in.

The timestamps are fixed. A sample that moved with the clock would change its own
hash every time someone looked at it.
"""

from __future__ import annotations

from typing import Any

from app.results.export import build_body

#: The placeholder handle. Reserved by this project for the sample report; not a
#: person, and not an account on any platform.
SAMPLE_HANDLE = "example-user-0000"

#: When the sample run "happened". Fixed so the page and its hash stay stable.
SAMPLE_CREATED_AT = "2026-12-04T19:12:31Z"
SAMPLE_RUN_AT = "2026-12-04T19:12:44Z"
SAMPLE_ENDED_AT = "2026-12-04T19:13:58Z"
SAMPLE_EXPORTED_AT = "2026-12-04T19:14:05Z"

#: The one target of the sample run.
_TARGET = {"id": 1, "kind": "username", "value": SAMPLE_HANDLE}

#: One row per check, in the words a real check records. The evidence sentences
#: are the shape the collectors write, including the sentence that says what the
#: evidence does not prove.
_FINDINGS: tuple[dict[str, Any], ...] = (
    {
        "id": 11,
        "state": "FOUND",
        "verification_status": "verified",
        "confidence": 0.95,
        "source": {"id": 1, "name": "github", "category": "code_hosting"},
        "public_url": "https://github.com/example-user-0000",
        "evidence_summary": (
            "github returned its own account record for 'example-user-0000', and the record's "
            "'login' field matches the handle exactly. The account exists at the time of the "
            "check; that is not evidence that it belongs to any particular person."
        ),
        "collected_at": "2026-12-04T19:12:47Z",
        "observation_id": 901,
        "observation_count": 1,
    },
    {
        "id": 12,
        "state": "FOUND",
        "verification_status": "verified",
        "confidence": 0.95,
        "source": {"id": 2, "name": "keybase", "category": "identity"},
        "public_url": "https://keybase.io/example-user-0000",
        "evidence_summary": (
            "keybase returned its own account record for 'example-user-0000', and the record's "
            "'username' field matches the handle exactly. The account exists at the time of the "
            "check; that is not evidence that it belongs to any particular person."
        ),
        "collected_at": "2026-12-04T19:12:49Z",
        "observation_id": 902,
        "observation_count": 1,
    },
    {
        "id": 13,
        "state": "FOUND",
        "verification_status": "indicator",
        "confidence": 0.5,
        "source": {"id": 3, "name": "devto", "category": "community"},
        "public_url": "https://dev.to/example-user-0000",
        "evidence_summary": (
            "devto answered HTTP 200 for 'example-user-0000' and the page carries the handle, "
            "but the platform's own record for the account was not available to this check. It "
            "is recorded as an indicator, not a verified account: a page can be a generic "
            "shell, a placeholder or a soft 404."
        ),
        "collected_at": "2026-12-04T19:12:51Z",
        "observation_id": 903,
        "observation_count": 1,
    },
    {
        "id": 14,
        "state": "NOT_FOUND",
        "verification_status": "verified",
        "confidence": 0.9,
        "source": {"id": 4, "name": "gitlab", "category": "code_hosting"},
        "public_url": "https://gitlab.com/example-user-0000",
        "evidence_summary": (
            "gitlab answered HTTP 404 for 'example-user-0000' with its documented absence "
            "signal, and the same host does not answer a route that does not exist that way. "
            "The platform had no account under that handle at the time of the check."
        ),
        "collected_at": "2026-12-04T19:12:53Z",
        "observation_id": 904,
        "observation_count": 1,
    },
    {
        "id": 15,
        "state": "NOT_FOUND",
        "verification_status": "verified",
        "confidence": 0.9,
        "source": {"id": 5, "name": "codeberg", "category": "code_hosting"},
        "public_url": "https://codeberg.org/example-user-0000",
        "evidence_summary": (
            "codeberg answered HTTP 404 for 'example-user-0000' with its documented absence "
            "signal, and the same host does not answer a route that does not exist that way. "
            "The platform had no account under that handle at the time of the check."
        ),
        "collected_at": "2026-12-04T19:12:55Z",
        "observation_id": 905,
        "observation_count": 1,
    },
    {
        "id": 16,
        "state": "NOT_FOUND",
        "verification_status": "verified",
        "confidence": 0.9,
        "source": {"id": 6, "name": "dockerhub", "category": "package_registry"},
        "public_url": "https://hub.docker.com/u/example-user-0000",
        "evidence_summary": (
            "dockerhub answered a JSON record with a null user field for 'example-user-0000', "
            "which is the absence signal its API documents. The platform had no account under "
            "that handle at the time of the check."
        ),
        "collected_at": "2026-12-04T19:12:57Z",
        "observation_id": 906,
        "observation_count": 1,
    },
    {
        "id": 17,
        "state": "NOT_FOUND",
        "verification_status": "indicator",
        "confidence": 0.6,
        "source": {"id": 7, "name": "lichess", "category": "games"},
        "public_url": "https://lichess.org/@/example-user-0000",
        "evidence_summary": (
            "lichess answered HTTP 404 for 'example-user-0000' with the same body it returns for "
            "a route that does not exist, so the platform has no account under that handle at "
            "the time of the check, but that body is also what a wrong URL produces. It is "
            "recorded as an indicator, not a verified absence."
        ),
        "collected_at": "2026-12-04T19:12:59Z",
        "observation_id": 907,
        "observation_count": 1,
    },
    {
        "id": 18,
        "state": "RATE_LIMITED",
        "verification_status": "inconclusive",
        "confidence": None,
        "source": {"id": 8, "name": "hackernews", "category": "community"},
        "public_url": "https://news.ycombinator.com/user?id=example-user-0000",
        "evidence_summary": (
            "hackernews answered HTTP 429 for 'example-user-0000', which is a rate limit rather "
            "than an answer about the account. This is an operational limit on the check: it is "
            "not about the account and says nothing about whether it exists."
        ),
        "collected_at": "2026-12-04T19:13:03Z",
        "observation_id": 908,
        "observation_count": 1,
    },
    {
        "id": 19,
        "state": "ERROR",
        "verification_status": "inconclusive",
        "confidence": None,
        "source": {"id": 9, "name": "mastodon", "category": "social"},
        "public_url": "https://mastodon.social/@example-user-0000",
        "evidence_summary": (
            "The request to mastodon for 'example-user-0000' failed before the platform answered "
            "(total timeout). Nothing was learned about the account: a failure to check is not a "
            "negative finding."
        ),
        "collected_at": "2026-12-04T19:13:31Z",
        "observation_id": 909,
        "observation_count": 1,
    },
)

_PROGRESS = {
    "investigation_id": "sample",
    "status": "completed",
    "total_tasks": 9,
    "completed_tasks": 9,
    "successful_tasks": 7,
    "failed_tasks": 1,
    "cancelled_tasks": 0,
    "interrupted_tasks": 1,
    "skipped_pairs": 3,
    "not_asked_targets": 0,
    "current_source": None,
    "progress_percent": 100,
    "started_at": SAMPLE_RUN_AT,
    "last_update": SAMPLE_ENDED_AT,
}

_PLAN = {
    "skipped_pairs": 3,
    "not_asked_targets": 0,
    "not_asked": [],
    "targets": [{"kind": "username", "value": SAMPLE_HANDLE}],
    "sources": [
        "github",
        "gitlab",
        "codeberg",
        "devto",
        "dockerhub",
        "lichess",
        "hackernews",
        "mastodon",
        "keybase",
    ],
}

_AUDIT = (
    {
        "id": 501,
        "action": "investigation.created",
        "actor": "sample operator",
        "created_at": SAMPLE_CREATED_AT,
        "summary": "The investigation was created for one username, with consent declared.",
        "detail": {"targets": 1, "consent": True},
        "redacted_at": None,
    },
    {
        "id": 502,
        "action": "investigation.run_started",
        "actor": "sample operator",
        "created_at": SAMPLE_RUN_AT,
        "summary": (
            "The run started: 9 pairs queued, 3 pairs left out of the plan because the platform "
            "cannot answer for that kind of identifier."
        ),
        "detail": dict(
            _PLAN,
            total_tasks=9,
            skipped_pairs=3,
            not_asked=[],
        ),
        "redacted_at": None,
    },
    {
        "id": 503,
        "action": "investigation.completed",
        "actor": "sample operator",
        "created_at": SAMPLE_ENDED_AT,
        "summary": "The run finished: 7 of 9 checks in the run answered, 1 failed and 1 interrupted.",
        "detail": {
            "outcome": "completed",
            "total_tasks": 9,
            "completed_tasks": 7,
            "failed_tasks": 1,
            "interrupted_tasks": 1,
        },
        "redacted_at": None,
    },
)


def sample_investigation() -> dict[str, Any]:
    """The sample run, shaped exactly as the API reports a stored one."""
    findings = []
    for finding in _FINDINGS:
        row = dict(finding)
        row["target_id"] = _TARGET["id"]
        row["confidence_explanation"] = None
        findings.append(row)
    return {
        "id": "sample",
        "status": "completed",
        "label": "Sample report",
        "operator": "sample operator",
        "created_at": SAMPLE_CREATED_AT,
        "updated_at": SAMPLE_ENDED_AT,
        "targets": [dict(_TARGET)],
        # A run that restricted nothing records no selection. Naming the nine platforms
        # here made the report claim the run did not request the nine it had just checked.
        "selected_sources": None,
        "findings": findings,
    }


def _reserved_only(investigation: dict[str, Any]) -> None:
    """Refuse a fixture whose target is not the reserved handle.

    The page says, above everything else, that this is not a real person. A body
    carrying a real identifier under that banner is the one thing on this site that
    could embarrass someone, so the guard sits here as well as in the view.
    """
    carried = {
        str(target.get("value") or "").strip()
        for target in (investigation.get("targets") or [])
    }
    if carried != {SAMPLE_HANDLE}:
        raise ValueError(
            "the sample report may only render the reserved handle %r, not %r"
            % (SAMPLE_HANDLE, sorted(carried))
        )


def sample_body(*, app_version: str, schema_head: str) -> dict[str, Any]:
    """The sample report as a body, built by the function every real export uses.

    The version and schema head are passed in rather than stored here: the sample
    demonstrates what this build prints, so they have to come from the running
    application. A fixture that froze its own would age into contradicting
    ``/health``. ``tests/test_report_surface.py`` asserts the served sample prints
    the version the app reports.
    """
    investigation = sample_investigation()
    _reserved_only(investigation)
    return build_body(
        investigation,
        progress=_PROGRESS,
        plan=_PLAN,
        exported_at=SAMPLE_EXPORTED_AT,
        exported_by="sample operator",
        app_version=app_version,
        schema_head=schema_head,
        audit=[dict(entry) for entry in _AUDIT],
        sample={
            "handle": SAMPLE_HANDLE,
            "reserved": True,
        },
    )
