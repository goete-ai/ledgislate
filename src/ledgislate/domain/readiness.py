"""One readiness assessment over results, decisions, evidence and the graph.

Each gate's own satisfaction comes from a current passing selected result, or
from a waiver or not-applicable decision. Evidence is re-checked: a selected
result whose evidence is now withdrawn or unavailable no longer satisfies its
gate. Readiness then propagates through the frozen graph: `requires` needs the
prerequisite satisfied in any way; `consumes` needs an actual current result,
because a decision certifies nothing a dependent could consume. Staleness from
replaced or reset consumed results flows transitively through the shared
evaluator. Aggregates are recomputed from every member instance of a
definition. Gates with no runtime row stay in the output as missing.
"""

from dataclasses import dataclass, replace

from .cases import CaseBook
from .contracts import evaluate
from .errors import InvalidRequest
from .graphs import Edge
from .identity import TypedID
from .results import USABLE
from .satisfaction import satisfied


@dataclass(frozen=True, slots=True)
class GateAssessment:
    gate: str
    required: bool
    outcome: str | None
    applicability: str
    satisfied_by: str        # passed, waived, not_applicable or unsatisfied
    ready: bool
    reasons: tuple[str, ...]
    readiness_blockers: tuple[Edge, ...]
    validity_blockers: tuple[Edge, ...]


@dataclass(frozen=True, slots=True)
class Aggregate:
    definition: str
    members: tuple[str, ...]
    satisfied: bool


@dataclass(frozen=True, slots=True)
class Assessment:
    gates: tuple[GateAssessment, ...]
    aggregates: tuple[Aggregate, ...]
    ready: bool
    missing_runtime: tuple[str, ...]


def _with_evidence(case, statuses: dict[str, str]):
    """Mark selected results whose evidence is no longer usable."""
    qualification = case.qualification
    unavailable, withdrawn = set(qualification.unavailable), set(qualification.withdrawn)
    for row in case.evidence:
        current = [statuses.get(item.capture, item.availability) for item in row.evidence]
        if "withdrawn" in current:
            withdrawn.add(row.result_id)
        elif any(state not in USABLE for state in current):
            unavailable.add(row.result_id)
    known = {r.id for r in qualification.results}
    unavailable = tuple(sorted((unavailable - withdrawn) & known))
    withdrawn = tuple(sorted(withdrawn & known))
    if (unavailable, withdrawn) == (qualification.unavailable, qualification.withdrawn):
        return qualification  # Nothing changed: no new value to validate (30.06).
    return replace(qualification, unavailable=unavailable, withdrawn=withdrawn)


def clearing_captures(case) -> tuple[str, ...]:
    """Captures whose availability can change readiness (18.02).

    Only results a gate currently selects, and the results those consume, can
    clear a gate; evidence of superseded results is history. Checking just
    these keeps a readiness lookup from growing with the case's history. Tests
    hold `assess` equal to an assessment over every capture.
    """
    selected = {g.selected for g in case.qualification.gates if g.selected is not None}
    results = {r.id: r for r in case.qualification.results}
    relevant = set(selected)
    for result_id in selected:
        result = results.get(result_id)
        if result is not None:
            relevant |= {s.result_id for s in result.consumed}
    return tuple(sorted({item.capture for row in case.evidence if row.result_id in relevant
                         for item in row.evidence}))


def assess(book: CaseBook, case_id: TypedID, *, now: int,
           evidence: dict[str, str] | None = None) -> Assessment:
    """Assess a case; `evidence` maps capture IDs to their current availability."""
    case = book.get(case_id)
    if evidence is not None and not isinstance(evidence, dict):
        raise InvalidRequest("evidence statuses map capture IDs to availability")
    qualification = _with_evidence(case, evidence or {})
    # One evaluation, which satisfaction reuses (30.06): no second evaluation
    # and no rebuilt case book.
    evaluation = evaluate(qualification)
    kinds = {row.gate: row for row in satisfied(case, qualification, evaluation, now=now)}
    rows = {item.gate_id: item for item in evaluation.gates}
    graph_edges = qualification.graph.edges if qualification.graph is not None else tuple(
        Edge(g.id, parent, kind) for g in qualification.gates
        for kind in ("requires", "consumes") for parent in getattr(g, kind))
    # Each gate's incoming requires/consumes edges, in graph order, found once.
    incoming: dict[str, list[Edge]] = {}
    for edge in graph_edges:
        if edge.kind in ("requires", "consumes"):
            incoming.setdefault(edge.dependent, []).append(edge)
    order = evaluation.analysis.readiness_order if evaluation.analysis else tuple(rows)
    ready: dict[str, bool] = {}
    by_result: dict[str, bool] = {}
    assessed = {}
    for name in order:
        item = rows[name]
        own_result = (item.applicability == "current" and item.outcome == "passed"
                      and not item.validity_blockers)
        kind = kinds[name].state if name in kinds else "unsatisfied"
        satisfied_by = "passed" if own_result else (kind if kind != "passed" else "unsatisfied")
        reasons = [reason for reason in item.reasons
                   if not reason.startswith(("requires:", "consumes:"))]
        blockers = []
        for edge in incoming.get(name, ()):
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
        members: dict[str, list[str]] = {}
        for instance in qualification.population.instances:
            if instance.requirement != "disabled":
                members.setdefault(instance.definition_id, []).append(instance.id)
        aggregates = [Aggregate(definition, tuple(ids), all(ready[i] for i in ids))
                      for definition, ids in sorted(members.items())]
    overall = (bool(gates) or qualification.allow_empty) and all(
        row.ready for row in gates if row.required)
    return Assessment(gates, tuple(aggregates), overall, evaluation.missing_runtime)
