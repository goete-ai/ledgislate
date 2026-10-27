"""Qualification cases: stable identities, lifecycle states and current selection.

A case wraps one frozen qualification for one profile and candidate history.
Its state is `open`, `closed_finalized` (a verified action consumed it),
`abandoned` (closed without an action), or `unresolved` (an action's outcome is
not yet known). Only open cases change; a closed case's qualification is closed,
so reset and recording refuse it, and further work happens in a successor case
linked to it. Each context - a worktree and index, or an explicit non-Git
context - selects at most one open case as current. Archiving hides a closed
case from ordinary listings and never deletes evidence or history.
"""

from dataclasses import dataclass, field, replace

from .candidates import CapturedCandidate
from .contracts import Projection, Qualification
from .errors import Conflict, InvalidRequest
from .identity import TypedID, parse_id
from .repositories import ContextKey
from .weight_limits import WeightLimitReport

STATES = ("open", "closed_finalized", "abandoned", "unresolved")
NO_GIT = "none"


def context_name(context: ContextKey | str) -> str:
    """A stable text form: `repo/worktree/index`, or an explicit non-Git name."""
    if isinstance(context, ContextKey):
        return f"{context.repository}/{context.worktree}/{context.index}"
    if isinstance(context, str):
        try:
            _stored_context(context)  # Already in text form: a registered context or none:NAME.
        except InvalidRequest:
            pass
        else:
            return context
    raise InvalidRequest("a context is a ContextKey or an explicit 'none:<name>' context")


def _stored_context(value: object) -> None:
    """Accept the text form `context_name` produces, and nothing else."""
    if isinstance(value, str) and value.startswith(f"{NO_GIT}:") and len(value) > 5:
        return
    if isinstance(value, str) and value.count("/") >= 2:
        repository, worktree, index = value.split("/", 2)
        try:
            parse_id(repository, "repository")
            parse_id(worktree, "worktree")
        except InvalidRequest:
            pass
        else:
            if index.startswith("/"):
                return
    raise InvalidRequest(f"malformed case context: {value!r}")


