"""State-root admission and durability primitives against a real filesystem.

Permission denials, FIFOs, devices, symbolic links and locks are real. Disk
failures are injected at the operating-system call seam because a real full or
failing disk is not available to a test; each injected error is a real OSError
raised from the exact call the production code makes.
"""

import errno
import fcntl
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.errors import Conflict, InvalidRequest, StorageFailure
from ledgislate.storage.files import (FileOps, LOCK_NAME, StateRoot, acquire_writer_lock,
                                      admit_root, create_root, guarantees, read_regular,
                                      sync_directory, write_durable)


def open_descriptors():
    return sorted(os.listdir("/dev/fd"))


def listing(root):
    """Every entry under root with its type, size and modification time."""
    rows = []
    for folder, names, files in os.walk(root):
        for name in sorted(names + files):
            info = os.lstat(os.path.join(folder, name))
            rows.append((os.path.relpath(os.path.join(folder, name), root),
                         stat.S_IFMT(info.st_mode), info.st_size, info.st_mtime_ns))
    return sorted(rows)


class Failing(FileOps):
    """Raise one real OSError from the named call, counting opens and closes."""

    def __init__(self, call=None, code=errno.ENOSPC, after=0):
        self.call, self.code, self.after = call, code, after
        self.opened, self.closed, self.calls = [], [], []

    def _maybe(self, name):
        self.calls.append(name)
        if name == self.call:
            if self.after:
                self.after -= 1
                return
            raise OSError(self.code, os.strerror(self.code))

    def open(self, path, flags, mode=0o777):
        self._maybe("open")
        descriptor = os.open(path, flags, mode)
        self.opened.append(descriptor)
        return descriptor

    def close(self, descriptor):
        self.closed.append(descriptor)
        os.close(descriptor)

    def write(self, descriptor, data):
        self._maybe("write")
        return os.write(descriptor, data)

    def read(self, descriptor, size):
        self._maybe("read")
        return os.read(descriptor, size)

    def sync_file(self, descriptor):
        self._maybe("sync_file")
        os.fsync(descriptor)

    def sync_directory(self, descriptor):
        self._maybe("sync_directory")
        os.fsync(descriptor)

    def replace(self, source, target):
        self._maybe("replace")
        os.replace(source, target)

    def link(self, source, target):
        self._maybe("link")
        os.link(source, target)

    def unlink(self, path):
        self._maybe("unlink")
        os.unlink(path)

    def mkdir(self, path, mode=0o777):
        self._maybe("mkdir")
        os.mkdir(path, mode)

    def flock(self, descriptor, operation):
        self._maybe("flock")
        fcntl.flock(descriptor, operation)


