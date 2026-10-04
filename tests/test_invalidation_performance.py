"""Optimized impact computation equals the simple reference, with counted work."""

import random
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.candidates import Inventory, InventoryEntry
from ledgislate.domain.catalogue import InputContract
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.fingerprints import project
from ledgislate.domain.graphs import Edge, Graph
from ledgislate.domain.impact_index import Budget, SetIndex, affected, project_indexed
from ledgislate.domain.selectors import InputSet, parse_selector

SETS = {
    "source": InputSet("source", (parse_selector("src/**"),), (parse_selector("**/gen_*"),)),
    "generated": InputSet("generated", (parse_selector("src/**/gen_*"),)),
    "shared": InputSet("shared", (parse_selector("lib/**"), parse_selector({"literal": "a.toml"}))),
    "docs": InputSet("docs", (parse_selector("**/*.md"),)),
    "global": InputSet("global", (parse_selector({"literal": ".gitattributes"}),)),
}


def inventory(rng, count):
    folders = ("src", "src/x", "src/x/y", "lib", "doc", "other")
    paths = {f"{rng.choice(folders)}/{rng.choice(('gen_', 'f', 'm'))}{n}"
             f"{rng.choice(('.py', '.md', ''))}".encode() for n in range(count)}
    paths.add(b".gitattributes")
    return Inventory(tuple(InventoryEntry(p, "file", rng.choice(("100644", "100755")),
                                          "sha1:" + format(rng.getrandbits(160), "040x"))
                           for p in sorted(paths)), True)


CONTRACTS = [InputContract("declared", names) for names in
             (("source",), ("source", "shared"), ("generated",), ("docs",),
              ("source", "generated", "shared", "docs"), ("shared",))]


class Differential(unittest.TestCase):
    def test_indexed_projections_equal_the_reference_on_random_inventories(self):
        rng = random.Random(7)
        for round_number in range(30):
            inv = inventory(rng, rng.randint(0, 400))
            index = SetIndex.build(inv, SETS)
            for contract in CONTRACTS:
                for globals_ in ((), ("global",)):
                    expected = project(inv, "c", contract, sets=SETS, global_sets=globals_)
                    actual = project_indexed(index, "c", contract, sets=SETS,
                                             global_sets=globals_)
                    self.assertEqual(actual, expected, (round_number, contract.sets, globals_))

    def test_non_declared_modes_delegate_to_the_reference(self):
        inv = inventory(random.Random(1), 10)
        index = SetIndex.build(inv, SETS)
        self.assertEqual(project_indexed(index, "c", InputContract(), sets=SETS,
                                         candidate_content="sha256:x"),
                         project(inv, "c", InputContract(), sets=SETS,
                                 candidate_content="sha256:x"))


class WorkCounts(unittest.TestCase):
    def test_index_work_is_independent_of_the_number_of_gates(self):
        inv = inventory(random.Random(3), 2000)
        budget = Budget()
        index = SetIndex.build(inv, SETS, budget=budget)
        selectors = sum(len(g.include) + len(g.exclude) for g in SETS.values())
        self.assertEqual(budget.used, len(inv.entries) * selectors)
        cache = {}
        for gate in range(500):
            project_indexed(index, "c", CONTRACTS[gate % len(CONTRACTS)], sets=SETS, cache=cache)
        self.assertEqual(len(cache), len(CONTRACTS))
        self.assertEqual(budget.used, len(inv.entries) * selectors)

    def test_traversal_visits_only_downstream_consumes_edges(self):
        nodes = tuple(f"g{i}" for i in range(10000))
        edges = [Edge(f"g{i}", f"g{i - 1}", "consumes") for i in range(1, 5000)]
        edges += [Edge(f"g{i}", f"g{i - 1}", "requires") for i in range(5001, 10000)]
        graph = Graph(nodes, tuple(edges))
        result = affected(graph, frozenset({"g4990"}))
        self.assertEqual(result.gates, frozenset(f"g{i}" for i in range(4990, 5000)))
        self.assertEqual((result.edges_visited, result.exhausted), (9, False))
        unrelated = affected(graph, frozenset({"g9000"}))
        self.assertEqual((unrelated.gates, unrelated.edges_visited), (frozenset({"g9000"}), 0))
        everything = affected(graph, frozenset({"g0"}))
        self.assertEqual(len(everything.gates), 5000)

    def test_exhausted_budgets_are_explicitly_incomplete(self):
        inv = inventory(random.Random(5), 300)
        partial = SetIndex.build(inv, SETS, budget=Budget(50))
        self.assertFalse(partial.complete)
        self.assertFalse(project_indexed(partial, "c", CONTRACTS[0], sets=SETS).complete)
        nodes = tuple(f"g{i}" for i in range(100))
        graph = Graph(nodes, tuple(Edge(f"g{i}", f"g{i - 1}", "consumes") for i in range(1, 100)))
        result = affected(graph, frozenset({"g0"}), budget=Budget(10))
        self.assertTrue(result.exhausted)
        self.assertEqual(result.gates, frozenset(nodes))  # Conservative, never fewer.
        for limit in (-1, "10"):
            with self.assertRaises(InvalidRequest):
                Budget(limit)
        with self.assertRaises(InvalidRequest):
            affected(graph, frozenset({"nope"}))

    def test_broad_patterns_over_many_unchanged_paths_measured(self):
        inv = inventory(random.Random(11), 20000)
        start = time.perf_counter()
        index = SetIndex.build(inv, SETS)
        indexed = [project_indexed(index, "c", c, sets=SETS) for c in CONTRACTS]
        fast = time.perf_counter() - start
        start = time.perf_counter()
        reference = [project(inv, "c", c, sets=SETS) for c in CONTRACTS]
        slow = time.perf_counter() - start
        self.assertEqual(indexed, reference)
        print(f"\nmeasurement paths={len(inv.entries)} contracts={len(CONTRACTS)} "
              f"indexed={fast:.3f}s reference={slow:.3f}s", file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
