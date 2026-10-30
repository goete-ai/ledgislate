"""32.06: replaced collection guards refuse instead of reclaiming raced evidence."""

import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import Conflict, InvalidRequest, StorageFailure
from ledgislate.storage.evidence import capture_message
from ledgislate.storage.files import FileOps, collection_guard
from ledgislate.storage.lifetimes import bind, handle, hold
from ledgislate.wiring import FileLedger
from storage_worker import ident
from test_retention_maintenance import MaintenanceFixture, SECRET
from test_storage_recovery import Store
from tools.checks.process import ProcessBarrier, run_process

WORKER = str(ROOT / "tests" / "collection_guard_worker.py")


def replace_guard(path):
    path.unlink()
    path.write_bytes(b"")


class Admission(Store):
    def test_replaced_or_removed_after_flock_is_a_conflict_and_releases_both_locks(self):
        for exclusive in (False, True):
            for replace in (False, True):
                with self.subTest(exclusive=exclusive, replace=replace):
                    root = self.fresh()
                    guard = root.path / "collect.lock"

                    class Replacing(FileOps):
                        def flock(self, fd, operation):
                            fcntl.flock(fd, operation)
                            if (operation & fcntl.LOCK_NB and guard.exists()
                                    and os.fstat(fd).st_ino == guard.stat().st_ino):
                                if replace:
                                    replace_guard(guard)
                                else:
                                    guard.unlink()

                    with self.assertRaisesRegex(Conflict, "collection guard .*removed or replaced"):
                        with collection_guard(root, exclusive=exclusive, ops=Replacing()):
                            self.fail("a stale guard was admitted")
                    with collection_guard(root, exclusive=True, timeout=0):
                        pass  # Both descriptors were released, lazy creation remains possible.

    def test_capture_and_staging_pin_refuse_a_guard_replaced_before_publication(self):
        for pin in (False, True):
            with self.subTest(pin=pin):
                root = self.fresh()
                capture = ident("capture", 1)
                capture_message(root, capture, "original")
                binding = bind((handle(root, capture),))

                class Replacing(FileOps):
                    def open(self, path, flags, mode=0o777):
                        if Path(path).name.startswith(".tmp-"):
                            replace_guard(root.path / "collect.lock")
                        return os.open(path, flags, mode)

                with self.assertRaisesRegex(Conflict, "collection guard .*removed or replaced"):
                    if pin:
                        hold(root, ident("capture", 2), binding, expires=100, ops=Replacing())
                    else:
                        capture_message(root, ident("capture", 2), "different", ops=Replacing())
                self.assertFalse((root.path / "holds" / f'{ident("capture", 2)}.json').exists())
                self.assertFalse((root.path / "staging" / f'{ident("capture", 2)}.json').exists())

    def test_lazy_creation_does_not_follow_links_or_open_special_files(self):
        for kind in ("symlink", "fifo"):
            with self.subTest(kind=kind):
                root = self.fresh()
                path = root.path / "collect.lock"
                if kind == "symlink":
                    target = root.path / "target"
                    target.write_bytes(b"untouched")
                    path.symlink_to(target)
                else:
                    os.mkfifo(path)
                with self.assertRaises((InvalidRequest, StorageFailure)):
                    with collection_guard(root, timeout=0):
                        self.fail("a nonregular guard was admitted")
                if kind == "symlink":
                    self.assertEqual(target.read_bytes(), b"untouched")


