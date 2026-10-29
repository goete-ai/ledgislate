"""Durable request identity, read-only diagnosis and explicit recovery.

A request ID belongs to exactly one canonical request body. Submitting the same
ID and body again returns the original receipt, or resumes that request's own
interrupted publication, and never publishes a second event. Recovery acts only
on states it recognizes exactly: the root is the intent's `before` or its
`after`. Anything else is reported and left untouched. An unrelated write never
recovers another operation's intent; that takes an explicit `recover`.
"""

from collections.abc import Callable
from dataclasses import dataclass
import os

from ledgislate.domain.errors import (Conflict, IntegrityFailure, InvalidRequest, PendingRecovery,
                                      LedgislateError, StorageFailure)
from ledgislate.domain.identity import (ObjectID, TypedID, canonical_json, digest_bytes,
                                        parse_canonical, parse_digest, parse_id)
from ledgislate.domain.records import decode_envelope

from .files import (Checkpoint, FileOps, StateRoot, _OS, acquire_writer_lock, read_regular,
                    sync_directory, write_durable, entries)
from .publication import (ROOT_NAME, Batch, RootPointer, _exists, _object_path, _pointer,
                          _schema, _token, _transaction_name, pending_intents, publish_locked,
                          read_root, sweep_temporaries)

# Diagnosis states. Only the first four are safe for `recover` to act on.
CLEAN, ROLL_FORWARD, CLEANUP, ABANDON = "clean", "roll_forward", "cleanup", "abandon"
AMBIGUOUS, DAMAGED, CONTRADICTORY = "ambiguous", "damaged", "contradictory"

_NEXT = {
    CLEAN: "none",
    ROLL_FORWARD: "run recovery to publish the fully staged generation",
    CLEANUP: "run recovery to remove the completed intent",
    ABANDON: "run recovery to discard the incomplete intent; resubmit the request",
    AMBIGUOUS: "inspect the pending intents manually; recovery will not choose between them",
    DAMAGED: "inspect the named file; recovery will not publish or discard altered content",
    CONTRADICTORY: "inspect root.json; it matches neither side of the pending intent",
}


@dataclass(frozen=True, slots=True)
class Diagnosis:
    """What a pending publication looks like and the safe next action."""

    state: str
    operation: str | None = None
    detail: str = ""

    @property
    def next_action(self) -> str:
        return _NEXT[self.state]


@dataclass(frozen=True, slots=True)
class _Intent:
    name: str
    operation: TypedID
    request: ObjectID
    before: RootPointer | None
    after: RootPointer
    projections: tuple[ObjectID, ...]
    policies: tuple[ObjectID, ...]
    objects: tuple[ObjectID, ...]
    history: tuple[ObjectID, ...] = ()


def _intent(root: StateRoot, name: str, ops: FileOps) -> _Intent:
    value = parse_canonical(read_regular(root.path / "pending" / name, ops=ops))
    fields = {"schema", "operation", "request", "before", "after", "projections", "policies",
              "objects"}
    # A publication that adds case history files lists them too (31.01).
    value = _schema(value, "pending intent", frozenset(
        fields | ({"history"} if type(value) is dict and "history" in value else set())))
    operation = parse_id(value["operation"], "operation")
    if name != f"{operation}.json":
        raise InvalidRequest("pending intent name differs from its operation")
    digests = []
    for field in ("projections", "policies", "objects", "history"):
        if field == "history" and field not in value:
            digests.append(())
            continue
        if type(value[field]) is not list:
            raise InvalidRequest(f"pending intent {field} must be an array")
        digests.append(tuple(parse_digest(item) for item in value[field]))
    after = _pointer(value["after"], "pending intent root")
    before = None if value["before"] is None else _pointer(value["before"], "pending intent root")
    if after.operation != operation or after.sequence != (before.sequence + 1 if before else 1):
        raise InvalidRequest("pending intent does not describe one generation step")
    return _Intent(name, operation, parse_digest(value["request"]), before, after, *digests)


