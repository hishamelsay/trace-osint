"""Value objects for the collector layer.

A :class:`Platform` is the whole description of a public source: where its API
lives, which JSON shape it returns, which field carries the account identifier,
and where its policy is published. A :class:`Detection` is the answer to one
check - what was observed, how strong the evidence is, and what a reader is
allowed to conclude from it.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, Mapping

from app.core.states import FindingState, VerificationStatus

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.collectors.result import CheckResult

#: The response shapes the interpreter can read. ``page`` was one until round 7: it read
#: "the handle appears in the body" as existence, which a "no such account" page also
#: satisfies. It is refused rather than approximated.
SUPPORTED_DETECTIONS: tuple[str, ...] = (
    "json_object",
    "json_array",
    "json_null_field",
    "json_absent_marker",
    "json_status_word",
    "html_status",
    "html_marker",
    "html_present_only",
)

#: Default handle shape: letters, digits, dot, dash and underscore, 1-39 chars.
DEFAULT_HANDLE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,38}$"

#: Challenge systems a platform can sit behind. Declared per platform when the
#: capture shows the platform answering with a challenge rather than its own
#: answer: a declared-protected platform can never produce ``NOT_FOUND``, because
#: a challenge page is not the platform saying anything about the account. The
#: vocabulary is closed so a reviewer can see every value a catalog entry may use.
PROTECTIONS: tuple[str, ...] = ("", "cloudflare", "akamai", "datadome", "imperva")

#: How a redirect is read. Kept beside the model because a platform declares it,
#: and re-exported from :mod:`app.collectors.verification`, which builds the spec
#: a reviewer reads. The two are the same tuple, not two copies.
#:
#: Neither value turns a redirect into a verdict. ``refuse`` records an unfollowed
#: redirect as ``UNKNOWN`` with ``redirect_unexpected``. ``same_host_followed``
#: declares that the platform's canonical redirects stay on its own host and are
#: followed by the transport's validated redirect policy, so a hop that leaves the
#: host is recorded as ``redirect_off_host`` - a wall or a parking page rather than
#: the platform's own answer - and one that stays is recorded as the canonical
#: redirect it is. Both remain ``UNKNOWN``.
REDIRECT_POLICIES: tuple[str, ...] = ("refuse", "same_host_followed")


@dataclass(frozen=True, slots=True)
class Platform:
    """One public platform a username can be checked against.

    ``detection`` names the response shape the interpreter should expect:

    * ``json_object`` - a JSON object for the account, or 404 when there is none
    * ``json_array`` - a JSON list that is empty when there is no such account
    * ``json_null_field`` - a JSON object whose identifier field is null, or
      absent altogether, when there is no such account
    * ``json_absent_marker`` - a JSON object that names the handle either way and
      carries a field the platform adds only when there is no such account
    ``page`` is not one of them: an HTML page cannot tell an account that exists from one
    that does not (the same page names the handle in a "does not exist" message, and a
    short handle matches inside other words), and no platform here publishes a documented
    absence marker for a page. A shape that cannot distinguish the two is refused when the
    platform is built, rather than stored as a guess.

    ``identifier_field`` is the field the platform itself uses to name the
    account. A match is only reported when that field equals the requested
    handle, so a redirect, a rename or an error page cannot be read as a hit.
    """

    name: str
    category: str
    api_template: str
    profile_template: str
    detection: str

    def __post_init__(self) -> None:
        """Refuse a response shape this collector cannot read without guessing."""
        if self.detection not in SUPPORTED_DETECTIONS:
            raise ValueError(
                f"platform {self.name!r} declares detection {self.detection!r}, which this "
                f"collector does not support; supported shapes are {SUPPORTED_DETECTIONS}"
            )
        if self.detection == "html_status":
            # A status-only shape is admitted only where a capture on record shows the
            # platform's own status code telling an existing account from a missing one.
            # Without that capture the status is what a proxy or a wrong URL returns,
            # so the platform cannot deny and must not be built around this shape.
            if not self.status_discriminator_capture:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'html_status' without a "
                    "status_discriminator_capture; a bare status is what a proxy, a CDN or a "
                    "wrong URL returns, so the capture showing it discriminates is required"
                )
            if not self.absent_http_statuses:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'html_status' with no "
                    "absent_http_statuses; the status-only shape reads the absence from the "
                    "status, so the capture has to say which status the absence answered"
                )
            # The status the capture proves is the status this shape reads. It is usually
            # 404, but a site may answer 410 for an account it will not show, and the
            # capture is the evidence either way: demanding 404 specifically would refuse
            # a measured platform and, worse, invite writing 404 into a list the probes
            # never produced.
            if self.absent_body_fields or self.absent_content_types or self.absent_status_values:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'html_status' together with a "
                    "body, media-type or platform-code absence shape; the status-only shape "
                    "reads the status and nothing else"
                )
        if self.detection == "json_status_word":
            # A status word is read instead of a record, so there is no record to
            # name the handle and no identifier field to check.
            if not self.status_path:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'json_status_word' without a "
                    "status_path; the word is the whole answer, so the path to it has to be "
                    "declared"
                )
            if not self.absent_status_values or not self.present_status_values:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'json_status_word' without both "
                    "word sets; a word in neither set is unknown, so an empty side means the "
                    "platform can never answer that way"
                )
            words = tuple(self.absent_status_values) + tuple(self.present_status_values)
            if not all(isinstance(word, str) for word in words):
                raise ValueError(
                    f"platform {self.name!r} declares numeric status values on 'json_status_word'; "
                    "this shape reads a word, and a numeric code belongs to 'json_object'"
                )
            if self.identifier_field or self.absent_marker_path:
                raise ValueError(
                    f"platform {self.name!r} declares an identifier field or an absent marker on "
                    "'json_status_word'; this shape reads the status word and never a record"
                )
            if not self.status_discriminator_capture:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'json_status_word' without a "
                    "status_discriminator_capture; the words mean what a capture shows them to "
                    "mean"
                )
        if self.detection == "html_marker":
            if not self.present_marker:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'html_marker' without a "
                    "present_marker; the marker is the whole signal"
                )
            if not self.status_discriminator_capture:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'html_marker' without a "
                    "status_discriminator_capture; the marker means what a capture shows it to "
                    "mean"
                )
            if self.absent_http_statuses or self.absent_content_types or self.absent_body_fields:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'html_marker' together with an "
                    "absence by status or body shape; this shape reads one marker, and a status "
                    "is not its signal"
                )
        if self.detection == "html_present_only":
            if not self.status_discriminator_capture:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'html_present_only' without a "
                    "status_discriminator_capture; the shape confirms from a status, so the "
                    "capture showing that status is required"
                )
            if (
                self.absent_http_statuses
                or self.absent_content_types
                or self.absent_body_fields
                or self.absent_status_values
                or self.absent_marker_path
            ):
                raise ValueError(
                    f"platform {self.name!r} declares detection 'html_present_only' together with "
                    "an absence signal; this shape can only ever confirm, so an absence declared "
                    "beside it would be a claim it cannot support"
                )
        if self.detection == "json_absent_marker":
            # The marker is the whole absence signal, and the record's own name is
            # the whole presence signal, so a declaration without either is a shape
            # that cannot answer.
            if not self.absent_marker_path:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'json_absent_marker' without an "
                    "absent_marker_path; this shape reads the field the platform adds to a "
                    "record with no account, so the path to that field has to be declared"
                )
            if not self.identifier_field:
                raise ValueError(
                    f"platform {self.name!r} declares detection 'json_absent_marker' without an "
                    "identifier_field; a record has to name the requested handle before a "
                    "missing marker can be read as an existing account"
                )
        elif self.absent_marker_path:
            raise ValueError(
                f"platform {self.name!r} declares an absent_marker_path with detection "
                f"{self.detection!r}; only 'json_absent_marker' reads a marker"
            )
        if self.protection not in PROTECTIONS:
            raise ValueError(
                f"platform {self.name!r} declares protection {self.protection!r}, which is "
                f"not one of {PROTECTIONS}"
            )
        if self.redirect_policy not in REDIRECT_POLICIES:
            raise ValueError(
                f"platform {self.name!r} declares redirect policy {self.redirect_policy!r}, "
                f"which is not one of {REDIRECT_POLICIES}"
            )

    @property
    def label(self) -> str:
        """The platform's name as a reader sees it: its display name, or the id."""
        return self.display_name or self.name

    @property
    def rule_fingerprint(self) -> str:
        """A digest of the declaration that decides what this platform's answers mean.

        Every field that changes a verdict is in it, so editing a rule changes the
        fingerprint and a reviewer can see that the rule was re-cut - and, beside
        the fixture's confirmation date, how old the rule is. The URL templates are
        deliberately outside it: where a platform is asked is a source-row fact
        (Decision Y), not a rule about what its answer means.
        """
        rule = {
            "detection": self.detection,
            "identifier_field": self.identifier_field,
            "identifier_path": list(self.identifier_path),
            "record_wrapper": list(self.record_wrapper),
            "absent_marker_path": list(self.absent_marker_path),
            "present_marker": self.present_marker,
            "status_discriminator_capture": self.status_discriminator_capture,
            "scan_all_records": self.scan_all_records,
            "status_path": list(self.status_path),
            "absent_status_values": list(self.absent_status_values),
            "present_status_values": list(self.present_status_values),
            "absent_http_statuses": list(self.absent_http_statuses),
            "absent_content_types": list(self.absent_content_types),
            "absent_body_fields": [list(pair) for pair in self.absent_body_fields],
            "absent_shape_shared_with_route": self.absent_shape_shared_with_route,
            "handle_pattern": self.handle_pattern,
            "protection": self.protection,
            "redirect_policy": self.redirect_policy,
        }
        canonical = json.dumps(rule, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    identifier_field: str | None
    policy_url: str
    policy_note: str
    rate_limit_note: str
    base_url: str
    handle_pattern: str = DEFAULT_HANDLE_PATTERN
    #: Which kinds of identifier this platform can answer for. A platform that can
    #: look up an email address says so here, and only here: the collector reads it,
    #: so a platform is never handed a kind it cannot answer for.
    target_kinds: tuple[str, ...] = ("username",)
    identifier_path: tuple[str, ...] = ()
    requires_auth: bool = False
    notes: str = ""
    #: How the platform is written for a reader, when its id is not how it is written.
    #: The id stays the key a run stores and a request names: this is only the label,
    #: so ``github`` is checked and recorded as ``github`` and read as "GitHub".
    display_name: str = ""
    #: Whether a new installation should check this platform without an explicit
    #: decision. A platform that has not been verified against a live endpoint
    #: stays in the catalog (so its rules are reviewable and it can be enabled
    #: deliberately) but is not registered by default.
    enabled_by_default: bool = True
    #: Why the platform is not enabled by default. Required when
    #: ``enabled_by_default`` is False.
    disabled_reason: str = ""
    #: Path to a platform-level status code that has to be read before the
    #: identifier field can be trusted. Keybase answers HTTP 200 with its own
    #: code of 205 and no record at all for an unknown username, so the code is
    #: the absence signal and the missing record is not.
    status_path: tuple[str, ...] = ()
    #: Values of that code that mean "no such account".
    absent_status_values: tuple[int | str, ...] = ()
    #: Values of that code that mean "the record is here". A code outside both
    #: sets is reported as unknown, never guessed either way.
    present_status_values: tuple[int | str, ...] = ()
    #: Extra facts to copy into ``Detection.detail``, as ``(key, path)`` pairs.
    #: Only short, fixed-vocabulary values are copied - never free text.
    detail_fields: tuple[tuple[str, tuple[str, ...]], ...] = ()
    #: Path to a list whose first element is the account record, for platforms
    #: that wrap a single record in a list (Keybase returns ``them`` as a
    #: one-element list). Empty means the record is the body itself.
    record_wrapper: tuple[str, ...] = ()
    #: For ``json_absent_marker``: the path to the field the platform adds to a
    #: record that has no account. Present is an absence, missing is a record that
    #: still has to name the requested handle before it is reported.
    absent_marker_path: tuple[str, ...] = ()
    #: For ``html_marker``: a literal the platform's own page carries for an account
    #: that exists and does not carry for one that does not (Telegram's
    #: ``tgme_page_title`` block). Both answers are HTTP 200, so the status says
    #: nothing and this block is the whole signal. The body is searched for the
    #: literal and nothing else is read from it.
    present_marker: str = ""
    #: For ``json_array``: scan every record (default) or only the first one.
    #: A search endpoint that returns several records must be searched, not
    #: sampled.
    scan_all_records: bool = True
    #: Exact media types the platform uses for its own absent-account response:
    #: the Content-Type header is parsed to the part before the first ";" and
    #: compared for equality, never as a substring. An empty tuple means the
    #: platform has no documented 404 absence shape, so a 404 from it is never
    #: read as an absence - which is the honest reading, because a proxy, a CDN or
    #: a WAF answers 404 in exactly that situation.
    absent_content_types: tuple[str, ...] = ()
    #: The captured absent-account body as ``(leaf path, pattern)`` pairs, where a
    #: leaf path is a dotted path into the JSON body (``message``,
    #: ``error.type``). The body must parse as JSON, its set of leaf paths must
    #: equal the declared paths exactly - an extra key is a different shape, not a
    #: match - and each declared value must fullmatch its pattern from end to end,
    #: case-insensitively at most. Patterns are matched against the value, never
    #: searched over the whole body, and the body text itself is never stored.
    absent_body_fields: tuple[tuple[str, str], ...] = ()
    #: Whether the platform's 404 for a missing account has the same body it
    #: returns for a route that does not exist. Captured per platform in
    #: ``phase3-evidence/phase324/``: when it is true the shape cannot tell an
    #: absence from a wrong URL, so the absence is recorded as the weaker claim
    #: (an indicator, not a verified finding).
    absent_shape_shared_with_route: bool = False
    #: The HTTP statuses that can carry this platform's absence. 404 for almost
    #: every API; a few reject an unknown handle with 400 instead, which is still
    #: the platform's own answer and not a failed check. The body must still match
    #: the declared absent shape - the status alone is never enough.
    absent_http_statuses: tuple[int, ...] = (404,)
    #: For ``html_status`` only: the capture that shows this platform's status code
    #: distinguishing an existing account from a missing one, from the network that
    #: will run it. A platform without this sentence cannot be built around the
    #: status-only shape, because a bare 404 is also what a proxy returns.
    status_discriminator_capture: str = ""
    #: The challenge system the platform sits behind, when the capture shows one
    #: (:data:`PROTECTIONS`). A declared-protected platform answers a challenge with
    #: ``UNKNOWN`` and the reason recorded, and can never produce ``NOT_FOUND``: a
    #: challenge page is not the platform speaking about the account. Empty means no
    #: challenge was observed, not that the platform has none.
    protection: str = ""
    #: A JSON endpoint to ask instead of the profile page, when the platform
    #: publishes one. A documented API answer beats a parsed page every time, so a
    #: platform whose page would have to be read sets this and is checked through
    #: it. Empty means the catalog's ``api_template`` is already the JSON endpoint.
    probe_template: str = ""
    #: How a redirect from the endpoint is read (:data:`REDIRECT_POLICIES`).
    #: A redirect is never the platform speaking about the account, so both values
    #: record ``UNKNOWN``; they differ in what the evidence says the hop was.
    redirect_policy: str = "refuse"
    #: Which catalog tier this entry belongs to is *computed* from its fixture and
    #: its last self-check (see :mod:`app.collectors.fixtures`), not declared here:
    #: a tier that cannot go stale would be a tier nobody can trust.


@dataclass(frozen=True, slots=True)
class Detection:
    """The result of checking one handle against one platform.

    ``state`` is what the project's existing schema stores. ``verification``
    and ``confidence`` describe the *evidence*, never the probability that two
    accounts belong to the same person: that claim is out of scope.
    """

    state: FindingState
    verification: VerificationStatus
    confidence: float | None
    evidence: str
    public_url: str | None = None
    http_status: int | None = None
    detail: Mapping[str, Any] = field(default_factory=dict)

    @property
    def is_definitive(self) -> bool:
        """Whether the detection says something about the target itself."""
        return self.state in (FindingState.FOUND, FindingState.NOT_FOUND)

    def as_result(
        self, *, platform: str, handle: str, redirect_rule: str = "refuse"
    ) -> "CheckResult":
        """This detection in the one normalised shape every consumer reads.

        Imported here rather than at module scope because the result contract is a
        reading of a detection: the dependency runs one way, and a cycle between the
        two modules would make the model import the projection that imports it.
        """
        from app.collectors.result import result_from_detection

        return result_from_detection(
            self, platform=platform, handle=handle, redirect_rule=redirect_rule
        )
