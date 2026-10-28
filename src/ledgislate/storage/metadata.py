"""Case and generation metadata on disk, counted beside the evidence budget (31.06).

Retention reclaims evidence payloads only; the metadata that records cases and
generations is never reclaimed, and the `max_bytes` budget does not count it.
`usage` counts it so its growth is visible: file counts and bytes by kind,
from directory listings and file sizes alone. No file is opened, except
`root.json` and the head generation's manifest, which say which projections
are current.

- `transactions`: one per publication (`transactions/`);
- `manifests`: one per generation (`generations/`);
- `current_projections`: the projections the head generation names, schema-1
  projections or schema-2 current records;
- `superseded_projections`: every other projection file, kept because an
  earlier generation names it;
- `history`: schema-2 history files (batches, log, row-map, position and
  shared nodes, `history/`);
- `policies`: retained policy revisions (`policy/`).

Temporary files of interrupted writes (`.tmp…`) are not counted.
"""

import os
from pathlib import Path

from ledgislate.domain.identity import parse_digest

from .files import FileOps, StateRoot, _OS
from .publication import _manifest, read_root

KINDS = ("transactions", "manifests", "current_projections", "superseded_projections",
         "history", "policies")


def usage(root: StateRoot, *, ops: FileOps = _OS) -> dict:
    """`{"files", "bytes", "kinds": {kind: {"files", "bytes"}}}` for the root's metadata."""
    head = read_root(root, ops=ops)
    current = set()
    if head is not None:
        current = {f"{parse_digest(text).hex}.json"
                   for text in _manifest(root, head, ops)["projections"].values()}
    kinds = {kind: {"files": 0, "bytes": 0} for kind in KINDS}
    for folder, kind in (("transactions", "transactions"), ("generations", "manifests"),
                         ("policy", "policies")):
        for _, size in _files(root.path / folder):
            _add(kinds[kind], size)
    for name, size in _files(root.path / "projections"):
        _add(kinds["current_projections" if name in current else "superseded_projections"],
             size)
    history = root.path / "history"
    for shard in sorted(os.listdir(history)) if history.is_dir() else ():
        for _, size in _files(history / shard):
            _add(kinds["history"], size)
    return {"files": sum(k["files"] for k in kinds.values()),
            "bytes": sum(k["bytes"] for k in kinds.values()), "kinds": kinds}


def _files(folder: Path):
    """`(name, size)` of each regular file directly in `folder`, never following links."""
    try:
        entries = list(os.scandir(folder))
    except FileNotFoundError:
        return
    for entry in sorted(entries, key=lambda e: e.name):
        if entry.name.startswith(".") or not entry.is_file(follow_symlinks=False):
            continue
        yield entry.name, entry.stat(follow_symlinks=False).st_size


def _add(kind: dict, size: int) -> None:
    kind["files"] += 1
    kind["bytes"] += size


__all__ = ["KINDS", "usage"]
