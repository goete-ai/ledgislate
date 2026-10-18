"""Persist repository and worktree registrations in the state root.

Registrations live in `registrations.json` beside the ledger, never inside a
Git repository. The file is replaced atomically under the writer lock and only
if it still has the content the caller read.
"""

from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import (ObjectID, canonical_json, digest_bytes,
                                        parse_canonical, parse_id)
from ledgislate.domain.repositories import Registrations, Repository, Worktree

from .files import FileOps, StateRoot, _OS, acquire_writer_lock, read_regular, write_durable
from .format import admit_version
from .publication import _exists, sweep_temporaries

NAME = "registrations.json"
_EMPTY = digest_bytes(b"")


def _encode(value: Registrations) -> bytes:
    return canonical_json({
        "schema": 1,
        "repositories": [[str(r.id), r.common_dir, list(r.identity), r.object_format]
                         for r in value.repositories],
        "worktrees": [[str(w.id), str(w.repository), w.git_dir, list(w.identity), w.path]
                      for w in value.worktrees]})


def load_registrations(root: StateRoot, *, ops: FileOps = _OS) -> tuple[Registrations, ObjectID]:
    """Read registrations and the digest to present when saving; creates nothing."""
    if not isinstance(root, StateRoot):
        raise InvalidRequest("registrations belong to an admitted state root")
    admit_version(root, ops=ops)
    path = root.path / NAME
    if not _exists(path, ops):
        return Registrations(), _EMPTY
    data = read_regular(path, ops=ops)
    value = parse_canonical(data)
    if (type(value) is not dict or value.keys() != {"schema", "repositories", "worktrees"}
            or value["schema"] != 1):
        raise InvalidRequest("registrations.json is malformed or of an unknown schema")
    try:
        registrations = Registrations(
            tuple(Repository(parse_id(i, "repository"), path_, tuple(identity), fmt)
                  for i, path_, identity, fmt in value["repositories"]),
            tuple(Worktree(parse_id(i, "worktree"), parse_id(r, "repository"), git_dir,
                           tuple(identity), path_)
                  for i, r, git_dir, identity, path_ in value["worktrees"]))
    except (TypeError, ValueError) as error:
        raise InvalidRequest(f"registrations.json is malformed: {error}") from None
    return registrations, digest_bytes(data)


def save_registrations(root: StateRoot, value: Registrations, expected: ObjectID, *,
                       ops: FileOps = _OS, wait: float = 0.0) -> ObjectID:
    """Replace registrations if they are unchanged since `expected` was read."""
    if not isinstance(value, Registrations) or not isinstance(expected, ObjectID):
        raise InvalidRequest("saving needs Registrations and the digest that was read")
    value.__post_init__()
    with acquire_writer_lock(root, ops=ops, wait=wait):
        sweep_temporaries(root, ops)
        if load_registrations(root, ops=ops)[1] != expected:
            raise Conflict("registrations changed since they were read")
        data = _encode(value)
        write_durable(root.path, NAME, data, replace=True, token="registrations", ops=ops)
        return digest_bytes(data)
