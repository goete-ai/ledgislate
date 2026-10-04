"""Typed application failures with codes independent of display text."""

from typing import ClassVar


class LedgislateError(Exception):
    """Base for expected application failures exposed at public boundaries."""

    code: ClassVar[str] = "internal_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidRequest(LedgislateError):
    """Arguments do not describe a supported invocation."""

    code = "invalid_request"


class UnsupportedCapability(LedgislateError):
    """The requested operation has not been implemented."""

    code = "unsupported_capability"


class Conflict(LedgislateError):
    """A proposed transition no longer matches its captured preconditions."""

    code = "conflict"


class PendingRecovery(Conflict):
    """Another operation's publication is pending and needs explicit recovery."""

    code = "pending_recovery"


class NotReady(LedgislateError):
    """The complete required population does not qualify an action."""

    code = "not_ready"


class IntegrityFailure(LedgislateError):
    """Supplied bytes or records contradict their recorded identity."""

    code = "integrity_failure"


class StorageFailure(LedgislateError):
    """The local filesystem refused or could not complete a state operation."""

    code = "storage_failure"
