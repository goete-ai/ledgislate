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
import fcntl
import hashlib
import os
import secrets
from pathlib import Path
import stat
import unicodedata

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest, StorageFailure
from ledgislate.domain.identity import (ObjectID, TypedID, canonical_json, digest_bytes,
                                        parse_canonical, parse_digest, parse_id)

from .files import (FileOps, StateRoot, _OS, collection_guard, read_regular, sync_directory,
                    write_durable)
from .format import admit_version
from .publication import _ensure_directories, _exists, _object_path
from .representations import read_object, verify_object

CHUNK = 1 << 20
DEFAULT_LIMIT = 1 << 30
KINDS = ("message", "stdin", "file", "directory")
Reader = Callable[[int], bytes]


class LimitExceeded(InvalidRequest):
    """Evidence exceeded the size limit in force; nothing was captured (27.01)."""

    def __init__(self, kind: str, limit: int, *, aggregate: bool = False) -> None:
        super().__init__(f"{kind} evidence exceeds the {limit}-byte "
                         f"{'aggregate ' if aggregate else ''}limit; nothing was captured")
        self.kind, self.limit = kind, limit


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
    _check(root, capture, limit, allow_empty, ops)
    identity, size = _store(root, f"{capture}", kind, read, limit=limit,
                            allow_empty=allow_empty, text=text, ops=ops)
    return _record(root, Captured(capture, kind, identity, size, tuple(sorted(facts))), ops)


def _check(root: StateRoot, capture: TypedID, limit: int, allow_empty: bool,
           ops: FileOps) -> None:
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


def _record(root: StateRoot, record: Captured, ops: FileOps) -> Captured:
    write_durable(root.path / "staging", f"{record.id}.json", canonical_json(record.encoded()),
                  token="capture", ops=ops)
    return record


# Capture temporaries in objects/sha256: ordinary captures, then process output.
TEMPORARY_PREFIXES = (".tmp-cap_", ".tmp-execution-")


def open_temporary(folder: Path, stem: str, ops: FileOps) -> tuple[Path, int]:
    """Create and lock one attempt's private temporary; return its path and descriptor.

    Capture IDs derive from request IDs (27.06), so a retry reuses its stem; a
    per-attempt suffix keeps a temporary left by a killed attempt from blocking
    the retry (29.01). The descriptor holds an exclusive lock for the attempt's
    life, so reclamation never removes a live temporary, however long its input
    stays silent; the lock is advisory and released when the process dies.
    """
    temporary = folder / f".tmp-{stem}-{secrets.token_hex(8)}"
    descriptor = ops.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                          | os.O_CLOEXEC, 0o600)
    try:
        ops.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        pass  # A filesystem without locks still has the grace period.
    return temporary, descriptor


def _store(root: StateRoot, token: str, kind: str, read: Reader, *, limit: int,
           allow_empty: bool, text: bool, ops: FileOps) -> tuple[ObjectID, int]:
    """Stream one input into the object store; return its identity and size."""
    try:
        temporary, descriptor = open_temporary(root.path / "objects" / "sha256", token, ops)
    except OSError as error:
        raise StorageFailure(f"cannot create staging file: {error.strerror}") from None
    digest, size, kept = hashlib.sha256(), 0, False
    # Strict decoding rejects invalid bytes and encoded surrogates; nothing is
    # normalized, so differently composed text stays different evidence.
    decoder = codecs.getincrementaldecoder("utf-8")("strict") if text else None
    # The descriptor, and with it the lock, stays open until the bytes are
    # published, so reclamation cannot remove them in between (29.01).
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
                    raise LimitExceeded(kind, limit)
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
        finally:
            ops.close(descriptor)
    return identity, size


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
            raise LimitExceeded("file", limit)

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


