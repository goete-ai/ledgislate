"""Capture working-tree and plain file-set candidates, labelled honestly.

A live directory cannot be snapshotted atomically here. Capture therefore
observes it twice and compares content, type, mode and inode change times; any
difference, unreadable entry or special file makes the inventory incomplete
with the reason, so dependent checks are `unknown` rather than `unchanged`.
Without a store the result is an `observation`. With a state root, every file's
bytes are also streamed into the object store as they are hashed, in bounded
chunks and once (the second pass only hashes), and the result
is an `immutable` cooperative snapshot: the retained bytes are exactly the bytes
the identities name. A change made and fully undone between the two passes
without changing an inode's change time cannot be detected; nothing claims it can.
"""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import stat
import sys

from ledgislate.adapters.git.discovery import discover, run_git
from ledgislate.domain.candidates import (CapturedCandidate, Inventory, InventoryEntry,
                                          Provenance)
from ledgislate.domain.errors import InvalidRequest, UnsupportedCapability
from ledgislate.domain.identity import TypedID
from ledgislate.storage.files import StateRoot
from ledgislate.storage.publication import stage_object

ADAPTER = "files.workspace"
VERSION = "1"
EXTERNAL = b":external"


@dataclass(frozen=True, slots=True)
class _Seen:
    entry: InventoryEntry | None
    change: tuple[int, ...]  # Inode, change time and modification time.
    problem: str | None = None


CHUNK = 1 << 20


