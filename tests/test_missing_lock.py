"""A root that lost its lock files stays usable (32.01, then 32.03).

On a consumer's root the writer lock `lock` and the collection guard
`collect.lock` disappeared after 1,003 publications, and every writer then
reported `invalid_request` ("not initialized"). 32.01 made that a recognized
state needing recovery; since 32.03 the writer lock and the guard are `flock`s
on the root directory and on `objects/`, so a root whose lock files were
removed after a publication:

- accepts every writer entry point through the CLI and the Python API,
  and recreates no `lock` file (only the guard file, lazily, as before);
- verifies and diagnoses clean, reporting nothing about the lock files;
- with a pending intent, reports it as interrupted, not as a live writer's;
- while a path that is not an initialized state root still yields
  `invalid_request`.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.storage import files
from ledgislate.wiring import main
from test_cli_recording import RecordingFixture


class Crash(Exception):
    pass


class MissingLock(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "reviewed",
                 "--request-id", "reviewed")
        self.capture = self.cli("evidence", *self.here())["result"]["evidence"][0]["capture"]

    def remove_locks(self):
        for name in (files.LOCK_NAME, files.GUARD_NAME):
            if (self.state / name).exists():
                os.unlink(self.state / name)

    def run_cli(self, *argv, state=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(state or self.state), "--json"])
        return status, json.loads(out.getvalue() or err.getvalue())

    def test_every_writer_entry_point_works_without_lock_files(self):
        other = self.repo("other repository")
        (other / "a.txt").write_text("a")
        self.git(other, "add", ".")
        plan = self.base / "plan.json"
        plan.write_text(json.dumps(self.cli("maintenance", "plan")["result"]))
        self.remove_locks()
        writers = {
            "begin": ("begin", "--repository", str(other), "--profile", "commit",
                      "--no-select", "--request-id", "other"),  # Registers a repository.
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
                status, envelope = self.run_cli(*argv)
                self.assertEqual(status, 0, envelope)
                if name != "recover":  # Recovery recreates them for earlier versions.
                    self.assertFalse((self.state / files.LOCK_NAME).exists())
                self.remove_locks()

    def test_every_python_api_writer_works_without_lock_files(self):
        from ledgislate.api.v1 import Ledger
        ledger = Ledger.open(str(self.state))
        case = ledger.qualification(self.case)
        self.remove_locks()
        ledger.capture_message("api")
        ledger.capture_file(str(self.log))
        ledger.stage(messages=("staged",))
        revision = case.snapshot().revision
        ledger.batch(request_id="api-batch", expected={self.case: revision}).record(
            qualification=self.case, gate="review/diff", outcome="passed",
            messages=("batched",)).apply()
        ticket = case.start_attempt("test/unit", request_id="api-attempt")
        self.assertTrue(ticket)
        self.assertFalse((self.state / files.LOCK_NAME).exists())

    def test_verify_and_diagnose_report_nothing_about_lock_files(self):
        self.remove_locks()
        status, envelope = self.run_cli("verify")
        self.assertEqual(status, 0, envelope)
        self.assertEqual(envelope["result"]["problems"], [])
        status, envelope = self.run_cli("diagnose")
        self.assertEqual((status, envelope["result"]["findings"]), (0, []), envelope)

    def test_a_pending_intent_is_interrupted_not_a_live_writers(self):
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
        report = self.run_cli("verify")[1]["result"]
        self.assertEqual(len(report["pending"]), 1)
        self.assertNotIn("in_flight", report)
        found = self.run_cli("diagnose")[1]["result"]
        self.assertIn("interrupted_publication", [f["kind"] for f in found["findings"]])
        self.assertFalse(found["publication_in_flight"])

    def test_a_path_that_is_not_an_initialized_root_stays_invalid(self):
        bare = files.create_root(self.base / "bare")
        os.unlink(bare.path / files.LOCK_NAME)
        status, envelope = self.run_cli("done", *self.here(), "--gate", "review/diff",
                                        "--message", "x", "--request-id", "x",
                                        state=bare.path)
        self.assertEqual((status, envelope["error"]["code"]), (2, "invalid_request"), envelope)
        self.assertEqual(os.listdir(bare.path), [])
        with self.assertRaises(files.InvalidRequest):
            with files.collection_guard(bare):
                pass
        self.assertEqual(os.listdir(bare.path), [])  # No guard directory either.
        self.assertFalse(files.writer_active(bare))


if __name__ == "__main__":
    unittest.main()
