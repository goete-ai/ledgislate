"""The supported Python API: detached snapshots, exact queries, handles and batches.

Everything returned is a frozen value made only of strings, numbers, booleans,
None, tuples and other frozen API values; nothing refers to live engine state,
so a script may keep, compare or discard results freely. Reading never runs
project code or tests, never changes the current selection and never writes.
Writes happen only through explicit calls: `capture_message`/`capture_file`
stage evidence (a visible write), `Batch.apply` publishes one request, and
qualification execution workflows publish their explicit recoverable phases.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from copy import deepcopy
import json
import os

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.history import history
from ledgislate.domain.identity import TypedID, parse_id
from ledgislate.domain.readiness import assess
from ledgislate.domain.results import EvidenceRef
from ledgislate.services import batches
from ledgislate.services import execution as execution_workflows
from ledgislate.services import withdrawals
from ledgislate.services.withdrawals import (CaseImpact, HistoricalUse, LostSelection,
                                             WithdrawalPreview, WithdrawalReceipt)
from ledgislate.services.execution import WorkflowReceipt
from ledgislate.services.batches import Effect
from ledgislate.services.expectations import (GateBinding, QualificationBinding,
                                              bindings_from_json, case_fields)
from ledgislate.domain.revisions import gate_revisions
from ledgislate.domain.weights import (RULE, GateWeight, LatestExecution, case_weight_limit,
                                       gate_weight, latest_executions)
from ledgislate.domain.weight_limits import WeightLimitReport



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
    epoch: int | None
    required: bool
    selected: str | None
    outcome: str | None
    applicability: str
    satisfied_by: str
    ready: bool
    reasons: tuple[str, ...]
    revision: str | None
    consumes: tuple[str, ...]
    weight: GateWeight = field(default_factory=lambda: GateWeight(
        "unknown", None, RULE, "no_eligible_captured_measurements_or_authored_weight",
        None, None, (), (), (), "Weight is unknown: no captured or authored estimate was supplied."))
    runtime_present: bool = True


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
    candidate_epoch: int
    policy_epoch: int
    population_revision: str
    weight_limit: WeightLimitReport | None = None

    def gate(self, gate_id: str) -> GateSnapshot:
        for gate in self.gates:
            if gate.id == gate_id:
                return gate
        raise InvalidRequest(f"no gate {gate_id!r} in case {self.id}")

    def expected(self, gates) -> dict:
        """Detached granular preconditions for exact gates and consumed inputs.

        No fresh read occurs: these fields belong to this snapshot. The caller
        can add `revision=self.revision` to also require whole-case equality.
        """
        if isinstance(gates, (str, bytes)):
            raise InvalidRequest("expected takes a collection of exact gate IDs")
        names = tuple(gates)
        if not names or any(not isinstance(g, str) for g in names):
            raise InvalidRequest("expected binds at least one exact gate ID")
        if len(set(names)) != len(names):
            raise InvalidRequest("expected names a gate twice")
        rows = {}
        pending = list(names)
        while pending:
            name = pending.pop()
            if name in rows:
                continue
            gate = self.gate(name)
            if not gate.runtime_present or gate.epoch is None or gate.revision is None:
                raise InvalidRequest(f"gate {name!r} has no runtime row to bind")
            rows[name] = {"epoch": gate.epoch, "revision": gate.revision}
            pending.extend(gate.consumes)
        return {"candidate_id": self.candidate.id, "candidate_epoch": self.candidate_epoch,
                "policy_revision": self.policy, "policy_epoch": self.policy_epoch,
                "population_revision": self.population_revision,
                "gates": {name: rows[name] for name in sorted(rows)}}


@dataclass(frozen=True, slots=True)
class Readiness:
    """A named case's readiness if the previewed request were applied now."""

    qualification: str
    ready: bool
    not_ready: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Preview:
    fingerprint: str
    effects: tuple[Effect, ...]
    readiness: tuple[Readiness, ...] = ()