def read_capture_metadata(root: StateRoot, capture: TypedID, *, ops: FileOps = _OS) -> Captured:
    """Read validated retained metadata without requiring the evidence payload.

    Historical request receipts need the recorded digest after retention may
    have deleted the bytes. This read makes no availability claim; new uses of
    evidence must still call ``read_capture`` to verify the owned object.
    Missing or malformed metadata is an error in both paths.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("evidence lookup requires an admitted state root")
    if not isinstance(capture, TypedID) or capture.kind != "capture":
        raise InvalidRequest("evidence is identified by a capture ID")
    return parse_capture_record(read_regular(_record_path(root, capture), ops=ops), capture)


def parse_capture_record(data: bytes, capture: TypedID) -> Captured:
    """Validate retained capture-record bytes (also used for portable imports, 17.03)."""
    value = parse_canonical(data)
    if (type(value) is not dict or type(value.get("schema")) is not int
            or value["schema"] != 1 or value.keys() != {
                "schema", "id", "kind", "object", "size", "facts"}
            or value["kind"] not in KINDS
            or type(value["size"]) is not int or value["size"] < 0
            or type(value["facts"]) is not list
            or any(type(pair) is not list or len(pair) != 2
                   or any(type(item) is not str for item in pair) for pair in value["facts"])):
        raise InvalidRequest("capture record is malformed")
    record = Captured(parse_id(value["id"], "capture"), value["kind"],
                      parse_digest(value["object"]), value["size"],
                      tuple(tuple(pair) for pair in value["facts"]))
    if record.id != capture:
        raise IntegrityFailure("capture record names a different capture")
    return record


class ObjectChecks:
    """Objects verified within one coherent operation, each read and hashed once (30.05).

    An object is content-addressed, so its verification holds for every
    capture that names it: one inspection, or one pass over many captures,
    verifies each object once, and remembers a failure as a failure. A
    directory manifest's bytes are kept too, since they are parsed after
    being verified. Damage that happens later is not seen, so a caller makes
    a new instance for each operation and never keeps one.
    """

    __slots__ = ("_sizes", "_manifests")

    def __init__(self) -> None:
        self._sizes: dict = {}
        self._manifests: dict = {}

    def size(self, root: StateRoot, item: ObjectID, ops: FileOps) -> int:
        """The object's verified size; IntegrityFailure if it is missing or altered."""
        if item not in self._sizes:
            try:
                self._sizes[item] = verify_object(root, item, ops=ops)  # Streamed (27.04).
            except IntegrityFailure as error:
                self._sizes[item] = error
        found = self._sizes[item]
        if isinstance(found, IntegrityFailure):
            raise IntegrityFailure(found.message)
        return found

    def manifest(self, root: StateRoot, item: ObjectID, ops: FileOps) -> bytes | None:
        """A (small) manifest object's verified bytes, or None when it has no copy."""
        if item not in self._manifests:
            try:
                data = read_object(root, item, ops=ops)
            except IntegrityFailure as error:
                data = error
            self._manifests[item] = data
        found = self._manifests[item]
        if isinstance(found, IntegrityFailure):
            raise IntegrityFailure(found.message)
        return found


def read_capture(root: StateRoot, capture: TypedID, *, ops: FileOps = _OS,
                 checks: ObjectChecks | None = None) -> Captured:
    """Load a capture record and confirm its object still has the recorded bytes.

    `checks` (30.05) shares object verification across one operation.
    """
    record = read_capture_metadata(root, capture, ops=ops)
    checks = ObjectChecks() if checks is None else checks
    try:
        if record.kind == "directory":
            # Its object is the manifest, which is parsed next: read it once.
            data = checks.manifest(root, record.object, ops)
            size = None if data is None else len(data)
        else:
            size = checks.size(root, record.object, ops)
    except IntegrityFailure:
        size = None
    # A directory record's size is its files' total; its object is the manifest.
    if size is None or (record.kind != "directory" and size != record.size):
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


def _fold(name: bytes) -> str:
    return unicodedata.normalize("NFC", name.decode("utf-8", "surrogateescape")).casefold()


def colliding(paths: tuple[bytes, ...]) -> tuple[tuple[bytes, ...], ...]:
    """Groups of distinct paths that are equal ignoring case and Unicode form.

    Such paths cannot coexist on a case- or normalization-insensitive
    filesystem, so a manifest containing them could not be restored faithfully.
    """
    groups: dict[str, list[bytes]] = {}
    for path in paths:
        groups.setdefault(_fold(path), []).append(path)
    return tuple(tuple(sorted(group)) for _, group in sorted(groups.items()) if len(group) > 1)


def _listing(base: bytes) -> tuple[tuple, ...]:
    """Every entry below base with its type and change identity; no links followed."""
    rows = []
    for folder, names, files in os.walk(base):
        for name in names + files:
            path = os.path.join(folder, name)
            info = os.lstat(path)
            rows.append((os.path.relpath(path, base), stat.S_IFMT(info.st_mode), info.st_ino,
                         info.st_size, info.st_mtime_ns, info.st_ctime_ns))
        names[:] = [name for name in names
                    if not os.path.islink(os.path.join(folder, name))]
    return tuple(sorted(rows))


