"""Ownership of installed Git hook components, kept in the state root (14.01).

`hooks.json` lives beside the ledger, never in a repository. It records, per
effective hooks directory, each hook file Ledgislate wrote and the SHA-256 of
the exact bytes it wrote, so uninstall can remove only unchanged owned files.
The file is replaced atomically under the writer lock and only if it still has
the content the caller read.
"""

import os

from ledgislate.domain.errors import Conflict, InvalidRequest, StorageFailure
from ledgislate.domain.identity import ObjectID, canonical_json, digest_bytes, parse_canonical

from .files import FileOps, StateRoot, _OS, acquire_writer_lock, read_regular, write_durable
from .format import admit_version
from .publication import _exists, sweep_temporaries

NAME = "hooks.json"
_EMPTY = digest_bytes(b"")
STATES = ("pending", "installed")


def _check(value) -> dict:
    if type(value) is not dict or value.get("schema") != 1 or set(value) != {"schema", "installs"} \
            or type(value["installs"]) is not dict:
        raise InvalidRequest("hooks.json is malformed or of an unknown schema")
    for directory, install in value["installs"].items():
        if (not isinstance(directory, str) or type(install) is not dict
                or set(install) != {"scope", "created_directory", "hooks"}
                or not isinstance(install["scope"], str)
                or type(install["created_directory"]) is not bool
                or type(install["hooks"]) is not dict):
            raise InvalidRequest("hooks.json has a malformed install record")
        for name, hook in install["hooks"].items():
            if (not isinstance(name, str) or type(hook) is not dict
                    or set(hook) != {"sha256", "state", "request"}
                    or hook["state"] not in STATES
                    or not all(isinstance(hook[k], str) and hook[k] for k in ("sha256", "request"))):
                raise InvalidRequest("hooks.json has a malformed hook record")
    return value


def load_hook_manifest(root: StateRoot, *, ops: FileOps = _OS) -> tuple[dict, ObjectID]:
    """Read ownership records and the digest to present when saving; creates nothing."""
    if not isinstance(root, StateRoot):
        raise InvalidRequest("hook ownership belongs to an admitted state root")
    admit_version(root, ops=ops)
    path = root.path / NAME
    if not _exists(path, ops):
        return {"schema": 1, "installs": {}}, _EMPTY
    data = read_regular(path, ops=ops)
    return _check(parse_canonical(data)), digest_bytes(data)


def save_hook_manifest(root: StateRoot, value: dict, expected: ObjectID, *,
                       ops: FileOps = _OS, wait: float = 0.0) -> ObjectID:
    """Replace ownership records if they are unchanged since `expected` was read."""
    _check(value)
    with acquire_writer_lock(root, ops=ops, wait=wait):
        sweep_temporaries(root, ops)
        if load_hook_manifest(root, ops=ops)[1] != expected:
            raise Conflict("hook ownership records changed since they were read")
        data = canonical_json(value)
        write_durable(root.path, NAME, data, replace=True, token="hooks", ops=ops)
        return digest_bytes(data)


# --- 14.03: durable hook observation spool -------------------------------------
#
# `spool/` holds one file per post-commit observation that has not been fully
# accounted for (`pending`) or that matched no prepared action (`unmatched`).
# It is written without the ledger writer lock, so a busy or failing ledger
# publication can still leave a durable record of a commit that exists.

SPOOL = "spool"
SPOOL_STATES = ("pending", "unmatched", "refused")
_SPOOL_FIELDS = {"schema", "id", "state", "hook", "commit", "ref", "repository",
                 "qualification", "action", "request", "reason", "recorded_at"}
# A post-rewrite entry keeps Git's exact input until it is imported (14.06).
_REWRITE_FIELDS = {"schema", "id", "state", "hook", "repository", "command", "input",
                   "request", "reason", "recorded_at"}


def _spool_entry(value) -> dict:
    if type(value) is dict and value.get("hook") == "post-rewrite":
        if (set(value) != _REWRITE_FIELDS or value["schema"] != 1
                or value["state"] not in ("pending", "refused")
                or not all(isinstance(value[k], str) and value[k]
                           for k in ("id", "repository", "command", "input", "request",
                                     "reason"))
                or type(value["recorded_at"]) is not int):
            raise InvalidRequest("a post-rewrite spool entry is malformed")
        return value
    if (type(value) is not dict or set(value) != _SPOOL_FIELDS or value["schema"] != 1
            or value["state"] not in ("pending", "unmatched")
            or not all(isinstance(value[k], str) and value[k]
                       for k in ("id", "hook", "commit", "repository", "reason"))
            or not all(value[k] is None or isinstance(value[k], str)
                       for k in ("ref", "qualification", "action", "request"))
            or type(value["recorded_at"]) is not int
            or (value["state"] == "pending" and not (value["action"] and value["request"]))):
        raise InvalidRequest("a hook spool entry is malformed")
    return value


def _entry_name(entry_id: str) -> str:
    if not (isinstance(entry_id, str) and entry_id.isalnum()):
        raise InvalidRequest("a spool entry is named by its alphanumeric ID")
    return entry_id + ".json"


def save_spool_entry(root: StateRoot, value: dict, *, ops: FileOps = _OS) -> None:
    """Durably write (or idempotently rewrite) one spool entry; takes no lock."""
    if not isinstance(root, StateRoot):
        raise InvalidRequest("a hook spool belongs to an admitted state root")
    _spool_entry(value)
    directory = root.path / SPOOL
    try:
        os.mkdir(directory, 0o700)
    except FileExistsError:
        pass
    except OSError as error:
        raise StorageFailure(f"cannot create {directory}: {error}") from None
    # The token keeps concurrent writers of the same entry off each other's temporary.
    write_durable(directory, _entry_name(value["id"]), canonical_json(value), replace=True,
                  token=f"spool{os.getpid()}", ops=ops)


def load_spool(root: StateRoot, *, ops: FileOps = _OS) -> list[dict]:
    """Every complete spool entry, ordered by ID; temporary files are ignored."""
    directory = root.path / SPOOL
    if not os.path.lexists(directory):
        return []
    if directory.is_symlink() or not directory.is_dir():
        raise InvalidRequest(f"{directory} is not a spool directory")
    entries = []
    for name in sorted(os.listdir(directory)):
        if name.startswith(".") or not name.endswith(".json"):
            continue
        entries.append(_spool_entry(parse_canonical(read_regular(directory / name, ops=ops))))
    return entries


def remove_spool_entry(root: StateRoot, entry_id: str) -> bool:
    """Remove one entry; False if it was already gone (a converged duplicate)."""
    path = root.path / SPOOL / _entry_name(entry_id)
    try:
        os.unlink(path)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise StorageFailure(f"cannot remove {path}: {error}") from None
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return True
