"""Capture the staged commit candidate: the exact tree the index would commit.

The index is read with `git ls-files`; nothing is staged, refreshed, repaired or
fetched, and no object is written. The tree identity is computed here from the
index entries with the repository's own hash, the same bytes `git write-tree`
would produce, so the real index and object store are left untouched. A sparse
index is read without expansion. Entries
Git will not commit (intent-to-add) are excluded from the tree and named in the
capture facts. Unmerged entries and unsupported modes refuse capture; objects
absent from the local store make the inventory incomplete, never empty.
"""

import hashlib
from pathlib import Path

from ledgislate.domain.candidates import (CapturedCandidate, Inventory, InventoryEntry,
                                          Provenance)
from ledgislate.domain.errors import Conflict, InvalidRequest, UnsupportedCapability
from ledgislate.domain.identity import TypedID

from .discovery import GitContext, discover, run_git

ADAPTER = "git.staged"
VERSION = "1"
_TYPES = {"100644": "file", "100755": "file", "120000": "symlink", "160000": "gitlink"}
_SKIP_WORKTREE = 0x40000000
_INTENT_TO_ADD = 0x20000000
_HASH = {"sha1": hashlib.sha1, "sha256": hashlib.sha256}


def _index_entries(context: GitContext, cwd: Path, git: str) -> list[tuple]:
    """Parse `ls-files -z --stage --debug`: one NUL-ended header, then five lines."""
    index = None if context.index == _default_index(context) else context.index
    # --sparse keeps a sparse index unexpanded: expanding it inside Git would
    # refresh object timestamps. Sparse directories are expanded below instead.
    raw = run_git(("ls-files", "-z", "--stage", "--debug", "--full-name", "--sparse"), cwd,
                  index_file=index, git=git).stdout
    entries, position = [], 0
    while position < len(raw):
        end = raw.index(b"\0", position)
        header, path = raw[position:end].split(b"\t", 1)
        mode, oid, stage = header.decode("ascii").split(" ")
        position = end + 1
        flags = None
        for _ in range(5):
            stop = raw.index(b"\n", position)
            line = raw[position:stop].decode("ascii")
            position = stop + 1
            if "flags:" in line:
                flags = int(line.rsplit("flags:", 1)[1].strip(), 16)
        if flags is None:
            raise UnsupportedCapability("this Git's index listing has an unexpected format")
        if mode == "040000":
            # A sparse directory entry: its tree supplies the committed files,
            # all outside the checkout and therefore skip-worktree.
            if not path.endswith(b"/"):
                raise UnsupportedCapability("unexpected tree entry in the index")
            listed = run_git(("ls-tree", "-r", "-z", "--full-tree", oid), cwd,
                             index_file=index, git=git).stdout
            for row in filter(None, listed.split(b"\0")):
                meta, name = row.split(b"\t", 1)
                child_mode, _, child = meta.decode("ascii").split(" ")
                entries.append((path + name, child_mode, child, int(stage),
                                flags | _SKIP_WORKTREE))
            continue
        entries.append((path, mode, oid, int(stage), flags))
    return entries


def _default_index(context: GitContext) -> str:
    return str(Path(context.observed.git_dir) / "index")


def _tree(entries: list[tuple[bytes, str, bytes]], algorithm: str) -> str:
    """Hash a nested Git tree from (path, mode, raw object id) leaves."""
    hasher = _HASH[algorithm]

    def build(items: list[tuple[list[bytes], str, bytes]]) -> bytes:
        children: dict[bytes, list] = {}
        leaves: dict[bytes, tuple[str, bytes]] = {}
        for parts, mode, oid in items:
            if len(parts) == 1:
                leaves[parts[0]] = (mode, oid)
            else:
                children.setdefault(parts[0], []).append((parts[1:], mode, oid))
        rows = [(name, mode, oid) for name, (mode, oid) in leaves.items()]
        rows += [(name, "40000", build(sub)) for name, sub in children.items()]
        # Git orders tree entries as if each subtree name ended with "/".
        rows.sort(key=lambda row: row[0] + (b"/" if row[1] == "40000" else b""))
        body = b"".join(mode.encode() + b" " + name + b"\0" + oid for name, mode, oid in rows)
        return hasher(b"tree %d\0" % len(body) + body).digest()

    return build([(path.split(b"/"), mode, oid) for path, mode, oid in entries]).hex()


