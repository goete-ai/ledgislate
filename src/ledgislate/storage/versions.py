"""Storage format admission, explicit upgrades and complete backups.

The storage format version is separate from the API, catalogue and record
schemas. A root without `format.json` is format 1, the layout first shipped.
Reads never upgrade. An upgrade is an explicit, previewable, resumable request
that may add or replace derived files but must leave the root pointer, every
transaction, projection, policy and evidence object byte-identical, so it has
no way to add a result, reset or completion. `backup` here copies exactly what
one generation's records reach (transactions, manifests, current projections,
policies and referenced objects) and fails if any of it is missing. It is the
format engine's generation copy. The complete operational backup, with
capture records, evidence payloads and a verified inventory, is
`storage.backups.create_backup` (17.04).
"""

from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path

from ledgislate.domain.errors import (Conflict, IntegrityFailure, InvalidRequest,
                                      StorageFailure)
from ledgislate.domain.identity import (ObjectID, TypedID, canonical_json, digest_bytes,
                                        parse_canonical, parse_digest)

from .files import (Checkpoint, FileOps, StateRoot, _OS, acquire_writer_lock,
                    admit_root, create_root, read_regular, stream_regular, sync_directory,
                    write_durable)
from .format import (CURRENT, FORMAT_NAME, UnsupportedVersion, admit_version,
                     storage_version)
from .publication import (ROOT_NAME, _exists, _object_path, _token, _transaction_name,
                          pending_intents, sweep_temporaries)
from .snapshots import snapshot, transactions

@dataclass(frozen=True, slots=True)
class Step:
    """One format transition. `apply` must be idempotent and resumable.

    `apply(root, retain, checkpoint)` may create derived files and may replace
    a derived file only after calling `retain(relative_path)`, which keeps the
    original as the rollback source. It must not touch authoritative content;
    the engine verifies that afterwards.
    """

    source: int
    target: int
    description: str
    apply: Callable[[StateRoot, Callable[[str], None], Checkpoint], None]


def _declare_entries(root: StateRoot, retain, checkpoint) -> None:
    """Format 1 -> 2 (31.02) changes no file: it only declares that case
    projections may now be schema-2 records over history entries. Existing
    cases move with `migrate-cases`, an ordinary publication."""


STEPS: tuple[Step, ...] = (
    Step(1, 2, "case history as entries with a compact current record (31.01); "
               "existing cases move with migrate-cases", _declare_entries),)


@dataclass(frozen=True, slots=True)
class UpgradePlan:
    """What an upgrade would do; computing it changes nothing."""

    current: int
    target: int
    steps: tuple[tuple[int, int, str], ...]
    interrupted: str | None = None


def _path(steps: tuple[Step, ...], current: int, target: int) -> tuple[Step, ...]:
    by_source = {step.source: step for step in steps}
    if len(by_source) != len(steps) or any(step.target != step.source + 1 for step in steps):
        raise InvalidRequest("upgrade steps must be distinct single-version transitions")
    if target < current:
        raise InvalidRequest("downgrades are not supported; restore the retained source instead")
    chosen = []
    for version in range(current, target):
        if version not in by_source:
            raise UnsupportedVersion(f"no upgrade from storage format {version} is available")
        chosen.append(by_source[version])
    return tuple(chosen)


def _record(root: StateRoot, step: Step, ops: FileOps) -> dict | None:
    path = root.path / "upgrades" / f"{step.source}-{step.target}.json"
    if not _exists(path, ops):
        return None
    return parse_canonical(read_regular(path, ops=ops))


def preview_upgrade(root: StateRoot, *, target: int = CURRENT,
                    steps: tuple[Step, ...] = STEPS, ops: FileOps = _OS) -> UpgradePlan:
    """List the transitions an upgrade would run, without changing anything."""
    current = storage_version(root, ops=ops)
    if current > target:
        raise UnsupportedVersion(
            f"state root uses storage format {current}, newer than the requested {target}")
    chosen = _path(steps, current, target)
    interrupted = None
    if chosen:
        record = _record(root, chosen[0], ops)
        if record is not None:
            interrupted = record["operation"]
    return UpgradePlan(current, target,
                       tuple((step.source, step.target, step.description) for step in chosen),
                       interrupted)


