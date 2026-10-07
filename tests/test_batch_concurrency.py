"""09.04: granular concurrent batches and durable, exact retry receipts.

Every race uses two separate processes stopped at a named pre-publication
barrier, not sleeps or repeated scheduling guesses. The fault rows kill a real
CLI process at a durable publication boundary and recover in other processes.
Expected final gate selections/epochs are independent of receipt reconstruction.
"""

import copy
from dataclasses import asdict
import json
from pathlib import Path
import signal
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.domain.identity import parse_id
from ledgislate.domain.records import decode_envelope
from ledgislate.services.batches import operation_id, parse_request
from ledgislate.storage.files import admit_root
from ledgislate.storage.inspection import withdraw
from ledgislate.storage.publication import read_root
from ledgislate.storage.recovery import diagnose
from test_cli_recording import RecordingFixture, WAIVABLE
from tools.checks.process import ProcessBarrier, run_process

WORKER = str(Path(__file__).resolve().parent / "batch_worker.py")
GATES = ("review/diff", "test/integration", "test/unit")


def wire(value):
    """Compare tuples in API dataclasses with their JSON array equivalents."""
    return json.loads(json.dumps(value))


class BatchFixture(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.ledger = api.Ledger.open(str(self.state))
        self.worker_number = 0
        self.request_number = 0

    def snapshot(self):
        return self.ledger.qualification(self.case).snapshot()

    def batch(self, request_id, gates, *, snapshot=None, conservative=False):
        snapshot = self.snapshot() if snapshot is None else snapshot
        expected = snapshot.revision if conservative else snapshot.expected(gates)
        return self.ledger.batch(request_id=request_id, expected={self.case: expected})

    def record(self, request_id, gate, *, snapshot=None, conservative=False):
        return self.batch(request_id, [gate], snapshot=snapshot, conservative=conservative).record(
            qualification=self.case, gate=gate, outcome="passed",
            messages=[f"independently completed {request_id}"])

    def reset(self, request_id, gate, *, snapshot=None):
        return self.batch(request_id, [gate], snapshot=snapshot).reset(
            qualification=self.case, gates=[gate], reason=f"requalify {request_id}")

    def request_file(self, batch):
        self.request_number += 1
        path = self.base / f"batch-{self.request_number}.json"
        value = batch.request() if hasattr(batch, "request") else batch
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def worker(self, action, *arguments, barrier=None):
        self.worker_number += 1
        command = [sys.executable, "-B", WORKER, str(self.state), action, *map(str, arguments)]
        options = {"cwd": self.base, "output_dir": self.base / f"worker-{self.worker_number}",
                   "env": self.env}
        if barrier is not None:
            return barrier.spawn(command, **options)
        return run_process(command, timeout=60, **options)

    def report(self, process, *, status=0):
        stdout = Path(process.stdout).read_text(encoding="utf-8")
        stderr = Path(process.stderr).read_text(encoding="utf-8")
        self.assertFalse(process.timed_out, (stdout, stderr))
        self.assertEqual(process.returncode, status, (stdout, stderr))
        return json.loads(stdout if stdout else stderr)

    def receipt(self, report):
        result = report["result"]
        publication = report["publication"]
        # The CLI also carries publication identity in its versioned envelope.
        return {name: result[name] if name in result else publication[name]
                for name in ("request_id", "state", "generation", "sequence", "fingerprint",
                             "effects", "bindings")}

    def race(self, first, second, *, second_status=0, first_interface="json",
             second_interface="python"):
        first_path, second_path = self.request_file(first), self.request_file(second)
        with ProcessBarrier() as left, ProcessBarrier() as right:
            with self.worker("apply", "--request", first_path, "--interface", first_interface,
                             "--pause", "before-transaction", barrier=left) as one:
                # The lookup lock is deliberately nonblocking. Bring the first
                # request through lookup before starting the second, then hold
                # both outside publication; incidental lookup contention cannot
                # substitute for the semantic concurrency result being tested.
                left.wait_until("before-transaction", timeout=30)
                with self.worker("apply", "--request", second_path, "--interface", second_interface,
                                 "--pause", "before-transaction", barrier=right) as two:
                    right.wait_until("before-transaction", timeout=30)
                    left.release("before-transaction", timeout=30)
                    first_report = self.report(one.wait(timeout=30))
                    right.release("before-transaction", timeout=30)
                    second_report = self.report(two.wait(timeout=30), status=second_status)
        return first_report, second_report

    def assert_single_receipt(self, batch):
        request = parse_request(json.dumps(batch.request()).encode())
        operation = operation_id(request)
        envelopes = [decode_envelope(path.read_bytes())
                     for path in (self.state / "transactions").glob("*.json")]
        own = [item for item in envelopes if item.operation == operation]
        self.assertEqual(len(own), 1, "a request published more than one transaction")
        receipts = [record for record in own[0].records if record.kind == "batch_receipt"]
        self.assertEqual(len(receipts), 1, "the publication must include exactly one durable receipt")
        self.assertEqual(receipts[0].id, str(operation))
        return own[0]

    def assert_replay(self, replay, original):
        observed, expected = wire(asdict(replay)), wire(asdict(original))
        self.assertEqual(observed, {**expected, "state": "replayed"})

    def refresh_policy(self, source, request_id):
        path = self.base / f"{request_id}.md"
        path.write_text(source, encoding="utf-8")
        dry = self.cli("policy", "refresh", "--qualification", self.case, "--catalogue",
                       str(path), "--reason", request_id, "--dry-run")["result"]
        accepted = tuple(value for item in dry["change"]["narrowings"]
                         for value in ("--accept-narrowing", item))
        return self.cli("policy", "refresh", "--qualification", self.case, "--catalogue",
                        str(path), "--reason", request_id, "--expect-revision",
                        str(dry["expected_revision"]), "--expect-policy", dry["expected_policy"],
                        "--request-id", request_id, *accepted)["result"]


class ConcurrentBatches(BatchFixture):
    def test_disjoint_gate_results_from_one_snapshot_both_survive(self):
        before = self.snapshot()
        first = self.record("integration", "test/integration", snapshot=before)
        second = self.record("unit", "test/unit", snapshot=before)
        reports = self.race(first, second)
        receipts = [self.receipt(report) for report in reports]
        self.assertEqual([r["state"] for r in receipts], ["published", "published"])
        self.assertEqual(receipts[1]["sequence"], receipts[0]["sequence"] + 1)
        after = self.snapshot()
        self.assertEqual(after.revision, before.revision + 2)
        self.assertEqual([(r.gate, r.epoch, r.outcome, r.current) for r in after.results],
                         [("test/integration", 0, "passed", True),
                          ("test/unit", 0, "passed", True)])
        # The second receipt describes its actual newer input generation, while
        # the granular request is still exactly the one built from `before`.
        self.assertEqual(receipts[0]["bindings"][0]["before_revision"], before.revision)
        self.assertEqual(receipts[1]["bindings"][0]["before_revision"], before.revision + 1)
        for batch in (first, second):
            self.assert_single_receipt(batch)

    def test_conservative_revision_still_conflicts_on_disjoint_result(self):
        before = self.snapshot()
        first = self.record("first", "test/integration", snapshot=before)
        second = self.record("coarse", "test/unit", snapshot=before, conservative=True)
        _, refused = self.race(first, second, second_status=2)
        self.assertEqual(refused["error"]["code"], "conflict")
        self.assertEqual([(r.gate, r.outcome) for r in self.snapshot().results],
                         [("test/integration", "passed")])

    def test_overlapping_results_do_not_overwrite_a_concurrent_selection(self):
        before = self.snapshot()
        first = self.record("winner", "test/unit", snapshot=before)
        second = self.record("loser", "test/unit", snapshot=before)
        accepted, refused = self.race(first, second, second_status=2)
        self.assertEqual(refused["error"]["code"], "conflict")
        result_id = dict(self.receipt(accepted)["effects"][0]["facts"])["result"]
        after = self.snapshot()
        self.assertEqual([(r.id, r.current) for r in after.results], [(result_id, True)])
        self.assertEqual((after.gate("test/unit").epoch, after.gate("test/unit").selected),
                         (0, result_id))

    def test_reset_wins_then_old_epoch_result_cannot_clear(self):
        before = self.snapshot()
        first = self.reset("reset-first", "test/unit", snapshot=before)
        second = self.record("stale-result", "test/unit", snapshot=before)
        _, refused = self.race(first, second, second_status=2)
        self.assertEqual(refused["error"]["code"], "conflict")
        after = self.snapshot()
        self.assertEqual((after.gate("test/unit").epoch, after.gate("test/unit").selected,
                          after.gate("test/unit").ready, after.results), (1, None, False, ()))

    def test_result_wins_then_stale_reset_does_not_erase_it(self):
        before = self.snapshot()
        first = self.record("result-first", "test/unit", snapshot=before)
        second = self.reset("stale-reset", "test/unit", snapshot=before)
        _, refused = self.race(first, second, second_status=2)
        self.assertEqual(refused["error"]["code"], "conflict")
        after = self.snapshot()
        self.assertEqual((after.gate("test/unit").epoch, after.gate("test/unit").ready,
                          len(after.results)), (0, True, 1))

    def test_disjoint_reset_and_result_both_survive(self):
        before = self.snapshot()
        first = self.reset("integration-reset", "test/integration", snapshot=before)
        second = self.record("unit-result", "test/unit", snapshot=before)
        reports = self.race(first, second)
        self.assertEqual([self.receipt(r)["state"] for r in reports], ["published", "published"])
        after = self.snapshot()
        self.assertEqual((after.gate("test/integration").epoch,
                          after.gate("test/integration").ready,
                          after.gate("test/unit").epoch, after.gate("test/unit").ready),
                         (1, False, 0, True))

    def test_disjoint_resets_preserve_both_epoch_changes(self):
        before = self.snapshot()
        first = self.reset("integration-reset", "test/integration", snapshot=before)
        second = self.reset("unit-reset", "test/unit", snapshot=before)
        self.race(first, second)
        self.assertEqual({gate.id: gate.epoch for gate in self.snapshot().gates},
                         {"review/diff": 0, "test/integration": 1, "test/unit": 1})

    def test_same_request_racing_returns_one_original_receipt(self):
        batch = self.record("same-request", "test/unit")
        reports = self.race(batch, batch)
        first, second = (self.receipt(report) for report in reports)
        self.assertEqual(second, {**first, "state": "replayed"})
        self.assertEqual(len(self.snapshot().results), 1)
        self.assert_single_receipt(batch)

    def test_same_request_with_different_body_racing_conflicts(self):
        before = self.snapshot()
        first = self.record("reused-id", "test/unit", snapshot=before)
        second = self.record("reused-id", "test/integration", snapshot=before)
        _, refused = self.race(first, second, second_status=2)
        self.assertEqual(refused["error"]["code"], "conflict")
        self.assertIn("different request body", refused["error"]["message"])
        self.assertEqual([(r.gate, r.current) for r in self.snapshot().results],
                         [("test/unit", True)])
        self.assert_single_receipt(first)


class DurableReceipts(BatchFixture):
    def test_exact_replay_survives_missing_inline_file_reset_and_removed_gate(self):
        batch = self.batch("record-original", ["test/unit"]).record(
            qualification=self.case, gate="test/unit", outcome="passed", files=[str(self.log)])
        original = batch.apply()
        self.assertTrue(original.bindings)
        self.log.unlink()
        self.reset("later-reset", "test/unit").apply()
        # The original target no longer exists in the current population. Its
        # receipt must still describe the actual original transaction, rather
        # than re-running validation against this newer qualification.
        self.refresh_policy(WAIVABLE.replace('"test/unit",', "", 1), "remove-unit")
        self.assertNotIn("test/unit", [gate.id for gate in self.snapshot().gates])
        root_before = read_root(admit_root(self.state))
        replay = batch.apply()
        self.assert_replay(replay, original)
        from_json = self.report(self.worker("apply", "--request", self.request_file(batch)))
        self.assertEqual(self.receipt(from_json), wire(asdict(replay)))
        self.assertEqual(read_root(admit_root(self.state)), root_before)
        self.assert_single_receipt(batch)

    def test_exact_replay_does_not_revalidate_withdrawn_staged_evidence(self):
        staged = self.ledger.stage(messages=["original report"])
        batch = self.batch("staged-result", ["test/unit"]).record(
            qualification=self.case, gate="test/unit", outcome="passed", evidence=staged)
        original = batch.apply()
        withdraw(admit_root(self.state), parse_id(staged[0].capture, "capture"),
                 "test withdrawal after publication")
        self.assertFalse(self.snapshot().gate("test/unit").ready)
        self.assert_replay(batch.apply(), original)
        self.assert_single_receipt(batch)

    def test_changed_body_conflicts_before_reading_unavailable_new_input(self):
        batch = self.record("original-id", "test/unit")
        original = batch.apply()
        changed = copy.deepcopy(batch.request())
        changed["operations"][0]["evidence"] = [{"file": str(self.base / "missing-input.log")}]
        path = self.request_file(changed)
        before = read_root(admit_root(self.state))
        report = self.report(self.worker("apply", "--request", path), status=2)
        self.assertEqual(report["error"]["code"], "conflict")
        self.assertIn("different request body", report["error"]["message"])
        self.assertEqual(read_root(admit_root(self.state)), before)
        self.assert_replay(batch.apply(), original)

    def test_reset_only_replay_retains_original_epoch_and_bindings(self):
        first = self.reset("reset-one", "test/unit")
        original = first.apply()
        self.reset("reset-two", "test/unit").apply()
        self.assertEqual(self.snapshot().gate("test/unit").epoch, 2)
        self.assertEqual(original.effects[0].facts, (("test/unit", "0->1"),))
        self.assert_replay(first.apply(), original)
        self.assert_single_receipt(first)

    def test_output_loss_after_durable_publication_retries_without_input_or_second_result(self):
        batch = self.batch("lost-output", ["test/unit"]).record(
            qualification=self.case, gate="test/unit", outcome="passed", files=[str(self.log)])
        preview = batch.preview()
        killed = self.worker("apply", "--request", self.request_file(batch),
                             "--kill", "after:cleanup")
        self.assertEqual((killed.signal, Path(killed.stdout).read_bytes()), (signal.SIGKILL, b""))
        self.assertEqual(Path(killed.stderr).read_bytes(), b"")
        pointer = read_root(admit_root(self.state))
        self.assertEqual(diagnose(admit_root(self.state)).state, "clean")
        self.log.unlink()
        replay = batch.apply()
        self.assertEqual((replay.state, replay.generation, replay.sequence, replay.fingerprint,
                          replay.effects),
                         ("replayed", str(pointer.generation), pointer.sequence,
                          preview.fingerprint, preview.effects))
        self.assertEqual(len(self.snapshot().results), 1)
        self.assertEqual(read_root(admit_root(self.state)), pointer)
        self.assert_single_receipt(batch)

    def test_multiple_recovery_processes_preserve_one_full_batch_receipt(self):
        before = self.snapshot()
        batch = self.batch("interrupted-batch", GATES, snapshot=before)
        batch.reset(qualification=self.case, gates=list(GATES), reason="repair runner")
        for gate in GATES:
            batch.record(qualification=self.case, gate=gate, outcome="passed",
                         files=[str(self.log)])
        preview = batch.preview()
        killed = self.worker("apply", "--request", self.request_file(batch),
                             "--kill", "manifest:after:publish")
        self.assertEqual((killed.signal, Path(killed.stdout).read_bytes()), (signal.SIGKILL, b""))
        self.assertEqual(Path(killed.stderr).read_bytes(), b"")
        root = admit_root(self.state)
        self.assertEqual(diagnose(root).state, "roll_forward")
        self.assertEqual(self.snapshot().revision, before.revision)
        # Once the transaction and receipt are staged, neither recovery nor an
        # exact retry needs the caller's original evidence source to remain.
        self.log.unlink()
        with ProcessBarrier() as barrier:
            with self.worker("recover", "--pause", "recover:roll_forward", barrier=barrier) as first:
                barrier.wait_until("recover:roll_forward", timeout=30)
                competing = self.report(self.worker("recover"), status=2)
                self.assertEqual(competing["error"]["code"], "conflict")
                self.assertIn("another writer holds the lock", competing["error"]["message"])
                self.assertEqual(diagnose(root).state, "roll_forward")
                barrier.release("recover:roll_forward", timeout=30)
                recovered = self.report(first.wait(timeout=30))
        self.assertEqual(recovered["state"], "roll_forward")
        self.assertEqual(self.report(self.worker("recover")), {"state": "clean", "operation": None})
        pointer = read_root(root)
        replay = batch.apply()
        self.assertEqual((replay.state, replay.generation, replay.sequence, replay.fingerprint,
                          replay.effects),
                         ("replayed", str(pointer.generation), pointer.sequence,
                          preview.fingerprint, preview.effects))
        self.assertEqual(len(replay.bindings), 1)
        self.assertEqual({gate.gate: (gate.before_epoch, gate.epoch)
                          for gate in replay.bindings[0].gates},
                         {gate: (0, 1) for gate in GATES})
        after = self.snapshot()
        self.assertTrue(after.ready)
        self.assertEqual([(r.gate, r.epoch, r.current) for r in after.results],
                         [(gate, 1, True) for gate in GATES])
        self.assertEqual(read_root(root), pointer)
        self.assert_single_receipt(batch)


if __name__ == "__main__":
    unittest.main()
