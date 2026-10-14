"""Results with their evidence, and explicit selection of the qualifying result.

Every outcome is recorded and kept. A passing result must carry evidence its
gate's policy admits for the ticket's candidate and epoch; missing,
unavailable or inadmissible evidence refuses the pass instead of recording a
hollow one. Failures, interruptions and not-run outcomes are recorded with
whatever evidence exists. Selection is explicit: the newest timestamp is never
consulted, and an older pass cannot be chosen over a later relevant failure;
recovering from a failure takes a new passing result.
"""

from dataclasses import dataclass, replace

from .cases import CaseBook, _with
from .contracts import _writable
from .errors import Conflict, InvalidRequest
from .identity import TypedID
from .provenance import Origin, admissible
from .tickets import record_ticket_result

USABLE = ("owned_original", "external_available")


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    """One attachment as inspected when the result was recorded."""

    capture: str
    kind: str
    availability: str

    def __post_init__(self) -> None:
        if not isinstance(self.capture, str) or not self.capture:
            raise InvalidRequest("evidence names its capture")
        if self.kind not in ("message", "file", "directory"):
            raise InvalidRequest(f"unknown evidence kind: {self.kind!r}")
        if not isinstance(self.availability, str) or not self.availability:
            raise InvalidRequest("evidence availability is required")


@dataclass(frozen=True, slots=True)
class ResultEvidence:
    result_id: str
    evidence: tuple[EvidenceRef, ...]
    origin: Origin
    report_validation: str | None = None


def record_result(book: CaseBook, case_id: TypedID, ticket_id: TypedID, *, result_id: str,
                  outcome: str, evidence: tuple[EvidenceRef, ...], origin: Origin,
                  select: bool = True, report_validation: str | None = None) -> CaseBook:
    """Record a ticket's outcome with its evidence and provenance.

    Recording the identical result again is a no-op; reusing the result ID for
    anything else conflicts.
    """
    case = book.get(case_id)
    if not isinstance(origin, Origin):
        raise InvalidRequest("a result records its provenance as an Origin")
    if not isinstance(evidence, tuple) or any(not isinstance(e, EvidenceRef) for e in evidence):
        raise InvalidRequest("evidence is an immutable tuple of EvidenceRef")
    ticket = next((t for t in case.tickets if t.id == ticket_id), None)
    if ticket is None:
        raise InvalidRequest(f"unknown ticket for this case: {ticket_id}")
    row = ResultEvidence(result_id, evidence, origin, report_validation)
    existing = next((r for r in case.qualification.results if r.id == result_id), None)
    if existing is not None:
        same = (existing.gate_id, existing.epoch, existing.outcome) == (
            ticket.gate, ticket.epoch, outcome) and row in case.evidence
        if same:
            return book
        raise Conflict(f"result {result_id} is already recorded differently")
    proof = None
    if report_validation is not None:
        validation = next((r for r in case.reports if r.id == report_validation), None)
        if validation is None or validation.ticket != ticket_id:
            raise InvalidRequest("the structured report validation belongs to another or unknown ticket")
        if validation.origin != origin:
            raise InvalidRequest("a report result must preserve its imported provenance")
        if not any(e.capture == validation.capture and e.kind == "file"
                   and e.availability == "owned_original" for e in evidence):
            raise InvalidRequest("the validated original report must be attached as owned evidence")
        if outcome == "passed":
            proof = validation.proof()
    if outcome == "passed" and ticket.report_policy is not None and proof is None:
        raise InvalidRequest("a completeness gate requires a valid structured report")
    unusable = [e for e in evidence if e.availability not in USABLE]
    if outcome == "passed":
        if unusable:
            raise InvalidRequest(f"evidence {unusable[0].capture} is {unusable[0].availability}; "
                                 "a pass needs available evidence")
        if not evidence and origin.kind in ("imported_report", "captured_execution"):
            # Optional attachments do not make original run inputs optional.
            # With attachments, admissible() checks these claims for each kind;
            # an empty tuple must not skip the same input binding requirement.
            if origin.claimed_candidate is None or origin.claimed_epoch is None:
                raise InvalidRequest("the report does not identify its candidate and epoch")
            if (origin.claimed_candidate, origin.claimed_epoch) != (ticket.candidate,
                                                                   ticket.epoch):
                raise InvalidRequest("the report belongs to a different candidate or epoch")
        policy = ticket.evidence_policy or next(
            g.evidence for g in case.qualification.policy.gates if g.instance_id == ticket.gate)
        reasons = []
        for item in evidence:
            ok, reason = admissible(policy, item.kind, origin, candidate_id=ticket.candidate,
                                    epoch=ticket.epoch)
            if ok:
                break
            reasons.append(reason)
        else:
            if policy.accept is not None or evidence:
                raise InvalidRequest("no admissible evidence for this pass: "
                                     + ("; ".join(reasons) or "no report was attached"))
    updated = record_ticket_result(book, case_id, ticket_id, result_id=result_id,
                                   outcome=outcome, origin=origin.kind, select=select, report=proof)
    case = updated.get(case_id)
    return _with(updated, replace(case, evidence=case.evidence + (row,)))


def select_result(book: CaseBook, case_id: TypedID, gate_id: str, result_id: str, *,
                  expected_revision: int) -> CaseBook:
    """Choose explicitly which recorded result represents a gate.

    The result must belong to the gate and its current epoch. A pass recorded
    before a later failure with the same contract and inputs cannot be chosen:
    that would launder the failure.
    """
    case = book.get(case_id)
    qualification = case.qualification
    _writable(qualification, expected_revision)
    gate = next((g for g in qualification.gates if g.id == gate_id), None)
    if gate is None:
        raise InvalidRequest(f"unknown gate in this case: {gate_id}")
    position = {r.id: index for index, r in enumerate(qualification.results)}
    chosen = next((r for r in qualification.results if r.id == result_id), None)
    if chosen is None or chosen.gate_id != gate_id:
        raise InvalidRequest(f"result {result_id} is not a result of gate {gate_id}")
    if chosen.epoch != gate.epoch:
        raise Conflict(f"result {result_id} belongs to epoch {chosen.epoch}, not {gate.epoch}")
    if chosen.outcome == "passed":
        from .outcomes import guard_result_choice
        guard_result_choice(case, result_id)
        later = [r for r in qualification.results
                 if r.gate_id == gate_id and r.epoch == gate.epoch and r.outcome != "passed"
                 and position[r.id] > position[result_id] and r.contract == chosen.contract
                 and (not r.projection.complete or not chosen.projection.complete
                      or r.projection.entries == chosen.projection.entries)]
        if later:
            raise Conflict(f"a later {later[0].outcome} result {later[0].id} on the same inputs "
                           "prevents selecting this pass; record a new passing result")
    if gate.selected == result_id:
        return book
    new = replace(qualification, revision=qualification.revision + 1,
                  gates=tuple(replace(g, selected=result_id,
                                      selection_revision=g.selection_revision + 1)
                              if g.id == gate_id else g
                              for g in qualification.gates))
    from .outcomes import ResultChoice
    choice = ResultChoice(gate_id, result_id, gate.epoch, new.revision)
    return _with(book, replace(case, qualification=new,
                               result_choices=case.result_choices + (choice,)))
