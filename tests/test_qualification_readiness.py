"""Readiness across results, decisions, current evidence and aggregate gates."""

from dataclasses import replace
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import CaseBook, open_case
from ledgislate.domain.contracts import Gate, Projection, Qualification, Candidate, reset
from ledgislate.domain.graphs import Edge
from ledgislate.domain.provenance import Origin
from ledgislate.domain.readiness import assess
from ledgislate.domain.results import EvidenceRef, record_result
from ledgislate.domain.satisfaction import Decision, decide
from ledgislate.domain.tickets import issue_ticket
from ledgislate.services.policy import create_qualification
from test_policy_revisions import gate, profile
from test_qualification_cases import MAIN, qid
from test_qualification_tickets import tid

CASE = qid(1)
INPUTS = Projection((("source", "bytes-1"),))
MANUAL = Origin("manual_assertion", actor="agent")
NOW = 100


def book(source, rows):
    empty = Qualification(str(CASE), Candidate("candidate", "content"), "unfrozen",
                          tuple(Gate(name, 0, INPUTS) for name in rows))
    return open_case(CaseBook(), create_qualification(empty, source, "commit"), MAIN,
                     case_id=CASE)


class Runner:
    def __init__(self, value):
        self.value, self.number = value, 0

    def pass_(self, gate_id, outcome="passed", capture="cap"):
        self.number += 1
        self.value = issue_ticket(self.value, CASE, gate_id, ticket_id=tid(self.number),
                                  request=f"r{self.number}")[0]
        self.value = record_result(self.value, CASE, tid(self.number),
                                   result_id=f"{gate_id}-{self.number}", outcome=outcome,
                                   evidence=(EvidenceRef(capture, "message", "owned_original"),),
                                   origin=MANUAL)
        return self

    def reset(self, *gates):
        q = self.value.get(CASE).qualification
        self.value = self.value.__class__((replace(self.value.get(CASE), qualification=reset(
            q, gates, reason="reset", expected_revision=q.revision)),), self.value.selected)
        return self

    def rows(self, **options):
        result = assess(self.value, CASE, now=NOW, **options)
        return {g.gate: (g.satisfied_by, g.applicability, g.ready) for g in result.gates}, result


def chain(depth):
    source = gate("g0")
    for index in range(1, depth):
        source += gate(f"g{index}", consumes=[f"g{index - 1}"])
    return source + profile(tuple(f"g{i}" for i in range(depth)))


class Graphs(unittest.TestCase):
    def test_deep_consumes_chain_invalidates_transitively_after_replacement(self):
        depth = 30
        run = Runner(book(chain(depth), tuple(f"g{i}" for i in range(depth))))
        for index in range(depth):
            run.pass_(f"g{index}")
        rows, result = run.rows()
        self.assertTrue(result.ready)
        run.pass_("g10")  # Replace a consumed result in the middle.
        rows, result = run.rows()
        self.assertEqual(rows["g9"], ("passed", "current", True))
        self.assertEqual(rows["g10"], ("passed", "current", True))
        self.assertEqual(rows["g11"][1], "stale")
        for index in range(11, depth):
            self.assertFalse(rows[f"g{index}"][2], f"g{index}")
        self.assertFalse(result.ready)

    def test_diamond_with_mixed_edges_and_unrelated_checks(self):
        source = (gate("base") + gate("left", consumes=["base"]) + gate("right", requires=["base"])
                  + gate("top", consumes=["left"], requires=["right"]) + gate("lint")
                  + profile(("base", "left", "right", "top", "lint")))
        run = Runner(book(source, ("base", "left", "right", "top", "lint")))
        for name in ("base", "left", "right", "top", "lint"):
            run.pass_(name)
        self.assertTrue(run.rows()[1].ready)
        run.reset("base")
        rows, result = run.rows()
        self.assertEqual(rows["base"], ("unsatisfied", "missing", False))
        self.assertEqual(rows["left"][1], "stale")          # consumed result was reset
        self.assertEqual(rows["right"], ("passed", "current", False))  # readiness only
        self.assertEqual(rows["top"][1], "stale")           # transitively through left
        self.assertEqual(rows["lint"], ("passed", "current", True))    # unrelated
        right = next(g for g in result.gates if g.gate == "right")
        self.assertEqual((right.readiness_blockers, right.reasons),
                         ((Edge("right", "base", "requires"),), ("requires:base",)))
        top = next(g for g in result.gates if g.gate == "top")
        self.assertEqual(top.validity_blockers, (Edge("top", "left", "consumes"),))
        self.assertIn("consumed_result_changed", top.reasons)

    def test_unchanged_readiness_prerequisite_keeps_dependents_valid(self):
        source = gate("build") + gate("test", requires=["build"]) + profile(("build", "test"))
        run = Runner(book(source, ("build", "test"))).pass_("build").pass_("test")
        run.pass_("build")  # A new build result with the same inputs.
        rows, result = run.rows()
        self.assertEqual(rows["test"], ("passed", "current", True))
        self.assertTrue(result.ready)


