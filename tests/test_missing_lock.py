"""A missing lock on an initialized root is a recoverable storage state (32.01).

On a consumer's root the writer lock `lock` and the collection guard
`collect.lock` disappeared after 1,003 publications, and every writer then
reported `invalid_request` ("not initialized") with the usage exit code. Now,
on a root whose lock files were removed after a publication:

- every writer entry point returns `needs_recovery` (exit 3) whose envelope
  names the state (`missing_lock`) and the exact repair command, and leaves
  the root unchanged: no capture, no guard, no lock is created;
- the Python API raises the same typed error;
- `verify` reports a `missing` problem with subject `lock`, and `diagnose` a
  recognized `missing_lock` finding with `repair: recover`, with and without
  a pending intent, taking no lock; a pending intent is never called a live
  writer's;
- a path that is not an initialized state root still yields
  `invalid_request`.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import NeedsRecovery, StorageFailure
from ledgislate.storage import files
from ledgislate.wiring import main
from test_cli_recording import RecordingFixture


class Crash(Exception):
    pass


def tree(state: Path) -> dict:
    """Every path under the root with its type, size and modification time."""
    return {p.relative_to(state).as_posix(): (p.is_dir(), p.lstat().st_size,
                                              p.lstat().st_mtime_ns)
            for p in sorted(state.rglob("*"))}


class MissingLock(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "reviewed",
                 "--request-id", "reviewed")
        self.capture = self.cli("evidence", *self.here())["result"]["evidence"][0]["capture"]

    def remove_locks(self):
        os.unlink(self.state / files.LOCK_NAME)
        guard = self.state / files.GUARD_NAME
        if guard.exists():
            os.unlink(guard)

    def run_cli(self, *argv, state=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(state or self.state), "--json"])
        return status, json.loads(out.getvalue() or err.getvalue())

    def assert_needs_recovery(self, status, envelope):
        self.assertEqual(status, 3, envelope)
        self.assertFalse(envelope["ok"])
        error = envelope["error"]
        self.assertEqual((error["code"], error["state"]), ("needs_recovery", "missing_lock"))
        self.assertEqual(error["repair"], f"ledgislate recover --state-root '{self.state}'")
        self.assertIn(error["repair"], error["message"])
        # Nothing is published; a command that had named its request says the
        # outcome is unknown, as after any failure, and a retry is exact.
        self.assertNotEqual((envelope["publication"] or {}).get("state"), "published")

    def test_every_writer_entry_point_refuses_typed_and_changes_nothing(self):
        other = self.repo("other repository")
        (other / "a.txt").write_text("a")
        self.git(other, "add", ".")
        plan = self.base / "plan.json"
        plan.write_text(json.dumps(self.cli("maintenance", "plan")["result"]))
        self.remove_locks()
        before = tree(self.state)
        writers = {
            "begin": ("begin", "--repository", str(other), "--profile", "commit",
                      "--request-id", "other"),  # Also registers a repository.
            "done": ("done", *self.here(), "--gate", "review/diff", "--message", "again",
                     "--request-id", "again"),
            "done --file": ("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                            "--request-id", "unit"),
            "retention pin": ("retention", "pin", "--capture", self.capture,
                              "--reason", "keep"),
            "hooks install": ("hooks", "install", *self.here(), "--scope", "common",
                              "--hook", "pre-commit"),
            "recover": ("recover",),
            "rebuild": ("rebuild",),
            "maintenance apply": ("maintenance", "apply", "--plan", str(plan)),
        }
        for name, argv in writers.items():
            with self.subTest(name):
                self.assert_needs_recovery(*self.run_cli(*argv))
                self.assertEqual(tree(self.state), before)  # Nothing created or changed.

    def test_every_python_api_writer_raises_the_same_typed_error(self):
        from ledgislate.api.v1 import Ledger
        ledger = Ledger.open(str(self.state))
        case = ledger.qualification(self.case)
        snapshot = case.snapshot()
        result = snapshot.gate("review/diff").selected
        revision = snapshot.revision
        expected = {self.case: revision}
        self.remove_locks()
        before = tree(self.state)
        writers = {
            "capture_message": lambda: ledger.capture_message("api"),
            "capture_file": lambda: ledger.capture_file(str(self.log)),
            "stage": lambda: ledger.stage(messages=("staged",)),
            "batch record": lambda: ledger.batch(request_id="api-batch", expected=expected).record(
                qualification=self.case, gate="review/diff", outcome="passed",
                messages=("batched",)).apply(),
            "batch reset": lambda: ledger.batch(request_id="api-reset", expected=expected).reset(
                qualification=self.case, gates=["review/diff"], reason="again").apply(),
            "withdraw": lambda: ledger.withdraw(self.capture, reason="wrong log",
                                                request_id="api-withdraw", expected=expected),
            "close": lambda: case.close(reason="done", request_id="api-close"),
            "start_attempt": lambda: case.start_attempt("test/unit",
                                                        request_id="api-attempt"),
            "select_result": lambda: case.select_result(result, request_id="api-select",
                                                        expected_revision=revision),
        }
        for name, write in writers.items():
            with self.subTest(name):
                with self.assertRaises(StorageFailure) as caught:
                    write()
                error = caught.exception
                self.assertIsInstance(error, NeedsRecovery)
                self.assertEqual((error.code, error.state, error.repair),
                                 ("needs_recovery", "missing_lock",
                                  f"ledgislate recover --state-root '{self.state}'"))
                self.assertEqual(tree(self.state), before)

    def inspect_without_locking(self, command):
        calls = []
        real = files.FileOps.flock
        with mock.patch.object(files.FileOps, "flock",
                               staticmethod(lambda *a: calls.append(a) or real(*a))):
            status, envelope = self.run_cli(command)
        self.assertEqual(calls, [])  # Named without taking any lock.
        self.assertEqual(status, 1, envelope)
        return envelope["result"]

    def test_verify_and_diagnose_name_the_state_without_a_pending_intent(self):
        self.remove_locks()
        before = tree(self.state)
        report = self.inspect_without_locking("verify")
        self.assertIn({"kind": "missing", "subject": "lock", "name": "lock",
                       "detail": "the writer lock is missing, so every writer refuses; run: "
                                 f"ledgislate recover --state-root '{self.state}'"},
                      report["problems"])
        self.assertEqual(report["pending"], [])
        found = self.inspect_without_locking("diagnose")
        locks = [f for f in found["findings"] if f["kind"] == "missing_lock"]
        self.assertEqual([(f["subject"], f["recognized"], f["repair"]) for f in locks],
                         [("lock", True, "ledgislate recover")])
        self.assertFalse(any(f["kind"].startswith("integrity_") for f in found["findings"]))
        self.assertFalse(found["publication_in_flight"])
        self.assertEqual(tree(self.state), before)

    def test_a_pending_intent_is_not_called_a_live_writers(self):
        from ledgislate.cli.commands import operation_for
        from ledgislate.domain.identity import canonical_json
        from ledgislate.storage.cases import transact
        root = files.admit_root(self.state)

        def checkpoint(name):
            if name == "root:before:file-sync":
                raise Crash(name)

        with self.assertRaises(Crash):
            transact(root, operation_for("half-done"), canonical_json({"half": True}),
                     lambda book: book.__class__(book.cases, ()), checkpoint=checkpoint)
        self.remove_locks()
        report = self.inspect_without_locking("verify")
        self.assertEqual(len(report["pending"]), 1)
        self.assertNotIn("in_flight", report)
        self.assertIn("lock", [p["subject"] for p in report["problems"]])
        found = self.inspect_without_locking("diagnose")
        kinds = [f["kind"] for f in found["findings"]]
        self.assertIn("missing_lock", kinds)
        self.assertIn("interrupted_publication", kinds)
        self.assertFalse(found["publication_in_flight"])

    def test_a_path_that_is_not_an_initialized_root_stays_invalid(self):
        bare = files.create_root(self.base / "bare")
        os.unlink(bare.path / files.LOCK_NAME)
        status, envelope = self.run_cli("done", *self.here(), "--gate", "review/diff",
                                        "--message", "x", "--request-id", "x",
                                        state=bare.path)
        self.assertEqual((status, envelope["error"]["code"]), (2, "invalid_request"), envelope)
        self.assertNotIn("repair", envelope["error"])
        self.assertEqual(os.listdir(bare.path), [])
        with self.assertRaises(files.InvalidRequest):
            with files.collection_guard(bare):
                pass
        self.assertFalse(files.writer_active(bare))

    def test_a_present_lock_works_as_before(self):
        status, envelope = self.run_cli("verify")
        self.assertEqual(status, 0, envelope)
        self.assertNotIn("lock", [p["subject"] for p in envelope["result"]["problems"]])
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "again",
                 "--request-id", "again")


if __name__ == "__main__":
    unittest.main()
