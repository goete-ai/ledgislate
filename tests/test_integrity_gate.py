"""G17.1: integrity and local maintenance workflows, through the public boundary.

Every command runs as a real `ledgislate` process (the installed build when
the gate runs from a wheel) against a real repository and state root holding
message, file and directory evidence, a reset barrier and a prepared action:

1. verify and diagnose inspect without changing a byte;
2. backup, restore to a new path and explicit rebind preserve the accounting,
   record the restore and withdraw stale permission;
3. full and metadata-only export/import keep identities and state omissions;
4. corrupted and incomplete controls are detected and refused, never
   repaired by guesswork: a damaged payload, a missing capture record, a
   truncated archive, an incomplete backup and an interrupted publication
   (the one recognized state recovery finishes);
5. across every resulting state root, no workflow invented a result or ran a
   check: results are exactly the source's and no execution is recorded.

Members' focused modules (17.01-17.04) run beside this one.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli.commands import operation_for
from ledgislate.domain.identity import canonical_json, parse_id
from ledgislate.storage.cases import transact
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture
from test_git_commit_wrapper import RUNTIME
from test_storage_files import listing


class Crash(Exception):
    pass


class MaintenanceWorkflows(RecordingFixture):
    def run_cli(self, state, *argv, expect=0):
        completed = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", *argv, "--state-root", str(state),
             "--json"], capture_output=True, text=True, timeout=120,
            env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(completed.returncode, expect, (argv, completed.stdout,
                                                        completed.stderr))
        return json.loads(completed.stdout or completed.stderr.strip().splitlines()[-1])

    def init(self, state):
        completed = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "init", "--state-root", str(state),
             "--json"], capture_output=True, text=True, timeout=120,
            env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def case_in(self, state):
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(state))).get(
            parse_id(self.case, "qualification"))

    def setUp(self):
        super().setUp()
        here = self.here()
        for argv in (("--gate", "review/diff", "--message", "reviewed", "--request-id", "r"),
                     ("--gate", "test/integration", "--directory", str(self.reports),
                      "--request-id", "i"),
                     ("--gate", "test/unit", "--file", str(self.log), "--request-id", "u")):
            self.run_cli(self.state, "done", *here, *argv)
        self.run_cli(self.state, "reset", *here, "--gate", "test/unit", "--reason",
                     "flaky runner", "--request-id", "reset")
        self.run_cli(self.state, "done", *here, "--gate", "test/unit", "--file",
                     str(self.log), "--request-id", "u2")
        self.run_cli(self.state, "action", "prepare", *here, "--action", "gate-action",
                     "--commit-args", json.dumps(["-m", "x"]), "--request-id", "prepare")

    def test_inspect_preserve_and_recover_without_inventing_proof(self):
        source = self.case_in(self.state)
        roots = {}
        # 1. Inspection is read-only.
        before = listing(self.state)
        self.assertTrue(self.run_cli(self.state, "verify", "--payloads")["result"]["ok"])
        found = self.run_cli(self.state, "diagnose", expect=1)["result"]
        self.assertEqual([f["kind"] for f in found["findings"]], ["unsettled_action"])
        self.assertEqual(listing(self.state), before)

        # 2. Backup, restore to a new path and explicit rebind.
        backup = self.base / "backup"
        made = self.run_cli(self.state, "backup", "--output", str(backup))["result"]
        self.assertTrue(made["integrity"]["complete"])
        restored = self.base / "restored"
        result = self.run_cli(restored, "restore", "--backup", str(backup))["result"]
        self.assertEqual(len(result["cancelled_preparations"]), 1)
        self.assertEqual(self.run_cli(restored, "check", *self.here(), expect=2)["error"][
            "code"], "conflict")  # Not rebound yet.
        self.run_cli(restored, "rebind", *self.here())
        self.assertTrue(self.run_cli(restored, "check", *self.here())["result"]["ready"])
        self.assertTrue(self.run_cli(restored, "verify", "--payloads")["result"]["ok"])
        copy = self.case_in(restored)
        self.assertEqual((copy.qualification.gates, copy.qualification.reset_events),
                         (source.qualification.gates, source.qualification.reset_events))
        self.assertEqual([p.state for p in copy.preparations], ["cancelled"])
        roots["restored"] = restored

        # 3. Full and metadata-only export/import.
        for scope in ("full", "metadata-only"):
            archive = self.base / f"{scope}.tar"
            options = ("--metadata-only",) if scope == "metadata-only" else ()
            exported = self.run_cli(self.state, "export", "--all", *options, "--output",
                                    str(archive))["result"]
            self.assertEqual(bool(exported["absent_payloads"]), scope == "metadata-only")
            target = self.base / f"imported-{scope}"
            self.init(target)
            imported = self.run_cli(target, "import", "--archive", str(archive))["result"]
            self.assertEqual(list(imported["imported"]), [self.case])
            report = self.run_cli(target, "verify", "--payloads")["result"]
            self.assertTrue(report["ok"], report["problems"])
            self.assertEqual(bool(report["declared_absent"]), scope == "metadata-only")
            roots[f"imported-{scope}"] = target

        # 4. Corrupted and incomplete controls are refused, never guessed at.
        damaged = self.base / "damaged"
        shutil.copytree(self.state, damaged)
        objects = sorted((damaged / "objects" / "sha256").iterdir())
        data = bytearray(objects[0].read_bytes())
        data[0] ^= 0x01
        objects[0].write_bytes(bytes(data))
        broken = self.run_cli(damaged, "verify", "--payloads", expect=1)["result"]
        self.assertIn(("corrupt", "object"), [(p["kind"], p["subject"])
                                              for p in broken["problems"]])
        self.assertTrue(any(f["kind"] == "integrity_corrupt" for f in self.run_cli(
            damaged, "diagnose", "--payloads", expect=1)["result"]["findings"]))
        refused = self.run_cli(damaged, "backup", "--output", str(self.base / "bad-backup"),
                               expect=3)["error"]
        self.assertEqual(refused["code"], "integrity_failure")
        self.assertFalse((self.base / "bad-backup").exists())
        # Rebuild touches only the projection map: it claims no repair of the payload.
        before = listing(damaged)
        self.assertFalse(self.run_cli(damaged, "rebuild")["result"]["changed"])
        self.assertEqual(listing(damaged), before)
        incomplete = self.base / "incomplete"
        shutil.copytree(self.state, incomplete)
        os.unlink(next((incomplete / "staging").iterdir()))
        self.assertIn(("missing", "capture"), [(p["kind"], p["subject"]) for p in self.run_cli(
            incomplete, "verify", expect=1)["result"]["problems"]])
        truncated = self.base / "truncated.tar"
        truncated.write_bytes((self.base / "full.tar").read_bytes()[:4096])
        fresh = self.base / "fresh"
        self.init(fresh)
        before = listing(fresh)
        self.assertFalse(self.run_cli(fresh, "import", "--archive", str(truncated),
                                      expect=2)["ok"])
        self.assertEqual(listing(fresh), before)
        partial = self.base / "partial-backup"
        shutil.copytree(backup, partial)
        os.unlink(next((partial / "objects" / "sha256").iterdir()))
        self.run_cli(self.base / "from-partial", "restore", "--backup", str(partial), expect=3)
        self.assertFalse((self.base / "from-partial").exists())
        live = self.base / "live"
        shutil.copytree(self.state, live)
        self.run_cli(self.base / "from-live", "restore", "--backup", str(live), expect=2)
        # An interrupted publication is the recognized state recovery finishes.
        interrupted = self.base / "interrupted"
        shutil.copytree(self.state, interrupted)
        ledger = FileLedger()
        root = ledger.admit_root(str(interrupted))

        def checkpoint(name):
            if name == "root:before:file-sync":
                raise Crash(name)

        with self.assertRaises(Crash):
            transact(root, operation_for("gate-interrupted"), canonical_json({"gate": 1}),
                     lambda book: book.__class__(book.cases, ()), checkpoint=checkpoint)
        finding = self.run_cli(interrupted, "diagnose", expect=1)["result"]["findings"][0]
        self.assertEqual((finding["kind"], finding["recognized"]),
                         ("interrupted_publication", True))
        self.assertEqual(self.run_cli(interrupted, "recover")["result"]["publication"]["state"],
                         "roll_forward")
        self.assertTrue(self.run_cli(interrupted, "verify", "--payloads")["result"]["ok"])
        roots["interrupted"] = interrupted

        # 5. No workflow invented a result or ran a check.
        for label, state in roots.items():
            with self.subTest(label):
                case = self.case_in(state)
                self.assertEqual(case.qualification.results, source.qualification.results)
                self.assertEqual(case.evidence, source.evidence)
                self.assertEqual(case.executions, ())
        self.assertEqual(self.case_in(self.state), source)  # The source is untouched.


if __name__ == "__main__":
    unittest.main()