def _staged(root: StateRoot, intent: _Intent, ops: FileOps) -> tuple[str, str]:
    """Classify the intent's files: ("complete" | "incomplete" | "altered", detail)."""
    after = intent.after
    files = [(root.path / "transactions" / _transaction_name(after.sequence, after.operation),
              after.transaction),
             (root.path / "generations" / f"{after.generation}.json", after.manifest)]
    files += [(root.path / "projections" / f"{item.hex}.json", item)
              for item in intent.projections]
    files += [(root.path / "policy" / f"{item.hex}.json", item) for item in intent.policies]
    files += [(_object_path(root, item), item) for item in intent.objects]
    from .case_entries import path_of
    files += [(path_of(root, str(item)), item) for item in intent.history]
    missing = ""
    for path, digest in files:
        relative = path.relative_to(root.path).as_posix()
        if not _exists(path, ops):
            missing = missing or relative
        elif not _matches(path, digest, ops):
            return "altered", relative
    return ("incomplete", missing) if missing else ("complete", "")


def _matches(path, digest, ops) -> bool:
    """Whether a file's bytes have `digest`, hashed in chunks (27.04)."""
    import hashlib
    from .files import stream_regular
    hasher = hashlib.new(digest.algorithm)
    for chunk in stream_regular(path, ops=ops):
        hasher.update(chunk)
    return hasher.hexdigest() == digest.hex


def _diagnose(root: StateRoot, ops: FileOps) -> tuple[Diagnosis, _Intent | None]:
    names = pending_intents(root)
    if not names:
        return Diagnosis(CLEAN), None
    if len(names) > 1:
        return Diagnosis(AMBIGUOUS, None, f"{len(names)} pending intents: {', '.join(names)}"), None
    try:
        intent = _intent(root, names[0], ops)
        head = read_root(root, ops=ops)
    except LedgislateError as error:
        if isinstance(error, StorageFailure):
            raise
        return Diagnosis(DAMAGED, None, f"pending/{names[0]}: {error.message}"), None
    operation = str(intent.operation)
    status, detail = _staged(root, intent, ops)
    if status == "altered":
        return Diagnosis(DAMAGED, operation, f"{detail} differs from the pending intent"), intent
    if head == intent.after:
        if status != "complete":
            return Diagnosis(DAMAGED, operation, f"published generation is missing {detail}"), intent
        return Diagnosis(CLEANUP, operation, "the generation is published"), intent
    if head == intent.before:
        if status == "complete":
            return Diagnosis(ROLL_FORWARD, operation, "every staged file verifies"), intent
        return Diagnosis(ABANDON, operation, f"not staged: {detail}"), intent
    return Diagnosis(CONTRADICTORY, operation,
                     "root.json is neither the intent's before nor its after"), intent


def diagnose(root: StateRoot, *, ops: FileOps = _OS) -> Diagnosis:
    """Report pending publication state without locking or changing anything."""
    if not isinstance(root, StateRoot):
        raise InvalidRequest("diagnosis requires an admitted state root")
    return _diagnose(root, ops)[0]


def _remove(path, ops: FileOps) -> None:
    try:
        ops.unlink(path)
    except FileNotFoundError:
        return
    except OSError as error:
        raise StorageFailure(f"cannot remove {path}: {error.strerror}") from None
    sync_directory(path.parent, ops=ops)


def _recover_locked(root: StateRoot, ops: FileOps, checkpoint: Checkpoint | None) -> Diagnosis:
    hit = checkpoint or (lambda point: None)
    sweep_temporaries(root, ops, history=True)  # Explicit recovery sweeps everywhere.
    diagnosis, intent = _diagnose(root, ops)
    hit(f"recover:{diagnosis.state}")
    if diagnosis.state == CLEAN:
        return diagnosis
    if diagnosis.state not in (ROLL_FORWARD, CLEANUP, ABANDON):
        failure = IntegrityFailure if diagnosis.state == DAMAGED else Conflict
        raise failure(f"recovery refused ({diagnosis.state}): {diagnosis.detail}; "
                      f"{diagnosis.next_action}")
    after = intent.after
    if diagnosis.state == ROLL_FORWARD:
        write_durable(root.path, ROOT_NAME, canonical_json(after.encoded()), replace=True,
                      token=_token(intent.operation), ops=ops,
                      checkpoint=lambda point: hit(f"recover:root:{point}"))
    elif diagnosis.state == ABANDON:
        # The transaction and manifest names are specific to this attempt and
        # unreachable from the root; shared content-addressed files are kept.
        _remove(root.path / "transactions" / _transaction_name(after.sequence, after.operation),
                ops)
        _remove(root.path / "generations" / f"{after.generation}.json", ops)
    hit("recover:before:cleanup")
    _remove(root.path / "pending" / intent.name, ops)
    return diagnosis


