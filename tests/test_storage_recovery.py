"""Request idempotency, diagnosis and recovery, including killed real processes.

Child processes run tests/storage_worker.py against a real state root and are
terminated with SIGKILL at a chosen publication checkpoint. Expected states are
literal values derived from the request number, not read back from the store.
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
from ledgislate.domain.identity import canonical_json, digest_bytes, new_id
from ledgislate.storage.files import acquire_writer_lock, create_root
from ledgislate.storage.publication import Batch, load, publish, read_root
from ledgislate.storage.recovery import Receipt, diagnose, lookup, recover, submit
from storage_worker import builder, ident, projection, request_body
from test_storage_files import listing
from tools.checks.process import ProcessBarrier, run_process

WORKER = str(Path(__file__).resolve().parent / "storage_worker.py")
QUAL_1 = str(ident("qualification", 1))


class Fault(Exception):
    pass


def output(result):
    return Path(result.stdout).read_text(encoding="utf-8")


def fault_at(index):
    seen = []

    def checkpoint(point):
        seen.append(point)
        if len(seen) - 1 == index:
            raise Fault(point)
    return checkpoint


class Store(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-recovery-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.count = 0

    def fresh(self):
        """A root with request 1 published."""
        self.count += 1
        root = create_root(self.base / f"state-{self.count}")
        self.assertEqual(submit(root, ident("operation", 1), request_body(1), builder(1)),
                         Receipt(read_root(root), False))
        return root

    def run_worker(self, *arguments, barrier=None):
        self.count += 1
        options = {"cwd": self.base, "output_dir": self.base / f"process-{self.count}"}
        command = [sys.executable, "-B", WORKER, *map(str, arguments)]
        if barrier is not None:
            return barrier.spawn(command, **options)
        return run_process(command, timeout=60, **options)

    def interrupted(self, point):
        """A root whose request 2 raised at the named checkpoint."""
        root = self.fresh()
        names = self.checkpoints()
        with self.assertRaises(Fault):
            submit(root, ident("operation", 2), request_body(2), builder(2),
                   checkpoint=fault_at(names.index(point)))
        return root

    def checkpoints(self):
        if not hasattr(Store, "_names"):
            root = self.fresh()
            names = []
            submit(root, ident("operation", 2), request_body(2), builder(2),
                   checkpoint=names.append)
            Store._names = names
        return Store._names

    def expect_generation(self, root, number, sequence):
        view = load(root)
        self.assertEqual((view.pointer.sequence, view.pointer.operation),
                         (sequence, ident("operation", number)))
        expected = {QUAL_1: projection(number)}
        for earlier in range(2, number + 1):
            expected[str(ident("qualification", earlier))] = projection(earlier)
        self.assertEqual(dict(view.projections), expected)
        self.assertEqual(os.listdir(root.path / "pending"), [])
        self.assertEqual(len(os.listdir(root.path / "transactions")), sequence)


class Idempotency(Store):
    def test_duplicate_submission_returns_the_original_receipt_without_a_new_event(self):
        root = self.fresh()
        first = submit(root, ident("operation", 2), request_body(2), builder(2))
        before = listing(root.path)

        def never(head):
            raise AssertionError("a recognized retry must not rebuild its batch")

        for _ in range(3):
            self.assertEqual(submit(root, ident("operation", 2), request_body(2), never),
                             Receipt(first.pointer, True))
        self.assertEqual(listing(root.path), before)
        self.expect_generation(root, 2, 2)

    def test_retry_of_an_older_request_returns_its_own_generation(self):
        root = self.fresh()
        original = read_root(root)
        submit(root, ident("operation", 2), request_body(2), builder(2))
        retry = submit(root, ident("operation", 1), request_body(1), builder(1))
        self.assertEqual(retry, Receipt(original, True))
        self.expect_generation(root, 2, 2)

    def test_same_request_id_with_a_different_body_cannot_publish(self):
        root = self.fresh()
        submit(root, ident("operation", 2), request_body(2), builder(2))
        before = listing(root.path)
        with self.assertRaisesRegex(Conflict, "bound to a different request body"):
            submit(root, ident("operation", 2), request_body(3), builder(3))
        with self.assertRaisesRegex(Conflict, "bound to a different request body"):
            submit(root, ident("operation", 1), canonical_json({"request": 1, "extra": True}),
                   builder(1))
        self.assertEqual(listing(root.path), before)

    def test_builder_must_bind_the_submitted_id_and_body(self):
        root = self.fresh()
        before = listing(root.path)
        for operation, body, build in (
                (ident("operation", 2), request_body(2), builder(3)),
                (ident("operation", 2), request_body(9), builder(2)),
                (ident("operation", 2), request_body(2), lambda head: "batch"),
                (ident("result", 2), request_body(2), builder(2)),
                (ident("operation", 2), b'{"request": 2}', builder(2))):
            with self.assertRaises(InvalidRequest):
                submit(root, operation, body, build)
        self.assertEqual(listing(root.path), before)
        with self.assertRaises(InvalidRequest):
            submit(root.path, ident("operation", 2), request_body(2), builder(2))


class Recovery(Store):
    def test_clean_root_diagnoses_clean_and_recovery_changes_nothing(self):
        root = self.fresh()
        before = listing(root.path)
        self.assertEqual((diagnose(root).state, diagnose(root).next_action), ("clean", "none"))
        self.assertEqual(recover(root).state, "clean")
        self.assertEqual(listing(root.path), before)
        empty = create_root(self.base / "empty")
        self.assertEqual(diagnose(empty).state, "clean")
        self.assertEqual(os.listdir(empty.path), ["lock"])

    def test_diagnosis_is_read_only_and_names_the_recognized_state(self):
        expected = {"intent:before:file-sync": "clean", "intent:after:publish": "abandon",
                    "transaction:after:directory-sync": "abandon",
                    "manifest:after:publish": "roll_forward",
                    "root:before:publish": "roll_forward", "root:after:publish": "cleanup",
                    "before:cleanup": "cleanup", "after:cleanup": "clean"}
        for point, state in expected.items():
            root = self.interrupted(point)
            before = listing(root.path)
            with self.subTest(point=point):
                diagnosis = diagnose(root)
                self.assertEqual(diagnosis.state, state)
                self.assertEqual(diagnosis.operation,
                                 None if state == "clean" else str(ident("operation", 2)))
                self.assertEqual(listing(root.path), before)
                self.assertTrue(diagnosis.next_action)

    def test_recovery_rolls_forward_cleans_up_or_abandons_exactly(self):
        for point, state, number in (("manifest:after:directory-sync", "roll_forward", 2),
                                     ("root:after:publish", "cleanup", 2),
                                     ("projection:before:file-sync", "abandon", 1)):
            root = self.interrupted(point)
            with self.subTest(point=point):
                self.assertEqual(recover(root).state, state)
                self.expect_generation(root, number, number)
                self.assertEqual(diagnose(root).state, "clean")
                self.assertEqual(recover(root).state, "clean")
                if state == "abandon":
                    self.assertFalse(any("0002" in name or str(ident("generation", 2)) in name
                                         for folder in ("transactions", "generations")
                                         for name in os.listdir(root.path / folder)))

    def test_unrelated_writes_do_not_recover_another_operations_intent(self):
        root = self.interrupted("manifest:after:publish")
        before = listing(root.path)
        with self.assertRaisesRegex(Conflict, "another operation's publication is pending"):
            submit(root, ident("operation", 3), request_body(3), builder(3))
        with self.assertRaisesRegex(Conflict, "requires recovery first"):
            publish(root, builder(3)(read_root(root)))
        self.assertEqual(listing(root.path), before)
        self.assertEqual(diagnose(root).state, "roll_forward")
        self.assertEqual(recover(root).state, "roll_forward")
        self.assertFalse(submit(root, ident("operation", 3), request_body(3),
                                builder(3)).replayed)
        self.expect_generation(root, 3, 3)

    def test_pending_intent_with_a_different_body_for_the_same_id_conflicts(self):
        root = self.interrupted("manifest:after:publish")
        before = listing(root.path)
        with self.assertRaisesRegex(Conflict, "bound to a different request body"):
            submit(root, ident("operation", 2), request_body(7), builder(7))
        self.assertEqual(listing(root.path), before)

    def alter(self, root, change):
        path = root.path / "pending" / f"{ident('operation', 2)}.json"
        value = json.loads(path.read_bytes())
        change(value)
        path.write_bytes(canonical_json(value))

    def refused(self, root, failure, state, message):
        before = listing(root.path)
        diagnosis = diagnose(root)
        self.assertEqual(diagnosis.state, state)
        self.assertRegex(diagnosis.detail, message)
        with self.assertRaisesRegex(failure, f"recovery refused \\({state}\\)"):
            recover(root)
        with self.assertRaises(failure):
            submit(root, ident("operation", 2), request_body(2), builder(2))
        self.assertEqual(listing(root.path), before)
        self.expect_view_is_first(root)

    def expect_view_is_first(self, root):
        view = load(root)
        self.assertEqual((view.pointer.sequence, dict(view.projections)),
                         (1, {QUAL_1: projection(1)}))

    def test_altered_intents_are_refused_and_nothing_changes(self):
        other = str(digest_bytes(b"other"))
        changes = (
            (lambda v: v["after"].update(manifest=other), "generations/.* differs"),
            (lambda v: v["after"].update(transaction=other), "transactions/.* differs"),
            (lambda v: v.update(projections=[other]), "pending/.*|not staged"),
            (lambda v: v.update(schema=2), "unknown pending intent schema"),
            (lambda v: v.update(extra=1), "missing or unknown fields"),
            (lambda v: v.update(operation=str(ident("operation", 5))), "name differs"),
            (lambda v: v["after"].update(sequence=5), "one generation step"),
        )
        for index, (change, message) in enumerate(changes):
            root = self.interrupted("manifest:after:publish")
            self.alter(root, change)
            with self.subTest(index=index):
                if index == 2:
                    # An unstaged projection digest makes the attempt incomplete, so it
                    # is abandoned rather than published with content nobody staged.
                    self.assertEqual(diagnose(root).state, "abandon")
                    self.assertEqual(recover(root).state, "abandon")
                    self.expect_generation(root, 1, 1)
                else:
                    self.refused(root, IntegrityFailure, "damaged", message)

    def test_noncanonical_intent_bytes_are_damaged(self):
        root = self.interrupted("manifest:after:publish")
        path = root.path / "pending" / f"{ident('operation', 2)}.json"
        path.write_bytes(path.read_bytes() + b"\n")
        self.refused(root, IntegrityFailure, "damaged", "canonical")

    def test_edited_policy_or_staged_file_is_refused(self):
        for folder in ("policy", "projections", "generations", "transactions"):
            root = self.interrupted("manifest:after:publish")
            names = set(os.listdir(root.path / folder))
            reference = self.fresh()
            target = sorted(names - set(os.listdir(reference.path / folder)))[0]
            path = root.path / folder / target
            path.write_bytes(path.read_bytes().replace(b"2", b"3", 1))
            with self.subTest(folder=folder):
                self.refused(root, IntegrityFailure, "damaged", f"{folder}/.* differs")

    def test_conflicting_noncooperating_root_change_is_refused(self):
        root = self.interrupted("manifest:after:publish")
        path = root.path / "root.json"
        value = json.loads(path.read_bytes())
        value["generation"] = str(ident("generation", 77))
        path.write_bytes(canonical_json(value))
        before = listing(root.path)
        self.assertEqual(diagnose(root).state, "contradictory")
        with self.assertRaisesRegex(Conflict, "recovery refused \\(contradictory\\)"):
            recover(root)
        self.assertEqual(listing(root.path), before)

    def test_two_pending_intents_are_ambiguous(self):
        root = self.interrupted("manifest:after:publish")
        pending = root.path / "pending"
        original = pending / f"{ident('operation', 2)}.json"
        (pending / f"{ident('operation', 3)}.json").write_bytes(original.read_bytes())
        before = listing(root.path)
        self.assertEqual(diagnose(root).state, "ambiguous")
        with self.assertRaisesRegex(Conflict, "recovery refused \\(ambiguous\\)"):
            recover(root)
        with self.assertRaisesRegex(Conflict, "another operation's publication is pending"):
            submit(root, ident("operation", 2), request_body(2), builder(2))
        self.assertEqual(listing(root.path), before)

    def test_published_generation_with_missing_content_is_damaged_not_cleaned(self):
        root = self.interrupted("root:after:publish")
        manifest = root.path / "generations" / f"{ident('generation', 2)}.json"
        manifest.unlink()
        before = listing(root.path)
        self.assertEqual(diagnose(root).state, "damaged")
        with self.assertRaises(IntegrityFailure):
            recover(root)
        self.assertEqual(listing(root.path), before)

    def test_orphan_transaction_beyond_the_head_is_not_a_receipt(self):
        root = self.interrupted("manifest:after:publish")
        (root.path / "pending" / f"{ident('operation', 2)}.json").unlink()
        with self.assertRaisesRegex(IntegrityFailure, "not part of the published chain"):
            submit(root, ident("operation", 2), request_body(2), builder(2))

    def test_orphan_at_or_below_the_head_is_not_an_original_receipt(self):
        # A noncooperating removal leaves a complete but unpublished branch.
        # Publishing other requests can put its sequence at or below the head;
        # its valid filename, body and manifest still do not prove publication.
        root = self.interrupted("manifest:after:publish")
        (root.path / "pending" / f"{ident('operation', 2)}.json").unlink()
        for number in (3, 4):
            latest = submit(root, ident("operation", number), request_body(number),
                            builder(number))
            before = listing(root.path)
            with self.subTest(head_sequence=latest.pointer.sequence):
                with self.assertRaisesRegex(IntegrityFailure, "not part of the published chain"):
                    lookup(root, ident("operation", 2), request_body(2))
                with self.assertRaisesRegex(IntegrityFailure, "not part of the published chain"):
                    submit(root, ident("operation", 2), request_body(2), builder(2))
                self.assertEqual(read_root(root), latest.pointer)
                self.assertEqual(listing(root.path), before)
                self.assertEqual(lookup(root, ident("operation", number), request_body(number)),
                                 Receipt(latest.pointer, True))


class KilledProcesses(Store):
    def test_sigkill_at_every_publication_boundary_then_retry_publishes_exactly_once(self):
        names = self.checkpoints()
        # 38, and since 32.02 a lock re-check before each of the 6 durable writes.
        self.assertEqual(len(names), 44)
        self.assertEqual(sum(n.endswith(":before:lock-check") for n in names), 6)
        switch = names.index("root:after:publish")
        staged = names.index("manifest:after:publish")
        for index, point in enumerate(names):
            root = self.fresh()
            result = self.run_worker(root.path, "submit", 2, index)
            with self.subTest(point=point, index=index):
                self.assertEqual((result.signal, output(result)), (signal.SIGKILL, ""))
                crashed = read_root(root)
                self.assertEqual(crashed.sequence, 2 if index >= switch else 1)
                state = diagnose(root).state
                self.assertEqual(state, (
                    "clean" if index == len(names) - 1 or index < names.index(
                        "intent:after:publish")
                    else "cleanup" if index >= switch
                    else "roll_forward" if index >= staged else "abandon"))
                retry = submit(root, ident("operation", 2), request_body(2), builder(2))
                self.assertEqual(retry.replayed, index >= staged)
                self.assertEqual(retry.pointer, read_root(root))
                if index >= switch:
                    # Success was durable before the process died without output:
                    # the retry returns that original receipt.
                    self.assertEqual(retry.pointer, crashed)
                self.expect_generation(root, 2, 2)
                self.assertFalse([name for _, _, files in os.walk(root.path) for name in files
                                  if name.startswith(".tmp-")])
                again = self.run_worker(root.path, "submit", 2, -1)
                self.assertEqual(again.returncode, 0)
                report = json.loads(output(again))
                self.assertEqual((report["sequence"], report["replayed"], report["checkpoints"],
                                  report["transaction"]),
                                 (2, True, [], str(retry.pointer.transaction)))
                self.expect_generation(root, 2, 2)

    def test_killed_process_releases_the_lock_and_another_process_recovers(self):
        names = self.checkpoints()
        root = self.fresh()
        self.assertEqual(self.run_worker(root.path, "submit", 2,
                                         names.index("root:before:publish")).signal,
                         signal.SIGKILL)
        result = self.run_worker(root.path, "recover")
        self.assertEqual((result.returncode, json.loads(output(result))),
                         (0, {"state": "roll_forward", "operation": str(ident("operation", 2))}))
        self.expect_generation(root, 2, 2)

    def test_competing_recovery_workers_recover_once(self):
        root = self.interrupted("manifest:after:publish")
        with ProcessBarrier() as barrier:
            with self.run_worker(root.path, "recover", "pause", barrier=barrier) as first:
                barrier.wait_until("recovering", timeout=30)
                # The first worker holds the lock inside recovery; a competitor
                # cannot act and a read-only diagnosis still works.
                second = self.run_worker(root.path, "recover")
                self.assertEqual(second.returncode, 3)
                self.assertEqual(json.loads(output(second))["error"], "conflict")
                self.assertIn("another writer holds the lock",
                              json.loads(output(second))["message"])
                self.assertEqual(diagnose(root).state, "roll_forward")
                with self.assertRaisesRegex(Conflict, "another writer holds the lock"):
                    recover(root)
                barrier.release("recovering", timeout=30)
                result = first.wait(timeout=30)
        self.assertEqual((result.returncode, json.loads(output(result))["state"]),
                         (0, "roll_forward"))
        third = self.run_worker(root.path, "recover")
        self.assertEqual(json.loads(output(third)), {"state": "clean", "operation": None})
        self.expect_generation(root, 2, 2)

    def test_worker_killed_while_holding_lock_during_recovery_leaves_recognized_state(self):
        root = self.interrupted("manifest:after:publish")
        with ProcessBarrier() as barrier:
            with self.run_worker(root.path, "recover", "pause", barrier=barrier) as first:
                barrier.wait_until("recovering", timeout=30)
                first.kill()
                self.assertEqual(first.wait(timeout=30).signal, signal.SIGKILL)
        with acquire_writer_lock(root):
            pass
        self.assertEqual(diagnose(root).state, "roll_forward")
        self.assertEqual(recover(root).state, "roll_forward")
        self.expect_generation(root, 2, 2)


if __name__ == "__main__":
    unittest.main()
