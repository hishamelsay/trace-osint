"""The verification spec: what each platform's answer has to show, and the redirect rule.

These tests pin the two things a reviewer has to be able to trust: that the spec is
read from the platform's own declaration rather than written beside it, and that no
platform can claim a negative signal it does not have. They also pin the redirect
rule, because "a redirect is never a verdict" is the rule most likely to rot: both
policies must leave the answer UNKNOWN and differ only in the reason recorded.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.collectors.models import REDIRECT_POLICIES, Platform
from app.collectors.platforms import PLATFORMS, platform_by_name
from app.collectors.verification import Signal, spec_for
from app.core.states import FindingState
from app.engine.models import FetchResult


def _fetch(status: int, *, redirects: tuple[str, ...] = (), headers: dict[str, str] | None = None) -> FetchResult:
    return FetchResult(
        url="https://api.example.test/x",
        status=status,
        body=b"",
        headers=headers or {},
        attempts=1,
        elapsed_seconds=0.01,
        redirects=redirects,
    )


def test_every_admitted_platform_declares_both_sides() -> None:
    """A source that can only confirm, or only deny, is not a source."""
    incomplete = [
        platform.name
        for platform in PLATFORMS
        if platform.enabled_by_default and not spec_for(platform).complete
    ]
    assert incomplete == []


def test_the_only_incomplete_spec_is_the_one_that_cannot_deny() -> None:
    """Reddit has no captured absence shape, and the spec says so instead of guessing."""
    spec = spec_for(platform_by_name("reddit"))

    assert spec.can_confirm
    assert not spec.can_deny
    assert spec.negative == ()
    assert "cannot produce NOT_FOUND" in spec.note


def test_a_negative_side_may_not_rest_on_a_bare_status() -> None:
    """A 404 alone is what a proxy or a wrong URL returns, so it is refused."""
    bare = replace(
        platform_by_name("codeberg"),
        name="bare_status_platform",
        absent_content_types=(),
        absent_body_fields=(),
        enabled_by_default=True,
    )

    with pytest.raises(ValueError, match="HTTP status alone"):
        spec_for(bare)


def test_a_disabled_platform_may_be_held_without_a_negative_side() -> None:
    """Held is a state a platform can be in; the spec reports it rather than raising."""
    held = replace(
        platform_by_name("codeberg"),
        name="held_platform",
        absent_content_types=(),
        absent_body_fields=(),
        enabled_by_default=False,
    )

    spec = spec_for(held)

    assert not spec.complete
    assert spec.note


def test_the_spec_reads_the_platform_rather_than_restating_it() -> None:
    """Editing the declaration changes the spec, which is what makes it reviewable."""
    platform = platform_by_name("codeberg")
    spec = spec_for(platform)

    names = {signal.name for signal in spec.negative}
    assert "absent_content_type" in names
    assert "absent_body_shape" in names
    assert spec.detection == platform.detection
    assert spec.probe_url == platform.api_template


def test_a_status_only_spec_rests_on_the_status_and_quotes_its_capture() -> None:
    """The one shape whose negative signal is a status says where that is recorded."""
    seen = 0
    for platform in PLATFORMS:
        if platform.detection != "html_status":
            continue
        seen += 1
        spec = spec_for(platform)
        names = {signal.name for signal in spec.negative}
        assert names == {"status_discriminator"}, platform.name
        assert spec.complete
        assert platform.status_discriminator_capture
        assert "absent_body_shape" not in names
        assert "absent_content_type" not in names
    assert seen, "no platform declares the status-only shape"


def test_a_declared_probe_endpoint_is_the_one_asked() -> None:
    """A JSON endpoint beats a parsed page, so a declared probe wins."""
    from app.collectors.base import UsernameCollector

    platform = replace(
        platform_by_name("github"),
        name="probe_platform",
        probe_template="https://api.example.test/lookup/{value}",
    )

    assert spec_for(platform).probe_url == "https://api.example.test/lookup/{value}"
    assert UsernameCollector(platform).url_for("octocat") == (
        "https://api.example.test/lookup/octocat"
    )


@pytest.mark.parametrize("policy", REDIRECT_POLICIES)
def test_a_redirect_is_never_a_verdict(policy: str) -> None:
    """Under every policy the answer is UNKNOWN: a redirect is not the platform speaking."""
    from app.collectors.detection import interpret

    platform = replace(platform_by_name("github"), name="redirecting", redirect_policy=policy)
    detection = interpret(platform, "octocat", _fetch(302))

    assert detection.state is FindingState.UNKNOWN
    # Which reason is recorded depends on the policy; that the answer is never a
    # verdict does not. A redirect with no recorded hop is the off-host reading,
    # because nothing says the hop stayed on the platform.
    assert detection.detail["error_class"] in {"redirect_unexpected", "redirect_off_host"}


def test_the_redirect_rule_changes_the_reason_and_not_the_answer() -> None:
    """Same host is a canonical redirect; another host is a wall. Both stay UNKNOWN."""
    from app.collectors.detection import interpret

    platform = replace(
        platform_by_name("github"), name="redirecting", redirect_policy="same_host_followed"
    )

    same_host = interpret(platform, "octocat", _fetch(302, redirects=("https://github.com/octocat",)))
    off_host = interpret(platform, "octocat", _fetch(302, redirects=("https://login.example.test/x",)))

    assert same_host.state is FindingState.UNKNOWN
    assert off_host.state is FindingState.UNKNOWN
    assert same_host.detail["error_class"] == "redirect_unexpected"
    assert off_host.detail["error_class"] == "redirect_off_host"


def test_an_unknown_redirect_policy_is_refused_when_the_platform_is_built() -> None:
    """The vocabulary is closed, so a typo cannot become a rule nobody reviews."""
    with pytest.raises(ValueError, match="redirect policy"):
        replace(platform_by_name("github"), name="typo", redirect_policy="follow_anything")


def test_a_signal_must_be_on_one_side_of_the_question() -> None:
    """A signal with an invented kind would be unreadable in a report."""
    with pytest.raises(ValueError, match="not one of"):
        Signal(name="x", kind="maybe", reads="nothing")


def test_the_spec_serialises_without_response_text() -> None:
    """The spec is a declaration: it carries no body, no header and no handle."""
    payload = spec_for(platform_by_name("keybase")).to_dict()

    assert payload["positive"] and payload["negative"]
    assert "body" not in str(payload).lower() or "absence shape" in str(payload).lower()
    for signal in payload["positive"] + payload["negative"]:  # type: ignore[union-attr]
        assert set(signal) == {"name", "kind", "reads"}


def test_a_platform_is_not_required_to_declare_a_probe_endpoint() -> None:
    """An empty probe_template means the catalog's own endpoint is already JSON."""
    platform = platform_by_name("mastodon")

    assert platform.probe_template == ""
    assert spec_for(platform).probe_url == platform.api_template
