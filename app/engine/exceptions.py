"""Typed engine failures.

Every failure the engine can produce is one of the classes below, so callers
classify outcomes by type instead of matching strings. The classification keeps
transport problems away from findings: nothing here ever means "the account
does not exist". A blocked destination, a timeout and an oversized body are
infrastructure facts, and they are stored as such.
"""

from __future__ import annotations


class EngineError(Exception):
    """Base class for every engine failure."""


class SourceNotApproved(EngineError):
    """The host is not in the registry of approved source hosts.

    The engine never fetches an arbitrary URL supplied by a caller: a request
    may only reach a host that an operator registered as a source.
    """


class BlockedDestination(EngineError):
    """The destination is refused by the network policy.

    Covers non-HTTP schemes, credentials in the URL, loopback, private,
    link-local and reserved addresses, cloud metadata endpoints, and
    non-standard ports.
    """


class ResponseTooLarge(EngineError):
    """The response body exceeded the configured maximum."""


class TooManyRedirects(EngineError):
    """The redirect chain exceeded the configured limit."""


class TransportFailure(EngineError):
    """A network-level failure: connection, TLS, DNS or a truncated body."""


class ConnectTimeout(TransportFailure):
    """Establishing the connection timed out."""


class TotalTimeout(TransportFailure):
    """The whole request exceeded the total timeout."""


class DNSFailure(TransportFailure):
    """The host name could not be resolved."""


class InvestigationNotFound(EngineError):
    """No investigation with that identifier."""


class InvestigationAlreadyRunning(EngineError):
    """A run for this investigation is already active."""


class InvestigationNotRunnable(EngineError):
    """The investigation is in a terminal state and cannot be started."""


class SubscriberLimitReached(EngineError):
    """The event stream already has the maximum number of subscribers."""


class EngineShutdown(EngineError):
    """The engine is shutting down and accepts no new work."""
