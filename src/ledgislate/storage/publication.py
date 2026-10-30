"""Publish one complete logical batch by advancing the root generation pointer.

Everything a generation references is immutable and is written and synced
before `root.json` is replaced, so replacing the root is the single point at
which a batch becomes visible. A reader therefore sees the whole previous
generation or the whole new one. Only changed projections are written; a new
manifest shares every unchanged projection, and evidence bytes stay in the
object store, referenced by digest. External commands such as Git are outside
this guarantee. Retry and recovery of an interrupted publication are separate.
"""

from dataclasses import dataclass
import os
from pathlib import Path
import stat

from ledgislate.domain.errors import (Conflict, IntegrityFailure, InvalidRequest,
                                     PendingRecovery, StorageFailure)
from ledgislate.domain.identity import (ObjectID, TypedID, canonical_json, digest_bytes,
                                        parse_canonical, parse_digest, parse_id, verify_bytes)
from ledgislate.domain.records import Envelope, UnknownSchema, decode_envelope, encode_envelope

from .format import admit_version
from .files import (Checkpoint, FileOps, StateRoot, _OS, _TEMP_PREFIX as TEMP_PREFIX,
                    acquire_writer_lock, read_regular, sync_directory, write_durable,
                    unlink_guarded)

STORE_SCHEMA = 1
ROOT_NAME = "root.json"
_DIRECTORIES = ("objects", "objects/sha256", "pending", "policy", "projections",
                "transactions", "generations")


@dataclass(frozen=True, slots=True)
class RootPointer:
    """The published head: one generation, its transaction and its manifest."""

    generation: TypedID
    sequence: int
    operation: TypedID
    transaction: ObjectID
    manifest: ObjectID

    def encoded(self) -> dict:
        return {"schema": STORE_SCHEMA, "generation": str(self.generation),
                "sequence": self.sequence, "operation": str(self.operation),
                "transaction": str(self.transaction), "manifest": str(self.manifest)}


def _schema(value: object, label: str, fields: frozenset[str]) -> dict:
    if type(value) is not dict:
        raise InvalidRequest(f"{label} is not a JSON object")
    if value.get("schema") != STORE_SCHEMA or type(value.get("schema")) is not int:
        raise UnknownSchema(f"unknown {label} schema: {value.get('schema')!r}")
    if value.keys() != fields:
        raise InvalidRequest(f"{label} has missing or unknown fields")
    return value


def _pointer(value: object, label: str = "root pointer") -> RootPointer:
    value = _schema(value, label, frozenset(
        {"schema", "generation", "sequence", "operation", "transaction", "manifest"}))
    if type(value["sequence"]) is not int or value["sequence"] < 1:
        raise InvalidRequest(f"{label} sequence is invalid")
    return RootPointer(parse_id(value["generation"], "generation"), value["sequence"],
                       parse_id(value["operation"], "operation"),
                       parse_digest(value["transaction"]), parse_digest(value["manifest"]))


@dataclass(frozen=True, slots=True)
class Batch:
    """Everything one operation publishes together.

    `projections` holds only changed qualifications: canonical JSON bytes, or
    None to drop a qualification from the current generation. `policies` are
    canonical policy snapshots to retain. `objects` names staged evidence the
    batch depends on in addition to object references inside its records.
    `history` holds the new case history files (31.01) that schema-2
    projections reach.
    """

    envelope: Envelope
    projections: tuple[tuple[str, bytes | None], ...] = ()
    policies: tuple[bytes, ...] = ()
    objects: tuple[ObjectID, ...] = ()
    history: tuple[bytes, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.envelope, Envelope):
            raise InvalidRequest("a batch publishes exactly one transaction envelope")
        self.envelope.__post_init__()
        if not isinstance(self.projections, tuple) or not isinstance(self.policies, tuple):
            raise InvalidRequest("batch projections and policies must be immutable tuples")
        names = []
        for pair in self.projections:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise InvalidRequest("projections are qualification/bytes pairs")
            parse_id(pair[0], "qualification")
            names.append(pair[0])
            if pair[1] is not None:
                parse_canonical(pair[1])
        if len(set(names)) != len(names):
            raise InvalidRequest("duplicate projection in one batch")
        for policy in self.policies:
            parse_canonical(policy)
        if not isinstance(self.history, tuple):
            raise InvalidRequest("batch history files must be an immutable tuple")
        for data in self.history:
            parse_canonical(data)
        if (not isinstance(self.objects, tuple)
                or any(not isinstance(item, ObjectID) for item in self.objects)):
            raise InvalidRequest("batch objects must be an immutable tuple of ObjectID")

    def required_objects(self) -> tuple[ObjectID, ...]:
        found = set(self.objects)
        for record in self.envelope.records:
            found.update(ref.digest for ref in record.references if ref.kind == "object")
        return tuple(sorted(found, key=str))


