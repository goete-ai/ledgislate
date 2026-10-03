"""Independent examples against production contracts, not the reference oracle."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import pickle
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.contracts import (
    Candidate, Gate, Projection, Qualification, Result, Selection, evaluate, record, reset,
)
from ledgislate.domain.errors import Conflict, InvalidRequest


def example():
    projection = Projection((("src/main", "bytes:v1;mode:100644;kind:file"),))
    result = Result("r1", "unit", "original", 2, "passed", projection,
                    origin="execution:ticket-1")
    return Qualification("q", Candidate("current", "whole-tree:v2"), "policy-1",
                         (Gate("unit", 2, projection, selected="r1"),), (result,))


class DomainContracts(unittest.TestCase):
    def test_candidate_identity_is_not_projection_equality(self):
        q = example()
        self.assertTrue(evaluate(q).ready)
        same_bytes = replace(q, candidate=Candidate("another", q.candidate.content_id))
        self.assertNotEqual(q.candidate, same_bytes.candidate)
        self.assertTrue(evaluate(same_bytes).ready)
        changed = replace(q, gates=(replace(q.gates[0], projection=Projection((("src/main", "v3"),))),))
        decision = evaluate(changed).gates[0]
        self.assertEqual((decision.outcome, decision.applicability, decision.ready),
                         ("passed", "stale", False))
        # A refresh compares against the result's own baseline, never the last refresh.
        changed_again = replace(changed, candidate=Candidate("refresh-2", "whole-tree:v3"))
        self.assertFalse(evaluate(changed_again).ready)
        self.assertTrue(evaluate(replace(changed_again, gates=q.gates)).ready)

    def test_outcome_does_not_imply_clearance(self):
        q = example()
        for outcome in ("failed", "interrupted", "not_run"):
            with self.subTest(outcome=outcome):
                decision = evaluate(replace(q, results=(replace(q.results[0], outcome=outcome),))).gates[0]
                self.assertEqual(decision.applicability, "current")
                self.assertEqual(decision.outcome, outcome)
                self.assertFalse(decision.ready)

    def test_epoch_barrier_beats_equal_inputs(self):
        q = example()
        decision = evaluate(replace(q, gates=(replace(q.gates[0], epoch=3),))).gates[0]
        self.assertEqual((decision.outcome, decision.applicability, decision.ready),
                         ("passed", "reset_required", False))

    def test_record_preserves_identity_and_provenance(self):
        q = example()
        imported = replace(q.results[0], id="import", candidate_id="external-original",
                           origin="import:report-7")
        updated = record(q, imported)
        self.assertEqual(updated.results, (q.results[0], imported))
        self.assertIs(updated.results[0], q.results[0])
        self.assertEqual(updated.results[1].candidate_id, "external-original")
        self.assertEqual(updated.results[1].origin, "import:report-7")
        with self.assertRaises(FrozenInstanceError):
            imported.candidate_id = "current"
        with self.assertRaises(Conflict):
            record(updated, replace(imported, outcome="failed"))

    def test_unknown_required_input_cannot_qualify(self):
        q = replace(example(), candidate=Candidate("current", "tree", unknown_inputs=("new.cfg",)))
        self.assertEqual(evaluate(q).gates[0].state, "unknown")
        self.assertFalse(evaluate(q).ready)
        optional = replace(q, gates=(replace(q.gates[0], required=False),))
        self.assertTrue(evaluate(optional).ready)

    def test_incomplete_capture_or_context_cannot_prove_equivalence(self):
        q = example()
        for changed in (
            replace(q, candidate=replace(q.candidate, complete=False)),
            replace(q, gates=(replace(q.gates[0], projection=replace(q.gates[0].projection, complete=False)),)),
            replace(q, results=(replace(q.results[0], projection=replace(q.results[0].projection, complete=False)),)),
        ):
            with self.subTest(qualification=changed):
                self.assertEqual(evaluate(changed).gates[0].applicability, "unknown")
                self.assertFalse(evaluate(changed).ready)

    def test_consumes_binds_exact_result_identity(self):
        q = example()
        downstream = Result("pack", "package", "original", 0, "passed", Projection(),
                            consumed=(Selection("unit", "r1", 2),))
        q = replace(q, gates=q.gates + (Gate("package", 0, Projection(), selected="pack", consumes=("unit",)),),
                    results=q.results + (downstream,))
        self.assertTrue(evaluate(q).ready)
        replaced = record(q, replace(q.results[0], id="same-bytes-new-result"))
        decision = evaluate(replaced).gates[1]
        self.assertEqual((decision.outcome, decision.applicability, decision.ready), ("passed", "stale", False))
        self.assertEqual(replaced.gates[1].epoch, 0)

    def test_requires_blocks_readiness_without_staling_and_after_does_neither(self):
        q = example()
        q = replace(q, gates=(replace(q.gates[0], requires=("pending",)), Gate("pending", 0, Projection())))
        decision = evaluate(q).gates[0]
        self.assertEqual((decision.applicability, decision.ready), ("current", False))
        after = replace(q, gates=(replace(q.gates[0], requires=(), after=("pending",)), q.gates[1]))
        self.assertTrue(evaluate(after).gates[0].ready)

    def test_atomic_reset_rejection_preserves_every_input(self):
        q = example()
        before = pickle.dumps(q)
        with self.assertRaises(InvalidRequest):
            reset(q, ("unit", "missing"), reason="invalidate both", expected_revision=0)
        self.assertEqual(pickle.dumps(q), before)
        self.assertTrue(evaluate(q).ready)

    def test_reset_exact_pending_optional_population_and_history(self):
        q = example()
        q = replace(q, gates=q.gates + (Gate("optional", 0, Projection(), required=False),
                                       Gate("unrelated", 9, Projection())))
        changed = reset(q, ("unit", "optional"), reason="manual review required", expected_revision=0)
        self.assertEqual([(g.id, g.epoch, g.selected) for g in changed.gates],
                         [("unit", 3, None), ("optional", 1, None), ("unrelated", 9, None)])
        self.assertEqual(changed.results, q.results)
        self.assertEqual(changed.reset_events[-1].reason, "manual review required")
        self.assertEqual(changed.reset_events[-1].epochs, (("unit", 3), ("optional", 1)))
        again = reset(changed, ("unit",), reason="still pending", expected_revision=1)
        self.assertEqual(again.gates[0].epoch, 4)
        self.assertIs(reset(again, (), reason="explicit no-op", expected_revision=2), again)
        self.assertEqual(q.gates[0].epoch, 2)

    def test_reset_preconditions_are_mandatory_and_typed(self):
        q = example()
        for revision in (None, True, -1, "0"):
            with self.subTest(revision=revision), self.assertRaises(InvalidRequest):
                reset(q, ("unit",), reason="review", expected_revision=revision)
        with self.assertRaises(Conflict):
            reset(q, ("unit",), reason="review", expected_revision=1)
        for targets, reason in ((("unit", "unit"), "review"), (("unit",), "  ")):
            with self.assertRaises(InvalidRequest):
                reset(q, targets, reason=reason, expected_revision=0)
        with self.assertRaises(Conflict):
            reset(replace(q, closed=True), ("unit",), reason="review", expected_revision=0)

    def test_late_result_cannot_clear_reset_epoch(self):
        q = example()
        changed = reset(q, ("unit",), reason="review", expected_revision=0)
        late = replace(q.results[0], id="late-completion")
        changed = record(changed, late)
        self.assertEqual(changed.results[-1], late)
        self.assertEqual(changed.results[-1].epoch, 2)
        self.assertIsNone(changed.gates[0].selected)
        self.assertFalse(evaluate(changed).ready)
        with self.assertRaises(Conflict):
            record(changed, replace(late, id="future", epoch=4))

    def test_new_failure_never_falls_back_or_hides_behind_select_false(self):
        for select in (True, False):
            with self.subTest(select=select):
                q = example()
                failed = replace(q.results[0], id="failure", outcome="failed")
                changed = record(q, failed, select=select)
                self.assertFalse(evaluate(changed).ready)
                self.assertEqual(changed.gates[0].selected, "failure")
                self.assertEqual(evaluate(changed).gates[0].outcome, "failed")
                self.assertEqual(changed.results[0].outcome, "passed")

    def test_failure_on_selected_baseline_blocks_later_revert(self):
        q = example()
        moved = replace(q, gates=(replace(q.gates[0], projection=Projection((("src/main", "changed"),))),))
        later_failure = replace(q.results[0], id="later-failure", outcome="failed")
        changed = record(moved, later_failure, select=False)
        reverted = replace(changed, gates=(replace(changed.gates[0], projection=q.gates[0].projection),))
        self.assertFalse(evaluate(reverted).ready)
        self.assertEqual(reverted.gates[0].selected, "later-failure")

    def test_missing_evidence_never_becomes_available_by_inspection(self):
        q = replace(example(), unavailable=("r1",))
        before = pickle.dumps(q)
        for _ in range(3):
            self.assertEqual(evaluate(q).gates[0].applicability, "unavailable")
            self.assertFalse(evaluate(q).ready)
        self.assertEqual(pickle.dumps(q), before)
        self.assertEqual(q.results[0].origin, "execution:ticket-1")
        self.assertEqual(evaluate(replace(q, unavailable=(), withdrawn=("r1",))).gates[0].state, "withdrawn")

    def test_inspection_is_read_only(self):
        q = example()
        before = pickle.dumps(q)
        first = evaluate(q)
        self.assertEqual(evaluate(q), first)
        self.assertEqual(pickle.dumps(q), before)

    def test_last_required_gate_cannot_be_dropped(self):
        q = example()
        q = replace(q, gates=q.gates + (Gate("last-obligation", 0, Projection()),))
        decision = evaluate(q)
        self.assertEqual(tuple(d.gate_id for d in decision.gates), ("unit", "last-obligation"))
        self.assertFalse(decision.ready)
        self.assertEqual(decision.gates[-1].state, "missing")

    def test_complete_input_and_deep_dependency_enumeration(self):
        entries = tuple((f"input:{i:05d}", "a") for i in range(2049))
        q = example()
        q = replace(q, gates=(replace(q.gates[0], projection=Projection(entries)),),
                    results=(replace(q.results[0], projection=Projection(entries[:-1] + ((entries[-1][0], "b"),))),))
        self.assertFalse(evaluate(q).ready)
        gates, results = [], []
        for i in range(1501):
            name = f"gate:{i}"
            parent = (f"gate:{i-1}",) if i else ()
            consumed = (Selection(parent[0], f"result:{i-1}", 0),) if parent else ()
            gates.append(Gate(name, 0, Projection(), selected=f"result:{i}", consumes=parent))
            results.append(Result(f"result:{i}", name, "captured", 0, "passed", Projection(), consumed=consumed))
        deep = replace(q, gates=tuple(reversed(gates)), results=tuple(results))
        self.assertTrue(evaluate(deep).ready)
        deep = replace(deep, results=(replace(deep.results[0], outcome="failed"),) + deep.results[1:])
        self.assertEqual(evaluate(deep).gates[0].state, "stale")
        self.assertFalse(evaluate(deep).ready)

    def test_domain_needs_no_git_or_local_files(self):
        q = example()
        with patch("builtins.open", side_effect=AssertionError("unexpected filesystem access")), \
             patch("pathlib.Path.open", side_effect=AssertionError("unexpected filesystem access")), \
             patch("subprocess.Popen", side_effect=AssertionError("unexpected subprocess")):
            # Prove the sentinels are live, then exercise real domain operations.
            with self.assertRaisesRegex(AssertionError, "unexpected filesystem"):
                open(".git/HEAD")
            self.assertTrue(evaluate(q).ready)
            changed = reset(q, ("unit",), reason="review", expected_revision=0)
            changed = record(changed, replace(q.results[0], id="late"))
            self.assertFalse(evaluate(changed).ready)

    def test_empty_population_needs_explicit_admission(self):
        q = replace(example(), gates=())
        self.assertFalse(evaluate(q).ready)
        self.assertEqual(evaluate(replace(q, allow_empty=True)).gates, ())
        self.assertTrue(evaluate(replace(q, allow_empty=True)).ready)

    def test_invalid_graphs_and_mutable_values_are_rejected(self):
        q = example()
        for edges in (("unknown",), ("unit",)):
            with self.assertRaises(InvalidRequest):
                evaluate(replace(q, gates=(replace(q.gates[0], requires=edges),)))
        for operation in (
            lambda: Projection([("a", "b")]),
            lambda: Projection((("a", []),)),
            lambda: Projection((("a", "b"), ("a", "c"))),
            lambda: replace(q, gates=list(q.gates)),
            lambda: replace(q, results=q.results * 2),
            lambda: replace(q, gates=q.gates * 2),
            lambda: replace(q.gates[0], epoch=True),
            lambda: replace(q.gates[0], required="yes"),
            lambda: replace(q, gates=(replace(q.gates[0], selected="missing"),)),
            lambda: replace(q.results[0], consumed=(Selection("unit", "r1", 2),) * 2),
        ):
            with self.subTest(operation=operation), self.assertRaises(InvalidRequest):
                operation()


if __name__ == "__main__":
    unittest.main()
