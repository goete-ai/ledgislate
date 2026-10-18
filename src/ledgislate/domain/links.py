"""Explicitly linking a source case's result into another case (13.01).

A branch case's evidence never flows into an integration case by itself. A
link is an explicit, receipted decision: it copies the source's currently
clearing pass as a new result in the target, keeping the original candidate,
projection, contract, evidence and provenance. Applicability is then the
ordinary comparison with the target's own projection, so source-only evidence
can satisfy only gates whose declared inputs are really unchanged in the
proposed integration; candidate-, destination- and merge-base-bound gates are
not satisfied by a branch result.
"""

from dataclasses import dataclass, replace

from .cases import CaseBook
from .contracts import Result, record
from .errors import Conflict, InvalidRequest
from .identity import TypedID
from .readiness import assess
from .results import ResultEvidence


@dataclass(frozen=True, slots=True)
class ResultLink:
    """Durable facts of one link; the linked Result carries the original inputs."""

    result: str          # The new result ID in the target case.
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
                raise InvalidRequest(f"a result link names its {name}")
        if type(self.source_epoch) is not int or self.source_epoch < 0:
            raise InvalidRequest("a result link records the source epoch")


def link_result(book: CaseBook, case_id: TypedID, source_id: TypedID, gate_id: str, *,
                result_id: str, request: str, now: int, evidence: dict[str, str]) -> CaseBook:
    """Link the source's clearing pass for `gate_id` into an open target case.

    Refused unless every condition holds: the source result clears that gate
    now; both cases certify the gate with the same contract; the result
    consumed nothing from its own case; the target gate was never reset (old
    evidence cannot clear a reset epoch); and the link is current for the
    target's own inputs. `evidence` is the current availability of captures.
    """
    if case_id == source_id:
        raise InvalidRequest("a link names another case as its source")
    target, source = book.get(case_id), book.get(source_id)
    if target.state != "open":
        raise Conflict(f"case {case_id} is {target.state}; links go into an open case")
    existing = next((link for link in target.links if link.request == request), None)
    if existing is not None:
        if (existing.gate, existing.source_case) == (gate_id, str(source_id)):
            return book  # The exact repeated request changes nothing.
        raise Conflict("this request already linked another result")
    clearing = {row.gate: row for row in assess(book, source_id, now=now,
                                                 evidence=evidence).gates}
    row = clearing.get(gate_id)
    gate = next((g for g in source.qualification.gates if g.id == gate_id), None)
    if row is None or gate is None or row.satisfied_by != "passed" or not row.ready \
            or gate.selected is None:
        raise Conflict(f"gate {gate_id} has no current passing result in case {source_id}")
    original = next(r for r in source.qualification.results if r.id == gate.selected)
    if original.consumed:
        raise Conflict("the source result consumed results of its own case; it cannot be linked")
    target_gate = next((g for g in target.qualification.gates if g.id == gate_id), None)
    if target_gate is None:
        raise InvalidRequest(f"case {case_id} has no gate {gate_id}")
    if target_gate.contract != original.contract:
        raise Conflict(f"gate {gate_id} certifies a different contract in the target case")
    if target_gate.epoch != 0:
        raise Conflict(f"gate {gate_id} was reset in case {case_id}; linked evidence cannot "
                       "clear a reset epoch, so record a new attempt")
    if not (original.projection.complete and target_gate.projection.complete
            and original.projection.entries == target_gate.projection.entries):
        raise Conflict(f"the source result for {gate_id} is not current for this case's "
                       "inputs (for example the integration result, destination or merge "
                       "bases differ); it is not linked")
    report = original.report
    if report is not None and report.binding.epoch != target_gate.epoch:
        raise Conflict("a report-backed result from another epoch cannot be linked")
    linked = Result(result_id, gate_id, original.candidate_id, target_gate.epoch, "passed",
                    original.projection, original.contract, original.origin, (), report)
    qualification = record(target.qualification, linked, select=True,
                           expected_revision=target.qualification.revision)
    row_evidence = next((e for e in source.evidence if e.result_id == original.id), None)
    rows = () if row_evidence is None else (
        ResultEvidence(result_id, row_evidence.evidence, row_evidence.origin, None),)
    link = ResultLink(result_id, gate_id, str(source_id), original.id, original.candidate_id,
                      original.epoch, request)
    updated = replace(target, qualification=qualification, evidence=target.evidence + rows,
                      links=target.links + (link,))
    return CaseBook(tuple(updated if c.id == case_id else c for c in book.cases), book.selected)


__all__ = ["ResultLink", "link_result"]
