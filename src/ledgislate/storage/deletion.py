"""Payload deletion with tombstones and minimal retained receipts (16.05).

Deletion is per attachment, reclamation per object:

1. Each requested capture first gets a tombstone naming the retention policy.
   From that moment it is `deleted_by_policy` (or `derivative_only`), never
   usable and never reported as corrupt or passed anew.
2. Only then are bytes reclaimed: an object (a blob, a directory manifest or
   a member) is removed only when every capture that stores it is
   tombstoned. A loose file is unlinked; a packed member is removed by
   rewriting its pack without it. Objects still stored by a live attachment
   are kept and reported.

What stays is minimal: the capture record (identity, kind, digest, size,
facts), the tombstone (policy) and any derivation records. The ledger's
transactions, projections, reset epochs, request identities, results and
action uses are never touched, so recovery, idempotent replays and action
history survive. No message or log text is copied into any receipt.

`purge_metadata` is the separate, explicit operation that removes even the
retained metadata, and only of a capture no case and no derivative names.
"""

from __future__ import annotations

import os

from ledgislate.domain.errors import Conflict, InvalidRequest, StorageFailure
from ledgislate.domain.identity import TypedID, parse_canonical, parse_digest, parse_id

from .files import (FileOps, StateRoot, _OS, acquire_writer_lock, read_regular,
                    sync_directory, entries, unlink_guarded)
from .inspection import record_policy_deletion
from .publication import _exists, _object_path, pending_intents
from .representations import drop_packed, sweep_orphan_packs
from .retention import load_attachments


def delete_payloads(root: StateRoot, captures, *, policy: str, ops: FileOps = _OS,
                    revalidate=None, wait: float = 0.0) -> dict:
    """Tombstone the captures, then reclaim objects no live attachment stores.

    Tombstones are written under the writer lock, so no publication (a new
    reference, a preparation, a pin) can interleave with them. `revalidate`
    (16.06), when given, is called there with the capture names not yet
    tombstoned and returns {capture: reason} for those no longer deletable;
    they are skipped and reported as `dropped`.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("deletion needs an admitted state root")
    if not isinstance(policy, str) or not policy.strip():
        raise InvalidRequest("a deletion names the retention policy that requires it")
    requested = [c if isinstance(c, TypedID) else parse_id(c, "capture") for c in captures]
    if not requested:
        raise InvalidRequest("name at least one capture to delete")
    with acquire_writer_lock(root, ops=ops, wait=wait):
        if pending_intents(root):
            raise Conflict("a pending publication requires recovery before deletion")
        attachments = {a.capture: a for a in load_attachments(root, ops=ops)}
        unknown = [str(c) for c in requested if str(c) not in attachments]
        if unknown:
            raise InvalidRequest(f"no capture record for: {', '.join(unknown)}")
        fresh = [str(c) for c in requested
                 if not _exists(root.path / "tombstones" / f"{c}.json", ops)]
        skipped = dict(sorted(revalidate(fresh).items())) if revalidate and fresh else {}
        requested = [c for c in requested if str(c) not in skipped]
        # 1. Availability transitions first: tombstones, durably, before any unlink.
        tombstoned, already = [], []
        for capture in requested:
            if str(capture) not in fresh:
                already.append(str(capture))
            else:
                record_policy_deletion(root, capture, policy, ops=ops)
                tombstoned.append(str(capture))
        folder = root.path / "tombstones"
        dead = ({name[:-5] for name in entries(folder) if name.endswith(".json")}
                if folder.is_dir() else set())
        # 2. Reclaim objects every storing attachment has released.
        holders: dict[str, set[str]] = {}
        for capture, attachment in attachments.items():
            for item in attachment.objects:
                holders.setdefault(item, set()).add(capture)
        wanted = {item for capture in requested for item in attachments[str(capture)].objects}
        reclaim = sorted(item for item in wanted if holders[item] <= dead)
        kept = sorted(item for item in wanted if not holders[item] <= dead)
        removed_loose = []
        for item in reclaim:
            path = _object_path(root, parse_digest(item))
            try:
                unlink_guarded(path, ops=ops)
                removed_loose.append(item)
            except FileNotFoundError:
                pass
            except OSError as error:
                raise StorageFailure(f"cannot remove {item}: {error.strerror}") from None
        if (root.path / "objects" / "sha256").is_dir():
            sync_directory(root.path / "objects" / "sha256", ops=ops)
    dropped = drop_packed(root, [parse_digest(i) for i in reclaim], ops=ops, wait=wait)
    sweep_orphan_packs(root, ops=ops, wait=wait)
    return {"policy": policy, "tombstoned": tombstoned, "already_tombstoned": already,
            "reclaimed": reclaim, "removed_loose": removed_loose, "removed_packed": dropped,
            "kept_shared": kept, "dropped": skipped}


def purge_metadata(root: StateRoot, capture, *, referenced: set[str],
                   ops: FileOps = _OS) -> dict:
    """Explicitly erase a deleted, unreferenced capture's remaining metadata.

    Ordinary retention never does this. It is refused while the capture still
    has bytes, or while any case (`referenced`) or derivative names it,
    because that history, its idempotent replays and its recovery depend on
    the record. The receipt lists exactly what is lost.
    """
    capture = capture if isinstance(capture, TypedID) else parse_id(capture, "capture")
    name = f"{capture}.json"
    if str(capture) in referenced:
        raise Conflict(f"{capture} is referenced by recorded history; its metadata cannot be "
                       "purged")
    if not _exists(root.path / "tombstones" / name, ops):
        raise Conflict(f"{capture} still has its payload; delete it under a policy first")
    derived = root.path / "derivations"
    if derived.is_dir():
        for record in entries(derived):
            if record.endswith(".json") and parse_canonical(read_regular(
                    derived / record, ops=ops)).get("original") == str(capture):
                raise Conflict(f"{capture} is the original of derivative {record[:-5]}")
    removed = []
    with acquire_writer_lock(root, ops=ops):
        for folder in ("staging", "tombstones", "derivations", "withdrawals"):
            path = root.path / folder / name
            if _exists(path, ops):
                unlink_guarded(path, ops=ops)
                sync_directory(root.path / folder, ops=ops)
                removed.append(folder)
    return {"capture": str(capture), "removed": removed,
            "lost": ["capture identity, digest and size", "deletion-policy receipt",
                     "any derivation relation it held",
                     "the ability to replay or recover requests naming it"]}


__all__ = ["delete_payloads", "purge_metadata"]
