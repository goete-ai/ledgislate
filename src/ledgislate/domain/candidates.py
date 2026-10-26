"""Typed candidates: what was captured, how completely and by which adapter.

A candidate is a subject of qualification: a staged tree, an observed
workspace, a branch tip, an integration, a file set or an artifact. Its kind is
part of its identity and is never converted into another kind. The inventory
either accounts for every input or names what is unknown; an empty inventory is
not a substitute for a failed enumeration. These are values only: capturing,
reading files and running Git belong to adapters.
"""

from dataclasses import dataclass, field
import re

from .contracts import Candidate
from .errors import InvalidRequest
from .identity import ObjectID, TypedID, digest_value

Facts = tuple[tuple[str, str], ...]

CANDIDATE_KINDS = ("git.commit", "git.workspace", "git.branch", "git.integration",
                   "fileset", "artifact")
ENTRY_TYPES = ("file", "symlink", "gitlink", "absent")
# How strongly the captured bytes are bound to what a check actually used.
CONSISTENCY_LEVELS = ("immutable", "observation", "imported")
_TAGGED = re.compile(r"[a-z][a-z0-9-]*:[0-9a-f]{8,}\Z")
_MODE = re.compile(r"[0-7]{6}\Z")
_NAME = re.compile(r"[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*\Z")


def _facts(value: object, label: str) -> Facts:
    if not isinstance(value, tuple) or any(
            not isinstance(pair, tuple) or len(pair) != 2
            or not all(isinstance(part, str) for part in pair) or not pair[0].strip()
            for pair in value):
        raise InvalidRequest(f"{label} must be an immutable tuple of string pairs")
    if len({pair[0] for pair in value}) != len(value):
        raise InvalidRequest(f"{label} contains a duplicate key")
    return tuple(sorted(value))


@dataclass(frozen=True, slots=True)
class InventoryEntry:
    """One input by exact path bytes, type, mode and algorithm-tagged identity.

    Paths are relative bytes and are not required to be UTF-8. `absent` records
    a path the contract names that does not exist, which differs from a path
    nobody looked at. Identities name their algorithm, such as `sha1:…` for a
    Git object in a SHA-1 repository; nothing assumes a single hash.
    """

    path: bytes
    type: str
    mode: str = "100644"
    identity: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.path, bytes) or not self.path:
            raise InvalidRequest("inventory paths are nonempty exact bytes")
        parts = self.path.split(b"/")
        if (self.path.startswith(b"/") or b"\x00" in self.path
                or any(part in (b"", b".", b"..") for part in parts)):
            raise InvalidRequest(f"inventory path is not a clean relative path: {self.path!r}")
        if self.type not in ENTRY_TYPES:
            raise InvalidRequest(f"unknown inventory entry type: {self.type!r}")
        if self.type == "absent":
            if self.identity or self.mode != "000000":
                raise InvalidRequest("an absent entry has mode 000000 and no identity")
            return
        if not isinstance(self.mode, str) or not _MODE.fullmatch(self.mode):
            raise InvalidRequest("inventory mode is six octal digits")
        if not isinstance(self.identity, str) or not _TAGGED.fullmatch(self.identity):
            raise InvalidRequest("inventory identity must be an algorithm-tagged digest")

    def encoded(self) -> list:
        return [self.path.hex(), self.type, self.mode, self.identity]


@dataclass(frozen=True, slots=True)
class Inventory:
    """Every captured input, with an explicit marker for what is not known.

    `complete` means the adapter enumerated the whole declared domain. An
    incomplete inventory must say why in `unknown`; a complete one must not.
    """

    entries: tuple[InventoryEntry, ...]
    complete: bool
    unknown: tuple[str, ...] = ()
    # The digest, computed once: the value is immutable (30.02).
    _content: ObjectID | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if (not isinstance(self.entries, tuple)
                or any(not isinstance(item, InventoryEntry) for item in self.entries)):
            raise InvalidRequest("inventory entries must be an immutable tuple of InventoryEntry")
        if type(self.complete) is not bool:
            raise InvalidRequest("inventory completeness must be a boolean")
        if (not isinstance(self.unknown, tuple) or any(
                not isinstance(item, str) or not item.strip() for item in self.unknown)
                or len(set(self.unknown)) != len(self.unknown)):
            raise InvalidRequest("unknown inputs must be distinct nonblank reasons")
        if self.complete == bool(self.unknown):
            raise InvalidRequest(
                "a complete inventory has no unknown inputs and an incomplete one names them")
        for item in self.entries:
            item.__post_init__()
        paths = [item.path for item in self.entries]
        if len(set(paths)) != len(paths):
            raise InvalidRequest("duplicate inventory path")
        present = {item.path for item in self.entries if item.type != "absent"}
        for path in present:
            parts = path.split(b"/")
            if any(b"/".join(parts[:length]) in present for length in range(1, len(parts))):
                raise InvalidRequest("an inventory path is nested inside a non-directory entry")
        object.__setattr__(self, "entries", tuple(sorted(self.entries, key=lambda e: e.path)))
        object.__setattr__(self, "unknown", tuple(sorted(self.unknown)))

    @property
    def content_id(self) -> ObjectID:
        """Digest of the whole inventory, including its completeness marker.

        Computed on first use and kept, since every field it covers is frozen
        (30.02): projecting many gates no longer re-encodes the inventory each time.
        """
        if self._content is None:
            object.__setattr__(self, "_content", digest_value(
                {"entries": [item.encoded() for item in self.entries],
                 "complete": self.complete, "unknown": list(self.unknown)}))
        return self._content


