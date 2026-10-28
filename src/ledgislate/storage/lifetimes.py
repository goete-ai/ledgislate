"""Capture handles, staging holds and reclamation of unreferenced objects.

A handle is the immutable description of one capture: its attachment identity
(the capture ID), the deduplicated blob it stores and every object it needs.
A binding fixes the exact objects a request will reference, so a preview and a
later application can check they mean the same bytes without reserving or
completing anything. A hold keeps staged objects alive until it expires.
Reclamation deletes an object only when no published transaction, unexpired
hold, recent staging record or recently written file can still need it.
"""

from dataclasses import dataclass
import fcntl
import os
import time

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest, StorageFailure
from ledgislate.domain.identity import (ObjectID, TypedID, canonical_json, digest_bytes,
                                        parse_canonical, parse_digest, parse_id)

from .evidence import (Captured, TEMPORARY_PREFIXES, directory_manifest,  # noqa: F401
                       read_capture)
from .files import (FileOps, StateRoot, _OS, acquire_writer_lock, collection_guard,
                    read_regular, sync_directory, write_durable)
from .publication import _exists, _object_path, pending_intents, sweep_temporaries
from .snapshots import transactions
from .representations import read_object

DEFAULT_GRACE = 3600.0


@dataclass(frozen=True, slots=True)
class Handle:
    capture: Captured
    objects: tuple[ObjectID, ...]

    @property
    def attachment(self) -> TypedID:
        return self.capture.id

    @property
    def blob(self) -> ObjectID:
        return self.capture.object


def handle(root: StateRoot, capture: TypedID, *, ops: FileOps = _OS) -> Handle:
    """Load a verified handle; a directory handle includes every file object."""
    record = read_capture(root, capture, ops=ops)
    objects = {record.object}
    if record.kind == "directory":
        manifest = directory_manifest(root, record, ops=ops)
        objects |= {parse_digest(identity) for _, kind, _, identity, _ in manifest["entries"]
                    if kind == "file"}
    return Handle(record, tuple(sorted(objects, key=str)))


@dataclass(frozen=True, slots=True)
class Binding:
    """The exact attachments and objects a request will reference."""

    attachments: tuple[tuple[str, str], ...]
    objects: tuple[ObjectID, ...]

    @property
    def digest(self) -> ObjectID:
        return digest_bytes(canonical_json({
            "attachments": [list(pair) for pair in self.attachments],
            "objects": [str(item) for item in self.objects]}))


def bind(handles: tuple[Handle, ...]) -> Binding:
    if not isinstance(handles, tuple) or any(not isinstance(item, Handle) for item in handles):
        raise InvalidRequest("a binding is made from an immutable tuple of handles")
    attachments = tuple(sorted((str(item.attachment), str(item.blob)) for item in handles))
    if len({pair[0] for pair in attachments}) != len(attachments):
        raise InvalidRequest("a capture appears twice in one binding")
    objects = tuple(sorted({o for item in handles for o in item.objects}, key=str))
    return Binding(attachments, objects)


def verify_binding(root: StateRoot, binding: Binding, *, ops: FileOps = _OS) -> None:
    """Confirm, at application time, that a previewed binding still holds exactly."""
    if not isinstance(binding, Binding):
        raise InvalidRequest("verification needs a Binding")
    current = bind(tuple(handle(root, parse_id(capture, "capture"), ops=ops)
                         for capture, _ in binding.attachments))
    if current != binding:
        raise Conflict("bound evidence differs from what was previewed")


def hold(root: StateRoot, token: TypedID, binding: Binding, *, expires: float,
         ops: FileOps = _OS) -> None:
    """Keep a binding's staged objects and records alive until `expires`."""
    if not isinstance(token, TypedID) or token.kind != "capture":
        raise InvalidRequest("a hold is identified by a capture-kind token")
    if not isinstance(binding, Binding) or not isinstance(expires, (int, float)):
        raise InvalidRequest("a hold needs a binding and an expiry time")
    with collection_guard(root, ops=ops):  # Never interleaves with destructive maintenance.
        _hold(root, token, binding, expires, ops)