class Workspace(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-storage-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.before = open_descriptors()
        self.addCleanup(lambda: self.assertEqual(open_descriptors(), self.before))
        # A namespaced UID 0 without DAC capabilities obeys ordinary permission
        # bits. Calibrate the capability we need instead of guessing from a UID.
        # A process that can bypass the denial must still fail this prerequisite.
        probe = self.base / "permission-probe"
        probe.write_bytes(b"unreadable")
        probe.chmod(0)
        try:
            with self.assertRaises(PermissionError,
                                   msg="permission probes require real DAC denial") as denied:
                with probe.open("rb"):
                    pass
            self.assertEqual(denied.exception.errno, errno.EACCES)
        finally:
            probe.chmod(0o600)
            probe.unlink()

    def root(self, name="state"):
        return create_root(self.base / name)


class RootAdmission(Workspace):
    def test_created_root_is_private_durable_and_has_a_stable_lock(self):
        root = self.root()
        info = os.lstat(root.path)
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o700)
        self.assertEqual((root.device, root.inode), (info.st_dev, info.st_ino))
        lock = os.lstat(root.path / LOCK_NAME)
        self.assertTrue(stat.S_ISREG(lock.st_mode))
        self.assertEqual((stat.S_IMODE(lock.st_mode), lock.st_size), (0o600, 0))
        self.assertEqual((root.inside_source, root.warnings), (None, ()))
        self.assertEqual(admit_root(root.path), root)

    def test_creation_never_adopts_an_existing_path(self):
        root = self.root()
        (root.path / "kept").write_bytes(b"kept")
        with self.assertRaisesRegex(Conflict, "already exists"):
            create_root(root.path)
        self.assertEqual((root.path / "kept").read_bytes(), b"kept")
        (self.base / "file").write_bytes(b"")
        with self.assertRaises(Conflict):
            create_root(self.base / "file")

    def test_source_tree_roots_are_refused_by_default(self):
        source = self.base / "repository"
        source.mkdir()
        for target in (source / "state", source / "nested" / "state", source):
            target.parent.mkdir(parents=True, exist_ok=True)
            with self.subTest(target=target.name):
                with self.assertRaisesRegex(InvalidRequest, "inside source root"):
                    create_root(target, source_roots=(source,))
        self.assertFalse((source / "state").exists())
        (source / "existing").mkdir(mode=0o700)
        with self.assertRaisesRegex(InvalidRequest, "inside source root"):
            admit_root(source / "existing", source_roots=(source,))
        outside = create_root(self.base / "outside", source_roots=(source,))
        self.assertEqual(outside.warnings, ())
        self.assertEqual(create_root(self.base / "repository-sibling",
                                     source_roots=(source,)).inside_source, None)

    def test_inside_source_override_needs_exclusion_and_warns_visibly(self):
        source = self.base / "repository"
        source.mkdir()
        with self.assertRaisesRegex(InvalidRequest, "must be excluded from candidates: .state"):
            create_root(source / ".state", source_roots=(source,), allow_inside_source=True)
        with self.assertRaisesRegex(InvalidRequest, "must be excluded"):
            create_root(source / ".state", source_roots=(source,), allow_inside_source=True,
                        candidate_excludes=("other",))
        with self.assertRaisesRegex(InvalidRequest, "must be excluded"):
            create_root(source, source_roots=(source,), allow_inside_source=True,
                        candidate_excludes=(".",))
        self.assertFalse((source / ".state").exists())
        root = create_root(source / ".state", source_roots=(source,), allow_inside_source=True,
                           candidate_excludes=(".state",))
        self.assertEqual(root.inside_source, source)
        self.assertEqual(len(root.warnings), 1)
        self.assertIn("excluded from candidate inputs", root.warnings[0])
        self.assertIn(".state", root.warnings[0])

    def test_symlinked_source_or_state_paths_are_resolved_before_comparison(self):
        source = self.base / "repository"
        source.mkdir()
        (self.base / "alias").symlink_to(source)
        with self.assertRaisesRegex(InvalidRequest, "inside source root"):
            create_root(self.base / "alias" / "state", source_roots=(source,))
        with self.assertRaisesRegex(InvalidRequest, "inside source root"):
            create_root(source / "state", source_roots=(self.base / "alias",))

    def test_unsupported_roots_reject(self):
        (self.base / "file").write_bytes(b"")
        (self.base / "real").mkdir(mode=0o700)
        (self.base / "link").symlink_to(self.base / "real")
        os.mkfifo(self.base / "fifo")
        (self.base / "shared").mkdir()
        os.chmod(self.base / "shared", 0o777)
        for name, message in (("file", "not an ordinary directory"),
                              ("link", "not an ordinary directory"),
                              ("fifo", "not an ordinary directory"),
                              ("shared", "writable by other users")):
            with self.subTest(name=name):
                with self.assertRaisesRegex(InvalidRequest, message):
                    admit_root(self.base / name)
        with self.assertRaisesRegex(StorageFailure, "inspect state root"):
            admit_root(self.base / "missing")
        with self.assertRaisesRegex(InvalidRequest, "absolute path"):
            admit_root("relative/state")
        with self.assertRaises(InvalidRequest):
            admit_root(None)
        # /usr is normally foreign-owned for an unprivileged user. Restricted
        # UID-0 environments may name another real, read-only ownership fixture.
        foreign = Path(os.environ.get("LEDGISLATE_TEST_FOREIGN_ROOT", "/usr"))
        self.assertTrue(foreign.is_absolute(), "foreign-root fixture must be absolute")
        info = foreign.lstat()
        self.assertTrue(stat.S_ISDIR(info.st_mode), "foreign-root fixture must be a directory")
        self.assertNotEqual(info.st_uid, os.geteuid(),
                            "set LEDGISLATE_TEST_FOREIGN_ROOT to a genuinely foreign-owned directory")
        with self.assertRaisesRegex(InvalidRequest, "not owned by the current user"):
            admit_root(foreign)

    def test_real_permission_denial_cannot_report_a_created_root(self):
        parent = self.base / "sealed"
        parent.mkdir()
        os.chmod(parent, 0o500)
        self.addCleanup(os.chmod, parent, 0o700)
        with self.assertRaisesRegex(StorageFailure, "create state root"):
            create_root(parent / "state")
        self.assertEqual(os.listdir(parent), [])

    def test_injected_creation_failures_raise(self):
        for index, call in enumerate(("mkdir", "sync_directory", "open", "sync_file")):
            ops = Failing(call, errno.EIO)
            with self.subTest(call=call):
                with self.assertRaises(StorageFailure):
                    create_root(self.base / f"state-{index}", ops=ops)
                self.assertEqual(sorted(ops.opened), sorted(ops.closed))


