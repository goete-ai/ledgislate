"""Read-only snapshots against a real store, including a paused real writer.

Expected projections are literal values from the request numbers. The writer in
the barrier tests is a separate process stopped at named publication points.
"""

from dataclasses import FrozenInstanceError
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest
from ledgislate.domain.identity import canonical_json, digest_bytes
from ledgislate.domain.records import Envelope, Record, RecordRef
from ledgislate.storage.files import create_root
from ledgislate.storage.publication import Batch, publish, read_root, stage_object
from ledgislate.storage.recovery import submit
from ledgislate.storage.snapshots import (Snapshot, rebuild, snapshot, transactions,
                                          view_status, write_view)
from storage_worker import builder, ident, projection, request_body
from test_storage_files import listing
from tools.checks.process import ProcessBarrier

WORKER = str(Path(__file__).resolve().parent / "storage_worker.py")
QUAL_1, QUAL_2 = str(ident("qualification", 1)), str(ident("qualification", 2))


def derive(envelopes):
    """Recompute the worker's projections from transaction order alone."""
    numbers = [int(envelope.operation.value, 16) for envelope in envelopes
               if int(envelope.operation.value, 16) < 100]
    state = {QUAL_1: projection(numbers[-1])}
    for number in numbers[1:]:
        state[str(ident("qualification", number))] = projection(number)
    return state


