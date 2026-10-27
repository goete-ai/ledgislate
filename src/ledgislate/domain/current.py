"""The rows of a case that its current state depends on (31.08).

`check` and readiness read a case's selected results, their evidence, the
decisions and predicates of each gate's current epoch, the latest candidate
and rules, and, under a weight limit, the executions its report samples.
Everything else is history. `current_rows` names those rows by their position
in each stored collection, so a store can keep their locations with the
case's current record and later rebuild a partial case of exactly them.

The partial case is an ordinary `Case`: the same constructors validate it and
the same functions assess it. Tests hold its readiness, satisfaction, clearing
captures, weight limit report and tracked fields equal to the full case's.
"""

from .cases import Case

# Collections a partial case keeps rows of; every other collection is empty in it.
COLLECTIONS = ("candidates", "tickets", "evidence", "decisions", "revocations",
               "predicates", "executions", "reports", "rules", "qualification.results",
               "qualification.withdrawn", "qualification.unavailable")


def current_rows(case: Case) -> dict[str, tuple[int, ...]]:
    """Positions, per collection, of the rows the case's current state reads."""
    q = case.qualification
    gates = {g.id: g for g in q.gates}
    selected = {g.selected for g in q.gates if g.selected is not None}
    results = [(i, r) for i, r in enumerate(q.results) if r.id in selected]
    clearing = set(selected)
    for _, result in results:
        clearing |= {s.result_id for s in result.consumed}
    reports = {r.report.validation for _, r in results if r.report is not None}

    decisions = [i for i, d in enumerate(case.decisions)
                 if d.gate in gates and d.epoch == gates[d.gate].epoch
                 and d.policy_id == q.policy_id]
    decided = {case.decisions[i].id for i in decisions}
    predicates = {}
    for i, p in enumerate(case.predicates):
        gate = gates.get(p.gate)
        if gate is not None and p.epoch == gate.epoch and p.inputs == gate.projection:
            predicates[p.gate] = i  # The newest fresh predicate is the one that counts.

    runs = set(_weighed_runs(case))
    executions = [i for i, run in enumerate(case.executions) if str(run.ticket.id) in runs]
    report_rows = [i for i, r in enumerate(case.reports) if r.id in reports]
    tickets = ({str(case.executions[i].ticket.id) for i in executions}
               | {str(case.reports[i].ticket) for i in report_rows})
    ticket_rows = [i for i, t in enumerate(case.tickets) if str(t.id) in tickets]
    candidates = {case.tickets[i].candidate for i in ticket_rows}
    candidate_rows = [i for i, c in enumerate(case.candidates)
                      if str(c.id) in candidates or i == len(case.candidates) - 1]
    return {
        "candidates": tuple(candidate_rows),
        "tickets": tuple(ticket_rows),
        "evidence": tuple(i for i, row in enumerate(case.evidence) if row.result_id in clearing),
        "decisions": tuple(decisions),
        "revocations": tuple(i for i, (decision, _) in enumerate(case.revocations)
                             if decision in decided),
        "predicates": tuple(sorted(predicates.values())),
        "executions": tuple(executions),
        "reports": tuple(report_rows),
        "rules": (len(case.rules) - 1,) if case.rules else (),
        "qualification.results": tuple(i for i, _ in results),
        "qualification.withdrawn": tuple(i for i, r in enumerate(q.withdrawn) if r in selected),
        "qualification.unavailable": tuple(i for i, r in enumerate(q.unavailable)
                                           if r in selected),
    }


def _weighed_runs(case: Case) -> set[str]:
    """Executions a weight limit report samples, and each gate's newest timed run."""
    from .weights import _gate_weight, case_weight_limit
    policy = case.qualification.policy
    if policy.max_gate_weight_ms is None:
        return set()  # No limit: the report checks no gate and lists no execution.
    runs = set()
    for revision in policy.gates:
        if revision.requirement == "required":
            weight = _gate_weight(revision, case.executions)
            runs |= {s.run_id for row in weight.environments for s in row.samples}
    checked = {entry.gate_id for entry in case_weight_limit(case).gates}
    newest = {}
    for run in case.executions:
        if run.duration_ms is not None and run.ticket.gate in checked:
            newest[run.ticket.gate] = str(run.ticket.id)
    return runs | set(newest.values())


__all__ = ["COLLECTIONS", "current_rows"]
