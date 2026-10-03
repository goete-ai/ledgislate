"""Authored dependency mapping through production profile and binding services.

Literal expected edges and instance identities are independent of the resolver.
These checks exercise supplied catalogue bytes and runtime facts, not persistence
or a future command-line qualification adapter.
"""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.actions import ActionDescriptor, prepare_action
from ledgislate.domain.catalogue import replace_definition
from ledgislate.domain.contracts import evaluate
from ledgislate.domain.errors import Conflict, InvalidRequest, NotReady
from ledgislate.domain.graphs import Edge, Graph, GraphCycle, analyze_graph
from ledgislate.services.profiles import bind_profile, resolve_profile
from test_profile_resolution import gate, profile, qualification


def edge_rows(graph):
    return tuple((edge.dependent, edge.prerequisite, edge.kind) for edge in graph.edges)


class GraphProfileResolution(unittest.TestCase):
    def test_names_membership_and_authored_order_create_no_edges(self):
        source = (gate("test/integration") + gate("test/unit") + gate("test")
                  + profile(members=("test/unit", "test", "test/integration")))
        resolved = resolve_profile(source, "commit")
        self.assertEqual(resolved.graph.nodes, ("test", "test/integration", "test/unit"))
        self.assertEqual(resolved.graph.edges, ())
        reordered = resolve_profile(gate("test") + gate("test/unit") + gate("test/integration")
                                    + profile(members=("test/integration", "test", "test/unit")),
                                    "commit")
        self.assertEqual(resolved.graph, reordered.graph)

    def test_mixed_edge_diamond_retains_each_declared_kind(self):
        source = (gate("base") + gate("left", requires=["base"])
                  + gate("right", after=["base"])
                  + gate("top", consumes=["left"], requires=["right"], after=["base"])
                  + profile(members=("top", "left", "right", "base")))
        resolved = resolve_profile(source, "commit")
        self.assertEqual(edge_rows(resolved.graph), (
            ("left", "base", "requires"), ("right", "base", "after"),
            ("top", "base", "after"), ("top", "left", "consumes"),
            ("top", "right", "requires")))
        analysis = analyze_graph(resolved.graph)
        positions = {identity: index for index, identity in enumerate(analysis.readiness_order)}
        self.assertLess(positions["base"], positions["left"])
        self.assertLess(positions["left"], positions["top"])
        self.assertLess(positions["right"], positions["top"])

    def test_same_pair_may_have_three_distinct_relationships(self):
        resolved = resolve_profile(gate("build") + gate("review", requires=["build"],
                                   after=["build"], consumes=["build"])
                                   + profile(members=("review", "build")), "commit")
        self.assertEqual(edge_rows(resolved.graph), (("review", "build", "after"),
                          ("review", "build", "consumes"), ("review", "build", "requires")))

    def test_matrix_sources_resolve_to_one_explicit_singleton_target(self):
        for kind in ("requires", "after", "consumes"):
            with self.subTest(kind=kind):
                resolved = resolve_profile(gate("build") + gate("test", matrix={"os": ["windows", "linux"]},
                                           **{kind: ["build"]})
                                           + profile(members=("test", "build")), "commit")
                self.assertEqual(edge_rows(resolved.graph), (("test[os=linux]", "build", kind),
                                                            ("test[os=windows]", "build", kind)))

    def test_one_cell_matrix_target_resolves_its_exact_encoded_instance(self):
        resolved = resolve_profile(gate("build", matrix={"variant": ["linux/é"]})
                                   + gate("test", requires=["build"])
                                   + profile(members=("test", "build")), "commit")
        self.assertEqual(edge_rows(resolved.graph), (("test", "build[variant=linux%2F%C3%A9]", "requires"),))

    def test_multi_instance_target_is_ambiguous_even_with_identical_source_axes(self):
        for kind in ("requires", "after", "consumes"):
            for matrix in (None, {"os": ["linux", "windows"]}, {"os": ["linux"]}):
                source_fields = {} if matrix is None else {"matrix": matrix}
                source = (gate("build", matrix={"os": ["linux", "windows"]})
                          + gate("test", **source_fields, **{kind: ["build"]})
                          + profile(members=("test", "build")))
                with self.subTest(kind=kind, matrix=matrix):
                    with self.assertRaisesRegex(InvalidRequest, "ambiguous dependency"):
                        resolve_profile(source, "commit")

    def test_unknown_nonmember_and_disabled_prerequisites_reject_for_all_kinds(self):
        for kind in ("requires", "after", "consumes"):
            for target_state, target_definition, members, dispositions, message in (
                    ("unknown", b"", ("test",), {}, "unknown dependency"),
                    ("nonmember", gate("build"), ("test",), {}, "outside the profile"),
                    ("disabled", gate("build", required=False), ("test", "build"),
                     {"build": "disabled"}, "disabled in the profile")):
                source = (target_definition + gate("test", **{kind: ["build"]})
                          + profile(members=members, requirements=dispositions))
                with self.subTest(kind=kind, target_state=target_state):
                    with self.assertRaisesRegex(InvalidRequest, message):
                        resolve_profile(source, "commit")

    def test_disabled_sources_keep_definitions_without_activating_outgoing_edges(self):
        resolved = resolve_profile(gate("test") + gate("advisory", required=False,
                                   requires=["missing"], after=["missing"], consumes=["missing"])
                                   + profile(members=("test", "advisory"),
                                             requirements={"advisory": "disabled"}), "commit")
        self.assertEqual(resolved.graph, Graph(("test",), ()))
        self.assertEqual(resolved.definitions[0].requires, ("missing",))
        self.assertEqual(resolved.population.instances[0].requirement, "disabled")

    def test_optional_prerequisite_remains_an_active_graph_node(self):
        resolved = resolve_profile(gate("review", required=False) + gate("publish", requires=["review"])
                                   + profile(members=("publish", "review")), "commit")
        self.assertEqual(resolved.graph.nodes, ("publish", "review"))
        self.assertEqual(edge_rows(resolved.graph), (("publish", "review", "requires"),))

    def test_self_and_mixed_readiness_cycles_have_typed_witnesses(self):
        cases = ((gate("a", requires=["a"]), ("a",), "readiness", ("requires",)),
                 (gate("a", consumes=["a"]), ("a",), "readiness", ("consumes",)),
                 (gate("a", after=["a"]), ("a",), "execution", ("after",)),
                 (gate("a", requires=["b"]) + gate("b", consumes=["a"]), ("a", "b"),
                  "readiness", ("requires", "consumes")))
        for definitions, members, graph_kind, kinds in cases:
            with self.subTest(members=members, kinds=kinds), self.assertRaises(GraphCycle) as caught:
                resolve_profile(definitions + profile(members=members), "commit")
            self.assertEqual(caught.exception.graph_kind, graph_kind)
            self.assertCountEqual((edge.kind for edge in caught.exception.cycle), kinds)
            self.assertEqual(caught.exception.cycle[-1].prerequisite,
                             caught.exception.cycle[0].dependent)

    def test_reverse_ordering_and_readiness_do_not_create_a_readiness_cycle(self):
        resolved = resolve_profile(gate("a", requires=["b"]) + gate("b", after=["a"])
                                   + profile(members=("a", "b")), "commit")
        analysis = analyze_graph(resolved.graph)
        self.assertEqual(analysis.readiness_order, ("b", "a"))
        self.assertEqual(analysis.execution_order, ("a", "b"))

    def test_profile_graph_and_edges_are_frozen(self):
        resolved = resolve_profile(gate("build") + gate("test", requires=["build"])
                                   + profile(members=("test", "build")), "commit")
        for value, attribute, replacement in ((resolved, "graph", None),
                                              (resolved.graph, "nodes", ()),
                                              (resolved.graph.edges[0], "kind", "after")):
            with self.subTest(attribute=attribute), self.assertRaises(FrozenInstanceError):
                setattr(value, attribute, replacement)


