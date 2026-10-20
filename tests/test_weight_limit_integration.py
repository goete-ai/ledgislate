"""Task 22.02: real captures, publication, CLI/API reports and measured refresh.

Every duration uses a real child and the runner's injected monotonic duration
clock, as in task 22.01. Matrix/environment names are declared labels, not claims
that Linux executed another platform. Literal expectations use milliseconds.
"""

from dataclasses import FrozenInstanceError, replace
import contextlib
import io
import json
import unittest
from unittest import mock

from test_gate_weights import WeightFixture
from test_policy_revisions import gate, profile
from test_weight_limits import ABSENT, source
from test_storage_files import listing
from ledgislate.api import v1 as api
from ledgislate.cli import main as cli_main
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.policy import Narrowing, ScopeDecision
from ledgislate.domain.refresh import refresh_policy
from ledgislate.domain.weights import case_weight_limit, gate_weight
from ledgislate.services.policy import preview_refresh, propose_refresh
from platform_support import requires_execution_capture


class LimitFixture(WeightFixture):
    def refresh_case(self, case_id, raw, *, decision=None):
        def change(book):
            case = book.get(case_id)
            q = case.qualification
            updated = propose_refresh(q, raw, reason="explicit weight policy edit",
                expected_revision=q.revision, expected_policy_id=q.policy_id,
                scope_decision=decision, case=case)
            return self.with_case(book, replace(case, qualification=updated))
        return self.publish(change).get(case_id)

    def policy_cli(self, case_id, raw, *options, expected=0):
        path = self.base / "proposed-gates.md"
        path.write_bytes(raw)
        stdout, stderr = io.StringIO(), io.StringIO()
        arguments = ["policy", "refresh", "--state-root", str(self.root.path),
            "--qualification", str(case_id), "--catalogue", str(path),
            "--reason", "explicit cost scope", "--json", *options]
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli_main(arguments, ledger=self.ledger)
        self.assertEqual(code, expected, stdout.getvalue() + stderr.getvalue())
        if expected:
            return json.loads(stderr.getvalue())["error"]
        self.assertEqual(stderr.getvalue(), "")
        return json.loads(stdout.getvalue())["result"]

    @staticmethod
    def preconditions(preview):
        return ("--expect-revision", str(preview["expected_revision"]),
                "--expect-policy", preview["expected_policy"])


