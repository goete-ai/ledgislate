"""Typed random identities, algorithm-tagged content digests and canonical JSON.

An identity names one event or entity and is never derived from content. A
digest names bytes and is never an identity: two results with identical messages
are different records. Entropy is supplied by the caller, so this module has no
ambient randomness, clock or I/O.
"""

from dataclasses import dataclass
import hashlib
import json
import re

from .errors import IntegrityFailure, InvalidRequest


class UnknownAlgorithm(InvalidRequest):
    """A digest names an algorithm this version cannot verify."""


# Prefixes are part of the stored form; a kind is never inferred from position.
ID_KINDS = {
    "operation": "op", "result": "res", "candidate": "cand", "qualification": "qual",
    "action": "act", "ticket": "tkt", "capture": "cap", "generation": "gen",
    "repository": "repo", "worktree": "wt",
}
_PREFIXES = {prefix: kind for kind, prefix in ID_KINDS.items()}
_ID = re.compile(r"([a-z]+)_([0-9a-f]{32})\Z")
_ALGORITHMS = {"sha256": (hashlib.sha256, 64)}
_DIGEST = re.compile(r"([a-z0-9]+):([0-9a-f]+)\Z")
MAX_INTEGER = 2**53 - 1


@dataclass(frozen=True, slots=True)
class TypedID:
    """A 128-bit identity whose text form carries its kind."""

    kind: str
    value: str

    def __post_init__(self) -> None:
        if self.kind not in ID_KINDS:
            raise InvalidRequest(f"unknown identity kind: {self.kind!r}")
        if not isinstance(self.value, str) or not re.fullmatch(r"[0-9a-f]{32}", self.value):
            raise InvalidRequest("identity value must be 32 lowercase hexadecimal digits")

    def __str__(self) -> str:
        return f"{ID_KINDS[self.kind]}_{self.value}"


def new_id(kind: str, entropy: bytes) -> TypedID:
    """Form an identity from exactly 16 bytes of caller-supplied entropy."""
    if not isinstance(entropy, bytes) or len(entropy) != 16:
        raise InvalidRequest("identity entropy must be exactly 16 bytes")
    return TypedID(kind, entropy.hex())


def parse_id(text: str, kind: str | None = None) -> TypedID:
    """Parse the stored form, optionally requiring one exact kind."""
    match = _ID.fullmatch(text) if isinstance(text, str) else None
    if match is None or match[1] not in _PREFIXES:
        raise InvalidRequest(f"malformed typed identity: {text!r}")
    found = _PREFIXES[match[1]]
    if kind is not None and found != kind:
        raise InvalidRequest(f"expected a {kind} identity, not {found}")
    return TypedID(found, match[2])


@dataclass(frozen=True, slots=True)
class ObjectID:
    """An algorithm-tagged digest of exact bytes."""

    algorithm: str
    hex: str

    def __post_init__(self) -> None:
        if self.algorithm not in _ALGORITHMS:
            raise UnknownAlgorithm(f"unknown digest algorithm: {self.algorithm!r}")
        if (not isinstance(self.hex, str) or len(self.hex) != _ALGORITHMS[self.algorithm][1]
                or not re.fullmatch(r"[0-9a-f]+", self.hex)):
            raise InvalidRequest(f"malformed {self.algorithm} digest")

    def __str__(self) -> str:
        return f"{self.algorithm}:{self.hex}"


def parse_digest(text: str) -> ObjectID:
    match = _DIGEST.fullmatch(text) if isinstance(text, str) else None
    if match is None:
        raise InvalidRequest(f"malformed object digest: {text!r}")
    return ObjectID(match[1], match[2])


def digest_bytes(data: bytes, algorithm: str = "sha256") -> ObjectID:
    if not isinstance(data, bytes):
        raise InvalidRequest("only exact bytes can be digested")
    if algorithm not in _ALGORITHMS:
        raise UnknownAlgorithm(f"unknown digest algorithm: {algorithm!r}")
    return ObjectID(algorithm, _ALGORITHMS[algorithm][0](data).hexdigest())


def verify_bytes(expected: ObjectID, data: bytes) -> None:
    """Raise unless the bytes have exactly the recorded digest."""
    if not isinstance(expected, ObjectID):
        raise InvalidRequest("verification requires an ObjectID")
    actual = digest_bytes(data, expected.algorithm)
    if actual != expected:
        raise IntegrityFailure(f"content digest mismatch: expected {expected}, found {actual}")


def _check(value: object, path: str) -> None:
    if value is None or type(value) is bool:
        return
    if type(value) is int:
        if abs(value) > MAX_INTEGER:
            raise InvalidRequest(f"integer outside the interoperable range at {path}")
    elif type(value) is str:
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise InvalidRequest(f"string is not valid Unicode at {path}") from None
    elif type(value) in (list, tuple):
        for index, item in enumerate(value):
            _check(item, f"{path}[{index}]")
    elif type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise InvalidRequest(f"object keys must be strings at {path}")
            _check(key, path)
            _check(item, f"{path}.{key}")
    else:
        # Floats are refused entirely: non-finite values have no JSON form and
        # finite ones have no single agreed text. Counts and sizes are integers.
        raise InvalidRequest(f"{type(value).__name__} has no canonical form at {path}")


def canonical_json(value: object) -> bytes:
    """Serialize to the single accepted byte form of a JSON value.

    Keys sort by Unicode code point, separators carry no whitespace and text is
    UTF-8 without normalization, so differently composed strings stay distinct.
    Only null, booleans, bounded integers, strings, arrays and objects exist.
    """
    _check(value, "$")
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def parse_canonical(data: bytes) -> object:
    """Admit only bytes that are already in canonical form."""
    value = parse_recorded(data)
    if canonical_json(value) != data:
        raise InvalidRequest("JSON bytes are not in canonical form")
    return value


def parse_recorded(data: bytes) -> object:
    """Parse bytes already proven equal to a recorded digest of canonical bytes (32.04).

    Only canonical bytes are ever recorded, so re-encoding them to compare
    would repeat work for nothing; duplicate keys and non-integer numbers are
    still refused. Anything not verified against a recorded digest uses
    `parse_canonical`.
    """
    if not isinstance(data, bytes):
        raise InvalidRequest("canonical JSON is exact bytes")

    def pairs(items: list) -> dict:
        result = dict(items)
        if len(result) != len(items):
            raise InvalidRequest("duplicate key in canonical JSON")
        return result

    def refuse(text: str) -> None:
        raise InvalidRequest(f"non-integer number in canonical JSON: {text}")

    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=pairs,
                           parse_float=refuse, parse_constant=refuse)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidRequest(f"malformed canonical JSON: {exc}") from None
    except RecursionError:
        raise InvalidRequest("canonical JSON is nested too deeply") from None
    return value


def digest_value(value: object) -> ObjectID:
    return digest_bytes(canonical_json(value))