@dataclass(frozen=True, slots=True)
class View:
    """One coherent generation as read from disk; empty before any publication."""

    pointer: RootPointer | None = None
    envelope: Envelope | None = None
    previous: TypedID | None = None
    projections: tuple[tuple[str, bytes], ...] = ()
    policies: tuple[tuple[str, bytes], ...] = ()


def _object_path(root: StateRoot, digest: ObjectID) -> Path:
    return root.path / "objects" / digest.algorithm / digest.hex


def _transaction_name(sequence: int, operation: TypedID) -> str:
    return f"{sequence:012d}-{operation}.json"


def _token(operation: TypedID) -> str:
    return "".join(character for character in str(operation) if character.isalnum())


def _ensure_directories(root: StateRoot, ops: FileOps) -> None:
    for name in _DIRECTORIES:
        path = root.path / name
        try:
            ops.mkdir(path, 0o700)
        except FileExistsError:
            try:
                info = ops.lstat(path)
            except OSError as error:
                raise StorageFailure(f"cannot inspect {path}: {error.strerror}") from None
            if not stat.S_ISDIR(info.st_mode):
                raise InvalidRequest(f"{path} is not an ordinary directory")
            continue
        except OSError as error:
            raise StorageFailure(f"cannot create {path}: {error.strerror}") from None
        sync_directory(path.parent, ops=ops)


def _exists(path: Path, ops: FileOps) -> bool:
    try:
        info = ops.lstat(path)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise StorageFailure(f"cannot inspect {path}: {error.strerror}") from None
    if not stat.S_ISREG(info.st_mode):
        raise InvalidRequest(f"{path} is not a regular state file")
    return True


def _put(directory: Path, name: str, data: bytes, token: str, ops: FileOps,
         checkpoint: Checkpoint | None, stage: str, staging: Path | None = None) -> None:
    """Place immutable content under its name; identical existing content is kept."""
    if _exists(directory / name, ops):
        if read_regular(directory / name, ops=ops) != data:
            raise IntegrityFailure(f"existing {directory.name}/{name} differs from its content")
        return
    hit = None if checkpoint is None else (lambda point: checkpoint(f"{stage}:{point}"))
    write_durable(directory, name, data, token=token, ops=ops, checkpoint=hit, staging=staging)


def _writer_staging(root: StateRoot, ops: FileOps) -> Path:
    """The directory a publication makes its temporaries in (30.09)."""
    path = root.path / WRITER_STAGING
    try:
        ops.mkdir(path, 0o700)
        sync_directory(root.path, ops=ops)
    except FileExistsError:
        pass
    except OSError as error:
        raise StorageFailure(f"cannot create {path}: {error.strerror}") from None
    return path


