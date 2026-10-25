"""Opt-in execution/report workflows shared by public adapters.

Every phase uses the ledger publication port and an exact retry identity. The
runner owns process claiming; the workflow never repeats a process to repair a
receipt. Import retry owns the first captured bytes, not a mutable filename.
"""

from dataclasses import dataclass
import hashlib
import json

from ledgislate.domain.codec import encode
from ledgislate.domain.environments import EnvironmentDeclarations
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.executions import CapturePolicy, Command
from ledgislate.domain.identity import TypedID, canonical_json, parse_id
from ledgislate.domain.outcomes import prepare_evaluation, record_evaluation
from ledgislate.domain.provenance import Origin
from ledgislate.domain.readiness import assess
from ledgislate.domain.report_contract import MAX_BYTES, ReportPlan, ShardPlan, TestInstance
from ledgislate.domain.reports import ticket_report_binding
from ledgislate.domain.results import EvidenceRef, record_result, select_result
from ledgislate.domain.tickets import issue_ticket


@dataclass(frozen=True, slots=True)
class WorkflowReceipt:
    """An immutable machine receipt; document() returns a detached JSON object."""
    json: str

    def document(self) -> dict:
        return json.loads(self.json)


def _operation(request_id, phase):
    return TypedID("operation", hashlib.sha256(canonical_json(
        ["ledgislate.execution-workflow.v1", request_id, phase])).hexdigest()[:32])


def _body(kind, request_id, **args):
    if not isinstance(request_id, str) or not request_id.strip():
        raise InvalidRequest("a workflow needs a nonblank request_id")
    return canonical_json({"schema": 1, "workflow": kind, "request_id": request_id, **args})


def _found(ledger, root, request, phase):
    body = json.loads(request)
    found = ledger.lookup_request(root, _operation(body["request_id"], phase), request)
    if found is None:
        return None
    return {**found["receipt"], "publication": {k: found[k]
            for k in ("state", "generation", "sequence")}}


def _publish(ledger, root, request, phase, change, describe):
    prior = _found(ledger, root, request, phase)
    if prior is not None:
        return prior
    body, box = json.loads(request), {}

    def apply(book):
        updated = change(book)
        box.update({"schema": 1, "workflow": body["workflow"],
                    "request_id": body["request_id"], **describe(updated)})
        return updated

    ledger.transact(root, _operation(body["request_id"], phase), request, apply,
                    receipt=lambda: dict(box))
    published = ledger.publications[-1]
    if published["state"] == "replayed":
        return _found(ledger, root, request, phase)
    return {**box, "publication": dict(published)}


def _reserve(ledger, root, request):
    # Bind request identity before a process or a mutable report path is touched.
    return _publish(ledger, root, request, "reserve", lambda b: b,
                    lambda b: {"phase": "reserved"})


def _object(value, required, optional=()):
    if type(value) is not dict or not set(required) <= value.keys() or not value.keys() <= set(required) | set(optional):
        raise InvalidRequest("workflow document has missing or unknown fields")
    return value


def read_document(data: bytes) -> dict:
    """Strict JSON transport, before any report plan/environment is retained."""
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise InvalidRequest("workflow document has a duplicate key")
            result[key] = value
        return result
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        raise InvalidRequest("workflow JSON is at most 8 MiB of UTF-8 bytes")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=pairs)
        canonical_json(value)
    except (UnicodeError, ValueError, TypeError, RecursionError):
        raise InvalidRequest("workflow document is not valid canonical-compatible JSON") from None
    if type(value) is not dict:
        raise InvalidRequest("workflow document must be an object")
    return value


def report_plan(value, ticket_id):
    if value is None:
        return None
    value = _object(value, ("shards", "inventory_complete"), ("run_id",))
    if type(value["shards"]) is not list:
        raise InvalidRequest("report plan shards must be a list")
    shards = []
    for row in value["shards"]:
        row = _object(row, ("id", "expected"))
        if type(row["expected"]) is not list or any(type(i) is not list or len(i) != 2
                                                     for i in row["expected"]):
            raise InvalidRequest("expected instances are [matrix row, case ID] pairs")
        shards.append(ShardPlan(row["id"], tuple(TestInstance(*i) for i in row["expected"])))
    return ReportPlan(value.get("run_id", str(ticket_id)), tuple(shards), value["inventory_complete"])