class Reads(Workspace):
    def test_reads_exact_bytes_and_create_nothing(self):
        root = self.root()
        (root.path / "record.json").write_bytes(b"\x00exact\xff bytes\n")
        os.remove(root.path / LOCK_NAME)
        before = listing(root.path)
        self.assertEqual(read_regular(root.path / "record.json"), b"\x00exact\xff bytes\n")
        self.assertEqual(admit_root(root.path).path, root.path)
        with self.assertRaises(StorageFailure):
            read_regular(root.path / "missing.json")
        self.assertEqual(listing(root.path), before)
        self.assertEqual(os.listdir(root.path), ["record.json"])

    def test_read_only_inspection_works_on_a_read_only_root(self):
        root = self.root()
        (root.path / "record.json").write_bytes(b"data")
        os.chmod(root.path, 0o500)
        self.addCleanup(os.chmod, root.path, 0o700)
        before = listing(root.path)
        self.assertEqual(read_regular(root.path / "record.json"), b"data")
        self.assertEqual(listing(root.path), before)

    def test_special_files_and_links_reject_without_blocking(self):
        root = self.root()
        (root.path / "target").write_bytes(b"secret")
        (root.path / "link").symlink_to(root.path / "target")
        (root.path / "dangling").symlink_to(root.path / "nowhere")
        os.mkfifo(root.path / "fifo")
        (root.path / "directory").mkdir()
        for name, message in (("link", "symbolic link"), ("dangling", "symbolic link"),
                              ("fifo", "special file"), ("directory", "special file")):
            with self.subTest(name=name):
                with self.assertRaisesRegex(InvalidRequest, message):
                    read_regular(root.path / name)
        with self.assertRaisesRegex(InvalidRequest, "special file"):
            read_regular("/dev/null")

    def test_real_permission_denial_is_a_storage_failure(self):
        root = self.root()
        path = root.path / "record.json"
        path.write_bytes(b"data")
        os.chmod(path, 0o000)
        with self.assertRaisesRegex(StorageFailure, "cannot read .*record.json"):
            read_regular(path)

    def test_file_exchanged_between_inspection_and_open_is_detected(self):
        root = self.root()
        path, other = root.path / "record.json", root.path / "other.json"
        path.write_bytes(b"inspected")
        other.write_bytes(b"substituted")

        class Exchange(Failing):
            def open(self, target, flags, mode=0o777):
                os.replace(other, target)
                return super().open(target, flags, mode)

        ops = Exchange()
        with self.assertRaisesRegex(Conflict, "exchanged while it was being opened"):
            read_regular(path, ops=ops)
        self.assertEqual(ops.opened, ops.closed)

        class Fifo(Failing):
            def open(self, target, flags, mode=0o777):
                os.remove(target)
                os.mkfifo(target)
                return super().open(target, flags, mode)

        path.write_bytes(b"inspected")
        ops = Fifo()
        with self.assertRaisesRegex(InvalidRequest, "special file"):
            read_regular(path, ops=ops)
        self.assertEqual(ops.opened, ops.closed)

    def test_size_limit_and_concurrent_change(self):
        root = self.root()
        path = root.path / "record.json"
        path.write_bytes(b"12345")
        self.assertEqual(read_regular(path, limit=5), b"12345")
        with self.assertRaisesRegex(InvalidRequest, "exceeds the 4-byte limit"):
            read_regular(path, limit=4)

        class Growing(Failing):
            grown = False

            def read(self, descriptor, size):
                chunk = super().read(descriptor, size)
                if not self.grown:
                    self.grown = True
                    with open(path, "ab") as stream:
                        stream.write(b"more")
                return chunk

        with self.assertRaisesRegex(Conflict, "changed while it was being read"):
            read_regular(path, ops=Growing())
        ops = Failing("read", errno.EIO)
        with self.assertRaisesRegex(StorageFailure, "cannot read"):
            read_regular(path, ops=ops)
        self.assertEqual(ops.opened, ops.closed)


