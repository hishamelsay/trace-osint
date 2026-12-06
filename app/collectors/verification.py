"""The verification spec: what a platform's answer has to show before it counts.

Every platform is described by a handful of fields on :class:`~app.collectors.models.Platform`
- the shape it returns, the field that names the account, the statuses and body
shapes its absence is captured in. Read one field at a time those are rules
nobody can review together. This module reads them as one declaration: the
signals that count as positive, the signals that count as negative, the JSON
endpoint that is asked instead of a profile page, and the rule for a redirect.

The spec is derived, never hand-written: :func:`spec_for` builds it from the
platform's own fields, so a catalog entry cannot claim a signal the interpreter
does not read. Two things are enforced here rather than trusted:

* a negative side may not rest on an HTTP status alone. A bare status is what a
  proxy, a CDN or a wrong URL returns; the platform's own shape has to say the
  account is absent. A platform with no documented absence shape keeps an empty
  negative list and simply cannot produce ``NOT_FOUND``, which the spec reports
  as ``can_deny`` false rather than papering over;
* every platform enabled by default has both sides declared. A catalog entry
  that can confirm but not deny is a source that can only ever say "here it is",
  and one that can deny but not confirm is a source whose hits are guesses; the
  suite refuses either in the enabled set.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from app.collectors.models import REDIRECT_POLICIES, Platform  # noqa: F401 - re-exported

#: How a redirect is read. ``refuse`` (the default) records ``UNKNOWN`` with
#: ``redirect_unexpected``; ``same_host_followed`` says the platform's canonical
#: redirects stay on its own host and the transport follows them, so a hop that
#: leaves the host is recorded as ``redirect_off_host``. Neither value turns a
#: redirect into a verdict. Defined on the model, because the platform declares
#: it; re-exported here because this is where the spec is read.

#: The signal kinds. Closed, because the spec is what a reviewer reads to see
#: which side of the question each signal answers.
SIGNAL_KINDS: Final[tuple[str, ...]] = ("positive", "negative")


@dataclass(frozen=True, slots=True)
class Signal:
    """One thing the interpreter reads, and which side of the answer it is on."""

    name: str
    kind: str
    reads: str

    def __post_init__(self) -> None:
        if self.kind not in SIGNAL_KINDS:
            raise ValueError(f"signal {self.name!r} declares kind {self.kind!r}, not one of {SIGNAL_KINDS}")

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "kind": self.kind, "reads": self.reads}


@dataclass(frozen=True, slots=True)
class VerificationSpec:
    """What one platform's answer has to show, on both sides of the question."""

    platform: str
    probe_url: str
    detection: str
    redirect_rule: str
    positive: tuple[Signal, ...]
    negative: tuple[Signal, ...]
    #: Why a side is missing, when one is. Empty on a complete spec.
    note: str = ""

    @property
    def can_confirm(self) -> bool:
        """Whether this platform has a positive signal at all."""
        return bool(self.positive)

    @property
    def can_deny(self) -> bool:
        """Whether this platform has a negative signal beyond an HTTP status."""
        return bool(self.negative)

    @property
    def complete(self) -> bool:
        """Whether both sides are declared, which every catalog entry must be able to say."""
        return self.can_confirm and self.can_deny

    def to_dict(self) -> dict[str, object]:
        return {
            "platform": self.platform,
            "probe_url": self.probe_url,
            "detection": self.detection,
            "redirect_rule": self.redirect_rule,
            "positive": [signal.to_dict() for signal in self.positive],
            "negative": [signal.to_dict() for signal in self.negative],
            "can_confirm": self.can_confirm,
            "can_deny": self.can_deny,
            "complete": self.complete,
            "note": self.note,
        }


