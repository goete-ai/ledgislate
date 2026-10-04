"""Stream message, standard-input and file evidence into owned objects.

Each input is read exactly once, in bounded chunks, into a private temporary
file while its SHA-256 and size are computed; the finished file is published
into the content-addressed object store under its digest. No writer lock is
held. A capture record names the object and the facts of the capture, never a
copy of the payload, so deleting the object deletes the content. An input that
fails, is interrupted, changes while being read or exceeds its size limit
leaves nothing behind and raises: there is no truncated success.
"""

from collections.abc import Callable
import codecs
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import stat

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest, StorageFailure
from ledgislate.domain.identity import (ObjectID, TypedID, canonical_json, digest_bytes,
                                        parse_canonical, parse_digest, parse_id)

from .files import FileOps, StateRoot, _OS, read_regular, sync_directory, write_durable
from .format import admit_version
from .publication import _ensure_directories, _exists, _object_path

CHUNK = 1 << 20
DEFAULT_LIMIT = 1 << 30
KINDS = ("message", "stdin", "file")
Reader = Callable[[int], bytes]


@dataclass(frozen=True, slots=True)
class Captured:
    """One capture: its own identity, the stored bytes' identity and facts.

    Two captures of identical bytes share `object` but are distinct captures.
    `facts` describe where the bytes came from; a source path is provenance,
    not a promise about what that path contains later.
    """

    id: TypedID
    kind: str
    object: ObjectID
    size: int
    facts: tuple[tuple[str, str], ...] = ()

    def encoded(self) -> dict:
        return {"schema": 1, "id": str(self.id), "kind": self.kind, "object": str(self.object),
                "size": self.size, "facts": [list(pair) for pair in self.facts]}


def _record_path(root: StateRoot, capture: TypedID):
    return root.path / "staging" / f"{capture}.json"


def _staging(root: StateRoot, ops: FileOps) -> None:
    admit_version(root, ops=ops)
    _ensure_directories(root, ops)
    try:
        ops.mkdir(root.path / "staging", 0o700)
        sync_directory(root.path, ops=ops)
    except FileExistsError:
        pass
    except OSError as error:
        raise StorageFailure(f"cannot create staging: {error.strerror}") from None


def _ingest(root: StateRoot, capture: TypedID, kind: str, read: Reader, *, limit: int,
            allow_empty: bool, text: bool,
            facts: tuple[tuple[str, str], ...], ops: FileOps) -> Captured:
    if not isinstance(root, StateRoot):
        raise InvalidRequest("evidence is captured into an admitted state root")
    if not isinstance(capture, TypedID) or capture.kind != "capture":
        raise InvalidRequest("a capture is identified by a capture ID")
    if type(limit) is not int or limit < 0:
        raise InvalidRequest("a size limit is a nonnegative integer")
    if type(allow_empty) is not bool:
        raise InvalidRequest("allow_empty must be a boolean")
    _staging(root, ops)
    if _exists(_record_path(root, capture), ops):
        raise Conflict(f"capture {capture} already exists")
    temporary = root.path / "objects" / "sha256" / f".tmp-{capture}"
    try:
        descriptor = ops.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                              | os.O_CLOEXEC, 0o600)
    except OSError as error:
        raise StorageFailure(f"cannot create staging file: {error.strerror}") from None
    digest, size, kept = hashlib.sha256(), 0, False
    # Strict decoding rejects invalid bytes and encoded surrogates; nothing is
    # normalized, so differently composed text stays different evidence.
    decoder = codecs.getincrementaldecoder("utf-8")("strict") if text else None
    try:
        try:
            while True:
                chunk = read(CHUNK)
                if not isinstance(chunk, bytes):
                    raise InvalidRequest("an evidence stream must yield bytes")
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise InvalidRequest(
                        f"{kind} evidence exceeds the {limit}-byte limit; nothing was captured")
                if decoder is not None:
                    _decode(decoder, chunk, kind)
                digest.update(chunk)
                view = memoryview(chunk)
                while view:
                    view = view[ops.write(descriptor, view):]
            if decoder is not None:
                _decode(decoder, b"", kind, final=True)
            ops.sync_file(descriptor)
        except OSError as error:
            raise StorageFailure(f"{kind} evidence could not be read completely: "
                                 f"{error.strerror or error}; nothing was captured") from None
        finally:
            ops.close(descriptor)
        if size == 0 and not allow_empty:
            raise InvalidRequest(f"empty {kind} evidence is refused unless allowed explicitly")
        identity = ObjectID("sha256", digest.hexdigest())
        final = _object_path(root, identity)
        try:
            ops.link(temporary, final)
            sync_directory(final.parent, ops=ops)
        except FileExistsError:
            pass  # Identical bytes are already owned; the existing object is shared.
        except OSError as error:
            raise StorageFailure(f"cannot publish evidence object: {error.strerror}") from None
        kept = True
    finally:
        try:
            ops.unlink(temporary)
        except FileNotFoundError:
            pass
        except OSError as error:
            if kept:
                raise StorageFailure(f"cannot remove staging file: {error.strerror}") from None
    record = Captured(capture, kind, identity, size, tuple(sorted(facts)))
    write_durable(root.path / "staging", f"{capture}.json", canonical_json(record.encoded()),
                  token="capture", ops=ops)
    return record