def _hold(root, token, binding, expires, ops) -> None:
    verify_binding(root, binding, ops=ops)
    try:
        ops.mkdir(root.path / "holds", 0o700)
    except FileExistsError:
        pass
    except OSError as error:
        raise StorageFailure(f"cannot create holds: {error.strerror}") from None
    write_durable(root.path / "holds", f"{token}.json", canonical_json({
        "schema": 1, "expires_ms": int(expires * 1000),
        "attachments": [list(pair) for pair in binding.attachments],
        "objects": [str(item) for item in binding.objects]}), replace=True, token="hold",
        ops=ops)  # Re-holding the same token refreshes its lease (19.04).


def release(root: StateRoot, token: TypedID, *, ops: FileOps = _OS) -> None:
    try:
        ops.unlink(root.path / "holds" / f"{token}.json")
    except FileNotFoundError:
        return
    except OSError as error:
        raise StorageFailure(f"cannot release hold: {error.strerror}") from None
    sync_directory(root.path / "holds", ops=ops)


@dataclass(frozen=True, slots=True)
class Reclamation:
    deleted_objects: tuple[ObjectID, ...]
    expired_holds: tuple[str, ...]
    abandoned_captures: tuple[str, ...]
    kept: int
    # 27.01: capture temporaries a terminated capture left in the object store.
    stale_temporaries: tuple[str, ...] = ()


def _listing(directory) -> list[str]:
    try:
        return sorted(name for name in os.listdir(directory) if not name.startswith(".tmp-"))
    except FileNotFoundError:
        return []
    except OSError as error:
        raise StorageFailure(f"cannot list {directory}: {error.strerror}") from None


def _case_captures(root: StateRoot) -> set[str]:
    from ledgislate.domain.holds import references_from
    from .capture_index import current_facts
    return set(references_from(current_facts(root)))  # Not every case's history (31.07).


