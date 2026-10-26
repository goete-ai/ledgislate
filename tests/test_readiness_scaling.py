"""Readiness from one evaluation and indexed edges (30.06)."""

from dataclasses import replace
from pathlib import Path
import random
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain import contracts, readiness, satisfaction as satisfaction_module
from ledgislate.domain.contracts import evaluate
from ledgislate.domain.graphs import Edge
from ledgislate.domain.readiness import Aggregate, Assessment, GateAssessment, assess
from ledgislate.domain.satisfaction import Decision, decide, satisfaction
from test_policy_revisions import gate, profile
from test_qualification_readiness import CASE, NOW, Runner, book
from ledgislate.domain.results import USABLE
from spec.reference_model import evaluate as reference_model


def reference(book, case_id, *, now, evidence=None):
    """`assess` before 30.06: satisfaction re-evaluates a rebuilt book; edges scanned per gate."""
    case = book.get(case_id)
    qualification = readiness._with_evidence(case, evidence or {})
    evaluation = evaluate(qualification)
    adjusted = book.__class__(tuple(replace(c, qualification=qualification) if c.id == case_id
                                    else c for c in book.cases), book.selected)
    kinds = {row.gate: row for row in satisfaction(adjusted, case_id, now=now)}
    rows = {item.gate_id: item for item in evaluation.gates}
    graph_edges = qualification.graph.edges if qualification.graph is not None else tuple(
        Edge(g.id, parent, kind) for g in qualification.gates
        for kind in ("requires", "consumes") for parent in getattr(g, kind))
    order = evaluation.analysis.readiness_order if evaluation.analysis else tuple(rows)
    ready, by_result, assessed = {}, {}, {}
    for name in order:
        item = rows[name]
        own_result = (item.applicability == "current" and item.outcome == "passed"
                      and not item.validity_blockers)
        kind = kinds[name].state if name in kinds else "unsatisfied"
        satisfied_by = "passed" if own_result else (kind if kind != "passed" else "unsatisfied")
        reasons = [r for r in item.reasons if not r.startswith(("requires:", "consumes:"))]
        blockers = []
        for edge in graph_edges:
            if edge.dependent != name or edge.kind not in ("requires", "consumes"):
                continue
            upstream_ok = by_result[edge.prerequisite] if edge.kind == "consumes" \
                else ready[edge.prerequisite]
            if not upstream_ok:
                blockers.append(edge)
                reasons.append(f"{edge.kind}:{edge.prerequisite}")
        by_result[name] = own_result and not blockers
        ready[name] = satisfied_by != "unsatisfied" and not blockers
        if satisfied_by in ("waived", "not_applicable"):
            reasons.append(f"satisfied_by:{satisfied_by}")
        assessed[name] = GateAssessment(
            name, kinds[name].required if name in kinds else True, item.outcome,
            item.applicability, satisfied_by, ready[name], tuple(reasons), tuple(blockers),
            item.validity_blockers)
    gates = tuple(assessed[item.gate_id] for item in evaluation.gates)
    aggregates = []
    if qualification.population is not None:
        members = {}
        for instance in qualification.population.instances:
            if instance.requirement != "disabled":
                members.setdefault(instance.definition_id, []).append(instance.id)
        aggregates = [Aggregate(d, tuple(ids), all(ready[i] for i in ids))
                      for d, ids in sorted(members.items())]
    overall = (bool(gates) or qualification.allow_empty) and all(
        row.ready for row in gates if row.required)
    return Assessment(gates, tuple(aggregates), overall, evaluation.missing_runtime)


def population(rng, count, *, chain=False):
    """A catalogue of `count` gates with requires/consumes edges, some waivable."""
    names = [f"g{i:04d}" for i in range(count)]
    source = b""
    for index, name in enumerate(names):
        fields = {}
        if chain and index:
            fields["requires"] = [names[index - 1]]
        elif index and rng.random() < 0.5:
            earlier = rng.sample(names[:index], min(index, rng.randint(1, 3)))
            split = rng.randint(0, len(earlier))
            if earlier[:split]:
                fields["requires"] = earlier[:split]
            if earlier[split:]:
                fields["consumes"] = earlier[split:]
        if rng.random() < 0.3:
            fields["satisfaction"] = rng.sample(["waiver", "not_applicable"], rng.randint(1, 2))
        if rng.random() < 0.2:
            fields["required"] = False
        source += gate(name, **fields)
    return names, source + profile(tuple(names))


