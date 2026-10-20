"""Task 10.02: truthful stored capture values and historical compatibility."""
from dataclasses import replace
from pathlib import Path
import shutil
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.codec import decode, encode
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.executions import (CapturePolicy, ExecutionRun, OutputCapture,
                                         claim_execution, finish_execution)
from ledgislate.domain.identity import TypedID, canonical_json, digest_bytes
from ledgislate.domain.provenance import issue_execution_receipt
from ledgislate.adapters.files.execution import CandidateExecutionSource
from ledgislate.execution import runner
from ledgislate.storage.cases import transact
from test_execution_runner import ExecutionFixture
from platform_support import requires_execution_capture


class CaptureValues(unittest.TestCase):
    def output(self, **changes):
        value = OutputCapture("stdout", str(TypedID("capture", "1" * 32)), "sha256:" + "2" * 64,
                              3, 3, True, True, False, False, None)
        return replace(value, **changes)

    def test_policy_is_immutable_and_round_trips_exactly(self):
        value = CapturePolicy(timeout_ms=1234, max_output_bytes=0,
                              terminate_grace_ms=1, drain_timeout_ms=2)
        self.assertEqual(decode(encode(value)), value)
        self.assertNotEqual(CapturePolicy(), value)

    def test_invalid_limits_are_refused_including_bool_and_float(self):
        for field in ("timeout_ms", "terminate_grace_ms", "drain_timeout_ms"):
            for value in (0, -1, True, 1.5, "100", 2_147_483_648):
                with self.subTest(field=field, value=value), self.assertRaises(InvalidRequest):
                    CapturePolicy(**{field: value})
        for value in (-1, True, 1.0, "10", (1 << 40) + 1):
            with self.subTest(value=value), self.assertRaises(InvalidRequest):
                CapturePolicy(max_output_bytes=value)

    def test_complete_binary_observation_round_trips(self):
        value = self.output()
        self.assertEqual(decode(encode(value)), value)
        self.assertEqual(self.output(stream="stderr").stream, "stderr")

    def test_partial_prefix_retains_identity_and_observed_count(self):
        value = self.output(size=2, observed_bytes=9, complete=False, truncated=True,
                            error="output quota exceeded")
        self.assertEqual(decode(encode(value)), value)
        self.assertEqual((value.size, value.observed_bytes), (2, 9))

    def test_missing_durable_output_has_no_fabricated_identity_or_size(self):
        value = self.output(capture_id=None, object_id=None, size=0,
                            complete=False, error="No space left on device")
        self.assertEqual(decode(encode(value)), value)

    def test_contradictory_completeness_or_identity_is_refused(self):
        invalid = ({"eof": False}, {"truncated": True}, {"interrupted": True},
                   {"error": "broken pipe"}, {"size": 2}, {"observed_bytes": 4},
                   {"capture_id": None}, {"object_id": None},
                   {"capture_id": None, "object_id": None, "size": 0},
                   {"size": 4}, {"size": True}, {"complete": 1},
                   {"complete": False}, {"stream": "combined"},
                   {"error": "\x00"})
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(InvalidRequest):
                self.output(**changes)

    def test_eof_after_interruption_is_still_incomplete(self):
        value = self.output(complete=False, interrupted=True)
        self.assertTrue(value.eof)
        self.assertFalse(value.complete)
        self.assertEqual(decode(encode(value)), value)


class StoredExecutionValues(ExecutionFixture):
    @requires_execution_capture
    def test_finished_run_rejects_cancellation_loss_shared_capture_and_wrong_signal(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        run = self.run_private(case_id, ticket, self.script("print('hello')"))
        self.assertEqual(decode(encode(run)), run)
        incomplete = replace(run.stdout, complete=False, interrupted=True)
        duplicate = replace(run.stderr, capture_id=run.stdout.capture_id)
        for changes in ({"cancel_signal": 15}, {"stdout": incomplete}, {"stderr": duplicate},
                        {"signal": 15}, {"capture_policy": CapturePolicy(max_output_bytes=1)},
                        {"process_ended_at": None}, {"pgid": run.pid + 1}):
            with self.subTest(changes=changes), self.assertRaises(InvalidRequest):
                replace(run, **changes)

    def legacy(self, *, terminal):
        """Publish a literal historical-format fixture, not a claimed real run."""
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        command, destination = self.script("raise AssertionError('must never rerun')"), self.destination()
        inputs = CandidateExecutionSource(self.root).prepare(candidate, destination)
        request = canonical_json({"schema": 1, "runner": "1", "qualification": str(case_id),
            "ticket": str(ticket.id), "command": {k: v for k, v in encode(command).items()
                                                       if k != "redacted_environment"}, "mode": "private",
            "location": str(destination), "require_immutable": True})
        started = ExecutionRun(ticket, command, str(digest_bytes(request)), inputs, 1)
        transact(self.root, runner._operation(ticket.id, "claim"), request,
                 lambda book: claim_execution(book, case_id, started))
        if terminal:
            receipt = issue_execution_receipt(str(ticket.id), ticket.candidate, ticket.epoch,
                                              (("request", started.request), ("runner", "1")))
            value = replace(started, state="finished", ended_at=2, returncode=0, receipt=receipt)
            transact(self.root, runner._operation(ticket.id, "finish"), request,
                     lambda book: finish_execution(book, case_id, value))
        else:
            value = started
        return case_id, ticket, command, destination, value

    def test_literal_legacy_values_decode_and_exact_retry_keeps_uncaptured_evidence(self):
        case_id, ticket, command, destination, value = self.legacy(terminal=True)
        encoded = encode(value)
        for key in ("capture_policy", "stdout", "stderr", "pid", "pgid", "process_started_at",
                    "process_ended_at", "signal", "cancel_signal", "termination_reason", "cleanup"):
            del encoded[key]
        self.assertEqual(decode(encoded), value)
        shutil.rmtree(destination)
        with mock.patch.object(runner, "capture_process", side_effect=AssertionError("unexpected run")):
            replay = self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                               destination=destination)
            self.assertEqual(replay, value)
            self.assertEqual((replay.output_capture, replay.stdout, replay.stderr),
                             ("not_captured", None, None))
            self.assertFalse(destination.exists())
            with self.assertRaises(Conflict):
                self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                          destination=destination, capture_policy=CapturePolicy())

    def test_legacy_unresolved_claim_is_not_executed_again(self):
        case_id, ticket, command, destination, _ = self.legacy(terminal=False)
        with mock.patch.object(runner, "capture_process", side_effect=AssertionError("unexpected run")):
            with self.assertRaisesRegex(Conflict, "unresolved process"):
                self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                          destination=destination)


if __name__ == "__main__":
    unittest.main()
