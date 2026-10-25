"""Retention inputs read from a state root: attachments, leases and pins (16.02).

Explicit pins live in `retention-pins.json` beside the ledger and are
replaced atomically under the writer lock, only if unchanged since read.
Attachments are the retained capture records (their objects, including every
file of a directory manifest, and any recorded derivation); leases are the
staging holds. Reading changes nothing.
"""

import os

from ledgislate.domain.errors import Conflict, InvalidRequest, LedgislateError
from ledgislate.domain.holds import Attachment, Lease
from ledgislate.domain.identity import (ObjectID, canonical_json, digest_bytes,
                                        parse_canonical, parse_id)

from .evidence import read_capture_metadata
from .files import FileOps, StateRoot, _OS, acquire_writer_lock, read_regular, write_durable
from .format import admit_version
from .publication import _exists, sweep_temporaries

PINS = "retention-pins.json"
_EMPTY = digest_bytes(b"")


def load_pins(root: StateRoot, *, ops: FileOps = _OS) -> tuple[dict[str, str], ObjectID]:
    """Explicit pins (capture -> reason) and the digest to present when saving."""
    if not isinstance(root, StateRoot):
        raise InvalidRequest("pins belong to an admitted state root")
    admit_version(root, ops=ops)
    path = root.path / PINS
    if not _exists(path, ops):
        return {}, _EMPTY
    data = read_regular(path, ops=ops)
    value = parse_canonical(data)
    if (type(value) is not dict or value.get("schema") != 1 or set(value) != {"schema", "pins"}
            or type(value["pins"]) is not dict
            or any(not isinstance(k, str) or not isinstance(v, str) or not v.strip()
                   for k, v in value["pins"].items())):
        raise InvalidRequest(f"{PINS} is malformed or of an unknown schema")
    return dict(value["pins"]), digest_bytes(data)


def save_pins(root: StateRoot, pins: dict[str, str], expected: ObjectID, *,
              ops: FileOps = _OS, wait: float = 0.0) -> None:
    for capture in pins:
        parse_id(capture, "capture")
    with acquire_writer_lock(root, ops=ops, wait=wait):
        sweep_temporaries(root, ops)
        previous, digest = load_pins(root, ops=ops)
        if digest != expected:
            raise Conflict("retention pins changed since they were read")
        # A pin serializes with maintenance's tombstones under this lock: it
        # either lands first (and is honoured) or finds the deletion (16.06).
        deleted = sorted(c for c in pins if c not in previous
                         and _exists(root.path / "tombstones" / f"{c}.json", ops))
        if deleted:
            raise Conflict(f"cannot pin {', '.join(deleted)}: its payload was deleted by a "
                           "retention policy")
        write_durable(root.path, PINS, canonical_json({"schema": 1, "pins": dict(sorted(
            pins.items()))}), replace=True, token="pins", ops=ops)


def _objects(root: StateRoot, capture, ops: FileOps) -> tuple[str, ...]:
    """The objects a capture stores, from its metadata alone (27.02).

    A directory's file objects come from its manifest, a small object read
    and checked against its digest; no file payload is read. A missing or
    damaged manifest leaves the record's own object.
    """
    record = read_capture_metadata(root, capture, ops=ops)
    objects = {str(record.object)}
    if record.kind == "directory":
        from .representations import read_object
        try:
            data = read_object(root, record.object, ops=ops)
            manifest = parse_canonical(data) if data is not None else None
            objects |= {identity for _, kind, _, identity, _ in manifest["entries"]
                        if kind == "file"} if manifest is not None else set()
        except (LedgislateError, KeyError, TypeError, ValueError):
            pass
    return tuple(sorted(objects))


def load_attachments(root: StateRoot, *, ops: FileOps = _OS) -> tuple[Attachment, ...]:
    """Every retained capture record as an attachment, from metadata only.

    Payloads are not read or verified here (27.02): retention planning,
    deletion and reachability need which objects a capture stores, not their
    bytes. Integrity checking verifies payloads separately.
    """
    folder = root.path / "staging"
    if not folder.is_dir():
        return ()
    derivations = root.path / "derivations"
    found = []
    for name in sorted(os.listdir(folder)):
        if name.startswith(".") or not name.endswith(".json"):
            continue
        capture = parse_id(name[:-5], "capture")
        objects = _objects(root, capture, ops)
        derived = None
        record = derivations / f"{capture}.json"
        if record.is_file():
            derived = parse_canonical(read_regular(record, ops=ops)).get("original")
        found.append(Attachment(str(capture), objects, derived))
    return tuple(found)


def load_leases(root: StateRoot, *, ops: FileOps = _OS) -> tuple[Lease, ...]:
    """Staging holds with their expiry in whole UTC seconds."""
    folder = root.path / "holds"
    if not folder.is_dir():
        return ()
    leases = []
    for name in sorted(os.listdir(folder)):
        if name.startswith(".") or not name.endswith(".json"):
            continue
        value = parse_canonical(read_regular(folder / name, ops=ops))
        leases.append(Lease(name[:-5], value["expires_ms"] // 1000,
                            tuple(capture for capture, _ in value["attachments"])))
    return tuple(leases)