def _missing(cwd: Path, oids: list[str], index: str | None, git: str) -> set[str]:
    """Object IDs absent from the local store, checked without lazy fetching."""
    if not oids:
        return set()
    result = run_git(("cat-file", "--batch-check=%(objectname)"), cwd, index_file=index,
                     git=git, stdin=b"".join(oid.encode() + b"\n" for oid in oids))
    return {line.split(b" ", 1)[0].decode() for line in result.stdout.splitlines()
            if line.endswith(b" missing")}


def capture_staged(candidate_id: TypedID, path: object, *, index_file: object = None,
                   git: str = "git") -> CapturedCandidate:
    """Capture what `git commit` with no pathspec would commit from this index."""
    context = discover(path, index_file=index_file, git=git)
    if context.bare:
        raise UnsupportedCapability("a bare repository has no index to commit from")
    cwd = Path(context.observed.worktree)
    algorithm = context.observed.object_format
    index = None if context.index == _default_index(context) else context.index
    entries = _index_entries(context, cwd, git)
    unmerged = sorted({path for path, _, _, stage, _ in entries if stage != 0})
    if unmerged:
        raise Conflict("the index has unmerged entries; resolve them before capture: "
                       + ", ".join(p.decode("utf-8", "backslashreplace") for p in unmerged))
    committed, intent, skipped = [], [], 0
    for path, mode, oid, _, flags in entries:
        if mode not in _TYPES:
            raise UnsupportedCapability(f"unsupported index entry mode {mode} for "
                                        f"{path.decode('utf-8', 'backslashreplace')}")
        if flags & _INTENT_TO_ADD:
            intent.append(path)
            continue
        skipped += bool(flags & _SKIP_WORKTREE)
        committed.append((path, mode, oid))
    missing = _missing(cwd, sorted({oid for _, mode, oid in committed if mode != "160000"}),
                       index, git)
    unknown = tuple(sorted(f"object {algorithm}:{oid} is not in the local object store"
                           for oid in missing))
    inventory = Inventory(
        tuple(InventoryEntry(path, _TYPES[mode], mode, f"{algorithm}:{oid}")
              for path, mode, oid in committed), not unknown, unknown)
    tree = _tree([(path, mode, bytes.fromhex(oid)) for path, mode, oid in committed], algorithm)
    parents = [] if context.head.commit is None else [context.head.commit]
    merge = run_git(("rev-parse", "--quiet", "--verify", "MERGE_HEAD^{commit}"), cwd,
                    index_file=index, git=git, check=False)
    if merge.returncode == 0:
        parents.append(f"{algorithm}:{merge.stdout.decode().strip()}")
    facts = [("git_dir", context.observed.git_dir), ("index", context.index),
             ("worktree", context.observed.worktree),
             ("head", context.head.state), ("skip_worktree_entries", str(skipped)),
             ("intent_to_add", ",".join(p.hex() for p in intent))]
    if context.head.ref is not None:
        facts.append(("ref", context.head.ref))
    return CapturedCandidate(
        candidate_id, "git.commit", inventory,
        Provenance(ADAPTER, VERSION, "immutable", tuple(facts)),
        (("tree", f"{algorithm}:{tree}"), ("parents", " ".join(parents))), "git.index")


class StagedCommitAdapter:
    """Version 1 adapter for the `git.commit` kind; capture only."""

    contract = 1
    name = ADAPTER
    version = VERSION
    kinds = ("git.commit",)
    capabilities = ("capture",)

    def capture(self, candidate_id: TypedID, kind: str, request: tuple) -> CapturedCandidate:
        if kind != "git.commit":
            raise UnsupportedCapability(f"{ADAPTER} captures only git.commit, not {kind}")
        options = dict(request)
        if set(options) - {"path", "index"} or "path" not in options:
            raise InvalidRequest("a staged capture request names path and optionally index")
        return capture_staged(candidate_id, options["path"], index_file=options.get("index"))