@dataclass(frozen=True, slots=True)
class Case:
    id: TypedID
    context: str
    qualification: Qualification
    state: str = "open"
    archived: bool = False
    origin: TypedID | None = None
    closing: tuple[tuple[str, str], ...] = ()
    candidates: tuple[CapturedCandidate, ...] = ()
    tickets: tuple = ()
    attempts: tuple[tuple[str, str, str], ...] = ()
    evidence: tuple = ()
    decisions: tuple = ()
    revocations: tuple[tuple[str, str], ...] = ()
    predicates: tuple = ()
    action_uses: tuple[tuple[str, tuple[str, ...]], ...] = ()
    reset_requests: tuple[tuple[str, str, str], ...] = ()  # request ID, body digest, revision
    preparations: tuple = ()  # domain.preparations.Preparation values, in order
    actions: tuple = ()  # domain.action_states.ActionRecord values, in order
    executions: tuple = ()  # domain.executions.ExecutionRun values, one per ticket
    reports: tuple = ()  # domain.reports.ReportValidation values; never selected implicitly
    evaluations: tuple = ()  # domain.outcomes.OutcomeEvaluation records
    result_choices: tuple = ()  # explicit clearance selection history
    links: tuple = ()  # domain.links.ResultLink values: explicitly linked source results
    handoffs: tuple = ()  # domain.handoffs.MergeHandoff values: merges stopped before commit
    adoptions: tuple = ()  # domain.adoption.Adoption values: selections carried from the origin
    rules: tuple = ()  # domain.tracked_rules.RulesRevision values; the last is in force
    # A derived observation, never persisted as a reusable admission/pass bit.
    weight_limit: WeightLimitReport | None = field(default=None, init=False,
                                                  repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.id, TypedID) or self.id.kind != "qualification":
            raise InvalidRequest("a case is identified by a qualification ID")
        if not isinstance(self.qualification, Qualification):
            raise InvalidRequest("a case wraps a Qualification")
        if self.qualification.id != str(self.id):
            raise InvalidRequest("the case ID and its qualification ID differ")
        if self.qualification.policy is None:
            raise InvalidRequest("a case is created from a frozen policy revision")
        _stored_context(self.context)
        if self.state not in STATES:
            raise InvalidRequest(f"unknown case state: {self.state!r}")
        if self.qualification.closed != (self.state != "open"):
            raise InvalidRequest("only an open case has an open qualification")
        if self.archived and self.state == "open":
            raise InvalidRequest("an open case cannot be archived")
        if (not isinstance(self.candidates, tuple)
                or any(not isinstance(item, CapturedCandidate) for item in self.candidates)
                or len({item.id for item in self.candidates}) != len(self.candidates)):
            raise InvalidRequest("candidate history holds distinct captured candidates")
        from .tickets import Ticket  # Tickets refer back to cases.
        if (not isinstance(self.tickets, tuple)
                or any(not isinstance(item, Ticket) for item in self.tickets)
                or len({item.id for item in self.tickets}) != len(self.tickets)):
            raise InvalidRequest("a case holds distinct tickets")
        from .executions import ExecutionRun
        if (not isinstance(self.executions, tuple)
                or any(not isinstance(item, ExecutionRun) for item in self.executions)
                or len({item.ticket.id for item in self.executions}) != len(self.executions)):
            raise InvalidRequest("a case holds distinct ticket-bound executions")
        for item in self.executions:
            item.__post_init__()
            if item.ticket not in self.tickets or item.ticket.qualification != str(self.id):
                raise InvalidRequest("execution does not belong to an issued ticket in this case")
            candidate = next((c for c in self.candidates
                              if str(c.id) == item.ticket.candidate), None)
            if candidate is None or str(candidate.content_id) != item.inputs.content_id:
                raise InvalidRequest("execution does not bind the ticket's retained candidate")
        from .reports import ReportValidation, ticket_report_binding
        from .report_contract import ReportPolicy
        if (not isinstance(self.reports, tuple)
                or any(not isinstance(item, ReportValidation) for item in self.reports)
                or len({item.id for item in self.reports}) != len(self.reports)):
            raise InvalidRequest("a case holds distinct structured report validations")
        tickets = {item.id: item for item in self.tickets}
        for item in self.reports:
            ticket = tickets.get(item.ticket)
            if (ticket is None or ticket.qualification != str(self.id)
                    or item.expected_binding != ticket_report_binding(ticket)
                    or item.policy != (ticket.report_policy or ReportPolicy())):
                raise InvalidRequest("report validation does not belong to an issued ticket in this case")
        reports = {item.id: item for item in self.reports}
        for result in self.qualification.results:
            if result.report is not None:
                validation = reports.get(result.report.validation)
                if validation is None or validation.proof() != result.report:
                    raise InvalidRequest("result does not reference an exact valid report in this case")
        from .outcomes import OutcomeEvaluation, ResultChoice, prepare_evaluation
        if (not isinstance(self.evaluations, tuple)
                or any(not isinstance(e, OutcomeEvaluation) for e in self.evaluations)
                or len({e.id for e in self.evaluations}) != len(self.evaluations)):
            raise InvalidRequest("a case holds distinct outcome evaluations")
        for e in self.evaluations:
            if prepare_evaluation(self, e.ticket, e.source, e.source_id, e.evidence) != e:
                raise InvalidRequest("an evaluation contradicts its original observation")
        if (not isinstance(self.result_choices, tuple)
                or any(not isinstance(c, ResultChoice) for c in self.result_choices)):
            raise InvalidRequest("a case holds result choices")
        for choice in self.result_choices:
            if not any((r.id, r.gate_id, r.epoch) == (choice.result, choice.gate, choice.epoch)
                       for r in self.qualification.results):
                raise InvalidRequest("a result choice names an unknown result")
        from .links import ResultLink
        if (not isinstance(self.links, tuple)
                or any(not isinstance(link, ResultLink) for link in self.links)
                or len({link.result for link in self.links}) != len(self.links)):
            raise InvalidRequest("a case holds distinct result links")
        results = {r.id: r for r in self.qualification.results}
        for link in self.links:
            linked = results.get(link.result)
            if linked is None or (linked.gate_id, linked.candidate_id) != (
                    link.gate, link.source_candidate):
                raise InvalidRequest("a result link names its exact linked result")
        from .handoffs import MergeHandoff
        if (not isinstance(self.handoffs, tuple)
                or any(not isinstance(item, MergeHandoff) for item in self.handoffs)
                or len({item.action for item in self.handoffs}) != len(self.handoffs)
                or sum(item.state == "in_progress" for item in self.handoffs) > 1):
            raise InvalidRequest("a case holds distinct merge handoffs, at most one in progress")
        from .adoption import Adoption
        if (not isinstance(self.adoptions, tuple)
                or any(not isinstance(item, Adoption) for item in self.adoptions)
                or len({item.result for item in self.adoptions}) != len(self.adoptions)):
            raise InvalidRequest("a case holds distinct adoptions")
        for item in self.adoptions:
            adopted = results.get(item.result)
            if (self.origin is None or item.source_case != str(self.origin) or adopted is None
                    or (adopted.gate_id, adopted.candidate_id) != (item.gate,
                                                                   item.source_candidate)):
                raise InvalidRequest("an adoption names its exact adopted result and the "
                                     "case's predecessor")
        from .tracked_rules import RulesRevision
        if (not isinstance(self.rules, tuple)
                or any(not isinstance(item, RulesRevision) for item in self.rules)):
            raise InvalidRequest("a case holds tracked rules revisions")
        from .results import ResultEvidence
        from .satisfaction import Decision, PredicateFact
        for items, kind in ((self.decisions, Decision), (self.predicates, PredicateFact)):
            if not isinstance(items, tuple) or any(not isinstance(i, kind) for i in items):
                raise InvalidRequest(f"a case holds {kind.__name__} values")
        if not isinstance(self.evidence, tuple) or any(
                not isinstance(item, ResultEvidence) for item in self.evidence):
            raise InvalidRequest("result evidence rows are ResultEvidence values")
        if not isinstance(self.attempts, tuple) or any(
                not isinstance(row, tuple) or len(row) != 3 for row in self.attempts):
            raise InvalidRequest("attempt events are (ticket, event, detail) rows")
        if self.candidates:
            latest, current = self.candidates[-1].admitted(), self.qualification.candidate
            # Coverage classification may add unknown inputs beyond the capture's own.
            if ((latest.id, latest.content_id, latest.complete) != (
                    current.id, current.content_id, current.complete)
                    or not set(latest.unknown_inputs) <= set(current.unknown_inputs)):
                raise InvalidRequest(
                    "the qualification's candidate is the latest captured candidate")
        if self.origin is not None and (not isinstance(self.origin, TypedID)
                                        or self.origin.kind != "qualification"):
            raise InvalidRequest("a successor names its origin case")

        # Recheck on every admitted successor, including each new terminal
        # execution and policy refresh. An overrun is reported, not a dropped
        # obligation, an execution rollback, or a change to readiness.
        from .weights import case_weight_limit
        object.__setattr__(self, "weight_limit", case_weight_limit(self))