def capture_directory(root: StateRoot, capture: TypedID, path: object, *,
                      empty_directories: bool = True, limit: int = DEFAULT_LIMIT,
                      ops: FileOps = _OS) -> Captured:
    """Capture a whole directory as a complete manifest of owned objects.

    Every regular file is stored as an object; symbolic links are recorded by
    target and never followed, and a link that is absolute or leaves the
    directory is refused. FIFOs, sockets and devices are refused. Empty
    directories are part of the manifest unless `empty_directories=False`.
    The population is listed before and after; any difference, or a file that
    changes while read, discards the capture.
    """
    _check(root, capture, limit, False, ops)
    if not isinstance(path, (str, Path)) or not Path(path).is_absolute():
        raise InvalidRequest("directory evidence is named by an absolute path")
    base = os.fsencode(path)
    if not os.path.isdir(base) or os.path.islink(base):
        raise InvalidRequest(f"{path} is not a directory")
    before = _listing(base)
    entries, empty, total, inodes = [], [], 0, {}
    for relative, kind, inode, *_ in before:
        full = os.path.join(base, relative)
        if kind == stat.S_IFDIR:
            if empty_directories and not os.listdir(full):
                empty.append(relative)
        elif kind == stat.S_IFLNK:
            target = os.readlink(full)
            resolved = os.path.normpath(os.path.join(os.path.dirname(relative), target))
            if target.startswith(b"/") or resolved == b".." or resolved.startswith(b"../"):
                raise InvalidRequest(
                    f"symbolic link {os.fsdecode(relative)} points outside the directory")
            entries.append([relative.hex(), "symlink", "120000",
                            str(digest_bytes(target)), len(target)])
        elif kind == stat.S_IFREG:
            info = os.lstat(full)
            descriptor = ops.open(full, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            try:
                identity, size = _store(root, f"{capture}-{len(entries)}", "file",
                                        lambda n: ops.read(descriptor, n), limit=limit - total,
                                        allow_empty=True, text=False, ops=ops)
                after = os.fstat(descriptor)
            except LimitExceeded:
                # The limit covers the whole directory, not the file that crossed it.
                raise LimitExceeded("directory", limit, aggregate=True) from None
            finally:
                ops.close(descriptor)
            if (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (
                    info.st_ino, size, info.st_mtime_ns, info.st_ctime_ns):
                raise Conflict(f"{os.fsdecode(relative)} changed while it was being read; "
                               "nothing was captured")
            total += size
            mode = "100755" if info.st_mode & 0o111 else "100644"
            entries.append([relative.hex(), "file", mode, str(identity), size])
            if info.st_nlink > 1:
                inodes.setdefault(inode, []).append(relative.hex())
        else:
            raise InvalidRequest(f"{os.fsdecode(relative)} is a special file")
    if _listing(base) != before:
        raise Conflict(f"{path} changed while it was being captured; nothing was captured")
    clashes = colliding(tuple(bytes.fromhex(row[0]) for row in entries) + tuple(empty))
    if clashes:
        raise InvalidRequest("entries collide ignoring case or Unicode form: " + "; ".join(
            ", ".join(os.fsdecode(p) for p in group) for group in clashes))
    manifest = canonical_json({
        "schema": 1, "entries": entries, "empty_directories": sorted(p.hex() for p in empty),
        "hard_links": sorted(sorted(group) for group in inodes.values() if len(group) > 1)})
    position = [0]

    def read(size: int) -> bytes:
        chunk = manifest[position[0]:position[0] + size]
        position[0] += len(chunk)
        return chunk

    identity, _ = _store(root, f"{capture}-manifest", "directory", read, limit=len(manifest),
                         allow_empty=False, text=True, ops=ops)
    return _record(root, Captured(capture, "directory", identity, total, (
        ("source", os.fsdecode(base)), ("entries", str(len(entries))),
        ("empty_directories", str(len(empty))))), ops)


def directory_manifest(root: StateRoot, record: Captured, *, ops: FileOps = _OS,
                       checks: ObjectChecks | None = None) -> dict:
    """Load and verify a directory capture's manifest and every object it names."""
    if record.kind != "directory":
        raise InvalidRequest("only a directory capture has a manifest")
    checks = ObjectChecks() if checks is None else checks
    try:
        data = checks.manifest(root, record.object, ops)
    except IntegrityFailure:
        data = None
    # `read_object` verified these bytes against their digest (one hash, 30.05).
    if data is None:
        raise IntegrityFailure("directory manifest differs from its digest")
    manifest = parse_canonical(data)
    for path, kind, _, identity, size in manifest["entries"]:
        if kind == "file":
            try:
                checks.size(root, parse_digest(identity), ops)
            except IntegrityFailure:
                raise IntegrityFailure(f"object for {bytes.fromhex(path)!r} is missing or "
                                       "altered") from None
    return manifest



def _guarded(function):
    """Hold the collection guard (shared) across storing bytes and recording their use."""
    import functools

    @functools.wraps(function)
    def wrapper(root, *args, **kwargs):
        with collection_guard(root, ops=kwargs.get("ops", _OS)):
            return function(root, *args, **kwargs)
    return wrapper


capture_message = _guarded(capture_message)
capture_file = _guarded(capture_file)
capture_directory = _guarded(capture_directory)
