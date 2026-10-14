"""Run tickets: what an attempt was started against, issued before any result.

A ticket captures the qualification, the candidate, the gate instance, its
current epoch, the gate's contract and input projection, the exact prerequisite
results its consumed edges point at, and environment facts. Issuing one never
clears or changes a gate. A result recorded for a ticket carries the ticket's
epoch and inputs, so a ticket issued before a manual reset cannot clear the
reset gate however identical the source bytes are. Start and interruption are
attempt events, recorded independently of any result.
"""

from dataclasses import dataclass, replace

from .cases import Case, CaseBook, _with
from .catalogue import EvidencePolicy
from .contracts import Projection, Result, Selection, record
from .errors import Conflict, InvalidRequest
from .environments import PREFIX, dimension, names, sensitive
from .identity import TypedID
from .report_contract import ReportPlan, ReportPolicy, ReportProof

Facts = tuple[tuple[str, str], ...]
EVENTS = ("started", "interrupted", "cancelled")


@dataclass(frozen=True, slots=True)
class Ticket:
    id: TypedID
    qualification: str
    candidate: str
    gate: str
    epoch: int
    contract: str
    projection: Projection
    consumed: tuple[Selection, ...]
    environment: Facts
    request: str
    environment_dimensions: tuple[str, ...] = ()
    report_plan: ReportPlan | None = None
    report_policy: ReportPolicy | None = None
    evidence_policy: EvidencePolicy | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, TypedID) or self.id.kind != "ticket":
            raise InvalidRequest("a ticket is identified by a ticket ID")
        for name in ("qualification", "candidate", "gate", "contract", "request"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name):
                raise InvalidRequest(f"ticket {name} must be nonblank")
        if type(self.epoch) is not int or self.epoch < 0:
            raise InvalidRequest("ticket epoch must be a nonnegative integer")
        if not isinstance(self.projection, Projection):
            raise InvalidRequest("a ticket captures the gate's input projection")
        if not isinstance(self.consumed, tuple) or any(
                not isinstance(item, Selection) for item in self.consumed):
            raise InvalidRequest("consumed prerequisites are Selection values")
        if not isinstance(self.environment, tuple) or any(
                not isinstance(pair, tuple) or len(pair) != 2
                or not all(isinstance(part, str) and part for part in pair)
                for pair in self.environment):
            raise InvalidRequest("environment facts are nonblank string pairs")
        if self.report_plan is not None and not isinstance(self.report_plan, ReportPlan):
            raise InvalidRequest("a ticket report plan must be a ReportPlan")
        if self.report_policy is not None and not isinstance(self.report_policy, ReportPolicy):
            raise InvalidRequest("a ticket report policy must be a ReportPolicy")
        if self.evidence_policy is not None:
            if not isinstance(self.evidence_policy, EvidencePolicy):
                raise InvalidRequest("ticket evidence policy must be an EvidencePolicy")
            self.evidence_policy.__post_init__()
            if self.evidence_policy.report != self.report_policy:
                raise InvalidRequest("ticket report and evidence policies disagree")
        dimensions = names(self.environment_dimensions, "ticket environment dimensions")
        for name in dimensions:
            dimension(name)
        object.__setattr__(self, "environment_dimensions", dimensions)