def environment_declarations(value):
    value = _object(value, (), ("toolchain", "platform", "runner_flags", "services", "data", "redacted"))
    args = {}
    for key, rows in value.items():
        if key == "redacted":
            if type(rows) is not list:
                raise InvalidRequest("redacted environment names are a list")
            args[key] = tuple(rows)
        else:
            if type(rows) is not dict:
                raise InvalidRequest("environment declaration categories map names to nonsecret values")
            args[key] = tuple(rows.items())
    return EnvironmentDeclarations(**args)


def start(ledger, root, case_id, gate, *, request_id, environment=(), plan=None):
    ticket_id = TypedID("ticket", hashlib.sha256(
        f"ticket:{case_id}:{request_id}".encode()).hexdigest()[:32])
    plan = report_plan(plan, ticket_id)
    request = _body("attempt.start", request_id, qualification=str(case_id), gate=gate,
                    environment=[list(p) for p in environment], plan=encode(plan))
    return _publish(ledger, root, request, "complete", lambda book: issue_ticket(
        book, case_id, gate, ticket_id=ticket_id, request=request.decode(),
        environment=environment, report_plan=plan)[0], lambda book: ticket_details(
            next(t for t in book.get(case_id).tickets if t.id == ticket_id)))


def ticket_details(ticket):
    binding = ticket_report_binding(ticket)
    return {"qualification": ticket.qualification, "ticket": str(ticket.id),
            "gate": ticket.gate, "candidate": ticket.candidate, "epoch": ticket.epoch,
            "contract": ticket.contract,
            "report_plan": ticket.report_plan.document() if ticket.report_plan else None,
            "acceptance_rule": ("structured_report" if ticket.report_policy else
                                ticket.evidence_policy.execution if ticket.evidence_policy else None),
            "report_binding": None if binding is None else {key: getattr(binding, key)
                for key in ("ticket", "run", "qualification", "candidate", "gate", "epoch", "contract", "inputs", "plan")}}


def execution_details(run):
    return {"request": run.request, "state": run.state, "argv": list(run.command.argv),
            "cwd": run.command.cwd, "root": run.inputs.root, "executable": run.executable,
            "candidate": run.ticket.candidate, "epoch": run.ticket.epoch,
            "started_at": run.started_at, "ended_at": run.ended_at,
            "returncode": run.returncode, "signal": run.signal, "error": run.error,
            "termination_reason": run.termination_reason,
            "source_binding": run.source_binding, "consistency": run.inputs.consistency,
            "drift": list(run.drift), "output_capture": run.output_capture,
            "process_completeness": run.process_completeness,
            "environment_binding": encode(run.environment_binding),
            "environment_snapshot": encode(run.environment_snapshot),
            "stdout": encode(run.stdout), "stderr": encode(run.stderr),
            "observation": encode(run)}


def inspect_attempt(ledger, root, case_id, ticket_id):
    """Read recorded facts only; never materialize, validate imports or execute."""
    case = ledger.load_cases(root).get(case_id)
    ticket = next((t for t in case.tickets if t.id == ticket_id), None)
    if ticket is None:
        raise InvalidRequest("unknown ticket in this qualification")
    run = next((r for r in case.executions if r.ticket.id == ticket_id), None)
    evaluations = [e for e in case.evaluations if e.ticket == ticket_id]
    return {**ticket_details(ticket), "execution": execution_details(run) if run else None,
            "reports": [{"id": r.id, "capture": r.capture, "status": r.check.status,
                         "reasons": list(r.check.reasons), "origin": encode(r.origin)}
                        for r in case.reports if r.ticket == ticket_id],
            "evaluations": [{"id": e.id, "record": encode(e)} for e in evaluations],
            "results": [encode(r) for r in case.qualification.results
                        if r.id in {"result:" + e.id.split(":", 1)[1] for e in evaluations}]}


def _refs(ledger, root, case, ticket_id, source, source_id):
    if source == "execution":
        run = next((r for r in case.executions if r.ticket.id == ticket_id and r.request == source_id), None)
        if run is None:
            raise InvalidRequest("unknown ticket-bound execution")
        captures = tuple(o.capture_id for o in (run.stdout, run.stderr) if o and o.capture_id)
    elif source == "report":
        validation = next((r for r in case.reports if r.id == source_id and r.ticket == ticket_id), None)
        if validation is None:
            raise InvalidRequest("unknown ticket-bound report validation")
        captures = (validation.capture,)
    else:
        raise InvalidRequest("source must be execution or report")
    statuses = ledger.evidence_status(root, captures)
    return tuple(EvidenceRef(c, "file", statuses.get(c, "missing")) for c in captures)


