"""Reference-only evidence: a locator and what was known, never owned bytes.

A reference records where evidence lives outside the ledger, the digest and
size observed when it was recorded (if the caller asked for one) and the file
identity at that time. Checking it later only reads a local file; a locator
with another scheme is recorded but never fetched, and nothing is executed.
Owned captures and references are reported with different ownership, and a
policy that requires retained or verified evidence refuses a reference that
cannot meet it.
"""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import stat
from urllib.parse import urlsplit

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest, StorageFailure
from ledgislate.domain.identity import (ObjectID, TypedID, canonical_json, parse_canonical,
                                        parse_digest, parse_id)

from .evidence import read_capture
from .files import FileOps, StateRoot, _OS, read_regular, write_durable
from .format import admit_version
from .publication import _exists
from .representations import object_present, representation

# Availability of evidence, distinct for owned and external material.
OWNED_ORIGINAL, CORRUPT, MISSING = "owned_original", "corrupt", "missing"
AVAILABLE, EXTERNAL_MISSING = "external_available", "external_missing"
CHANGED, UNREADABLE, UNVERIFIED = "external_changed", "external_unreadable", "external_unverified"


@dataclass(frozen=True, slots=True)
class Reference:
    id: TypedID
    locator: str
    digest: ObjectID | None
    size: int | None
    identity: tuple[int, int] | None  # (device, inode) when recorded

    def encoded(self) -> dict:
        return {"schema": 1, "id": str(self.id), "locator": self.locator,
                "digest": None if self.digest is None else str(self.digest), "size": self.size,
                "identity": None if self.identity is None else list(self.identity)}


@dataclass(frozen=True, slots=True)
class Status:
    """How a piece of evidence stands now; `ownership` is owned or external."""

    capture: str
    ownership: str
    availability: str
    detail: str = ""


def _local(locator: str) -> Path | None:
    parts = urlsplit(locator)
    if parts.scheme == "file":
        if parts.netloc not in ("", "localhost"):
            return None
        return Path(parts.path)
    if parts.scheme == "" and locator.startswith("/"):
        return Path(locator)
    return None


def _digest_file(path: Path) -> tuple[ObjectID, int, tuple[int, int]]:
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode):
        raise InvalidRequest(f"{path} is not a regular file")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        opened = os.fstat(descriptor)
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            raise Conflict(f"{path} was replaced while it was being read")
        digest, size = hashlib.sha256(), 0
        while chunk := os.read(descriptor, 1 << 20):
            digest.update(chunk)
            size += len(chunk)
        after = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    if (after.st_size, after.st_mtime_ns) != (size, opened.st_mtime_ns):
        raise Conflict(f"{path} changed while it was being read")
    return ObjectID("sha256", digest.hexdigest()), size, (info.st_dev, info.st_ino)


def _path(root: StateRoot, reference: TypedID):
    return root.path / "references" / f"{reference}.json"


def add_reference(root: StateRoot, reference: TypedID, locator: str, *, digest: bool = True,
                  ops: FileOps = _OS) -> Reference:
    """Record external evidence; with `digest`, read a local file once to bind its bytes."""
    if not isinstance(root, StateRoot):
        raise InvalidRequest("a reference belongs to an admitted state root")
    if not isinstance(reference, TypedID) or reference.kind != "capture":
        raise InvalidRequest("a reference is identified by a capture ID")
    if not isinstance(locator, str) or not locator.strip() or any(c in locator for c in "\0\n"):
        raise InvalidRequest("a locator is a single-line string")
    admit_version(root, ops=ops)
    local = _local(locator)
    observed = (None, None, None)
    if digest:
        if local is None:
            raise InvalidRequest("only a local file locator can be digested; nothing is fetched")
        try:
            observed = _digest_file(local)
        except OSError as error:
            raise StorageFailure(f"cannot read {local}: {error.strerror}") from None
    record = Reference(reference, locator, *observed)
    try:
        ops.mkdir(root.path / "references", 0o700)
    except FileExistsError:
        pass
    except OSError as error:
        raise StorageFailure(f"cannot create references: {error.strerror}") from None
    if _exists(_path(root, reference), ops):
        raise Conflict(f"reference {reference} already exists")
    write_durable(root.path / "references", f"{reference}.json", canonical_json(record.encoded()),
                  token="reference", ops=ops)
    return record


