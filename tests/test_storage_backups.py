"""Task 17.04: consistent backups, verified restores and explicit rebinding.

A real state root (file, message and directory evidence, a reset barrier, a
pack and an active preparation) is backed up through the public CLI while
writers publish and collection waits, then restored to a new path:

- the restored case keeps exactly its epochs, reset barriers, results and
  receipts;
- the restore is recorded, the stale preparation is cancelled, and repository
  paths need an explicit rebind;
- a pending publication is recorded, never copied;
- an object removed during the copy fails the backup cleanly;
- live directory copies, tampered, incomplete or extended backups and
  existing destinations are refused, with missing and inconsistent objects
  detected.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli.commands import operation_for
from ledgislate.domain.errors import Conflict, IntegrityFailure
from ledgislate.domain.identity import canonical_json, parse_id
from ledgislate.storage.backups import create_backup
from ledgislate.storage.cases import transact
from ledgislate.storage.evidence import read_capture_metadata
from ledgislate.storage.files import collection_guard
from ledgislate.wiring import FileLedger, main
from test_cli_recording import RecordingFixture


class Crash(Exception):
    pass


class BackupFixture(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "reviewed",
                 "--request-id", "review")
        self.cli("done", *self.here(), "--gate", "test/integration", "--directory",
                 str(self.reports), "--request-id", "reports")
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "unit")
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "flaky runner",
                 "--request-id", "reset-unit")
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "unit-again")
        ledger, root = self.ledger()
        unit = self.capture_object("test/unit")
        self.cli("retention", "pack", "--object", str(unit), "--request-id", "pack")
        self.cli("action", "prepare", *self.here(), "--action", "before-backup",
                 "--commit-args", json.dumps(["-m", "x"]), "--request-id", "prepare")

    def ledger(self, state=None):
        ledger = FileLedger()
        return ledger, ledger.admit_root(str(state or self.state))

    def case_at(self, state):
        ledger, root = self.ledger(state)
        return ledger.load_cases(root).get(parse_id(self.case, "qualification"))

    def capture_object(self, gate):
        ledger, root = self.ledger()
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        selected = {g.id: g.selected for g in case.qualification.gates}[gate]
        capture = next(r for r in case.evidence if r.result_id == selected).evidence[0].capture
        return read_capture_metadata(root, parse_id(capture, "capture")).object

    def at(self, state, *argv, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(state), "--json"])
        if expect is not None:
            self.assertEqual(status, expect, (argv, out.getvalue(), err.getvalue()))
        return json.loads(out.getvalue() or err.getvalue())

    def backup(self, name="backup"):
        path = self.base / name
        return path, self.cli("backup", "--output", str(path))["result"]

    def restore(self, backup, name="restored", expect=0):
        target = self.base / name
        return target, self.at(target, "restore", "--backup", str(backup), expect=expect)


class RoundTrip(BackupFixture):
    def test_restore_keeps_epochs_records_itself_and_cancels_stale_permission(self):
        backup, made = self.backup()
        self.assertEqual(made["source"]["generation"],
                         json.loads((self.state / "root.json").read_text())["generation"])
        self.assertTrue(made["integrity"]["complete"])
        self.assertIn("holds", made["excluded"])
        self.assertTrue((backup / "BACKUP.json").exists())
        target, restored = self.restore(backup)
        result = restored["result"]
        self.assertEqual(len(result["cancelled_preparations"]), 1)
        self.assertTrue(result["rebind_required"])
        source, copy = self.case_at(self.state), self.case_at(target)
        # Epochs, reset barriers, results and evidence are exactly as backed up.
        self.assertEqual(copy.qualification.gates, source.qualification.gates)
        self.assertEqual(copy.qualification.reset_events, source.qualification.reset_events)
        self.assertEqual(copy.qualification.results, source.qualification.results)
        self.assertEqual(copy.evidence, source.evidence)
        self.assertEqual({g.id: g.epoch for g in copy.qualification.gates}["test/unit"], 1)
        # The stale preparation no longer grants permission.
        self.assertEqual([p.state for p in source.preparations], ["active"])
        self.assertEqual([(p.state, p.reason[:22]) for p in copy.preparations],
                         [("cancelled", "restored from a backup")])
        # Every backed-up transaction is byte-identical; the restore is one more.
        names = sorted(p.name for p in (self.state / "transactions").iterdir())
        for name in names:
            self.assertEqual((target / "transactions" / name).read_bytes(),
                             (self.state / "transactions" / name).read_bytes())
        self.assertEqual(len(list((target / "transactions").iterdir())), len(names) + 1)
        report = self.at(target, "verify", "--payloads")["result"]
        self.assertTrue(report["ok"], report["problems"])
        # Repository paths need an explicit rebind; --qualification reads work meanwhile.
        refused = self.at(target, "check", *self.here(), expect=2)["error"]
        self.assertIn("rebound explicitly", refused["message"])
        self.assertTrue(self.at(target, "check", "--qualification", self.case)["result"]["ready"])
        rebound = self.at(target, "rebind", *self.here())["result"]
        self.assertEqual(rebound["remaining"], [])
        self.assertTrue(self.at(target, "check", *self.here())["result"]["ready"])
        verify = self.at(target, "action", "verify", *self.here(), "--action",
                         "before-backup", expect=1)["result"]
        self.assertIn("cancelled", verify["problems"])

    def test_a_pending_publication_is_recorded_not_copied(self):
        ledger, root = self.ledger()

        def checkpoint(name):
            if name == "root:before:file-sync":
                raise Crash(name)

        with self.assertRaises(Crash):
            transact(root, operation_for("half-done"), canonical_json({"half": True}),
                     lambda book: book.__class__(book.cases, ()), checkpoint=checkpoint)
        backup, made = self.backup()
        self.assertEqual(made["pending_at_backup"]["publication"], "roll_forward")
        self.assertEqual(len(made["pending_at_backup"]["intents"]), 1)
        self.assertFalse(any((backup / "pending").iterdir())
                         if (backup / "pending").exists() else False)
        target, restored = self.restore(backup)
        self.assertEqual(restored["result"]["pending_at_backup"]["publication"], "roll_forward")
        kinds = {f["kind"] for f in self.at(target, "diagnose", expect=None)["result"][
            "findings"]}
        self.assertNotIn("interrupted_publication", kinds)
        self.assertFalse(any((target / "pending").iterdir())
                         if (target / "pending").exists() else False)


class Concurrency(BackupFixture):
    def paused(self, point):
        reached, release, box = threading.Event(), threading.Event(), {}

        def checkpoint(name):
            if name == point:
                reached.set()
                release.wait(30)

        def run():
            try:
                ledger, root = self.ledger()
                box["result"] = create_backup(root, self.base / "concurrent", now=1,
                                              checkpoint=checkpoint)
            except BaseException as error:
                box["error"] = error

        thread = threading.Thread(target=run)
        thread.start()
        self.assertTrue(reached.wait(30))
        return thread, release, box

    def test_writers_continue_and_the_backup_keeps_its_generation(self):
        head = json.loads((self.state / "root.json").read_text())["generation"]
        before = self.case_at(self.state)
        thread, release, box = self.paused("after:generation")
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "written meanwhile",
                 "--request-id", "meanwhile")
        self.assertNotEqual(json.loads((self.state / "root.json").read_text())["generation"],
                            head)
        release.set()
        thread.join(30)
        self.assertNotIn("error", box)
        self.assertEqual(box["result"]["source"]["generation"], head)
        target, _ = self.restore(self.base / "concurrent")
        copy = self.case_at(target)
        # Exactly the backed-up generation: the later publication is not in it.
        self.assertEqual((copy.qualification.results, copy.evidence),
                         (before.qualification.results, before.evidence))
        self.assertNotEqual(self.case_at(self.state).evidence, before.evidence)
        self.assertTrue(self.at(target, "verify", "--payloads")["result"]["ok"])

    def test_collection_waits_for_a_running_backup(self):
        thread, release, box = self.paused("after:objects")
        ledger, root = self.ledger()
        with self.assertRaises(Conflict):  # Maintenance takes the guard exclusively.
            with collection_guard(root, exclusive=True, timeout=0.3):
                pass
        release.set()
        thread.join(30)
        self.assertNotIn("error", box)
        with collection_guard(root, exclusive=True, timeout=5):
            pass  # Free again once the backup is done.

    def test_an_object_removed_during_the_copy_fails_the_backup_cleanly(self):
        unit = self.capture_object("review/diff")
        thread, release, box = self.paused("after:generation")
        os.unlink(self.state / "objects" / "sha256" / unit.hex)  # A deletion that ignores the guard.
        release.set()
        thread.join(30)
        self.assertIsInstance(box.get("error"), IntegrityFailure)
        self.assertIn("missing", str(box["error"]))
        self.assertFalse((self.base / "concurrent").exists())  # No partial copy remains.


class Refusals(BackupFixture):
    def assert_refused(self, backup, text, name):
        target = self.base / name
        found = self.at(target, "restore", "--backup", str(backup), expect=None)
        self.assertFalse(found["ok"], found)
        self.assertIn(text, found["error"]["message"])
        self.assertFalse(target.exists())

    def test_live_copies_and_damaged_backups_are_refused(self):
        live = self.base / "live copy"
        shutil.copytree(self.state, live)
        self.assert_refused(live, "not a coherent backup", "from-live")
        backup, _ = self.backup()
        manifest = json.loads((backup / "BACKUP.json").read_text())
        some = next(n for n in manifest["inventory"] if n.startswith("objects/"))
        cases = {}
        tampered = self.base / "tampered"
        shutil.copytree(backup, tampered)
        data = bytearray((tampered / some).read_bytes())
        data[len(data) // 2] ^= 0x01
        (tampered / some).write_bytes(bytes(data))
        cases["tampered"] = (tampered, "differs from its inventory")
        extended = self.base / "extended"
        shutil.copytree(backup, extended)
        (extended / "staging" / "cap_ffffffffffffffffffffffffffffffff.json").write_bytes(b"{}")
        cases["extended"] = (extended, "unlisted")
        incomplete = self.base / "incomplete"
        shutil.copytree(backup, incomplete)
        os.unlink(incomplete / some)
        cases["incomplete"] = (incomplete, "missing")
        # Consistently re-inventoried but missing an object: integrity checking finds it.
        forged = self.base / "forged"
        shutil.copytree(backup, forged)
        os.unlink(forged / some)
        forged_manifest = {**manifest, "inventory": {
            k: v for k, v in manifest["inventory"].items() if k != some}}
        (forged / "BACKUP.json").write_bytes(canonical_json(forged_manifest))
        cases["forged"] = (forged, "does not verify")
        for label, (path, text) in cases.items():
            with self.subTest(label):
                self.assert_refused(path, text, "restored-" + label)
        target, _ = self.restore(backup)
        existing = self.at(target, "restore", "--backup", str(backup), expect=None)
        self.assertFalse(existing["ok"])
        self.assertIn("already exists", existing["error"]["message"])

    def test_rebinding_is_explicit_and_refuses_strangers(self):
        backup, _ = self.backup()
        target, _ = self.restore(backup)
        other = self.base / "other repo"
        other.mkdir()
        self.git(other, "init", "-q")
        stranger = self.at(target, "rebind", "--repository", str(other), expect=2)["error"]
        self.assertIn("registers as a new repository", stranger["message"])
        # A new repository registers as new; only restored ones need rebinding.
        (other / "f").write_text("x")
        self.git(other, "add", "f")
        self.at(target, "begin", "--repository", str(other), "--profile", "commit",
                "--request-id", "new-repo")
        # A moved repository needs --relocate with its restored identity.
        moved = self.base / "moved repo"
        shutil.move(str(self.repo_path), str(moved))
        refused = self.at(target, "rebind", "--repository", str(moved), expect=2)["error"]
        self.assertIn("relocate", refused["message"])
        marker = json.loads((target / "restored.json").read_text())
        relocated = self.at(target, "rebind", "--repository", str(moved), "--relocate",
                            marker["repositories"][0])["result"]
        self.assertTrue(relocated["relocated"])


if __name__ == "__main__":
    unittest.main()
