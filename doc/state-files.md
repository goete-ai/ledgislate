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

### Temporary directories (32.08)

A root inside a directory the operating system cleans automatically is
reported, never refused. The directories are `/tmp`, `/private/tmp`,
`/var/tmp`, `/private/var/tmp`, the per-user `$TMPDIR` (`/var/folders/.../T`
on macOS) and `tempfile.gettempdir()`. Symbolic links are resolved first, so
`/tmp/x` and `/private/tmp/x` are the same place, and an alias elsewhere that
leads into one of them is reported too. A misconfigured `TMPDIR=/` is ignored.

These cleaners delete files by age, and a state root has files that are never
read again: the legacy lock files, old transactions and manifests, finished
cases and their evidence. On 2026-10-27 to 10-29 macOS `tmp_cleaner` deleted
all of them from a consumer's root in `/tmp` (32.01, 32.04, 32.07).

`init`, `status`, `verify` and `diagnose` add a `temporary_root` field to their
result: `null` for a root elsewhere, otherwise the resolved `path`, the
temporary `directory`, its `kind` (`system`, `per_user` or `platform`), the
`cleaning` that applies (macOS `tmp_cleaner` or `dirhelper` after three days;
systemd-tmpfiles or the distribution's defaults on Linux), a `suggested`
location `~/.local/state/ledgislate/<name>` and the `warning` text. In human
mode the warning is also written once to standard error. Outcomes, exit
statuses and the root's files are unchanged.

**Opt-out.** `LEDGISLATE_ALLOW_TEMPORARY_ROOT=1` accepts the location: the
field is still reported, with `allowed: true`, `opt_out:
"LEDGISLATE_ALLOW_TEMPORARY_ROOT=1"` and `warning: null`, and nothing is
written to standard error. Other values do not opt out.

**Decision.** The report is a field of `result`, outside the frozen schema-1
envelope (`schema`, `command`, `ok`, `outcome`, `result`, `error`,
`publication`), and `--json` keeps standard error empty. Existing tests and
tools that create roots in temporary directories therefore keep their exact
envelopes and pass unchanged, without the opt-out; the opt-out is for people
and tools that want the human-mode warning silenced while keeping the record.
See [operations](operations.md#state-root-location) and
`tests/test_temporary_roots.py`.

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

Since 32.03 the writer lock is an `flock` on the state root directory itself.
A directory cannot be unlinked while the root holds anything, and its inode
is stable, so no cleanup of "stale lock files" can take the lock away.
`acquire_writer_lock(root)` opens the root read-only, checks that it is still
the admitted inode, and takes an exclusive, non-waiting `flock` on it. It
then does the same with the legacy `lock` file, if that file exists. Releasing
closes both descriptors, and neither the directory nor a lock file is ever
removed.

The legacy file is still created by `create_root`, and locked whenever it
exists, because earlier versions lock only that file. A process of an earlier
version and one of this version therefore exclude each other. Earlier
versions refuse a root without the file. A FIFO, device or symbolic link in
its place is rejected without blocking. After locking, the name must still
refer to the locked inode, otherwise the stale lock is refused.

**Lost lock files (32.01, 32.03).** A root whose `lock` and `collect.lock`
were removed stays lockable through its directories. Every writer works,
and `verify` and `diagnose` report nothing about the files. A writer never
recreates the `lock` file. Whether a path is a state root at all is decided
by the `lock` file or by `root.json`, `ledgislate.toml` or `format.json`
(`files.INITIALIZED`). A path with none of them, such as a `create_root`
directory whose lock was removed, raises `InvalidRequest` (not initialized).
On 2026-10-27 a consumer's root lost both files after 1,003 publications.
Nothing in Ledgislate removes them, backups do not copy them, and the deleter
was not found. `tests/test_missing_lock.py` holds every entry point to this.

**Recreation and re-checks (32.02).** `recover` recreates the legacy files
for earlier versions when `lock` is missing (`files.recreate_locks`, through
`recovery.recreate_lost_locks`). It does so while holding the writer lock,
and records it. `WriterLock.check()` compares the legacy file's name with the
inode held, and `write_durable` calls it, at its `before:lock-check`
checkpoint, for every write the calling thread makes under its lock. A
different inode is a `conflict`, because it could let an earlier version's
writer in. A removed file is not a conflict, because the directory is still
held. Each check costs at most one `lstat`. `tests/test_lock_recreation.py`
covers the saves, the one `lstat` per write and the record.

**Live deletion (32.03).** `tests/test_directory_locks.py` covers deletion
during a live writer. It deletes every regular file at the root's top level
except `root.json` while a writer is paused mid-publication. The writer keeps
the lock: recovery and every other writer get `conflict` until it finishes,
and its publication lands. Deleting the lock files during a capture leaves
maintenance waiting for the capture. Before 32.03, removing the file freed
the lock. Writers then refused the root (32.01), and only the re-check of
32.02 kept a paused writer from publishing beside a recovered one.

## Guarantees and limits

`guarantees()` names the primitives in use: `F_FULLFSYNC` where the platform
offers it (macOS `fsync` alone does not flush the drive cache), otherwise
`fsync`; directory `fsync`; exclusive hard-link publication. It also names what
is not verified: network and FUSE filesystems, storage that acknowledges writes
it has not persisted, and noncooperating processes. These are cooperative local
primitives, not protection from a hostile user. `flock` and descriptor checks
need POSIX; other platforms remain release-matrix work (20.01).
See [storage and recovery](storage-and-recovery.md).