@dataclass(frozen=True, slots=True)
class CaseBook:
    """All cases of one state root and the current selection per context."""

    cases: tuple[Case, ...] = ()
    selected: tuple[tuple[str, TypedID], ...] = ()

    def __post_init__(self) -> None:
        if (not isinstance(self.cases, tuple) or any(not isinstance(c, Case) for c in self.cases)
                or len({c.id for c in self.cases}) != len(self.cases)):
            raise InvalidRequest("a case book holds distinct Case values")
        by_id = {case.id: case for case in self.cases}
        if len({context for context, _ in self.selected}) != len(self.selected):
            raise InvalidRequest("a context selects at most one case")
        for context, case_id in self.selected:
            case = by_id.get(case_id)
            if case is None or case.state != "open" or case.context != context:
                raise InvalidRequest("a selection names an open case of that context")
        object.__setattr__(self, "selected", tuple(sorted(self.selected, key=lambda s: s[0])))

    def get(self, case_id: TypedID) -> Case:
        case = next((c for c in self.cases if c.id == case_id), None)
        if case is None:
            raise InvalidRequest(f"unknown case: {case_id}")
        return case

    def current(self, context: ContextKey | str) -> Case | None:
        name = context_name(context)
        chosen = dict(self.selected).get(name)
        return None if chosen is None else self.get(chosen)

    def history(self, context: ContextKey | str, *, archived: bool = False) -> tuple[Case, ...]:
        name = context_name(context)
        return tuple(c for c in self.cases if c.context == name and (archived or not c.archived))

    def current_id(self, context: ContextKey | str) -> TypedID | None:
        """The ID of the context's current case, without reading the case (31.08)."""
        chosen = dict(self.selected).get(context_name(context))
        return chosen

    def has(self, case_id: TypedID) -> bool:
        """Whether the book holds a case with this ID."""
        return any(c.id == case_id for c in self.cases)

    def view(self, case_id: TypedID) -> Case:
        """The case for reading its current state (31.08).

        A stored book may return a partial case holding only the rows current
        state reads; readiness, satisfaction, clearing captures and the weight
        limit report assess it exactly as the whole case. Never write it back.
        """
        return self.get(case_id)

    def derived(self, case_id: TypedID) -> dict | None:
        """What a store kept of the case's whole-history derivations (31.09), or
        None, in which case the caller derives them from the whole case."""
        return None

    def summaries(self, context: ContextKey | str | None = None, *,
                  archived: bool = True) -> tuple[dict, ...]:
        """A listing row per case: ID, context, state, archived, profile, current (30.08).

        With a context, its cases (archived ones only when asked), as `history`.
        """
        cases = self.cases if context is None else self.history(context, archived=archived)
        current = {str(cid) for _, cid in self.selected}
        return tuple({"id": str(c.id), "context": c.context, "state": c.state,
                      "archived": c.archived, "current": str(c.id) in current,
                      "profile": c.qualification.population.profile_id
                      if c.qualification.population else None} for c in cases)

    def replaced(self, case: Case) -> "CaseBook":
        """The book with an existing case replaced and every selection kept (30.08)."""
        return CaseBook(tuple(case if c.id == case.id else c for c in self.cases), self.selected)

    def with_case(self, case: Case, *, select: str | None = None,
                  unselect: TypedID | None = None) -> "CaseBook":
        """The book with `case` replaced or added, and a selection changed (30.08)."""
        cases = tuple(case if c.id == case.id else c for c in self.cases)
        if case.id not in {c.id for c in self.cases}:
            cases += (case,)
        selected = [(ctx, cid) for ctx, cid in self.selected if cid != unselect]
        if select is not None:
            selected = [(ctx, cid) for ctx, cid in selected if ctx != select] + [(select, case.id)]
        return CaseBook(cases, tuple(selected))


