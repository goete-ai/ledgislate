"""Explicit interpretation of observations, never an implicit test invocation.

Evaluations retain the ticket's frozen acceptance rule and evidence availability
at evaluation time. They are distinct from executions, imported validations,
recorded results and choices of the result that clears a gate.
"""

from dataclasses import dataclass, replace

from .errors import Conflict, InvalidRequest
from .identity import TypedID, digest_value, parse_digest
from .provenance import Origin, admissible
from .results import EvidenceRef


@dataclass(frozen=True, slots=True)
class OutcomeEvaluation:
    ticket: TypedID
    source: str
    source_id: str
    rule: str | None
    outcome: str | None
    reasons: tuple[str, ...]
    evidence: tuple[EvidenceRef, ...]
    origin: Origin

    def __post_init__(self):
        if not isinstance(self.ticket, TypedID) or self.ticket.kind != "ticket":
            raise InvalidRequest("an evaluation names its original ticket")
        if self.source not in ("execution", "report"):
            raise InvalidRequest("evaluate an execution or a report validation")
        parse_digest(self.source_id)
        if self.rule not in (None, "exit_zero", "structured_report"):
            raise InvalidRequest("unknown execution/report interpretation rule")
        if self.outcome not in (None, "passed", "failed", "interrupted", "not_run"):
            raise InvalidRequest("unknown evaluated outcome")
        if not isinstance(self.reasons, tuple) or any(not isinstance(r, str) or not r
                                                     for r in self.reasons):
            raise InvalidRequest("evaluation reasons are immutable nonblank text")
        if not isinstance(self.evidence, tuple) or any(not isinstance(e, EvidenceRef)
                                                       for e in self.evidence):
            raise InvalidRequest("evaluation evidence is an immutable tuple")
        if not isinstance(self.origin, Origin):
            raise InvalidRequest("evaluation retains the source's provenance")
        if self.outcome == "passed" and (self.rule is None or self.reasons):
            raise InvalidRequest("a passing evaluation needs an explicit rule and no refusals")

    @property
    def id(self):
        from .codec import encode
        return str(digest_value(["ledgislate.outcome-evaluation.v1", encode(self)]))


@dataclass(frozen=True, slots=True)
class ResultChoice:
    gate: str
    result: str
    epoch: int
    revision: int

    def __post_init__(self):
        if any(not isinstance(v, str) or not v for v in (self.gate, self.result)):
            raise InvalidRequest("a result choice names an exact gate and result")
        if any(type(v) is not int or v < 0 for v in (self.epoch, self.revision)):
            raise InvalidRequest("a result choice retains its epoch and revision")