def issue_ticket(book: CaseBook, case_id: TypedID, gate_id: str, *, ticket_id: TypedID,
                 request: str, environment: Facts = (), report_plan: ReportPlan | None = None
                 ) -> tuple[CaseBook, Ticket]:
    """Issue a ticket for one gate of an open case; an exact retry is a no-op.

    `request` is the digest of the caller's canonical request. Reusing a ticket
    ID with a different request conflicts.
    """
    case = book.get(case_id)
    existing = next((t for t in case.tickets if t.id == ticket_id), None)
    if existing is not None:
        if existing.request != request or existing.gate != gate_id or existing.report_plan != report_plan:
            raise Conflict(f"ticket {ticket_id} was issued for a different request")
        return book, existing
    if case.state != "open":
        raise Conflict(f"case {case_id} is {case.state}; tickets need an open case")
    qualification = case.qualification
    gate = next((g for g in qualification.gates if g.id == gate_id), None)
    if gate is None:
        raise InvalidRequest(f"unknown gate in this case: {gate_id}")
    gates = {g.id: g for g in qualification.gates}
    consumed = []
    for parent in gate.consumes:
        upstream = gates.get(parent)
        if upstream is None or upstream.selected is None:
            raise Conflict(f"consumed prerequisite {parent} has no selected result to bind")
        consumed.append(Selection(parent, upstream.selected, upstream.epoch))
    # Legacy facts remain declarations, not a way to inject observed identities.
    # Refuse known secrets before the shared publisher can retain a new ticket.
    if any(isinstance(pair, tuple) and len(pair) == 2 and isinstance(pair[0], str)
           and sensitive(pair[0]) for pair in environment):
        raise InvalidRequest("ticket environment must not contain secret-named values")
    revision = next(g for g in qualification.policy.gates if g.instance_id == gate_id)
    dimensions = tuple(sorted({name for name in tuple(revision.inputs.context or ())
                               + tuple(revision.inputs.artifacts or ()) if name.startswith(PREFIX)}))
    ticket = Ticket(ticket_id, qualification.id, qualification.candidate.id, gate.id,
                    gate.epoch, gate.contract, gate.projection, tuple(consumed),
                    tuple(sorted(environment)), request, dimensions, report_plan, revision.evidence.report, revision.evidence)
    updated = replace(case, tickets=case.tickets + (ticket,),
                      attempts=case.attempts + ((str(ticket_id), "started", ""),))
    return _with(book, updated), ticket


def attempt_event(book: CaseBook, case_id: TypedID, ticket_id: TypedID, event: str,
                  detail: str = "") -> CaseBook:
    """Record an interruption or cancellation; it never becomes a result."""
    case = book.get(case_id)
    if event not in EVENTS[1:]:
        raise InvalidRequest(f"attempt events after start are {', '.join(EVENTS[1:])}")
    if not any(t.id == ticket_id for t in case.tickets):
        raise InvalidRequest(f"unknown ticket: {ticket_id}")
    if not isinstance(detail, str):
        raise InvalidRequest("event detail is text")
    return _with(book, replace(case, attempts=case.attempts + ((str(ticket_id), event, detail),)))


def record_ticket_result(book: CaseBook, case_id: TypedID, ticket_id: TypedID, *,
                         result_id: str, outcome: str, origin: str = "assertion",
                         select: bool = True, report: ReportProof | None = None) -> CaseBook:
    """Record a result exactly as its ticket bound it: epoch, inputs, prerequisites.

    An unknown ticket is refused. A ticket from an earlier epoch still records
    its result for history, but the shared recorder never selects it.
    """
    case = book.get(case_id)
    ticket = next((t for t in case.tickets if t.id == ticket_id), None)
    if ticket is None:
        raise InvalidRequest(f"unknown ticket for this case: {ticket_id}; its epoch is unknown")
    if ticket.qualification != case.qualification.id:
        raise Conflict("ticket belongs to another qualification")
    if report is not None:
        from .reports import ticket_report_binding
        if report.binding != ticket_report_binding(ticket):
            raise InvalidRequest("validated report does not belong to the original ticket")
    if outcome == "passed" and ticket.report_policy is not None:
        if report is None or report.policy_digest != ticket.report_policy.digest:
            raise InvalidRequest("a completeness gate requires a valid structured report")
    result = Result(result_id, ticket.gate, ticket.candidate, ticket.epoch, outcome,
                    ticket.projection, ticket.contract, origin, ticket.consumed, report)
    qualification = record(case.qualification, result, select=select,
                           expected_revision=case.qualification.revision)
    return _with(book, replace(case, qualification=qualification))
