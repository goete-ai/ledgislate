"""Task 22.01: measured elapsed duration from real captured processes.

The injected clock supplies exact observations while the ordinary supervisor
still launches real children, captures their output and enforces real timeouts.
No imported or manually asserted result supplies a duration.
"""

from dataclasses import replace
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.codec import decode, encode
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.executions import CapturePolicy, Command
from ledgislate.domain.identity import canonical_json
from ledgislate.domain.provenance import issue_execution_receipt
from ledgislate.execution import runner as runner_module
from test_execution_runner import ExecutionFixture
from platform_support import requires_execution_capture


class NanosecondClock:
    def __init__(self, *values):
        self.values = iter(values)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return next(self.values)


class CapturedTiming(ExecutionFixture):
    def prepared(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        return candidate, case_id, ticket

    def capture(self, case_id, ticket, command, *, clock=None, **options):
        return self.ledger.run_candidate(
            self.root, case_id, ticket.id, command,
            destination=options.pop("destination", self.destination()),
            duration_clock=clock, **options)

    @requires_execution_capture
    def test_exact_injected_duration_survives_publication_and_excludes_finalization(self):
        candidate, case_id, ticket = self.prepared()
        witness = self.result_path("timed-child-finished")
        command = self.script(
            "import pathlib,sys,time; time.sleep(.02); "
            "pathlib.Path(sys.argv[1]).write_text('finished'); print('captured')", witness)
        clock = NanosecondClock(1_000_000_000, 1_250_678_912)
        original_finish = runner_module.ExecutionOutput.finish
        finalized = []

        def finish_after_timing(output, **kwargs):
            self.assertEqual(clock.calls, 2)
            self.assertEqual(witness.read_text(), "finished")
            finalized.append(output.stream)
            return original_finish(output, **kwargs)

        with mock.patch.object(runner_module.ExecutionOutput, "finish",
                               new=finish_after_timing):
            run = self.capture(case_id, ticket, command, clock=clock)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual(finalized, ["stdout", "stderr"])
        self.assertEqual((run.duration_ms, clock.calls), (250, 2))
        facts = dict(run.receipt.facts)
        self.assertEqual((facts["duration_ms"], facts["duration_method"]),
                         ("250", "monotonic_ns_v1"))
        self.assertEqual(json.loads(facts["process"])["duration_ms"], 250)
        self.assertEqual(decode(encode(run)), run)

    @requires_execution_capture
    def test_real_default_clock_measures_a_sleeping_child(self):
        candidate, case_id, ticket = self.prepared()
        command = self.script("import time; time.sleep(.03)")
        run = self.capture(case_id, ticket, command)
        self.assert_finished(run, candidate, ticket, command)
        self.assertIs(type(run.duration_ms), int)
        self.assertGreaterEqual(run.duration_ms, 30)

    @requires_execution_capture
    def test_zero_millisecond_observation_is_distinct_from_unknown(self):
        candidate, case_id, ticket = self.prepared()
        command = self.script("print('submillisecond injected observation')")
        clock = NanosecondClock(5_000_000, 5_999_999)
        run = self.capture(case_id, ticket, command, clock=clock)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual((run.duration_ms, clock.calls), (0, 2))

    @requires_execution_capture
    def test_nonzero_exit_keeps_its_measured_duration(self):
        candidate, case_id, ticket = self.prepared()
        command = self.script("import sys; print('failure output'); sys.exit(7)")
        clock = NanosecondClock(0, 93_000_000)
        run = self.capture(case_id, ticket, command, clock=clock)
        self.assert_finished(run, candidate, ticket, command, code=7)
        self.assertEqual((run.duration_ms, clock.calls), (93, 2))

    @requires_execution_capture
    def test_real_timeout_is_independent_of_the_injected_duration_clock(self):
        _, case_id, ticket = self.prepared()
        clock = NanosecondClock(0, 400_000_000)
        run = self.capture(
            case_id, ticket, self.script("import time; time.sleep(20)"), clock=clock,
            capture_policy=CapturePolicy(timeout_ms=60, terminate_grace_ms=50,
                                         drain_timeout_ms=100))
        self.assertEqual((run.state, run.termination_reason), ("interrupted", "timeout"))
        self.assertIsNotNone(run.returncode)
        self.assertEqual((run.duration_ms, clock.calls), (400, 2))
        self.assertEqual(dict(run.receipt.facts)["duration_ms"], "400")

    @requires_execution_capture
    def test_prelaunch_cancellation_never_samples_or_invents_duration(self):
        _, case_id, ticket = self.prepared()
        cancel = threading.Event()
        cancel.set()
        clock = NanosecondClock()
        run = self.capture(case_id, ticket, self.script("raise AssertionError('must not run')"),
                           clock=clock, cancel=cancel)
        self.assertEqual((run.state, run.termination_reason), ("interrupted", "cancelled"))
        self.assertIsNone(run.pid)
        self.assertIsNone(run.duration_ms)
        self.assertIsNone(run.receipt)
        self.assertEqual(clock.calls, 0)

    @requires_execution_capture
    def test_failed_launch_has_no_measured_duration_or_receipt(self):
        _, case_id, ticket = self.prepared()
        clock = NanosecondClock(1_000_000)
        run = self.capture(case_id, ticket,
                           Command((str(self.base / "executable-does-not-exist"),)), clock=clock)
        self.assertEqual(run.state, "launch_failed")
        self.assertIsNone(run.pid)
        self.assertIsNone(run.returncode)
        self.assertIsNone(run.duration_ms)
        self.assertIsNone(run.receipt)
        self.assertEqual(clock.calls, 1)

    @requires_execution_capture
    def test_terminal_retry_never_resamples_the_clock_or_reruns_the_process(self):
        _, case_id, ticket = self.prepared()
        destination = self.destination()
        command = self.script("print('exactly one captured invocation')")
        clock = NanosecondClock(0, 120_000_000)
        run = self.capture(case_id, ticket, command, clock=clock, destination=destination)
        unused = NanosecondClock()
        replay = self.capture(case_id, ticket, command, clock=unused, destination=destination)
        self.assertEqual(replay, run)
        self.assertEqual((clock.calls, unused.calls), (2, 0))

    @requires_execution_capture
    def test_bad_clock_observations_remain_unknown_and_do_not_lose_parent_exit(self):
        _, candidate = self.snapshot()
        for ended in (True, 1.25, -1, 9_000_000):
            with self.subTest(ended=ended):
                case_id, ticket = self.open(candidate)
                clock = NanosecondClock(10_000_000, ended)
                run = self.capture(case_id, ticket, self.script("print('observed')"), clock=clock)
                self.assertEqual((run.state, run.returncode, run.termination_reason),
                                 ("incomplete", 0, "timing_error"))
                self.assertIsNone(run.duration_ms)
                self.assertIn("process duration unavailable", run.error)
                self.assertEqual(clock.calls, 2)
                self.assertEqual(dict(run.receipt.facts)["duration_ms"], "unknown")

    def test_invalid_clock_is_rejected_before_claiming_or_materializing(self):
        _, case_id, ticket = self.prepared()
        destination = self.destination()
        with self.assertRaisesRegex(InvalidRequest, "duration_clock"):
            self.capture(case_id, ticket, self.script("pass"), clock=17, destination=destination)
        self.assertFalse(destination.exists())
        self.assertEqual(self.ledger.load_cases(self.root).get(case_id).executions, ())

    @requires_execution_capture
    def test_duration_cannot_disagree_with_the_runner_receipt(self):
        _, case_id, ticket = self.prepared()
        run = self.capture(case_id, ticket, self.script("pass"),
                           clock=NanosecondClock(0, 24_000_000))
        for value in (-1, True, 24.0, 25):
            with self.subTest(value=value), self.assertRaises(InvalidRequest):
                replace(run, duration_ms=value)
        receipt = issue_execution_receipt(
            run.receipt.run_id, run.receipt.candidate_id, run.receipt.epoch,
            tuple((key, value) for key, value in run.receipt.facts if key != "duration_method"))
        with self.assertRaisesRegex(InvalidRequest, "monotonic clock method"):
            replace(run, receipt=receipt)

    @requires_execution_capture
    def test_historical_captured_record_without_duration_stays_unknown_on_decode(self):
        _, case_id, ticket = self.prepared()
        run = self.capture(case_id, ticket, self.script("pass"),
                           clock=NanosecondClock(0, 24_000_000))
        old_facts = dict(run.receipt.facts)
        del old_facts["duration_ms"]
        del old_facts["duration_method"]
        process = json.loads(old_facts["process"])
        del process["duration_ms"]
        old_facts["process"] = canonical_json(process).decode()
        receipt = issue_execution_receipt(run.receipt.run_id, run.receipt.candidate_id,
                                          run.receipt.epoch, tuple(old_facts.items()))
        historical = replace(run, duration_ms=None, receipt=receipt)
        old_encoded = encode(historical)
        del old_encoded["duration_ms"]
        restored = decode(old_encoded)
        self.assertEqual(restored, historical)
        self.assertIsNone(restored.duration_ms)
        self.assertEqual(restored.output_capture, "complete")

    @requires_execution_capture
    def test_timed_receipt_cannot_lose_its_null_or_omitted_primitive_duration(self):
        _, case_id, ticket = self.prepared()
        run = self.capture(case_id, ticket, self.script("pass"),
                           clock=NanosecondClock(0, 24_000_000))
        with self.assertRaisesRegex(InvalidRequest, "unknown duration"):
            replace(run, duration_ms=None)
        for omitted in (False, True):
            with self.subTest(omitted=omitted):
                encoded = encode(run)
                if omitted:
                    del encoded["duration_ms"]
                else:
                    encoded["duration_ms"] = None
                with self.assertRaisesRegex(InvalidRequest, "unknown duration"):
                    decode(encoded)

    @requires_execution_capture
    def test_unsupported_timing_method_accepts_only_explicit_unknown_duration(self):
        _, case_id, ticket = self.prepared()
        run = self.capture(case_id, ticket, self.script("pass"),
                           clock=NanosecondClock(0, 24_000_000))
        facts = dict(run.receipt.facts)
        facts["duration_method"] = "unsupported_clock_v1"

        def receipt():
            return issue_execution_receipt(run.receipt.run_id, run.receipt.candidate_id,
                                            run.receipt.epoch, tuple(facts.items()))

        with self.assertRaisesRegex(InvalidRequest, "monotonic clock method"):
            replace(run, receipt=receipt())
        with self.assertRaisesRegex(InvalidRequest, "unknown duration"):
            replace(run, duration_ms=None, receipt=receipt())
        del facts["duration_ms"]
        with self.assertRaisesRegex(InvalidRequest, "unknown duration"):
            replace(run, duration_ms=None, receipt=receipt())
        facts["duration_ms"] = "unknown"
        process = json.loads(facts["process"])
        process["duration_ms"] = None
        facts["process"] = canonical_json(process).decode()
        unknown = replace(run, duration_ms=None, receipt=receipt())
        self.assertIsNone(unknown.duration_ms)
        self.assertEqual(decode(encode(unknown)), unknown)


if __name__ == "__main__":
    unittest.main()
