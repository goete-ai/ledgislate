# State roots and filesystem primitives

Task 02.02 implements `storage.files`: admission of a local state root and the
read, write, sync and lock primitives that publication (02.03) and recovery
(02.04) build on. It defines no record layout and publishes no generation.

## State roots

`create_root(path)` makes a private `0700` directory and its empty `lock` file,
syncing both, and refuses any path that already exists. `admit_root(path)`
inspects an existing root without modifying it. A root must be an ordinary
directory (not a symbolic link or special file), owned by the current user and
not writable by group or others. Paths must be absolute; the parent is resolved
so a symbolic-link alias cannot hide where the root really is.

A root inside any supplied source root is refused by default. The explicit
override `allow_inside_source=True` additionally requires the root's relative
path in `candidate_excludes`, and the returned `StateRoot` carries a warning
that the state is excluded from candidate inputs and cannot qualify itself.

## Reads

`read_regular(path, limit=None)` inspects the name without following links,
rejects symbolic links, FIFOs, devices and directories before opening, opens
without blocking, and proves the opened descriptor is the inspected inode. A
file exchanged in between, or changed during the read, is a conflict. Reads
create nothing: no lock, cache or temporary file, including on a read-only root
or one whose lock is missing.

## Writes

`write_durable(directory, name, data, replace=False, token=...)` writes a
complete private temporary file, syncs it, publishes it and syncs the directory.
Without `replace`, publication is an exclusive hard link, so an existing name is
a conflict and is left untouched. With `replace`, the name is atomically
replaced. Readers see the whole old content, the whole new content or no file.
Short writes are continued; a write that makes no progress is a failure.

Any failed open, write, sync, link, rename or directory sync raises
`StorageFailure` (`storage_failure`) and removes the temporary file; no failed
operation returns normally. If the final directory sync fails after the name was
published, the error is still raised: the caller must not treat the write as
durable. Named checkpoints (`before:file-sync`, `after:file-sync`,
`before:publish`, `after:publish`, `before:directory-sync`,
`after:directory-sync`) and the replaceable `FileOps` call table exist for
failure injection. Descriptors are closed on every path.

## Writer lock

`acquire_writer_lock(root)` takes an exclusive, non-waiting `flock` on the
existing lock file. A FIFO, device or symbolic link in its place is
rejected without blocking. After locking, the name must still refer to the
locked inode, otherwise the stale lock is refused. Releasing closes the
descriptor; the lock file is never unlinked, so its identity stays stable.

**A missing lock (32.01).** A missing lock is reported, never created.
Whether the root was initialized is decided by its other files, not by the
lock: `root.json`, `ledgislate.toml` or `format.json` (`files.INITIALIZED`).

- **Initialized root.** Every writer raises `NeedsRecovery`, a
  `StorageFailure` with code `needs_recovery`, `state` `missing_lock` and
  `repair` `ledgislate recover --state-root PATH`. This covers the writer
  lock, `collection_guard` and `writer_active`. Nothing is changed: no
  capture is stored and no lock or guard is created.
- **No such file.** A path with none of those files, such as a fresh
  `create_root` directory, still raises `InvalidRequest` (not initialized).

Nothing in Ledgislate removes either lock file, and backups do not copy them.
On 2026-10-27 a consumer's root lost both after 1,003 publications, and the
deleter was not found. `tests/test_missing_lock.py` holds every entry point
to this.

**Recreation and re-checks (32.02).** Only `recover` recreates a lost lock
(`files.recreate_locks`, through `recovery.recreate_lost_locks`).
`WriterLock.check()` compares the lock name's `(st_dev, st_ino)` with the
held inode, and `write_durable` calls it, at its `before:lock-check`
checkpoint, for every write the calling thread makes under its lock. A
mismatch, including a lock that is gone, is a `conflict`.
`tests/test_lock_recreation.py` covers the saves, the one `lstat` per write,
the record and a two-process race. In the race a writer pauses on the old
inode, the lock is recovered, a second writer publishes, and the stale writer
is refused. On the previous code the stale writer then rewound `root.json` to
its own generation, losing the second writer's publication.

## Guarantees and limits

`guarantees()` names the primitives in use: `F_FULLFSYNC` where the platform
offers it (macOS `fsync` alone does not flush the drive cache), otherwise
`fsync`; directory `fsync`; exclusive hard-link publication. It also names what
is not verified: network and FUSE filesystems, storage that acknowledges writes
it has not persisted, and noncooperating processes. These are cooperative local
primitives, not protection from a hostile user. `flock` and descriptor checks
need POSIX; other platforms remain release-matrix work (20.01).
See [storage and recovery](storage-and-recovery.md).
