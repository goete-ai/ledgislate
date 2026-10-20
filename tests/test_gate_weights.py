"""Task 22.01: gate estimates from real retained executions, never result claims.

Every timed sample below runs a real subprocess through FileLedger. The separate
duration clock supplies exact nanosecond observations; process supervision still
uses its real liveness clock. Literal expected medians and run identities do not
come from the production statistic. Declared matrix/environment labels are
fixture dimensions, not claims that another operating system was executed.
"""

from dataclasses import FrozenInstanceError, fields, is_dataclass, replace
import contextlib
import io
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.files.execution import CandidateExecutionSource
from ledgislate.adapters.files.workspace import capture_fileset
from ledgislate.api import v1 as api
from ledgislate.cli import main as cli_main
from ledgislate.domain.cases import open_case
from ledgislate.domain.catalogue import AuthoredWeight
from ledgislate.domain.contracts import Gate, Projection, Qualification, evaluate, reset
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.executions import (CapturePolicy, Command, ExecutionRun,
                                         claim_execution, finish_execution)
from ledgislate.domain.identity import canonical_json, digest_bytes
from ledgislate.domain.provenance import Origin, issue_execution_receipt
from ledgislate.domain.results import record_result
from ledgislate.domain.revisions import gate_revisions
from ledgislate.domain.tickets import issue_ticket
from ledgislate.domain.weights import gate_weight
from ledgislate.execution import runner as runner_module
from ledgislate.services.policy import create_qualification, propose_refresh
from ledgislate.wiring import FileLedger
from test_execution_runner import ExecutionFixture
from test_policy_revisions import gate, profile
from test_storage_files import listing
from platform_support import requires_execution_capture


def source(*, weight=None, text=None, matrix=None):
    metadata = {"inputs": {"mode": "candidate"}}
    if weight is not None:
        metadata["weight"] = weight
    if matrix is not None:
        metadata["matrix"] = matrix
    return gate("check", text=text, **metadata) + profile(("check",))


