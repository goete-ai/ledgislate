"""A derived index of published requests: operation -> its receipt (30.09).

Finding whether a request was already published, and its receipt, otherwise
lists every transaction name and walks the chain back from the head to the
request's sequence, under the writer lock. The index keeps one small file per
published operation (`request-index/<operation>.json`: its sequence,
generation, transaction digest and request digest) and `request-index/
through.json`, the head it is complete through.

It is derived data outside the published format, written only by a writer
holding the lock and only after a root publication succeeded. Published
history only ever grows from the head, so every generation a root ever named
stays in the chain of every later head: an entry recorded after publication
is a proof of membership, and with the index complete through the current
head a missing entry proves the request unpublished. An entry is still checked
against the transaction's bytes before it is trusted. If the index lags the
head (a writer died between publishing and indexing), the missing tail is
indexed by walking only those transactions; if it is missing, ahead of the
head or unreadable, callers fall back to the full scan and the writer
rebuilds it. Readers never write it.
"""

from ledgislate.domain.errors import IntegrityFailure, InvalidRequest, StorageFailure
from ledgislate.domain.identity import (ObjectID, TypedID, canonical_json, digest_bytes,
                                        parse_canonical, parse_digest, parse_id)
from ledgislate.domain.records import decode_envelope

from .files import FileOps, StateRoot, _OS, read_regular, sync_directory, write_durable

FOLDER = "request-index"
THROUGH = "through.json"
CLAIMS = "claims"


def _read(path, ops: FileOps) -> dict | None:
    try:
        value = parse_canonical(read_regular(path, ops=ops))
    except (FileNotFoundError, IntegrityFailure, InvalidRequest, StorageFailure, OSError):
        return None
    return value if type(value) is dict and value.get("schema") == 1 else None


def complete_through(root: StateRoot, head, ops: FileOps = _OS) -> bool:
    """Whether the index covers exactly the published chain up to `head`."""
    marker = _read(root.path / FOLDER / THROUGH, ops)
    return (head is not None and marker is not None
            and marker.get("sequence") == head.sequence
            and marker.get("generation") == str(head.generation))


def find(root: StateRoot, operation: TypedID, head, ops: FileOps = _OS):
    """(pointer, request digest) of a published operation; None if unpublished.

    Returns the string "unknown" when the index cannot answer (not complete
    through `head`), so the caller falls back to scanning history.
    """
    from .publication import RootPointer, _transaction_name
    if not complete_through(root, head, ops):
        return "unknown"
    entry = _read(root.path / FOLDER / f"{operation}.json", ops)
    if entry is None:
        if (root.path / FOLDER / CLAIMS / str(operation)).exists():
            # A publication of it began but is in no published generation: an
            # unpublished branch. The full scan decides, exactly as before.
            return "unknown"
        return None  # Complete through the head, never begun: never published.
    try:
        sequence, generation = entry["sequence"], parse_id(entry["generation"], "generation")
        transaction = parse_digest(entry["transaction"])
        data = read_regular(root.path / "transactions" / _transaction_name(sequence, operation),
                            ops=ops)
        envelope = decode_envelope(data, transaction)
        manifest = digest_bytes(read_regular(root.path / "generations" / f"{generation}.json",
                                             ops=ops))
    except (KeyError, TypeError, InvalidRequest, IntegrityFailure, StorageFailure, OSError):
        raise IntegrityFailure(f"transaction for {operation} is not part of the published "
                               "chain: its index entry does not match its transaction")
    if (envelope.operation != operation or envelope.sequence != sequence
            or envelope.generation != generation or sequence > head.sequence
            or str(envelope.request) != entry.get("request")):
        raise IntegrityFailure(f"transaction for {operation} is not part of the published chain")
    return RootPointer(generation, sequence, operation, transaction, manifest), envelope.request


def claim(root: StateRoot, operation: TypedID, ops: FileOps = _OS) -> None:
    """Note that a publication of `operation` is beginning; the caller holds the lock.

    Written before any of the publication's files. A claim with no index entry
    marks a transaction that may exist outside the published chain (a branch
    left unpublished), so a lookup then falls back to the full scan, which
    refuses it as before. This is what lets a missing entry prove a request
    unpublished without listing history.
    """
    folder = root.path / FOLDER / CLAIMS
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_durable(folder, str(operation), b"", token="requestclaim", ops=ops)
    except OSError as error:
        raise StorageFailure(f"cannot record the publication claim: {error}") from None


def _claim_existing(root: StateRoot, ops: FileOps) -> None:
    """Claim every operation with a transaction file, published or not (once per root)."""
    from .files import entries
    for name in entries(root.path / "transactions"):
        operation = name.rsplit(".", 1)[0].split("-", 1)[-1]
        claim(root, parse_id(operation, "operation"), ops)


def _record(root: StateRoot, pointer, request: ObjectID, ops: FileOps) -> None:
    write_durable(root.path / FOLDER, f"{pointer.operation}.json", canonical_json({
        "schema": 1, "operation": str(pointer.operation), "sequence": pointer.sequence,
        "generation": str(pointer.generation), "transaction": str(pointer.transaction),
        "request": str(request)}), token="requestindex", ops=ops)


def catch_up(root: StateRoot, head, ops: FileOps = _OS) -> None:
    """Index every published transaction up to `head`; the caller holds the lock.

    Walks back only to the sequence the index is already complete through, so
    an ordinary publication indexes one transaction. A cache: any failure
    leaves the index as it was, and lookups fall back to scanning history.
    """
    from .snapshots import _chain
    if head is None:
        return
    folder = root.path / FOLDER
    try:
        try:
            ops.mkdir(folder, 0o700)
            sync_directory(root.path, ops=ops)
        except FileExistsError:
            pass
        marker = _read(folder / THROUGH, ops)
        known = marker.get("sequence") if marker else 0
        if type(known) is not int or known > head.sequence:
            known = 0  # Ahead of this head (a restored root) or unreadable: rebuild.
        problems = []
        pointers, envelopes = _chain(root, head, ops, problems, head.sequence - known + 1)
        if problems:
            return
        if known and (not pointers or pointers[-1].sequence != known
                      or str(pointers[-1].generation) != marker.get("generation")):
            # The marker names a generation that is not in this chain: rebuild.
            pointers, envelopes = _chain(root, head, ops, problems, head.sequence)
            if problems:
                return
            known = 0
        if not known:
            # Building from nothing: transactions written before claims existed
            # (30.09), unpublished branches included, are claimed by one listing.
            _claim_existing(root, ops)
        for pointer, envelope in zip(pointers, envelopes):
            if pointer.sequence > known:
                _record(root, pointer, envelope.request, ops)
        write_durable(folder, THROUGH, canonical_json(
            {"schema": 1, "sequence": head.sequence, "generation": str(head.generation)}),
            replace=True, token="requestindex", ops=ops)
    except Exception:
        return


__all__ = ["CLAIMS", "FOLDER", "catch_up", "claim", "complete_through", "find"]
