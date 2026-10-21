"""The registered content normalizer identities (24.02).

The domain names which versioned normalizers exist, so a catalogue naming any
other is refused; the implementations are reviewed product code in
`services.normalizers`, which must register exactly these names. Adding a
version is a new identity, so upgrading a gate's normalizer is a policy revision.
"""

from .errors import InvalidRequest

NAMES = frozenset({"whitespace@1", "python-comments@1"})


def require(name: object) -> str:
    """A registered normalizer identity, or InvalidRequest."""
    if not isinstance(name, str) or name not in NAMES:
        raise InvalidRequest(f"unknown normalizer {name!r}; registered: "
                             f"{', '.join(sorted(NAMES))}")
    return name


__all__ = ["NAMES", "require"]
