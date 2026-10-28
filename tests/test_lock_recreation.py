"""Recovery recreates a lost lock; a writer on the replaced lock cannot publish (32.02).

- `recover` on a root whose `lock` and `collect.lock` were removed recreates
  both as `create_root` makes them (0600 regular files), records that under
  `recoveries/`, publishes nothing, and `verify` lists the record; `begin`,
  `done` and the Git wrapper then work again;
- every durable write under the writer lock re-checks, with one `lstat`,
  that the lock name still names the held inode: a writer that took the
  removed inode is refused with `conflict` before any further write, whether
  it is a publication (its `root.json` replace included) or a save of
  registrations, pins or the hook manifest;
- two processes: a writer paused while holding the old inode, the lock
  removed and recovered, and a second writer publishing through the new
  lock. The stale writer is refused and the recovered one is accepted;
- nothing else recreates a lock.
"""

import json
import os
from pathlib import Path
import stat
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import Conflict, NeedsRecovery
from ledgislate.storage import files
from ledgislate.storage.files import (FileOps, acquire_writer_lock, admit_root,
                                      collection_guard, create_root)
from ledgislate.storage.publication import read_root
from ledgislate.storage.recovery import (diagnose, recover, recreate_lost_locks,
                                         lock_recreations, submit)
from storage_worker import builder, ident, request_body
from test_git_commit_wrapper import WrapperFixture
from test_storage_recovery import Store, output
from tools.checks.process import ProcessBarrier


def remove_locks(path: Path) -> None:
    for name in (files.LOCK_NAME, files.GUARD_NAME):
        if (path / name).exists():
            os.unlink(path / name)


class Replacing(FileOps):
    """Replaces the lock file the first time a temporary is created, as a recovery
    elsewhere would after this writer took the lock."""

    def __init__(self, root):
        self.root, self.done = root, False

    def open(self, path, flags, mode=0o777, *args):
        if not self.done and Path(path).name.startswith(".tmp-"):
            self.done = True
            os.unlink(self.root / files.LOCK_NAME)
            os.close(os.open(self.root / files.LOCK_NAME, os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                             0o600))
        return os.open(path, flags, mode, *args)