def read_reference(root: StateRoot, reference: TypedID, *, ops: FileOps = _OS) -> Reference:
    value = parse_canonical(read_regular(_path(root, reference), ops=ops))
    if type(value) is not dict or value.get("schema") != 1:
        raise InvalidRequest("reference record is malformed")
    return Reference(parse_id(value["id"], "capture"), value["locator"],
                     None if value["digest"] is None else parse_digest(value["digest"]),
                     value["size"], None if value["identity"] is None else tuple(value["identity"]))


def status(root: StateRoot, capture: TypedID, *, ops: FileOps = _OS,
           checks=None) -> Status:
    """Report ownership and current availability without fetching or repairing.

    `checks` (an `evidence.ObjectChecks`, 30.05) shares object verification
    across one operation.
    """
    if _exists(_path(root, capture), ops):
        reference = read_reference(root, capture, ops=ops)
        local = _local(reference.locator)
        if local is None:
            return Status(str(capture), "external", UNVERIFIED,
                          "locator is not a local file; it is not fetched")
        try:
            os.lstat(local)
        except FileNotFoundError:
            return Status(str(capture), "external", EXTERNAL_MISSING, f"{local} does not exist")
        except OSError as error:
            return Status(str(capture), "external", UNREADABLE, error.strerror or str(error))
        if reference.digest is None:
            return Status(str(capture), "external", UNVERIFIED, "no digest was recorded")
        try:
            digest, _, identity = _digest_file(local)
        except PermissionError as error:
            return Status(str(capture), "external", UNREADABLE, error.strerror)
        except (OSError, InvalidRequest, Conflict) as error:
            return Status(str(capture), "external", UNREADABLE, str(error))
        if digest != reference.digest:
            return Status(str(capture), "external", CHANGED, "content differs from the record")
        detail = "" if identity == reference.identity else "same bytes at a different file"
        return Status(str(capture), "external", AVAILABLE, detail)
    try:
        read_capture(root, capture, ops=ops, checks=checks)
    except IntegrityFailure as error:
        return Status(str(capture), "owned", CORRUPT if "altered" in error.message and
                      _object_present(root, capture, ops) else MISSING, error.message)
    except StorageFailure:
        raise InvalidRequest(f"no capture or reference named {capture}") from None
    # A verified packed member is the exact original bytes, losslessly stored (16.03).
    value = parse_canonical(read_regular(root.path / "staging" / f"{capture}.json", ops=ops))
    packed = representation(root, parse_digest(value["object"]), ops=ops) == "packed"
    return Status(str(capture), "owned", OWNED_ORIGINAL,
                  "lossless packed representation, verified" if packed else "")


def _object_present(root: StateRoot, capture: TypedID, ops: FileOps) -> bool:
    value = parse_canonical(read_regular(root.path / "staging" / f"{capture}.json", ops=ops))
    digest = parse_digest(value["object"])
    return object_present(root, digest, ops=ops)


def require(root: StateRoot, capture: TypedID, *, retained: bool = False,
            verified: bool = False, ops: FileOps = _OS) -> Status:
    """Refuse evidence that does not meet a gate's retention or integrity needs."""
    current = status(root, capture, ops=ops)
    if (retained or verified) and _exists(root.path / "derivations" / f"{capture}.json", ops):
        raise InvalidRequest(f"{capture} is a lossy derivative; it cannot substitute for "
                             "original evidence")
    if retained and current.ownership != "owned":
        raise InvalidRequest(f"{capture} is reference-only; this gate requires retained evidence")
    if (retained or verified) and current.availability not in (OWNED_ORIGINAL, AVAILABLE):
        raise InvalidRequest(f"{capture} is {current.availability}: {current.detail}")
    return current