def spec_for(platform: Platform) -> VerificationSpec:
    """The verification spec of one platform, read from its own declaration."""
    positive: list[Signal] = []
    negative: list[Signal] = []
    #: The shapes that read a record and check that it names the requested handle.
    record_shapes = {"json_object", "json_array", "json_null_field", "json_absent_marker"}
    if platform.detection in record_shapes:
        positive.append(
            Signal(
                name="identifier_field_matches",
                kind="positive",
                reads=(
                    "a JSON record whose "
                    f"{platform.identifier_field or 'identifier'} field equals the requested "
                    "handle exactly, so a redirect or a rename cannot be read as a hit"
                ),
            )
        )
    if platform.detection == "json_status_word":
        words = ", ".join(str(value) for value in platform.present_status_values)
        absent_words = ", ".join(str(value) for value in platform.absent_status_values)
        path = ".".join(platform.status_path)
        positive.append(
            Signal(
                name="status_word_present",
                kind="positive",
                reads=(
                    f"the platform's own status word at '{path}' is one of {words}, the words its "
                    "recorded capture shows it answering only for a name that is in use"
                ),
            )
        )
        negative.append(
            Signal(
                name="status_word_absent",
                kind="negative",
                reads=(
                    f"the platform's own status word at '{path}' is one of {absent_words}, the "
                    "words its recorded capture shows it answering only for a name nobody holds. "
                    "Any other word - a refusal, a malformed name, a new answer - is recorded as "
                    "unknown, never as either"
                ),
            )
        )
    if platform.detection == "html_marker":
        positive.append(
            Signal(
                name="present_marker_found",
                kind="positive",
                reads=(
                    "the page carries the block "
                    f"('{platform.present_marker}') its recorded capture shows only on the page "
                    "of an account that exists"
                ),
            )
        )
        negative.append(
            Signal(
                name="present_marker_absent",
                kind="negative",
                reads=(
                    "the page answers HTTP 200 without the block "
                    f"('{platform.present_marker}') its recorded capture shows only on the page "
                    "of an account that exists, which is the page it serves for a name nobody "
                    "holds"
                ),
            )
        )
    if platform.detection in ("html_status", "html_present_only"):
        positive.append(
            Signal(
                name="status_confirms",
                kind="positive",
                reads=(
                    "HTTP 200 on the profile address, the status its recorded capture shows for an "
                    "account that exists"
                ),
            )
        )
    if platform.present_status_values and platform.detection != "json_status_word":
        codes = ", ".join(str(value) for value in platform.present_status_values)
        positive.append(
            Signal(
                name="status_value_present",
                kind="positive",
                reads=f"the platform's own status code is one of {codes} and the record is present",
            )
        )

    if platform.absent_status_values and platform.detection != "json_status_word":
        codes = ", ".join(str(value) for value in platform.absent_status_values)
        negative.append(
            Signal(
                name="status_value_absent",
                kind="negative",
                reads=f"the platform's own status code is one of {codes} and no record is returned",
            )
        )
    if platform.detection == "json_array":
        negative.append(
            Signal(
                name="empty_collection",
                kind="negative",
                reads="the endpoint's answer is an empty list, which is the platform's own way of "
                "saying no account matched",
            )
        )
    if platform.detection == "json_null_field":
        negative.append(
            Signal(
                name="null_identifier_field",
                kind="negative",
                reads="the record is JSON null, or the identifier field is null, which the "
                "platform returns only when there is no such account",
            )
        )
    if platform.detection == "json_absent_marker":
        marker = ".".join(platform.absent_marker_path)
        positive.append(
            Signal(
                name="absent_marker_missing",
                kind="positive",
                reads=(
                    "the record names the requested handle and the field the platform adds to a "
                    f"record with no account ({marker}) is not there"
                ),
            )
        )
        negative.append(
            Signal(
                name="absent_marker_present",
                kind="negative",
                reads=(
                    "the record carries the field the platform adds to a record with no account "
                    f"({marker}), which is the platform's own way of saying the handle has none"
                ),
            )
        )
    if platform.absent_content_types:
        types = ", ".join(platform.absent_content_types)
        negative.append(
            Signal(
                name="absent_content_type",
                kind="negative",
                reads=f"the Content-Type is exactly one of {types}, which is the media type the "
                "platform's own absence response carries",
            )
        )
    if platform.absent_body_fields:
        paths = ", ".join(path for path, _pattern in platform.absent_body_fields)
        negative.append(
            Signal(
                name="absent_body_shape",
                kind="negative",
                reads=f"the body parses as JSON with exactly the captured absence shape ({paths}), "
                "each value matching its captured pattern; the text itself is never stored",
            )
        )

    if platform.detection == "html_status":
        codes = ", ".join(str(code) for code in platform.absent_http_statuses)
        negative.append(
            Signal(
                name="status_discriminator",
                kind="negative",
                reads=(
                    f"HTTP {codes} on the profile address, a status the platform's own recorded "
                    "capture shows it returning for an account that does not exist and not for "
                    "one that does"
                ),
            )
        )

    statuses_only = (
        bool(platform.absent_http_statuses)
        and not platform.absent_content_types
        and not platform.absent_body_fields
        and not platform.absent_status_values
        and platform.detection == "json_object"
    )
    note = ""
    if statuses_only:
        if not platform.enabled_by_default:
            # A disabled platform may be held with no absence shape at all: it is
            # in the catalog so its rules are reviewable, and it cannot deny until
            # a clean existing/absent pair is captured. The spec says so instead of
            # pretending a bare status is a signal.
            note = (
                f"{platform.name} declares no absence shape beyond an HTTP status, so it has no "
                "negative signal and cannot produce NOT_FOUND; it is in the catalog disabled, "
                "until a clean existing/absent pair is captured."
            )
            return VerificationSpec(
                platform=platform.name,
                probe_url=platform.probe_template or platform.api_template,
                detection=platform.detection,
                redirect_rule=platform.redirect_policy,
                positive=tuple(positive),
                negative=(),
                note=note,
            )
        raise ValueError(
            f"platform {platform.name!r} declares an absence on an HTTP status alone "
            f"({platform.absent_http_statuses}); a bare status is what a proxy, a CDN or a wrong "
            "URL returns, so it cannot be a negative signal. Declare the media type or the body "
            "shape the platform's absence carries, or leave the platform unable to deny. Where a "
            "recorded capture shows the status itself telling an existing account from a missing "
            "one, declare the status-only shape (``html_status``) and the capture with it."
        )

    if not negative:
        # A platform that can only ever confirm: it is in the catalog disabled until a
        # clean existing/absent pair is captured, and its spec says what it can and
        # cannot claim rather than carrying an absence it cannot support.
        note = (
            f"{platform.name} can only confirm: its shape ({platform.detection}) has no negative "
            "signal, so it never produces NOT_FOUND and an absence on it is recorded as "
            "unconfirmed."
        )

    return VerificationSpec(
        platform=platform.name,
        probe_url=platform.probe_template or platform.api_template,
        detection=platform.detection,
        redirect_rule=platform.redirect_policy,
        positive=tuple(positive),
        negative=tuple(negative),
        note=note,
    )


def specs(platforms: tuple[Platform, ...] | list[Platform]) -> tuple[VerificationSpec, ...]:
    """Every platform's spec, in catalog order."""
    return tuple(spec_for(platform) for platform in platforms)