class LazyCaseBook(CaseBook):
    """A case book that decodes a case only when it is asked for (30.08).

    `source` describes one stored generation: `names()` (every case ID, as
    text), `load(name)` (one case, verified), `selections()` (every context's
    current case, from an index) and `contexts(context)` (the names of a
    context's cases with their archived flags). Looking up a case or a
    context's current case reads only what it names; `cases` reads them all,
    so every existing use keeps its meaning. Changes are kept as an overlay on
    the same source, so a write touches only the cases it changes, and only
    the selections it changes are checked.
    """

    def __new__(cls, *args, **kwargs):
        # Built from cases, as `CaseBook(cases, selected)` is (including through
        # `book.__class__(...)` or `dataclasses.replace`), it is a plain book of
        # exactly those cases; only a stored source makes a lazy one.
        if "cases" in kwargs or "selected" in kwargs or (
                args and isinstance(args[0], tuple)):
            return CaseBook(*args, **kwargs)
        return super().__new__(cls)

    def __init__(self, source, overlay: tuple[tuple[str, Case], ...] = (),
                 selected: tuple[tuple[str, TypedID], ...] | None = None) -> None:
        object.__setattr__(self, "_source", source)
        object.__setattr__(self, "_overlay", dict(overlay))
        object.__setattr__(self, "_selected", None if selected is None
                           else tuple(sorted(selected, key=lambda s: s[0])))

    @property
    def source(self):
        return self._source

    @property
    def overlay(self) -> dict[str, Case]:
        """Cases this book replaced or added on its source, by ID."""
        return dict(self._overlay)

    @property
    def cases(self) -> tuple[Case, ...]:
        stored = [self._overlay.get(name) or self._source.load(name)
                  for name in sorted(self._source.names())]
        added = [case for name, case in self._overlay.items()
                 if name not in self._source.names()]
        return tuple(stored + added)

    @property
    def selected(self) -> tuple[tuple[str, TypedID], ...]:
        return self._source.selections() if self._selected is None else self._selected

    def get(self, case_id: TypedID) -> Case:
        name = str(case_id)
        if name in self._overlay:
            return self._overlay[name]
        if name not in self._source.names():
            raise InvalidRequest(f"unknown case: {case_id}")
        return self._source.load(name)

    def has(self, case_id: TypedID) -> bool:
        return str(case_id) in self._overlay or str(case_id) in self._source.names()

    def derived(self, case_id: TypedID) -> dict | None:
        name = str(case_id)
        if name in self._overlay or not hasattr(self._source, "derived"):
            return None
        return self._source.derived(name) if name in self._source.names() else None

    def view(self, case_id: TypedID) -> Case:
        name = str(case_id)
        if name in self._overlay or not hasattr(self._source, "view"):
            return self.get(case_id)
        if name not in self._source.names():
            raise InvalidRequest(f"unknown case: {case_id}")
        return self._source.view(name)

    def current(self, context: ContextKey | str) -> Case | None:
        if self._selected is not None:
            return CaseBook.current(self, context)
        chosen = self._source.current(context_name(context))
        return None if chosen is None else self.get(parse_id(chosen, "qualification"))

    def current_id(self, context: ContextKey | str) -> TypedID | None:
        if self._selected is not None:
            return CaseBook.current_id(self, context)
        chosen = self._source.current(context_name(context))
        return None if chosen is None else parse_id(chosen, "qualification")

    def summaries(self, context: ContextKey | str | None = None, *,
                  archived: bool = True) -> tuple[dict, ...]:
        if self._overlay or self._selected is not None:
            return CaseBook.summaries(self, context, archived=archived)
        rows = self._source.summaries(None if context is None else context_name(context))
        return tuple({"id": r["id"], "context": r["context"], "state": r["state"],
                      "archived": r["archived"], "current": bool(r["selected_in"]),
                      "profile": r["profile"]}
                     for r in rows if context is None or archived or not r["archived"])

    def history(self, context: ContextKey | str, *, archived: bool = False) -> tuple[Case, ...]:
        name = context_name(context)
        found = [self.get(parse_id(n, "qualification")) for n, _ in self._source.contexts(name)
                 if n not in self._overlay]
        found += [case for case in self._overlay.values() if case.context == name]
        order = {n: i for i, n in enumerate(sorted(self._source.names()))}
        found.sort(key=lambda c: order.get(str(c.id), len(order)))
        return tuple(c for c in found if archived or not c.archived)

    def replaced(self, case: Case) -> "CaseBook":
        if not self.has(case.id):
            raise InvalidRequest(f"unknown case: {case.id}")
        return self._changed(case, self.selected)

    def with_case(self, case: Case, *, select: str | None = None,
                  unselect: TypedID | None = None) -> "CaseBook":
        selected = [(ctx, cid) for ctx, cid in self.selected if cid != unselect]
        if select is not None:
            selected = [(ctx, cid) for ctx, cid in selected if ctx != select] + [(select, case.id)]
        return self._changed(case, tuple(selected))

    def _changed(self, case: Case, selected) -> "LazyCaseBook":
        if not isinstance(case, Case):
            raise InvalidRequest("a case book holds distinct Case values")
        if len({context for context, _ in selected}) != len(selected):
            raise InvalidRequest("a context selects at most one case")
        overlay = {**self._overlay, str(case.id): case}
        changed = LazyCaseBook(self._source, tuple(overlay.items()), tuple(selected))
        # The invariants CaseBook checks over every case, checked where this
        # change can affect them: the changed case and the selections that
        # differ from the stored ones.
        stored = dict(self._source.selections())
        for context, case_id in changed.selected:
            if stored.get(context) == case_id and str(case_id) not in overlay:
                continue
            chosen = changed.get(case_id)
            if chosen.state != "open" or chosen.context != context:
                raise InvalidRequest("a selection names an open case of that context")
        return changed

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, CaseBook):
            return NotImplemented
        return (self.cases, self.selected) == (other.cases, other.selected)

    __hash__ = None

    def __repr__(self) -> str:
        return f"LazyCaseBook(cases={self.cases!r}, selected={self.selected!r})"