class WeightFixture(ExecutionFixture):
    def setUp(self):
        super().setUp()
        self.workspaces = {}

    def new_case(self, *, authored=None, rows=("check",)):
        work, candidate = self.snapshot(name=f"weight-source-{next(self.numbers)}")
        case_id = self.fresh_id("qualification")
        projection = Projection((("candidate", str(candidate.content_id)),))
        qualification = create_qualification(Qualification(
            str(case_id), candidate.admitted(), "unfrozen",
            tuple(Gate(name, 0, projection) for name in rows)),
            source() if authored is None else authored, "commit")

        def change(book):
            value = open_case(book, qualification, f"none:weights-{case_id}",
                              case_id=case_id)
            return self.with_case(value, replace(value.get(case_id), candidates=(candidate,)))

        self.publish(change)
        self.workspaces[case_id] = work
        return case_id

    def case(self, case_id):
        return self.ledger.load_cases(self.root).get(case_id)

    def ticket(self, case_id, gate_id="check", *, environment=()):
        ticket_id = self.fresh_id("ticket")
        request = str(digest_bytes(canonical_json({"ticket": str(ticket_id)})))
        book = self.publish(lambda value: issue_ticket(
            value, case_id, gate_id, ticket_id=ticket_id, request=request,
            environment=environment)[0])
        return next(row for row in book.get(case_id).tickets if row.id == ticket_id)

    def run_ms(self, case_id, milliseconds, *, gate_id="check", environment=(),
               command=None, workspace=False, **settings):
        ticket = self.ticket(case_id, gate_id, environment=environment)
        # Two samples are the duration seam's contract. This clock cannot end a
        # child, trigger its timeout or make an unexecuted command look finished.
        clock = mock.Mock(side_effect=(4_000_000_000,
                                       4_000_000_000 + milliseconds * 1_000_000))
        location = ({"workspace": self.workspaces[case_id], "require_immutable": False}
                    if workspace else {"destination": self.destination()})
        run = self.ledger.run_candidate(
            self.root, case_id, ticket.id, command or self.script("pass"),
            duration_clock=clock, **location, **settings)
        if run.pid is not None:
            self.assertEqual(clock.call_count, 2)
            self.assertEqual(run.duration_ms, milliseconds)
        else:
            self.assertEqual(clock.call_count, 0)
            self.assertIsNone(run.duration_ms)
        self.assertEqual(self.case(case_id).executions[-1], run)
        return run

    def refresh(self, case_id, authored):
        def change(book):
            old = book.get(case_id)
            updated = propose_refresh(
                old.qualification, authored, reason="weight integration fixture",
                expected_revision=old.qualification.revision,
                expected_policy_id=old.qualification.policy_id)
            return self.with_case(book, replace(old, qualification=updated))
        self.publish(change)

    def record_claim(self, case_id, *, kind="manual_assertion", duration="1"):
        ticket = self.ticket(case_id)
        if kind == "captured_execution":
            # A receipt attached to a result is not a captured ExecutionRun.
            # This is an explicit trusted-code fixture, not a real measurement.
            receipt = issue_execution_receipt(str(ticket.id), ticket.candidate, ticket.epoch,
                (("duration_ms", duration), ("duration_method", "monotonic_ns_v1")))
            origin = Origin(kind, claimed_run=str(ticket.id),
                            claimed_candidate=ticket.candidate, claimed_epoch=ticket.epoch,
                            execution=receipt)
        else:
            origin = Origin(kind, actor="fixture", claimed_run="asserted-duration-" + duration,
                            claimed_candidate=ticket.candidate, claimed_epoch=ticket.epoch,
                            verification=(("duration_ms", duration),))
        self.publish(lambda book: record_result(
            book, case_id, ticket.id, result_id="claimed-" + str(ticket.id), outcome="passed",
            evidence=(), origin=origin))

    def status(self, case_id, *options, human=False, expected=0, warning=""):
        stdout, stderr = io.StringIO(), io.StringIO()
        arguments = ["status", "--state-root", str(self.root.path),
                     "--qualification", str(case_id), *options]
        if not human:
            arguments.append("--json")
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli_main(arguments, ledger=self.ledger)
        self.assertEqual(code, expected, stdout.getvalue() + stderr.getvalue())
        if expected:
            return json.loads(stderr.getvalue()) if not human else stderr.getvalue()
        # Task 22.03: human output adds one advisory line for an exceeded ceiling.
        self.assertEqual(stderr.getvalue(), warning if human else "")
        return stdout.getvalue() if human else json.loads(stdout.getvalue())["result"]

    def assert_frozen(self, value):
        if value is None or type(value) in (str, int, bool):
            return
        if type(value) is tuple:
            for item in value:
                self.assert_frozen(item)
            return
        self.assertTrue(is_dataclass(value))
        self.assertFalse(hasattr(value, "__dict__"))
        for field in fields(value):
            with self.assertRaises(FrozenInstanceError):
                setattr(value, field.name, None)
            self.assert_frozen(getattr(value, field.name))


