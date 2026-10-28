"""Admitted state roots and the filesystem primitives publication is built from.

Every function here either completes and says so or raises; none reports
success after a failed write, sync or rename. Reads never create a lock, a
cache or any other file. The writer lock is an existing, stable regular file
that is locked in place and never unlinked. These primitives promise coherent
behaviour to cooperating local processes, not safety against a hostile user.
"""

from collections.abc import Callable
from dataclasses import dataclass
import errno
import fcntl
import os
import secrets
from pathlib import Path
import stat
import sys
import threading

from ledgislate.domain.errors import (Conflict, InvalidRequest, LedgislateError, NeedsRecovery,
                                      StorageFailure)

LOCK_NAME = "lock"
_TEMP_PREFIX = ".tmp-"
Checkpoint = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class Guarantees:
    """What this platform's primitives are relied on to provide."""

    platform: str
    file_sync: str
    directory_sync: str
    exclusive_publish: str
    unverified: tuple[str, ...]


def guarantees() -> Guarantees:
    """Describe the primitives in use; this is a statement, not a probe."""
    full = hasattr(fcntl, "F_FULLFSYNC")
    return Guarantees(
        sys.platform,
        "F_FULLFSYNC" if full else "fsync",
        "fsync on the containing directory",
        "hard link to a new name fails if the name exists",
        ("network and FUSE filesystems", "storage that acknowledges writes it has not persisted",
         "noncooperating processes changing the state root"))


class FileOps:
    """The operating-system calls used below, replaceable for failure injection."""

    open = staticmethod(os.open)
    close = staticmethod(os.close)
    write = staticmethod(os.write)
    read = staticmethod(os.read)
    pread = staticmethod(os.pread)
    replace = staticmethod(os.replace)
    link = staticmethod(os.link)
    unlink = staticmethod(os.unlink)
    mkdir = staticmethod(os.mkdir)
    lstat = staticmethod(os.lstat)
    fstat = staticmethod(os.fstat)
    flock = staticmethod(fcntl.flock)

    @staticmethod
    def sync_file(descriptor: int) -> None:
        # macOS fsync leaves data in the drive cache; F_FULLFSYNC flushes it.
        if hasattr(fcntl, "F_FULLFSYNC"):
            try:
                fcntl.fcntl(descriptor, fcntl.F_FULLFSYNC)
                return
            except OSError as error:
                if error.errno not in (errno.ENOTSUP, errno.EINVAL, errno.ENOTTY):
                    raise
        os.fsync(descriptor)

    @staticmethod
    def sync_directory(descriptor: int) -> None:
        os.fsync(descriptor)


_OS = FileOps()


def _failure(action: str, path: object, error: OSError) -> StorageFailure:
    return StorageFailure(f"cannot {action} {path}: {error.strerror or error}")


def _close(ops: FileOps, descriptor: int) -> None:
    try:
        ops.close(descriptor)
    except OSError:
        pass  # The descriptor is released either way; the caller reports its own error.


def _directory(path: Path, ops: FileOps, action: str) -> int:
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        return ops.open(path, flags)
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.ENOTDIR):
            raise InvalidRequest(f"{path} is not an ordinary directory") from None
        raise _failure(action, path, error) from None


def sync_directory(path: Path, *, ops: FileOps = _OS) -> None:
    """Persist a directory's entries; a failed sync is a failure."""
    descriptor = _directory(Path(path), ops, "open directory")
    try:
        ops.sync_directory(descriptor)
    except OSError as error:
        raise _failure("sync directory", path, error) from None
    finally:
        _close(ops, descriptor)


@dataclass(frozen=True, slots=True)
class StateRoot:
    """An admitted state directory and the conditions it was admitted under."""

    path: Path
    device: int
    inode: int
    inside_source: Path | None = None
    warnings: tuple[str, ...] = ()


def _resolved(path: object, label: str) -> Path:
    if not isinstance(path, (str, Path)) or not str(path):
        raise InvalidRequest(f"{label} must be a filesystem path")
    path = Path(path)
    if not path.is_absolute():
        raise InvalidRequest(f"{label} must be an absolute path")
    try:
        # Resolve the parent only: the final component itself must not be a link.
        return path.parent.resolve(strict=True) / path.name
    except OSError as error:
        raise _failure("resolve", path.parent, error) from None


