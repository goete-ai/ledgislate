"""Frozen profile membership independent of sparse runtime gate projections.

These admitted values contain no catalogue discovery, graph expansion or policy
activation. The authored resolver owns complete matrix expansion before binding
this population to a qualification.
"""

from dataclasses import dataclass
import re
import unicodedata

from .errors import InvalidRequest


_GATE_ID = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
_PROFILE_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_AXIS = re.compile(r"[a-z][a-z0-9_-]*\Z")
_UNRESERVED = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _definition_id(value: object) -> None:
    if (not isinstance(value, str) or not _GATE_ID.fullmatch(value)
            or any(part in {".", ".."} for part in value.split("/"))):
        raise InvalidRequest("invalid gate definition ID")


def _value(value: object, label: str) -> None:
    if (not isinstance(value, str) or not value
            or any(char.isspace() or 0xD800 <= ord(char) <= 0xDFFF
                   or unicodedata.category(char) == "Cc" for char in value)):
        raise InvalidRequest(f"{label} must be a nonblank whitespace-free Unicode string")


def _dimensions(value: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, tuple):
        raise InvalidRequest("instance dimensions must be an immutable tuple")
    names = set()
    for pair in value:
        if not isinstance(pair, tuple) or len(pair) != 2:
            raise InvalidRequest("instance dimensions must be axis/value pairs")
        axis, item = pair
        if not isinstance(axis, str) or not _AXIS.fullmatch(axis):
            raise InvalidRequest("invalid matrix axis name")
        if axis in names:
            raise InvalidRequest("duplicate instance dimension")
        names.add(axis)
        _value(item, "matrix value")
    return tuple(sorted(value))


def instance_id(definition_id: str, dimensions: tuple[tuple[str, str], ...]) -> str:
    """Encode exact UTF-8 dimensions with unambiguous canonical delimiters.

    No Unicode normalization or hashing is used. ASCII unreserved bytes remain
    literal; all other bytes use uppercase percent encoding, including percent,
    comma, equals and brackets. Bare definitions cannot contain those delimiters.
    """
    _definition_id(definition_id)
    canonical = _dimensions(dimensions)
    if not canonical:
        return definition_id

    def encoded(value: str) -> str:
        return "".join(chr(byte) if byte in _UNRESERVED else f"%{byte:02X}"
                       for byte in value.encode("utf-8"))

    return definition_id + "[" + ",".join(
        f"{axis}={encoded(value)}" for axis, value in canonical) + "]"


@dataclass(frozen=True, slots=True)
class ProfileInstance:
    id: str
    definition_id: str
    dimensions: tuple[tuple[str, str], ...]
    requirement: str

    def __post_init__(self) -> None:
        canonical = _dimensions(self.dimensions)
        expected = instance_id(self.definition_id, canonical)
        if self.id != expected:
            raise InvalidRequest("instance ID differs from its definition and dimensions")
        if self.requirement not in ("required", "optional", "disabled"):
            raise InvalidRequest("invalid profile requirement disposition")
        if canonical != self.dimensions:
            object.__setattr__(self, "dimensions", canonical)


@dataclass(frozen=True, slots=True)
class ProfilePopulation:
    profile_id: str
    action: str
    members: tuple[str, ...]
    instances: tuple[ProfileInstance, ...]
    allow_empty: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.profile_id, str) or not _PROFILE_ID.fullmatch(self.profile_id):
            raise InvalidRequest("invalid profile ID")
        _value(self.action, "profile action")
        if type(self.allow_empty) is not bool:
            raise InvalidRequest("empty-profile policy must be a boolean")
        if not isinstance(self.members, tuple):
            raise InvalidRequest("profile members must be an immutable tuple")
        for member in self.members:
            _definition_id(member)
        if len(set(self.members)) != len(self.members):
            raise InvalidRequest("duplicate profile member")
        if (not isinstance(self.instances, tuple)
                or any(not isinstance(item, ProfileInstance) for item in self.instances)):
            raise InvalidRequest("profile instances must be an immutable tuple of ProfileInstance")
        for item in self.instances:
            item.__post_init__()
        if len({item.id for item in self.instances}) != len(self.instances):
            raise InvalidRequest("duplicate profile instance")
        if {item.definition_id for item in self.instances} != set(self.members):
            raise InvalidRequest("profile instances must represent exactly every member")
        members = tuple(sorted(self.members))
        instances = tuple(sorted(self.instances,
                                 key=lambda item: (item.definition_id, item.dimensions)))
        if members != self.members:
            object.__setattr__(self, "members", members)
        if instances != self.instances:
            object.__setattr__(self, "instances", instances)