class Store(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-snapshot-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.count = 0

    def store(self, generations=2):
        self.count += 1
        root = create_root(self.base / f"state-{self.count}")
        for number in range(1, generations + 1):
            submit(root, ident("operation", number), request_body(number), builder(number))
        return root

    def values(self, view):
        return {item.qualification: item.data for item in view.projections}


class Inspection(Store):
    def test_empty_store_is_an_empty_coherent_snapshot(self):
        root = create_root(self.base / "empty")
        before = listing(root.path)
        self.assertEqual(snapshot(root), Snapshot())
        self.assertTrue(snapshot(root).coherent)
        self.assertEqual(transactions(root), ())
        self.assertEqual(listing(root.path), before)

    def test_snapshot_captures_one_generation_with_its_receipts(self):
        root = self.store(3)
        view = snapshot(root)
        self.assertEqual(view.pointer, read_root(root))
        self.assertEqual(self.values(view), {
            QUAL_1: projection(3), QUAL_2: projection(2),
            str(ident("qualification", 3)): projection(3)})
        self.assertEqual([digest for digest, _ in view.policies],
                         sorted((digest_bytes(canonical_json({"policy": n})) for n in (1, 2, 3)),
                                key=str))
        self.assertEqual([(r.sequence, r.operation) for r in view.receipts],
                         [(3, ident("operation", 3)), (2, ident("operation", 2)),
                          (1, ident("operation", 1))])
        self.assertEqual(view.envelope.operation, ident("operation", 3))
        self.assertEqual((view.problems, view.pending, view.coherent), ((), (), True))
        self.assertEqual([e.sequence for e in transactions(root)], [1, 2, 3])
        self.assertEqual(len(snapshot(root, history=False).receipts), 1)

    def test_returned_data_is_detached_and_immutable(self):
        root = self.store()
        view = snapshot(root)
        with self.assertRaises(FrozenInstanceError):
            view.pointer = None
        with self.assertRaises(FrozenInstanceError):
            view.projections[0].data = b"{}"
        with self.assertRaises(TypeError):
            view.projections[0] = None
        value = view.projections[0].value()
        value["state"] = "edited"
        self.assertEqual(view.projections[0].value(), {"state": "generation 2"})
        # Later publications and file damage do not reach a snapshot already taken.
        submit(root, ident("operation", 3), request_body(3), builder(3))
        for path in (root.path / "projections").iterdir():
            path.write_bytes(b"damaged")
        self.assertEqual(self.values(view), {QUAL_1: projection(2), QUAL_2: projection(2)})
        self.assertEqual(view.pointer.sequence, 2)

    def test_inspection_writes_nothing_and_works_without_write_permission(self):
        root = self.store()
        expected = self.values(snapshot(root))
        before = listing(root.path)
        for folder, _, _ in os.walk(root.path, topdown=False):
            os.chmod(folder, 0o500)
        self.addCleanup(lambda: [os.chmod(folder, 0o700) for folder, _, _ in os.walk(root.path)])
        view = snapshot(root)
        self.assertEqual((self.values(view), view.coherent), (expected, True))
        self.assertEqual(len(transactions(root)), 2)
        self.assertEqual(listing(root.path), before)
        with self.assertRaises(Exception):
            submit(root, ident("operation", 3), request_body(3), builder(3))

    def test_pending_intent_is_reported_and_not_resolved(self):
        root = self.store(1)

        class Fault(Exception):
            pass

        def fault(point):
            if point == "manifest:after:publish":
                raise Fault

        with self.assertRaises(Fault):
            submit(root, ident("operation", 2), request_body(2), builder(2), checkpoint=fault)
        before = listing(root.path)
        view = snapshot(root)
        self.assertEqual(view.pending, (f"{ident('operation', 2)}.json",))
        self.assertEqual((view.pointer.sequence, self.values(view)),
                         (1, {QUAL_1: projection(1)}))
        self.assertEqual(listing(root.path), before)

    def test_invalid_requests_reject(self):
        root = self.store()
        with self.assertRaises(InvalidRequest):
            snapshot(root.path)
        (root.path / "root.json").write_bytes(b"{}")
        with self.assertRaises(InvalidRequest):
            snapshot(root)


class Diagnosis(Store):
    def damaged(self, folder, damage, generations=2):
        root = self.store(generations)
        target = sorted((root.path / folder).iterdir())[-1]
        if folder == "projections":
            # Old generations' projections also remain on disk; damage a current one.
            target = root.path / folder / f"{digest_bytes(projection(generations)).hex}.json"
        if damage == "missing":
            target.unlink()
        elif damage == "corrupt":
            target.write_bytes(target.read_bytes() + b" ")
        else:
            os.chmod(target, 0o000)
        return root, target

    def test_missing_corrupt_and_unreadable_projections_are_diagnosed_not_repaired(self):
        for damage in ("missing", "corrupt", "unreadable"):
            root, target = self.damaged("projections", damage)
            before = listing(root.path)
            with self.subTest(damage=damage):
                view = snapshot(root)
                self.assertFalse(view.coherent)
                self.assertEqual([(p.kind, p.subject) for p in view.problems],
                                 [(damage, "projection")] * len(view.problems))
                self.assertTrue(view.problems)
                broken = [item for item in view.projections if item.data is None]
                self.assertEqual(len(broken), len(view.problems))
                with self.assertRaisesRegex(IntegrityFailure, "unavailable"):
                    broken[0].value()
                self.assertEqual(view.pointer, read_root(root))
                self.assertEqual(len(view.receipts), 2)
                self.assertEqual(listing(root.path), before)

    def test_damaged_policy_history_and_evidence_are_each_reported(self):
        root, _ = self.damaged("policy", "corrupt")
        self.assertEqual([(p.kind, p.subject) for p in snapshot(root).problems],
                         [("corrupt", "policy")])
        root = self.store(3)
        first = sorted((root.path / "transactions").iterdir())[0]
        first.unlink()
        view = snapshot(root)
        self.assertEqual([(p.kind, p.subject) for p in view.problems],
                         [("missing", "transaction")])
        self.assertEqual([r.sequence for r in view.receipts], [3, 2])
        with self.assertRaisesRegex(IntegrityFailure, "history is not intact"):
            transactions(root)
        self.assertEqual(snapshot(root, history=False).pointer.sequence, 3)

    def test_unreadable_missing_and_corrupt_evidence_payloads(self):
        for damage in ("missing", "corrupt", "unreadable"):
            self.count += 1
            root = create_root(self.base / f"evidence-{self.count}")
            head = publish(root, builder(1)(None))
            evidence = stage_object(root, b"payload", token="stage")
            record = Record("result", str(ident("result", 2)), {"outcome": "passed"},
                            (RecordRef("object", str(evidence), evidence),))
            publish(root, Batch(Envelope(2, ident("operation", 2), digest_bytes(b"r"),
                                         ident("generation", 2), head.generation,
                                         head.transaction, (record,))))
            self.assertTrue(snapshot(root).coherent)
            path = root.path / "objects" / "sha256" / evidence.hex
            if damage == "missing":
                path.unlink()
            elif damage == "corrupt":
                path.write_bytes(b"other")
            else:
                os.chmod(path, 0o000)
            with self.subTest(damage=damage):
                view = snapshot(root)
                self.assertEqual([(p.kind, p.subject, p.name) for p in view.problems],
                                 [(damage, "object", str(evidence))])
                self.assertEqual(self.values(view), {QUAL_1: projection(1)})
                self.assertTrue(snapshot(root, verify_objects=False).coherent)

    def test_explicit_rebuild_republishes_through_the_publisher(self):
        for damage in ("missing", "corrupt"):
            root, _ = self.damaged("projections", damage, generations=3)
            self.assertFalse(snapshot(root).coherent)
            with self.subTest(damage=damage):
                receipt = rebuild(root, ident("operation", 100), ident("generation", 100), derive)
                self.assertEqual((receipt.replayed, receipt.pointer.sequence), (False, 4))
                view = snapshot(root)
                self.assertTrue(view.coherent)
                self.assertEqual(self.values(view), {
                    QUAL_1: projection(3), QUAL_2: projection(2),
                    str(ident("qualification", 3)): projection(3)})
                self.assertEqual([e.sequence for e in transactions(root)], [1, 2, 3, 4])
                again = rebuild(root, ident("operation", 100), ident("generation", 100),
                                lambda envelopes: self.fail("retry must not derive again"))
                self.assertEqual((again.replayed, again.pointer), (True, receipt.pointer))
                self.assertEqual(os.listdir(root.path / "pending"), [])

    def test_rebuild_refuses_damaged_history_pending_work_and_bad_requests(self):
        root = self.store(2)
        sorted((root.path / "transactions").iterdir())[0].unlink()
        before = listing(root.path)
        with self.assertRaisesRegex(IntegrityFailure, "history is not intact"):
            rebuild(root, ident("operation", 100), ident("generation", 100), derive)
        self.assertEqual(listing(root.path), before)
        root = self.store(2)
        for arguments in ((ident("result", 1), ident("generation", 100), derive),
                          (ident("operation", 100), ident("operation", 100), derive),
                          (ident("operation", 100), ident("generation", 100), lambda e: [])):
            with self.assertRaises(InvalidRequest):
                rebuild(root, *arguments)
        with self.assertRaisesRegex(Conflict, "different request body"):
            rebuild(root, ident("operation", 2), ident("generation", 100), derive)
        with self.assertRaises(InvalidRequest):
            rebuild(create_root(self.base / "empty"), ident("operation", 100),
                    ident("generation", 100), derive)

    def test_rebuild_drops_projections_the_history_no_longer_derives(self):
        root = self.store(2)
        rebuild(root, ident("operation", 100), ident("generation", 100),
                lambda envelopes: {QUAL_1: projection(2)})
        self.assertEqual(self.values(snapshot(root)), {QUAL_1: projection(2)})


class Views(Store):
    def test_stale_or_edited_view_is_never_authoritative(self):
        root = self.store(1)
        self.assertEqual(view_status(root, QUAL_1), "missing")
        write_view(root, QUAL_1, "- [ ] unit: missing\n")
        self.assertEqual(view_status(root, QUAL_1), "current")
        expected = snapshot(root)
        path = root.path / "views" / QUAL_1 / "LEDGER.md"
        text = path.read_text()
        self.assertIn("not authoritative", text.splitlines()[0])
        path.write_text(text.replace("- [ ] unit: missing", "- [x] unit: passed"))
        self.assertEqual(snapshot(root), expected)
        self.assertEqual(view_status(root, QUAL_1), "current")
        submit(root, ident("operation", 2), request_body(2), builder(2))
        self.assertEqual(view_status(root, QUAL_1), "stale")
        self.assertEqual(self.values(snapshot(root))[QUAL_1], projection(2))
        self.assertIn("- [x] unit: passed", path.read_text())
        path.write_text("forged header\n- [x] everything passed\n")
        self.assertEqual(view_status(root, QUAL_1), "stale")
        write_view(root, QUAL_1, "regenerated\n")
        self.assertEqual(view_status(root, QUAL_1), "current")

    def test_view_requests_are_validated(self):
        root = self.store(1)
        with self.assertRaisesRegex(InvalidRequest, "no current projection"):
            write_view(root, QUAL_2, "body")
        with self.assertRaises(InvalidRequest):
            write_view(root, "not-an-id", "body")
        with self.assertRaises(InvalidRequest):
            write_view(root, QUAL_1, b"body")
        with self.assertRaises(InvalidRequest):
            write_view(create_root(self.base / "empty"), QUAL_1, "body")
        self.assertEqual(view_status(root, QUAL_2), "missing")


class PausedWriter(Store):
    def test_readers_around_a_paused_root_publication_see_whole_generations(self):
        root = self.store(1)
        old = {QUAL_1: projection(1)}
        new = {QUAL_1: projection(2), QUAL_2: projection(2)}
        points = ["intent:after:publish", "manifest:after:directory-sync",
                  "root:before:publish", "root:after:publish", "before:cleanup"]
        self.count += 1
        with ProcessBarrier() as barrier:
            with barrier.spawn([sys.executable, "-B", WORKER, str(root.path), "submit", "2",
                                "-1", *points], cwd=self.base,
                               output_dir=self.base / f"process-{self.count}") as writer:
                for point in points:
                    barrier.wait_until(point.replace(":", "-"), timeout=30)
                    view = snapshot(root)
                    with self.subTest(point=point):
                        published = points.index(point) >= points.index("root:after:publish")
                        self.assertEqual(self.values(view), new if published else old)
                        self.assertEqual(view.pointer.sequence, 2 if published else 1)
                        self.assertEqual(len(view.receipts), view.pointer.sequence)
                        self.assertTrue(view.coherent)
                        # The writer's intent is visible to diagnosis but never
                        # changes which generation an inspection returns.
                        self.assertEqual(view.pending, (f"{ident('operation', 2)}.json",))
                    barrier.release(point.replace(":", "-"), timeout=30)
                result = writer.wait(timeout=30)
        self.assertEqual(result.returncode, 0)
        report = json.loads(Path(result.stdout).read_text())
        self.assertEqual((report["sequence"], report["replayed"]), (2, False))
        final = snapshot(root)
        self.assertEqual((self.values(final), final.pending), (new, ()))


if __name__ == "__main__":
    unittest.main()