class Primitives(Store):
    def test_every_save_under_a_replaced_lock_is_refused_and_writes_nothing(self):
        from ledgislate.storage.hooks import load_hook_manifest, save_hook_manifest
        from ledgislate.storage.registrations import load_registrations, save_registrations
        from ledgislate.storage.retention import load_pins, save_pins
        saves = {
            "pins": (lambda root, ops: save_pins(root, {}, load_pins(root)[1], ops=ops),
                     "retention-pins.json"),
            "registrations": (lambda root, ops: save_registrations(
                root, *load_registrations(root), ops=ops), "registrations.json"),
            "hook manifest": (lambda root, ops: save_hook_manifest(
                root, *load_hook_manifest(root), ops=ops), "hooks.json"),
            "publication": (lambda root, ops: submit(
                root, ident("operation", 2), request_body(2), builder(2), ops=ops),
                "root.json"),
        }
        for name, (save, target) in saves.items():
            with self.subTest(name):
                root = self.fresh()
                before = (root.path / target).read_bytes() if (root.path / target).exists() \
                    else None
                with self.assertRaisesRegex(Conflict, "removed or replaced while held"):
                    save(root, Replacing(root.path))
                after = (root.path / target).read_bytes() if (root.path / target).exists() \
                    else None
                self.assertEqual(after, before)

    def test_the_check_is_one_lstat_per_durable_write(self):
        root = self.fresh()
        lock = root.path / files.LOCK_NAME
        counted = {"lstat": 0, "writes": 0}

        class Counting(FileOps):
            def lstat(self, path):
                counted["lstat"] += Path(path) == lock
                return os.lstat(path)

            def link(self, source, target):  # Each durable write publishes once.
                counted["writes"] += 1
                return os.link(source, target)

            def replace(self, source, target):
                counted["writes"] += 1
                return os.replace(source, target)

        from ledgislate.storage.publication import publish_locked
        ops = Counting()
        with acquire_writer_lock(root, ops=ops):
            counted["lstat"] = 0  # Only what the writes add after acquisition.
            batch = builder(2)(read_root(root))

            publish_locked(root, batch, ops=ops)
        self.assertGreater(counted["writes"], 5)
        self.assertEqual(counted["lstat"], counted["writes"])

    def test_recovery_recreates_both_locks_records_it_and_publishes_nothing(self):
        root = self.fresh()
        head = read_root(root)
        remove_locks(root.path)
        with self.assertRaises(NeedsRecovery):
            recover(root)  # The storage call alone never recreates (32.01).
        self.assertFalse((root.path / files.LOCK_NAME).exists())
        record = recreate_lost_locks(root, now=1234)
        self.assertEqual(record, {"schema": 1, "kind": "lock_recreated",
                                  "files": ["lock", "collect.lock"], "at": 1234,
                                  "generation": str(head.generation), "sequence": 1})
        for name in (files.LOCK_NAME, files.GUARD_NAME):
            info = os.lstat(root.path / name)
            self.assertTrue(stat.S_ISREG(info.st_mode))
            self.assertEqual((stat.S_IMODE(info.st_mode), info.st_size), (0o600, 0))
        self.assertEqual(read_root(root), head)  # Nothing published.
        self.assertEqual(lock_recreations(root), [record])
        self.assertIsNone(recreate_lost_locks(root, now=5678))  # Nothing missing now.
        self.assertEqual(len(lock_recreations(root)), 1)
        submit(root, ident("operation", 2), request_body(2), builder(2))
        self.assertEqual(read_root(root).sequence, 2)

    def test_only_a_lost_writer_lock_is_recreated_and_never_outside_recovery(self):
        root = self.fresh()
        os.unlink(root.path / files.LOCK_NAME)
        for attempt in (lambda: acquire_writer_lock(root), lambda: collection_guard(
                root).__enter__(), lambda: files.writer_active(root)):
            with self.assertRaises(NeedsRecovery):
                attempt()
        self.assertFalse((root.path / files.LOCK_NAME).exists())
        bare = create_root(self.base / "bare")
        os.unlink(bare.path / files.LOCK_NAME)
        self.assertIsNone(recreate_lost_locks(bare, now=1))  # Never initialized.
        self.assertEqual(os.listdir(bare.path), [])

    def test_a_stale_writer_racing_a_recovered_one_loses(self):
        # Paused before its intent, or with its intent, transaction and manifest
        # written and its `root.json` not yet made: on the previous code the
        # second stale writer replaced the recovered head with its own.
        for pause, recovered_state in (("intent:before:file-sync", "clean"),
                                       ("manifest:after:directory-sync", "roll_forward")):
            with self.subTest(pause):
                root = self.fresh()
                with ProcessBarrier() as barrier:
                    with self.run_worker(root.path, "submit", 2, -1, pause,
                                         barrier=barrier) as stale:
                        barrier.wait_until(pause.replace(":", "-"), timeout=60)
                        # The stale writer holds the old inode, past its head check.
                        remove_locks(root.path)
                        self.assertIsNotNone(recreate_lost_locks(root, now=1))
                        self.assertEqual(recover(root).state, recovered_state)
                        recovered = submit(root, ident("operation", 3), request_body(3),
                                           builder(3))
                        barrier.release(pause.replace(":", "-"), timeout=60)
                        result = stale.wait(timeout=60)
                reported = json.loads(output(result))
                self.assertEqual((result.returncode, reported["error"]), (3, "conflict"),
                                 reported)
                self.assertIn("removed or replaced while held", reported["message"])
                # The recovered writer's head stands; the stale one wrote nothing more.
                self.assertEqual(read_root(root), recovered.pointer)
                self.assertEqual(diagnose(root).state, "clean")


class Commands(WrapperFixture):
    def test_recover_lets_begin_done_and_the_git_wrapper_work_again(self):
        transactions = sorted(p.name for p in (self.state / "transactions").iterdir())
        head = json.loads((self.state / "root.json").read_text())
        remove_locks(self.state)
        refused = self.cli("done", *self.here(), "--gate", "review/diff", "--message", "x",
                           "--request-id", "refused", expect=3)
        self.assertEqual(refused["error"]["code"], "needs_recovery")
        recovered = self.cli("recover")["result"]
        self.assertEqual(recovered["locks_recreated"]["files"], ["lock", "collect.lock"])
        self.assertEqual(recovered["publication"]["state"], "clean")
        # The generation chain is unchanged by recovery.
        self.assertEqual(json.loads((self.state / "root.json").read_text()), head)
        self.assertEqual(sorted(p.name for p in (self.state / "transactions").iterdir()),
                         transactions)
        report = self.cli("verify")["result"]
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual([r["files"] for r in report["lock_recreations"]],
                         [["lock", "collect.lock"]])
        diagnosis = self.cli("diagnose")["result"]
        self.assertNotIn("missing_lock", [f["kind"] for f in diagnosis["findings"]])
        other = self.repo("other repository")
        (other / "a.txt").write_text("a")
        self.git(other, "add", ".")
        self.cli("begin", "--repository", str(other), "--profile", "commit", "--no-select",
                 "--request-id", "after-recovery")
        envelope, _ = self.wrapper("-m", "after recovery")
        self.assertEqual(envelope["result"]["ledger_outcome"], "finalized")
        self.assertEqual(self.commits(), 2)
        again = self.cli("recover")["result"]
        self.assertIsNone(again["locks_recreated"])


if __name__ == "__main__":
    unittest.main()
