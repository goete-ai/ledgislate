"""Waivers and not-applicable decisions: satisfaction that is not a pass.

A gate is satisfied by a ready passing result, by an unexpired, unrevoked
waiver, or by a not-applicable decision, and each is reported as itself. A
decision is permitted only where the gate's frozen policy lists it, names the
gate's current epoch and the policy revision it was made under, and stops
counting when either changes - so a manual reset clears every decision for the
reset gate. A deterministic applicability predicate is a separately evaluated
policy fact bound to the gate's current inputs and epoch; a fresh evaluation
that still finds the gate inapplicable reports not applicable again, while an
old evaluation never carries clearance across a reset or an input change.
"""

from dataclasses import dataclass, replace

from .cases import CaseBook, _with
from .contracts import Projection, evaluate
from .errors import Conflict, InvalidRequest
from .identity import TypedID

KINDS = ("waiver", "not_applicable")


@dataclass(frozen=True, slots=True)
class Decision:
    id: str
    kind: str
    gate: str
    epoch: int
    policy_id: str
    reason: str
    actor: str
    expires: int | None = None  # Seconds since the epoch; None never expires.

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise InvalidRequest(f"a decision is a waiver or not_applicable, not {self.kind!r}")
        for name in ("id", "gate", "policy_id", "reason", "actor"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise InvalidRequest(f"a decision needs a nonblank {name}")
        if type(self.epoch) is not int or self.epoch < 0:
            raise InvalidRequest("a decision names a nonnegative epoch")
        if self.expires is not None and type(self.expires) is not int:
            raise InvalidRequest("expiry is an integer time")


@dataclass(frozen=True, slots=True)
class PredicateFact:
    """One evaluation of a deterministic applicability predicate."""

    gate: str
    predicate: str
    epoch: int
    inputs: Projection
    applies: bool

    def __post_init__(self) -> None:
        for name in ("gate", "predicate"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name):
                raise InvalidRequest(f"a predicate fact needs a {name}")
        if type(self.epoch) is not int or self.epoch < 0 or type(self.applies) is not bool:
            raise InvalidRequest("a predicate fact has an epoch and a boolean result")
        if not isinstance(self.inputs, Projection):
            raise InvalidRequest("a predicate fact records the inputs it evaluated")


def _permitted(case, gate_id: str, kind: str) -> None:
    revision = next((g for g in case.qualification.policy.gates if g.instance_id == gate_id), None)
    if revision is None:
        raise InvalidRequest(f"unknown gate in this case: {gate_id}")
    if kind not in revision.satisfaction:
        raise Conflict(f"policy does not permit a {kind} for {gate_id}")


def decide(book: CaseBook, case_id: TypedID, decision: Decision) -> CaseBook:
    """Record an explicit waiver or not-applicable decision for the current epoch."""
    case = book.get(case_id)
    if not isinstance(decision, Decision):
        raise InvalidRequest("record a Decision value")
    if case.state != "open":
        raise Conflict(f"case {case_id} is {case.state}")
    _permitted(case, decision.gate, decision.kind)
    gate = next(g for g in case.qualification.gates if g.id == decision.gate)
    if decision.epoch != gate.epoch or decision.policy_id != case.qualification.policy_id:
        raise Conflict("a decision is made for the gate's current epoch and policy revision")
    if any(d.id == decision.id for d in case.decisions):
        raise Conflict(f"decision {decision.id} already exists")
    return _with(book, replace(case, decisions=case.decisions + (decision,)))


def revoke(book: CaseBook, case_id: TypedID, decision_id: str, reason: str) -> CaseBook:
    case = book.get(case_id)
    if not any(d.id == decision_id for d in case.decisions):
        raise InvalidRequest(f"unknown decision: {decision_id}")
    if any(r[0] == decision_id for r in case.revocations):
        raise Conflict(f"decision {decision_id} is already revoked")
    if not isinstance(reason, str) or not reason.strip():
        raise InvalidRequest("revocation needs a reason")
    return _with(book, replace(case, revocations=case.revocations + ((decision_id, reason),)))


def record_predicate(book: CaseBook, case_id: TypedID, fact: PredicateFact) -> CaseBook:
    """Record a fresh predicate evaluation; only not_applicable gates accept one."""
    case = book.get(case_id)
    if not isinstance(fact, PredicateFact):
        raise InvalidRequest("record a PredicateFact value")
    _permitted(case, fact.gate, "not_applicable")
    return _with(book, replace(case, predicates=case.predicates + (fact,)))


@dataclass(frozen=True, slots=True)
class Satisfaction:
    gate: str
    state: str          # passed, waived, not_applicable or unsatisfied
    by: str | None      # result, decision or predicate that satisfies it
    required: bool


def satisfaction(book: CaseBook, case_id: TypedID, *, now: int) -> tuple[Satisfaction, ...]:
    """How each gate of a case is satisfied right now, each kind reported as itself."""
    case = book.get(case_id)
    if type(now) is not int:
        raise InvalidRequest("now is an integer time")
    return satisfied(case, case.qualification, evaluate(case.qualification), now=now)


def satisfied(case, qualification, decisions, *, now: int) -> tuple[Satisfaction, ...]:
    """`satisfaction` from an evaluation the caller already made (30.06).

    `qualification` is the case's, possibly with current evidence availability
    applied, and `decisions` its evaluation; readiness passes its own instead
    of evaluating again or rebuilding the case book.
    """
    if type(now) is not int:
        raise InvalidRequest("now is an integer time")
    revoked = {decision_id for decision_id, _ in case.revocations}
    gates = {g.id: g for g in qualification.gates}
    # Decisions and predicates by gate, in recorded order, found once.
    by_gate: dict[str, list] = {}
    for d in case.decisions:
        by_gate.setdefault(d.gate, []).append(d)
    predicated: dict[str, list] = {}
    for p in case.predicates:
        predicated.setdefault(p.gate, []).append(p)
    rows = []
    for item in decisions.gates:
        gate = gates.get(item.gate_id)
        required = gate.required if gate is not None else True
        if item.ready:
            rows.append(Satisfaction(item.gate_id, "passed", gate.selected, required))
            continue
        epoch = gate.epoch if gate is not None else None
        projection = gate.projection if gate is not None else None
        valid = [d for d in by_gate.get(item.gate_id, ()) if d.id not in revoked
                 and d.epoch == epoch and d.policy_id == qualification.policy_id
                 and (d.expires is None or now < d.expires)]
        fresh = [p for p in predicated.get(item.gate_id, ()) if p.epoch == epoch
                 and p.inputs == projection and projection.complete]
        latest = fresh[-1] if fresh else None
        waiver = next((d for d in valid if d.kind == "waiver"), None)
        inapplicable = next((d for d in valid if d.kind == "not_applicable"), None)
        if latest is not None and not latest.applies:
            rows.append(Satisfaction(item.gate_id, "not_applicable",
                                     f"predicate:{latest.predicate}", required))
        elif inapplicable is not None and (latest is None or not latest.applies):
            rows.append(Satisfaction(item.gate_id, "not_applicable", inapplicable.id, required))
        elif waiver is not None:
            rows.append(Satisfaction(item.gate_id, "waived", waiver.id, required))
        else:
            rows.append(Satisfaction(item.gate_id, "unsatisfied", None, required))
    return tuple(rows)


def ready(book: CaseBook, case_id: TypedID, *, now: int) -> bool:
    """Every required gate is satisfied by a pass, waiver or not-applicable decision."""
    rows = satisfaction(book, case_id, now=now)
    qualification = book.get(case_id).qualification
    if not rows:
        return qualification.allow_empty
    return all(row.state != "unsatisfied" for row in rows if row.required)
