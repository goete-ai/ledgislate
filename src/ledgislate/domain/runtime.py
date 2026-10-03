"""Immutable description of the code's implemented bootstrap surface."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RuntimeInfo:
    """Static capability names, not claims about a workspace or platform."""

    version: str
    capabilities: tuple[str, ...]
