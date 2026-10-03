"""Explicit failures at development verification boundaries."""


class CheckError(RuntimeError):
    """A check cannot establish its requested verification claim."""


class InputChanged(CheckError):
    """Admitted input identities changed or could not be captured consistently."""


class UnavailableEnvironment(CheckError):
    """A required executable or environment is unavailable."""


class ProtocolError(CheckError):
    """Checkpoint or outcome events do not form a complete valid protocol."""
