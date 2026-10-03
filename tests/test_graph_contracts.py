"""Dependency semantics through the shared evaluator and immutable transitions.

These examples make outcome, evidence applicability, readiness and execution
order independently observable. They do not use the graph builder as an oracle
for the expected relationship or result decision.
"""

from dataclasses import replace
from pathlib import Path
import pickle
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.actions import ActionDescriptor, prepare_action
from ledgislate.domain.contracts import (
    Candidate, Gate, Projection, Qualification, Result, Selection, evaluate, record, reset,
)
from ledgislate.domain.errors import InvalidRequest, NotReady
from ledgislate.domain.graphs import Edge, Graph, GraphCycle
from ledgislate.domain.population import ProfileInstance, ProfilePopulation


PROJECTION = Projection((("source", "unchanged-v1"),))


def gate(name, *, requires=(), after=(), consumes=(), selected=True, required=True):
    return Gate(name, 0, PROJECTION, required=required,
                selected=f"result:{name}" if selected else None,
                requires=requires, after=after, consumes=consumes)


def result(name, *, consumed=(), outcome="passed", epoch=0):
    return Result(f"result:{name}", name, "captured", epoch, outcome, PROJECTION,
                  consumed=tuple(Selection(parent, f"result:{parent}", 0)
                                 for parent in consumed))


def qualification(gates, results, *, graph=None, population=None):
    return Qualification("q", Candidate("captured", "tree-v1"), "policy-v1",
                         tuple(gates), tuple(results), graph=graph, population=population)


def by_gate(q):
    return {decision.gate_id: decision for decision in evaluate(q).gates}


def population(*names):
    return ProfilePopulation("commit", "git.commit", tuple(names),
                             tuple(ProfileInstance(name, name, (), "required")
                                   for name in names))