@dataclass(frozen=True, slots=True)
class Receipt:
    request_id: str
    state: str  # published, or replayed for an already-applied request
    generation: str
    sequence: int
    fingerprint: str
    effects: tuple[Effect, ...]
    bindings: tuple[QualificationBinding, ...] = ()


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
        # From the case index, without decoding each case (30.08).
        rows = self._book().summaries(context, archived=archived)
        return tuple(CaseSummary(r["id"], r["context"], r["state"], r["archived"], r["current"],
                                 r["profile"]) for r in rows)

    def qualification(self, qualification_id: str) -> "Qualification":
        case_id = parse_id(qualification_id, "qualification")
        self._book().get(case_id)  # Exists now; each query reads afresh.
        return Qualification(self, case_id)

    def capture_message(self, text: str, *, max_bytes: int | None = None) -> EvidenceHandle:
        """Stage message evidence now (a visible write) and return its handle.

        `max_bytes` overrides the configured capture limit under the
        operator's ceiling (27.01), as `--max-bytes` does.
        """
        return _handle(self._engine.capture_evidence(self._root, "message", text,
                                                     max_bytes=max_bytes))

    def capture_file(self, path: str, *, max_bytes: int | None = None) -> EvidenceHandle:
        if not isinstance(path, str) or not os.path.isabs(path):
            raise InvalidRequest("capture_file takes an absolute path")
        return _handle(self._engine.capture_evidence(self._root, "file", path,
                                                     max_bytes=max_bytes))

    def stage(self, *, files=(), messages=(), ttl: int = 3600,
              max_bytes: int | None = None) -> tuple[EvidenceHandle, ...]:
        """Capture evidence now and pin it for `ttl` seconds (a visible write)."""
        handles = tuple(self.capture_file(os.fspath(f), max_bytes=max_bytes)
                        for f in files) + tuple(
            self.capture_message(m, max_bytes=max_bytes) for m in messages)
        if type(ttl) is not int or ttl <= 0:
            raise InvalidRequest("ttl is a positive number of seconds")
        token = "stage:" + ",".join(h.capture for h in handles)
        self._engine.pin(self._root, token, tuple(h.capture for h in handles),
                         self._engine.now() + ttl)
        return handles

    def batch(self, *, request_id: str, expected: dict[str, int | dict] | None = None) -> "Batch":
        return Batch(self, request_id, dict(expected or {}))

    def preview_withdrawal(self, capture: str, *, reason: str) -> WithdrawalPreview:
        """What withdrawing one capture would change in every case citing it; no write."""
        return withdrawals.preview(self._engine, self._root, capture, reason)

    def withdraw(self, capture: str, *, reason: str, request_id: str,
                 expected_preview: str | None = None,
                 expected: dict[str, int] | None = None) -> WithdrawalReceipt:
        """Withdraw evidence permanently; needs the reviewed fingerprint or revisions.

        The same request ID repeats as a replay of the original receipt; reusing
        it for another capture or reason conflicts.
        """
        return withdrawals.receipt_from_json(withdrawals.apply(
            self._engine, self._root, capture, reason, request_id=request_id,
            expected_preview=expected_preview, expected=expected))


