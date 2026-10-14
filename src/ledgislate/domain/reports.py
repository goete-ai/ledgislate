"""Ticket-bound report import records, separate from execution and selection."""

from dataclasses import dataclass, replace

from .cases import CaseBook, _with
from .errors import Conflict, InvalidRequest
from .identity import TypedID, digest_bytes, digest_value, parse_digest, parse_id
from .provenance import Origin, import_report
from .report_contract import (ReportBinding, ReportCheck, ReportPolicy, ReportProof, check_report)
from .tickets import Ticket


def ticket_report_binding(ticket: Ticket) -> ReportBinding | None:
    """The expected identities, derived only from the originally issued ticket."""
    if not isinstance(ticket, Ticket):
        raise InvalidRequest("report validation needs an issued Ticket")
    if ticket.report_plan is None:
        return None
    inputs = str(digest_value({
        "projection": [list(pair) for pair in ticket.projection.entries],
        "complete": ticket.projection.complete,
        "environment": [list(pair) for pair in ticket.environment],
        "environment_dimensions": list(ticket.environment_dimensions),
        "consumed": [[item.gate_id, item.result_id, item.epoch] for item in ticket.consumed]}))
    return ReportBinding(str(ticket.id), ticket.report_plan.run_id, ticket.qualification,
                         ticket.candidate, ticket.gate, ticket.epoch, ticket.contract,
                         inputs, ticket.report_plan.digest)


@dataclass(frozen=True, slots=True)
class ReportValidation:
    ticket: TypedID
    capture: str
    object_id: str
    origin: Origin
    policy: ReportPolicy
    expected_binding: ReportBinding | None
    check: ReportCheck

    def __post_init__(self) -> None:
        if not isinstance(self.ticket, TypedID) or self.ticket.kind != "ticket":
            raise InvalidRequest("a report validation names an issued ticket")
        parse_id(self.capture, "capture")
        parse_digest(self.object_id)
        if not isinstance(self.origin, Origin) or self.origin.kind != "imported_report":
            raise InvalidRequest("an imported report validation retains its imported_report origin")
        if not isinstance(self.policy, ReportPolicy) or not isinstance(self.check, ReportCheck):
            raise InvalidRequest("report validation retains its policy and check")
        if self.expected_binding is not None and (
                not isinstance(self.expected_binding, ReportBinding)
                or self.expected_binding.ticket != str(self.ticket)):
            raise InvalidRequest("report validation expectation belongs to another ticket")
        if self.check.binding is not None and (
                self.origin.claimed_run, self.origin.claimed_candidate, self.origin.claimed_epoch) != (
                self.check.binding.run, self.check.binding.candidate, self.check.binding.epoch):
            raise InvalidRequest("import origin contradicts the report's original claims")
        if self.check.status == "valid" and self.check.binding != self.expected_binding:
            raise InvalidRequest("a valid report must match the expected original binding")

    @property
    def id(self) -> str:
        from .codec import encode
        return str(digest_value(["ledgislate.report-validation.v1", encode(self)]))

    def proof(self) -> ReportProof:
        if self.check.status != "valid" or self.expected_binding is None:
            raise InvalidRequest("a completeness gate requires a valid structured report: "
                                 + "; ".join(self.check.reasons))
        return ReportProof(self.id, self.object_id, self.policy.digest, self.expected_binding)


def prepare_validation(ticket: Ticket, data: bytes, *, capture: str, origin: Origin,
                       execution=None) -> ReportValidation:
    """Validate captured bytes before entering the publisher's writer lock.

    The format's own claims win; contradictory caller declarations are refused,
    never rewritten to the current candidate. A locally observed execution can
    disprove an import's claims, but validation never upgrades it to execution.
    """
    if not isinstance(origin, Origin) or origin.kind != "imported_report":
        raise InvalidRequest("structured report imports need imported_report provenance")
    policy = ticket.report_policy or ReportPolicy()
    binding = ticket_report_binding(ticket)
    checked = check_report(data, plan=ticket.report_plan, binding=binding, policy=policy)
    if checked.binding is not None:
        original = checked.binding
        origin = import_report((("run", original.run), ("candidate", original.candidate),
                                ("epoch", str(original.epoch))), origin)
    if execution is not None:
        if execution.ticket != ticket:
            raise InvalidRequest("observed execution belongs to a different ticket")
        reasons = set(checked.reasons)
        if execution.state != "finished" or execution.returncode != 0:
            reasons.add("the captured execution did not finish successfully")
        if execution.output_capture != "complete":
            reasons.add("the captured execution has incomplete output evidence")
        if execution.source_binding != "matched":
            reasons.add("the captured execution has changed or unknown source inputs")
        if execution.environment_binding.status not in ("matched", "not_declared"):
            reasons.add("the captured execution has changed or unknown environment inputs")
        if binding is None or execution.receipt is None or binding.run != execution.receipt.run_id:
            reasons.add("the report run differs from the captured execution")
        if reasons:
            checked = replace(checked, status="invalid" if checked.status == "valid" else checked.status,
                              reasons=tuple(sorted(reasons)))
    return ReportValidation(ticket.id, capture, str(digest_bytes(data)), origin, policy, binding, checked)


def record_validation(book: CaseBook, case_id: TypedID, validation: ReportValidation, *,
                      ticket: Ticket, execution=None) -> CaseBook:
    """Publish one immutable validation, without recording or selecting a result."""
    case = book.get(case_id)
    if not isinstance(validation, ReportValidation):
        raise InvalidRequest("record a ReportValidation")
    if ticket not in case.tickets or ticket.qualification != str(case_id):
        raise Conflict("the report's original ticket is no longer present")
    current = next((r for r in case.executions if r.ticket.id == ticket.id), None)
    if current != execution:
        raise Conflict("the ticket's observed execution changed during report validation; validate again")
    if (validation.ticket != ticket.id or validation.expected_binding != ticket_report_binding(ticket)
            or validation.policy != (ticket.report_policy or ReportPolicy())):
        raise InvalidRequest("report validation contradicts the ticket's frozen expectations")
    if any(row.id == validation.id for row in case.reports):
        return book
    # Late validations remain historical even if reset/refresh/closure occurred.
    return _with(book, replace(case, reports=case.reports + (validation,)))