class Processes(MaintenanceFixture):
    def spawn(self, barrier, mode, target, *argv):
        self.process_number = getattr(self, "process_number", 0) + 1
        return barrier.spawn([sys.executable, "-B", WORKER, mode, str(self.state), target,
                              *argv, "--state-root", str(self.state), "--json"],
                             cwd=self.base, env=self.env,
                             output_dir=self.base / f"guard-process-{self.process_number}")

    def race(self, legacy):
        self.second_case()
        plan, path = self.plan(200)
        digest = str(self.object_of(self.message))
        with ProcessBarrier() as maintenance, ProcessBarrier() as capture:
            with self.spawn(maintenance, "maintenance", digest, "maintenance", "apply",
                            "--plan", str(path)) as collector:
                maintenance.wait_until("before-unlink", timeout=60)
                replace_guard(self.state / "collect.lock")
                with self.spawn(capture, "legacy-capture" if legacy else "capture", "-",
                                "done", *self.here(), "--gate", "review/diff", "--message",
                                SECRET, "--request-id", "raced") as capturer:
                    point = "captured" if legacy else "capture-waiting"
                    capture.wait_until(point, timeout=60)
                    capture.release(point)
                    maintenance.release("before-unlink")
                    result = collector.wait(timeout=60)
                    recorded = capturer.wait(timeout=60)
        out, err = Path(result.stdout).read_text(), Path(result.stderr).read_text()
        self.assertNotIn("Traceback", err)
        report = json.loads(out or err)
        self.assertEqual(result.returncode, 2, {
            "maintenance": report, "capture_exit": recorded.returncode,
            "capture_stderr": Path(recorded.stderr).read_text(),
            "deduplicated_blob_exists": (self.state / "objects" / "sha256"
                                         / digest.split(":", 1)[1]).exists()})
        self.assertEqual(report["error"]["code"], "conflict")
        self.assertIn("collection guard", report["error"]["message"])
        self.assertEqual(recorded.returncode, 0, Path(recorded.stderr).read_text())
        self.assertEqual(len(self.intents()), 1)
        captures = [c for c in self.captures_of(self.case) if str(self.object_of(c)) == digest]
        self.assertEqual(len(captures), 1)
        self.assertEqual(self.payload(captures[0]), SECRET.encode())
        self.apply(path)
        self.assertEqual(self.intents(), [])
        self.assertEqual(self.payload(captures[0]), SECRET.encode())
        self.assertEqual(self.apply(path)["publication"]["state"], "replayed")
        self.reachable()

    def test_current_capture_serializes_after_a_replaced_guard_conflict(self):
        self.race(False)

    def test_file_only_capture_cannot_lose_the_object_it_deduplicated(self):
        self.race(True)

    def test_killed_at_each_new_check_resumes_without_losing_payloads(self):
        plan, path = self.plan(200)
        saved = self.base / "saved-state"
        shutil.copytree(self.state, saved)
        for index, point in enumerate(("guard:acquired", "guard:acquired:after",
                                       "guard:before-publish", "guard:before-publish:after",
                                       "guard:before-unlink", "guard:before-unlink:after")):
            with self.subTest(point=point):
                if index:
                    shutil.rmtree(self.state)
                    shutil.copytree(saved, self.state)
                result = run_process([sys.executable, "-B", WORKER, "kill", str(self.state),
                                      point, "maintenance", "apply", "--plan", str(path),
                                      "--state-root", str(self.state), "--json"],
                                     cwd=self.base, env=self.env, timeout=90,
                                     output_dir=self.base / f"guard-kill-{index}")
                self.assertEqual(result.returncode, -signal.SIGKILL)
                ledger, root = self.ledger()
                # A kill before publishing the intent can leave its own temporary,
                # which is not a recorded maintenance intent and is ignored on retry.
                self.assertEqual(len(ledger.maintenance_intents(root)),
                                 1 if point.startswith("guard:before-unlink") else 0)
                self.assertEqual(self.payload(self.message), SECRET.encode())
                self.apply(path)
                self.assertEqual(ledger.maintenance_intents(root), {})
                self.assertEqual(self.apply(path)["publication"]["state"], "replayed")
                self.reachable()

    def test_pack_cleanup_guard_conflict_keeps_intents_for_retry(self):
        plan, path = self.plan(10)
        self.assertTrue(plan["pack"])
        changed = False

        def checkpoint(point):
            nonlocal changed
            if point == "guard:before-unlink" and not changed:
                changed = True
                replace_guard(self.state / "collect.lock")

        def guard(ledger, root):
            return collection_guard(root, exclusive=True, checkpoint=checkpoint)

        with mock.patch.object(FileLedger, "collection_guard", guard):
            result = self.apply(path, expect=2)
        self.assertTrue(changed)
        self.assertEqual(result["error"]["code"], "conflict")
        self.assertEqual(len(self.intents()), 1)
        self.assertTrue(list((self.state / "packs").glob("*.intent.json")))
        self.assertEqual(self.payload(self.message), SECRET.encode())
        self.apply(path)
        self.assertEqual(self.intents(), [])
        self.assertEqual(self.payload(self.message), SECRET.encode())
        self.reachable()


if __name__ == "__main__":
    unittest.main()
