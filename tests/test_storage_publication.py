"""Generation publication on a real filesystem with failure at every boundary.

Expected visible states are built from the literal inputs of each batch, not
from the publisher. Faults are raised at the publisher's named checkpoints and
as real OSErrors from each sync, link and replace call.
"""

import errno
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest, StorageFailure
from ledgislate.domain.identity import canonical_json, digest_bytes, new_id
from ledgislate.domain.records import Envelope, Record, RecordRef, UnknownSchema
from ledgislate.storage.files import acquire_writer_lock, create_root
from ledgislate.storage.publication import (Batch, RootPointer, View, load, publish, read_root,
                                            stage_object)
from test_storage_files import Failing, listing, open_descriptors


def ident(kind, number):
    return new_id(kind, number.to_bytes(16, "big"))


QUAL_A, QUAL_B = str(ident("qualification", 1)), str(ident("qualification", 2))
POLICY_1 = canonical_json({"policy": "one"})
POLICY_2 = canonical_json({"policy": "two"})


class Fault(Exception):
    pass


def envelope(sequence, head, records=()):
    return Envelope(sequence, ident("operation", sequence),
                    digest_bytes(b"request %d" % sequence), ident("generation", sequence),
                    None if head is None else head.generation,
                    None if head is None else head.transaction, tuple(records))


def state(text):
    return canonical_json({"state": text})