class GraphContracts(unittest.TestCase):
    def test_requires_unmet_is_a_typed_readiness_blocker_not_invalid_evidence(self):
        edge = Edge("review", "unit", "requires")
        for outcome in ("failed", "interrupted", "not_run"):
            with self.subTest(outcome=outcome):
                q = qualification((gate("review", requires=("unit",)), gate("unit")),
                                  (result("review"), result("unit", outcome=outcome)))
                decision = by_gate(q)["review"]
                self.assertEqual((decision.outcome, decision.applicability, decision.ready),
                                 ("passed", "current", False))
                self.assertEqual(decision.readiness_blockers, (edge,))
                self.assertEqual(decision.validity_blockers, ())
                self.assertEqual(q.results[0].outcome, "passed")
                with self.assertRaises(NotReady):
                    prepare_action(q, "action", ActionDescriptor("git.commit", "captured"))

    def test_requires_result_replacement_preserves_the_downstream_evidence(self):
        q = qualification((gate("review", requires=("unit",)), gate("unit")),
                          (result("review"), result("unit")))
        updated = record(q, replace(q.results[1], id="unit-another-genuine-pass"))
        review = by_gate(updated)["review"]
        self.assertEqual((review.outcome, review.applicability, review.ready),
                         ("passed", "current", True))
        self.assertEqual(review.readiness_blockers, ())
        self.assertEqual(review.validity_blockers, ())
        self.assertEqual(updated.gates[0], q.gates[0])
        self.assertEqual(updated.results[:2], q.results)
        self.assertIs(updated.results[0], q.results[0])

    def test_requires_reset_retains_result_and_only_blocks_readiness(self):
        q = qualification((gate("review", requires=("unit",)), gate("unit")),
                          (result("review"), result("unit")))
        updated = reset(q, ("unit",), reason="review the prerequisite", expected_revision=0)
        review = by_gate(updated)["review"]
        self.assertEqual((review.outcome, review.applicability, review.ready),
                         ("passed", "current", False))
        self.assertEqual(review.readiness_blockers, (Edge("review", "unit", "requires"),))
        self.assertEqual(review.validity_blockers, ())
        self.assertEqual(updated.gates[0], q.gates[0])
        self.assertEqual(updated.results, q.results)
        self.assertEqual(updated.reset_events[-1].epochs, (("unit", 1),))

    def test_after_controls_execution_order_without_readiness_or_validity(self):
        q = qualification((gate("integration", after=("unit",)),
                           gate("unit", selected=False, required=False)),
                          (result("integration"),))
        decision = evaluate(q)
        integration = by_gate(q)["integration"]
        self.assertTrue(decision.ready)
        self.assertEqual((integration.applicability, integration.ready), ("current", True))
        self.assertEqual(integration.readiness_blockers, ())
        self.assertEqual(integration.validity_blockers, ())
        self.assertLess(decision.analysis.execution_order.index("unit"),
                        decision.analysis.execution_order.index("integration"))
        self.assertEqual(decision.analysis.graph.edges,
                         (Edge("integration", "unit", "after"),))
        changed = record(q, result("unit", outcome="failed"))
        self.assertTrue(evaluate(changed).ready)
        changed = reset(changed, ("unit",), reason="retry", expected_revision=1)
        self.assertTrue(evaluate(changed).ready)
        self.assertEqual(by_gate(changed)["integration"], integration)

    def test_execution_and_readiness_orders_are_independently_acyclic(self):
        q = qualification((gate("a", requires=("b",)), gate("b", after=("a",))),
                          (result("a"), result("b")))
        evaluation = evaluate(q)
        self.assertTrue(evaluation.ready)
        self.assertEqual(evaluation.analysis.readiness_order, ("b", "a"))
        self.assertEqual(evaluation.analysis.execution_order, ("a", "b"))

    def test_consumed_readiness_blocker_does_not_become_fictional_staleness(self):
        q = qualification((gate("package", consumes=("unit",)),
                           gate("unit", requires=("review",)), gate("review", selected=False)),
                          (result("package", consumed=("unit",)), result("unit")))
        decisions = by_gate(q)
        self.assertEqual((decisions["unit"].applicability, decisions["unit"].ready),
                         ("current", False))
        package = decisions["package"]
        self.assertEqual((package.outcome, package.applicability, package.ready),
                         ("passed", "current", False))
        self.assertEqual(package.readiness_blockers, (Edge("package", "unit", "consumes"),))
        self.assertEqual(package.validity_blockers, ())
        self.assertNotIn("consumed_result_changed", package.reasons)
        cleared = record(q, result("review"))
        self.assertTrue(evaluate(cleared).ready)
        self.assertIs(cleared.results[0], q.results[0])
        self.assertEqual(by_gate(cleared)["package"].validity_blockers, ())

    def test_consumes_records_exact_identity_and_epoch_even_for_equal_bytes(self):
        q = qualification((gate("package", consumes=("unit",)), gate("unit")),
                          (result("package", consumed=("unit",)), result("unit")))
        self.assertTrue(evaluate(q).ready)
        replaced = record(q, replace(q.results[1], id="same-bytes-new-result"))
        package = by_gate(replaced)["package"]
        self.assertEqual((package.outcome, package.applicability, package.ready),
                         ("passed", "stale", False))
        self.assertEqual(package.validity_blockers, (Edge("package", "unit", "consumes"),))
        self.assertEqual(package.readiness_blockers, ())
        self.assertEqual(replaced.gates[0].epoch, 0)
        self.assertIs(replaced.results[0], q.results[0])
        wrong_epoch = replace(q, results=(replace(q.results[0], consumed=(
            Selection("unit", "result:unit", 1),)), q.results[1]))
        self.assertEqual(by_gate(wrong_epoch)["package"].applicability, "stale")

    def test_consumption_requires_the_exact_declared_vector(self):
        q = qualification((gate("package", consumes=("unit",)), gate("unit"), gate("other")),
                          (result("package", consumed=("unit",)), result("unit"), result("other")))
        for selections in ((), (Selection("unit", "another-id", 0),),
                           (Selection("other", "result:other", 0),),
                           (Selection("unit", "result:unit", 0),
                            Selection("other", "result:other", 0))):
            with self.subTest(selections=selections):
                changed = replace(q, results=(replace(q.results[0], consumed=selections),)
                                  + q.results[1:])
                decision = by_gate(changed)["package"]
                self.assertEqual((decision.outcome, decision.applicability, decision.ready),
                                 ("passed", "stale", False))
        # A result cannot smuggle result-sensitive relations into an independent gate.
        independent = replace(q, results=(q.results[0], q.results[1],
                              replace(q.results[2], consumed=(Selection("unit", "result:unit", 0),))))
        self.assertEqual(by_gate(independent)["other"].applicability, "stale")

    def test_consumed_nonpass_is_invalidity_and_readiness_with_original_outcome(self):
        for outcome in ("failed", "interrupted", "not_run"):
            with self.subTest(outcome=outcome):
                q = qualification((gate("package", consumes=("unit",)), gate("unit")),
                                  (result("package", consumed=("unit",)),
                                   result("unit", outcome=outcome)))
                package = by_gate(q)["package"]
                edge = Edge("package", "unit", "consumes")
                self.assertEqual((package.outcome, package.applicability, package.ready),
                                 ("passed", "stale", False))
                self.assertEqual(package.validity_blockers, (edge,))
                self.assertEqual(package.readiness_blockers, (edge,))
                self.assertEqual(q.results[0].outcome, "passed")

    def test_consumed_unavailable_withdrawn_and_changed_projection_propagate(self):
        q = qualification((gate("package", consumes=("unit",)), gate("unit")),
                          (result("package", consumed=("unit",)), result("unit")))
        changed_inputs = replace(q, gates=(q.gates[0], replace(q.gates[1],
                                 projection=Projection((("source", "v2"),)))))
        for changed in (replace(q, unavailable=("result:unit",)),
                        replace(q, withdrawn=("result:unit",)), changed_inputs,
                        replace(q, gates=(q.gates[0], replace(q.gates[1],
                                  projection=Projection(complete=False))))):
            with self.subTest(qualification=changed):
                decision = by_gate(changed)["package"]
                self.assertEqual((decision.outcome, decision.applicability, decision.ready),
                                 ("passed", "stale", False))
                self.assertEqual(decision.validity_blockers,
                                 (Edge("package", "unit", "consumes"),))

    def test_mixed_diamond_propagates_only_declared_result_sensitive_effects(self):
        q = qualification((gate("base"), gate("left", consumes=("base",)),
                           gate("right", requires=("base",)),
                           gate("certifies-left", consumes=("left",), requires=("right",)),
                           gate("certifies-right", consumes=("right",), requires=("left",))),
                          (result("base"), result("left", consumed=("base",)), result("right"),
                           result("certifies-left", consumed=("left",)),
                           result("certifies-right", consumed=("right",))))
        self.assertTrue(evaluate(q).ready)
        changed = reset(q, ("base",), reason="base certification revoked", expected_revision=0)
        decisions = by_gate(changed)
        self.assertEqual(decisions["base"].applicability, "missing")
        self.assertEqual(decisions["left"].applicability, "stale")
        self.assertEqual(decisions["right"].applicability, "current")
        self.assertEqual(decisions["certifies-left"].applicability, "stale")
        self.assertEqual(decisions["certifies-right"].applicability, "current")
        self.assertTrue(all(not item.ready for item in decisions.values()))
        self.assertEqual(decisions["certifies-left"].validity_blockers,
                         (Edge("certifies-left", "left", "consumes"),))
        self.assertEqual(decisions["certifies-right"].validity_blockers, ())
        self.assertEqual(set(decisions["certifies-right"].readiness_blockers),
                         {Edge("certifies-right", "right", "consumes"),
                          Edge("certifies-right", "left", "requires")})
        self.assertEqual(changed.results, q.results)
        self.assertEqual(tuple(g.epoch for g in changed.gates), (1, 0, 0, 0, 0))

    def test_prerequisite_replacement_does_not_select_historical_downstream_pass(self):
        q = qualification((gate("package", consumes=("unit",)), gate("unit")),
                          (result("package", consumed=("unit",)), result("unit")))
        q = record(q, replace(q.results[1], id="unit-v2"))
        refreshed = replace(q.results[0], id="package-v2",
                            consumed=(Selection("unit", "unit-v2", 0),))
        q = record(q, refreshed)
        self.assertTrue(evaluate(q).ready)
        q = reset(q, ("unit",), reason="explicit reset", expected_revision=2)
        q = record(q, replace(q.results[1], id="unit-late"))
        self.assertIsNone(q.gates[1].selected)
        self.assertEqual(q.gates[0].selected, "package-v2")
        self.assertEqual(by_gate(q)["package"].applicability, "stale")
        q = record(q, replace(q.results[1], id="unit-v3", epoch=1))
        self.assertEqual(by_gate(q)["package"].applicability, "stale")
        self.assertEqual(q.gates[0].selected, "package-v2")
        self.assertEqual(q.gates[0].epoch, 0)
        self.assertEqual(len(q.results), 6)

    def test_shared_prefix_and_display_order_never_infer_unit_integration_edges(self):
        q = qualification((gate("test/unit"), gate("test/integration")),
                          (result("test/unit"), result("test/integration")))
        q = reset(q, ("test/integration",), reason="integration rerun", expected_revision=0)
        for ordered in (q, replace(q, gates=tuple(reversed(q.gates)))):
            with self.subTest(order=tuple(g.id for g in ordered.gates)):
                decisions = by_gate(ordered)
                self.assertEqual((decisions["test/unit"].applicability,
                                  decisions["test/unit"].ready), ("current", True))
                self.assertEqual(decisions["test/unit"].readiness_blockers, ())
                self.assertEqual(decisions["test/unit"].validity_blockers, ())
                self.assertEqual(evaluate(ordered).analysis.graph.edges, ())
                self.assertEqual(ordered.results, q.results)

    def test_deep_finite_consumption_chain_evaluates_every_node_without_recursion(self):
        count = max(2201, sys.getrecursionlimit() + 100)
        gates, results = [], []
        for index in range(count):
            name = f"gate-{index:05}"
            parents = (f"gate-{index - 1:05}",) if index else ()
            gates.append(gate(name, consumes=parents))
            results.append(result(name, consumed=parents))
        q = qualification(tuple(reversed(gates)), results)
        evaluation = evaluate(q)
        self.assertTrue(evaluation.ready)
        self.assertEqual(len(evaluation.gates), count)
        self.assertEqual(len(evaluation.analysis.graph.edges), count - 1)
        self.assertEqual(evaluation.analysis.readiness_order[0], "gate-00000")
        failed = replace(q, results=(replace(q.results[0], outcome="failed"),) + q.results[1:])
        decisions = by_gate(failed)
        self.assertEqual(decisions["gate-00000"].applicability, "current")
        self.assertTrue(all(decisions[f"gate-{index:05}"].applicability == "stale"
                            for index in range(1, count)))
        self.assertFalse(evaluate(failed).ready)

    def test_deep_readiness_blockage_does_not_turn_into_consumption_invalidity(self):
        count = max(2101, sys.getrecursionlimit() + 100)
        gates = [gate("review", selected=False)]
        results = []
        for index in range(count):
            name = f"gate-{index:05}"
            parent = "review" if not index else f"gate-{index - 1:05}"
            if index % 2:
                gates.append(gate(name, consumes=(parent,)))
                results.append(result(name, consumed=(parent,)))
            else:
                gates.append(gate(name, requires=(parent,)))
                results.append(result(name))
        q = qualification(tuple(reversed(gates)), results)
        decisions = by_gate(q)
        self.assertEqual(len(decisions), count + 1)
        for index in range(count):
            decision = decisions[f"gate-{index:05}"]
            self.assertEqual((decision.outcome, decision.applicability, decision.ready),
                             ("passed", "current", False))
            self.assertEqual(decision.validity_blockers, ())
            self.assertEqual(len(decision.readiness_blockers), 1)

    def test_evaluator_reports_exact_typed_readiness_cycle(self):
        q = qualification((gate("a", requires=("b",)),
                           gate("b", consumes=("c",)), gate("c", requires=("a",))),
                          (result("a"), result("b", consumed=("c",)), result("c")))
        with self.assertRaises(GraphCycle) as raised:
            evaluate(q)
        error = raised.exception
        self.assertEqual(error.graph_kind, "readiness")
        self.assertEqual(set(error.cycle), {Edge("a", "b", "requires"),
                                          Edge("b", "c", "consumes"),
                                          Edge("c", "a", "requires")})
        self.assertEqual(len(error.cycle), 3)
        for current, following in zip(error.cycle, error.cycle[1:] + error.cycle[:1]):
            self.assertEqual(current.prerequisite, following.dependent)

    def test_evaluator_rejects_execution_cycle_even_on_optional_missing_gates(self):
        q = qualification((gate("a", selected=False, required=False, after=("b",)),
                           gate("b", selected=False, required=False, after=("a",))), ())
        with self.assertRaises(GraphCycle) as raised:
            evaluate(q)
        self.assertEqual(raised.exception.graph_kind, "execution")
        self.assertEqual(set(raised.exception.cycle),
                         {Edge("a", "b", "after"), Edge("b", "a", "after")})

    def test_evaluator_rejects_each_relationship_self_cycle(self):
        for kind in ("requires", "consumes", "after"):
            with self.subTest(kind=kind):
                q = qualification((gate("self", **{kind: ("self",)}),),
                                  (result("self", consumed=("self",) if kind == "consumes" else ()),))
                with self.assertRaises(GraphCycle) as raised:
                    evaluate(q)
                self.assertEqual(raised.exception.graph_kind,
                                 "execution" if kind == "after" else "readiness")
                self.assertEqual(raised.exception.cycle, (Edge("self", "self", kind),))

    def test_graph_bound_relationships_cannot_be_removed_or_replaced(self):
        graph = Graph(("review", "unit"), (Edge("review", "unit", "requires"),))
        q = qualification((gate("review", requires=("unit",)), gate("unit")),
                          (result("review"), result("unit")), graph=graph)
        for other in (None, Graph(("review", "unit"), ()),
                      Graph(("review", "unit"), (Edge("review", "unit", "after"),))):
            with self.subTest(graph=other), self.assertRaises(InvalidRequest):
                replace(q, graph=other)
        for edges in ({"requires": ()}, {"requires": (), "after": ("unit",)},
                      {"consumes": ("unit",)}):
            with self.subTest(edges=edges), self.assertRaises(InvalidRequest):
                replace(q, gates=(replace(q.gates[0], **edges), q.gates[1]))
        self.assertTrue(evaluate(replace(q, graph=replace(graph))).ready)

    def test_graph_bound_transitions_and_action_preserve_captured_graph(self):
        graph = Graph(("review", "unit"), (Edge("review", "unit", "requires"),))
        q = qualification((gate("review", requires=("unit",)), gate("unit")),
                          (result("review"), result("unit")), graph=graph)
        before = pickle.dumps(q)
        prepared = prepare_action(q, "action", ActionDescriptor("git.commit", "captured"))
        self.assertIs(prepared.qualification.graph, graph)
        changed = reset(q, ("unit",), reason="verify again", expected_revision=0)
        self.assertIs(changed.graph, graph)
        changed = record(changed, replace(q.results[1], id="new-unit", epoch=1))
        self.assertIs(changed.graph, graph)
        self.assertTrue(evaluate(changed).ready)
        self.assertEqual(pickle.dumps(q), before)

    def test_graph_nodes_must_exactly_match_admitted_population(self):
        for graph in (Graph(("review",), ()), Graph(("review", "unit", "extra"), ())):
            with self.subTest(graph=graph), self.assertRaises(InvalidRequest):
                qualification((gate("review"), gate("unit")),
                              (result("review"), result("unit")), graph=graph)
        for graph in (Graph(("review",), ()), Graph(("review", "unit", "extra"), ())):
            with self.subTest(population_graph=graph), self.assertRaises(InvalidRequest):
                qualification((gate("review"),), (result("review"),), graph=graph,
                              population=population("review", "unit"))

    def test_sparse_runtime_cannot_erase_frozen_readiness_edges(self):
        graph = Graph(("review", "unit"), (Edge("review", "unit", "requires"),))
        q = qualification((gate("review", requires=("unit",)),), (result("review"),),
                          graph=graph, population=population("review", "unit"))
        evaluation = evaluate(q)
        self.assertEqual(evaluation.missing_runtime, ("unit",))
        self.assertEqual(evaluation.analysis.graph, graph)
        self.assertFalse(evaluation.ready)
        review = by_gate(q)["review"]
        self.assertEqual((review.applicability, review.ready), ("current", False))
        self.assertEqual(review.readiness_blockers, (Edge("review", "unit", "requires"),))
        self.assertEqual(review.validity_blockers, ())
        with self.assertRaises(InvalidRequest):
            replace(q, gates=(replace(q.gates[0], requires=()),))

    def test_sparse_intermediate_preserves_graph_and_blocks_certification(self):
        graph = Graph(("base", "middle", "package"),
                      (Edge("middle", "base", "requires"),
                       Edge("package", "middle", "consumes")))
        q = qualification((gate("base"), gate("package", consumes=("middle",))),
                          (result("base"), result("middle"),
                           result("package", consumed=("middle",))),
                          graph=graph, population=population("base", "middle", "package"))
        evaluation = evaluate(q)
        self.assertEqual(evaluation.missing_runtime, ("middle",))
        self.assertEqual(evaluation.analysis.graph, graph)
        self.assertEqual(evaluation.analysis.readiness_order, ("base", "middle", "package"))
        decisions = by_gate(q)
        self.assertEqual((decisions["middle"].outcome, decisions["middle"].applicability),
                         (None, "missing"))
        self.assertEqual(decisions["package"].applicability, "stale")
        self.assertEqual(decisions["package"].validity_blockers,
                         (Edge("package", "middle", "consumes"),))
        self.assertEqual(decisions["package"].readiness_blockers,
                         (Edge("package", "middle", "consumes"),))
        self.assertEqual(q.results[1].outcome, "passed")


if __name__ == "__main__":
    unittest.main()
