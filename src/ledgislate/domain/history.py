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


def _candidate(c):
    return Event("candidate", str(c.id), (("kind", c.kind), ("content", str(c.content_id)),
                                          ("complete", str(c.inventory.complete).lower())))


def _ticket(t):
    return Event("ticket", str(t.id), (("gate", t.gate), ("epoch", str(t.epoch)),
                                       ("candidate", t.candidate)))


def _attempt(row):
    ticket, event, detail = row
    return Event("attempt", ticket, (("event", event),) + ((("detail", detail),) if detail
                                                           else ()))


def _execution(run):
    return Event("execution", str(run.ticket.id), (
        ("state", run.state), ("request", run.request),
        ("candidate", run.ticket.candidate), ("epoch", str(run.ticket.epoch)),
        ("returncode", str(run.returncode)), ("consistency", run.inputs.consistency),
        ("source_binding", run.source_binding), ("output_capture", run.output_capture)))


def _report(r):
    return Event("report_validation", r.id, (("ticket", str(r.ticket)),
                 ("status", r.check.status), ("provenance", r.origin.kind)))


def _evaluation(e):
    return Event("outcome_evaluation", e.id, (("ticket", str(e.ticket)),
                 ("source", e.source), ("source_id", e.source_id),
                 ("rule", e.rule or "none"), ("outcome", e.outcome or "uninterpreted"),
                 ("reasons", "; ".join(e.reasons))))


def _choice(c):
    return Event("result_choice", c.result, (("gate", c.gate), ("epoch", str(c.epoch))),
                 revision=c.revision)


def result_event(result, row) -> Event:
    """A result's event; `row` is its evidence row, or None (31.03: shared by pages)."""
    facts = [("gate", result.gate_id), ("candidate", result.candidate_id),
             ("epoch", str(result.epoch)), ("outcome", result.outcome),
             ("provenance", row.origin.kind if row else "unknown")]
    if row:
        facts.append(("evidence", ",".join(item.capture for item in row.evidence)))
    return Event("result", result.id, tuple(facts))


def _link(link):
    return Event("link", link.result, (("gate", link.gate), ("source_case", link.source_case),
                 ("source_result", link.source_result),
                 ("source_candidate", link.source_candidate),
                 ("source_epoch", str(link.source_epoch)), ("request", link.request)))


def _adoption(item):
    return Event("adoption", item.result, (
        ("gate", item.gate), ("source_case", item.source_case),
        ("source_result", item.source_result), ("source_candidate", item.source_candidate),
        ("source_epoch", str(item.source_epoch)), ("request", item.request)))


def _rules(item):  # 26.01: each tracked rule set put in force
    return Event("rules", item.request, (
        ("path", item.path), ("blob", item.blob), ("candidate", item.candidate),
        ("reason", item.reason), ("narrowings", ",".join(item.narrowings))))


def _handoff(h):
    return Event("merge_handoff", h.action, (("state", h.state), ("source_tip", h.source_tip),
                 ("destination_ref", h.destination_ref),
                 ("destination_tip", h.destination_tip),
                 ("conflicts", ",".join(h.conflicts)), ("request", h.request))
                 + ((("reason", h.reason),) if h.reason else ()))


def _reset(r):
    return Event("reset", f"reset@{r.revision}", (("reason", r.reason), ("epochs", ",".join(
        f"{gate}={epoch}" for gate, epoch in r.epochs))), revision=r.revision)


def _refresh(p):
    return Event("policy_refresh", f"refresh@{p.revision}", (
        ("reason", p.reason), ("from", p.previous.id), ("to", p.change.new_id)),
        revision=p.revision)


def _decision(d):
    return Event("decision", d.id, (("kind", d.kind), ("gate", d.gate),
                                    ("epoch", str(d.epoch)), ("actor", d.actor),
                                    ("reason", d.reason)))


def _revocation(row):
    decision, reason = row
    return Event("revocation", decision, (("reason", reason),))


def _withdrawal(result_id):
    return Event("withdrawal", result_id, ())


def _action_use(row):
    action, results = row
    return Event("action_use", action, (("results", ",".join(results)),))


# The recorded part of a history, in order: each kind lists one stored collection
# in its recorded order (31.03: a page reads only the rows it shows). Results
# are listed by `result_event`, which also needs each result's evidence row.
SEGMENTS = (("candidates", _candidate), ("tickets", _ticket), ("attempts", _attempt),
            ("executions", _execution), ("reports", _report), ("evaluations", _evaluation),
            ("result_choices", _choice), ("qualification.results", None),
            ("links", _link), ("adoptions", _adoption), ("rules", _rules),
            ("handoffs", _handoff), ("qualification.reset_events", _reset),
            ("qualification.policy_events", _refresh), ("decisions", _decision),
            ("revocations", _revocation), ("qualification.withdrawn", _withdrawal),
            ("action_uses", _action_use))


def case_event(case: Case) -> Event:
    return Event("case", str(case.id), (("context", case.context),) + (
        (("origin", str(case.origin)),) if case.origin else ()))


def closing_events(case: Case) -> tuple[Event, ...]:
    """The closure, if any, then the derived selections: what follows the segments."""
    events = [Event("closure", case.state, case.closing)] if case.state != "open" else []
    events += [Event("selection", gate.id, (("result", gate.selected),), basis="derived")
               for gate in case.qualification.gates if gate.selected is not None]
    return tuple(events)


def collection(case: Case, name: str) -> tuple:
    """A case's stored collection by its storage name."""
    if name.startswith("qualification."):
        return getattr(case.qualification, name.split(".", 1)[1])
    return getattr(case, name)


def history(case: Case) -> tuple[Event, ...]:
    """Every recorded event of a case, grouped by kind in recorded order."""
    if not isinstance(case, Case):
        raise InvalidRequest("history is read from a Case")
    provenance = {row.result_id: row for row in case.evidence}
    events = [case_event(case)]
    for name, event in SEGMENTS:
        if event is None:
            events += [result_event(r, provenance.get(r.id))
                       for r in case.qualification.results]
        else:
            events += [event(row) for row in collection(case, name)]
    return tuple(events) + closing_events(case)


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