def recover(root: StateRoot, *, ops: FileOps = _OS,
            checkpoint: Checkpoint | None = None, wait: float = 0.0) -> Diagnosis:
    """Resolve a recognized pending publication under the writer lock.

    Returns the diagnosis that was acted on. A complete staged generation is
    rolled forward, a published one has its intent removed and an incomplete
    one is discarded with the old generation still current. Ambiguous, damaged
    or contradictory state raises and nothing is changed.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("recovery requires an admitted state root")
    with acquire_writer_lock(root, ops=ops, wait=wait):
        return _recover_locked(root, ops, checkpoint)


RECOVERIES = "recoveries"


def recreate_lost_locks(root: StateRoot, *, now: int, ops: FileOps = _OS,
                        wait: float = 0.0) -> dict | None:
    """Recreate an initialized root's missing legacy lock files and record it (32.02).

    Since 32.03 the writer lock and the collection guard are `flock`s on
    directories, and a root without its lock files stays lockable. Versions
    before 32.03 lock only the files and refuse a root without `lock`, so
    recovery recreates them, exactly as `create_root` makes them, while it
    holds the writer lock: no writer of this version is running, and one of
    an earlier version that still holds a removed file cannot finish a
    publication through a recreated one without this version's re-check
    refusing its own writes. Returns None, touching nothing, when none is
    missing. The record goes to `recoveries/`, one file per recreation, and
    `verify` lists it; nothing is published, so the chain is unchanged.
    """
    from .files import lock_files_missing, recreate_locks
    if not lock_files_missing(root, ops=ops):
        return None
    with acquire_writer_lock(root, ops=ops, wait=wait):
        created = recreate_locks(root, ops=ops)
        if not created:
            return None
        head = read_root(root, ops=ops)
        record = {"schema": 1, "kind": "lock_recreated", "files": created, "at": now,
                  "generation": None if head is None else str(head.generation),
                  "sequence": 0 if head is None else head.sequence}
        folder = root.path / RECOVERIES
        try:
            os.mkdir(folder, 0o700)
        except FileExistsError:
            pass
        name = f"{now:012d}-{digest_bytes(canonical_json(record)).hex[:16]}.json"
        write_durable(folder, name, canonical_json(record), token="recover", ops=ops)
    return record


def lock_recreations(root: StateRoot, *, ops: FileOps = _OS) -> list[dict]:
    """Every recorded lock recreation, oldest first."""
    folder = root.path / RECOVERIES
    if not folder.is_dir():
        return []
    return [parse_canonical(read_regular(folder / name, ops=ops))
            for name in sorted(entries(folder)) if name.endswith(".json")]


@dataclass(frozen=True, slots=True)
class Receipt:
    """The published generation of a request; `replayed` marks a recognized retry."""

    pointer: RootPointer
    replayed: bool


def _published(root: StateRoot, operation: TypedID, ops: FileOps
               ) -> tuple[RootPointer, ObjectID] | None:
    """Find the transaction an operation already published, if any.

    The filename is an index candidate, not proof of publication. Verify that
    its bytes belong to the chain rooted at the published head before treating
    it as a receipt. An abandoned or noncooperating branch must never replay.
    """
    from .request_index import find
    head = read_root(root, ops=ops)
    indexed = find(root, operation, head, ops)  # 30.09: no listing or chain walk.
    if indexed != "unknown":
        return indexed
    suffix = f"-{operation}.json"
    try:
        names = [name for name in entries(root.path / "transactions")
                 if name.endswith(suffix)]
    except FileNotFoundError:
        return None
    except OSError as error:
        raise StorageFailure(f"cannot list transactions: {error.strerror}") from None
    if not names:
        return None
    head = read_root(root, ops=ops)
    data = read_regular(root.path / "transactions" / names[0], ops=ops)
    envelope = decode_envelope(data)
    if (len(names) != 1 or envelope.operation != operation
            or names[0] != _transaction_name(envelope.sequence, operation)
            or head is None or envelope.sequence > head.sequence):
        raise IntegrityFailure(f"transaction for {operation} is not part of the published chain")
    # Import locally: snapshots uses this lookup for idempotent rebuilding.
    from .snapshots import _chain
    problems = []
    # Walk back only as far as the candidate transaction's own sequence (18.02).
    pointers, envelopes = _chain(root, head, ops, problems,
                                 head.sequence - envelope.sequence + 1)
    matches = [(pointer, row) for pointer, row in zip(pointers, envelopes)
               if row.operation == operation]
    if (problems or len(matches) != 1
            or matches[0][1] != envelope
            or matches[0][0].transaction != digest_bytes(data)
            or (matches[0][0].sequence, matches[0][0].generation,
                matches[0][0].operation) != (envelope.sequence, envelope.generation, operation)):
        raise IntegrityFailure(f"transaction for {operation} is not part of the published chain")
    return matches[0][0], envelope.request


def _request_digest(root: StateRoot, operation: TypedID, request: bytes) -> ObjectID:
    if not isinstance(root, StateRoot):
        raise InvalidRequest("submission requires an admitted state root")
    if not isinstance(operation, TypedID) or operation.kind != "operation":
        raise InvalidRequest("a request is identified by an operation ID")
    parse_canonical(request)
    return digest_bytes(request)


def _lookup_locked(root: StateRoot, operation: TypedID, body: ObjectID, ops: FileOps,
                   checkpoint: Checkpoint | None) -> Receipt | None:
    """Resolve only this request's pending work, then verify its original receipt."""
    names = pending_intents(root)
    if names:
        if names != (f"{operation}.json",):
            raise PendingRecovery("another operation's publication is pending; run explicit "
                                  f"recovery first: {', '.join(names)}")
        diagnosis, intent = _diagnose(root, ops)
        if intent is not None and intent.request != body:
            raise Conflict("request ID is already bound to a different request body")
        _recover_locked(root, ops, checkpoint)
        from .request_index import catch_up
        catch_up(root, read_root(root, ops=ops), ops)  # A recovered publication (30.09).
    found = _published(root, operation, ops)
    if found is None:
        return None
    pointer, recorded = found
    if recorded != body:
        raise Conflict("request ID is already bound to a different request body")
    return Receipt(pointer, True)