class CapturedGateWeights(WeightFixture):
    @requires_execution_capture
    def test_latest_five_real_captures_have_literal_median_and_exact_trace(self):
        case_id = self.new_case()
        before = self.case(case_id)
        runs = [self.run_ms(case_id, value) for value in (8000, 9000, 2, 3, 4, 5, 6)]
        after = self.case(case_id)
        weight = gate_weight(after, "check")
        self.assertEqual((weight.source, weight.duration_ms, weight.rule),
                         ("measured", 4, "median_last_5_successful_captures_v1"))
        self.assertEqual(
            [(sample.run_id, sample.request, sample.candidate, sample.epoch, sample.duration_ms)
             for sample in weight.samples],
            [(str(run.ticket.id), run.request, run.ticket.candidate, 0, milliseconds)
             for run, milliseconds in zip(runs[-5:], (2, 3, 4, 5, 6))])
        self.assertEqual([(row.run_id, row.reason) for row in weight.excluded],
                         [(str(run.ticket.id), "outside_recent_window") for run in runs[:2]])
        self.assertEqual(len(weight.environments), 1)
        cohort = weight.environments[0]
        self.assertEqual((weight.environment, cohort.duration_ms, cohort.samples),
                         (cohort.id, 4, weight.samples))
        self.assertEqual((cohort.ticket_environment, cohort.command_environment,
                          cohort.argv, cohort.cwd, cohort.executable,
                          cohort.execution_mode, cohort.materialization_profile),
                         ((), (), runs[0].command.argv, ".", runs[0].executable,
                          "private", "raw"))
        self.assert_frozen(weight)
        self.assertEqual(after.qualification, before.qualification)
        self.assertEqual(gate_revisions(after), gate_revisions(before))
        self.assertFalse(evaluate(after.qualification).ready)
        self.assertEqual(after.qualification.results, ())
        # Reopening the state root must reproduce the same persisted sample set.
        reloaded = FileLedger().load_cases(self.root).get(case_id)
        self.assertEqual(gate_weight(reloaded, "check"), weight)

    @requires_execution_capture
    def test_even_sample_median_rounds_half_millisecond_up(self):
        case_id = self.new_case()
        first = self.run_ms(case_id, 10)
        second = self.run_ms(case_id, 11)
        weight = gate_weight(self.case(case_id), "check")
        self.assertEqual((weight.source, weight.duration_ms), ("measured", 11))
        self.assertEqual([row.run_id for row in weight.samples],
                         [str(first.ticket.id), str(second.ticket.id)])

    @requires_execution_capture
    def test_unknown_authored_zero_and_captured_zero_are_distinct(self):
        absent = self.new_case()
        unknown = gate_weight(self.case(absent), "check")
        self.assertEqual((unknown.source, unknown.duration_ms, unknown.samples),
                         ("unknown", None, ()))
        authored = self.new_case(authored=source(weight={"duration_ms": 0}))
        explicit = gate_weight(self.case(authored), "check")
        self.assertEqual((explicit.source, explicit.duration_ms, explicit.authored),
                         ("authored", 0, AuthoredWeight(0)))
        self.run_ms(absent, 0)
        measured = gate_weight(self.case(absent), "check")
        self.assertEqual((measured.source, measured.duration_ms), ("measured", 0))

    @requires_execution_capture
    def test_imported_asserted_and_execution_labelled_results_never_supply_measurements(self):
        case_id = self.new_case()
        for kind in ("manual_assertion", "imported_report", "captured_execution"):
            with self.subTest(kind=kind):
                self.record_claim(case_id, kind=kind, duration="123456")
                case = self.case(case_id)
                self.assertTrue(evaluate(case.qualification).ready)
                self.assertEqual(case.executions, ())
                weight = gate_weight(case, "check")
                self.assertEqual((weight.source, weight.duration_ms, weight.samples,
                                  weight.environments), ("unknown", None, (), ()))
        captured = self.run_ms(case_id, 17)
        weight = gate_weight(self.case(case_id), "check")
        self.assertEqual(weight.duration_ms, 17)
        self.assertEqual([sample.run_id for sample in weight.samples], [str(captured.ticket.id)])

    @requires_execution_capture
    def test_authored_fallback_yields_to_measurement_and_override_remains_authored(self):
        case_id = self.new_case(authored=source(weight={"duration_ms": 4500}))
        fallback = gate_weight(self.case(case_id), "check")
        self.assertEqual((fallback.source, fallback.duration_ms, fallback.reason),
                         ("authored", 4500, "authored_fallback"))
        run = self.run_ms(case_id, 12)
        measured = gate_weight(self.case(case_id), "check")
        self.assertEqual((measured.source, measured.duration_ms, measured.authored),
                         ("measured", 12, AuthoredWeight(4500)))
        self.refresh(case_id, source(weight={"duration_ms": 9000, "mode": "override"}))
        overridden = gate_weight(self.case(case_id), "check")
        self.assertEqual((overridden.source, overridden.duration_ms, overridden.reason),
                         ("authored", 9000, "authored_override"))
        self.assertEqual(overridden.samples, ())
        self.assertEqual(overridden.environments[0].samples[0].run_id, str(run.ticket.id))
        self.assertEqual(overridden.environments[0].duration_ms, 12)
        object.__setattr__(overridden.authored, "duration_ms", 1)
        self.assertEqual(gate_weight(self.case(case_id), "check").duration_ms, 9000)

    @requires_execution_capture
    def test_real_failed_timed_out_signalled_truncated_and_drifted_runs_are_excluded(self):
        case_id = self.new_case()
        good = self.run_ms(case_id, 11)
        failed = self.run_ms(case_id, 700, command=self.script("raise SystemExit(7)"))
        timeout = self.run_ms(case_id, 900, command=self.script("import time; time.sleep(30)"),
            capture_policy=CapturePolicy(timeout_ms=80, terminate_grace_ms=50, drain_timeout_ms=50))
        interrupted = self.run_ms(case_id, 800, command=self.script(
            "import os, signal; os.kill(os.getpid(), signal.SIGTERM)"))
        truncated = self.run_ms(case_id, 600, command=self.script("print('x' * 1000)"),
                               capture_policy=CapturePolicy(max_output_bytes=10))
        drifted = self.run_ms(case_id, 500, command=self.script(
            "from pathlib import Path; Path('pkg/input.txt').write_text('changed')"))
        self.assertEqual((failed.state, failed.returncode), ("finished", 7))
        self.assertEqual((timeout.state, timeout.termination_reason), ("interrupted", "timeout"))
        self.assertEqual((interrupted.state, interrupted.termination_reason),
                         ("interrupted", "signal"))
        self.assertEqual(truncated.output_capture, "incomplete")
        self.assertTrue(drifted.drift)
        weight = gate_weight(self.case(case_id), "check")
        self.assertEqual((weight.source, weight.duration_ms), ("measured", 11))
        self.assertEqual([row.run_id for row in weight.samples], [str(good.ticket.id)])
        exclusions = {row.run_id: row.reason for row in weight.excluded}
        self.assertEqual(exclusions[str(failed.ticket.id)], "nonzero_exit")
        self.assertEqual(exclusions[str(timeout.ticket.id)], "timeout")
        self.assertEqual(exclusions[str(interrupted.ticket.id)], "signal")
        self.assertEqual(exclusions[str(drifted.ticket.id)], "source_drift_or_unknown")
        self.assertIn(str(truncated.ticket.id), exclusions)
        self.assertEqual(set(exclusions), {str(run.ticket.id) for run in
                                          (failed, timeout, interrupted, truncated, drifted)})

    @requires_execution_capture
    def test_preset_cancellation_has_no_measured_duration_and_cannot_supply_zero(self):
        case_id = self.new_case()
        cancellation = threading.Event()
        cancellation.set()
        run = self.run_ms(case_id, 999, cancel=cancellation,
                          command=self.script("raise AssertionError('must not execute')"))
        self.assertEqual((run.state, run.termination_reason, run.pid, run.duration_ms),
                         ("interrupted", "cancelled", None, None))
        weight = gate_weight(self.case(case_id), "check")
        self.assertEqual((weight.source, weight.duration_ms), ("unknown", None))
        self.assertEqual([(item.run_id, item.reason) for item in weight.excluded],
                         [(str(run.ticket.id), "cancelled")])

    def test_historical_uncaptured_timestamps_are_not_reinterpreted_as_measurement(self):
        case_id = self.new_case()
        case = self.case(case_id)
        ticket = self.ticket(case_id)
        command = self.script("raise AssertionError('historical fixture must not execute')")
        inputs = CandidateExecutionSource(self.root).prepare(case.candidates[-1], self.destination())
        request = str(digest_bytes(canonical_json({"historical": str(ticket.id)})))
        started = ExecutionRun(ticket, command, request, inputs, 10)
        self.publish(lambda book: claim_execution(book, case_id, started))
        receipt = issue_execution_receipt(str(ticket.id), ticket.candidate, ticket.epoch,
                                          (("request", request), ("runner", "1")))
        ended = replace(started, state="finished", ended_at=1_000_010,
                        returncode=0, receipt=receipt)
        self.publish(lambda book: finish_execution(book, case_id, ended))
        weight = gate_weight(self.case(case_id), "check")
        self.assertEqual((weight.source, weight.duration_ms, weight.samples),
                         ("unknown", None, ()))
        self.assertEqual([(row.run_id, row.reason) for row in weight.excluded],
                         [(str(ticket.id), "capture_incomplete_or_absent")])

    @requires_execution_capture
    def test_current_contract_excludes_obsolete_measurements_until_new_execution(self):
        case_id = self.new_case()
        old = self.run_ms(case_id, 50)
        self.refresh(case_id, source(text="A different normative gate obligation."))
        unknown = gate_weight(self.case(case_id), "check")
        self.assertEqual((unknown.source, unknown.duration_ms), ("unknown", None))
        self.assertEqual([(row.run_id, row.reason) for row in unknown.excluded],
                         [(str(old.ticket.id), "contract_changed")])
        new = self.run_ms(case_id, 6)
        current = gate_weight(self.case(case_id), "check")
        self.assertEqual(current.duration_ms, 6)
        self.assertEqual([row.run_id for row in current.samples], [str(new.ticket.id)])

    @requires_execution_capture
    def test_measurements_preserve_clearance_and_survive_reset_without_clearing_it(self):
        case_id = self.new_case()
        self.record_claim(case_id)
        before = self.case(case_id)
        self.assertTrue(evaluate(before.qualification).ready)
        run = self.run_ms(case_id, 35)
        observed = self.case(case_id)
        self.assertEqual(observed.qualification, before.qualification)
        self.assertEqual(gate_revisions(observed), gate_revisions(before))

        def change(book):
            case = book.get(case_id)
            qualification = reset(case.qualification, ("check",), reason="explicit rerun",
                                  expected_revision=case.qualification.revision)
            return self.with_case(book, replace(case, qualification=qualification))

        self.publish(change)
        reset_case = self.case(case_id)
        self.assertEqual(reset_case.qualification.gates[0].epoch, 1)
        self.assertIsNone(reset_case.qualification.gates[0].selected)
        self.assertFalse(evaluate(reset_case.qualification).ready)
        estimate = gate_weight(reset_case, "check")
        self.assertEqual((estimate.source, estimate.duration_ms), ("measured", 35))
        self.assertEqual([(row.run_id, row.epoch) for row in estimate.samples],
                         [(str(run.ticket.id), 0)])
        self.assertEqual(self.case(case_id), reset_case)

    def test_authored_weight_refresh_preserves_contract_results_and_reset_epochs(self):
        case_id = self.new_case(authored=source(weight={"duration_ms": 1}))
        self.record_claim(case_id)
        before = self.case(case_id)
        self.refresh(case_id, source(weight={"duration_ms": 5000, "mode": "override"}))
        after = self.case(case_id)
        self.assertEqual(after.qualification.policy_id, before.qualification.policy_id)
        self.assertEqual(after.qualification.policy.contracts, before.qualification.policy.contracts)
        self.assertNotEqual(after.qualification.policy.presentation_id,
                            before.qualification.policy.presentation_id)
        self.assertEqual(after.qualification.gates, before.qualification.gates)
        self.assertEqual(after.qualification.results, before.qualification.results)
        self.assertEqual(evaluate(after.qualification), evaluate(before.qualification))
        self.assertEqual(gate_revisions(after), gate_revisions(before))
        event = after.qualification.policy_events[-1]
        self.assertEqual((event.change.kind, event.change.changed[0].aspects, event.recertify),
                         ("presentation", ("weight",), ()))
        self.assertEqual(gate_weight(after, "check").duration_ms, 5000)