def _read(path: bytes, before: os.stat_result, store: StateRoot | None) -> tuple[str, str | None]:
    """Hash one file in bounded chunks; with a store, stream it into the store too (30.10).

    The bytes are read once and never held whole: hashed as they are read,
    and, when retained, written into the object store as they are hashed.
    """
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    descriptor = os.open(path, flags)
    failed: list[OSError] = []

    def read(size: int) -> bytes:
        try:
            return os.read(descriptor, size)
        except OSError as error:  # Reported as this file's problem, as before.
            failed.append(error)
            return b""

    try:
        opened = os.fstat(descriptor)
        if (opened.st_ino, opened.st_dev) != (before.st_ino, before.st_dev):
            return "", "replaced while being read"
        if store is not None:
            from ledgislate.storage.evidence import _store
            from ledgislate.storage.files import _OS
            identity, size = _store(store, "cap_workspace", "file", read, limit=sys.maxsize,
                                    allow_empty=True, text=False, ops=_OS)
            digest = str(identity)
        else:
            hasher, size = hashlib.sha256(), 0
            while chunk := read(CHUNK):
                hasher.update(chunk)
                size += len(chunk)
            digest = "sha256:" + hasher.hexdigest()
        after = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    if failed:
        raise failed[0]
    if (after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (
            size, opened.st_mtime_ns, opened.st_ctime_ns):
        return "", "changed while being read"
    return digest, None


def _observe(base: bytes, relative: bytes, store: StateRoot | None) -> _Seen:
    path = os.path.join(base, relative)
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return _Seen(InventoryEntry(relative, "absent", "000000"), ())
    except OSError as error:
        return _Seen(None, (), f"cannot inspect: {error.strerror}")
    change = (info.st_ino, info.st_ctime_ns, info.st_mtime_ns)
    try:
        if stat.S_ISLNK(info.st_mode):
            target = os.readlink(path)
            if store is not None:
                stage_object(store, target, token="capture")
            return _Seen(InventoryEntry(relative, "symlink", "120000",
                                        "sha256:" + hashlib.sha256(target).hexdigest()), change)
        if not stat.S_ISREG(info.st_mode):
            return _Seen(None, change, "is a special file")
        identity, problem = _read(path, info, store)
    except OSError as error:
        return _Seen(None, change, f"cannot read: {error.strerror}")
    if problem:
        return _Seen(None, change, problem)
    mode = "100755" if info.st_mode & 0o111 else "100644"
    return _Seen(InventoryEntry(relative, "file", mode, identity), change)


def _walk(base: bytes, includes: tuple[bytes, ...]) -> list[bytes]:
    """Every non-directory path under the declared includes, without following links."""
    found = []
    for include in includes:
        path = os.path.join(base, include)
        if os.path.isdir(path) and not os.path.islink(path):
            for folder, names, files in os.walk(path):
                names.sort()
                for name in names[:]:
                    if os.path.islink(os.path.join(folder, name)):
                        files.append(name)  # A symlinked directory is a link, not a tree.
                        names.remove(name)
                found += [os.path.relpath(os.path.join(folder, name), base) for name in files]
        else:
            found.append(include)
    return sorted(set(found))


def _relative(value: object) -> bytes:
    raw = os.fsencode(value) if isinstance(value, (str, bytes, Path)) else None
    if raw is None or not raw or raw.startswith(b"/") or any(
            part in (b"", b".", b"..") for part in raw.split(b"/")) or raw.startswith(EXTERNAL):
        raise InvalidRequest(f"an input is a clean relative path: {value!r}")
    return raw.rstrip(b"/") if raw != b"/" else raw


@dataclass(frozen=True, slots=True)
class _Pass:
    seen: dict[bytes, _Seen]


def _pass(base: bytes, paths: list[bytes], externals: tuple[tuple[str, bytes], ...],
          store: StateRoot | None) -> _Pass:
    seen = {path: _observe(base, path, store) for path in paths}
    for name, location in externals:
        observed = _observe(b"/", location.lstrip(b"/"), store)
        key = EXTERNAL + b"/" + name.encode()
        entry = observed.entry
        if entry is not None:
            entry = InventoryEntry(key, entry.type, entry.mode, entry.identity)
        seen[key] = _Seen(entry, observed.change, observed.problem)
    return _Pass(seen)


def observe(base: object, includes: tuple, *, externals: tuple = (),
            store: StateRoot | None = None, excluded: tuple[bytes, ...] = ()
            ) -> tuple[Inventory, tuple[tuple[str, str], ...]]:
    """Observe declared inputs twice and return the inventory and its facts."""
    if not isinstance(base, (str, Path)) or not Path(base).is_absolute() or not Path(base).is_dir():
        raise InvalidRequest("a workspace base is an absolute directory")
    if not isinstance(includes, tuple) or not includes:
        raise InvalidRequest("declare the inputs to capture explicitly")
    if store is not None and not isinstance(store, StateRoot):
        raise InvalidRequest("a snapshot store is an admitted state root")
    if store is not None:
        # Admit the store and create its object directories before streaming.
        from ledgislate.storage.evidence import _staging
        from ledgislate.storage.files import _OS
        _staging(store, _OS)
    root = os.fsencode(os.path.realpath(base))
    declared = tuple(_relative(item) for item in includes)
    named = []
    for pair in externals:
        if (not isinstance(pair, tuple) or len(pair) != 2 or not isinstance(pair[0], str)
                or not pair[0].isidentifier() or not os.path.isabs(pair[1])):
            raise InvalidRequest("an external input is a (name, absolute path) pair")
        named.append((pair[0], os.fsencode(pair[1])))
    if len({name for name, _ in named}) != len(named):
        raise InvalidRequest("duplicate external input name")
    first = _pass(root, _walk(root, declared), tuple(named), store)
    # The second pass confirms the first; it stages nothing again (30.10). A
    # capture is complete only if both agree, and then every retained byte is
    # what the first pass staged under the identity both observed.
    second = _pass(root, _walk(root, declared), tuple(named), None)
    unknown = []
    for path in sorted(first.seen.keys() | second.seen.keys()):
        label = os.fsdecode(path)
        one, two = first.seen.get(path), second.seen.get(path)
        if one is None or two is None:
            unknown.append(f"{label}: appeared or disappeared during capture")
        elif one != two:
            unknown.append(f"{label}: changed during capture")
        elif one.problem:
            unknown.append(f"{label}: {one.problem}")
    entries = tuple(seen.entry for path, seen in second.seen.items()
                    if seen.entry is not None and not any(
                        reason.startswith(os.fsdecode(path) + ":") for reason in unknown))
    facts = (("base", os.fsdecode(root)),
             ("includes", ",".join(item.hex() for item in declared)),
             ("excluded_present", ",".join(item.hex() for item in sorted(excluded))),
             ("externals", ",".join(f"{name}={os.fsdecode(path)}" for name, path in named)))
    return Inventory(entries, not unknown, tuple(unknown)), facts


def capture_fileset(candidate_id: TypedID, base: object, includes: tuple, *,
                    externals: tuple = (), store: StateRoot | None = None) -> CapturedCandidate:
    """Capture explicitly declared files and directories as a `fileset` candidate."""
    inventory, facts = observe(base, includes, externals=externals, store=store)
    level = "immutable" if store is not None else "observation"
    return CapturedCandidate(candidate_id, "fileset", inventory,
                             Provenance(ADAPTER, VERSION, level, facts),
                             materialization="store" if store is not None else "none")


def capture_workspace(candidate_id: TypedID, path: object, *, untracked: bool = False,
                      ignored: bool = False, externals: tuple = (),
                      store: StateRoot | None = None) -> CapturedCandidate:
    """Capture a Git working tree as it is on disk, not as it is staged.

    Tracked paths are always inputs (a deleted tracked file is `absent`).
    Untracked and ignored files are inputs only when declared; when excluded,
    any that exist are named in the facts so a check cannot quietly rely on them.
    """
    context = discover(path)
    if context.bare:
        raise UnsupportedCapability("a bare repository has no working tree")
    top = Path(context.observed.worktree)

    def listed(*options: str) -> tuple[bytes, ...]:
        raw = run_git(("ls-files", "-z", "--full-name", *options), top).stdout
        return tuple(sorted({item for item in raw.split(b"\0") if item}))

    tracked = listed("--cached")
    others = listed("--others", "--exclude-standard")
    ignored_paths = listed("--others", "--ignored", "--exclude-standard")
    included = set(tracked) | (set(others) if untracked else set()) | (
        set(ignored_paths) if ignored else set())
    excluded = tuple(sorted((set(others) | set(ignored_paths)) - included))
    if not included:
        inventory, facts = Inventory((), True), ()
    else:
        inventory, facts = observe(top, tuple(sorted(included)), externals=externals,
                                   store=store, excluded=excluded)
    facts += (("untracked", str(untracked).lower()), ("ignored", str(ignored).lower()),
              ("head", context.head.commit or ""), ("worktree", str(top)))
    level = "immutable" if store is not None else "observation"
    return CapturedCandidate(candidate_id, "git.workspace", inventory,
                             Provenance(ADAPTER, VERSION, level, facts),
                             materialization="store" if store is not None else "none")


def verify_unchanged(candidate: CapturedCandidate, base: object) -> tuple[str, ...]:
    """Observe the candidate's inputs again; return every path that drifted.

    Use after a check ran against a live workspace. An empty result means no
    difference was observed, which is weaker than proof that none occurred.
    """
    if not isinstance(candidate, CapturedCandidate):
        raise InvalidRequest("verification needs a captured candidate")
    facts = dict(candidate.provenance.facts)
    includes = tuple(bytes.fromhex(item) for item in facts.get("includes", "").split(",") if item)
    externals = tuple(tuple(item.split("=", 1)) for item in
                      facts.get("externals", "").split(",") if item)
    if not includes:
        return ()
    again, _ = observe(base, includes, externals=externals)
    before = {entry.path: entry for entry in candidate.inventory.entries}
    after = {entry.path: entry for entry in again.entries}
    drift = {os.fsdecode(path) for path in before.keys() | after.keys()
             if before.get(path) != after.get(path)}
    drift |= {reason.split(":", 1)[0] for reason in again.unknown}
    return tuple(sorted(drift))