def _placement(path: Path, source_roots: tuple, allow_inside_source: bool,
               candidate_excludes: tuple) -> tuple[Path | None, tuple[str, ...]]:
    for source in source_roots:
        try:
            source = Path(source).resolve(strict=True)
        except OSError as error:
            raise _failure("resolve source root", source, error) from None
        if path != source and source not in path.parents:
            continue
        if not allow_inside_source:
            raise InvalidRequest(
                f"state root {path} is inside source root {source}; choose a location outside "
                "the candidate tree or pass an explicit override")
        relative = path.relative_to(source).as_posix()
        if relative == "." or relative not in candidate_excludes:
            raise InvalidRequest(
                f"an inside-source state root must be excluded from candidates: {relative}")
        return source, (
            f"state root {relative} is inside source root {source}; it is excluded from "
            "candidate inputs and its records cannot qualify themselves",)
    return None, ()


def _admit(path: Path, info: os.stat_result) -> None:
    if not stat.S_ISDIR(info.st_mode):
        raise InvalidRequest(f"state root {path} is not an ordinary directory")
    if info.st_uid != os.geteuid():
        raise InvalidRequest(f"state root {path} is not owned by the current user")
    if stat.S_IMODE(info.st_mode) & 0o022:
        raise InvalidRequest(f"state root {path} is writable by other users")


def admit_root(path: object, *, source_roots: tuple = (), allow_inside_source: bool = False,
               candidate_excludes: tuple[str, ...] = (), ops: FileOps = _OS) -> StateRoot:
    """Admit an existing user-owned state directory without modifying anything."""
    path = _resolved(path, "state root")
    inside, warnings = _placement(path, source_roots, allow_inside_source, candidate_excludes)
    try:
        info = ops.lstat(path)
    except OSError as error:
        raise _failure("inspect state root", path, error) from None
    _admit(path, info)
    return StateRoot(path, info.st_dev, info.st_ino, inside, warnings)


def create_root(path: object, *, source_roots: tuple = (), allow_inside_source: bool = False,
                candidate_excludes: tuple[str, ...] = (), ops: FileOps = _OS) -> StateRoot:
    """Create a private state directory and its stable lock file, durably.

    This is the only operation that creates a lock. An existing directory is
    never adopted here; initialization of an existing path is a conflict.
    """
    path = _resolved(path, "state root")
    _placement(path, source_roots, allow_inside_source, candidate_excludes)
    try:
        ops.mkdir(path, 0o700)
    except FileExistsError:
        raise Conflict(f"state root {path} already exists") from None
    except OSError as error:
        raise _failure("create state root", path, error) from None
    sync_directory(path.parent, ops=ops)
    try:
        descriptor = ops.open(path / LOCK_NAME,
                              os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                              0o600)
    except OSError as error:
        raise _failure("create lock", path / LOCK_NAME, error) from None
    try:
        ops.sync_file(descriptor)
    except OSError as error:
        raise _failure("sync lock", path / LOCK_NAME, error) from None
    finally:
        _close(ops, descriptor)
    sync_directory(path, ops=ops)
    return admit_root(path, source_roots=source_roots, allow_inside_source=allow_inside_source,
                      candidate_excludes=candidate_excludes, ops=ops)


def _regular(path: Path, info: os.stat_result) -> None:
    if stat.S_ISLNK(info.st_mode):
        raise InvalidRequest(f"{path} is a symbolic link, not a regular state file")
    if not stat.S_ISREG(info.st_mode):
        raise InvalidRequest(f"{path} is a special file, not a regular state file")


def _open_same(path: Path, flags: int, ops: FileOps, action: str) -> tuple[int, os.stat_result]:
    """Open a regular file and prove the descriptor is the inspected inode.

    The name is inspected without following links before any open, so a FIFO or
    device is rejected instead of blocking, and a file exchanged between the
    inspection and the open is detected by comparing identities.
    """
    try:
        before = ops.lstat(path)
    except OSError as error:
        raise _failure(action, path, error) from None
    _regular(path, before)
    try:
        descriptor = ops.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise InvalidRequest(f"{path} is a symbolic link, not a regular state file") from None
        raise _failure(action, path, error) from None
    try:
        opened = ops.fstat(descriptor)
        _regular(path, opened)
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise Conflict(f"{path} was exchanged while it was being opened")
    except BaseException:
        _close(ops, descriptor)
        raise
    return descriptor, opened