class EnvironmentWeights(WeightFixture):
    @requires_execution_capture
    def test_distinct_ticket_environments_require_explicit_selection_even_with_fallback(self):
        case_id = self.new_case(authored=source(weight={"duration_ms": 4500}))
        one = self.run_ms(case_id, 10, environment=(("toolchain", "fixture-a"),))
        two = self.run_ms(case_id, 70, environment=(("toolchain", "fixture-b"),))
        weight = gate_weight(self.case(case_id), "check")
        self.assertEqual((weight.source, weight.duration_ms, weight.environment, weight.samples),
                         ("unknown", None, None, ()))
        cohorts = {row.ticket_environment: row for row in weight.environments}
        self.assertEqual(set(cohorts), {(("toolchain", "fixture-a"),),
                                        (("toolchain", "fixture-b"),)})
        for environment, run, duration in (("fixture-a", one, 10), ("fixture-b", two, 70)):
            row = cohorts[(("toolchain", environment),)]
            explicit = gate_weight(self.case(case_id), "check", environment_id=row.id)
            self.assertEqual((explicit.source, explicit.duration_ms, explicit.environment),
                             ("measured", duration, row.id))
            self.assertEqual([sample.run_id for sample in explicit.samples], [str(run.ticket.id)])
        with self.assertRaises(InvalidRequest):
            gate_weight(self.case(case_id), "check", environment_id="sha256:" + "0" * 64)
        self.refresh(case_id, source(weight={"duration_ms": 90, "mode": "override"}))
        overridden = gate_weight(self.case(case_id), "check")
        self.assertEqual((overridden.source, overridden.duration_ms), ("authored", 90))
        self.assertEqual(len(overridden.environments), 2)

    @requires_execution_capture
    def test_effective_command_environment_is_canonical_and_distinct_values_do_not_mix(self):
        case_id = self.new_case()
        first = self.run_ms(case_id, 10, command=self.script(
            "pass", base_environment=(("MODE", "base"),), environment=(("MODE", "same"),)))
        second = self.run_ms(case_id, 20, command=self.script(
            "pass", environment=(("MODE", "same"),)))
        combined = gate_weight(self.case(case_id), "check")
        self.assertEqual((combined.source, combined.duration_ms), ("measured", 15))
        self.assertEqual([row.run_id for row in combined.samples],
                         [str(first.ticket.id), str(second.ticket.id)])
        self.run_ms(case_id, 90, command=self.script("pass", environment=(("MODE", "other"),)))
        separate = gate_weight(self.case(case_id), "check")
        self.assertEqual((separate.source, separate.duration_ms), ("unknown", None))
        self.assertEqual({row.command_environment: row.duration_ms for row in separate.environments},
                         {(("MODE", "same"),): 15, (("MODE", "other"),): 90})

    @requires_execution_capture
    def test_argv_cwd_and_source_mode_have_separate_cohorts(self):
        case_id = self.new_case()
        self.run_ms(case_id, 10)
        self.run_ms(case_id, 20, command=self.script("pass # distinct invocation"))
        self.run_ms(case_id, 30, command=self.script("pass", cwd="pkg"))
        self.run_ms(case_id, 40, workspace=True)
        weight = gate_weight(self.case(case_id), "check")
        self.assertEqual((weight.source, weight.duration_ms), ("unknown", None))
        self.assertEqual(len(weight.environments), 4)
        self.assertEqual({(row.argv[-1], row.cwd, row.execution_mode,
                           row.materialization_profile): row.duration_ms
                          for row in weight.environments}, {
            ("pass", ".", "private", "raw"): 10,
            ("pass # distinct invocation", ".", "private", "raw"): 20,
            ("pass", "pkg", "private", "raw"): 30,
            ("pass", ".", "workspace", "none"): 40,
        })

    @requires_execution_capture
    def test_private_executable_identity_is_stable_across_materialization_destinations(self):
        # Both spellings execute the same captured file. Each case keeps its
        # exact argv/cwd cohort while fresh private roots do not split its runs.
        for argv, cwd in ((("./check",), "."), (("../check",), "pkg")):
            with self.subTest(argv=argv, cwd=cwd):
                work = self.base / f"executable-source-{next(self.numbers)}"
                (work / "pkg").mkdir(parents=True)
                (work / "pkg" / "input.txt").write_bytes(b"captured\n")
                executable = work / "check"
                executable.write_bytes(b"#!/bin/sh\nexit 0\n")
                executable.chmod(0o755)
                candidate = capture_fileset(self.fresh_id("candidate"), work,
                                             ("check", "pkg"), store=self.root)
                case_id, _unused_ticket = self.open(candidate)
                self.workspaces[case_id] = work
                first = self.run_ms(case_id, 10, command=Command(argv, cwd=cwd))
                second = self.run_ms(case_id, 40, command=Command(argv, cwd=cwd))
                self.assertNotEqual(first.inputs.root, second.inputs.root)
                self.assertNotEqual(first.executable, second.executable)
                self.assertEqual([next(entry.mode for entry in run.inputs.inventory.entries
                                       if entry.path == b"check") for run in (first, second)],
                                 ["100755", "100755"])
                weight = gate_weight(self.case(case_id), "check")
                self.assertEqual((weight.source, weight.duration_ms), ("measured", 25))
                self.assertEqual(len(weight.environments), 1)
                cohort = weight.environments[0]
                self.assertEqual((cohort.executable, cohort.argv, cohort.cwd),
                                 ("source:check", argv, cwd))
                self.assertEqual([sample.run_id for sample in cohort.samples],
                                 [str(first.ticket.id), str(second.ticket.id)])

    @requires_execution_capture
    def test_matrix_instances_and_cases_never_share_weight_samples(self):
        authored = source(matrix={"variant": ["alpha", "beta"]})
        rows = ("check[variant=alpha]", "check[variant=beta]")
        case_id = self.new_case(authored=authored, rows=rows)
        one = self.run_ms(case_id, 12, gate_id=rows[0], environment=(("worker", "fixture-a"),),
                          command=self.script("pass", environment=(("MODE", "a"),)))
        two = self.run_ms(case_id, 62, gate_id=rows[1], environment=(("worker", "fixture-b"),),
                          command=self.script("pass", environment=(("MODE", "b"),)))
        for gate_id, run, duration in ((rows[0], one, 12), (rows[1], two, 62)):
            weight = gate_weight(self.case(case_id), gate_id)
            self.assertEqual((weight.source, weight.duration_ms), ("measured", duration))
            self.assertEqual([row.run_id for row in weight.samples], [str(run.ticket.id)])
        with self.assertRaises(InvalidRequest):
            gate_weight(self.case(case_id), "check")
        other = self.new_case(authored=authored, rows=rows)
        self.assertEqual(gate_weight(self.case(other), rows[0]).source, "unknown")
        self.assertEqual(gate_weight(self.case(other), rows[1]).source, "unknown")


