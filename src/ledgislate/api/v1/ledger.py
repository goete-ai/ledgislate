"""The supported Python API: detached snapshots, exact queries, handles and batches.

Everything returned is a frozen value made only of strings, numbers, booleans,
None, tuples and other frozen API values; nothing refers to live engine state,
so a script may keep, compare or discard results freely. Reading never runs
project code or tests, never changes the current selection and never writes.
Writes happen only through explicit calls: `capture_message`/`capture_file`
stage evidence (a visible write), and `Batch.apply` publishes one request.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
import os

from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.history import history
from ledgislate.domain.identity import TypedID, canonical_json, parse_id
from ledgislate.domain.provenance import origin_from_request
from ledgislate.domain.readiness import assess
from ledgislate.domain.resets import apply_reset, preview_reset
from ledgislate.domain.results import EvidenceRef, record_result
from ledgislate.domain.tickets import issue_ticket

OUTCOMES = ("passed", "failed", "interrupted", "not_run")


@dataclass(frozen=True, slots=True)
class CandidateHandle:
    id: str
    content: str
    complete: bool
    unknown_inputs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EvidenceHandle:
    capture: str
    kind: str
    availability: str


@dataclass(frozen=True, slots=True)
class GateSnapshot:
    id: str
    epoch: int
    required: bool
    selected: str | None
    outcome: str | None
    applicability: str
    satisfied_by: str
    ready: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ResultSnapshot:
    id: str
    gate: str
    epoch: int
    outcome: str
    candidate: str
    provenance: str
    evidence: tuple[EvidenceHandle, ...]
    current: bool  # True only while it is the passing result that clears its gate


@dataclass(frozen=True, slots=True)
class Event:
    kind: str
    subject: str
    facts: tuple[tuple[str, str], ...]
    basis: str
    revision: int | None


@dataclass(frozen=True, slots=True)
class CaseSummary:
    id: str
    context: str
    state: str
    archived: bool
    current: bool
    profile: str | None


@dataclass(frozen=True, slots=True)
class Snapshot:
    """One case as of one generation."""

    id: str
    context: str
    state: str
    revision: int
    policy: str
    ready: bool
    candidate: CandidateHandle
    gates: tuple[GateSnapshot, ...]
    results: tuple[ResultSnapshot, ...]
    generation: str | None

    def gate(self, gate_id: str) -> GateSnapshot:
        for gate in self.gates:
            if gate.id == gate_id:
                return gate
        raise InvalidRequest(f"no gate {gate_id!r} in case {self.id}")


@dataclass(frozen=True, slots=True)
class Effect:
    operation: str
    qualification: str
    facts: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class Preview:
    fingerprint: str
    effects: tuple[Effect, ...]


@dataclass(frozen=True, slots=True)
class Receipt:
    request_id: str
    state: str  # published, or replayed for an already-applied request
    generation: str
    sequence: int
    fingerprint: str
    effects: tuple[Effect, ...]


def _engine():
    # The composition root (decision D07), imported only when a ledger is opened.
    from ledgislate.wiring import FileLedger
    return FileLedger()


class Ledger:
    """A handle on one state root; it holds no lock and no live case state."""

    __slots__ = ("_engine", "_root", "state_root")

    def __init__(self, *_):
        raise InvalidRequest("use Ledger.open(state_root)")

    @classmethod
    def open(cls, state_root: str) -> "Ledger":
        if not isinstance(state_root, (str, os.PathLike)) or not os.path.isabs(state_root):
            raise InvalidRequest("Ledger.open takes an absolute state-root path")
        ledger = object.__new__(cls)
        engine = _engine()
        object.__setattr__(ledger, "_engine", engine)
        object.__setattr__(ledger, "_root", engine.admit_root(os.fspath(state_root)))
        object.__setattr__(ledger, "state_root", os.fspath(state_root))
        return ledger

    def __setattr__(self, name, value):
        raise AttributeError("a Ledger handle is immutable")

    # --- reads ------------------------------------------------------------

    def _book(self):
        return self._engine.load_cases(self._root)

    def cases(self, *, context: str | None = None, archived: bool = False
              ) -> tuple[CaseSummary, ...]:
        book = self._book()
        current = {str(cid) for _, cid in book.selected}
        chosen = book.cases if context is None else book.history(context, archived=archived)
        return tuple(CaseSummary(str(c.id), c.context, c.state, c.archived, str(c.id) in current,
                                 c.qualification.population.profile_id
                                 if c.qualification.population else None)
                     for c in chosen if archived or not c.archived or context is None)

    def qualification(self, qualification_id: str) -> "Qualification":
        case_id = parse_id(qualification_id, "qualification")
        self._book().get(case_id)  # Exists now; each query reads afresh.
        return Qualification(self, case_id)

    def capture_message(self, text: str) -> EvidenceHandle:
        """Stage message evidence now (a visible write) and return its handle."""
        return _handle(self._engine.capture_evidence(self._root, "message", text))

    def capture_file(self, path: str) -> EvidenceHandle:
        if not isinstance(path, str) or not os.path.isabs(path):
            raise InvalidRequest("capture_file takes an absolute path")
        return _handle(self._engine.capture_evidence(self._root, "file", path))

    def batch(self, *, request_id: str, expected: dict[str, int] | None = None) -> "Batch":
        return Batch(self, request_id, dict(expected or {}))


class Qualification:
    """Exact queries for one case; every call reads the current generation."""

    __slots__ = ("_ledger", "id")

    def __init__(self, ledger: Ledger, case_id: TypedID):
        object.__setattr__(self, "_ledger", ledger)
        object.__setattr__(self, "id", str(case_id))

    def __setattr__(self, name, value):
        raise AttributeError("a Qualification handle is immutable")

    def snapshot(self) -> Snapshot:
        ledger = self._ledger
        book = ledger._book()
        case_id = parse_id(self.id, "qualification")
        case = book.get(case_id)
        captures = tuple(sorted({e.capture for row in case.evidence for e in row.evidence}))
        statuses = ledger._engine.evidence_status(ledger._root, captures)
        assessment = assess(book, case_id, now=0, evidence=statuses)
        q = case.qualification
        rows = {a.gate: a for a in assessment.gates}
        gates = tuple(GateSnapshot(g.id, g.epoch, g.required, g.selected, rows[g.id].outcome,
                                   rows[g.id].applicability, rows[g.id].satisfied_by,
                                   rows[g.id].ready, tuple(rows[g.id].reasons))
                      for g in q.gates)
        clearing = {g.id: g.selected for g in q.gates
                    if rows[g.id].satisfied_by == "passed" and g.selected is not None}
        provenance = {row.result_id: row for row in case.evidence}
        results = tuple(ResultSnapshot(
            r.id, r.gate_id, r.epoch, r.outcome, r.candidate_id,
            provenance[r.id].origin.kind if r.id in provenance else "unknown",
            tuple(EvidenceHandle(e.capture, e.kind, statuses.get(e.capture, e.availability))
                  for e in provenance[r.id].evidence) if r.id in provenance else (),
            clearing.get(r.gate_id) == r.id) for r in q.results)
        publications = getattr(ledger._engine, "publications", ())
        candidate = CandidateHandle(q.candidate.id, q.candidate.content_id,
                                    q.candidate.complete, tuple(q.candidate.unknown_inputs))
        return Snapshot(self.id, case.context, case.state, q.revision, q.policy_id,
                        assessment.ready, candidate, gates, results,
                        publications[-1]["generation"] if publications else None)

    def history(self) -> tuple[Event, ...]:
        case = self._ledger._book().get(parse_id(self.id, "qualification"))
        return tuple(Event(e.kind, e.subject, tuple(e.facts), e.basis, e.revision)
                     for e in history(case))

    def evidence(self) -> tuple[EvidenceHandle, ...]:
        return tuple(handle for result in self.snapshot().results for handle in result.evidence)


def _handle(ref: EvidenceRef) -> EvidenceHandle:
    return EvidenceHandle(ref.capture, ref.kind, ref.availability)


@dataclass(frozen=True, slots=True)
class _Operation:
    kind: str
    qualification: str
    fields: tuple[tuple[str, object], ...]


class Batch:
    """A proposal of exact operations, previewed and applied as one request.

    Operations apply in order inside one publication: if any fails, none is
    published. `expected` binds each named case to the revision the script
    inspected, so a concurrent change is a conflict rather than a surprise.
    """

    __slots__ = ("_ledger", "_request", "_expected", "_operations")

    def __init__(self, ledger: Ledger, request_id: str, expected: dict[str, int]):
        if not isinstance(request_id, str) or not request_id.strip():
            raise InvalidRequest("a batch has a nonblank request_id")
        for key, value in expected.items():
            parse_id(key, "qualification")
            if type(value) is not int:
                raise InvalidRequest("expected revisions are integers")
        self._ledger, self._request = ledger, request_id
        self._expected = tuple(sorted(expected.items()))
        self._operations: list[_Operation] = []

    def reset(self, *, qualification: str, gates, reason: str,
              expected_epochs: dict[str, int] | None = None) -> "Batch":
        gates = tuple(gates)
        if not gates or any(not isinstance(g, str) for g in gates):
            raise InvalidRequest("a reset names exact gate IDs")
        self._operations.append(_Operation("reset", qualification, (
            ("gates", gates), ("reason", reason),
            ("expected_epochs", tuple(sorted((expected_epochs or {}).items()))))))
        return self

    def record(self, *, qualification: str, gate: str, outcome: str,
               evidence=(), actor: str = "script") -> "Batch":
        if outcome not in OUTCOMES:
            raise InvalidRequest(f"outcome is one of {', '.join(OUTCOMES)}")
        handles = tuple(evidence)
        if any(not isinstance(h, EvidenceHandle) for h in handles):
            raise InvalidRequest("evidence is given as EvidenceHandle values")
        self._operations.append(_Operation("record", qualification, (
            ("gate", gate), ("outcome", outcome), ("actor", actor),
            ("evidence", tuple((h.capture, h.kind, h.availability) for h in handles)))))
        return self

    def _body(self) -> bytes:
        return canonical_json({"schema": 1, "request_id": self._request,
                               "expected": [list(p) for p in self._expected],
                               "operations": [{"op": o.kind, "qualification": o.qualification,
                                               "fields": json.loads(json.dumps(
                                                   [list(f) for f in o.fields]))}
                                              for o in self._operations]})

    def _change(self, effects: list):
        operations = tuple(self._operations)
        expected = dict(self._expected)

        def change(book):
            effects.clear()
            for name, revision in expected.items():
                actual = book.get(parse_id(name, "qualification")).qualification.revision
                if actual != revision:
                    raise Conflict(f"case {name} is at revision {actual}, not {revision}")
            for index, op in enumerate(operations):
                case_id = parse_id(op.qualification, "qualification")
                fields = dict(op.fields)
                if op.kind == "reset":
                    current = {g.id: g.epoch for g in book.get(case_id).qualification.gates}
                    for gate, epoch in fields["expected_epochs"]:
                        if current.get(gate) != epoch:
                            raise Conflict(f"gate {gate} is at epoch {current.get(gate)}, "
                                           f"not {epoch}")
                    preview = preview_reset(book, case_id, fields["gates"],
                                            reason=fields["reason"])
                    book = apply_reset(book, case_id, preview, reason=fields["reason"],
                                       request_id=f"{self._request}#{index}")
                    effects.append(Effect("reset", op.qualification, tuple(
                        (gate, f"{old}->{new}") for gate, old, new in preview.targets)))
                else:
                    digest = hashlib.sha256(f"{self._request}#{index}".encode()).hexdigest()
                    ticket = TypedID("ticket", digest[:32])
                    book = issue_ticket(book, case_id, fields["gate"], ticket_id=ticket,
                                        request=digest)[0]
                    result_id = f"result:{digest[:32]}"
                    refs = tuple(EvidenceRef(c, k, a) for c, k, a in fields["evidence"])
                    book = record_result(book, case_id, ticket, result_id=result_id,
                                         outcome=fields["outcome"], evidence=refs,
                                         origin=origin_from_request(
                                             {"kind": "manual_assertion",
                                              "actor": fields["actor"]}))
                    epoch = next(t.epoch for t in book.get(case_id).tickets if t.id == ticket)
                    effects.append(Effect("record", op.qualification, (
                        ("gate", fields["gate"]), ("outcome", fields["outcome"]),
                        ("result", result_id), ("epoch", str(epoch)))))
            return book
        return change

    def _fingerprint(self, effects) -> str:
        data = canonical_json({"request": self._body().decode(),
                               "effects": [[e.operation, e.qualification,
                                            [list(f) for f in e.facts]] for e in effects]})
        return "sha256:" + hashlib.sha256(data).hexdigest()

    def preview(self) -> Preview:
        """Validate the whole request against current state without writing anything."""
        if not self._operations:
            raise InvalidRequest("a batch has at least one operation")
        effects: list = []
        self._change(effects)(self._ledger._book())
        return Preview(self._fingerprint(effects), tuple(effects))

    def apply(self, *, expected_preview: str | None = None) -> Receipt:
        """Publish the request once; an identical retry returns the same receipt."""
        if not self._operations:
            raise InvalidRequest("a batch has at least one operation")
        effects: list = []
        change = self._change(effects)
        fingerprint: dict = {}

        def checked(book):
            result = change(book)
            fingerprint["value"] = self._fingerprint(effects)
            if expected_preview is not None and fingerprint["value"] != expected_preview:
                raise Conflict("the batch's effects differ from the reviewed preview")
            return result

        engine = self._ledger._engine
        operation = TypedID("operation", hashlib.sha256(
            f"api:{self._request}".encode()).hexdigest()[:32])
        engine.transact(self._ledger._root, operation, self._body(), checked)
        publication = engine.publications[-1]
        if publication["state"] == "replayed":
            # The change did not run again: rebuild the original effects from
            # what the first application recorded, never from a new evaluation.
            effects = list(self._recorded_effects(self._ledger._book()))
            fingerprint["value"] = self._fingerprint(effects)
        return Receipt(self._request, publication["state"], publication["generation"],
                       publication["sequence"], fingerprint["value"], tuple(effects))

    def _recorded_effects(self, book):
        for index, op in enumerate(self._operations):
            case = book.get(parse_id(op.qualification, "qualification"))
            q = case.qualification
            if op.kind == "reset":
                row = next(r for r in case.reset_requests if r[0] == f"{self._request}#{index}")
                event = next((e for e in q.reset_events if str(e.revision) == row[2]), None)
                facts = () if event is None else tuple(
                    (gate, f"{epoch - 1}->{epoch}") for gate, epoch in event.epochs)
                yield Effect("reset", op.qualification, facts)
            else:
                digest = hashlib.sha256(f"{self._request}#{index}".encode()).hexdigest()
                result = next(r for r in q.results if r.id == f"result:{digest[:32]}")
                yield Effect("record", op.qualification, (
                    ("gate", result.gate_id), ("outcome", result.outcome),
                    ("result", result.id), ("epoch", str(result.epoch))))


__all__ = ["Batch", "CandidateHandle", "CaseSummary", "Effect", "Event", "EvidenceHandle",
           "GateSnapshot", "Ledger", "Preview", "Qualification", "Receipt", "ResultSnapshot",
           "Snapshot"]