class Writes(Workspace):
    def test_new_file_is_complete_private_and_leaves_no_temporary(self):
        root = self.root()
        write_durable(root.path, "record.json", b"payload", token="op1")
        self.assertEqual(read_regular(root.path / "record.json"), b"payload")
        self.assertEqual(sorted(os.listdir(root.path)), [LOCK_NAME, "record.json"])
        info = os.lstat(root.path / "record.json")
        self.assertEqual((stat.S_IMODE(info.st_mode), info.st_nlink), (0o600, 1))

    def test_exclusive_publication_never_overwrites(self):
        root = self.root()
        write_durable(root.path, "record.json", b"first", token="op1")
        with self.assertRaisesRegex(Conflict, "already exists"):
            write_durable(root.path, "record.json", b"second", token="op2")
        self.assertEqual(read_regular(root.path / "record.json"), b"first")
        self.assertEqual(sorted(os.listdir(root.path)), [LOCK_NAME, "record.json"])

    def test_replacement_is_whole_file(self):
        root = self.root()
        write_durable(root.path, "root.json", b"old generation", token="op1")
        write_durable(root.path, "root.json", b"new", replace=True, token="op2")
        self.assertEqual(read_regular(root.path / "root.json"), b"new")
        self.assertEqual(sorted(os.listdir(root.path)), [LOCK_NAME, "root.json"])
        write_durable(root.path, "fresh.json", b"x", replace=True, token="op3")
        self.assertEqual(read_regular(root.path / "fresh.json"), b"x")

    def test_short_writes_are_completed(self):
        root = self.root()

        class Short(Failing):
            def write(self, descriptor, data):
                return os.write(descriptor, bytes(data[:3]))

        write_durable(root.path, "record.json", b"0123456789", token="op1", ops=Short())
        self.assertEqual(read_regular(root.path / "record.json"), b"0123456789")

    def test_every_injected_failure_raises_and_preserves_the_old_content(self):
        cases = [(call, code, replace)
                 for call, code in (("open", errno.EACCES), ("write", errno.ENOSPC),
                                    ("write", errno.EDQUOT), ("sync_file", errno.EIO),
                                    ("replace", errno.EIO), ("link", errno.ENOSPC),
                                    ("sync_directory", errno.EIO))
                 for replace in (False, True)
                 if call not in ("replace", "link") or (call == "replace") == replace]
        for index, (call, code, replace) in enumerate(cases):
            root = self.root(f"state-{index}")
            if replace:
                write_durable(root.path, "root.json", b"old", token="seed")
            ops = Failing(call, code)
            with self.subTest(call=call, replace=replace):
                with self.assertRaises(StorageFailure):
                    write_durable(root.path, "root.json", b"new content", replace=replace,
                                  token="op", ops=ops)
                self.assertEqual(sorted(ops.opened), sorted(ops.closed))
                names = sorted(os.listdir(root.path))
                self.assertFalse([name for name in names if name.startswith(".tmp-")])
                if call != "sync_directory":
                    self.assertEqual(names, [LOCK_NAME] + (["root.json"] if replace else []))
                    if replace:
                        self.assertEqual(read_regular(root.path / "root.json"), b"old")

    def test_write_that_makes_no_progress_is_a_failure(self):
        root = self.root()

        class Stuck(Failing):
            def write(self, descriptor, data):
                return 0

        with self.assertRaisesRegex(StorageFailure, "no progress"):
            write_durable(root.path, "record.json", b"data", token="op", ops=Stuck())
        self.assertEqual(os.listdir(root.path), [LOCK_NAME])

    def test_real_permission_denial_cannot_report_success(self):
        root = self.root()
        write_durable(root.path, "root.json", b"old", token="seed")
        os.chmod(root.path, 0o500)
        self.addCleanup(os.chmod, root.path, 0o700)
        for replace in (False, True):
            with self.assertRaisesRegex(StorageFailure, "cannot create"):
                write_durable(root.path, "root.json", b"new", replace=replace, token="op")
        self.assertEqual(read_regular(root.path / "root.json"), b"old")

    def test_checkpoints_fire_in_order_and_a_fault_leaves_no_temporary(self):
        root = self.root()
        seen = []
        write_durable(root.path, "a.json", b"a", token="op", checkpoint=seen.append)
        self.assertEqual(seen, ["before:file-sync", "after:file-sync", "before:publish",
                                "after:publish", "before:directory-sync",
                                "after:directory-sync"])

        class Fault(Exception):
            pass

        for point in seen:
            def hit(name, point=point):
                if name == point:
                    raise Fault(name)
            target = f"{point.replace(':', '-')}.json"
            with self.subTest(point=point):
                with self.assertRaises(Fault):
                    write_durable(root.path, target, b"data", token="op", checkpoint=hit)
                names = os.listdir(root.path)
                self.assertFalse([name for name in names if name.startswith(".tmp-")])
                published = seen.index(point) >= seen.index("after:publish")
                self.assertEqual(target in names, published)
                if published:
                    self.assertEqual(read_regular(root.path / target), b"data")

    def test_invalid_write_requests_reject_before_touching_the_directory(self):
        root = self.root()
        before = listing(root.path)
        for name in ("", ".", "..", "a/b", "a\x00b", ".tmp-x", None):
            with self.subTest(name=name):
                with self.assertRaises(InvalidRequest):
                    write_durable(root.path, name, b"", token="op")
        with self.assertRaises(InvalidRequest):
            write_durable(root.path, "a", "text", token="op")
        for token in ("", "a/b", "../x", None):
            with self.assertRaises(InvalidRequest):
                write_durable(root.path, "a", b"", token=token)
        self.assertEqual(listing(root.path), before)
        # A temporary left by a dead writer is never touched and never blocks (19.04).
        (root.path / ".tmp-op-a").write_bytes(b"stale")
        write_durable(root.path, "a", b"new", token="op")
        self.assertEqual((root.path / ".tmp-op-a").read_bytes(), b"stale")
        self.assertEqual((root.path / "a").read_bytes(), b"new")
        # The same bytes again are the same write; other bytes still conflict.
        write_durable(root.path, "a", b"new", token="op")
        with self.assertRaisesRegex(Conflict, "state file already exists"):
            write_durable(root.path, "a", b"other", token="op")

    def test_directory_sync_rejects_non_directories_and_reports_failure(self):
        root = self.root()
        sync_directory(root.path)
        (root.path / "link").symlink_to(root.path)
        for name in (LOCK_NAME, "link"):
            with self.assertRaisesRegex(InvalidRequest, "not an ordinary directory"):
                sync_directory(root.path / name)
        with self.assertRaises(StorageFailure):
            sync_directory(root.path / "missing")
        ops = Failing("sync_directory", errno.EIO)
        with self.assertRaisesRegex(StorageFailure, "sync directory"):
            sync_directory(root.path, ops=ops)
        self.assertEqual(ops.opened, ops.closed)