class PublicWeightInspection(WeightFixture):
    def test_public_authored_weight_is_detached_at_every_nested_report(self):
        case_id = self.new_case(authored=source(
            weight={"duration_ms": 4500, "mode": "override"}))
        case = self.case(case_id)
        public = api.Ledger.open(str(self.root.path)).qualification(str(case_id))
        snapshot = public.snapshot()
        queried = public.weight("check")
        nested = snapshot.gate("check").weight
        self.assertEqual(nested, queried)
        self.assert_frozen(nested)
        self.assertIsNot(nested.authored, queried.authored)
        object.__setattr__(nested.authored, "duration_ms", 999)
        self.assertEqual(queried.authored.duration_ms, 4500)
        self.assertEqual(case.qualification.policy.gates[0].weight.duration_ms, 4500)
        self.assertEqual(public.snapshot().gate("check").weight.authored.duration_ms, 4500)
        object.__setattr__(queried.authored, "mode", "fallback")
        self.assertEqual(public.weight("check").authored, AuthoredWeight(4500, "override"))

    @requires_execution_capture
    def test_public_api_and_status_explain_exact_runs_without_execution_or_writes(self):
        case_id = self.new_case()
        run = self.run_ms(case_id, 23)
        expected = gate_weight(self.case(case_id), "check")
        before = listing(self.root.path)
        with mock.patch.object(runner_module, "capture_process", side_effect=AssertionError("read ran code")), \
                mock.patch.object(FileLedger, "transact", side_effect=AssertionError("read wrote state")):
            public = api.Ledger.open(str(self.root.path)).qualification(str(case_id))
            snapshot = public.snapshot()
            self.assertEqual(snapshot.gate("check").weight, expected)
            self.assertEqual(public.weight("check"), expected)
            self.assert_frozen(snapshot.gate("check").weight)
            result = self.status(case_id, "--gate", "check")
            report = result["gates"][0]["weight"]
            self.assertEqual((report["source"], report["duration_ms"], report["rule"]),
                             ("measured", 23, "median_last_5_successful_captures_v1"))
            self.assertEqual(report["samples"], [{
                "run_id": str(run.ticket.id), "request": run.request,
                "candidate": run.ticket.candidate, "epoch": 0, "duration_ms": 23}])
            self.assertEqual(report["environments"][0]["id"], expected.environment)
            human = self.status(case_id, "--gate", "check", human=True)
            self.assertIn("measured", human)
            self.assertIn("23", human)
        self.assertEqual(listing(self.root.path), before)
        self.assertFalse(result["ready"])
        self.assertIsNone(result["gates"][0]["selected"])
        object.__setattr__(snapshot.gate("check").weight, "duration_ms", 999)
        self.assertEqual(public.snapshot().gate("check").weight.duration_ms, 23)

    @requires_execution_capture
    def test_public_queries_select_one_exact_environment_and_reject_unscoped_selection(self):
        case_id = self.new_case()
        self.run_ms(case_id, 13, environment=(("worker", "one"),))
        self.run_ms(case_id, 83, environment=(("worker", "two"),))
        ambiguous = gate_weight(self.case(case_id), "check")
        selected = next(row for row in ambiguous.environments
                        if row.ticket_environment == (("worker", "two"),))
        public = api.Ledger.open(str(self.root.path)).qualification(str(case_id))
        self.assertEqual(public.snapshot().gate("check").weight.source, "unknown")
        self.assertEqual(public.weight("check", environment_id=selected.id).duration_ms, 83)
        report = self.status(case_id, "--gate", "check", "--weight-environment", selected.id)
        self.assertEqual((report["gates"][0]["weight"]["source"],
                          report["gates"][0]["weight"]["duration_ms"]), ("measured", 83))
        error = self.status(case_id, "--weight-environment", selected.id, expected=2)
        self.assertEqual(error["error"]["code"], "invalid_request")
        error = self.status(case_id, "--gate", "check", "--weight-environment",
                            "sha256:" + "0" * 64, expected=2)
        self.assertEqual(error["error"]["code"], "invalid_request")


if __name__ == "__main__":
    unittest.main()