class GraphProfileBinding(unittest.TestCase):
    def test_empty_runtime_edges_are_supplied_by_each_authored_relationship(self):
        for kind in ("requires", "after", "consumes"):
            with self.subTest(kind=kind):
                resolved = resolve_profile(gate("build") + gate("test", **{kind: ["build"]})
                                           + profile(members=("test", "build")), "commit")
                facts = qualification((("build", True, "passed"), ("test", True, "passed")))
                bound = bind_profile(resolved, facts)
                self.assertEqual(getattr(bound.gates[1], kind), ("build",))
                self.assertEqual(getattr(facts.gates[1], kind), ())
                self.assertEqual(bound.results, facts.results)
                self.assertEqual(bound.graph, resolved.graph)
                self.assertEqual(bind_profile(resolved, bound), bound)

    def test_matching_runtime_edges_accept_order_independent_exact_policy(self):
        resolved = resolve_profile(gate("a") + gate("b") + gate("test", requires=["b", "a"])
                                   + profile(members=("test", "b", "a")), "commit")
        facts = qualification((("a", True, "passed"), ("b", True, "passed"), ("test", True, "passed")))
        facts = replace(facts, gates=facts.gates[:2] + (replace(facts.gates[2], requires=("b", "a")),))
        bound = bind_profile(resolved, facts)
        self.assertEqual(bound.gates[2].requires, ("a", "b"))
        self.assertTrue(evaluate(bound).ready)

    def test_nonempty_partial_wrong_or_extra_runtime_edge_sets_reject(self):
        for kind in ("requires", "after", "consumes"):
            resolved = resolve_profile(gate("a") + gate("b") + gate("c")
                                       + gate("test", **{kind: ["a", "b"]})
                                       + profile(members=("test", "a", "b", "c")), "commit")
            facts = qualification((("a", True, "passed"), ("b", True, "passed"),
                                   ("c", True, "passed"), ("test", True, "passed")))
            for targets in (("a",), ("c",), ("a", "b", "c")):
                forged = replace(facts, gates=facts.gates[:3] + (replace(facts.gates[3], **{kind: targets}),))
                with self.subTest(kind=kind, targets=targets), self.assertRaisesRegex(InvalidRequest, "authored policy"):
                    bind_profile(resolved, forged)

    def test_sparse_runtime_uses_complete_policy_graph_and_required_prerequisite(self):
        resolved = resolve_profile(gate("review", required=False) + gate("publish", requires=["review"])
                                   + profile(members=("publish", "review")), "commit")
        bound = bind_profile(resolved, qualification((("publish", True, "passed"),)))
        decision = evaluate(bound)
        self.assertEqual(bound.graph.nodes, ("publish", "review"))
        self.assertEqual(decision.missing_runtime, ("review",))
        self.assertFalse(decision.ready)
        self.assertEqual(decision.gates[0].applicability, "current")
        self.assertIn("requires:review", decision.gates[0].reasons)
        with self.assertRaises(NotReady):
            prepare_action(bound, "action", ActionDescriptor("git.commit", "candidate"))

    def test_forged_graph_cannot_replace_source_derived_snapshot(self):
        resolved = resolve_profile(gate("build") + gate("test", requires=["build"])
                                   + profile(members=("test", "build")), "commit")
        for graph in (Graph(resolved.graph.nodes, ()), Graph(("build",), ()),
                      Graph(resolved.graph.nodes, (Edge("test", "build", "after"),))):
            with self.subTest(graph=graph), self.assertRaisesRegex(InvalidRequest, "captured catalogue"):
                bind_profile(replace(resolved, graph=graph), qualification())

    def test_changed_graph_with_same_population_requires_explicit_policy_refresh(self):
        original = resolve_profile(gate("build") + gate("test")
                                   + profile(members=("test", "build")), "commit")
        edited = replace_definition(original.catalogue, "gate", "test", metadata={
            "id": "test", "requires": ["build"]})
        current = resolve_profile(edited.source, "commit")
        self.assertEqual(original.population, current.population)
        bound = bind_profile(original, qualification((("build", True, "passed"), ("test", True, "passed"))))
        self.assertTrue(evaluate(bound).ready)
        with self.assertRaisesRegex(Conflict, "different dependency graph"):
            bind_profile(current, bound)
        self.assertEqual(bound.graph.edges, ())

    def test_population_with_only_disabled_members_has_an_empty_graph(self):
        resolved = resolve_profile(gate("advisory", required=False, requires=["missing"])
                                   + profile(members=("advisory",), requirements={"advisory": "disabled"},
                                             allow_empty=True), "commit")
        bound = bind_profile(resolved, qualification())
        self.assertEqual(bound.graph, Graph((), ()))
        self.assertTrue(evaluate(bound).ready)


if __name__ == "__main__":
    unittest.main()