def read_regular(path: object, *, limit: int | None = None, ops: FileOps = _OS) -> bytes:
    """Read one stable regular file completely, creating nothing."""
    path = Path(path)
    descriptor, opened = _open_same(path, os.O_RDONLY, ops, "read")
    try:
        if limit is not None and opened.st_size > limit:
            raise InvalidRequest(f"{path} exceeds the {limit}-byte limit")
        chunks = []
        while True:
            try:
                chunk = ops.read(descriptor, 1 << 20)
            except OSError as error:
                raise _failure("read", path, error) from None
            if not chunk:
                break
            chunks.append(chunk)
        data = b"".join(chunks)
        after = ops.fstat(descriptor)
        if (len(data) != after.st_size or after.st_size != opened.st_size
                or after.st_mtime_ns != opened.st_mtime_ns):
            raise Conflict(f"{path} changed while it was being read")
        return data
    finally:
        _close(ops, descriptor)


CHUNK = 1 << 20


def stream_regular(path: object, *, offset: int = 0, length: int | None = None,
                   chunk: int = CHUNK, ops: FileOps = _OS):
    """Yield a stable regular file's bytes, or the range from `offset`, in chunks (27.04).

    Working memory is one chunk whatever the file's size. The file must keep
    its size and modification time while it is read; a range that runs past
    its end yields only the bytes that exist, so the caller checks lengths.
    """
    path = Path(path)
    descriptor, opened = _open_same(path, os.O_RDONLY, ops, "read")
    try:
        end = opened.st_size if length is None else min(opened.st_size, offset + length)
        position = offset
        while position < end:
            try:
                data = ops.pread(descriptor, min(chunk, end - position), position)
            except OSError as error:
                raise _failure("read", path, error) from None
            if not data:
                break
            position += len(data)
            yield data
        after = ops.fstat(descriptor)
        if after.st_size != opened.st_size or after.st_mtime_ns != opened.st_mtime_ns:
            raise Conflict(f"{path} changed while it was being read")
    finally:
        _close(ops, descriptor)


def _plain_name(name: object) -> str:
    if (not isinstance(name, str) or not name or name in (".", "..") or "/" in name
            or "\x00" in name or name.startswith(_TEMP_PREFIX)):
        raise InvalidRequest(f"invalid state file name: {name!r}")
    return name


def entries(folder: object) -> list[str]:
    """A directory's names without in-progress temporaries, sorted (19.04).

    A temporary belongs to a live writer or one that died. It is never a
    record, an intent or an object, whatever its name ends with.
    """
    return sorted(name for name in os.listdir(folder) if not name.startswith(_TEMP_PREFIX))


def _holds_exactly(path: Path, data: bytes, ops: FileOps) -> bool:
    """Whether the regular file at `path` contains exactly `data`."""
    try:
        return read_regular(path, ops=ops) == data
    except (LedgislateError, OSError):
        return False


