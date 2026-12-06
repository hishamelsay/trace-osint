"""The audit log says the same thing in Arabic, from the entry's own detail.

The stored English sentence is the record and is never rewritten. The Arabic page reads the
same structured detail and renders the same facts, so a committee reading Arabic is not shown
an English paragraph inside an Arabic page.
"""

from __future__ import annotations

from app.web.audit_ar import arabic_summary


def test_a_created_entry_names_the_operator_the_target_and_the_scope() -> None:
    text = arabic_summary(
        "investigation.created",
        {
            "operator": "committee-demo",
            "targets": [{"kind": "username", "value": "octocat"}],
            "selected_sources": ["github", "gitlab"],
            "consent_declared": True,
        },
    )
    assert text is not None
    assert "committee-demo" in text and "octocat" in text
    assert "github" in text and "gitlab" in text
    assert "اسم مستخدم" in text


def test_a_probe_entry_states_the_platform_the_status_and_the_state() -> None:
    text = arabic_summary(
        "probe.recorded",
        {
            "platform": "gitlab",
            "target_kind": "username",
            "target_value": "octocat",
            "http_status": 200,
            "state": "NOT_FOUND",
            "verification_status": "verified",
            "confidence": 0.9,
            "finding_id": 2,
            "observation_id": 2,
        },
    )
    assert text is not None
    for expected in ("gitlab", "octocat", "HTTP 200", "مش موجود", "0.9"):
        assert expected in text


def test_every_action_the_log_can_record_has_an_arabic_sentence() -> None:
    """A new action without Arabic falls back to English, which is visible, so it is caught."""
    from app.audit import AUDIT_ACTIONS

    for action in AUDIT_ACTIONS:
        assert arabic_summary(action, {}) is not None, f"{action} has no Arabic rendering"


def test_an_unknown_action_falls_back_instead_of_inventing_a_sentence() -> None:
    assert arabic_summary("something.new", {"operator": "x"}) is None
