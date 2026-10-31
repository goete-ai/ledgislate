"""Detached read-only snapshots, projection verification and explicit rebuild.

An inspection follows `root.json` once and reads only immutable files that
root names, so it describes one logical generation even while a writer is
publishing the next. It never locks, repairs or writes. Problems with derived
or referenced files are reported in the snapshot instead of being hidden or
fixed. Rendered views are output only: nothing here reads state from them.
Rebuilding derived projections is a separate explicit publication.
"""

from collections.abc import Callable
from dataclasses import dataclass

from ledgislate.domain.errors import (Conflict, IntegrityFailure, InvalidRequest,
                                      LedgislateError, StorageFailure)
from ledgislate.domain.identity import (ObjectID, TypedID, canonical_json, digest_bytes,
                                        parse_canonical, parse_digest, parse_id)
from ledgislate.domain.records import Envelope, decode_envelope

from .files import (FileOps, StateRoot, _OS, acquire_writer_lock, read_regular,
                    sync_directory, write_durable, entries)
from .publication import (Batch, RootPointer, _exists, _manifest, _object_path, _token,
                          _transaction_name, pending_intents, publish_locked, read_root,
                          sweep_temporaries)
from .recovery import Receipt, _published

VIEW_NAME = "LEDGER.md"


@dataclass(frozen=True, slots=True)
class Problem:
    """One file that is missing, unreadable or not what the generation names."""

    kind: str      # "missing", "unreadable" or "corrupt"
    subject: str   # "projection", "policy", "object", "transaction" or "manifest"
    name: str
    detail: str


@dataclass(frozen=True, slots=True)
class Projection:
    """Current state of one qualification; `data` is None when it has a problem."""

    qualification: str
    digest: ObjectID
    data: bytes | None
    # For a schema-2 record (31.07): the schema-1 value it stands for, rebuilt
    # from its history when the snapshot was read, so `value()` is the whole case.
    full: bytes | None = None

    def value(self) -> object:
        """A fresh parsed copy; changing it cannot affect the snapshot.

        Always the schema-1 projection value: a schema-2 record's whole case.
        """
        if self.data is None:
            raise IntegrityFailure(f"projection of {self.qualification} is unavailable")
        return parse_canonical(self.full if self.full is not None else self.data)


@dataclass(frozen=True, slots=True)
class Snapshot:
    """One generation, detached from the files it was read from."""

    pointer: RootPointer | None = None
    envelope: Envelope | None = None
    projections: tuple[Projection, ...] = ()
    policies: tuple[tuple[ObjectID, bytes | None], ...] = ()
    receipts: tuple[RootPointer, ...] = ()
    problems: tuple[Problem, ...] = ()
    pending: tuple[str, ...] = ()

    @property
    def coherent(self) -> bool:
        return not self.problems


def _content(path, digest: ObjectID, subject: str, name: str, ops: FileOps,
             problems: list[Problem]) -> bytes | None:
    try:
        if not _exists(path, ops):
            problems.append(Problem("missing", subject, name, "file does not exist"))
            return None
        data = read_regular(path, ops=ops)
    except StorageFailure as error:
        problems.append(Problem("unreadable", subject, name, error.message))
        return None
    except InvalidRequest as error:
        problems.append(Problem("corrupt", subject, name, error.message))
        return None
    if digest_bytes(data, digest.algorithm) != digest:
        problems.append(Problem("corrupt", subject, name, "content differs from its digest"))
        return None
    return data


def _chain(root: StateRoot, head: RootPointer, ops: FileOps, problems: list[Problem],
           limit: int | None = None) -> tuple[tuple[RootPointer, ...], tuple[Envelope, ...]]:
    """Walk the published history newest first, verifying each binding.

    `limit` stops after that many transactions (18.02): reading the current
    generation needs only its head, so ordinary reads do not grow with history.
    """
    receipts, envelopes = [], []
    pointer: RootPointer | None = head
    following: Envelope | None = None
    boundary = None
    while pointer is not None and (limit is None or len(envelopes) < limit):
        name = _transaction_name(pointer.sequence, pointer.operation)
        data = _content(root.path / "transactions" / name, pointer.transaction, "transaction",
                        name, ops, problems)
        if data is None:
            break
        envelope = decode_envelope(data)
        if following is not None and (following.previous_transaction != pointer.transaction
                                      or following.previous_generation != pointer.generation):
            problems.append(Problem("corrupt", "transaction", name,
                                    "does not precede the transaction that names it"))
            break
        receipts.append(pointer)
        envelopes.append(envelope)
        following = envelope
        from .losses import history_start
        boundary = boundary or history_start(envelope)
        if boundary is not None and pointer.sequence == boundary.sequence:
            if pointer != boundary:
                problems.append(Problem("corrupt", "manifest", str(pointer.generation),
                                        "acknowledged history boundary differs from the chain"))
            break
        if envelope.previous_generation is None:
            break
        try:
            raw = read_regular(root.path / "generations" / f"{envelope.previous_generation}.json",
                               ops=ops)
            value = parse_canonical(raw)
            pointer = RootPointer(envelope.previous_generation, envelope.sequence - 1,
                                  parse_id(value["operation"], "operation"),
                                  envelope.previous_transaction, digest_bytes(raw))
        except (LedgislateError, KeyError, TypeError) as error:
            problems.append(Problem(
                "unreadable" if isinstance(error, StorageFailure) else "corrupt", "manifest",
                f"{envelope.previous_generation}.json", getattr(error, "message", str(error))))
            break
    return tuple(receipts), tuple(envelopes)