class Decisions(unittest.TestCase):
    def test_waived_prerequisite_satisfies_requires_but_not_consumes(self):
        source = (gate("docs", satisfaction=["waiver"]) + gate("site", requires=["docs"])
                  + gate("bundle", consumes=["docs"]) + profile(("docs", "site", "bundle")))
        run = Runner(book(source, ("docs", "site", "bundle")))
        q = run.value.get(CASE).qualification
        run.value = decide(run.value, CASE, Decision("w", "waiver", "docs", 0, q.policy_id,
                                                     "docs deferred", "agent"))
        run.pass_("site")
        rows, result = run.rows()
        self.assertEqual(rows["docs"], ("waived", "missing", True))
        self.assertEqual(rows["site"], ("passed", "current", True))
        self.assertFalse(rows["bundle"][2])
        bundle = next(g for g in result.gates if g.gate == "bundle")
        self.assertIn("consumes:docs", bundle.reasons)


class Evidence(unittest.TestCase):
    def test_withdrawn_or_lost_evidence_removes_satisfaction(self):
        source = gate("unit") + gate("e2e", consumes=["unit"]) + profile(("unit", "e2e"))
        run = Runner(book(source, ("unit", "e2e"))).pass_("unit", capture="cap-unit")
        run.pass_("e2e", capture="cap-e2e")
        self.assertTrue(run.rows()[1].ready)
        rows, result = run.rows(evidence={"cap-unit": "withdrawn"})
        self.assertEqual(rows["unit"][1], "withdrawn")
        self.assertEqual(rows["e2e"][1], "stale")
        self.assertFalse(result.ready)
        rows, _ = run.rows(evidence={"cap-unit": "corrupt"})
        self.assertEqual(rows["unit"][1], "unavailable")
        rows, _ = run.rows(evidence={"cap-unit": "owned_original"})
        self.assertEqual(rows["unit"], ("passed", "current", True))


class Aggregates(unittest.TestCase):
    def test_aggregate_recomputes_over_every_matrix_member(self):
        source = gate("unit", matrix={"python": ["3.11", "3.14"]}) + profile(("unit",))
        members = ("unit[python=3.11]", "unit[python=3.14]")
        run = Runner(book(source, members))
        run.pass_(members[0])
        rows, result = run.rows()
        self.assertEqual(result.aggregates[0].members, members)
        self.assertFalse(result.aggregates[0].satisfied)
        run.pass_(members[1])
        self.assertTrue(run.rows()[1].aggregates[0].satisfied)
        run.reset(members[0])
        self.assertFalse(run.rows()[1].aggregates[0].satisfied)

    def test_missing_runtime_rows_are_never_omitted(self):
        source = gate("unit") + gate("lint") + profile(("unit", "lint"))
        run = Runner(book(source, ("unit",))).pass_("unit")
        rows, result = run.rows()
        self.assertEqual(result.missing_runtime, ("lint",))
        self.assertEqual(rows["lint"], ("unsatisfied", "missing", False))
        self.assertFalse(result.ready)


if __name__ == "__main__":
    unittest.main()