class Store(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-publication-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.count = 0
        before = open_descriptors()
        self.addCleanup(lambda: self.assertEqual(open_descriptors(), before))

    def fresh(self):
        self.count += 1
        return create_root(self.base / f"state-{self.count}")

    def first(self, root):
        """Publish generation 1: qualification A under policy one."""
        batch = Batch(envelope(1, None), ((QUAL_A, state("a1")),), (POLICY_1,))
        return publish(root, batch)

    def second(self, root, head, **options):
        """Generation 2 changes A, adds B and policy two, and cites evidence."""
        evidence = stage_object(root, b"unit log", token="stage")
        record = Record("result", str(ident("result", 2)), {"outcome": "passed"},
                        (RecordRef("object", str(evidence), evidence),))
        batch = Batch(envelope(2, head, (record,)),
                      ((QUAL_A, state("a2")), (QUAL_B, state("b1"))), (POLICY_2,))
        return batch, lambda: publish(root, batch, **options)

    def expect_first(self, view):
        self.assertEqual((view.pointer.sequence, view.pointer.generation, view.previous),
                         (1, ident("generation", 1), None))
        self.assertEqual(view.projections, ((QUAL_A, state("a1")),))
        self.assertEqual([data for _, data in view.policies], [POLICY_1])
        self.assertEqual(view.envelope, envelope(1, None))

    def expect_second(self, view, batch):
        self.assertEqual((view.pointer.sequence, view.pointer.generation, view.previous),
                         (2, ident("generation", 2), ident("generation", 1)))
        self.assertEqual(view.projections, ((QUAL_A, state("a2")), (QUAL_B, state("b1"))))
        self.assertEqual(sorted(data for _, data in view.policies),
                         sorted([POLICY_1, POLICY_2]))
        self.assertEqual(view.envelope, batch.envelope)


class Publication(Store):
    def test_empty_root_reads_as_empty_and_creates_nothing(self):
        root = self.fresh()
        before = listing(root.path)
        self.assertIsNone(read_root(root))
        self.assertEqual(load(root), View())
        self.assertEqual(listing(root.path), before)

    def test_generations_advance_and_share_unchanged_projections(self):
        root = self.fresh()
        head = self.first(root)
        self.expect_first(load(root))
        batch, run = self.second(root, head)
        second = run()
        self.assertEqual(read_root(root), second)
        self.expect_second(load(root), batch)
        third = publish(root, Batch(envelope(3, second), ((QUAL_B, state("b2")),)))
        view = load(root)
        self.assertEqual(view.projections, ((QUAL_A, state("a2")), (QUAL_B, state("b2"))))
        self.assertEqual(view.pointer, third)
        # Four distinct projection contents exist; the unchanged one was not rewritten.
        self.assertEqual(len(os.listdir(root.path / "projections")), 4)
        self.assertEqual(os.listdir(root.path / "pending"), [])
        self.assertEqual(len(os.listdir(root.path / "transactions")), 3)
        self.assertFalse([name for _, _, names in os.walk(root.path) for name in names
                          if name.startswith(".tmp-")])

    def test_evidence_is_referenced_not_copied_into_state(self):
        root = self.fresh()
        head = self.first(root)
        payload = b"large evidence payload " * 4096
        evidence = stage_object(root, payload, token="stage")
        record = Record("result", str(ident("result", 2)), {"outcome": "passed"},
                        (RecordRef("object", str(evidence), evidence),))
        publish(root, Batch(envelope(2, head, (record,)),
                            ((QUAL_A, canonical_json({"evidence": str(evidence)})),)))
        sizes = {name: sum((Path(folder) / item).stat().st_size for folder, _, items in
                           os.walk(root.path / name) for item in items)
                 for name in ("objects", "transactions", "projections", "generations")}
        self.assertEqual(sizes["objects"], len(payload))
        self.assertLess(sizes["transactions"] + sizes["projections"] + sizes["generations"],
                        4096)

    def test_dropping_a_projection_removes_it_from_the_current_generation_only(self):
        root = self.fresh()
        head = self.first(root)
        second = publish(root, Batch(envelope(2, head), ((QUAL_A, None),)))
        self.assertEqual(load(root).projections, ())
        self.assertEqual(second.sequence, 2)
        self.assertEqual(len(os.listdir(root.path / "projections")), 1)

    def test_staging_is_idempotent_and_detects_corrupt_existing_content(self):
        root = self.fresh()
        first = stage_object(root, b"evidence", token="a")
        self.assertEqual(stage_object(root, b"evidence", token="b"), first)
        self.assertEqual(first, digest_bytes(b"evidence"))
        path = root.path / "objects" / "sha256" / first.hex
        self.assertEqual(path.read_bytes(), b"evidence")
        path.write_bytes(b"tampered")
        with self.assertRaisesRegex(IntegrityFailure, "differs from its content"):
            stage_object(root, b"evidence", token="c")

    def test_unstaged_evidence_cannot_be_published(self):
        root = self.fresh()
        head = self.first(root)
        absent = digest_bytes(b"never staged")
        record = Record("result", str(ident("result", 2)), {},
                        (RecordRef("object", str(absent), absent),))
        before = load(root)
        for batch in (Batch(envelope(2, head, (record,))),
                      Batch(envelope(2, head), objects=(absent,))):
            with self.assertRaisesRegex(InvalidRequest, "unstaged evidence: sha256:"):
                publish(root, batch)
        self.assertEqual(load(root), before)
        self.assertEqual(os.listdir(root.path / "pending"), [])

    def test_batch_prepared_against_another_head_conflicts(self):
        root = self.fresh()
        head = self.first(root)
        before = listing(root.path)
        stale = Batch(envelope(1, None))
        for batch in (stale, Batch(envelope(3, head)),
                      Batch(Envelope(2, ident("operation", 2), digest_bytes(b"r"),
                                     ident("generation", 2), ident("generation", 9),
                                     head.transaction, ())),
                      Batch(Envelope(2, ident("operation", 2), digest_bytes(b"r"),
                                     ident("generation", 2), head.generation,
                                     digest_bytes(b"other"), ()))):
            with self.assertRaisesRegex(Conflict, "different published generation"):
                publish(root, batch)
        self.assertEqual(listing(root.path), before)

    def test_writer_lock_excludes_a_second_publisher(self):
        root = self.fresh()
        head = self.first(root)
        with acquire_writer_lock(root):
            with self.assertRaisesRegex(Conflict, "another writer holds the lock"):
                publish(root, Batch(envelope(2, head)))
            self.expect_first(load(root))
        self.assertEqual(publish(root, Batch(envelope(2, head))).sequence, 2)

    def test_invalid_batches_reject(self):
        root = self.fresh()
        for call in (lambda: Batch("envelope"),
                     lambda: Batch(envelope(1, None), (("not-an-id", state("x")),)),
                     lambda: Batch(envelope(1, None), ((QUAL_A, b'{"b":1, "a":2}'),)),
                     lambda: Batch(envelope(1, None), ((QUAL_A, state("x")), (QUAL_A, None))),
                     lambda: Batch(envelope(1, None), policies=(b"not json",)),
                     lambda: Batch(envelope(1, None), objects=("sha256:00",)),
                     lambda: publish(root.path, Batch(envelope(1, None))),
                     lambda: publish(root, envelope(1, None))):
            with self.assertRaises(InvalidRequest):
                call()
        self.assertEqual(load(root), View())


class Boundaries(Store):
    def checkpoints(self):
        root = self.fresh()
        seen = []
        _, run = self.second(root, self.first(root), checkpoint=seen.append)
        run()
        return seen

    def test_checkpoints_cover_every_publication_stage_in_order(self):
        seen = self.checkpoints()
        stages = []
        for point in seen:
            stage = point.split(":")[0] if point.count(":") == 2 else "cleanup"
            if not stages or stages[-1] != stage:
                stages.append(stage)
        self.assertEqual(stages, ["intent", "policy", "projection", "transaction", "manifest",
                                  "root", "cleanup"])
        self.assertEqual(seen[-2:], ["before:cleanup", "after:cleanup"])
        self.assertEqual(seen.count("projection:after:file-sync"), 2)
        self.assertEqual(seen.count("root:before:lock-check"), 1)  # 32.02
        self.assertEqual(len(seen), 7 * 7 + 2)  # 7 writes of 7 checkpoints, and cleanup.

    def test_reader_at_every_checkpoint_sees_exactly_old_or_new(self):
        root = self.fresh()
        head = self.first(root)
        observed = []

        def reader(point):
            observed.append((point, load(root)))

        batch, run = self.second(root, head, checkpoint=reader)
        run()
        switch = [point for point, _ in observed].index("root:after:publish")
        for index, (point, view) in enumerate(observed):
            with self.subTest(point=point, index=index):
                if index < switch:
                    self.expect_first(view)
                else:
                    self.expect_second(view, batch)

    def test_fault_at_every_checkpoint_leaves_exactly_old_or_new(self):
        seen = self.checkpoints()
        switch = seen.index("root:after:publish")
        for index, point in enumerate(seen):
            root = self.fresh()
            head = self.first(root)
            hits = []

            def fault(name, index=index):
                hits.append(name)
                if len(hits) - 1 == index:
                    raise Fault(name)

            batch, run = self.second(root, head, checkpoint=fault)
            with self.subTest(point=point, index=index):
                with self.assertRaises(Fault):
                    run()
                view = load(root)
                if index < switch:
                    self.expect_first(view)
                    self.assertEqual(read_root(root), head)
                else:
                    self.expect_second(view, batch)
                pending = os.listdir(root.path / "pending")
                # The intent is on disk from its publication until cleanup.
                self.assertEqual(
                    pending == [f"{ident('operation', 2)}.json"],
                    seen.index("intent:after:publish") <= index < len(seen) - 1)
                if point != "after:cleanup":
                    with self.assertRaisesRegex(Conflict, "requires recovery first") if pending \
                            else self.assertRaises(Conflict):
                        publish(root, Batch(envelope(3, read_root(root))) if not pending
                                else batch)

    def test_real_os_error_at_every_sync_link_and_replace_cannot_report_success(self):
        root = self.fresh()
        counter = Failing()
        _, run = self.second(root, self.first(root), ops=counter)
        run()
        totals = {call: counter.calls.count(call)
                  for call in ("sync_file", "sync_directory", "link", "replace", "unlink")}
        # One more link and file sync than before 30.09: the publication claim
        # (request_index.claim), whose failures are injected below as well.
        self.assertEqual((totals["replace"], totals["link"], totals["sync_file"]), (1, 7, 8))
        for call, total in totals.items():
            for skip in range(total):
                root = self.fresh()
                head = self.first(root)
                ops = Failing(call, errno.ENOSPC if call in ("link", "replace") else errno.EIO,
                              after=skip)
                batch, run = self.second(root, head, ops=ops)
                with self.subTest(call=call, skip=skip):
                    with self.assertRaises(StorageFailure):
                        run()
                    self.assertEqual(sorted(ops.opened), sorted(ops.closed))
                    view = load(root)
                    if view.pointer == head:
                        self.expect_first(view)
                    else:
                        self.expect_second(view, batch)
                        # Only a failure after the root replace can expose the new head.
                        self.assertIn("replace", ops.calls)

    def test_pending_intent_names_exact_before_and_after_roots_and_references(self):
        root = self.fresh()
        head = self.first(root)
        captured = {}

        def capture(point):
            if point == "transaction:before:file-sync":
                name = os.listdir(root.path / "pending")[0]
                captured["name"] = name
                captured["intent"] = json.loads((root.path / "pending" / name).read_bytes())

        batch, run = self.second(root, head, checkpoint=capture)
        after = run()
        evidence = digest_bytes(b"unit log")
        self.assertEqual(captured["name"], f"{ident('operation', 2)}.json")
        self.assertEqual(captured["intent"], {
            "schema": 1,
            "operation": str(ident("operation", 2)),
            "request": str(digest_bytes(b"request 2")),
            "before": {"schema": 1, "generation": str(ident("generation", 1)), "sequence": 1,
                       "operation": str(ident("operation", 1)),
                       "transaction": str(head.transaction), "manifest": str(head.manifest)},
            "after": {"schema": 1, "generation": str(ident("generation", 2)), "sequence": 2,
                      "operation": str(ident("operation", 2)),
                      "transaction": str(batch.envelope.digest), "manifest": str(after.manifest)},
            "projections": sorted([str(digest_bytes(state("a2"))),
                                   str(digest_bytes(state("b1")))]),
            "policies": [str(digest_bytes(POLICY_2))],
            "objects": [str(evidence)],
        })
        self.assertEqual(after.transaction, batch.envelope.digest)


class Readers(Store):
    def published(self):
        root = self.fresh()
        batch, run = self.second(root, self.first(root))
        run()
        return root, batch

    def test_altered_or_missing_referenced_content_is_an_error_not_an_empty_state(self):
        folders = ("generations", "transactions", "projections", "policy")
        for folder in folders:
            for damage in ("alter", "remove"):
                root, _ = self.published()
                target = sorted((root.path / folder).iterdir())[-1]
                if damage == "alter":
                    target.write_bytes(target.read_bytes().replace(b'"', b"'", 1))
                else:
                    target.unlink()
                with self.subTest(folder=folder, damage=damage):
                    with self.assertRaises((IntegrityFailure, StorageFailure)):
                        load(root)

    def test_unknown_or_malformed_root_fails_explicitly(self):
        root, _ = self.published()
        pointer = read_root(root)
        path = root.path / "root.json"
        good = path.read_bytes()
        path.write_bytes(good.replace(b'"schema":1', b'"schema":2'))
        with self.assertRaisesRegex(UnknownSchema, "unknown root pointer schema"):
            load(root)
        for bad in (b"{}", b"[]", good + b"\n", good.replace(b'"sequence":2', b'"sequence":0'),
                    good.replace(b"gen_", b"op_"), good.replace(b",\"sequence\":2", b"")):
            path.write_bytes(bad)
            with self.subTest(bad=bad[:30]):
                with self.assertRaises(InvalidRequest):
                    load(root)
        path.write_bytes(good)
        self.assertEqual(read_root(root), pointer)
        self.assertIsInstance(pointer, RootPointer)

    def test_root_naming_another_generations_files_is_an_integrity_failure(self):
        root, _ = self.published()
        path = root.path / "root.json"
        current = json.loads(path.read_bytes())
        first = sorted((root.path / "generations").iterdir())[0]
        forged = dict(current, manifest=str(digest_bytes(first.read_bytes())))
        path.write_bytes(canonical_json(forged))
        with self.assertRaises(IntegrityFailure):
            load(root)

    def test_reading_never_writes_even_with_a_read_only_root(self):
        root, batch = self.published()
        before = listing(root.path)
        for folder, names, _ in os.walk(root.path, topdown=False):
            os.chmod(folder, 0o500)
        self.addCleanup(lambda: [os.chmod(folder, 0o700)
                                 for folder, _, _ in os.walk(root.path)])
        self.expect_second(load(root), batch)
        self.assertEqual(listing(root.path), before)


if __name__ == "__main__":
    unittest.main()
