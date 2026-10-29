"""The writer lock and the collection guard are `flock`s on directories (32.03).

On 2026-10-27 a consumer's `lock` and `collect.lock` disappeared together.
Since 32.03 the writer lock is an `flock` on the root directory and the guard
one on `objects/`, which no file cleanup can remove; the legacy files are
still locked, when present, for earlier versions. Here:

- deleting every regular file at the root's top level except `root.json`
  during a live publication leaves the writer holding the lock, every other
  writer and recovery refused until it finishes, and its publication lands;
- deleting the lock files during a capture leaves the capture holding the
  guard: maintenance still waits for it;
- a root from before 32.03 needs no upgrade, and a process of an earlier
  version, which locks only the `lock` file, still excludes this version's
  writers and is excluded by them;
- `writer_active` probes the directory a live writer holds;
- `guarantees()` names the primitive and where it is unverified.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import Conflict
from ledgislate.storage import files
from ledgislate.storage.files import acquire_writer_lock, collection_guard, writer_active
from ledgislate.storage.publication import read_root
from ledgislate.storage.recovery import diagnose, recover, submit
from storage_worker import builder, ident, request_body
from test_storage_recovery import Store, output
from tools.checks.process import ProcessBarrier

HOLD = textwrap.dedent("""
    import fcntl, os, sys
    path, kind, mode = sys.argv[1:4]
    flags = os.O_RDONLY | (os.O_DIRECTORY if kind == "directory" else 0)
    descriptor = os.open(path, flags)
    fcntl.flock(descriptor, getattr(fcntl, mode))
    print("held", flush=True)
    sys.stdin.readline()
""")


class Holder:
    """Another process holding an `flock` until released, as a live writer,
    capture or earlier version would."""

    def __init__(self, path, kind="directory", mode="LOCK_EX"):
        self.process = subprocess.Popen([sys.executable, "-c", HOLD, str(path), kind, mode],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def __enter__(self):
        assert self.process.stdout.readline().strip() == "held"
        return self

    def __exit__(self, *exc):
        self.process.stdin.close()
        self.process.wait(timeout=30)
        self.process.stdout.close()


def top_level_files(path: Path) -> list[str]:
    return sorted(p.name for p in path.iterdir() if p.is_file() and p.name != "root.json")


class DirectoryLocks(Store):
    def test_deleting_every_top_level_file_but_root_json_loses_no_publication(self):
        root = self.fresh()
        (root.path / "format.json").write_bytes(b'{"schema":1,"storage":1}')
        for pause in ("intent:before:file-sync", "root:before:file-sync"):
            with self.subTest(pause):
                head = read_root(root)
                number = head.sequence + 1
                with ProcessBarrier() as barrier:
                    with self.run_worker(root.path, "submit", number, -1, pause,
                                         barrier=barrier) as live:
                        barrier.wait_until(pause.replace(":", "-"), timeout=60)
                        removed = top_level_files(root.path)
                        for name in removed:
                            os.unlink(root.path / name)
                        if pause.startswith("intent"):  # The first round finds them all.
                            self.assertEqual(removed, ["format.json", "lock"])
                        self.assertTrue(writer_active(root))
                        for attempt in (lambda: recover(root), lambda: submit(
                                root, ident("operation", 90 + number),
                                request_body(90 + number), builder(90 + number))):
                            with self.assertRaisesRegex(Conflict, "another writer holds"):
                                attempt()
                        barrier.release(pause.replace(":", "-"), timeout=60)
                        result = live.wait(timeout=60)
                self.assertEqual(result.returncode, 0, output(result))
                self.assertEqual(json.loads(output(result))["sequence"], number)
                self.assertEqual(read_root(root).sequence, number)
                self.assertEqual(diagnose(root).state, "clean")
                self.assertFalse(writer_active(root))
                with acquire_writer_lock(root) as held:  # Still lockable, files gone.
                    self.assertEqual(held.inode, -1)
                self.assertEqual(top_level_files(root.path), [])

    def test_deleting_the_lock_files_during_a_capture_keeps_the_guard(self):
        root = self.fresh()
        with collection_guard(root):
            pass  # As a capture would: creates `objects/` and `collect.lock`.
        with Holder(root.path / files.GUARD_DIRECTORY, mode="LOCK_SH"):  # A live capture.
            for name in (files.LOCK_NAME, files.GUARD_NAME):
                os.unlink(root.path / name)
            with self.assertRaisesRegex(Conflict, "holds the collection guard"):
                with collection_guard(root, exclusive=True, timeout=0.3):
                    pass  # Maintenance waits for the capture, files or not.
            with collection_guard(root, timeout=0.3):
                pass  # Other captures do not wait for each other.
        with collection_guard(root, exclusive=True, timeout=5):
            pass

    def test_an_earlier_version_holding_the_legacy_file_excludes_writers_both_ways(self):
        root = self.fresh()  # Created with its `lock` file, as before 32.03.
        with Holder(root.path / files.LOCK_NAME, kind="file"):
            with self.assertRaisesRegex(Conflict, "another writer holds"):
                acquire_writer_lock(root)
            self.assertTrue(writer_active(root))
        with acquire_writer_lock(root):
            probe = subprocess.run(
                [sys.executable, "-c", "import fcntl, os, sys\n"
                 "d = os.open(sys.argv[1], os.O_RDWR)\n"
                 "try:\n    fcntl.flock(d, fcntl.LOCK_EX | fcntl.LOCK_NB); print('acquired')\n"
                 "except BlockingIOError:\n    print('blocked')",
                 str(root.path / files.LOCK_NAME)], capture_output=True, text=True, timeout=30)
            self.assertEqual(probe.stdout.strip(), "blocked")  # An earlier version waits.
        with collection_guard(root):
            pass  # Makes `collect.lock`, as earlier versions do on first use.
        with Holder(root.path / files.GUARD_NAME, kind="file"):  # Earlier maintenance.
            with self.assertRaisesRegex(Conflict, "holds the collection guard"):
                with collection_guard(root, timeout=0.3):
                    pass

    def test_writer_active_probes_the_directory_a_live_writer_holds(self):
        root = self.fresh()
        os.unlink(root.path / files.LOCK_NAME)
        self.assertFalse(writer_active(root))
        with Holder(root.path):
            self.assertTrue(writer_active(root))
            with self.assertRaisesRegex(Conflict, "another writer holds"):
                acquire_writer_lock(root)
        self.assertFalse(writer_active(root))

    def test_existing_roots_need_no_upgrade(self):
        root = self.fresh()  # A root as earlier versions make it: `lock`, no guard yet.
        submit(root, ident("operation", 2), request_body(2), builder(2))
        with collection_guard(root):
            pass
        self.assertTrue((root.path / files.GUARD_DIRECTORY).is_dir())
        self.assertFalse((root.path / "format.json").exists())  # No format change.
        self.assertEqual(read_root(root).sequence, 2)

    def test_guarantees_name_the_directory_primitive(self):
        value = files.guarantees()
        self.assertIn("flock on the state root directory", value.locking)
        self.assertIn("directory flock outside macOS 26.6 and Ubuntu 24.04, the only "
                      "platforms it was run on (32.03)", value.unverified)


if __name__ == "__main__":
    unittest.main()