def _decode(decoder, chunk: bytes, kind: str, final: bool = False) -> None:
    try:
        decoder.decode(chunk, final)
    except UnicodeDecodeError:
        raise InvalidRequest(f"{kind} evidence is not valid UTF-8; nothing was captured") from None


def capture_message(root: StateRoot, capture: TypedID, text: str | bytes, *,
                    limit: int = DEFAULT_LIMIT, allow_empty: bool = False,
                    ops: FileOps = _OS) -> Captured:
    """Store message text as UTF-8 bytes exactly as given, without normalization."""
    if isinstance(text, str):
        try:
            data = text.encode("utf-8")
        except UnicodeEncodeError:
            raise InvalidRequest("message evidence is not valid Unicode") from None
    elif isinstance(text, bytes):
        data = text
    else:
        raise InvalidRequest("message evidence is text")
    position = [0]

    def read(size: int) -> bytes:
        chunk = data[position[0]:position[0] + size]
        position[0] += len(chunk)
        return chunk

    return _ingest(root, capture, "message", read, limit=limit, allow_empty=allow_empty,
                   text=True, facts=(("encoding", "utf-8"),), ops=ops)


def capture_stream(root: StateRoot, capture: TypedID, read: Reader, *, text: bool = False,
                   limit: int = DEFAULT_LIMIT, allow_empty: bool = False,
                   ops: FileOps = _OS) -> Captured:
    """Store standard input or another byte stream; `text` requires UTF-8."""
    if not callable(read):
        raise InvalidRequest("a stream is a callable returning byte chunks")
    return _ingest(root, capture, "stdin", read, limit=limit, allow_empty=allow_empty,
                   text=text,
                   facts=(("encoding", "utf-8" if text else "binary"),), ops=ops)


def capture_file(root: StateRoot, capture: TypedID, path: object, *,
                 limit: int = DEFAULT_LIMIT, allow_empty: bool = False,
                 ops: FileOps = _OS) -> Captured:
    """Capture one regular file's bytes now; the path is recorded as provenance.

    Symbolic links, FIFOs and devices are refused before opening. The file
    must keep its identity, size and timestamps while it is read.
    """
    if not isinstance(path, (str, Path)) or not Path(path).is_absolute():
        raise InvalidRequest("file evidence is named by an absolute path")
    path = Path(path)
    try:
        before = ops.lstat(path)
    except OSError as error:
        raise StorageFailure(f"cannot inspect {path}: {error.strerror}") from None
    if not stat.S_ISREG(before.st_mode):
        raise InvalidRequest(f"{path} is not a regular file")
    try:
        descriptor = ops.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError as error:
        raise StorageFailure(f"cannot read {path}: {error.strerror}") from None
    try:
        opened = os.fstat(descriptor)
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise Conflict(f"{path} was replaced while it was being opened")
        if opened.st_size > limit:
            raise InvalidRequest(f"file evidence exceeds the {limit}-byte limit; "
                                 "nothing was captured")

        def read(size: int) -> bytes:
            return ops.read(descriptor, size)

        record = _ingest(root, capture, "file", read, limit=limit, allow_empty=allow_empty,
                         text=False, facts=(
                             ("source", str(path)), ("device", str(opened.st_dev)),
                             ("inode", str(opened.st_ino)),
                             ("modified_ns", str(opened.st_mtime_ns))), ops=ops)
        after = os.fstat(descriptor)
        if (after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (
                record.size, opened.st_mtime_ns, opened.st_ctime_ns):
            discard(root, capture, ops=ops)
            raise Conflict(f"{path} changed while it was being read; nothing was captured")
        return record
    finally:
        ops.close(descriptor)


def read_capture(root: StateRoot, capture: TypedID, *, ops: FileOps = _OS) -> Captured:
    """Load a capture record and confirm its object still has the recorded bytes."""
    value = parse_canonical(read_regular(_record_path(root, capture), ops=ops))
    if type(value) is not dict or value.get("schema") != 1 or value.keys() != {
            "schema", "id", "kind", "object", "size", "facts"} or value["kind"] not in KINDS:
        raise InvalidRequest("capture record is malformed")
    record = Captured(parse_id(value["id"], "capture"), value["kind"],
                      parse_digest(value["object"]), value["size"],
                      tuple(tuple(pair) for pair in value["facts"]))
    if record.id != capture:
        raise IntegrityFailure("capture record names a different capture")
    path = _object_path(root, record.object)
    data = read_regular(path, ops=ops) if _exists(path, ops) else None
    if data is None or len(data) != record.size or digest_bytes(data) != record.object:
        raise IntegrityFailure(f"evidence object {record.object} is missing or altered")
    return record


def discard(root: StateRoot, capture: TypedID, *, ops: FileOps = _OS) -> None:
    """Remove a capture record from staging; shared objects are reclaimed later."""
    try:
        ops.unlink(_record_path(root, capture))
    except FileNotFoundError:
        return
    except OSError as error:
        raise StorageFailure(f"cannot remove capture record: {error.strerror}") from None
    sync_directory(root.path / "staging", ops=ops)
