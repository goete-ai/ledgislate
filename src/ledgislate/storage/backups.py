"""Consistent backups, verified restores and explicit workspace rebinding (17.04).

`create_backup` copies one reachable generation into a new directory while
writers keep publishing. It holds the collection guard shared, so destructive
maintenance waits but captures and publications continue. It reads
`root.json` once and copies:

- every transaction and generation manifest back to the first;
- every projection any generation names, and retained policy revisions;
- the append-only capture records and annotations (tombstones, derivations,
  withdrawals, references, import markers);
- hook spool entries;
- configuration (policy, gates, pins, hook manifest, registrations, format);
- every payload a capture, directory manifest or published record needs, as
  verified original bytes.

Interrupted publications, packs and maintenance applies are recorded in the
backup manifest as pending at backup time; their partial files are not
copied. Staging leases and views are excluded and named. `BACKUP.json`, an
inventory of every copied file with its SHA-256 and size, is written last,
after the copy verifies completely (17.01 `verify --payloads`). Any missing,
altered or concurrently removed file fails the backup and removes the
partial copy. A directory without a matching `BACKUP.json`, such as a live
copy taken with ordinary file tools, is never treated as a coherent backup.

`restore_backup` accepts only a backup whose every file matches its
inventory, copies it into a new state root and verifies it again. It then
publishes one `backup.restore` transaction through the ordinary publisher:

- epochs, reset barriers, results and receipts stay exactly as backed up, and
  the restore itself is recorded, never silent;
- every preparation that was active at backup time is cancelled, because its
  external observations are stale and no longer permission to act.

Restored repository registrations then need an explicit `rebind` (or a
relocation) before any command may resolve them by path.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest, LedgislateError
from ledgislate.domain.identity import (canonical_json, digest_bytes, parse_canonical,
                                        parse_digest)

from .files import (FileOps, StateRoot, _OS, admit_root, create_root, read_regular,
                    stream_regular, write_durable)
from .publication import ROOT_NAME, _exists, _manifest, _object_path, pending_intents, read_root

BACKUP = "BACKUP.json"
FORMAT = "ledgislate.backup.v1"
RESTORED = "restored.json"
RESTORE_WORKFLOW = "backup.restore"
ANNOTATIONS = ("staging", "tombstones", "derivations", "withdrawals", "references", "imports",
               "spool", "recoveries")
CONFIG = ("ledgislate.toml", "GATES.md", "retention-pins.json", "hooks.json",
          "registrations.json", "format.json")
EXCLUDED = {"holds": "staging leases are transient and expire",
            "views": "rendered views are not authoritative",
            "pending": "interrupted publications are recorded, not copied",
            "maintenance": "interrupted maintenance applies are recorded, not copied",
            "packs/*.intent.json": "interrupted packs are recorded, not copied"}
_NEVER = {BACKUP, "lock", "collect.lock"}


def create_backup(root: StateRoot, destination, *, now: int, ops: FileOps = _OS,
                  checkpoint=None) -> dict:
    """Copy one coherent generation into a new directory; see the module docstring."""
    from .files import collection_guard
    from .integrity import verify
    from .recovery import diagnose
    if not isinstance(root, StateRoot):
        raise InvalidRequest("backup needs an admitted state root")
    hit = checkpoint or (lambda name: None)
    with collection_guard(root, ops=ops):
        head = read_root(root, ops=ops)
        if head is None:
            raise InvalidRequest("an empty store has nothing to back up")
        target = create_root(destination, ops=ops)
        try:
            copy = _Copy(root, target, ops)
            needed, absent = _copy_generation(root, head, copy, ops)
            hit("after:generation")
            _copy_annotations(root, copy, needed, ops, absent=absent)
            _copy_objects(root, copy, needed, absent, ops)
            hit("after:objects")
            write_durable(target.path, ROOT_NAME, canonical_json(head.encoded()),
                          token="backup", ops=ops)
            report = verify(admit_root(target.path, ops=ops), payloads=True, ops=ops)
            if not report["ok"] or report["generation"] != str(head.generation):
                first = (report["problems"] or [{"kind": "pending", "subject": "", "name": "",
                                                  "detail": "pending work"}])[0]
                raise IntegrityFailure(
                    "the copy is not coherent (the source changed or is damaged): "
                    f"{first['kind']} {first['subject']} {first['name']}: {first['detail']}")
            pending = {"publication": diagnose(root, ops=ops).state,
                       "intents": list(pending_intents(root)),
                       "packs": _listing(root.path / "packs", ".intent.json"),
                       "maintenance": _listing(root.path / "maintenance", ".json")}
            pointer = canonical_json(head.encoded())
            copy.inventory[ROOT_NAME] = {"sha256": digest_bytes(pointer).hex,
                                         "size": len(pointer)}
            manifest = {
                "schema": 1, "format": FORMAT,
                "source": {"store": _first_generation(root, ops), "path": str(root.path),
                           "generation": str(head.generation), "sequence": head.sequence,
                           "backed_up_at": now},
                "pending_at_backup": pending, "excluded": EXCLUDED,
                "inventory": dict(sorted(copy.inventory.items())),
                "note": "a coherent backup of one generation; ordinary live file copies "
                        "are not backups"}
            write_durable(target.path, BACKUP, canonical_json(manifest), token="backup",
                          ops=ops)
        except BaseException:
            _remove_tree(target.path)
            raise
    return {"output": str(target.path), "source": manifest["source"],
            "files": len(manifest["inventory"]), "pending_at_backup": pending,
            "excluded": EXCLUDED, "integrity": report["scope"]}


class _Copy:
    """Files copied into a backup one at a time, with only their inventory kept (31.05).

    Each file is streamed from the source into the copy while it is hashed;
    a file with a known digest must match it. What remains in memory is each
    copied file's name, SHA-256 and size.
    """

    def __init__(self, root: StateRoot, target: StateRoot, ops):
        self.root, self.target, self.ops = root, target, ops
        self.inventory: dict[str, dict] = {}

    def file(self, name: str, digest=None, *, keep: bool = False) -> bytes | None:
        """Copy `name`; with `keep`, also return its bytes (one file, to read it)."""
        if name in self.inventory:
            return None
        hasher, kept, size = hashlib.sha256(), [], 0

        def chunks():
            nonlocal size
            for chunk in stream_regular(self.root.path / name, ops=self.ops):
                hasher.update(chunk)
                size += len(chunk)
                if keep:
                    kept.append(chunk)
                yield chunk

        try:
            _write(self.target, name, chunks(), self.ops)
        except FileNotFoundError:
            raise IntegrityFailure(f"backup refused: {name} is missing") from None
        if digest is not None and hasher.hexdigest() != digest.hex:
            raise IntegrityFailure(f"backup refused: {name} differs from its digest")
        self.inventory[name] = {"sha256": hasher.hexdigest(), "size": size}
        return b"".join(kept) if keep else None

    def object(self, digest, size: int) -> None:
        name = f"objects/sha256/{digest.hex}"
        _write(self.target, name, _Object(self.root, digest, size), self.ops)
        self.inventory[name] = {"sha256": digest.hex, "size": size}


def _copy_generation(root, head, copy, ops) -> tuple[set, set]:
    """Every generation back to the first, walked one at a time.

    Returns the objects the copied records reference and the payloads imports
    declared absent (17.03).
    """
    from .integrity import _walk, _Report
    from .portable import import_provenance
    from .publication import _transaction_name
    from .case_entries import Files
    report = _Report()
    # Nothing decoded is kept: a node copied already is not walked again (31.05).
    files, history = Files(root, ops=ops, budget=0), set()
    needed, absent, walked = set(), set(), 0
    from .losses import summary
    from .integrity import _History
    from .inspection_index import Indexes
    with Indexes(root.path) as indexes:
        verified = _History(root, head, report, ops, indexes)
        acknowledged = summary(verified.envelopes())
    absent.update(acknowledged["payloads"])
    for pointer, envelope, manifest in _walk(root, head, report, ops):
        copy.file(f"transactions/{_transaction_name(envelope.sequence, envelope.operation)}",
                  pointer.transaction)
        copy.file(f"generations/{manifest['generation']}.json", pointer.manifest)
        for text in manifest["projections"].values():
            digest = parse_digest(text)
            if text in acknowledged["projections"] and not _exists(
                    root.path / "projections" / f"{digest.hex}.json", ops):
                continue
            data = copy.file(f"projections/{digest.hex}.json", digest, keep=True)
            if data is not None:
                _copy_history(root, data, copy, files, history)
        for text in manifest["policies"]:
            copy.file(f"policy/{parse_digest(text).hex}.json", parse_digest(text))
        for record in envelope.records:
            needed |= {r.digest for r in record.references if r.kind == "object"}
        absent |= set(import_provenance((envelope,))["absent_payloads"])
        walked += 1
    expected = head.sequence - (report.history_start.sequence - 1 if report.history_start else 0)
    if report.problems or walked != expected:
        first = report.problems[0] if report.problems else {"detail": "history has a gap"}
        raise IntegrityFailure(f"backup refused: the history is not intact ({first['detail']})")
    return needed, absent


def _copy_history(root, data, copy, files, history) -> None:
    """Every history file a schema-2 projection reaches (31.07), verified.

    `history` holds the digests copied already; each comes with everything
    it reaches, so it is not walked again.
    """
    from . import case_entries
    value = parse_canonical(data)
    if type(value) is not dict or value.get("schema") != case_entries.SCHEMA:
        return
    try:
        reached = case_entries.reachable(files, value, history)
    except LedgislateError as error:
        raise IntegrityFailure(f"backup refused: {error.message}") from None
    for digest in sorted(reached):
        hexed = parse_digest(digest).hex
        copy.file(f"{case_entries.FOLDER}/{hexed[:2]}/{hexed}.json", parse_digest(digest))
    history |= reached


def _copy_annotations(root, copy, needed, ops, *, absent=()) -> None:
    """Capture records, annotations and configuration; adds what live captures need."""
    from .evidence import parse_capture_record
    from .representations import read_object
    from ledgislate.domain.identity import parse_id
    for folder in ANNOTATIONS:
        for name in _listing(root.path / folder, ".json"):
            copy.file(f"{folder}/{name}")
    for name in CONFIG:
        if _exists(root.path / name, ops):
            copy.file(name)
    for name in _listing(copy.target.path / "staging", ".json"):
        capture = name[:-5]
        if f"tombstones/{capture}.json" in copy.inventory:
            continue
        record = parse_capture_record(read_regular(copy.target.path / "staging" / name, ops=ops),
                                      parse_id(capture, "capture"))
        needed.add(record.object)
        if record.kind == "directory":
            if str(record.object) in absent and not _exists(_object_path(root, record.object), ops):
                from .representations import representation
                if representation(root, record.object, ops=ops) is None:
                    continue
            data = read_object(root, record.object, ops=ops)
            if data is None:
                raise IntegrityFailure(f"backup refused: the manifest of {capture} is "
                                       "missing")
            needed |= {parse_digest(e[3]) for e in parse_canonical(data)["entries"]
                       if e[1] == "file"}


def _copy_objects(root, copy, needed, absent, ops) -> None:
    """Every payload a retained capture or published record needs, as original bytes."""
    from .representations import representation, verify_object
    for digest in sorted(needed, key=str):
        if representation(root, digest, ops=ops) is None:
            if str(digest) in absent:
                continue  # Declared absent by an import (17.03), and verified as such.
            raise IntegrityFailure(f"backup refused: object {digest} is missing (it may have "
                                   "been removed while copying; run the backup again)")
        try:  # Verified now and streamed again when written, never held whole (27.04).
            size = verify_object(root, digest, ops=ops)
        except LedgislateError as error:
            raise IntegrityFailure(f"backup refused: object {digest} is damaged: "
                                   f"{error.message}") from None
        copy.object(digest, size)


class _Object:
    """An object to copy: its exact original bytes, streamed from the source store."""

    __slots__ = ("root", "digest", "size")

    def __init__(self, root, digest, size: int):
        self.root, self.digest, self.size = root, digest, size

    def inventory(self) -> dict:
        return {"sha256": self.digest.hex, "size": self.size}


class _File:
    """A verified backup file, streamed into the restored root."""

    __slots__ = ("path", "size")

    def __init__(self, path: Path, size: int):
        self.path, self.size = path, size


def _write(target: StateRoot, name: str, data, ops) -> None:
    folder = target.path.joinpath(*name.split("/")[:-1])
    os.makedirs(folder, 0o700, exist_ok=True)
    if isinstance(data, _Object):
        from .representations import iter_object
        data = iter_object(data.root, data.digest, ops=ops)  # Verified again while copied.
    elif isinstance(data, _File):
        data = stream_regular(data.path, ops=ops)
    write_durable(folder, name.split("/")[-1], data, token="backup", ops=ops)


def _listing(folder: Path, suffix: str) -> list[str]:
    if not folder.is_dir():
        return []
    return sorted(n for n in os.listdir(folder) if n.endswith(suffix) and not n.startswith("."))


def _first_generation(root, ops) -> str:
    from .snapshots import transactions
    return str(transactions(root, ops=ops)[0].generation)


def _remove_tree(path: Path) -> None:
    import shutil
    shutil.rmtree(path, ignore_errors=True)


# --- restore ----------------------------------------------------------------------

def read_backup(source) -> tuple[dict, dict]:
    """A backup's manifest and files, only if every file matches its inventory.

    Each file is hashed in chunks and returned as a `_File` to stream from, so
    restoring never holds a whole payload in memory (27.04).
    """
    source = Path(source)
    path = source / BACKUP
    if not path.is_file() or path.is_symlink():
        raise InvalidRequest(f"{source} has no {BACKUP}: it is not a coherent backup (an "
                             "ordinary copy of a live state root is never treated as one)")
    try:
        manifest = parse_canonical(path.read_bytes())
    except LedgislateError as error:
        raise InvalidRequest(f"{BACKUP} is malformed: {error.message}") from None
    if type(manifest) is not dict or manifest.get("format") != FORMAT or manifest.get(
            "schema") != 1 or type(manifest.get("inventory")) is not dict:
        raise InvalidRequest("unknown backup format or schema; it is not interpreted")
    files: dict[str, bytes] = {}
    for folder, names, leaves in os.walk(source):
        for name in names + leaves:
            full = Path(folder) / name
            if full.is_symlink():
                raise InvalidRequest(f"the backup contains a symbolic link: "
                                     f"{full.relative_to(source)}")
        for name in leaves:
            relative = (Path(folder) / name).relative_to(source).as_posix()
            if relative in _NEVER or name.startswith(".tmp"):
                continue
            files[relative] = Path(folder) / name
    inventory = manifest["inventory"]
    missing = sorted(set(inventory) - set(files))
    extra = sorted(set(files) - set(inventory))
    if missing or extra:
        raise IntegrityFailure("the backup differs from its inventory: "
                               + "; ".join(filter(None, [
                                   missing and f"missing {', '.join(missing[:3])}",
                                   extra and f"unlisted {', '.join(extra[:3])}"])))
    for name, entry in inventory.items():
        hasher, size = hashlib.sha256(), 0
        for chunk in stream_regular(files[name]):
            hasher.update(chunk)
            size += len(chunk)
        if (type(entry) is not dict or entry.get("size") != size
                or entry.get("sha256") != hasher.hexdigest()):
            raise IntegrityFailure(f"backup file {name} differs from its inventory")
        files[name] = _File(files[name], size)
    if ROOT_NAME not in files:
        raise IntegrityFailure("the backup has no root.json")
    return manifest, files


def restore_backup(source, destination, *, ops: FileOps = _OS) -> tuple[StateRoot, dict]:
    """Copy a verified backup into a new state root and verify it; nothing is published."""
    from .integrity import verify
    manifest, files = read_backup(source)
    target = create_root(destination, ops=ops)
    try:
        for name, data in sorted(files.items()):
            if name != ROOT_NAME:
                _write(target, name, data, ops)
        write_durable(target.path, ROOT_NAME, stream_regular(files[ROOT_NAME].path),
                      token="restore", ops=ops)
        root = admit_root(target.path, ops=ops)
        report = verify(root, payloads=True, ops=ops)
        if not report["ok"] or report["generation"] != manifest["source"]["generation"]:
            first = (report["problems"] or [{"kind": "", "subject": "", "name": "",
                                              "detail": "unexpected generation"}])[0]
            raise IntegrityFailure(f"the restored state does not verify: {first['kind']} "
                                   f"{first['subject']} {first['name']}: {first['detail']}")
    except BaseException:
        _remove_tree(target.path)
        raise
    return root, manifest


def restore_receipt(manifest: dict, cancelled: list[str]) -> dict:
    return {"workflow": RESTORE_WORKFLOW, "backup": manifest["source"],
            "pending_at_backup": manifest["pending_at_backup"],
            "cancelled_preparations": cancelled,
            "note": "epochs, reset barriers and receipts are exactly as backed up; history "
                    "after the backup is not here, and every preparation active at backup "
                    "time was cancelled"}


def mark_restored(root: StateRoot, manifest: dict, *, ops: FileOps = _OS) -> list[str]:
    """Record which restored repository registrations still need explicit rebinding."""
    from .registrations import load_registrations
    registrations, _ = load_registrations(root, ops=ops)
    repositories = sorted(str(r.id) for r in registrations.repositories)
    write_durable(root.path, RESTORED, canonical_json({
        "schema": 1, "backup": manifest["source"], "repositories": repositories,
        "rebound": []}), replace=True, token="restore", ops=ops)
    return repositories


def restored(root: StateRoot, *, ops: FileOps = _OS) -> dict | None:
    path = root.path / RESTORED
    return parse_canonical(read_regular(path, ops=ops)) if _exists(path, ops) else None


def require_rebound(root: StateRoot, repository: str, *, ops: FileOps = _OS) -> None:
    marker = restored(root, ops=ops)
    if marker and repository in marker["repositories"] and repository not in marker["rebound"]:
        raise Conflict(f"this state root was restored from a backup: repository {repository} "
                       "must be rebound explicitly ('ledgislate rebind --repository PATH', "
                       "or '--relocate ID' if it moved) before it is used")


def mark_rebound(root: StateRoot, repository: str, *, ops: FileOps = _OS) -> dict:
    marker = restored(root, ops=ops)
    if marker is None:
        raise InvalidRequest("this state root was not restored from a backup; nothing to rebind")
    if repository not in marker["repositories"]:
        raise InvalidRequest(f"repository {repository} was not restored from the backup; it "
                             "registers as new without rebinding")
    if repository not in marker["rebound"]:
        marker = {**marker, "rebound": sorted(marker["rebound"] + [repository])}
        write_durable(root.path, RESTORED, canonical_json(marker), replace=True,
                      token="rebind", ops=ops)
    return marker


__all__ = ["create_backup", "mark_rebound", "mark_restored", "read_backup", "require_rebound",
           "restore_backup", "restore_receipt", "restored"]