def reclaim(root: StateRoot, *, now: float | None = None, grace: float = DEFAULT_GRACE,
            dry_run: bool = False, ops: FileOps = _OS, wait: float = 0.0) -> Reclamation:
    """Remove expired holds, abandoned captures and objects nothing can need.

    Runs under the writer lock and refuses while a publication is pending.
    Live objects are those referenced by any published transaction (including
    the files of a referenced directory manifest), by an unexpired hold, or by
    a capture record younger than `grace`; any object written within `grace`
    is also kept, which covers a capture that has stored bytes but not yet its
    record. `dry_run` reports without deleting.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("reclamation needs an admitted state root")
    now = time.time() if now is None else now
    if not isinstance(now, (int, float)) or not isinstance(grace, (int, float)) or grace < 0:
        raise InvalidRequest("reclamation needs a time and a nonnegative grace period")
    with acquire_writer_lock(root, ops=ops, wait=wait):
        if not dry_run:
            sweep_temporaries(root, ops)
        if pending_intents(root):
            raise Conflict("a pending publication requires recovery before reclamation")
        live: set[ObjectID] = set()
        for envelope in transactions(root, ops=ops):
            for record in envelope.records:
                live.update(ref.digest for ref in record.references if ref.kind == "object")
        for digest in list(live):
            _expand(root, digest, live, ops)
        published = set(live)
        expired = []
        for name in _listing(root.path / "holds"):
            value = parse_canonical(read_regular(root.path / "holds" / name, ops=ops))
            if value["expires_ms"] <= int(now * 1000):
                expired.append(name[:-5])
            else:
                live.update(parse_digest(item) for item in value["objects"])
                live.update(parse_digest(blob) for _, blob in value["attachments"])
        held = set()
        for name in _listing(root.path / "holds"):
            if name[:-5] not in expired:
                value = parse_canonical(read_regular(root.path / "holds" / name, ops=ops))
                held.update(capture for capture, _ in value["attachments"])
        # A recorded derivative (16.04) is retained evidence, not abandoned staging.
        derived = {name[:-5] for name in _listing(root.path / "derivations")}
        # So is any capture a case names: evidence rows, execution outputs and
        # reports describe captures in projections, not as envelope object
        # references, so their records must not be taken for staging (17.01).
        named = _case_captures(root)
        abandoned = []
        for name in _listing(root.path / "staging"):
            path = root.path / "staging" / name
            capture = name[:-5]
            value = parse_canonical(read_regular(path, ops=ops))
            # A capture whose content a published transaction references is
            # part of history, not abandoned staging, whatever its age.
            if (capture in held or capture in derived or capture in named
                    or parse_digest(value["object"]) in published
                    or now - os.lstat(path).st_mtime < grace):
                live.add(parse_digest(value["object"]))
                _expand(root, parse_digest(value["object"]), live, ops)
            else:
                abandoned.append(capture)
        deleted = []
        folder = root.path / "objects" / "sha256"
        for name in _listing(folder):
            digest = ObjectID("sha256", name)
            if digest in live or now - os.lstat(folder / name).st_mtime < grace:
                continue
            deleted.append(digest)
        # A capture or process output streams into objects/sha256/.tmp-cap_<id>-*
        # or .tmp-execution-<id>-* without the writer lock, holding a lock on
        # the file while it runs (29.01). One untouched for `grace` and unlocked
        # belongs to an attempt that was killed or interrupted, and its bytes
        # never became evidence (27.01).
        stale = []
        try:
            names = sorted(os.listdir(folder))
        except FileNotFoundError:
            names = []
        for name in names:
            if (name.startswith(TEMPORARY_PREFIXES)
                    and now - os.lstat(folder / name).st_mtime >= grace
                    and not _in_use(folder / name, ops)):
                stale.append(name)
        if not dry_run:
            for name in stale:
                try:
                    ops.unlink(folder / name)
                except FileNotFoundError:
                    pass
            for name in expired:
                release(root, parse_id(name, "capture"), ops=ops)
            for capture in abandoned:
                ops.unlink(root.path / "staging" / f"{capture}.json")
            for digest in deleted:
                ops.unlink(_object_path(root, digest))
            for directory in (root.path / "staging", folder):
                if directory.exists():
                    sync_directory(directory, ops=ops)
        remaining = len(_listing(folder)) - (len(deleted) if dry_run else 0)
        return Reclamation(tuple(deleted), tuple(expired), tuple(abandoned), remaining,
                           tuple(stale))


def _in_use(path, ops: FileOps) -> bool:
    """Whether a live attempt still holds its temporary's lock (29.01)."""
    try:
        descriptor = ops.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return False  # Gone already, or not an ordinary file: nothing holds it.
    try:
        ops.flock(descriptor, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return False  # No locks here; the grace period alone decides.
    finally:
        ops.close(descriptor)
    return False


def _expand(root: StateRoot, digest: ObjectID, live: set, ops: FileOps) -> None:
    """Add the files of a directory manifest object to the live set."""
    from .representations import iter_object
    # Only a manifest is read whole; any other object is recognized from its
    # first chunk, so reclamation never loads large payloads (27.04).
    try:
        chunks = iter_object(root, digest, ops=ops)
        first = next(chunks, b"")
        chunks.close()
    except IntegrityFailure:
        return
    if not first.startswith(b'{"empty_directories":'):
        return
    try:
        data = read_object(root, digest, ops=ops)
    except IntegrityFailure:
        return
    if data is None:
        return
    try:
        manifest = parse_canonical(data)
    except InvalidRequest:
        return
    if type(manifest) is dict and manifest.get("schema") == 1 and "entries" in manifest:
        live.update(parse_digest(identity) for _, kind, _, identity, _ in manifest["entries"]
                    if kind == "file")
