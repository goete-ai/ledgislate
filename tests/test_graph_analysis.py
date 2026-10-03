"""Independent graph admission, ordering and exact cycle-witness regressions."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import pickle
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.graphs import Edge, Graph, GraphAnalysis, GraphCycle, analyze_graph


class GraphAnalysisTests(unittest.TestCase):
    def assert_order(self, order, graph, kinds):
        self.assertCountEqual(order, graph.nodes)
        self.assertEqual(len(order), len(set(order)))
        positions = {node: index for index, node in enumerate(order)}
        for edge in graph.edges:
            if edge.kind in kinds:
                self.assertLess(positions[edge.prerequisite], positions[edge.dependent])

    def cycle(self, graph, kind, expected):
        with self.assertRaises(GraphCycle) as caught:
            analyze_graph(graph)
        failure = caught.exception
        self.assertIsInstance(failure, InvalidRequest)
        self.assertEqual(failure.code, "invalid_request")
        self.assertEqual(failure.graph_kind, kind)
        self.assertEqual(failure.cycle, expected)
        self.assertTrue(failure.cycle)
        for index, edge in enumerate(failure.cycle):
            self.assertIn(edge, graph.edges)
            self.assertEqual(edge.prerequisite,
                             failure.cycle[(index + 1) % len(failure.cycle)].dependent)
            self.assertIn(f"{edge.dependent} -[{edge.kind}]-> {edge.prerequisite}",
                          failure.message)
        return failure

    def test_empty_graph_has_empty_independent_orders(self):
        graph = Graph(())
        analysis = analyze_graph(graph)
        self.assertIs(analysis.graph, graph)
        self.assertEqual(analysis.readiness_order, ())
        self.assertEqual(analysis.execution_order, ())

    def test_names_and_input_order_create_no_edges(self):
        graph = Graph(("test/unit", "test", "test/integration", "01", "00"))
        analysis = analyze_graph(graph)
        self.assertEqual(graph.edges, ())
        self.assertEqual(analysis.readiness_order, tuple(sorted(graph.nodes)))
        self.assertEqual(analysis.execution_order, analysis.readiness_order)

    def test_canonical_graph_and_analysis_ignore_declaration_order(self):
        edges = (Edge("join", "right", "requires"),
                 Edge("join", "left", "consumes"),
                 Edge("right", "root", "after"),
                 Edge("left", "root", "requires"))
        graph = Graph(("right", "root", "join", "left"), edges)
        reverse = Graph(tuple(reversed(graph.nodes)), tuple(reversed(edges)))
        self.assertEqual(graph, reverse)
        self.assertEqual(graph.edges,
                         tuple(sorted(edges, key=lambda edge:
                                      (edge.dependent, edge.kind, edge.prerequisite))))
        self.assertEqual(analyze_graph(graph), analyze_graph(reverse))

    def test_mixed_diamond_preserves_all_typed_edges(self):
        edges = (Edge("release", "unit", "requires"),
                 Edge("release", "integration", "consumes"),
                 Edge("unit", "build", "consumes"),
                 Edge("integration", "build", "requires"),
                 Edge("integration", "unit", "after"))
        graph = Graph(("release", "unit", "integration", "build", "independent"), edges)
        analysis = analyze_graph(graph)
        self.assertCountEqual(analysis.graph.edges, edges)
        self.assert_order(analysis.readiness_order, graph, ("requires", "consumes"))
        self.assert_order(analysis.execution_order, graph, ("after",))
        self.assertIn("independent", analysis.readiness_order)
        self.assertIn("independent", analysis.execution_order)

    def test_distinct_kinds_on_same_pair_are_not_duplicates(self):
        edges = tuple(Edge("dependent", "prerequisite", kind)
                      for kind in ("requires", "consumes", "after"))
        analysis = analyze_graph(Graph(("prerequisite", "dependent"), edges))
        self.assertCountEqual(analysis.graph.edges, edges)
        self.assertEqual(analysis.readiness_order, ("prerequisite", "dependent"))
        self.assertEqual(analysis.execution_order, ("prerequisite", "dependent"))

    def test_cross_family_cycle_has_valid_separate_orders(self):
        graph = Graph(("a", "b"), (Edge("a", "b", "requires"), Edge("b", "a", "after")))
        analysis = analyze_graph(graph)
        self.assertEqual(analysis.readiness_order, ("b", "a"))
        self.assertEqual(analysis.execution_order, ("a", "b"))
        consumes = Graph(graph.nodes, (Edge("a", "b", "consumes"), Edge("b", "a", "after")))
        self.assertEqual(analyze_graph(consumes).readiness_order, ("b", "a"))

    def test_requires_cycle_reports_exact_typed_edges(self):
        edges = (Edge("a", "b", "requires"), Edge("b", "a", "requires"))
        self.cycle(Graph(("a", "b"), edges), "readiness", edges)

    def test_consumes_cycle_reports_readiness_failure(self):
        edges = (Edge("a", "b", "consumes"), Edge("b", "a", "consumes"))
        self.cycle(Graph(("a", "b"), edges), "readiness", edges)

    def test_mixed_readiness_cycle_keeps_kinds_and_excludes_path_prefix(self):
        prefix = Edge("0-prefix", "a", "requires")
        edges = (Edge("a", "b", "consumes"), Edge("b", "c", "requires"),
                 Edge("c", "a", "consumes"))
        graph = Graph(("0-prefix", "a", "b", "c"), (prefix,) + edges)
        self.cycle(graph, "readiness", edges)

    def test_after_cycle_reports_execution_failure(self):
        edges = (Edge("a", "b", "after"), Edge("b", "a", "after"))
        self.cycle(Graph(("a", "b"), edges), "execution", edges)

    def test_self_cycles_retain_exact_relation_kind(self):
        for kind in ("requires", "consumes", "after"):
            with self.subTest(kind=kind):
                edge = Edge("self", "self", kind)
                self.cycle(Graph(("self",), (edge,)),
                           "execution" if kind == "after" else "readiness", (edge,))

    def test_disconnected_component_cycle_is_not_omitted(self):
        edges = (Edge("a", "b", "requires"), Edge("y", "z", "consumes"),
                 Edge("z", "y", "requires"))
        self.cycle(Graph(("a", "b", "x", "y", "z"), edges), "readiness", edges[1:])

    def test_cycle_choice_is_canonical_under_reordered_inputs(self):
        edges = (Edge("a", "b", "requires"), Edge("b", "a", "requires"),
                 Edge("a", "b", "consumes"), Edge("x", "x", "after"))
        expected = (edges[2], edges[1])
        graph = Graph(("x", "b", "a"), edges)
        first = self.cycle(graph, "readiness", expected)
        reverse = Graph(tuple(reversed(graph.nodes)), tuple(reversed(edges)))
        second = self.cycle(reverse, "readiness", expected)
        self.assertEqual(first.message, second.message)

    def test_deep_finite_chain_never_recurses_or_truncates(self):
        nodes = tuple(f"node-{number:05d}" for number in range(5000))
        edges = tuple(Edge(nodes[index], nodes[index + 1],
                           "requires" if index % 2 else "consumes")
                      for index in range(len(nodes) - 1))
        graph = Graph(nodes, edges)
        analysis = analyze_graph(graph)
        self.assertEqual(analysis.readiness_order, tuple(reversed(nodes)))
        self.assertEqual(analysis.execution_order, nodes)
        self.assertEqual(len(analysis.graph.edges), 4999)

    def test_deep_finite_cycle_has_complete_witness_without_recursion(self):
        nodes = tuple(f"node-{number:05d}" for number in range(3000))
        edges = tuple(Edge(nodes[index], nodes[(index + 1) % len(nodes)], "after")
                      for index in range(len(nodes)))
        self.cycle(Graph(nodes, edges), "execution", edges)

    def test_malformed_edges_reject_without_coercion(self):
        for values in (("", "b", "requires"), ("a", " ", "requires"),
                       (1, "b", "requires"), ("a", None, "requires"),
                       ("a", "b", "Requires"), ("a", "b", ""),
                       ("a", "b", None), ("a", "b", ["requires"])):
            with self.subTest(values=values), self.assertRaises(InvalidRequest):
                Edge(*values)

    def test_malformed_graphs_reject_without_coercion_or_silent_deduplication(self):
        edge = Edge("a", "b", "requires")
        for nodes, edges in ((["a", "b"], (edge,)), (("a", "a", "b"), ()),
                             (("a", 1), ()), (("a", " "), ()),
                             (("a", "b"), [edge]), (("a", "b"), ("edge",)),
                             (("a", "b"), (edge, edge)), (("a",), (edge,)),
                             (("b",), (edge,))):
            with self.subTest(nodes=nodes, edges=edges), self.assertRaises(InvalidRequest):
                Graph(nodes, edges)
        with self.assertRaises(InvalidRequest):
            analyze_graph(("a", "b"))

    def test_analysis_rejects_missing_duplicate_foreign_or_reversed_nodes(self):
        graph = Graph(("a", "b"), (Edge("a", "b", "requires"),))
        analysis = analyze_graph(graph)
        for order in (("a",), ("b", "b"), ("b", "x"), ["b", "a"], ("b", 1),
                      ("a", "b")):
            with self.subTest(order=order), self.assertRaises(InvalidRequest):
                replace(analysis, readiness_order=order)
        with self.assertRaises(InvalidRequest):
            GraphAnalysis(None, (), ())
        after = analyze_graph(Graph(("a", "b"), (Edge("a", "b", "after"),)))
        with self.assertRaises(InvalidRequest):
            replace(after, execution_order=("a", "b"))

    def test_graph_analysis_is_read_only_and_values_are_frozen(self):
        graph = Graph(("a", "b"), (Edge("a", "b", "requires"),))
        before = pickle.dumps(graph)
        analysis = analyze_graph(graph)
        self.assertEqual(pickle.dumps(graph), before)
        with self.assertRaises(FrozenInstanceError):
            graph.nodes = ()
        with self.assertRaises(FrozenInstanceError):
            graph.edges[0].kind = "after"
        with self.assertRaises(FrozenInstanceError):
            analysis.readiness_order = ()


if __name__ == "__main__":
    unittest.main()
