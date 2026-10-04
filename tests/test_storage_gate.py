"""G02.1 integration: concurrent real processes, a crash, recovery and readers.

Several writer processes contend for one state root on a real filesystem, one
is killed mid-publication, and the test inspects the store read-only at every
stage. Expected projections are literal values from the request numbers.
"""

import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import Conflict, IntegrityFailure
from ledgislate.storage.files import admit_root, create_root
from ledgislate.storage.publication import publish, read_root
from ledgislate.storage.recovery import diagnose, submit
from ledgislate.storage.snapshots import snapshot, transactions
from ledgislate.storage.versions import backup
from storage_worker import builder, ident, projection, request_body
from test_storage_files import listing
from tools.checks.process import ManagedProcess, run_process

WORKER = str(Path(__file__).resolve().parent / "storage_worker.py")


class StorageSequence(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-g02-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.count = 0

    def options(self):
        self.count += 1
        return {"cwd": self.base, "output_dir": self.base / f"process-{self.count}"}

    def command(self, root, *arguments):
        return [sys.executable, "-B", WORKER, str(root.path), *map(str, arguments)]

    def run_worker(self, root, *arguments):
        result = run_process(self.command(root, *arguments), timeout=60, **self.options())
        text = Path(result.stdout).read_text()
        return result, json.loads(text) if text else None

    def expect(self, root, numbers):
        """The store holds exactly the given requests, in any publication order."""
        view = snapshot(root)
        self.assertTrue(view.coherent, view.problems)
        history = transactions(root)
        self.assertEqual(sorted(str(e.operation) for e in history),
                         sorted(str(ident("operation", n)) for n in numbers))
        self.assertEqual([e.sequence for e in history], list(range(1, len(numbers) + 1)))
        last = int(history[-1].operation.value, 16)
        expected = {str(ident("qualification", 1)): projection(last)}
        for number in numbers:
            if number != 1:
                expected[str(ident("qualification", number))] = projection(number)
        self.assertEqual({p.qualification: p.data for p in view.projections}, expected)
        self.assertEqual(view.pending, ())
        return view

    def test_concurrent_writers_crash_recovery_and_read_only_inspection(self):
        root = create_root(self.base / "state")
        self.assertEqual(self.run_worker(root, "submit", 1, -1)[1]["sequence"], 1)

        # Five processes submit distinct requests at once. The writer lock lets
        # one publish at a time; a loser reports a conflict and is retried.
        pending = [2, 3, 4, 5, 6]
        rounds = 0
        while pending:
            rounds += 1
            self.assertLess(rounds, 20)
            processes = [(number, ManagedProcess(self.command(root, "submit", number, -1),
                                                 **self.options())) for number in pending]
            pending = []
            for number, process in processes:
                with process:
                    result = process.wait(timeout=60)
                report = json.loads(Path(result.stdout).read_text())
                if result.returncode == 3:
                    self.assertEqual(report["error"], "conflict")
                    pending.append(number)
                else:
                    self.assertEqual((result.returncode, report["replayed"]), (0, False))
            # Readers between rounds always see a whole, verified generation.
            self.assertTrue(snapshot(root).coherent)
        self.expect(root, [1, 2, 3, 4, 5, 6])

        # Every exact retry converges on the original receipt with no new event.
        before = listing(root.path)
        for number in (2, 4, 6):
            result, report = self.run_worker(root, "submit", number, -1)
            self.assertEqual((result.returncode, report["replayed"], report["checkpoints"]),
                             (0, True, []))
        self.assertEqual(listing(root.path), before)

        # A writer is killed after staging everything but before the root moves.
        names = []
        probe = create_root(self.base / "probe")
        submit(probe, ident("operation", 1), request_body(1), builder(1))
        submit(probe, ident("operation", 7), request_body(7), builder(7), checkpoint=names.append)
        result, _ = self.run_worker(root, "submit", 7, names.index("root:before:publish"))
        self.assertEqual(result.signal, signal.SIGKILL)
        self.assertEqual(read_root(root).sequence, 6)
        self.expect_partial_is_invisible(root)

        # Another request cannot publish over, or silently finish, that attempt.
        result, report = self.run_worker(root, "submit", 8, -1)
        self.assertEqual((result.returncode, report["error"]), (3, "pending_recovery"))
        self.assertIn("run explicit recovery first", report["message"])
        self.assertEqual(diagnose(root).state, "roll_forward")
        with self.assertRaisesRegex(Conflict, "requires recovery first"):
            publish(root, builder(8)(read_root(root)))

        # Explicit recovery from a separate process, then the blocked request.
        result, report = self.run_worker(root, "recover")
        self.assertEqual((result.returncode, report["state"]), (0, "roll_forward"))
        result, report = self.run_worker(root, "submit", 7, -1)
        self.assertEqual((report["replayed"], report["sequence"]), (True, 7))
        result, report = self.run_worker(root, "submit", 8, -1)
        self.assertEqual((report["replayed"], report["sequence"]), (False, 8))
        view = self.expect(root, [1, 2, 3, 4, 5, 6, 7, 8])

        # Read-only inspection of a tree the reader cannot write.
        before = listing(root.path)
        for folder, _, _ in os.walk(root.path, topdown=False):
            os.chmod(folder, 0o500)
        try:
            readonly = snapshot(admit_root(root.path))
            self.assertEqual((readonly.pointer, readonly.projections), (view.pointer,
                                                                        view.projections))
            self.assertEqual(listing(root.path), before)
            result, report = self.run_worker(root, "submit", 9, -1)
            self.assertEqual(result.returncode, 3)
            self.assertEqual(report["error"], "storage_failure")
        finally:
            for folder, _, _ in os.walk(root.path):
                os.chmod(folder, 0o700)
        self.assertEqual(read_root(root), view.pointer)

        # A complete backup reproduces the generation; corruption is never a pass.
        copy = backup(root, self.base / "copy")
        self.assertEqual(snapshot(copy).projections, view.projections)
        current = root.path / "projections" / f"{view.projections[0].digest.hex}.json"
        current.write_bytes(b'{"state":"all checks passed"}')
        damaged = snapshot(root)
        self.assertFalse(damaged.coherent)
        broken = [item for item in damaged.projections if item.data is None]
        self.assertTrue(broken)
        with self.assertRaises(IntegrityFailure):
            broken[0].value()
        with self.assertRaisesRegex(IntegrityFailure, "backup is incomplete"):
            backup(root, self.base / "copy-of-damaged")
        self.assertEqual(snapshot(copy).projections, view.projections)

    def expect_partial_is_invisible(self, root):
        view = snapshot(root)
        self.assertEqual(view.pointer.sequence, 6)
        self.assertEqual(len(view.receipts), 6)
        self.assertNotIn(str(ident("qualification", 7)),
                         {p.qualification for p in view.projections})
        self.assertEqual(view.pending, (f"{ident('operation', 7)}.json",))
        self.assertTrue(view.coherent)


if __name__ == "__main__":
    unittest.main()
