"""Explicit transitions that freeze and later refresh a qualification's policy.

Both transitions are pure proposals over admitted values. They never rewrite a
recorded result, a reset receipt or a prepared action's captured qualification.
Durable publication and request deduplication remain storage service boundaries.
"""

from dataclasses import replace

from .contracts import Gate, Projection, Qualification, _relationships, evaluate
from .errors import Conflict, InvalidRequest
from .policy import (PolicyRefresh, PolicySnapshot, ScopeDecision, compare_policies)


def _gates(snapshot: PolicySnapshot, rows: tuple[Gate, ...]) -> tuple[Gate, ...]:
    contracts = dict(snapshot.contracts)
    requirements = {item.instance_id: item.requirement == "required" for item in snapshot.gates}
    relationships = _relationships(snapshot.graph)
    return tuple(replace(gate, contract=contracts[gate.id], required=requirements[gate.id],
                         **relationships[gate.id]) for gate in rows)


def freeze_policy(qualification: Qualification, snapshot: PolicySnapshot) -> Qualification:
    """Bind a new qualification to the exact revision in force at its creation.

    Results recorded before any revision was captured cannot be assigned one
    afterwards, so only a qualification without results may be frozen.
    """
    if not isinstance(qualification, Qualification) or not isinstance(snapshot, PolicySnapshot):
        raise InvalidRequest("freezing requires a qualification and a policy snapshot")
    snapshot.__post_init__()
    from .weights import policy_weight_limit
    policy_weight_limit(snapshot).require_supported()
    if qualification.policy is not None:
        raise Conflict("qualification already has a frozen policy; use explicit refresh")
    if qualification.results or qualification.closed:
        raise Conflict("policy is frozen at creation, before results or closure")
    if qualification.population not in (None, snapshot.population):
        raise Conflict("qualification is bound to a different profile population")
    if qualification.graph not in (None, snapshot.graph):
        raise Conflict("qualification is bound to a different dependency graph")
    known = dict(snapshot.contracts)
    outside = [gate.id for gate in qualification.gates if gate.id not in known]
    if outside:
        raise InvalidRequest(f"runtime gate is outside the frozen policy: {', '.join(outside)}")
    proposal = replace(qualification, policy_id=snapshot.id,
                       gates=_gates(snapshot, qualification.gates),
                       population=snapshot.population, graph=snapshot.graph,
                       allow_empty=snapshot.population.allow_empty, policy=snapshot)
    evaluate(proposal)
    return proposal


def refresh_policy(qualification: Qualification, snapshot: PolicySnapshot, *, reason: str,
                   expected_revision: int, expected_policy_id: str,
                   scope_decision: ScopeDecision | None = None,
                   executions: tuple = ()) -> Qualification:
    """Propose the successor of an open qualification under a new revision.

    Every recorded result is retained verbatim. A gate whose contract changed
    keeps its selection, which the shared evaluator then reports as stale; no
    history search or relabeling makes an old report satisfy the new contract.
    Narrowed obligations need a decision naming exactly those narrowings.
    """
    if not isinstance(qualification, Qualification) or not isinstance(snapshot, PolicySnapshot):
        raise InvalidRequest("refresh requires a qualification and a policy snapshot")
    if qualification.policy is None:
        raise InvalidRequest("refresh requires a qualification with a frozen policy")
    if qualification.closed:
        raise Conflict("closed qualifications keep their policy; open an explicit successor")
    if type(expected_revision) is not int or expected_revision != qualification.revision:
        raise Conflict("qualification revision changed")
    if expected_policy_id != qualification.policy.id:
        raise Conflict("qualification policy revision changed")
    from .weights import policy_weight_limit
    limit = policy_weight_limit(snapshot, executions=executions)
    if any(run.ticket.qualification != qualification.id for run in executions):
        raise InvalidRequest("weight measurements belong to another qualification")
    limit.require_supported()  # Also check an otherwise identical refresh.
    change = replace(compare_policies(qualification.policy, snapshot),
                     weight_limit=limit if snapshot.max_gate_weight_ms is not None else None)
    if scope_decision is not None and not isinstance(scope_decision, ScopeDecision):
        raise InvalidRequest("scope decision must be a ScopeDecision")
    decided = scope_decision.narrowings if scope_decision else ()
    if decided != change.narrowings:
        missing = sorted(set(change.narrowings) - set(decided))
        extra = sorted(set(decided) - set(change.narrowings))
        detail = "; ".join(f"{label}: " + ", ".join(f"{n.kind} {n.subject}" for n in rows)
                           for label, rows in (("undecided", missing), ("not narrowed", extra))
                           if rows)
        raise Conflict(f"scope decision must name exactly the narrowed obligations ({detail})")
    if change.kind == "identical":
        return qualification
    revision = qualification.revision + 1
    kept = {item.instance_id for item in snapshot.gates}
    restored = {name: epoch for event in qualification.policy_events
                for name, epoch in event.retired}
    rows = {gate.id: gate for gate in qualification.gates}
    survivors = tuple(gate for gate in qualification.gates if gate.id in kept)
    # A restored gate resumes beyond its retired epoch with unproven inputs, so
    # no ticket issued before its removal can satisfy the restored obligation.
    revived = tuple(Gate(name, restored[name] + 1, Projection(complete=False))
                    for name, _ in change.added if name in restored and name not in rows)
    gates = _gates(snapshot, survivors + revived)
    old_edges = _relationships(qualification.policy.graph)
    new_edges = _relationships(snapshot.graph)
    recertified = {item.gate_id for item in change.changed if item.recertify}
    retained, recertify = [], []
    for gate in survivors:
        if gate.selected is None:
            continue
        stale = (gate.id in recertified
                 or set(old_edges[gate.id]["consumes"]) != set(new_edges[gate.id]["consumes"]))
        (recertify if stale else retained).append((gate.id, gate.selected))
    event = PolicyRefresh(
        revision, reason, qualification.policy, change,
        tuple((gate.id, gate.epoch) for gate in qualification.gates if gate.id not in kept),
        tuple(retained), tuple(recertify), scope_decision)
    # Build a successor value: dataclasses.replace would carry the old capture.
    proposal = Qualification(
        qualification.id, qualification.candidate, snapshot.id, gates, qualification.results,
        revision, qualification.unavailable, qualification.withdrawn, False,
        snapshot.population.allow_empty, qualification.reset_events, snapshot.population,
        snapshot.graph, snapshot, qualification.policy_events + (event,))
    evaluate(proposal)
    return proposal