def _deleted_by_policy(root: StateRoot) -> set:
    """Objects whose every storing capture carries a retention tombstone (16.05/16.06)."""
    import os
    from .retention import load_attachments
    folder = root.path / "tombstones"
    if not folder.is_dir():
        return set()
    dead = {name[:-5] for name in entries(folder) if name.endswith(".json")}
    holders: dict = {}
    for attachment in load_attachments(root):
        for item in attachment.objects:
            holders.setdefault(item, set()).add(attachment.capture)
    return {item for item, captures in holders.items() if captures <= dead}


def _verify_object(root: StateRoot, digest, ops: FileOps, problems: list,
                   deleted: set = frozenset()) -> None:
    """A loose object is checked as before; a packed one must decompress exactly (16.03).

    A missing object that retention deleted (every storing capture tombstoned)
    is a recorded deletion, not a reachability problem.
    """
    from .representations import representation, verify_object
    where = representation(root, digest, ops=ops)
    if where is None and str(digest) in deleted:
        return
    if where is None:
        problems.append(Problem("missing", "object", str(digest), "file does not exist"))
        return
    try:  # Streamed with bounded memory (27.04).
        verify_object(root, digest, ops=ops)
    except StorageFailure as error:
        problems.append(Problem("unreadable", "object", str(digest), error.message))
    except InvalidRequest as error:
        problems.append(Problem("corrupt", "object", str(digest), error.message))
    except IntegrityFailure as error:
        problems.append(Problem("corrupt", "object", str(digest),
                                "content differs from its digest" if where == "loose"
                                else error.message))


