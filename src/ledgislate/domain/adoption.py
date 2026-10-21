"""Carrying current results forward into a successor case (23.02).

When a case closes for a verified action (for example a commit), the case for
the next change names it as its predecessor. Adoption lets that successor take
over each predecessor selection whose own captured inputs still match the
successor's, under the same frozen policy, so only gates touched by later edits
need new work.

Adoption is explicit and conservative; it is not a search of historical
passes. For each gate the predecessor's *selected* result is considered, and
only while it currently clears that gate there: results that were reset,
withdrawn, unavailable, superseded or failed have nothing to offer. The
predecessor must be `closed_finalized` (an observed-unqualified action never
closes a case), must not be imported, and must share the successor's policy
revision; a different revision is reconciled afterwards through the ordinary
explicit `policy refresh`. The result's exact input projection must equal the
successor gate's, and a result that consumed other results is not adopted.

An adopted selection is recorded in the successor under a derived ID with the
original candidate, projection, contract, provenance, report proof and evidence
references unchanged; an `Adoption` record links it to the original result,
candidate, case and epoch. It is current only while its own inputs match,
exactly as within one case. The predecessor, its receipts and its action uses
are never changed, and the successor's evidence rows hold the evidence for
retention while it is open.
"""

from dataclasses import dataclass, replace
import hashlib

from .cases import CaseBook
from .contracts import Result, record
from .errors import Conflict, InvalidRequest
from .identity import TypedID
from .readiness import assess
from .results import ResultEvidence

ADOPTED, STALE, MISSING, KEPT = "adopted", "stale", "missing", "kept"


@dataclass(frozen=True, slots=True)
class Adoption:
    """Durable link from an adopted selection to the result it carries forward."""

    result: str          # The adopted result's ID in the successor case.
    gate: str
    source_case: str
    source_result: str
    source_candidate: str
    source_epoch: int
    request: str

    def __post_init__(self) -> None:
        for name in ("result", "gate", "source_case", "source_result", "source_candidate",
                     "request"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name):
                raise InvalidRequest(f"an adoption names its {name}")
        if type(self.source_epoch) is not int or self.source_epoch < 0:
            raise InvalidRequest("an adoption records the source epoch")


@dataclass(frozen=True, slots=True)
class AdoptionDecision:
    """What adoption did for one successor gate, and why."""

    gate: str
    status: str                     # adopted, stale, missing or kept
    reason: str                     # empty when adopted
    result: str | None = None       # the adopted result in the successor
    source_result: str | None = None
    source_candidate: str | None = None
    source_epoch: int | None = None
    changed_inputs: tuple[str, ...] = ()


def adopted_id(successor: TypedID, source_result: str) -> str:
    """A stable successor-side ID; the same carried result always gets the same one."""
    return "result:" + hashlib.sha256(
        f"adopt:{successor}:{source_result}".encode()).hexdigest()[:32]


def _readable(key: str) -> str:
    """A path entry's name as text (undecodable bytes escaped); other keys as they are."""
    if key.startswith("path:"):
        try:
            return bytes.fromhex(key[5:]).decode("utf-8", "backslashreplace")
        except ValueError:
            return key
    return key


def _changed(old, new) -> tuple[str, ...]:
    before, after = dict(old.entries), dict(new.entries)
    return tuple(sorted(_readable(key) for key in before.keys() | after.keys()
                        if before.get(key) != after.get(key)))