class Qualification:
    """One case: fresh queries and explicit recoverable execution workflows."""

    __slots__ = ("_ledger", "id")

    def __init__(self, ledger: Ledger, case_id: TypedID):
        object.__setattr__(self, "_ledger", ledger)
        object.__setattr__(self, "id", str(case_id))

    def __setattr__(self, name, value):
        raise AttributeError("a Qualification handle is immutable")

    def _workflow(self, operation, *args, **kwargs) -> WorkflowReceipt:
        data = operation(self._ledger._engine, self._ledger._root,
                         parse_id(self.id, "qualification"), *args, **kwargs)
        return WorkflowReceipt(json.dumps(data, sort_keys=True, ensure_ascii=True))

    def close(self, *, reason: str, request_id: str, accept_failure=()) -> WorkflowReceipt:
        """Close this case without an action, recording when, as `close` does (27.06).

        Retention ages its evidence from the recorded time. Failed required
        gates stay unresolved, holding their evidence, unless named in
        `accept_failure`. The same request ID replays the original closure.
        """
        import hashlib
        from ledgislate.services import closing
        if not isinstance(request_id, str) or not request_id.strip():
            raise InvalidRequest("request_id is a nonblank string")
        operation = TypedID("operation", hashlib.sha256(request_id.encode()).hexdigest()[:32])
        return self._workflow(closing.close, reason=reason, accept_failure=tuple(accept_failure),
                              operation_id=operation, request=request_id)

    def start_attempt(self, gate: str, *, request_id: str, environment=(),
                      report_plan: dict | None = None) -> WorkflowReceipt:
        """Issue the original ticket, optionally freezing an independent case plan."""
        return self._workflow(execution_workflows.start, gate, request_id=request_id,
                              environment=tuple(environment), plan=report_plan)

    def attempt(self, ticket: str) -> WorkflowReceipt:
        """Inspect recorded facts only; never execute or reinterpret evidence."""
        return self._workflow(execution_workflows.inspect_attempt, parse_id(ticket, "ticket"))

    def run(self, ticket: str, command, *, request_id: str, destination=None,
            workspace=None, require_immutable=True, capture_policy=None,
            environment=None, auto_select=False) -> WorkflowReceipt:
        """Explicitly capture and evaluate once; auto-selection is policy-gated."""
        return self._workflow(execution_workflows.run, parse_id(ticket, "ticket"), command,
            request_id=request_id, destination=None if destination is None else os.fspath(destination),
            workspace=None if workspace is None else os.fspath(workspace),
            require_immutable=require_immutable, capture_policy=capture_policy,
            environment=environment, auto_select=auto_select)

    def import_report(self, ticket: str, path: str, *, request_id: str,
                      actor="script", auto_select=False,
                      max_bytes: int | None = None) -> WorkflowReceipt:
        """Capture and validate the original report; imported provenance stays imported."""
        if not isinstance(path, (str, os.PathLike)) or not os.path.isabs(path):
            raise InvalidRequest("import_report takes an absolute report path")
        return self._workflow(execution_workflows.import_report, parse_id(ticket, "ticket"),
            os.fspath(path), request_id=request_id, actor=actor, auto_select=auto_select,
            max_bytes=max_bytes)

    def evaluate_result(self, ticket: str, *, source: str, source_id: str,
                        request_id: str, auto_select=False) -> WorkflowReceipt:
        """Interpret one retained observation; never rerun its command or reimport its file."""
        return self._workflow(execution_workflows.evaluate, parse_id(ticket, "ticket"),
            source=source, source_id=source_id, request_id=request_id, auto_select=auto_select)

    def select_result(self, result: str, *, request_id: str,
                      expected_revision: int) -> WorkflowReceipt:
        """Choose an exact result, preserving epoch and later-failure guards."""
        return self._workflow(execution_workflows.select, result, request_id=request_id,
                              expected_revision=expected_revision)

    def snapshot(self) -> Snapshot:
        ledger = self._ledger
        book, generation = ledger._engine.load_cases_snapshot(ledger._root)
        case_id = parse_id(self.id, "qualification")
        case = book.get(case_id)
        captures = tuple(sorted({e.capture for row in case.evidence for e in row.evidence}))
        statuses = ledger._engine.evidence_status(ledger._root, captures)
        assessment = assess(book, case_id, now=ledger._engine.now(), evidence=statuses)
        q = case.qualification
        rows = {a.gate: a for a in assessment.gates}
        revisions = gate_revisions(case)
        runtime = {gate.id: gate for gate in q.gates}
        gates = tuple(GateSnapshot(
            row.gate, runtime[row.gate].epoch if row.gate in runtime else None,
            row.required, runtime[row.gate].selected if row.gate in runtime else None,
            row.outcome, row.applicability, row.satisfied_by, row.ready, tuple(row.reasons),
            revisions.get(row.gate),
            tuple(edge.prerequisite for edge in q.policy.graph.edges
                  if edge.dependent == row.gate and edge.kind == "consumes"),
            gate_weight(case, row.gate), row.gate in runtime)
            for row in assessment.gates)
        clearing = {g.id: g.selected for g in q.gates
                    if rows[g.id].satisfied_by == "passed" and g.selected is not None}
        provenance = {row.result_id: row for row in case.evidence}
        results = tuple(ResultSnapshot(
            r.id, r.gate_id, r.epoch, r.outcome, r.candidate_id,
            provenance[r.id].origin.kind if r.id in provenance else "unknown",
            tuple(EvidenceHandle(e.capture, e.kind, statuses.get(e.capture, e.availability))
                  for e in provenance[r.id].evidence) if r.id in provenance else (),
            clearing.get(r.gate_id) == r.id) for r in q.results)
        candidate = CandidateHandle(q.candidate.id, q.candidate.content_id,
                                    q.candidate.complete, tuple(q.candidate.unknown_inputs))
        fields = case_fields(case)
        return Snapshot(self.id, case.context, case.state, q.revision, q.policy_id,
                        assessment.ready, candidate, gates, results,
                        generation,
                        fields["candidate_epoch"], fields["policy_epoch"],
                        fields["population_revision"], case_weight_limit(case))

    def history(self) -> tuple[Event, ...]:
        ledger = self._ledger
        case = ledger._book().get(parse_id(self.id, "qualification"))
        events = withdrawals.with_withdrawals(history(case), case,
                                              ledger._engine.withdrawals(ledger._root))
        return tuple(Event(e.kind, e.subject, tuple(e.facts), e.basis, e.revision)
                     for e in events)

    def history_page(self, *, offset: int = 0, limit: int = 50, kinds: tuple[str, ...] = ()
                     ) -> tuple[tuple[Event, ...], int]:
        """One page of `history()` and the number of events it pages through (31.03).

        A schema-2 case reads only the rows the page shows; otherwise the page
        is a slice of the whole history. `kinds` keeps only those event kinds.
        """
        if type(offset) is not int or type(limit) is not int or offset < 0 or limit < 1:
            raise InvalidRequest("offset is nonnegative and limit is positive")
        ledger = self._ledger
        book = ledger._book()
        case_id = parse_id(self.id, "qualification")
        withdrawals_of = ledger._engine.withdrawals(ledger._root)
        paged = ledger._engine.history_page(book, case_id, book.view(case_id), withdrawals_of,
                                            offset=offset, limit=limit, kinds=tuple(kinds))
        if paged is not None:
            events, _, found = paged
        else:
            case = book.get(case_id)
            every = [e for e in withdrawals.with_withdrawals(history(case), case, withdrawals_of)
                     if not kinds or e.kind in kinds]
            events, found = every[offset:offset + limit], len(every)
        return tuple(Event(e.kind, e.subject, tuple(e.facts), e.basis, e.revision)
                     for e in events), found

    def weight(self, gate_id: str, *, environment_id: str | None = None) -> GateWeight:
        """Read one gate's cost and provenance, optionally selecting a reported cohort.

        This query never executes a gate or changes a selection. Durations from
        different declared environments and invocations are reported separately.
        """
        case = self._ledger._book().get(parse_id(self.id, "qualification"))
        return gate_weight(case, gate_id, environment_id=environment_id)

    def weight_limit(self) -> WeightLimitReport:
        """Inspect the entire required population, without a runtime weight filter."""
        case = self._ledger._book().get(parse_id(self.id, "qualification"))
        return case_weight_limit(case)

    def latest_executions(self) -> tuple[LatestExecution, ...]:
        """The newest timed capture of each gate checked by `weight_limit()`.

        These observations explain, but never replace, the derived estimates;
        the CLI reports the same rows as `latest_executions`.
        """
        case = self._ledger._book().get(parse_id(self.id, "qualification"))
        return latest_executions(case, case_weight_limit(case))

    def evidence(self) -> tuple[EvidenceHandle, ...]:
        return tuple(handle for result in self.snapshot().results for handle in result.evidence)