def snapshot(root: StateRoot, *, history: bool = True, verify_objects: bool = True,
             ops: FileOps = _OS) -> Snapshot:
    """Read the published generation and report, without repairing, what is wrong.

    A malformed root or head manifest raises, because no generation can be
    identified. Problems below that level are returned in `problems` with every
    readable part intact. `history` walks the transaction chain back to the
    first generation; `verify_objects` checks evidence the chain references.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("inspection requires an admitted state root")
    pointer = read_root(root, ops=ops)
    pending = pending_intents(root)
    if pointer is None:
        return Snapshot(pending=pending)
    manifest = _manifest(root, pointer, ops)
    problems: list[Problem] = []
    projections = []
    from . import case_entries
    entry_files = case_entries.Files(root, ops=ops)
    for name, text in sorted(manifest["projections"].items()):
        digest = parse_digest(text)
        data = _content(root.path / "projections" / f"{digest.hex}.json", digest,
                        "projection", name, ops, problems)
        full = None
        if data is not None:
            record = parse_canonical(data)
            if type(record) is dict and record.get("schema") == case_entries.SCHEMA:
                value, found = case_entries.check(entry_files, record)
                for kind, detail in found:
                    problems.append(Problem("corrupt" if kind == "unknown_schema" else kind,
                                            "projection", name, f"{text}: {detail}"))
                if value is None:
                    data = None
                else:
                    full = canonical_json(value)
        projections.append(Projection(name, digest, data, full))
    policies = []
    for text in manifest["policies"]:
        digest = parse_digest(text)
        policies.append((digest, _content(root.path / "policy" / f"{digest.hex}.json", digest,
                                          "policy", text, ops, problems)))
    receipts, envelopes = _chain(root, pointer, ops, problems, None if history else 1)
    if verify_objects:
        seen, deleted = set(), _deleted_by_policy(root)
        from .losses import summary
        acknowledged = summary(envelopes)["payloads"]
        from .portable import import_provenance
        deleted.update(import_provenance(envelopes)["absent_payloads"])
        for envelope in envelopes:
            for record in envelope.records:
                for reference in record.references:
                    if reference.kind == "object" and reference.digest not in seen:
                        needs = f"needed by record {record.kind} {record.id}"
                        if needs in acknowledged.get(str(reference.digest), []):
                            from .representations import representation
                            if representation(root, reference.digest, ops=ops) is None:
                                continue  # Do not hide another, later reference to it.
                        seen.add(reference.digest)
                        _verify_object(root, reference.digest, ops, problems, deleted)
    return Snapshot(pointer, envelopes[0] if envelopes else None, tuple(projections),
                    tuple(policies), receipts, tuple(problems), pending)


def transactions(root: StateRoot, *, ops: FileOps = _OS) -> tuple[Envelope, ...]:
    """The verified transaction history, oldest first; any gap raises."""
    pointer = read_root(root, ops=ops)
    if pointer is None:
        return ()
    problems: list[Problem] = []
    receipts, envelopes = _chain(root, pointer, ops, problems)
    from .losses import history_start
    boundary = next((p for e in envelopes if (p := history_start(e)) is not None), None)
    expected = pointer.sequence - (boundary.sequence - 1 if boundary else 0)
    if problems or len(envelopes) != expected:
        detail = problems[0] if problems else "history ends before the first generation"
        raise IntegrityFailure(f"transaction history is not intact: {detail}")
    return tuple(reversed(envelopes))


def rebuild(root: StateRoot, operation: TypedID, generation: TypedID,
            derive: Callable[[tuple[Envelope, ...]], dict[str, bytes]], *,
            ops: FileOps = _OS) -> Receipt:
    """Republish derived projections from the verified transaction history.

    `derive` computes every qualification's projection from the authoritative
    transactions. The result is published as an ordinary new generation through
    the same publisher, under the writer lock, so readers switch atomically.
    Projection files proven corrupt are replaced; a damaged history refuses.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("rebuild requires an admitted state root")
    for value, kind in ((operation, "operation"), (generation, "generation")):
        if not isinstance(value, TypedID) or value.kind != kind:
            raise InvalidRequest(f"rebuild needs an {kind} ID")
    with acquire_writer_lock(root, ops=ops):
        sweep_temporaries(root, ops, history=True)
        if pending_intents(root):
            raise Conflict("a pending publication requires recovery before rebuild")
        request = canonical_json({"rebuild": "projections"})
        found = _published(root, operation, ops)
        if found is not None:
            if found[1] != digest_bytes(request):
                raise Conflict("request ID is already bound to a different request body")
            return Receipt(found[0], True)
        head = read_root(root, ops=ops)
        if head is None:
            raise InvalidRequest("an empty store has nothing to rebuild")
        derived = derive(transactions(root, ops=ops))
        if type(derived) is not dict:
            raise InvalidRequest("derive must return a qualification-to-bytes dictionary")
        current = _manifest(root, head, ops)["projections"]
        changes: list[tuple[str, bytes | None]] = [
            (name, None) for name in sorted(set(current) - set(derived))]
        for name, data in sorted(derived.items()):
            parse_canonical(data)
            digest = digest_bytes(data)
            path = root.path / "projections" / f"{digest.hex}.json"
            if _exists(path, ops) and read_regular(path, ops=ops) != data:
                try:
                    ops.unlink(path)
                except OSError as error:
                    raise StorageFailure(
                        f"cannot replace corrupt projection: {error.strerror}") from None
                sync_directory(path.parent, ops=ops)
            changes.append((name, data))
        envelope = Envelope(head.sequence + 1, operation, digest_bytes(request), generation,
                            head.generation, head.transaction, ())
        return Receipt(publish_locked(root, Batch(envelope, tuple(changes)), ops=ops), False)


def write_view(root: StateRoot, qualification: str, body: str, *, ops: FileOps = _OS) -> None:
    """Render a nonauthoritative Markdown view labelled with its generation."""
    parse_id(qualification, "qualification")
    if not isinstance(body, str):
        raise InvalidRequest("a view body is text")
    pointer = read_root(root, ops=ops)
    if pointer is None:
        raise InvalidRequest("an empty store has nothing to render")
    current = snapshot(root, history=False, verify_objects=False, ops=ops)
    projection = next((item for item in current.projections
                       if item.qualification == qualification), None)
    if projection is None:
        raise InvalidRequest(f"no current projection for {qualification}")
    directory = root.path / "views" / qualification
    for path in (root.path / "views", directory):
        try:
            ops.mkdir(path, 0o700)
        except FileExistsError:
            pass
        except OSError as error:
            raise StorageFailure(f"cannot create {path}: {error.strerror}") from None
    header = (f"<!-- generated view; not authoritative. generation={pointer.generation} "
              f"projection={projection.digest} -->\n\n")
    write_durable(directory, VIEW_NAME, (header + body).encode("utf-8"), replace=True,
                  token=_token(pointer.operation), ops=ops)


def view_status(root: StateRoot, qualification: str, *, ops: FileOps = _OS) -> str:
    """Report `missing`, `current` or `stale` from the view's label alone.

    The view's body is never interpreted: whatever it says about checks, the
    published generation is the only authority.
    """
    parse_id(qualification, "qualification")
    path = root.path / "views" / qualification / VIEW_NAME
    if not _exists(path, ops):
        return "missing"
    current = snapshot(root, history=False, verify_objects=False, ops=ops)
    projection = next((item for item in current.projections
                       if item.qualification == qualification), None)
    if current.pointer is None or projection is None:
        return "stale"
    expected = (f"<!-- generated view; not authoritative. generation={current.pointer.generation} "
                f"projection={projection.digest} -->")
    first = read_regular(path, ops=ops).split(b"\n", 1)[0]
    return "current" if first == expected.encode("utf-8") else "stale"
