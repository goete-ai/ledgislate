"""Ownership of installed Git hook components, kept in the state root (14.01).

`hooks.json` lives beside the ledger, never in a repository. It records, per
effective hooks directory, each hook file Ledgislate wrote and the SHA-256 of
the exact bytes it wrote, so uninstall can remove only unchanged owned files.
The file is replaced atomically under the writer lock and only if it still has
the content the caller read.
"""

from ledgislate.domain.errors import Conflict, InvalidRequest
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
                       ops: FileOps = _OS) -> ObjectID:
    """Replace ownership records if they are unchanged since `expected` was read."""
    _check(value)
    with acquire_writer_lock(root, ops=ops):
        sweep_temporaries(root, ops)
        if load_hook_manifest(root, ops=ops)[1] != expected:
            raise Conflict("hook ownership records changed since they were read")
        data = canonical_json(value)
        write_durable(root.path, NAME, data, replace=True, token="hooks", ops=ops)
        return digest_bytes(data)