def _handle(ref: EvidenceRef) -> EvidenceHandle:
    return EvidenceHandle(ref.capture, ref.kind, ref.availability)


class Batch:
    """A proposal of exact operations, previewed and applied as one request.

    The builder writes the same schema-1 JSON request the `apply` command
    accepts and validates it with the same parser, so a batch built here and
    the equivalent JSON file are the same request. Operations apply in order
    inside one publication: if any fails, none is published. `expected` binds
    each named case to the revision the script inspected.
    """

    __slots__ = ("_ledger", "_request", "_expected", "_operations", "_touched")

    def __init__(self, ledger: Ledger, request_id: str, expected: dict[str, int | dict]):
        if not isinstance(request_id, str) or not request_id.strip():
            raise InvalidRequest("a batch has a nonblank request_id")
        self._ledger, self._request = ledger, request_id
        self._expected = deepcopy(expected)
        self._operations: list[dict] = []
        self._touched: set[str] = set()

    def reset(self, *, qualification: str, gates, reason: str,
              expected_epochs: dict[str, int] | None = None) -> "Batch":
        row = {"op": "reset", "qualification": qualification, "gates": list(gates),
               "reason": reason}
        if expected_epochs:
            row["expected_epochs"] = dict(expected_epochs)
        return self._add(row)

    def adopt(self, *, qualification: str, predecessor: str, gates=None) -> "Batch":
        """Carry the predecessor's current selections into its successor case (23.02).

        `predecessor` must be the case the successor names as its origin; each
        gate is reported as adopted, stale, missing or kept in the effects.
        """
        row = {"op": "adopt", "qualification": qualification, "from": predecessor}
        if gates is not None:
            row["gates"] = list(gates)
        return self._add(row)

    def finish(self, *, qualification: str, ticket: str, outcome: str, evidence=(),
               files=(), messages=(), actor: str = "script") -> "Batch":
        """Finish an existing ticket; refused if a reset moved its gate to a new epoch."""
        return self._add({"op": "finish", "qualification": qualification, "ticket": ticket,
                          "outcome": outcome, "actor": actor,
                          "evidence": self._evidence(evidence, files, messages)})

    @staticmethod
    def _evidence(evidence, files, messages) -> list:
        handles = tuple(evidence)
        if any(not isinstance(h, EvidenceHandle) for h in handles):
            raise InvalidRequest("evidence is given as EvidenceHandle values")
        return ([{"capture": h.capture, "kind": h.kind, "availability": h.availability}
                 for h in handles] + [{"file": os.fspath(path)} for path in files]
                + [{"message": text} for text in messages])

    def record(self, *, qualification: str, gate: str, outcome: str,
               evidence=(), files=(), messages=(), actor: str = "script",
               imported_run: str | None = None, imported_epoch: int | None = None,
               imported_candidate: str | None = None
               ) -> "Batch":
        """Record an outcome with staged handles, or files and messages captured at apply.

        Files and messages are read and hashed by `preview` and captured, outside
        the publication lock, by `apply`; changed bytes conflict with a reviewed
        preview's fingerprint.

        An import preserves the report's original run, candidate and gate epoch.
        An omitted candidate stays unknown; it is never filled from current
        state, and imported evidence with unknown inputs cannot justify a pass.
        """
        row = {"op": "record", "qualification": qualification, "gate": gate,
               "outcome": outcome, "actor": actor,
               "evidence": self._evidence(evidence, files, messages)}
        if (imported_run is not None or imported_epoch is not None
                or imported_candidate is not None):
            row["import"] = {"run": imported_run, "epoch": imported_epoch}
            if imported_candidate is not None:
                row["import"]["candidate"] = imported_candidate
        return self._add(row)

    def _add(self, row: dict) -> "Batch":
        """Admit `row` through the protocol parser once, as the request's next operation.

        Each row is validated when it is added, exactly as parsing the request
        so far would validate it: the request ID, then the `expected` entry of a
        case the row touches first, then the row at its index. Earlier rows are
        never parsed again (30.04). While building, `expected` may name cases
        not touched yet, or miss some; the complete request is checked exactly
        when it is previewed or applied.
        """
        name = row["qualification"]
        fresh = name not in self._touched
        batches.admit_operation(self._request,
                                {name: self._expected.get(name, 0)} if fresh else {},
                                row, len(self._operations))
        self._operations.append(row)
        if fresh:
            self._touched.add(name)
        return self

    def request(self) -> dict:
        """The equivalent JSON request, for `ledgislate apply` or another language."""
        return batches.to_json(self._final())

    def _final(self) -> batches.BatchRequest:
        if not self._operations:
            raise InvalidRequest("a batch has at least one operation")
        # As in the JSON protocol, every touched case must be named in
        # `expected` with the revision the script inspected; nothing is bound
        # implicitly, so a retry is always the same request.
        return batches.parse_request(json.dumps({
            "schema": batches.SCHEMA, "request_id": self._request, "expected": self._expected,
            "operations": self._operations}).encode())

    def preview(self) -> Preview:
        return preview_request(self._ledger, self._final())

    def apply(self, *, expected_preview: str | None = None) -> Receipt:
        return apply_request(self._ledger, self._final(), expected_preview=expected_preview)


def preview_request(ledger: Ledger, request: batches.BatchRequest) -> Preview:
    effects, fingerprint, readiness = batches.preview(ledger._engine, ledger._root, request)
    return Preview(fingerprint, effects, tuple(Readiness(*row) for row in readiness))


def apply_request(ledger: Ledger, request: batches.BatchRequest, *,
                  expected_preview: str | None = None) -> Receipt:
    effects, fingerprint, publication = batches.apply(ledger._engine, ledger._root, request,
                                                      expected_preview=expected_preview)
    return Receipt(request.request_id, publication["state"], publication["generation"],
                   publication["sequence"], fingerprint, effects,
                   bindings_from_json(publication["receipt"]["bindings"]))


__all__ = ["Batch", "CandidateHandle", "CaseImpact", "CaseSummary", "Effect", "Event",
           "EvidenceHandle", "GateBinding", "GateSnapshot", "HistoricalUse", "Ledger",
           "LostSelection", "Preview", "Qualification", "QualificationBinding", "Readiness",
           "Receipt", "ResultSnapshot", "Snapshot", "WithdrawalPreview", "WithdrawalReceipt",
           "WorkflowReceipt"]