def _with(book: CaseBook, case: Case, *, select: str | None = None,
          unselect: TypedID | None = None) -> CaseBook:
    return book.with_case(case, select=select, unselect=unselect)


def open_case(book: CaseBook, qualification: Qualification, context: ContextKey | str, *,
              case_id: TypedID, select: bool = True, origin: TypedID | None = None) -> CaseBook:
    """Add a new open case; an existing ID is a conflict, never a reopen."""
    if not isinstance(book, CaseBook):
        raise InvalidRequest("cases are opened in a CaseBook")
    if book.has(case_id):
        raise Conflict(f"case {case_id} already exists")
    if qualification.results or qualification.closed:
        raise InvalidRequest("a new case starts from a fresh, open qualification")
    from .weights import policy_weight_limit
    policy_weight_limit(qualification.policy).require_supported()
    name = context_name(context)
    case = Case(case_id, name, qualification, origin=origin)
    return _with(book, case, select=name if select else None)


def select_case(book: CaseBook, context: ContextKey | str, case_id: TypedID) -> CaseBook:
    """Make an open case of this context its current case."""
    case = book.get(case_id)
    name = context_name(context)
    if case.context != name:
        raise Conflict("a case can be selected only in the context it belongs to")
    if case.state != "open":
        raise Conflict(f"case {case_id} is {case.state}; open a successor instead")
    return _with(book, case, select=name)


