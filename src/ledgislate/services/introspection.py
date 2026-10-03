"""Introspection never discovers a workspace or loads user adapters."""

from ledgislate._version import __version__
from ledgislate.domain.runtime import RuntimeInfo


def runtime_info() -> RuntimeInfo:
    """Report only implemented operations, without inspecting ambient state."""
    return RuntimeInfo(__version__, ("help", "version", "capabilities"))