def _evaluate(ledger, root, case_id, ticket_id, source, source_id, request, auto_select):
    recorded = _found(ledger, root, request, "evaluation")
    if recorded is None:
        case = ledger.load_cases(root).get(case_id)
        evidence = _refs(ledger, root, case, ticket_id, source, source_id)
        evaluation = prepare_evaluation(case, ticket_id, source, source_id, evidence)
        recorded = _publish(ledger, root, request, "evaluation",
            lambda book: record_evaluation(book, case_id, evaluation),
            lambda book: {"evaluation": evaluation.id})
    case = ledger.load_cases(root).get(case_id)
    evaluation = next(e for e in case.evaluations if e.id == recorded["evaluation"])
    result_id = "result:" + evaluation.id.split(":", 1)[1] if evaluation.outcome else None

    def record(book):
        case = book.get(case_id)
        # Captures/evaluations can finish after closure. A closed qualification
        # cannot acquire new results or clearance; its observation remains owned.
        if result_id is None or case.state != "open" or not any(
                g.id == next(t.gate for t in case.tickets if t.id == ticket_id)
                for g in case.qualification.gates):
            return book
        return record_result(book, case_id, ticket_id, result_id=result_id,
            outcome=evaluation.outcome, evidence=evaluation.evidence,
            origin=evaluation.origin, select=False,
            report_validation=source_id if source == "report" and any(
                e.availability == "owned_original" for e in evaluation.evidence) else None)

    result_receipt = _publish(ledger, root, request, "result", record,
        lambda book: {"result": result_id if any(r.id == result_id for r in
                      book.get(case_id).qualification.results) else None})
    result_id = result_receipt["result"]
    selection = {"selected": False, "reason": "automatic selection was not requested"}
    if auto_select and result_id and evaluation.outcome == "passed":
        selection = _choose(ledger, root, case_id, result_id, request,
                            expected_revision=None, automatic=True)
    elif evaluation.outcome != "passed":
        selection = {"selected": False, "reason": "no passing policy interpretation"}
    return {"evaluation": {"id": evaluation.id, "rule": evaluation.rule,
                           "outcome": evaluation.outcome, "reasons": list(evaluation.reasons)},
            "result": result_id, "selection": {k: v for k, v in selection.items()
                                                if k in ("selected", "reason", "ready")}}


def _choose(ledger, root, case_id, result_id, request, *, expected_revision, automatic):
    case = ledger.load_cases(root).get(case_id)
    statuses = ledger.evidence_status(root, tuple(sorted({e.capture for row in case.evidence for e in row.evidence})))
    decision = {}

    def change(book):
        current = book.get(case_id)
        result = next((r for r in current.qualification.results if r.id == result_id), None)
        if result is None:
            raise InvalidRequest("unknown result in this qualification")
        if automatic and not any(e.outcome == "passed" and e.rule is not None
                and result_id == "result:" + e.id.split(":", 1)[1] for e in current.evaluations):
            raise InvalidRequest("automatic clearance needs an explicit acceptance-rule evaluation")
        try:
            proposed = select_result(book, case_id, result.gate_id, result_id,
                expected_revision=current.qualification.revision if automatic else expected_revision)
            gate = next(g for g in assess(proposed, case_id, now=ledger.now(), evidence=statuses).gates
                        if g.gate == result.gate_id)
            if automatic and not gate.ready:
                decision.update(selected=False, ready=False,
                                reason="result is not current and admissible: " + "; ".join(gate.reasons))
                return book
        except Conflict as error:
            if not automatic:
                raise
            decision.update(selected=False, ready=False, reason=error.message)
            return book
        decision.update(selected=True, ready=gate.ready, reason="explicit policy-authorized selection" if automatic else "explicit result selection")
        return proposed

    return _publish(ledger, root, request, "selection", change,
                    lambda book: {"qualification": str(case_id), "result": result_id, **decision})


def select(ledger, root, case_id, result_id, *, request_id, expected_revision):
    if type(expected_revision) is not int or expected_revision < 0:
        raise InvalidRequest("result selection needs the inspected nonnegative qualification revision")
    request = _body("result.select", request_id, qualification=str(case_id),
                    result=result_id, expected_revision=expected_revision)
    prior = _found(ledger, root, request, "selection")
    return prior if prior else _choose(ledger, root, case_id, result_id, request,
                                      expected_revision=expected_revision, automatic=False)


