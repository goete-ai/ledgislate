"""Short-lived, exact action preparations stored with their case.

A preparation freezes an action intent together with the case revision, every
gate's epoch, the selected results, the policy, the candidate content and the
evidence captures those results rely on (which the caller pins until the
preparation expires). It does not execute the action, close the case or hold
a lock. Later checks are read-only: a preparation is usable only while it is
active and unexpired and while none of those frozen facts, nor the external
state it expected, has changed. Expiry is a fact checked against the clock,
not a stored transition; cancellation is recorded with a reason.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .action_states import ActionIntent, intent_of
from .actions import ActionDescriptor, prepare_action
from .cases import Case, CaseBook
from .errors import Conflict, InvalidRequest, NotReady
from .identity import TypedID

PREPARATION_STATES = ("active", "cancelled", "consumed")


@dataclass(frozen=True, slots=True)
class Preparation:
    action_id: str
    request: str
    intent: ActionIntent
    epochs: tuple[tuple[str, int], ...]
    revision: int
    candidate_content: str
    prepared_at: int
    expires: int
    pins: tuple[str, ...]
    state: str = "active"
    reason: str = ""

    def __post_init__(self) -> None:
        for name in ("action_id", "request", "candidate_content"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise InvalidRequest(f"a preparation's {name} is a nonblank string")
        if not isinstance(self.intent, ActionIntent) or self.intent.action_id != self.action_id:
            raise InvalidRequest("a preparation holds the intent of its own action")
        for name in ("revision", "prepared_at", "expires"):
            if type(getattr(self, name)) is not int or getattr(self, name) < 0:
                raise InvalidRequest(f"a preparation's {name} is a nonnegative integer")
        if self.expires <= self.prepared_at:
            raise InvalidRequest("a preparation expires after it is made")
        if self.state not in PREPARATION_STATES:
            raise InvalidRequest(f"unknown preparation state {self.state!r}")
        if self.state == "cancelled" and not self.reason.strip():
            raise InvalidRequest("a cancellation has a reason")


def required_pins(case: Case) -> tuple[str, ...]:
    """The evidence captures behind every selected result of the case."""
    selected = {g.selected for g in case.qualification.gates if g.selected is not None}
    return tuple(sorted({item.capture for row in case.evidence if row.result_id in selected
                         for item in row.evidence}))


def _frozen(case: Case) -> tuple:
    q = case.qualification
    return (q.revision, tuple((g.id, g.epoch) for g in q.gates), q.policy_id,
            q.candidate.content_id)


def prepare_case(book: CaseBook, case_id: TypedID, *, action_id: str,
                 descriptor: ActionDescriptor, repository: str, worktree: str | None,
                 request: str, now: int, ttl: int, ready: bool,
                 pins: tuple[str, ...]) -> tuple[CaseBook, Preparation]:
    """Record a preparation; `ready` is the caller's full readiness assessment."""
    case = book.get(case_id)
    if case.state != "open":
        raise Conflict(f"case {case_id} is {case.state}")
    if type(ttl) is not int or ttl <= 0 or type(now) is not int or now < 0:
        raise InvalidRequest("a preparation has a positive lifetime and a nonnegative clock")
    for existing in case.preparations:
        if existing.action_id == action_id:
            if existing.request == request:
                return book, existing  # Exact retry.
            raise Conflict(f"action {action_id} was already prepared by another request")
    if not ready:
        raise NotReady("the case is not ready; see `check` for the reasons")
    if tuple(sorted(pins)) != required_pins(case):
        raise Conflict("the pinned evidence differs from what the selected results rely on")
    prepared = prepare_action(case.qualification, action_id, descriptor)
    intent = intent_of(prepared, repository=repository, worktree=worktree)
    revision, epochs, _, content = _frozen(case)
    preparation = Preparation(action_id, request, intent, epochs, revision, content, now,
                              now + ttl, tuple(sorted(pins)))
    updated = replace(case, preparations=case.preparations + (preparation,))
    return CaseBook(tuple(updated if c.id == case_id else c for c in book.cases),
                    book.selected), preparation


def find(case: Case, action_id: str) -> Preparation:
    for preparation in case.preparations:
        if preparation.action_id == action_id:
            return preparation
    raise InvalidRequest(f"action {action_id} was not prepared in case {case.id}")


def problems(case: Case, preparation: Preparation, *, now: int,
             observed_content: str | None = None,
             external: tuple[tuple[str, str], ...] | None = None) -> tuple[str, ...]:
    """Every reason the preparation can no longer be used, as stable codes."""
    found = []
    if preparation.state != "active":
        found.append(preparation.state)
    if now >= preparation.expires:
        found.append("expired")
    if case.state != "open":
        found.append(f"case_{case.state}")
    q = case.qualification
    revision, epochs, policy, content = _frozen(case)
    if epochs != preparation.epochs:
        found.append("reset")
    if policy != preparation.intent.policy:
        found.append("policy_changed")
    if tuple((g.id, g.selected) for g in q.gates if g.selected is not None) \
            != preparation.intent.selected:
        found.append("selection_changed")
    if content != preparation.candidate_content or (
            observed_content is not None and observed_content != content):
        found.append("candidate_changed")
    if revision != preparation.revision and not found:
        found.append("revision_changed")
    if external is not None and tuple(sorted(external)) != tuple(
            sorted(preparation.intent.expected_external_state)):
        found.append("external_state_changed")
    return tuple(found)


def cancel(book: CaseBook, case_id: TypedID, action_id: str, reason: str) -> CaseBook:
    case = book.get(case_id)
    preparation = find(case, action_id)
    if not isinstance(reason, str) or not reason.strip():
        raise InvalidRequest("a cancellation has a reason")
    if preparation.state == "cancelled":
        return book
    if preparation.state != "active":
        raise Conflict(f"action {action_id} is already {preparation.state}")
    updated = replace(case, preparations=tuple(
        replace(p, state="cancelled", reason=reason) if p.action_id == action_id else p
        for p in case.preparations))
    return CaseBook(tuple(updated if c.id == case_id else c for c in book.cases), book.selected)


__all__ = ["PREPARATION_STATES", "Preparation", "cancel", "find", "prepare_case", "problems",
           "required_pins"]