def _closed(case: Case, state: str, facts: tuple[tuple[str, str], ...]) -> Case:
    return replace(case, qualification=replace(case.qualification, closed=True),
                   state=state, closing=facts)


def close_case(book: CaseBook, case_id: TypedID, *, action_id: str | None = None,
               reason: str | None = None, expected_revision: int,
               used: tuple[str, ...] | None = None,
               facts: tuple[tuple[str, str], ...] = ()) -> CaseBook:
    """Close for a finalized action, or abandon with a reason; never both.

    Closing without an action is abandonment: it records no successful
    qualification consumption. `facts` add closure facts to an abandonment,
    such as its `closed_at` time and unresolved failures (27.06).
    """
    case = book.get(case_id)
    if case.state != "open":
        raise Conflict(f"case {case_id} is already {case.state}")
    if expected_revision != case.qualification.revision:
        raise Conflict("qualification revision changed")
    if (action_id is None) == (reason is None):
        raise InvalidRequest("close names a finalized action or an abandonment reason")
    for value in (action_id, reason):
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise InvalidRequest("action IDs and reasons are nonblank strings")
    if facts and (action_id or not isinstance(facts, tuple) or any(
            not isinstance(pair, tuple) or len(pair) != 2
            or not all(isinstance(item, str) for item in pair) for pair in facts)):
        raise InvalidRequest("closure facts are name/value pairs of an abandonment")
    closed = (_closed(case, "closed_finalized", (("action", action_id),)) if action_id
              else _closed(case, "abandoned", (("reason", reason),) + facts))
    if action_id:
        # The exact results the action relied on, linked permanently.
        if used is None:
            used = tuple(g.selected for g in case.qualification.gates if g.selected is not None)
        closed = replace(closed, action_uses=case.action_uses + ((action_id, used),))
    return _with(book, closed, unselect=case_id)