class Locks(Workspace):
    def test_lock_is_exclusive_stable_and_never_removed(self):
        root = self.root()
        identity = os.lstat(root.path / LOCK_NAME).st_ino
        with acquire_writer_lock(root) as held:
            self.assertTrue(held.held)
            self.assertEqual(held.inode, identity)
            with self.assertRaisesRegex(Conflict, "another writer holds the lock"):
                acquire_writer_lock(root)
        self.assertFalse(held.held)
        held.release()
        self.assertEqual(os.lstat(root.path / LOCK_NAME).st_ino, identity)
        with acquire_writer_lock(root) as again:
            self.assertEqual(again.inode, identity)

    def test_absent_lock_is_reported_and_not_created(self):
        root = self.root()
        os.remove(root.path / LOCK_NAME)
        with self.assertRaisesRegex(InvalidRequest, "has no lock; it is not initialized"):
            acquire_writer_lock(root)
        self.assertEqual(os.listdir(root.path), [])

    def test_substituted_lock_files_reject_without_blocking(self):
        root = self.root()
        lock = root.path / LOCK_NAME
        os.remove(lock)
        os.mkfifo(lock)
        with self.assertRaisesRegex(InvalidRequest, "special file"):
            acquire_writer_lock(root)
        os.remove(lock)
        lock.symlink_to("/dev/null")
        with self.assertRaisesRegex(InvalidRequest, "symbolic link"):
            acquire_writer_lock(root)
        os.remove(lock)
        (root.path / "elsewhere").write_bytes(b"")
        lock.symlink_to(root.path / "elsewhere")
        with self.assertRaisesRegex(InvalidRequest, "symbolic link"):
            acquire_writer_lock(root)

    def test_lock_replaced_while_acquiring_is_a_stale_inode_conflict(self):
        root = self.root()
        lock = root.path / LOCK_NAME

        class Replaced(Failing):
            def flock(self, descriptor, operation):
                super().flock(descriptor, operation)
                os.remove(lock)
                lock.write_bytes(b"")

        ops = Replaced()
        with self.assertRaisesRegex(Conflict, "refusing to lock a stale inode"):
            acquire_writer_lock(root, ops=ops)
        self.assertEqual(ops.opened, ops.closed)
        with acquire_writer_lock(root) as held:
            self.assertTrue(held.held)

    def test_lock_failures_release_their_descriptor(self):
        root = self.root()
        ops = Failing("flock", errno.ENOLCK)
        with self.assertRaisesRegex(StorageFailure, "cannot lock"):
            acquire_writer_lock(root, ops=ops)
        self.assertEqual(ops.opened, ops.closed)
        os.chmod(root.path / LOCK_NAME, 0o000)
        with self.assertRaisesRegex(StorageFailure, "open lock"):
            acquire_writer_lock(root)
        with self.assertRaises(InvalidRequest):
            acquire_writer_lock(root.path)

    def test_guarantees_name_the_primitives_and_unverified_environments(self):
        value = guarantees()
        self.assertEqual(value.platform, sys.platform)
        self.assertIn(value.file_sync, ("F_FULLFSYNC", "fsync"))
        self.assertEqual(value.file_sync == "F_FULLFSYNC", hasattr(fcntl, "F_FULLFSYNC"))
        self.assertIn("network and FUSE filesystems", value.unverified)
        self.assertIn("flock on the state root directory", value.locking)  # 32.03
        self.assertIsInstance(StateRoot(Path("/x"), 1, 2), StateRoot)


if __name__ == "__main__":
    unittest.main()