def stage_object(root: StateRoot, data: bytes, *, token: str, ops: FileOps = _OS,
                 checkpoint: Checkpoint | None = None) -> ObjectID:
    """Store evidence bytes under their digest before any record references them.

    Staging needs no writer lock: the name is the content, so a concurrent
    identical stage is harmless and a different content can never share it.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("staging requires an admitted state root")
    digest = digest_bytes(data)
    admit_version(root, ops=ops)
    _ensure_directories(root, ops)
    try:
        _put(_object_path(root, digest).parent, digest.hex, data, token, ops, checkpoint, "object")
    except Conflict:
        # Another stager published the same name between inspection and link.
        verify_bytes(digest, read_regular(_object_path(root, digest), ops=ops))
    return digest


def read_root(root: StateRoot, *, ops: FileOps = _OS) -> RootPointer | None:
    """Return the published head, or None for a root with no generation yet."""
    if not isinstance(root, StateRoot):
        raise InvalidRequest("reading requires an admitted state root")
    admit_version(root, ops=ops)
    path = root.path / ROOT_NAME
    if not _exists(path, ops):
        return None
    return _pointer(parse_canonical(read_regular(path, ops=ops)))


def _manifest(root: StateRoot, pointer: RootPointer, ops: FileOps) -> dict:
    data = read_regular(root.path / "generations" / f"{pointer.generation}.json", ops=ops)
    verify_bytes(pointer.manifest, data)
    manifest = _schema(parse_canonical(data), "generation manifest", frozenset(
        {"schema", "generation", "sequence", "operation", "transaction", "previous",
         "projections", "policies"}))
    if (manifest["generation"], manifest["sequence"], manifest["operation"],
            manifest["transaction"]) != (str(pointer.generation), pointer.sequence,
                                         str(pointer.operation), str(pointer.transaction)):
        raise IntegrityFailure("generation manifest disagrees with the root pointer")
    return manifest


def load(root: StateRoot, *, ops: FileOps = _OS) -> View:
    """Read the one generation the root names, verifying every binding.

    Nothing is created, locked or repaired. Missing or altered referenced
    content is an error, never an empty successful state.
    """
    pointer = read_root(root, ops=ops)
    if pointer is None:
        return View()
    manifest = _manifest(root, pointer, ops)
    envelope = decode_envelope(
        read_regular(root.path / "transactions"
                     / _transaction_name(pointer.sequence, pointer.operation), ops=ops),
        pointer.transaction)
    if (envelope.sequence, envelope.operation, envelope.generation) != (
            pointer.sequence, pointer.operation, pointer.generation):
        raise IntegrityFailure("transaction disagrees with the root pointer")

    def content(folder: str, digest: str) -> bytes:
        identity = parse_digest(digest)
        data = read_regular(root.path / folder / f"{identity.hex}.json", ops=ops)
        verify_bytes(identity, data)
        return data

    return View(
        pointer, envelope,
        None if manifest["previous"] is None else parse_id(manifest["previous"], "generation"),
        tuple((name, content("projections", digest))
              for name, digest in sorted(manifest["projections"].items())),
        tuple((digest, content("policy", digest)) for digest in manifest["policies"]))


def publish(root: StateRoot, batch: Batch, *, ops: FileOps = _OS,
            checkpoint: Checkpoint | None = None) -> RootPointer:
    """Publish a batch prepared against the current head, or raise.

    The envelope must bind exactly the current generation and transaction; a
    batch prepared against another head conflicts. A pending intent left by an
    interrupted publication blocks further publication until it is recovered.
    """
    if not isinstance(root, StateRoot) or not isinstance(batch, Batch):
        raise InvalidRequest("publication requires an admitted state root and a Batch")
    batch.__post_init__()
    with acquire_writer_lock(root, ops=ops):
        return publish_locked(root, batch, ops=ops, checkpoint=checkpoint)


def pending_intents(root: StateRoot) -> tuple[str, ...]:
    """Names of intents left by publications that have not finished."""
    try:
        # A temporary name is an intent that was never published.
        return tuple(sorted(name for name in os.listdir(root.path / "pending")
                            if not name.startswith(TEMP_PREFIX)))
    except FileNotFoundError:
        return ()
    except OSError as error:
        raise StorageFailure(f"cannot list pending intents: {error.strerror}") from None


# Files and directories that are only ever written under the writer lock.
_LOCKED_FILES = frozenset({"root.json", "registrations.json", "retention-pins.json",
                           "hooks.json", "format.json"})
_LOCKED_DIRECTORIES = ("transactions", "generations", "projections", "policy", "pending")
# Since 30.09 a publication's temporaries are made here, then linked into place,
# so its sweep lists only this, `pending` and the root, never the history.
WRITER_STAGING = "writer-staging"


def sweep_temporaries(root: StateRoot, ops: FileOps = _OS, *, everything: bool = False,
                      history: bool = False) -> None:
    """Remove temporary files a terminated writer left; needs the writer lock.

    Only files written under the writer lock are swept: while the caller holds
    it, such a temporary belongs to a writer that died. Captures, holds, the
    hook spool, import markers, packs and maintenance intents are written
    without the writer lock (18.03), so their temporaries may belong to a live
    process and are never touched here. Another sweeper may remove the same
    file first; that is not an error.

    By default only the root's own files, `pending` and the writer staging
    directory are swept: none grows with history (30.09). `history=True`, for
    explicit recovery and rebuild, also sweeps the transaction, generation,
    projection and policy directories, where writers before 30.09 (and other
    locked writers) made their temporaries.

    `everything=True` sweeps every temporary outside `objects/`. Only a caller
    that also holds the collection guard exclusively (no capture, hold,
    import or backup can be in flight) may use it, such as a format upgrade
    whose steps may write derived files anywhere.
    """
    if everything:
        try:
            for folder, names, files in os.walk(root.path):
                if folder == str(root.path):
                    # History files are written only through writer staging (31.07).
                    names[:] = [name for name in names if name not in ("objects", "history")]
                for name in files:
                    if name.startswith(TEMP_PREFIX):
                        try:
                            unlink_guarded(Path(folder) / name, ops=ops)
                        except FileNotFoundError:
                            pass
        except OSError as error:
            raise StorageFailure(f"cannot remove stale temporary files: {error.strerror}") from None
        return
    folders = [(root.path, lambda name: name.split("-", 2)[-1] in _LOCKED_FILES)]
    folders += [(root.path / name, lambda name: True)
                for name in ((WRITER_STAGING,) + (_LOCKED_DIRECTORIES if history
                                                  else ("pending",)))]
    try:
        for folder, ours in folders:
            try:
                names = os.listdir(folder)
            except FileNotFoundError:
                continue
            stale = [name for name in names if name.startswith(TEMP_PREFIX) and ours(name)]
            for name in stale:
                try:
                    unlink_guarded(folder / name, ops=ops)
                except FileNotFoundError:
                    pass
            if stale:
                sync_directory(folder, ops=ops)
    except OSError as error:
        raise StorageFailure(f"cannot remove stale temporary files: {error.strerror}") from None


def publish_locked(root: StateRoot, batch: Batch, *, ops: FileOps = _OS,
                   checkpoint: Checkpoint | None = None) -> RootPointer:
    """The body of `publish`; the caller must already hold the writer lock."""
    envelope = batch.envelope
    hit = checkpoint or (lambda point: None)
    token = _token(envelope.operation)
    _ensure_directories(root, ops)
    staging = _writer_staging(root, ops)
    sweep_temporaries(root, ops)
    pending = pending_intents(root)
    if pending:
        raise PendingRecovery(f"pending publication requires recovery first: {pending[0]}")
    head = read_root(root, ops=ops)
    expected = ((1, None, None) if head is None
                else (head.sequence + 1, head.generation, head.transaction))
    if (envelope.sequence, envelope.previous_generation,
            envelope.previous_transaction) != expected:
        raise Conflict("batch was prepared against a different published generation")
    from .representations import object_present  # A packed object is present (16.03).
    missing = [str(item) for item in batch.required_objects()
               if not object_present(root, item, ops=ops)]
    if missing:
        raise InvalidRequest(f"batch references unstaged evidence: {', '.join(missing)}")
    previous = None if head is None else _manifest(root, head, ops)
    projections = dict(previous["projections"]) if previous else {}
    changed = {}
    for name, data in batch.projections:
        if data is None:
            projections.pop(name, None)
        else:
            changed[name] = data
            projections[name] = str(digest_bytes(data))
    policies = set(previous["policies"]) if previous else set()
    policy_files = {str(digest_bytes(data)): data for data in batch.policies}
    policies.update(policy_files)
    transaction = encode_envelope(envelope)
    manifest = canonical_json({
        "schema": STORE_SCHEMA, "generation": str(envelope.generation),
        "sequence": envelope.sequence, "operation": str(envelope.operation),
        "transaction": str(digest_bytes(transaction)),
        "previous": None if head is None else str(head.generation),
        "projections": projections, "policies": sorted(policies)})
    after = RootPointer(envelope.generation, envelope.sequence, envelope.operation,
                        digest_bytes(transaction), digest_bytes(manifest))
    history = {str(digest_bytes(data)): data for data in batch.history}
    intent = canonical_json({
        "schema": STORE_SCHEMA, "operation": str(envelope.operation),
        "request": str(envelope.request),
        "before": None if head is None else head.encoded(), "after": after.encoded(),
        "projections": sorted(str(digest_bytes(data)) for data in changed.values()),
        "policies": sorted(policy_files),
        "objects": [str(item) for item in batch.required_objects()],
        # Present only when a schema-2 case adds history (31.01).
        **({"history": sorted(history)} if history else {})})
    intent_name = f"{envelope.operation}.json"
    # Before any file of this publication (30.09): see request_index.claim.
    from .request_index import claim
    claim(root, envelope.operation, ops)
    write_durable(root.path / "pending", intent_name, intent, token=token, ops=ops,
                  checkpoint=lambda point: hit(f"intent:{point}"), staging=staging)
    for digest, data in sorted(policy_files.items()):
        _put(root.path / "policy", f"{parse_digest(digest).hex}.json", data, token, ops,
             checkpoint, "policy", staging)
    if history:
        from .case_entries import write as write_history
        write_history(root, history, ops=ops, put=lambda directory, name, data: _put(
            directory, name, data, token, ops, checkpoint, "history", staging))
    for data in changed.values():
        _put(root.path / "projections", f"{digest_bytes(data).hex}.json", data, token, ops,
             checkpoint, "projection", staging)
    _put(root.path / "transactions",
         _transaction_name(envelope.sequence, envelope.operation), transaction, token, ops,
         checkpoint, "transaction", staging)
    _put(root.path / "generations", f"{envelope.generation}.json", manifest, token, ops,
         checkpoint, "manifest", staging)
    # Linearization point: before this replace readers see the old head,
    # after it the new one. Nothing above is reachable from the old root.
    write_durable(root.path, ROOT_NAME, canonical_json(after.encoded()), replace=True,
                  token=token, ops=ops, checkpoint=lambda point: hit(f"root:{point}"),
                  staging=staging)
    hit("before:cleanup")
    try:
        unlink_guarded(root.path / "pending" / intent_name, ops=ops)
    except OSError as error:
        raise StorageFailure(f"cannot remove completed intent: {error.strerror}") from None
    sync_directory(root.path / "pending", ops=ops)
    hit("after:cleanup")
    return after