@dataclass(frozen=True, slots=True)
class Provenance:
    """Which adapter captured a candidate, how, and from what context."""

    adapter: str
    adapter_version: str
    consistency: str
    facts: Facts = ()

    def __post_init__(self) -> None:
        if not isinstance(self.adapter, str) or not _NAME.fullmatch(self.adapter):
            raise InvalidRequest("adapter name must be a lowercase dotted identifier")
        if not isinstance(self.adapter_version, str) or not self.adapter_version.strip():
            raise InvalidRequest("adapter version must be a nonblank string")
        if self.consistency not in CONSISTENCY_LEVELS:
            raise InvalidRequest(f"unknown capture consistency level: {self.consistency!r}")
        object.__setattr__(self, "facts", _facts(self.facts, "capture facts"))


@dataclass(frozen=True, slots=True)
class CapturedCandidate:
    """An immutable captured subject of one explicit kind.

    `context` carries action-relevant facts outside the content inventory, such
    as expected parents; `materialization` names the profile under which the
    content would be made available to checks.
    """

    id: TypedID
    kind: str
    inventory: Inventory
    provenance: Provenance
    context: Facts = ()
    materialization: str = "none"

    def __post_init__(self) -> None:
        if not isinstance(self.id, TypedID) or self.id.kind != "candidate":
            raise InvalidRequest("a candidate is identified by a candidate ID")
        if self.kind not in CANDIDATE_KINDS:
            raise InvalidRequest(f"unknown candidate kind: {self.kind!r}")
        if not isinstance(self.inventory, Inventory) or not isinstance(self.provenance, Provenance):
            raise InvalidRequest("a candidate carries its inventory and capture provenance")
        self.inventory.__post_init__()
        self.provenance.__post_init__()
        object.__setattr__(self, "context", _facts(self.context, "candidate context"))
        if not isinstance(self.materialization, str) or not self.materialization.strip():
            raise InvalidRequest("materialization profile must be a nonblank string")

    @property
    def content_id(self) -> ObjectID:
        return self.inventory.content_id

    def admitted(self) -> Candidate:
        """The facts the shared evaluator needs; incompleteness is preserved."""
        return Candidate(str(self.id), str(self.content_id), self.inventory.complete,
                         self.inventory.unknown)


# Candidate kinds whose inventory identities are Git blob IDs (13.02 adds trees).
GIT_BLOB_KINDS = ("git.commit", "git.branch", "git.integration")


def retained_git_blobs(candidate: CapturedCandidate) -> tuple[tuple[str, ObjectID], ...]:
    """Validate owned raw-byte mappings for an invocation's Git blob identities.

    Raw evidence digests and Git blob digests are different namespaces. The
    mapping is retained with the immutable candidate and referenced by ordinary
    generation publication; consumers still verify both hashes of actual bytes.
    """
    import json
    from .identity import parse_digest
    text = dict(candidate.provenance.facts).get("owned_git_blobs")
    if text is None:
        return ()
    try:
        value = json.loads(text)
        expected = {e.identity for e in candidate.inventory.entries
                    if e.type in ("file", "symlink")}
        if candidate.kind not in GIT_BLOB_KINDS or not isinstance(value, dict) or set(value) != expected:
            raise ValueError("mapping does not cover exactly the captured blobs")
        return tuple((key, parse_digest(value[key])) for key in sorted(value))
    except (ValueError, TypeError, InvalidRequest) as error:
        raise InvalidRequest(f"invalid retained Git blob mapping: {error}") from None
