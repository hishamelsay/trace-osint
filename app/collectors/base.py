"""One collector per platform, and the shared code they all use.

A collector owns exactly three things: the platform it speaks for, the handle
validation that platform requires, and the call to the shared interpreter. It
does not perform HTTP itself when it runs inside the engine - the engine's
request manager already enforces the network policy, retries, timeouts and
per-host limits, and a second client would bypass all of that.
"""

from __future__ import annotations

import re
from typing import Mapping, Protocol
from urllib.parse import quote

from app.collectors.control import ControlProbe
from app.collectors.detection import interpret, profile_url
from app.collectors.models import Detection, Platform
from app.core.states import FindingState, TargetKind, VerificationStatus
from app.engine.models import FetchResult


class Fetcher(Protocol):
    """The one method a collector needs from the HTTP layer."""

    async def fetch(
        self, url: str, *, label: str = "", headers: Mapping[str, str] | None = None
    ) -> FetchResult: ...


class UsernameCollector:
    """Check one username against one platform."""

    # The target kinds this collector can answer for. It is a property of the
    # platform, not of a request: a platform with no way to look up an email
    # address must never be handed one, because the request itself discloses the
    # address to that platform and the answer could only be a transport status.
    supported_target_kinds: tuple[str, ...] = (TargetKind.USERNAME.value,)

    def __init__(self, platform: Platform) -> None:
        self._platform = platform
        self._pattern = re.compile(platform.handle_pattern)
        if platform.target_kinds:
            self.supported_target_kinds = tuple(platform.target_kinds)

    @property
    def platform(self) -> Platform:
        """The platform this collector speaks for."""
        return self._platform

    @property
    def name(self) -> str:
        """The platform name, as stored on a source row."""
        return self._platform.name

    def normalise(self, handle: str) -> str:
        """Trim a leading @ and surrounding space from a handle."""
        return handle.strip().lstrip("@").strip()

    def supports_kind(self, kind: str) -> bool:
        """Whether this platform can answer for a target of this kind."""
        return kind in self.supported_target_kinds

    def invalid_reason(self, handle: str) -> str | None:
        """Why this handle cannot be checked here, or None when it can."""
        if not handle:
            return "the handle is empty"
        if not self._pattern.match(handle):
            return (
                f"'{handle}' is not a valid {self._platform.name} handle "
                f"(the platform accepts {self._platform.handle_pattern})"
            )
        return None

    def available(self) -> bool:
        """Whether this build can make the check at all (a key, a credential)."""
        return True

    def unavailable_detection(self, handle: str) -> Detection:
        """The answer for a check this build cannot make. Nothing is sent."""
        return self.rejected(handle, "this build has no credential for the platform")

    def request_headers(self) -> Mapping[str, str] | None:
        """Extra headers a platform's own credential needs, or None."""
        return None

    def url_for(self, handle: str) -> str:
        """The URL this platform is asked at: its probe endpoint when it declares one.

        A documented JSON endpoint beats a parsed page, so a platform that publishes
        one is asked there rather than at the page a person would open.
        """
        template = self._platform.probe_template or self._platform.api_template
        return template.replace("{value}", quote(handle, safe=""))

    def profile_url(self, handle: str) -> str:
        """The public profile URL for one handle."""
        return profile_url(self._platform, handle)

    def interpret(self, handle: str, result: FetchResult) -> Detection:
        """Classify a response that was fetched by someone else."""
        return interpret(self._platform, handle, result)

    def rejected(self, handle: str, reason: str) -> Detection:
        """A detection for a handle that never reached the network."""
        return Detection(
            state=FindingState.UNKNOWN,
            verification=VerificationStatus.INCONCLUSIVE,
            confidence=None,
            evidence=(
                f"The handle was not checked against {self._platform.name}: {reason}. "
                "Nothing was sent to the platform."
            ),
            public_url=None,
        )

    async def check(
        self,
        handle: str,
        *,
        fetcher: Fetcher,
        label: str = "",
        kind: str | None = None,
        probe: ControlProbe | None = None,
    ) -> Detection:
        """Fetch and classify one handle, and calibrate an absence with a control.

        Used by the standalone runner; the engine fetches its own response and
        applies the same control from the probe it owns.

        An absence is cross-checked in the same call: the platform is asked about a
        generated handle that cannot exist, and a ``NOT_FOUND`` stands only when
        that control agrees the captured shape is still what absence looks like
        (see :mod:`app.collectors.control`). ``probe`` is passed in when one
        instance should cover several checks - the runner passes one for a whole
        batch, so a platform's control is issued once rather than once per check.

        The kind is checked before anything is fetched. A collector that speaks for
        usernames must never be handed an email address or a phone number: the
        request itself would disclose the value to the platform for an answer it
        cannot give. (An all-digit phone number without a plus passes a username
        pattern, which is exactly how this would have bitten.)
        """
        if kind is None:
            # A collector with one kind defaults to it, so a caller cannot forget the
            # kind and be silently refused. The kind is still checked below.
            kind = (
                self.supported_target_kinds[0]
                if self.supported_target_kinds
                else TargetKind.USERNAME.value
            )
        if not self.available():
            # A keyed platform with no key must not contact the platform: the request
            # would disclose the identifier for an answer it cannot give.
            return self.unavailable_detection(self.normalise(handle))
        if not self.supports_kind(kind):
            raise ValueError(
                f"the {self.name} collector cannot check a {kind} target "
                f"(it declares {', '.join(self.supported_target_kinds) or 'no kind'})"
            )
        normalised = self.normalise(handle)
        reason = self.invalid_reason(normalised)
        if reason is not None:
            return self.rejected(normalised, reason)
        extra = self.request_headers()
        # Headers are passed only when the platform has its own credential, so a
        # fetcher that speaks the plain interface keeps working unchanged.
        result = await fetcher.fetch(
            self.url_for(normalised),
            label=label or self.name,
            **({"headers": extra} if extra else {}),
        )
        detection = self.interpret(normalised, result)
        # The control is issued in the same call as the real check, so an absence is
        # never reported from a capture this run did not re-confirm.
        return await (probe or ControlProbe(fetcher)).calibrate(self, normalised, detection)