class MeasuredWeightLimits(LimitFixture):
    @requires_execution_capture
    def test_growth_rechecks_case_without_changing_clearance_or_filtering_status(self):
        raw = source(5, 10)
        case_id = self.new_case(authored=raw)
        self.record_claim(case_id)
        before = self.case(case_id)
        first = self.run_ms(case_id, 10)
        self.assertEqual(self.case(case_id).weight_limit.status, "within_limit")
        second = self.run_ms(case_id, 30)  # median(10,30) = 20, not the authored fallback 5
        after = self.case(case_id)
        self.assertEqual(after.qualification, before.qualification)
        self.assertEqual(after.weight_limit.status, "exceeded")
        row = after.weight_limit.gates[0]
        self.assertEqual((row.duration_ms, row.source, row.sample_runs),
                         (20, "measured", (str(first.ticket.id), str(second.ticket.id))))
        self.assertEqual(after.weight_limit.exceeded, ("check",))
        self.assertEqual(case_weight_limit(after), after.weight_limit)
        handle = api.Ledger.open(str(self.root.path)).qualification(str(case_id))
        snapshot = handle.snapshot()
        self.assertTrue(snapshot.ready)
        self.assertEqual(snapshot.weight_limit.status, "exceeded")
        self.assertEqual([gate.id for gate in snapshot.gates], ["check"])
        filtered = self.status(case_id, "--not-ready")
        self.assertEqual(filtered["gates"], [])
        self.assertEqual(filtered["weight_limit"]["exceeded"], ["check"])
        self.assertIn("exceeded", self.status(case_id, human=True, warning=(
            f"ledgislate: warning: weight_limit_exceeded: qualification {case_id} profile "
            "commit: 1 required gate instance exceeds the maximum gate weight of 10 ms per "
            "instance: check estimate 20 ms (measured median of 2 captured runs, rule "
            "median_last_5_successful_captures_v1; latest execution 30 ms, "
            f"{second.ticket.id} (finished)). Advisory only: readiness, results and exit "
            "status are unchanged; see weight_limit in --json output.\n")))
        preview = preview_refresh(after.qualification, raw, case=after)
        self.assertEqual((preview.kind, preview.weight_limit.status), ("identical", "exceeded"))
        with self.assertRaisesRegex(InvalidRequest, "check=20 ms"):
            self.refresh_case(case_id, raw)
        self.assertEqual(self.case(case_id).qualification, before.qualification)

    @requires_execution_capture
    def test_unknown_authoring_can_refresh_using_exact_current_case_measurements(self):
        case_id = self.new_case(authored=source(None))
        run = self.run_ms(case_id, 8)
        target = source(None, 8)
        preview = self.policy_cli(case_id, target, "--dry-run")
        self.assertEqual(preview["change"]["weight_limit"]["status"], "within_limit")
        self.assertEqual(preview["change"]["weight_limit"]["gates"][0]["sample_runs"],
                         [str(run.ticket.id)])
        result = self.policy_cli(case_id, target, *self.preconditions(preview))
        self.assertTrue(result["applied"])
        stored = self.case(case_id)
        self.assertEqual(stored.weight_limit.status, "within_limit")
        receipt = stored.qualification.policy_events[-1]
        self.assertEqual(receipt.change.weight_limit.gates[0].source, "measured")
        self.assertEqual(receipt.change.weight_limit.gates[0].sample_runs, (str(run.ticket.id),))
        self.assertEqual(receipt.previous.max_gate_weight_ms, None)
        self.assertEqual(stored.executions, (run,))

    @requires_execution_capture
    def test_growth_after_dry_run_is_checked_again_inside_apply(self):
        case_id = self.new_case(authored=source(1))
        self.run_ms(case_id, 5)
        target = source(1, 10)
        preview = self.policy_cli(case_id, target, "--dry-run")
        self.assertEqual(preview["change"]["weight_limit"]["status"], "within_limit")
        self.run_ms(case_id, 25)
        self.assertEqual(self.case(case_id).qualification.revision, preview["expected_revision"])
        error = self.policy_cli(case_id, target, *self.preconditions(preview), expected=2)
        self.assertEqual(error["code"], "invalid_request")
        self.assertIn("check=15 ms", error["message"])
        self.assertIsNone(self.case(case_id).qualification.policy.max_gate_weight_ms)
        self.assertEqual(self.case(case_id).qualification.policy_events, ())

    @requires_execution_capture
    def test_capture_finishing_between_preview_and_transaction_cannot_use_stale_budget(self):
        case_id = self.new_case(authored=source(1))
        self.run_ms(case_id, 5)
        target = source(1, 10)
        dry = self.policy_cli(case_id, target, "--dry-run")
        original = self.ledger.transact
        fired = False

        def interleave(root, operation, request, change, **kwargs):
            nonlocal fired
            if not fired and b'"policy_refresh"' in request:
                fired = True
                self.run_ms(case_id, 35)
            return original(root, operation, request, change, **kwargs)

        with mock.patch.object(self.ledger, "transact", side_effect=interleave):
            error = self.policy_cli(case_id, target, *self.preconditions(dry), expected=2)
        self.assertTrue(fired)
        self.assertIn("check=20 ms", error["message"])
        self.assertEqual(self.case(case_id).qualification.policy_events, ())

    @requires_execution_capture
    def test_matrix_instances_and_missing_environments_never_borrow_measurements(self):
        matrix = {"os": ["linux", "windows"]}
        raw = source(1, 50, matrix=matrix)
        ids = ("check[os=linux]", "check[os=windows]")
        case_id = self.new_case(authored=raw, rows=ids)
        linux = self.run_ms(case_id, 10, gate_id=ids[0], environment=(("os", "linux"),))
        windows = self.run_ms(case_id, 51, gate_id=ids[1], environment=(("os", "windows"),))
        status = self.status(case_id, "--gate", ids[0])
        self.assertEqual([row["gate"] for row in status["gates"]], [ids[0]])
        self.assertEqual(status["weight_limit"]["exceeded"], [ids[1]])
        self.assertEqual([row["duration_ms"] for row in status["weight_limit"]["gates"]], [10, 51])
        self.assertEqual([row["sample_runs"] for row in status["weight_limit"]["gates"]],
                         [[str(linux.ticket.id)], [str(windows.ticket.id)]])
        # A distinct case has only Linux runtime/work. Windows remains an
        # unknown obligation, not an inferred zero or a borrowed Windows run.
        other = self.new_case(authored=source(None, matrix=matrix), rows=(ids[0],))
        self.run_ms(other, 10, gate_id=ids[0])
        target = source(None, 50, matrix=matrix)
        preview = self.policy_cli(other, target, "--dry-run")
        self.assertEqual(preview["change"]["weight_limit"]["unknown"], [ids[1]])
        self.policy_cli(other, target, *self.preconditions(preview), expected=2)
        self.assertEqual([i.id for i in self.case(other).qualification.population.instances], list(ids))

    @requires_execution_capture
    def test_ambiguous_cohorts_stay_unknown_even_when_display_selects_cheap_environment(self):
        raw = source(1, 10)
        case_id = self.new_case(authored=raw)
        self.run_ms(case_id, 2, environment=(("toolchain", "a"),))
        self.run_ms(case_id, 50, environment=(("toolchain", "b"),))
        weight = gate_weight(self.case(case_id), "check")
        cheap = next(row.id for row in weight.environments if row.duration_ms == 2)
        status = self.status(case_id, "--gate", "check", "--weight-environment", cheap)
        self.assertEqual(status["gates"][0]["weight"]["duration_ms"], 2)
        self.assertEqual(status["weight_limit"]["status"], "unknown")
        self.assertEqual(status["weight_limit"]["unknown"], ["check"])
        with self.assertRaisesRegex(InvalidRequest, "unknown: check"):
            self.refresh_case(case_id, raw)

    @requires_execution_capture
    def test_nonpassing_runs_and_imported_timing_claims_cannot_supply_a_budget_pass(self):
        case_id = self.new_case(authored=source(None))
        self.record_claim(case_id, kind="manual_assertion", duration="0")
        self.record_claim(case_id, kind="captured_execution", duration="0")
        failed = self.run_ms(case_id, 0, command=self.script("raise SystemExit(1)"))
        self.assertEqual(failed.returncode, 1)
        target = source(None, 1)
        preview = self.policy_cli(case_id, target, "--dry-run")
        self.assertEqual(preview["change"]["weight_limit"]["status"], "unknown")
        self.policy_cli(case_id, target, *self.preconditions(preview), expected=2)
        # A large failed observation also cannot inflate a known authored cost.
        known = self.new_case(authored=source(1, 1))
        self.run_ms(known, 1000, command=self.script("raise SystemExit(1)"))
        self.assertEqual(self.case(known).weight_limit.status, "within_limit")
        self.assertEqual(self.case(known).weight_limit.gates[0].source, "authored")

    @requires_execution_capture
    def test_target_contract_change_cannot_reuse_old_cheap_measurements(self):
        case_id = self.new_case(authored=source(None))
        self.run_ms(case_id, 1)
        target = source(None, 10).replace(b"Exact instructions", b"Different instructions")
        preview = self.policy_cli(case_id, target, "--dry-run")
        self.assertEqual(preview["change"]["weight_limit"]["unknown"], ["check"])
        self.assertTrue(preview["change"]["changed"][0]["recertify"])
        self.policy_cli(case_id, target, *self.preconditions(preview), expected=2)

    @requires_execution_capture
    def test_scope_decision_removal_is_explicit_previewed_persisted_and_not_a_filter(self):
        defs = gate("check", weight={"duration_ms": 1}) + gate("slow", weight={"duration_ms": 1})
        case_id = self.new_case(authored=defs + profile(("check", "slow"), max_gate_weight_ms=10),
                                rows=("check", "slow"))
        run = self.run_ms(case_id, 20, gate_id="slow")
        target = defs + profile(("check",), max_gate_weight_ms=10)
        preview = self.policy_cli(case_id, target, "--dry-run")
        self.assertEqual(preview["change"]["narrowings"], ["gate_removed:slow"])
        self.assertEqual(preview["change"]["removed"], [["slow", "required"]])
        self.policy_cli(case_id, target, *self.preconditions(preview), expected=2)
        self.assertEqual([g.id for g in self.case(case_id).qualification.gates], ["check", "slow"])
        self.policy_cli(case_id, target, *self.preconditions(preview),
                        "--accept-narrowing", "gate_removed:slow")
        case = self.case(case_id)
        event = case.qualification.policy_events[-1]
        self.assertEqual(event.scope_decision, ScopeDecision("explicit cost scope", (Narrowing("gate_removed", "slow"),)))
        self.assertEqual(case.executions, (run,))
        self.assertEqual(event.change.weight_limit.status, "within_limit")
        self.assertEqual([g.instance_id for g in event.previous.gates], ["check", "slow"])

    @requires_execution_capture
    def test_authored_override_is_explicit_receipted_and_does_not_relabel_measurements(self):
        case_id = self.new_case(authored=source(1, 10))
        self.record_claim(case_id)
        run = self.run_ms(case_id, 20)
        before = self.case(case_id)
        target = source(1, 10).replace(b'"duration_ms": 1', b'"duration_ms": 1, "mode": "override"')
        after = self.refresh_case(case_id, target)
        self.assertEqual(after.qualification.policy_id, before.qualification.policy_id)
        self.assertEqual(after.qualification.gates, before.qualification.gates)
        self.assertEqual(after.qualification.results, before.qualification.results)
        self.assertEqual(after.weight_limit.status, "within_limit")
        self.assertEqual(after.weight_limit.gates[0].source, "authored")
        self.assertEqual(after.qualification.policy_events[-1].change.changed[0].aspects, ("weight",))
        weight = gate_weight(after, "check")
        self.assertEqual(weight.environments[0].samples[0].run_id, str(run.ticket.id))
        self.assertEqual(weight.environments[0].duration_ms, 20)

    @requires_execution_capture
    def test_other_case_cannot_supply_refresh_cost_history(self):
        first, second = self.new_case(authored=source(None)), self.new_case(authored=source(None))
        self.run_ms(second, 1)
        q = self.case(first).qualification
        with self.assertRaisesRegex(InvalidRequest, "exact qualification"):
            preview_refresh(q, source(None, 1), case=self.case(second))
        target = replace(q.policy, max_gate_weight_ms=1, id="")
        with self.assertRaisesRegex(InvalidRequest, "another qualification"):
            refresh_policy(q, target, reason="wrong case", expected_revision=q.revision,
                expected_policy_id=q.policy_id, executions=self.case(second).executions)

    @requires_execution_capture
    def test_api_reports_are_detached_and_reads_do_not_run_or_write(self):
        case_id = self.new_case(authored=source(1, 5))
        self.run_ms(case_id, 3)
        handle = api.Ledger.open(str(self.root.path)).qualification(str(case_id))
        before = listing(self.root.path)
        with mock.patch.object(self.ledger, "run_candidate", side_effect=AssertionError("read ran work")):
            first, second = handle.weight_limit(), handle.snapshot().weight_limit
            self.status(case_id)
        self.assertIsInstance(first, api.WeightLimitReport)
        self.assertIsInstance(first.gates[0], api.WeightLimitEntry)
        self.assert_frozen(first)
        self.assertEqual(first, second)
        with self.assertRaises(FrozenInstanceError):
            first.status = "exceeded"
        object.__setattr__(first.gates[0], "duration_ms", 999)
        self.assertEqual(second.gates[0].duration_ms, 3)
        self.assertEqual(handle.weight_limit(), second)
        self.assertEqual(listing(self.root.path), before)


if __name__ == "__main__":
    unittest.main()
