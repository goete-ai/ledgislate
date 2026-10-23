"""Ordered history of a case, with recorded facts kept apart from derived ones.

History lists what the ledger recorded: captured candidates, tickets and
attempt events, results with their provenance, resets, policy refreshes,
waivers and revocations, withdrawals and action uses. Each kind keeps its
recorded order; revisions are shown where they were recorded. No timestamp is
invented, a result without recorded provenance is labelled unknown rather than
guessed, and a supplied message never becomes an observed run. Paging is a
presentation step applied after the full history is built, so it never affects
what is correct. `audit` reports places where current state and history
disagree.
"""

from dataclasses import dataclass

from .cases import Case
from .errors import InvalidRequest


@dataclass(frozen=True, slots=True)
class Event:
    kind: str
    subject: str
    facts: tuple[tuple[str, str], ...]
    basis: str = "recorded"      # recorded, or derived from recorded facts
    revision: int | None = None  # qualification revision, when it was recorded


def history(case: Case) -> tuple[Event, ...]:
    """Every recorded event of a case, grouped by kind in recorded order."""
    if not isinstance(case, Case):
        raise InvalidRequest("history is read from a Case")
    q = case.qualification
    events = [Event("case", str(case.id), (("context", case.context),) + (
        (("origin", str(case.origin)),) if case.origin else ()))]
    events += [Event("candidate", str(c.id), (("kind", c.kind), ("content", str(c.content_id)),
                                              ("complete", str(c.inventory.complete).lower())))
               for c in case.candidates]
    events += [Event("ticket", str(t.id), (("gate", t.gate), ("epoch", str(t.epoch)),
                                           ("candidate", t.candidate)))
               for t in case.tickets]
    events += [Event("attempt", ticket, (("event", event),) + ((("detail", detail),) if detail
                                                               else ()))
               for ticket, event, detail in case.attempts]
    for run in case.executions:
        events.append(Event("execution", str(run.ticket.id), (
            ("state", run.state), ("request", run.request),
            ("candidate", run.ticket.candidate), ("epoch", str(run.ticket.epoch)),
            ("returncode", str(run.returncode)), ("consistency", run.inputs.consistency),
            ("source_binding", run.source_binding), ("output_capture", run.output_capture))))
    events += [Event("report_validation", r.id, (("ticket", str(r.ticket)),
               ("status", r.check.status), ("provenance", r.origin.kind))) for r in case.reports]
    events += [Event("outcome_evaluation", e.id, (("ticket", str(e.ticket)),
               ("source", e.source), ("source_id", e.source_id),
               ("rule", e.rule or "none"), ("outcome", e.outcome or "uninterpreted"),
               ("reasons", "; ".join(e.reasons)))) for e in case.evaluations]
    events += [Event("result_choice", c.result, (("gate", c.gate), ("epoch", str(c.epoch))),
                     revision=c.revision) for c in case.result_choices]
    provenance = {row.result_id: row for row in case.evidence}
    for result in q.results:
        row = provenance.get(result.id)
        origin = row.origin.kind if row else "unknown"
        facts = [("gate", result.gate_id), ("candidate", result.candidate_id),
                 ("epoch", str(result.epoch)), ("outcome", result.outcome),
                 ("provenance", origin)]
        if row:
            facts.append(("evidence", ",".join(item.capture for item in row.evidence)))
        events.append(Event("result", result.id, tuple(facts)))
    events += [Event("link", link.result, (("gate", link.gate), ("source_case", link.source_case),
                     ("source_result", link.source_result),
                     ("source_candidate", link.source_candidate),
                     ("source_epoch", str(link.source_epoch)), ("request", link.request)))
               for link in case.links]
    events += [Event("adoption", item.result, (
        ("gate", item.gate), ("source_case", item.source_case),
        ("source_result", item.source_result), ("source_candidate", item.source_candidate),
        ("source_epoch", str(item.source_epoch)), ("request", item.request)))
               for item in case.adoptions]
    events += [Event("rules", item.request, (
        ("path", item.path), ("blob", item.blob), ("candidate", item.candidate),
        ("reason", item.reason), ("narrowings", ",".join(item.narrowings))))
               for item in case.rules]  # 26.01: each tracked rule set put in force
    events += [Event("merge_handoff", h.action, (("state", h.state), ("source_tip", h.source_tip),
                     ("destination_ref", h.destination_ref),
                     ("destination_tip", h.destination_tip),
                     ("conflicts", ",".join(h.conflicts)), ("request", h.request))
                     + ((("reason", h.reason),) if h.reason else ()))
               for h in case.handoffs]
    events += [Event("reset", f"reset@{r.revision}", (("reason", r.reason), ("epochs", ",".join(
        f"{gate}={epoch}" for gate, epoch in r.epochs))), revision=r.revision)
               for r in q.reset_events]
    events += [Event("policy_refresh", f"refresh@{p.revision}", (
        ("reason", p.reason), ("from", p.previous.id), ("to", p.change.new_id)),
        revision=p.revision) for p in q.policy_events]
    events += [Event("decision", d.id, (("kind", d.kind), ("gate", d.gate),
                                        ("epoch", str(d.epoch)), ("actor", d.actor),
                                        ("reason", d.reason)))
               for d in case.decisions]
    events += [Event("revocation", decision, (("reason", reason),))
               for decision, reason in case.revocations]
    events += [Event("withdrawal", result_id, ()) for result_id in q.withdrawn]
    events += [Event("action_use", action, (("results", ",".join(results)),))
               for action, results in case.action_uses]
    if case.state != "open":
        events.append(Event("closure", case.state, case.closing))
    events += [Event("selection", gate.id, (("result", gate.selected),), basis="derived")
               for gate in q.gates if gate.selected is not None]
    return tuple(events)


def page(events: tuple[Event, ...], *, offset: int = 0, limit: int = 50) -> tuple[Event, ...]:
    """A slice for display; it does not change what the full history contains."""
    if type(offset) is not int or type(limit) is not int or offset < 0 or limit < 1:
        raise InvalidRequest("offset is nonnegative and limit is positive")
    return events[offset:offset + limit]


def results_of(case: Case, gate: str) -> tuple[Event, ...]:
    """Every result of one gate, including historical ones superseded by resets."""
    return tuple(e for e in history(case) if e.kind == "result" and dict(e.facts)["gate"] == gate)


def audit(case: Case) -> tuple[str, ...]:
    """Disagreements between current state and the recorded history."""
    q = case.qualification
    results = {r.id: r for r in q.results}
    tickets = {str(t.id) for t in case.tickets}
    candidates = {str(c.id) for c in case.candidates} | {q.candidate.id}
    problems = []
    for gate in q.gates:
        if gate.selected is not None and gate.selected not in results:
            problems.append(f"gate {gate.id} selects unrecorded result {gate.selected}")
    for row in case.evidence:
        if row.result_id not in results:
            problems.append(f"evidence recorded for unknown result {row.result_id}")
    for ticket, _, _ in case.attempts:
        if ticket not in tickets:
            problems.append(f"attempt event for unknown ticket {ticket}")
    if case.candidates:
        for result in q.results:
            if result.candidate_id not in candidates:
                problems.append(f"result {result.id} names candidate {result.candidate_id}, "
                                "which is not in this case's history")
    for action, used in case.action_uses:
        for result_id in used:
            if result_id not in results:
                problems.append(f"action {action} used unrecorded result {result_id}")
    return tuple(problems)