def scenario(seed, count, *, chain=False, decisions=True):
    rng = random.Random(seed)
    names, source = population(rng, count, chain=chain)
    run = Runner(book(source, names))
    q = run.value.get(CASE).qualification
    allowed = {g.instance_id: g.satisfaction for g in q.policy.gates}
    consumes = {g.id: g.consumes for g in q.gates}
    selected, captures = set(), {}
    for name in names:
        roll = rng.random()
        # A ticket binds its consumed prerequisites' selected results.
        if roll < 0.5 and all(parent in selected for parent in consumes[name]):
            selected.add(name)
            capture = f"cap-{name}"
            run.pass_(name, outcome="passed" if rng.random() < 0.85 else "failed",
                      capture=capture)
            captures[capture] = rng.choice(["owned_original"] * 6 + ["withdrawn", "missing"])
        elif roll < 0.7 and decisions and allowed.get(name):
            kind = rng.choice(sorted(allowed[name]))
            expires = rng.choice([None, NOW - 1, NOW + 50])
            run.value = decide(run.value, CASE, Decision(
                f"d-{name}", kind, name, 0, q.policy_id, "decided for this test", "agent",
                expires))
    if names[0] in selected and rng.random() < 0.3:
        run.pass_(names[0])  # Replaces a consumed result: dependents go stale.
    return run.value, captures


class Equality(unittest.TestCase):
    def test_assessments_equal_the_previous_algorithm(self):
        for seed in range(40):
            value, captures = scenario(seed, random.Random(seed).randint(1, 40),
                                       chain=seed % 5 == 0)
            for evidence in (None, captures):
                with self.subTest(seed=seed, evidence=evidence is not None):
                    self.assertEqual(assess(value, CASE, now=NOW, evidence=evidence),
                                     reference(value, CASE, now=NOW, evidence=evidence))


def as_reference_case(value, statuses):
    """The case in the independent reference model's form: unchanged inputs, its results."""
    q = value.get(CASE).qualification
    results = {r.id: r for r in q.results}
    usable = {}
    for row in value.get(CASE).evidence:
        usable[row.result_id] = all(statuses.get(item.capture, item.availability) in USABLE
                                    for item in row.evidence)
    gates = {}
    for g in q.gates:
        result = results.get(g.selected)
        bound = {s.gate_id: s for s in result.consumed} if result is not None else {}
        gates[g.id] = {
            "epoch": g.epoch, "mode": "candidate", "required": g.required,
            "requires": list(g.requires),
            "consumes": [{"gate": parent, "result_id": bound[parent].result_id
                          if parent in bound else None,
                          "epoch": bound[parent].epoch if parent in bound else None}
                         for parent in g.consumes],
            "selected": None if result is None else {
                "id": result.id, "epoch": result.epoch, "outcome": result.outcome,
                "evidence_available": usable.get(result.id, True)}}
    return {"before": {}, "after": {}, "policy": {"sets": {}}, "gates": gates}


class ReferenceModel(unittest.TestCase):
    """Per-gate readiness equals the independent reference model (spec/reference_model.py).

    The model has no waivers or not-applicable decisions, so these populations
    have none; they have requires and consumes edges and chains, failures,
    replaced consumed results and unusable evidence.
    """

    def test_readiness_equals_the_reference_model_on_random_graphs(self):
        compared = 0
        for seed in range(60):
            value, captures = scenario(1000 + seed, random.Random(seed).randint(1, 40),
                                       chain=seed % 4 == 0, decisions=False)
            for statuses in ({}, captures):
                with self.subTest(seed=seed, evidence=bool(statuses)):
                    ours = assess(value, CASE, now=NOW, evidence=statuses or None)
                    model = reference_model(as_reference_case(value, statuses))
                    self.assertEqual({g.gate: g.ready for g in ours.gates},
                                     {name: row["ready"] for name, row in model.items()})
                    compared += len(model)
        self.assertGreater(compared, 1000)


class Counted(tuple):
    walks = 0

    def __iter__(self):
        type(self).walks += 1
        return super().__iter__()


class WorkCounts(unittest.TestCase):
    def counts(self, count, chain):
        # Every gate missing, like the audit's fixture: building results for
        # thousands of gates would dominate the test, not readiness.
        names, source = population(random.Random(count), count, chain=chain)
        value = book(source, names)
        graph = value.get(CASE).qualification.graph
        object.__setattr__(graph, "edges", Counted(graph.edges))
        evaluations, validations = [0], [0]
        real_evaluate, real_check = contracts.evaluate, contracts.Qualification.__post_init__

        def counted_evaluate(qualification):
            evaluations[0] += 1
            return real_evaluate(qualification)

        def counted_check(self):
            validations[0] += 1
            return real_check(self)

        Counted.walks = 0
        with mock.patch.object(readiness, "evaluate", counted_evaluate), \
                mock.patch.object(satisfaction_module, "evaluate", counted_evaluate), \
                mock.patch.object(contracts.Qualification, "__post_init__", counted_check):
            assess(value, CASE, now=NOW)
        return evaluations[0], validations[0], Counted.walks

    def test_one_evaluation_and_a_fixed_number_of_edge_passes(self):
        for chain in (False, True):
            rows = [self.counts(count, chain) for count in (200, 800, 3200)]
            with self.subTest(chain=chain):
                self.assertEqual({r[0] for r in rows}, {1})  # Two before 30.06.
                self.assertEqual(len({r[1] for r in rows}), 1)  # Validations do not grow.
                self.assertEqual(len({r[2] for r in rows}), 1)  # Edge passes do not grow.
                self.assertLessEqual(rows[0][1], 1)


if __name__ == "__main__":
    unittest.main()