def mark_unresolved(book: CaseBook, case_id: TypedID, *, action_id: str) -> CaseBook:
    """An action was attempted and its outcome is not yet known."""
    case = book.get(case_id)
    if case.state != "open":
        raise Conflict(f"case {case_id} is already {case.state}")
    if not isinstance(action_id, str) or not action_id.strip():
        raise InvalidRequest("an unresolved case names its action")
    return _with(book, _closed(case, "unresolved", (("action", action_id),)), unselect=case_id)


def resolve_case(book: CaseBook, case_id: TypedID, *, finalized: bool, reason: str) -> CaseBook:
    """Settle an unresolved case once the action's outcome is known."""
    case = book.get(case_id)
    if case.state != "unresolved":
        raise Conflict(f"case {case_id} is not unresolved")
    if not isinstance(reason, str) or not reason.strip():
        raise InvalidRequest("resolution needs a reason")
    state = "closed_finalized" if finalized else "abandoned"
    return _with(book, replace(case, state=state, closing=case.closing + (("resolution", reason),)))


def archive_case(book: CaseBook, case_id: TypedID) -> CaseBook:
    """Hide a closed case from ordinary listings; nothing is deleted."""
    case = book.get(case_id)
    if case.state in ("open", "unresolved"):
        raise Conflict(f"case {case_id} is {case.state}; only settled cases are archived")
    return _with(book, replace(case, archived=True))


def refresh_candidate(book: CaseBook, case_id: TypedID, candidate: CapturedCandidate,
                      projections: tuple[tuple[str, Projection], ...], *,
                      expected_revision: int, unknown_inputs: tuple[str, ...] = ()) -> CaseBook:
    """Advance an open case to a newly captured candidate.

    Every earlier candidate stays in the case's history and every result keeps
    its original candidate ID. `projections` gives each gate's input projection
    for the new candidate; the shared evaluator compares each selected result
    with its own captured baseline, not with the previous candidate. A
    candidate with the same content and projections is a no-op.
    """
    case = book.get(case_id)
    if case.state != "open":
        raise Conflict(f"case {case_id} is {case.state}; refresh needs an open case")
    if expected_revision != case.qualification.revision:
        raise Conflict("qualification revision changed")
    if not isinstance(candidate, CapturedCandidate):
        raise InvalidRequest("refresh needs a captured candidate")
    if candidate.kind != (case.candidates[-1].kind if case.candidates else candidate.kind):
        raise InvalidRequest("a case keeps one candidate kind; open a new case for another")
    supplied = dict(projections)
    if (not isinstance(projections, tuple) or len(supplied) != len(projections)
            or any(not isinstance(v, Projection) for v in supplied.values())):
        raise InvalidRequest("projections are distinct gate/Projection pairs")
    gates = {gate.id for gate in case.qualification.gates}
    if set(supplied) != gates:
        raise InvalidRequest("refresh supplies a projection for exactly every runtime gate")
    if not isinstance(unknown_inputs, tuple) or any(
            not isinstance(item, str) or not item for item in unknown_inputs):
        raise InvalidRequest("unknown inputs are nonblank names")
    admitted = candidate.admitted()
    if unknown_inputs:
        admitted = replace(admitted, unknown_inputs=tuple(sorted(
            set(admitted.unknown_inputs) | set(unknown_inputs))))
    current = case.qualification
    latest = case.candidates[-1] if case.candidates else None
    # Same captured content and action context under a new capture ID is no change.
    if (latest is not None and (latest.content_id, latest.context, latest.inventory.complete)
            == (candidate.content_id, candidate.context, candidate.inventory.complete)
            and admitted.unknown_inputs == current.candidate.unknown_inputs
            and all(gate.projection == supplied[gate.id] for gate in current.gates)):
        return book
    if any(item.id == candidate.id for item in case.candidates):
        raise Conflict(f"candidate {candidate.id} is already in this case's history")
    qualification = replace(current, candidate=admitted, revision=current.revision + 1,
                            gates=tuple(replace(gate, projection=supplied[gate.id])
                                        for gate in current.gates))
    return _with(book, replace(case, qualification=qualification,
                               candidates=case.candidates + (candidate,)))