def lookup(root: StateRoot, operation: TypedID, request: bytes, *, ops: FileOps = _OS,
           checkpoint: Checkpoint | None = None, wait: float = 0.0) -> Receipt | None:
    """Recognize a request before acquiring its mutable inputs again.

    A recognized retry is checked against the original body and may resume its
    own pending publication through the same recovery protocol as ``submit``.
    An unknown request returns None without creating state. Inputs or evidence
    no longer being available does not invalidate an already published receipt.
    The later submit still repeats this check under its publication lock, so
    this lookup grants no reservation and cannot create duplicate publications.
    """
    body = _request_digest(root, operation, request)
    with acquire_writer_lock(root, ops=ops, wait=wait):
        return _lookup_locked(root, operation, body, ops, checkpoint)


def submit(root: StateRoot, operation: TypedID, request: bytes,
           build: Callable[[RootPointer | None], Batch], *, ops: FileOps = _OS,
           checkpoint: Checkpoint | None = None, wait: float = 0.0) -> Receipt:
    """Publish a request exactly once, however many times it is submitted.

    `request` is the canonical request body. `build` receives the current head
    and returns the batch for it; it is not called for a recognized retry. A
    pending intent of this same request is resumed. A pending intent of any
    other operation is left alone and reported as needing explicit recovery.
    """
    body = _request_digest(root, operation, request)
    with acquire_writer_lock(root, ops=ops, wait=wait):
        found = _lookup_locked(root, operation, body, ops, checkpoint)
        if found is not None:
            return found
        batch = build(read_root(root, ops=ops))
        if not isinstance(batch, Batch):
            raise InvalidRequest("a request builder must return a Batch")
        batch.__post_init__()
        if batch.envelope.operation != operation or batch.envelope.request != body:
            raise InvalidRequest("batch envelope does not bind this request ID and body")
        published = publish_locked(root, batch, ops=ops, checkpoint=checkpoint)
        # Index it while still holding the lock, after the root names it (30.09).
        from .request_index import catch_up
        catch_up(root, published, ops)
        return Receipt(published, False)
