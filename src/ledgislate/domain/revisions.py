"""Pure optimistic-concurrency tokens over a case's admitted persistent facts.

A gate token covers its own history as well as its current selection: an epoch
alone cannot distinguish competing results recorded between resets. Unrelated
gate history, case revisions, tickets and attempt events do not change it.
Candidate and policy epochs fence a return to an earlier content identity.
These values are derived from authoritative case records, not a second mutable
revision store, and require no I/O or storage-format migration.
"""

from __future__ import annotations

from .cases import Case
from .codec import encode
from .errors import InvalidRequest
from .identity import digest_value


def _case(case: Case) -> None:
    if not isinstance(case, Case):
        raise InvalidRequest("revision tokens require an admitted case")


def candidate_epoch(case: Case) -> int:
    """The number of distinct captured candidates admitted to this case."""
    _case(case)
    return len(case.candidates)


def policy_epoch(case: Case) -> int:
    """The number of published policy transitions, including a later revert."""
    _case(case)
    return len(case.qualification.policy_events)


def population_revision(case: Case) -> str:
    """Bind all frozen obligations and the exact materialized gate population.

    Disabled and missing-runtime instances are part of the frozen population.
    Runtime membership is included separately, so an all-runtime selection
    cannot silently omit a newly materialized obligation under the same policy.
    The policy epoch prevents population A -> B -> A from reusing a token.
    """
    _case(case)
    qualification = case.qualification
    return str(digest_value({
        "schema": "ledgislate.population-revision.v1",
        "population": encode(qualification.population),
        "runtime": sorted(gate.id for gate in qualification.gates),
        "policy_epoch": policy_epoch(case),
    }))


def gate_revisions(case: Case) -> dict[str, str]:
    """Return each runtime gate's opaque revision without cross-gate coupling.

    Group histories once. Each fact is encoded only for its own gate, keeping
    the work linear in the combined gate and history payload rather than
    rescanning all history for each gate. Preserve order within a gate's result,
    decision and predicate histories; global interleaving is irrelevant.
    """
    _case(case)
    qualification = case.qualification
    grouped = {
        gate.id: {
            "schema": "ledgislate.gate-revision.v1",
            "gate": encode(gate),
            "results": [],
            "evidence": [],
            "decisions": [],
            "revocations": [],
            "predicates": [],
            "unavailable": [],
            "withdrawn": [],
        }
        for gate in qualification.gates
    }
    result_gates = {}
    for result in qualification.results:
        result_gates[result.id] = result.gate_id
        if result.gate_id in grouped:
            grouped[result.gate_id]["results"].append(encode(result))
    for row in case.evidence:
        gate = result_gates.get(row.result_id)
        if gate in grouped:
            grouped[gate]["evidence"].append(encode(row))
    decision_gates = {}
    for decision in case.decisions:
        decision_gates[decision.id] = decision.gate
        if decision.gate in grouped:
            grouped[decision.gate]["decisions"].append(encode(decision))
    for decision_id, reason in case.revocations:
        gate = decision_gates.get(decision_id)
        if gate in grouped:
            grouped[gate]["revocations"].append([decision_id, reason])
    for predicate in case.predicates:
        if predicate.gate in grouped:
            grouped[predicate.gate]["predicates"].append(encode(predicate))
    for field in ("unavailable", "withdrawn"):
        for result_id in sorted(getattr(qualification, field)):
            gate = result_gates.get(result_id)
            if gate in grouped:
                grouped[gate][field].append(result_id)
    return {gate: str(digest_value(value)) for gate, value in grouped.items()}


def consumed_closure(case: Case, gates) -> tuple[str, ...]:
    """Exact target IDs and their transitive consumed-result prerequisites.

    A definition selector is not an instance ID and is never expanded here.
    Repeated input IDs are harmless because multiple operations may touch one
    gate. A missing target or consumed runtime prerequisite cannot be bound.
    Pure readiness and ordering edges do not become result input bindings.
    """
    _case(case)
    if isinstance(gates, (str, bytes)):
        raise InvalidRequest("consumed closure takes a collection of exact gate IDs")
    try:
        targets = tuple(gates)
    except TypeError:
        raise InvalidRequest("consumed closure takes a collection of exact gate IDs") from None
    if any(not isinstance(gate, str) or not gate for gate in targets):
        raise InvalidRequest("consumed closure takes exact gate IDs")
    rows = {gate.id: gate for gate in case.qualification.gates}
    pending = list(targets)
    found = set()
    while pending:
        name = pending.pop()
        if name in found:
            continue
        row = rows.get(name)
        if row is None:
            raise InvalidRequest(f"unknown gate in this case: {name}")
        found.add(name)
        pending.extend(row.consumes)
    return tuple(sorted(found))
