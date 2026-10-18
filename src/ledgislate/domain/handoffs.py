"""Merge handoffs: one action identity across a stopped merge (13.03).

`git merge --no-commit`, or a merge that stops on conflicts, leaves Git with a
MERGE_HEAD but no commit. That is an intermediate state, never a completed
merge: the action identity chosen when the merge started is recorded here and
carried through conflict resolution and requalification until the final
commit is observed (`completed`) or the merge is abandoned (`aborted`).
"""

from dataclasses import dataclass, replace

from .cases import CaseBook
from .errors import Conflict, InvalidRequest
from .identity import TypedID

STATES = ("in_progress", "completed", "aborted")


@dataclass(frozen=True, slots=True)
class MergeHandoff:
    action: str
    request: str
    source_tip: str
    destination_ref: str
    destination_tip: str
    state: str = "in_progress"
    conflicts: tuple[str, ...] = ()
    reason: str = ""

    def __post_init__(self) -> None:
        for name in ("action", "request", "source_tip", "destination_ref", "destination_tip"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name):
                raise InvalidRequest(f"a merge handoff names its {name}")
        if self.state not in STATES:
            raise InvalidRequest(f"unknown merge handoff state {self.state!r}")
        if (not isinstance(self.conflicts, tuple)
                or any(not isinstance(p, str) or not p for p in self.conflicts)):
            raise InvalidRequest("merge handoff conflicts are path strings")
        if not isinstance(self.reason, str):
            raise InvalidRequest("a merge handoff reason is text")


def handoff_of(case, action: str) -> MergeHandoff | None:
    return next((h for h in case.handoffs if h.action == action), None)


def open_handoff(book: CaseBook, case_id: TypedID, handoff: MergeHandoff) -> CaseBook:
    """Record a started merge; the exact same start is idempotent."""
    case = book.get(case_id)
    if case.state != "open":
        raise Conflict(f"case {case_id} is {case.state}")
    known = handoff_of(case, handoff.action)
    if known is not None:
        if known.request == handoff.request:
            return book
        raise Conflict(f"merge action {handoff.action} was started by another request")
    if any(h.state == "in_progress" for h in case.handoffs):
        raise Conflict("this case already has a merge in progress; continue or abort it")
    return _with(book, replace(case, handoffs=case.handoffs + (handoff,)))


def settle_handoff(book: CaseBook, case_id: TypedID, action: str, state: str, *,
                   conflicts: tuple[str, ...] | None = None, reason: str = "") -> CaseBook:
    """Move an in-progress handoff; a settled one never changes again."""
    case = book.get(case_id)
    known = handoff_of(case, action)
    if known is None:
        raise InvalidRequest(f"no merge handoff for action {action}")
    if known.state == state and state != "in_progress":
        return book
    if known.state != "in_progress":
        raise Conflict(f"merge action {action} is already {known.state}")
    updated = replace(known, state=state, reason=reason or known.reason,
                      conflicts=known.conflicts if conflicts is None else conflicts)
    return _with(book, replace(case, handoffs=tuple(updated if h is known else h
                                                    for h in case.handoffs)))


def _with(book: CaseBook, case) -> CaseBook:
    return CaseBook(tuple(case if c.id == case.id else c for c in book.cases), book.selected)


__all__ = ["MergeHandoff", "STATES", "handoff_of", "open_handoff", "settle_handoff"]