def prepare_evaluation(case, ticket_id, source, source_id, evidence):
    """Interpret only retained original observations and explicit ticket policy."""
    ticket = next((t for t in case.tickets if t.id == ticket_id), None)
    if ticket is None:
        raise InvalidRequest("evaluation needs the original issued ticket")
    policy = ticket.evidence_policy
    reasons = []
    outcome = None
    if source == "execution":
        run = next((r for r in case.executions if r.ticket.id == ticket_id
                    and r.request == source_id), None)
        if run is None:
            raise InvalidRequest("execution observation does not belong to this ticket")
        rule = policy.execution if policy else None
        origin = (Origin("captured_execution", claimed_run=run.receipt.run_id,
                         claimed_candidate=run.receipt.candidate_id,
                         claimed_epoch=run.receipt.epoch, execution=run.receipt)
                  if run.receipt else Origin("manual_assertion", actor="runner:unlaunched"))
        if run.state == "running":
            raise Conflict("execution remains unresolved; inspect it without relaunching")
        elif run.state == "interrupted":
            outcome = "interrupted"
            reasons.append("the captured execution was interrupted")
        elif run.state == "launch_failed":
            outcome = "not_run"
            reasons.append("the process could not be launched")
        else:
            if run.state != "finished" or run.returncode != 0:
                reasons.append("the captured execution did not finish with exit zero")
            if run.output_capture != "complete":
                reasons.append("the captured execution has incomplete output evidence")
            if run.source_binding != "matched":
                reasons.append("the captured execution has changed or unknown source inputs")
            if run.environment_binding.status not in ("matched", "not_declared"):
                reasons.append("the captured execution has changed or unknown environment inputs")
            outcome = "failed" if reasons else "passed" if rule == "exit_zero" else None
        if rule is None:
            reasons.append("the gate has no explicit exit_zero acceptance rule"
                           + ("; a structured report is required" if ticket.report_policy else ""))
    elif source == "report":
        validation = next((r for r in case.reports if r.ticket == ticket_id
                           and r.id == source_id), None)
        if validation is None:
            raise InvalidRequest("report validation does not belong to this ticket")
        origin = validation.origin
        rule = "structured_report" if ticket.report_policy is not None else None
        if validation.check.status != "valid":
            outcome = "failed"
            reasons.extend(validation.check.reasons)
        elif rule:
            outcome = "passed"
        if rule is None:
            reasons.append("the gate has no explicit structured report acceptance rule")
    else:
        raise InvalidRequest("evaluate an execution or a report validation")
    if outcome == "passed":
        if not evidence or any(e.availability != "owned_original" for e in evidence):
            reasons.append("the original owned evidence is unavailable")
        if policy is None or not any(admissible(policy, e.kind, origin,
                                                candidate_id=ticket.candidate,
                                                epoch=ticket.epoch)[0] for e in evidence):
            reasons.append("the gate does not admit this evidence and provenance")
        if reasons:
            outcome = "failed"
    return OutcomeEvaluation(ticket.id, source, source_id, rule, outcome,
                             tuple(sorted(set(reasons))), evidence, origin)


def record_evaluation(book, case_id, evaluation):
    from .cases import _with
    case = book.get(case_id)
    expected = prepare_evaluation(case, evaluation.ticket, evaluation.source,
                                  evaluation.source_id, evaluation.evidence)
    if expected != evaluation:
        raise Conflict("the recorded observation or its interpretation changed")
    if evaluation in case.evaluations:
        return book
    return _with(book, replace(case, evaluations=case.evaluations + (evaluation,)))


def guard_result_choice(case, result_id):
    """Do not turn reimport/re-evaluation order into a new execution order.

    Result publication order alone is insufficient: attaching the same older
    successful report under a fresh request creates a new validation/result ID.
    Compare the original issued tickets instead. An unresolved attempt does not
    invent a failure; a known nonpass on the same or a later relevant attempt
    requires a fresh ticket. Legacy/manual result selection keeps its existing
    result-order checks because it has no workflow evaluation to identify.
    """
    chosen = next((e for e in case.evaluations if e.outcome == "passed"
                   and result_id == "result:" + e.id.split(":", 1)[1]), None)
    if chosen is None:
        return
    positions = {t.id: i for i, t in enumerate(case.tickets)}
    ticket = case.tickets[positions[chosen.ticket]]
    relevant = {t.id for t in case.tickets[positions[ticket.id]:]
                if (t.gate, t.epoch, t.contract) == (ticket.gate, ticket.epoch, ticket.contract)
                and (not t.projection.complete or not ticket.projection.complete
                     or t.projection.entries == ticket.projection.entries)}
    nonpass = any(e.ticket in relevant and e.outcome in ("failed", "interrupted", "not_run")
                  for e in case.evaluations)
    # A capture or validation may have committed before its evaluation/result.
    # A delayed passing workflow cannot exploit that publication boundary.
    nonpass = nonpass or any(r.ticket.id in relevant and r.state != "running" and (
        r.state != "finished" or r.returncode != 0 or r.output_capture != "complete"
        or r.source_binding != "matched"
        or r.environment_binding.status not in ("matched", "not_declared"))
        for r in case.executions)
    nonpass = nonpass or any(r.ticket in relevant and r.check.status != "valid"
                             for r in case.reports)
    named = {str(i) for i in relevant}
    nonpass = nonpass or any(t in named and event in ("interrupted", "cancelled")
                             for t, event, _ in case.attempts)
    if nonpass:
        raise Conflict("a same or later relevant attempt failed or was interrupted; "
                       "an older success cannot clear it, including after reimport; issue a new ticket")