def write_durable(directory: object, name: str, data: bytes, *, replace: bool = False,
                  token: str, ops: FileOps = _OS, checkpoint: Checkpoint | None = None,
                  staging: object = None) -> None:
    """Write a complete synced file, then publish it under its final name.

    With `replace=False` the name must not exist: publication is an exclusive
    hard link, so an existing file is a conflict and is left untouched, unless
    it already holds exactly these bytes. That is the same write, already
    published by an earlier attempt that died before reporting it (19.04). With
    `replace=True` the name is atomically replaced. Either way a reader sees the
    whole old content, the whole new content or no file. `token` names the
    caller's operation in the temporary name; a per-process suffix makes the
    temporary unique, so a temporary left by a process that died can never
    block a later attempt. On failure the temporary file is removed, the final
    name is not reported as written and an error is raised. `checkpoint` is
    called at named points for failure injection. `staging` (30.09) is another
    directory of the same state root to hold the temporary, so a writer's
    leftovers collect in one bounded place instead of beside its history.
    """
    directory, name = Path(directory), _plain_name(name)
    # Exact bytes, or (27.04) an iterable of byte chunks streamed with bounded memory.
    streamed = not isinstance(data, bytes)
    if streamed and isinstance(data, (str, bytearray, memoryview)):
        raise InvalidRequest("state files are written from exact bytes")
    if not isinstance(token, str) or not token.isalnum():
        raise InvalidRequest("temporary file token must be alphanumeric")
    hit = checkpoint or (lambda point: None)
    unique = f"{token}{os.getpid():x}{secrets.token_hex(4)}"
    temporary = Path(staging if staging is not None else directory) / (
        f"{_TEMP_PREFIX}{unique}-{name}")
    final = directory / name
    try:
        descriptor = ops.open(
            temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except FileExistsError:
        raise Conflict(f"temporary file already exists: {temporary}") from None
    except OSError as error:
        raise _failure("create", temporary, error) from None
    published = False
    try:
        try:
            for piece in (data if streamed else (data,)):
                if not isinstance(piece, bytes):
                    raise InvalidRequest("state files are written from exact bytes")
                view = memoryview(piece)
                while view:
                    written = ops.write(descriptor, view)
                    if written <= 0:
                        raise OSError(errno.EIO, "write made no progress")
                    view = view[written:]
            hit("before:file-sync")
            ops.sync_file(descriptor)
            hit("after:file-sync")
        except OSError as error:
            raise _failure("write", temporary, error) from None
        finally:
            _close(ops, descriptor)
        _check_held(directory, hit)  # Under the writer lock: still its inode? (32.02)
        hit("before:publish")
        try:
            if replace:
                ops.replace(temporary, final)
            else:
                ops.link(temporary, final)
        except FileExistsError:
            if streamed or not _holds_exactly(final, data, ops):
                raise Conflict(f"state file already exists: {final}") from None
        except OSError as error:
            raise _failure("publish", final, error) from None
        published = True
        hit("after:publish")
    finally:
        if not published or not replace:
            try:
                ops.unlink(temporary)
            except FileNotFoundError:
                pass
            except OSError as error:
                if published:
                    raise _failure("remove", temporary, error) from None
    hit("before:directory-sync")
    sync_directory(directory, ops=ops)
    hit("after:directory-sync")


@dataclass(slots=True)
class WriterLock:
    """A held exclusive lock on the root's stable lock file."""

    path: Path
    device: int
    inode: int
    _descriptor: int
    _ops: FileOps

    @property
    def held(self) -> bool:
        return self._descriptor >= 0

    def release(self) -> None:
        """Unlock by closing; the lock file itself is never removed."""
        if self._descriptor >= 0:
            descriptor, self._descriptor = self._descriptor, -1
            if hasattr(_HELD, "locks"):
                _HELD.locks = [other for other in _HELD.locks if other is not self]
            _close(self._ops, descriptor)

    def check(self) -> None:
        """Refuse to write on if the lock name no longer names the held inode (32.02).

        The lock file may have been removed and recreated by `recover` while
        this writer held the old inode; another writer may then hold the new
        one. One `lstat`; a mismatch is a typed conflict, and the caller writes
        nothing further, leaving any pending intent for `recover`.
        """
        try:
            current = self._ops.lstat(self.path)
            same = (current.st_dev, current.st_ino) == (self.device, self.inode)
        except FileNotFoundError:
            same = False
        except OSError as error:
            raise _failure("inspect lock", self.path, error) from None
        if not same:
            raise Conflict(f"the writer lock {self.path} was removed or replaced while held; "
                           "nothing more was written. Run 'ledgislate diagnose', then "
                           "'ledgislate recover' if it reports pending work")

    def __enter__(self) -> "WriterLock":
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


def writer_wait_seconds() -> float:
    """The explicit wait for the writer lock on ordinary writes (18.03).

    Ordinary publications and saves wait up to this long (default 30 seconds,
    `LEDGISLATE_WRITER_WAIT` to change it, 0 to fail at once) for another
    writer's short critical section, then fail with a typed conflict. Nothing
    holds the writer lock while running Git, scripts or editors, so a wait is
    bounded by storage work only.
    """
    import os as _os
    try:
        value = float(_os.environ.get("LEDGISLATE_WRITER_WAIT", "30"))
    except ValueError:
        raise InvalidRequest("LEDGISLATE_WRITER_WAIT is a number of seconds") from None
    if value < 0 or value != value:
        raise InvalidRequest("LEDGISLATE_WRITER_WAIT is a nonnegative number of seconds")
    return value


# A root is initialized when any of these exist, whatever happened to its lock
# (32.01): `root.json` once anything was published, and the configuration
# and format files where present.
INITIALIZED = ("root.json", "ledgislate.toml", "format.json")
MISSING_LOCK = "missing_lock"


def initialized(root: StateRoot, *, ops: FileOps = _OS) -> bool:
    """Whether the root was initialized, judged without its lock files."""
    for name in INITIALIZED:
        try:
            ops.lstat(root.path / name)
            return True
        except FileNotFoundError:
            continue
        except OSError as error:
            raise _failure("inspect state root", root.path / name, error) from None
    return False


def lock_missing(root: StateRoot, *, ops: FileOps = _OS) -> LedgislateError | None:
    """The typed error for a root without its writer lock, or None while it exists.

    An initialized root whose lock is gone needs recovery (32.01): a storage
    failure naming the state and the repair. A path that was never initialized
    stays an invalid request. Nothing is created either way.
    """
    path = root.path / LOCK_NAME
    try:
        ops.lstat(path)
        return None
    except FileNotFoundError:
        pass
    except OSError as error:
        raise _failure("inspect lock", path, error) from None
    if not initialized(root, ops=ops):
        return InvalidRequest(f"state root {root.path} has no lock; it is not initialized")
    import shlex
    repair = f"ledgislate recover --state-root {shlex.quote(str(root.path))}"
    return NeedsRecovery(
        f"state root {root.path} is initialized but its writer lock '{LOCK_NAME}' is missing; "
        f"nothing was changed. Writers refuse until it is recovered; run: {repair}",
        state=MISSING_LOCK, repair=repair)


def acquire_writer_lock(root: StateRoot, *, ops: FileOps = _OS,
                        wait: float = 0.0) -> WriterLock:
    """Take the exclusive writer lock, waiting up to `wait` seconds; never create it.

    With the default `wait` of 0 a held lock is an immediate typed conflict.
    A missing lock is reported, never created: `needs_recovery` on an
    initialized root, `invalid_request` on a path that was never initialized
    (32.01). The lock file must be a regular file that is still the same inode
    under its name after the lock is taken.
    """
    import time
    if not isinstance(root, StateRoot):
        raise InvalidRequest("locking requires an admitted state root")
    path = root.path / LOCK_NAME
    missing = lock_missing(root, ops=ops)
    if missing is not None:
        raise missing
    descriptor, opened = _open_same(path, os.O_RDWR, ops, "open lock")
    deadline = time.monotonic() + wait
    try:
        while True:
            try:
                ops.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    waited = f" (waited {wait:g}s)" if wait else ""
                    raise Conflict(f"another writer holds the lock on {root.path}{waited}; "
                                   "retry the same request") from None
                time.sleep(0.01)
            except OSError as error:
                raise _failure("lock", path, error) from None
        try:
            current = ops.lstat(path)
        except OSError as error:
            raise _failure("inspect lock", path, error) from None
        if (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
            raise Conflict(f"lock file {path} was replaced; refusing to lock a stale inode")
    except BaseException:
        _close(ops, descriptor)
        raise
    held = WriterLock(path, opened.st_dev, opened.st_ino, descriptor, ops)
    if not hasattr(_HELD, "locks"):
        _HELD.locks = []
    _HELD.locks.append(held)
    return held


# Writer locks this thread holds, so every durable write under one re-checks it.
_HELD = threading.local()


def _check_held(directory: Path, hit) -> None:
    """Re-check the writer lock this thread holds on the root `directory` is in (32.02).

    Its checkpoint, `before:lock-check`, fires only for a write under the lock.
    """
    for held in getattr(_HELD, "locks", ()):
        if directory == held.path.parent or held.path.parent in directory.parents:
            hit("before:lock-check")
            held.check()
            return


def recreate_locks(root: StateRoot, *, ops: FileOps = _OS) -> list[str]:
    """Recreate a missing writer lock and collection guard, as `create_root` makes them.

    Only explicit recovery calls this (32.02), and only on an initialized root
    (32.01): exclusive creation without following links, mode 0600, the file
    and then the directory synced. An existing file is never replaced.
    Returns the names created.
    """
    if not initialized(root, ops=ops):
        raise InvalidRequest(f"state root {root.path} is not initialized; nothing to recover")
    created = []
    for name in (LOCK_NAME, GUARD_NAME):
        path = root.path / name
        try:
            descriptor = ops.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                                  | os.O_CLOEXEC, 0o600)
        except FileExistsError:
            continue
        except OSError as error:
            raise _failure("create lock", path, error) from None
        try:
            ops.sync_file(descriptor)
        except OSError as error:
            raise _failure("sync lock", path, error) from None
        finally:
            _close(ops, descriptor)
        created.append(name)
    if created:
        sync_directory(root.path, ops=ops)
    return created


def writer_active(root: StateRoot, *, ops: FileOps = _OS) -> bool:
    """Whether another process holds the writer lock right now (G18.1).

    A nonblocking shared probe on a read-only descriptor, released at once: it
    writes nothing and never waits. Inspection uses it only to tell a live
    writer's pending intent from an interrupted publication; the answer can be
    stale as soon as it is returned. A missing lock on an initialized root is
    not "no writer": it raises `needs_recovery` (32.01), since a writer may
    still hold the removed inode, and callers report it.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("locking requires an admitted state root")
    path = root.path / LOCK_NAME
    try:
        descriptor = ops.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        missing = lock_missing(root, ops=ops)
        if isinstance(missing, NeedsRecovery):
            raise missing from None
        return False
    except OSError as error:
        raise _failure("open lock", path, error) from None
    try:
        ops.flock(descriptor, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError as error:
        raise _failure("probe lock", path, error) from None
    finally:
        _close(ops, descriptor)
    return False


GUARD_NAME = "collect.lock"


class collection_guard:
    """Coordinate object creation and pins with destructive maintenance (16.06).

    Captures and pins take the guard shared: they never wait for each other,
    only for maintenance. Maintenance takes it exclusive around revalidation
    and every destructive unlink, so an object cannot be deleted between a
    capture finding it already present (deduplication) and recording its use,
    and a pin either lands before revalidation (and is honoured) or after the
    deletion (and fails visibly). Waits up to `timeout` seconds.
    """

    def __init__(self, root: StateRoot, *, exclusive: bool = False, timeout: float = 600.0,
                 ops: FileOps = _OS):
        if not isinstance(root, StateRoot):
            raise InvalidRequest("the collection guard belongs to an admitted state root")
        self.root, self.exclusive, self.timeout, self.ops = root, exclusive, timeout, ops
        self.descriptor = None

    def __enter__(self):
        import time
        # The guard is created on first use (roots never had it at creation);
        # but not on a root whose writer lock is gone, which needs recovery
        # first (32.01), so nothing is changed there.
        missing = lock_missing(self.root, ops=self.ops)
        if missing is not None:
            raise missing
        try:
            self.descriptor = self.ops.open(self.root.path / GUARD_NAME,
                                            os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        except OSError as error:
            raise _failure("open collection guard", self.root.path / GUARD_NAME, error) from None
        mode = fcntl.LOCK_EX if self.exclusive else fcntl.LOCK_SH
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                self.ops.flock(self.descriptor, mode | fcntl.LOCK_NB)
                return self
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    self.ops.close(self.descriptor)
                    raise Conflict("maintenance or a capture holds the collection guard; "
                                   "try again") from None
                time.sleep(0.02)
            except OSError as error:
                self.ops.close(self.descriptor)
                raise _failure("lock collection guard", self.root.path / GUARD_NAME,
                               error) from None

    def __exit__(self, *exc):
        try:
            self.ops.flock(self.descriptor, fcntl.LOCK_UN)
        finally:
            self.ops.close(self.descriptor)
        return False