def evaluate(ledger, root, case_id, ticket_id, *, source, source_id, request_id,
             auto_select=False):
    if type(auto_select) is not bool:
        raise InvalidRequest("auto_select must be a boolean")
    request = _body("result.evaluate", request_id, qualification=str(case_id), ticket=str(ticket_id),
                    source=source, source_id=source_id, auto_select=auto_select)
    prior = _found(ledger, root, request, "complete")
    if prior:
        return prior
    _reserve(ledger, root, request)
    details = _evaluate(ledger, root, case_id, ticket_id, source, source_id, request, auto_select)
    return _publish(ledger, root, request, "complete", lambda b: b,
                    lambda b: {"qualification": str(case_id), "ticket": str(ticket_id), **details})


def run(ledger, root, case_id, ticket_id, command, *, request_id, destination=None,
        workspace=None, require_immutable=True, capture_policy=None, environment=None,
        auto_select=False):
    if not isinstance(command, Command) or type(auto_select) is not bool:
        raise InvalidRequest("run needs an explicit Command and boolean auto_select")
    command.__post_init__()
    capture_policy = CapturePolicy() if capture_policy is None else capture_policy
    environment = EnvironmentDeclarations() if environment is None else environment
    if not isinstance(capture_policy, CapturePolicy) or not isinstance(environment, EnvironmentDeclarations):
        raise InvalidRequest("run needs typed capture limits and environment declarations")
    request = _body("run", request_id, qualification=str(case_id), ticket=str(ticket_id),
                    command=encode(command), destination=destination, workspace=workspace,
                    require_immutable=require_immutable, capture_policy=encode(capture_policy),
                    environment=encode(environment), auto_select=auto_select)
    prior = _found(ledger, root, request, "complete")
    if prior:
        return prior
    _reserve(ledger, root, request)
    observation = ledger.run_candidate(root, case_id, ticket_id, command,
        destination=destination, workspace=workspace, require_immutable=require_immutable,
        capture_policy=capture_policy, environment=environment)
    details = _evaluate(ledger, root, case_id, ticket_id, "execution", observation.request,
                        request, auto_select)
    return _publish(ledger, root, request, "complete", lambda b: b,
                    lambda b: {**ticket_details(observation.ticket),
                               "execution": execution_details(observation), **details})


def import_report(ledger, root, case_id, ticket_id, path, *, request_id,
                  actor="importer", auto_select=False, max_bytes=None):
    if type(auto_select) is not bool:
        raise InvalidRequest("auto_select must be a boolean")
    origin = Origin("imported_report", actor=actor)
    request = _body("import-report", request_id, qualification=str(case_id), ticket=str(ticket_id),
                    path=path, origin=encode(origin), auto_select=auto_select)
    prior = _found(ledger, root, request, "complete")
    if prior:
        return prior
    _reserve(ledger, root, request)
    captured = _found(ledger, root, request, "capture")
    if captured is None:
        # The size limit (27.01) governs only this capture, not the import's identity.
        ref = ledger.capture_report(root, path, max_bytes=max_bytes)
        hold = ledger.pin(root, "import:" + request_id + ":" + ref.capture,
                          (ref.capture,), ledger.now() + 3600)
        captured = _publish(ledger, root, request, "capture", lambda b: b,
                            lambda b: {"capture": ref.capture, "hold": hold})
        if captured["capture"] != ref.capture:
            ledger.unpin(root, hold)  # Losing prepublication capture is not this import.
    validation = ledger.validate_report(root, case_id, ticket_id, captured["capture"],
        operation=_operation(request_id, "report-validation"), origin=origin)
    details = _evaluate(ledger, root, case_id, ticket_id, "report", validation.id, request, auto_select)
    receipt = _publish(ledger, root, request, "complete", lambda b: b,
        lambda b: {"qualification": str(case_id), "ticket": str(ticket_id),
                   "report": {"id": validation.id, "capture": validation.capture,
                              "object_id": validation.object_id, "status": validation.check.status,
                              "reasons": list(validation.check.reasons), "origin": encode(validation.origin)},
                   **details})
    ledger.unpin(root, captured["hold"])
    return receipt