def _authority(root: StateRoot, ops: FileOps) -> ObjectID:
    """Digest of everything an upgrade must not change."""
    head = root.path / ROOT_NAME
    rows = [str(digest_bytes(read_regular(head, ops=ops))) if _exists(head, ops) else None]
    folders = ["transactions", "generations", "projections", "policy", "objects/sha256"]
    try:  # Case history files (31.07), fanned out by digest prefix; absent below format 2.
        folders += sorted(f"history/{name}" for name in os.listdir(root.path / "history")
                          if not name.startswith("."))
    except FileNotFoundError:
        pass
    except OSError as error:
        raise StorageFailure(f"cannot list {root.path / 'history'}: {error.strerror}") from None
    for folder in folders:
        directory = root.path / folder
        try:
            names = sorted(os.listdir(directory))
        except FileNotFoundError:
            names = []
        except OSError as error:
            raise StorageFailure(f"cannot list {directory}: {error.strerror}") from None
        for name in names:
            if name.startswith(".tmp-"):
                continue
            rows.append([folder, name, str(digest_bytes(read_regular(directory / name, ops=ops)))])
    return digest_bytes(canonical_json(rows))


@dataclass(frozen=True, slots=True)
class UpgradeReceipt:
    version: int
    replayed: bool


def upgrade(root: StateRoot, operation: TypedID, *, target: int = CURRENT,
            steps: tuple[Step, ...] = STEPS, ops: FileOps = _OS,
            checkpoint: Checkpoint | None = None) -> UpgradeReceipt:
    """Run the previewed transitions durably under the writer lock.

    Each step first records the operation, versions and a digest of all
    authoritative content, then applies, is verified against that digest and
    finally replaces `format.json`. A killed upgrade leaves either the exact
    original format with that record, or the migrated format; rerunning the
    same operation resumes or reports completion. Another operation cannot take
    over an interrupted step.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("upgrade requires an admitted state root")
    if not isinstance(operation, TypedID) or operation.kind != "operation":
        raise InvalidRequest("an upgrade is identified by an operation ID")
    hit = checkpoint or (lambda point: None)
    token = _token(operation)
    from .files import collection_guard
    if storage_version(root, ops=ops) > target:  # Refuse before creating any lock file.
        raise UnsupportedVersion(f"state root uses storage format "
                                 f"{storage_version(root, ops=ops)}, newer than the requested "
                                 f"{target}")
    # An upgrade is exclusive maintenance: no capture may be in flight, so every
    # temporary a killed upgrade left can be swept (guard first, then writer; 18.03).
    with collection_guard(root, exclusive=True, ops=ops), acquire_writer_lock(root, ops=ops):
        sweep_temporaries(root, ops, everything=True)
        if pending_intents(root):
            raise Conflict("a pending publication requires recovery before upgrade")
        current = storage_version(root, ops=ops)
        if current > target:
            raise UnsupportedVersion(
                f"state root uses storage format {current}, newer than the requested {target}")
        chosen = _path(steps, current, target)
        if not chosen:
            done = [step for step in steps if step.target == current]
            record = _record(root, done[0], ops) if done else None
            return UpgradeReceipt(current, bool(record and record["operation"] == str(operation)))
        directory = root.path / "upgrades"
        try:
            ops.mkdir(directory, 0o700)
            sync_directory(root.path, ops=ops)
        except FileExistsError:
            pass
        except OSError as error:
            raise StorageFailure(f"cannot create {directory}: {error.strerror}") from None
        for step in chosen:
            name = f"{step.source}-{step.target}"
            authority = _authority(root, ops)
            record = _record(root, step, ops)
            if record is None:
                write_durable(directory, f"{name}.json", canonical_json({
                    "schema": 1, "operation": str(operation), "source": step.source,
                    "target": step.target, "authority": str(authority)}), token=token, ops=ops,
                    checkpoint=lambda point: hit(f"record:{point}"))
            elif record["operation"] != str(operation):
                raise Conflict(f"upgrade {name} was started by {record['operation']}; "
                               "resume it with that operation")
            elif record["authority"] != str(authority):
                raise IntegrityFailure("authoritative content changed since the upgrade began")

            def retain(relative: str, name: str = name) -> None:
                source = root.path / relative
                if Path(relative).is_absolute() or ".." in Path(relative).parts:
                    raise InvalidRequest("retained paths are relative to the state root")
                kept = directory / name
                try:
                    ops.mkdir(kept, 0o700)
                except FileExistsError:
                    pass
                flat = relative.replace("/", "__")
                # The first retained copy is the original; never overwrite it.
                if _exists(source, ops) and not _exists(kept / flat, ops):
                    write_durable(kept, flat, read_regular(source, ops=ops), token=token, ops=ops)

            hit(f"step:{name}:before")
            step.apply(root, retain, lambda point, name=name: hit(f"step:{name}:{point}"))
            hit(f"step:{name}:after")
            if _authority(root, ops) != authority:
                raise IntegrityFailure(
                    f"upgrade {name} changed authoritative content; format left at {step.source}")
            write_durable(root.path, FORMAT_NAME,
                          canonical_json({"schema": 1, "storage": step.target}), replace=True,
                          token=token, ops=ops, checkpoint=lambda point: hit(f"format:{point}"))
        return UpgradeReceipt(target, False)


def _copy(source: Path, target: Path, digest: ObjectID | None, ops: FileOps) -> None:
    if _exists(target, ops):
        return  # Two qualifications can share one content-addressed file.
    if not _exists(source, ops):
        raise IntegrityFailure(f"backup is incomplete: reachable file is missing: {source.name}")

    def chunks():
        # Streamed and checked as it is copied (27.04); a mismatch aborts the write.
        hasher = hashlib.new(digest.algorithm) if digest is not None else None
        for chunk in stream_regular(source, ops=ops):
            if hasher is not None:
                hasher.update(chunk)
            yield chunk
        if hasher is not None and hasher.hexdigest() != digest.hex:
            raise IntegrityFailure(f"backup is incomplete: {source.name} differs from its "
                                   "digest")

    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        write_durable(target.parent, target.name, chunks(), token="backup", ops=ops)
    except StorageFailure as error:
        raise IntegrityFailure(f"backup is incomplete: {error.message}") from None


def backup(root: StateRoot, destination: object, *, ops: FileOps = _OS) -> StateRoot:
    """Copy one complete reachable generation into a new state root.

    The destination must not exist. Every transaction and manifest back to the
    first generation, the current projections and policies and every evidence
    object the history references are verified and copied; `root.json` is
    written last. Any missing or altered reachable file fails the backup and
    removes the partial destination. Pending intents, orphans and views are
    not part of a generation and are not copied.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("backup requires an admitted state root")
    admit_version(root, ops=ops)
    view = snapshot(root, ops=ops)
    target = create_root(destination, ops=ops)
    try:
        if view.problems:
            first = view.problems[0]
            raise IntegrityFailure(
                f"backup is incomplete: {first.kind} {first.subject} {first.name}")
        if view.pointer is not None:
            if len(view.receipts) != view.pointer.sequence:
                raise IntegrityFailure("backup is incomplete: transaction history has a gap")
            for receipt in view.receipts:
                name = _transaction_name(receipt.sequence, receipt.operation)
                _copy(root.path / "transactions" / name, target.path / "transactions" / name,
                      receipt.transaction, ops)
                name = f"{receipt.generation}.json"
                _copy(root.path / "generations" / name, target.path / "generations" / name,
                      receipt.manifest, ops)
            from . import case_entries
            history = case_entries.Files(root, ops=ops)
            for item in view.projections:
                name = f"{item.digest.hex}.json"
                _copy(root.path / "projections" / name, target.path / "projections" / name,
                      item.digest, ops)
                if item.full is not None:  # A schema-2 record and its history (31.07).
                    for digest in sorted(case_entries.reachable(
                            history, parse_canonical(item.data))):
                        source = case_entries.path_of(root, digest)
                        copy = case_entries.path_of(target, digest)
                        copy.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                        _copy(source, copy, parse_digest(digest), ops)
            for digest, _ in view.policies:
                name = f"{digest.hex}.json"
                _copy(root.path / "policy" / name, target.path / "policy" / name, digest, ops)
            objects = {reference.digest for envelope in transactions(root, ops=ops)
                       for record in envelope.records for reference in record.references
                       if reference.kind == "object"}
            for digest in sorted(objects, key=str):
                if _exists(_object_path(root, digest), ops):
                    _copy(_object_path(root, digest), _object_path(target, digest), digest, ops)
                else:  # A packed original is copied as its exact, verified bytes (16.03).
                    from .representations import iter_object, representation
                    if representation(root, digest, ops=ops) is not None:
                        write_durable(_object_path(target, digest).parent, digest.hex,
                                      iter_object(root, digest, ops=ops), token="migrate",
                                      ops=ops)
            if _exists(root.path / FORMAT_NAME, ops):
                _copy(root.path / FORMAT_NAME, target.path / FORMAT_NAME, None, ops)
            for folder in ("pending",):
                (target.path / folder).mkdir(mode=0o700, exist_ok=True)
            write_durable(target.path, ROOT_NAME, canonical_json(view.pointer.encoded()),
                          token="backup", ops=ops)
        restored = snapshot(admit_root(target.path, ops=ops), ops=ops)
        if (restored.pointer, restored.projections, restored.receipts, restored.problems) != (
                view.pointer, view.projections, view.receipts, ()):
            raise IntegrityFailure("backup does not reproduce the captured generation")
    except BaseException:
        _remove_tree(target.path)
        raise
    return target


def _remove_tree(path: Path) -> None:
    for folder, names, files in os.walk(path, topdown=False):
        for name in files:
            os.unlink(os.path.join(folder, name))
        for name in names:
            os.rmdir(os.path.join(folder, name))
    os.rmdir(path)
