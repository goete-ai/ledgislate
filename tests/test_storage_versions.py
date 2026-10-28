"""Storage format admission, the upgrade engine and complete backups.

Only format 1 is shipped, so there is no product migration to run. The engine
is exercised with two test-only steps defined in tests/storage_worker.py that
build and then rewrite a derived index; kills are real SIGKILLs of a child.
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

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest
from ledgislate.domain.identity import canonical_json, digest_bytes
from ledgislate.domain.records import Envelope, Record, RecordRef
from ledgislate.storage.files import admit_root, create_root
from ledgislate.storage.format import (CURRENT, OLDEST_SUPPORTED, UnsupportedVersion,
                                       admit_version, storage_version)
from ledgislate.storage.publication import Batch, load, publish, read_root, stage_object
from ledgislate.storage.recovery import diagnose, submit
from ledgislate.storage.snapshots import snapshot, transactions
from ledgislate.storage.versions import (STEPS, Step, UpgradeReceipt, backup, preview_upgrade,
                                         upgrade)
from storage_worker import builder, ident, projection, request_body, test_steps
from test_storage_files import listing
from tools.checks.process import run_process

WORKER = str(Path(__file__).resolve().parent / "storage_worker.py")
QUAL_1 = str(ident("qualification", 1))


def authority(root):
    """Every authoritative file's bytes, independent of the engine's digest."""
    rows = {}
    for folder in ("transactions", "generations", "projections", "policy", "objects/sha256"):
        directory = root.path / folder
        for name in sorted(os.listdir(directory)) if directory.is_dir() else ():
            rows[f"{folder}/{name}"] = (directory / name).read_bytes()
    rows["root.json"] = (root.path / "root.json").read_bytes()
    return rows


class Store(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-versions-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.count = 0

    def store(self, generations=2):
        """The oldest supported fixture: a format 1 root with no format marker."""
        self.count += 1
        root = create_root(self.base / f"state-{self.count}")
        head = None
        for number in range(1, generations + 1):
            head = submit(root, ident("operation", number), request_body(number),
                          builder(number)).pointer
        evidence = stage_object(root, b"unit log", token="stage")
        record = Record("result", str(ident("result", 9)), {"outcome": "passed", "epoch": 0},
                        (RecordRef("object", str(evidence), evidence),))
        number = generations + 1
        publish(root, Batch(Envelope(number, ident("operation", 50), digest_bytes(b"r"),
                                     ident("generation", 50), head.generation, head.transaction,
                                     (record,))))
        self.assertFalse((root.path / "format.json").exists())
        return root

    def worker(self, *arguments):
        self.count += 1
        return run_process([sys.executable, "-B", WORKER, *map(str, arguments)], timeout=60,
                           cwd=self.base, output_dir=self.base / f"process-{self.count}")

    def mark(self, root, value):
        (root.path / "format.json").write_bytes(canonical_json(value))


class Admission(Store):
    def test_shipped_formats_and_the_entries_declaration(self):
        # Format 2 (31.02) declares case history entries; its step changes no file.
        self.assertEqual((OLDEST_SUPPORTED, CURRENT), (1, 2))
        self.assertEqual([(s.source, s.target) for s in STEPS], [(1, 2)])
        root = self.store()
        self.assertEqual((storage_version(root), admit_version(root)), (1, 1))
        self.mark(root, {"schema": 1, "storage": 1})
        self.assertEqual(admit_version(root), 1)
        self.assertEqual([step[:2] for step in preview_upgrade(root).steps], [(1, 2)])
        before = {row[0]: row for row in listing(root.path) if row[0] != "format.json"}
        self.assertEqual(upgrade(root, ident("operation", 70)), UpgradeReceipt(2, False))
        after = {row[0]: row for row in listing(root.path)}
        self.assertEqual({k: v for k, v in after.items() if k in before}, before)
        self.assertEqual(sorted(set(after) - set(before)),
                         ["collect.lock", "format.json", "upgrades", "upgrades/1-2.json"])
        self.assertEqual(upgrade(root, ident("operation", 70)), UpgradeReceipt(2, True))

    def test_newer_format_refuses_reads_and_writes_without_changing_anything(self):
        root = self.store()
        self.mark(root, {"schema": 1, "storage": 3})
        before = listing(root.path)
        calls = (lambda: read_root(root), lambda: load(root), lambda: snapshot(root),
                 lambda: transactions(root), lambda: diagnose(root) and read_root(root),
                 lambda: submit(root, ident("operation", 60), request_body(60), builder(60)),
                 lambda: stage_object(root, b"more", token="t"),
                 lambda: backup(root, self.base / "copy"),
                 lambda: upgrade(root, ident("operation", 70)))
        for index, call in enumerate(calls):
            with self.subTest(call=index):
                with self.assertRaisesRegex(UnsupportedVersion, "storage format 3") as caught:
                    call()
                self.assertEqual(caught.exception.code, "unsupported_capability")
        self.assertEqual(listing(root.path), before)
        self.assertFalse((self.base / "copy").exists())

    def test_malformed_format_markers_reject(self):
        root = self.store()
        for value in ({"schema": 2, "storage": 1}, {"storage": 1}, {"schema": 1, "storage": 0},
                      {"schema": 1, "storage": "1"}, {"schema": 1, "storage": 1, "extra": 0}, []):
            self.mark(root, value)
            with self.subTest(value=value):
                with self.assertRaises(InvalidRequest):
                    snapshot(root)
        (root.path / "format.json").write_bytes(b'{"schema": 1, "storage": 1}')
        with self.assertRaises(InvalidRequest):
            storage_version(root)
        with self.assertRaises(InvalidRequest):
            storage_version(root.path)


class Upgrades(Store):
    def test_preview_lists_steps_and_changes_nothing(self):
        root = self.store()
        before = listing(root.path)
        plan = preview_upgrade(root, target=3, steps=test_steps())
        self.assertEqual((plan.current, plan.target, plan.interrupted), (1, 3, None))
        self.assertEqual(plan.steps, ((1, 2, "add a derived operation index"),
                                      (2, 3, "rewrite the operation index")))
        self.assertEqual(listing(root.path), before)
        with self.assertRaisesRegex(UnsupportedVersion, "no upgrade from storage format 1"):
            preview_upgrade(root, target=2, steps=())
        with self.assertRaisesRegex(UnsupportedVersion, "no upgrade from storage format 2"):
            preview_upgrade(root, target=3, steps=test_steps()[:1])
        with self.assertRaises(InvalidRequest):
            preview_upgrade(root, target=3, steps=(Step(1, 3, "skip", lambda *a: None),))

    def test_reads_of_the_oldest_fixture_never_upgrade(self):
        root = self.store()
        before = listing(root.path)
        self.assertTrue(snapshot(root).coherent)
        load(root)
        transactions(root)
        self.assertEqual(listing(root.path), before)
        self.assertEqual(storage_version(root), 1)

    def test_upgrade_preserves_all_authoritative_content_and_retains_rollback_source(self):
        root = self.store()
        original = authority(root)
        receipt = upgrade(root, ident("operation", 70), target=3, steps=test_steps())
        self.assertEqual(receipt, UpgradeReceipt(3, False))
        self.assertEqual(storage_version(root), 3)
        self.assertEqual(authority(root), original)
        operation = str(ident("operation", 1))
        self.assertEqual(json.loads((root.path / "requests" / f"{operation}.json").read_bytes()),
                         {"shape": 2, "sequence": 1, "operation": operation})
        retained = root.path / "upgrades" / "2-3" / f"requests__{operation}.json"
        self.assertEqual(json.loads(retained.read_bytes()), {"sequence": 1})
        for name in ("1-2.json", "2-3.json"):
            record = json.loads((root.path / "upgrades" / name).read_bytes())
            self.assertEqual(record["operation"], str(ident("operation", 70)))
        # The migrated history has exactly the original results and epochs.
        self.mark(root, {"schema": 1, "storage": 1})
        records = [(r.kind, r.id, r.fields) for e in transactions(root) for r in e.records]
        self.assertEqual(records, [("result", str(ident("result", 9)),
                                    {"outcome": "passed", "epoch": 0})])

    def test_repeated_and_competing_upgrade_requests(self):
        root = self.store()
        upgrade(root, ident("operation", 70), target=2, steps=test_steps())
        before = listing(root.path)
        self.assertEqual(upgrade(root, ident("operation", 70), target=2, steps=test_steps()),
                         UpgradeReceipt(2, True))
        self.assertEqual(upgrade(root, ident("operation", 71), target=2, steps=test_steps()),
                         UpgradeReceipt(2, False))
        self.assertEqual(listing(root.path), before)
        with self.assertRaisesRegex(UnsupportedVersion, "newer than the requested 1"):
            upgrade(root, ident("operation", 72), target=1, steps=test_steps())
        with self.assertRaises(InvalidRequest):
            upgrade(root, ident("result", 1), target=3, steps=test_steps())
        with self.assertRaises(InvalidRequest):
            upgrade(root.path, ident("operation", 1))

    def test_step_that_invents_a_result_or_changes_history_is_refused(self):
        def forge(root, retain, checkpoint):
            name = sorted(os.listdir(root.path / "transactions"))[-1]
            path = root.path / "transactions" / name
            path.write_bytes(path.read_bytes().replace(b'"epoch":0', b'"epoch":1'))

        def complete(root, retain, checkpoint):
            (root.path / "projections" / "invented.json").write_bytes(b'{"state":"passed"}')

        def repoint(root, retain, checkpoint):
            path = root.path / "root.json"
            path.write_bytes(path.read_bytes().replace(b'"sequence":3', b'"sequence":4'))

        for index, apply in enumerate((forge, complete, repoint)):
            root = self.store()
            with self.subTest(step=apply.__name__):
                with self.assertRaisesRegex(IntegrityFailure, "changed authoritative content"):
                    upgrade(root, ident("operation", 70), target=2,
                            steps=(Step(1, 2, "bad", apply),))
                self.assertEqual(storage_version(root), 1)
                self.assertFalse((root.path / "format.json").exists())

    def test_upgrade_refuses_while_a_publication_is_pending(self):
        root = self.store()

        class Fault(Exception):
            pass

        def fault(point):
            if point == "manifest:after:publish":
                raise Fault

        with self.assertRaises(Fault):
            submit(root, ident("operation", 60), request_body(60), builder(60), checkpoint=fault)
        with self.assertRaisesRegex(Conflict, "requires recovery before upgrade"):
            upgrade(root, ident("operation", 70), target=2, steps=test_steps())
        self.assertEqual(storage_version(root), 1)

    def test_sigkill_at_every_upgrade_checkpoint_leaves_original_or_migrated(self):
        counter = self.store()
        seen = []
        upgrade(counter, ident("operation", 70), target=3, steps=test_steps(),
                checkpoint=seen.append)
        self.assertGreater(len(seen), 20)
        flips = [index for index, point in enumerate(seen) if point == "format:after:publish"]
        self.assertEqual(len(flips), 2)
        for index, point in enumerate(seen):
            root = self.store()
            original = authority(root)
            result = self.worker(root.path, "upgrade", 70, 3, index)
            with self.subTest(point=point, index=index):
                self.assertEqual(result.signal, signal.SIGKILL)
                version = storage_version(root)
                self.assertEqual(version, 1 + sum(index >= flip for flip in flips))
                self.assertEqual(authority(root), original)
                plan = preview_upgrade(root, target=3, steps=test_steps())
                if plan.interrupted is not None:
                    self.assertEqual(plan.interrupted, str(ident("operation", 70)))
                    with self.assertRaisesRegex(Conflict, "resume it with that operation"):
                        upgrade(root, ident("operation", 71), target=3, steps=test_steps())
                    self.assertEqual(storage_version(root), version)
                resumed = self.worker(root.path, "upgrade", 70, 3, -1)
                self.assertEqual(resumed.returncode, 0)
                report = json.loads(Path(resumed.stdout).read_text())
                self.assertEqual(report["version"], 3)
                self.assertEqual(storage_version(root), 3)
                self.assertEqual(authority(root), original)
                operation = str(ident("operation", 2))
                self.assertEqual(
                    json.loads((root.path / "requests" / f"{operation}.json").read_bytes()),
                    {"shape": 2, "sequence": 2, "operation": operation})
                self.assertEqual(json.loads(
                    (root.path / "upgrades" / "2-3" / f"requests__{operation}.json").read_bytes()),
                    {"sequence": 2})
                self.assertFalse([n for _, _, files in os.walk(root.path) for n in files
                                  if n.startswith(".tmp-")])
                again = self.worker(root.path, "upgrade", 70, 3, -1)
                self.assertEqual(json.loads(Path(again.stdout).read_text()),
                                 {"version": 3, "replayed": True, "checkpoints": []})

    def test_content_changed_between_interruption_and_resume_is_refused(self):
        root = self.store()

        class Fault(Exception):
            pass

        def fault(point):
            if point == "step:1-2:before":
                raise Fault

        with self.assertRaises(Fault):
            upgrade(root, ident("operation", 70), target=2, steps=test_steps(), checkpoint=fault)
        submit(root, ident("operation", 61), request_body(61), builder(61))
        with self.assertRaisesRegex(IntegrityFailure, "changed since the upgrade began"):
            upgrade(root, ident("operation", 70), target=2, steps=test_steps())
        self.assertEqual(storage_version(root), 1)


class Backups(Store):
    def test_backup_is_a_complete_independent_root_of_the_same_generation(self):
        root = self.store()
        (root.path / "projections" / "orphan.json").write_bytes(b"{}")
        before = listing(root.path)
        copy = backup(root, self.base / "copy")
        self.assertEqual(listing(root.path), before)
        original, restored = snapshot(root), snapshot(copy)
        self.assertEqual((restored.pointer, restored.projections, restored.policies,
                          restored.receipts, restored.problems),
                         (original.pointer, original.projections, original.policies,
                          original.receipts, ()))
        self.assertEqual(transactions(copy), transactions(root))
        self.assertEqual(admit_root(copy.path), copy)
        self.assertFalse((copy.path / "projections" / "orphan.json").exists())
        self.assertEqual(os.listdir(copy.path / "objects" / "sha256"),
                         [digest_bytes(b"unit log").hex])
        # The copy is usable on its own and independent of the original.
        submit(copy, ident("operation", 60), request_body(60), builder(60))
        self.assertEqual(snapshot(root).pointer, original.pointer)
        self.assertEqual(snapshot(copy).pointer.sequence, original.pointer.sequence + 1)

    def test_backup_of_superseded_projections_copies_only_the_current_ones(self):
        root = self.store(3)
        copy = backup(root, self.base / "copy")
        self.assertEqual(len(os.listdir(copy.path / "projections")),
                         len(snapshot(root).projections) - 1)  # two share one content
        self.assertLess(len(os.listdir(copy.path / "projections")),
                        len(os.listdir(root.path / "projections")))

    def test_missing_altered_or_unreadable_reachable_content_fails_the_backup(self):
        cases = (("objects/sha256", "missing"), ("objects/sha256", "corrupt"),
                 ("objects/sha256", "unreadable"), ("projections", "missing"),
                 ("policy", "corrupt"), ("transactions", "missing"),
                 ("generations", "missing"))
        for folder, damage in cases:
            root = self.store()
            names = sorted(os.listdir(root.path / folder))
            target = root.path / folder / (
                f"{digest_bytes(projection(2)).hex}.json" if folder == "projections"
                else names[0])
            if damage == "missing":
                target.unlink()
            elif damage == "corrupt":
                target.write_bytes(target.read_bytes() + b" ")
            else:
                os.chmod(target, 0o000)
            destination = self.base / f"copy-{self.count}"
            with self.subTest(folder=folder, damage=damage):
                with self.assertRaisesRegex(IntegrityFailure, "backup is incomplete"):
                    backup(root, destination)
                self.assertFalse(destination.exists())

    def test_backup_of_an_empty_root_and_destination_rules(self):
        empty = create_root(self.base / "empty")
        copy = backup(empty, self.base / "empty-copy")
        self.assertIsNone(snapshot(copy).pointer)
        root = self.store()
        with self.assertRaisesRegex(Conflict, "already exists"):
            backup(root, self.base / "empty-copy")
        self.assertEqual(os.listdir(self.base / "empty-copy"), ["lock"])
        with self.assertRaises(InvalidRequest):
            backup(root.path, self.base / "x")
        with self.assertRaises(InvalidRequest):
            backup(root, "relative")

    def test_backup_ignores_pending_intents_and_views(self):
        root = self.store()

        class Fault(Exception):
            pass

        def fault(point):
            if point == "manifest:after:publish":
                raise Fault

        with self.assertRaises(Fault):
            submit(root, ident("operation", 60), request_body(60), builder(60), checkpoint=fault)
        copy = backup(root, self.base / "copy")
        self.assertEqual((snapshot(copy).pending, snapshot(copy).pointer),
                         ((), snapshot(root).pointer))
        self.assertEqual(diagnose(copy).state, "clean")
        self.assertEqual(diagnose(root).state, "roll_forward")


if __name__ == "__main__":
    unittest.main()
