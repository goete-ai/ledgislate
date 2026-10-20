"""Explicit evidence withdrawal through one idempotent request (23.01).

Withdrawal is the statement "this recorded evidence must no longer count". It
appends the existing withdrawal record (04.06) and never deletes bytes or
undoes anything in place. A preview lists, for every case whose results cite
the capture, the results and current selections that lose support and the
gates and cases that stop being ready, using the shared readiness evaluation.
Applying needs that preview's fingerprint or the expected case revisions, and
publishes the withdrawal as an ordinary request: open cases record their
affected results as withdrawn (`domain.withdrawal.withdraw_results`), while a
finalized or imported case is never rewritten and is reported as an affected
historical qualification with the action uses that relied on the evidence.

The request ID binds the capture and the reason. Repeating it returns the
original receipt; reusing it for another capture or reason conflicts.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import hashlib

from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.history import Event
from ledgislate.domain.identity import canonical_json, parse_id
from ledgislate.domain.readiness import assess, clearing_captures
from ledgislate.domain.withdrawal import withdraw_results

from .execution import _body, _publish

WORKFLOW = "evidence.withdraw"


@dataclass(frozen=True, slots=True)
class LostSelection:
    gate: str
    result: str


@dataclass(frozen=True, slots=True)
class HistoricalUse:
    action: str
    result: str


@dataclass(frozen=True, slots=True)
class CaseImpact:
    """What withdrawing the capture does to one case."""

    qualification: str
    state: str
    treatment: str  # withdrawn (open), historical (finalized or closed) or imported
    revision: int
    results: tuple[str, ...]
    lost_selections: tuple[LostSelection, ...]
    ready_before: bool | None  # None for a case that is not changed
    ready_after: bool | None
    newly_not_ready: tuple[str, ...]
    historical_uses: tuple[HistoricalUse, ...]


@dataclass(frozen=True, slots=True)
class WithdrawalPreview:
    capture: str
    reason: str
    availability: str
    fingerprint: str
    expected: tuple[tuple[str, int], ...]  # (qualification, revision) of each changed case
    cases: tuple[CaseImpact, ...]
    not_ready: tuple[str, ...]  # cases that are ready now and would not be


@dataclass(frozen=True, slots=True)
class WithdrawalReceipt:
    request_id: str
    state: str  # published, or replayed for an already-applied request
    generation: str
    sequence: int
    capture: str
    reason: str
    fingerprint: str
    cases: tuple[CaseImpact, ...]
    not_ready: tuple[str, ...]


def _reason(reason: object) -> str:
    if not isinstance(reason, str) or not reason.strip():
        raise InvalidRequest("a withdrawal needs a nonblank reason")
    return reason


def _capture(capture: object) -> str:
    if not isinstance(capture, str):
        raise InvalidRequest("evidence is named by its capture ID")
    return str(parse_id(capture, "capture"))


def _with_case(book, case):
    return book.__class__(tuple(case if c.id == case.id else c for c in book.cases),
                          book.selected)


def _impacts(engine, root, book, capture: str, *, now: int, resumed: bool):
    imported = engine.imported_cases(root)
    impacts, changed = [], []
    for case in book.cases:
        results = tuple(sorted({row.result_id for row in case.evidence
                                if any(item.capture == capture for item in row.evidence)}))
        if not results:
            continue
        q = case.qualification
        uses = tuple(HistoricalUse(action, result) for action, used in case.action_uses
                     for result in used if result in results)
        lost = tuple(LostSelection(g.id, g.selected) for g in q.gates if g.selected in results)
        if str(case.id) in imported:
            treatment = "imported"
        elif case.state != "open" or q.closed:
            treatment = "historical"
        else:
            treatment = "withdrawn"
        before = after = None
        newly: tuple[str, ...] = ()
        if treatment == "withdrawn":
            # A resumed request already wrote its record: judge "before" by
            # the availability recorded with each result instead.
            statuses = engine.evidence_status(root, tuple(sorted(
                set(clearing_captures(case)) - ({capture} if resumed else set()))))
            first = assess(book, case.id, now=now, evidence=statuses)
            successor = replace(case, qualification=withdraw_results(
                q, results, expected_revision=q.revision))
            # The same evaluation, with the capture as storage will report it.
            second = assess(_with_case(book, successor), case.id, now=now,
                            evidence={**statuses, capture: "withdrawn"})
            ready = {row.gate for row in second.gates if row.ready}
            before, after = first.ready, second.ready
            newly = tuple(row.gate for row in first.gates if row.ready and row.gate not in ready)
            changed.append(successor)
        impacts.append(CaseImpact(str(case.id), case.state, treatment, q.revision, results, lost,
                                  before, after, newly, uses))
    return tuple(impacts), tuple(changed)


def _fingerprint(capture: str, reason: str, impacts) -> str:
    body = {"capture": capture, "reason": reason, "cases": [asdict(row) for row in impacts]}
    return hashlib.sha256(canonical_json(body)).hexdigest()


def _preview(engine, root, book, capture: str, reason: str, *, resumed: bool = False):
    found = engine.inspect_evidence(root, (capture,))[capture]
    if found["availability"] == "missing":
        raise InvalidRequest(f"no evidence {capture}")
    if found["withdrawal"] is not None and not resumed:
        raise Conflict(f"evidence {capture} is already withdrawn ({found['withdrawal']}); "
                       "a withdrawal is never undone or replaced")
    impacts, changed = _impacts(engine, root, book, capture, now=engine.now(), resumed=resumed)
    preview = WithdrawalPreview(
        capture, reason, found["availability"], _fingerprint(capture, reason, impacts),
        tuple((row.qualification, row.revision) for row in impacts
              if row.treatment == "withdrawn"),
        impacts, tuple(row.qualification for row in impacts if row.ready_before
                       and not row.ready_after))
    return preview, changed


def preview(engine, root, capture: str, reason: str) -> WithdrawalPreview:
    """What withdrawing `capture` would change now; nothing is written."""
    capture, reason = _capture(capture), _reason(reason)
    return _preview(engine, root, engine.load_cases(root), capture, reason)[0]


def apply(engine, root, capture: str, reason: str, *, request_id: str,
          expected_preview: str | None = None,
          expected: dict[str, int] | None = None) -> dict:
    """Withdraw `capture` if its effects still match the reviewed preview or revisions.

    Returns the receipt with its `publication`. Expectations are checked under
    the writer lock against the current cases, so concurrent work cannot be
    included or omitted silently.
    """
    capture, reason = _capture(capture), _reason(reason)
    if expected_preview is None and expected is None:
        raise InvalidRequest("a withdrawal applies only with its reviewed preview fingerprint "
                             "or the expected case revisions; preview it first")
    if expected_preview is not None and not isinstance(expected_preview, str):
        raise InvalidRequest("the expected preview is a fingerprint string")
    if expected is not None and (type(expected) is not dict or any(
            not isinstance(k, str) or type(v) is not int for k, v in expected.items())):
        raise InvalidRequest("expected revisions map qualification IDs to integers")
    body = _body(WORKFLOW, request_id, capture=capture, reason=reason)
    box = {}

    def change(book):
        own = engine.withdrawals(root).get(capture)
        # This request's own record without its publication: an earlier attempt
        # passed the same checks under the lock and stopped before publishing.
        resumed = own is not None and own["request"] == request_id and own["reason"] == reason
        found, changed = _preview(engine, root, book, capture, reason, resumed=resumed)
        if not resumed:
            if expected_preview is not None and found.fingerprint != expected_preview:
                raise Conflict("the withdrawal's effects differ from the reviewed preview "
                               f"(now {found.fingerprint}); preview again")
            if expected is not None and dict(found.expected) != expected:
                raise Conflict("the affected cases or their revisions changed since the "
                               f"reviewed preview (now {dict(found.expected)}); preview again")
        for case in changed:
            book = _with_case(book, case)
        engine.withdraw_evidence(root, capture, reason, request_id)
        box["preview"] = found
        return book

    return _publish(engine, root, body, "withdraw", change, lambda book: {
        "capture": capture, "reason": reason, "fingerprint": box["preview"].fingerprint,
        "cases": [asdict(row) for row in box["preview"].cases],
        "not_ready": list(box["preview"].not_ready)})


def impact_from_json(value: dict) -> CaseImpact:
    return CaseImpact(
        value["qualification"], value["state"], value["treatment"], value["revision"],
        tuple(value["results"]),
        tuple(LostSelection(row["gate"], row["result"]) for row in value["lost_selections"]),
        value["ready_before"], value["ready_after"], tuple(value["newly_not_ready"]),
        tuple(HistoricalUse(row["action"], row["result"]) for row in value["historical_uses"]))


def receipt_from_json(value: dict) -> WithdrawalReceipt:
    publication = value["publication"]
    return WithdrawalReceipt(value["request_id"], publication["state"],
                             publication["generation"], publication["sequence"],
                             value["capture"], value["reason"], value["fingerprint"],
                             tuple(impact_from_json(row) for row in value["cases"]),
                             tuple(value["not_ready"]))


def withdrawal_events(case, withdrawals: dict[str, dict]) -> tuple[Event, ...]:
    """One recorded event per withdrawn capture a result of this case cites.

    These come from the append-only withdrawal records, so a finalized case,
    which is never rewritten, still shows the later withdrawal and its reason.
    """
    gates = {r.id: r.gate_id for r in case.qualification.results}
    return tuple(Event("evidence_withdrawal", item.capture, (
        ("result", row.result_id), ("gate", gates.get(row.result_id, "")),
        ("reason", withdrawals[item.capture]["reason"])))
        for row in case.evidence for item in row.evidence if item.capture in withdrawals)


def with_withdrawals(events: tuple[Event, ...], case, withdrawals: dict[str, dict]
                     ) -> tuple[Event, ...]:
    """History with evidence withdrawals placed before the derived selections."""
    extra = withdrawal_events(case, withdrawals)
    cut = next((i for i, e in enumerate(events) if e.basis == "derived"), len(events))
    return events[:cut] + extra + events[cut:]


__all__ = ["CaseImpact", "HistoricalUse", "LostSelection", "WithdrawalPreview",
           "WithdrawalReceipt", "apply", "preview", "receipt_from_json", "with_withdrawals",
           "withdrawal_events"]