def adopt(book: CaseBook, successor_id: TypedID, *, request: str, now: int,
          evidence: dict[str, str], gates: tuple[str, ...] | None = None,
          imported: bool = False) -> tuple[CaseBook, tuple[AdoptionDecision, ...]]:
    """Adopt the predecessor's current selections that still apply to the successor.

    `evidence` maps the predecessor's captures to their current availability;
    `gates` limits adoption to named successor gates (all by default);
    `imported` says the predecessor came from another state root.
    """
    if not isinstance(request, str) or not request:
        raise InvalidRequest("adoption names its request")
    successor = book.get(successor_id)
    if successor.state != "open":
        raise Conflict(f"case {successor_id} is {successor.state}; adoption goes into an "
                       "open case")
    if successor.origin is None:
        raise InvalidRequest(f"case {successor_id} names no predecessor; open it with "
                             "--successor-of")
    predecessor = book.get(successor.origin)
    names = tuple(g.id for g in successor.qualification.gates)
    if gates is not None:
        unknown = sorted(set(gates) - set(names))
        if unknown:
            raise InvalidRequest(f"case {successor_id} has no gate {unknown[0]}")
        names = tuple(name for name in names if name in gates)

    blanket = None
    if imported:
        blanket = "predecessor_imported"
    elif predecessor.state != "closed_finalized":
        blanket = f"predecessor_{predecessor.state}"
    elif predecessor.qualification.policy_id != successor.qualification.policy_id:
        blanket = "policy_revision"
    if blanket is not None:
        status = STALE if blanket == "policy_revision" else MISSING
        return book, tuple(AdoptionDecision(name, status, blanket) for name in names)

    rows = {row.gate: row for row in assess(book, predecessor.id, now=now,
                                             evidence=evidence).gates}
    source_gates = {g.id: g for g in predecessor.qualification.gates}
    results = {r.id: r for r in predecessor.qualification.results}
    proofs = {row.result_id: row for row in predecessor.evidence}
    target_gates = {g.id: g for g in successor.qualification.gates}
    q = successor.qualification
    added_evidence, added_links, decisions = [], [], []
    for name in names:
        target = target_gates[name]
        if target.selected is not None:
            decisions.append(AdoptionDecision(name, KEPT, "successor_selected"))
            continue
        if target.epoch != 0:
            decisions.append(AdoptionDecision(name, MISSING, "successor_reset"))
            continue
        source = source_gates.get(name)
        if source is None or source.selected is None:
            reason = "reset" if source is not None and source.epoch else "no_result"
            decisions.append(AdoptionDecision(name, MISSING, reason))
            continue
        original = results[source.selected]
        facts = dict(source_result=original.id, source_candidate=original.candidate_id,
                     source_epoch=original.epoch)
        row = rows.get(name)
        if original.outcome != "passed":
            decisions.append(AdoptionDecision(name, MISSING, f"outcome:{original.outcome}",
                                              **facts))
            continue
        if row is None or row.applicability != "current" or row.validity_blockers:
            reason = row.applicability if row is not None else "no_result"
            if row is not None and row.applicability == "current":
                reason = "consumed_result_changed"
            decisions.append(AdoptionDecision(name, MISSING, reason, **facts))
            continue
        if original.consumed:
            decisions.append(AdoptionDecision(name, MISSING, "consumes_results", **facts))
            continue
        if target.contract != original.contract:
            decisions.append(AdoptionDecision(name, STALE, "contract_changed", **facts))
            continue
        if not (original.projection.complete and target.projection.complete):
            decisions.append(AdoptionDecision(name, STALE, "inputs_unknown", **facts))
            continue
        if original.projection.entries != target.projection.entries:
            decisions.append(AdoptionDecision(
                name, STALE, "inputs_changed", **facts,
                changed_inputs=_changed(original.projection, target.projection)))
            continue
        if original.report is not None and original.report.binding.epoch != target.epoch:
            decisions.append(AdoptionDecision(name, STALE, "report_epoch", **facts))
            continue
        result_id = adopted_id(successor.id, original.id)
        carried = Result(result_id, name, original.candidate_id, target.epoch, "passed",
                         original.projection, original.contract, original.origin, (),
                         original.report)
        q = record(q, carried, select=True, expected_revision=q.revision)
        proof = proofs.get(original.id)
        if proof is not None:
            added_evidence.append(ResultEvidence(result_id, proof.evidence, proof.origin, None))
        added_links.append(Adoption(result_id, name, str(predecessor.id), original.id,
                                    original.candidate_id, original.epoch, request))
        decisions.append(AdoptionDecision(name, ADOPTED, "", result_id, **facts))
    if not added_links:
        return book, tuple(decisions)
    updated = replace(successor, qualification=q,
                      evidence=successor.evidence + tuple(added_evidence),
                      adoptions=successor.adoptions + tuple(added_links))
    return (CaseBook(tuple(updated if c.id == successor_id else c for c in book.cases),
                     book.selected), tuple(decisions))


def decision_json(row: AdoptionDecision) -> dict:
    return {"gate": row.gate, "status": row.status, "reason": row.reason, "result": row.result,
            "source_result": row.source_result, "source_candidate": row.source_candidate,
            "source_epoch": row.source_epoch, "changed_inputs": list(row.changed_inputs)}


def adoption_of(case, result_id: str) -> Adoption | None:
    return next((a for a in case.adoptions if a.result == result_id), None)


__all__ = ["ADOPTED", "Adoption", "AdoptionDecision", "KEPT", "MISSING", "STALE", "adopt",
           "adopted_id", "adoption_of", "decision_json"]
