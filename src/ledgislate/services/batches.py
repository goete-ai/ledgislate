"""Strict declarative batch requests, shared by the JSON protocol and the Python API.

A request is a schema-1 JSON object:

    {"schema": 1, "request_id": "...", "expected": {"qual_…": 7},
     "operations": [{"op": "reset", "qualification": "qual_…", "gates": ["unit"],
                     "reason": "...", "expected_epochs": {"unit": 0}},
                    {"op": "record", "qualification": "qual_…", "gate": "unit",
                     "outcome": "passed", "evidence": [{"capture": "cap_…",
                     "kind": "message"}], "actor": "script"}]}

Parsing rejects duplicate keys, unknown fields at every level, other schema
versions, lone surrogates, implicit scope (selectors, wildcards, `all`) and
duplicate targets within an operation. Every qualification an operation
touches must be named in `expected` with the revision the author inspected,
and nothing else may be. A request applies to the single state root it is
submitted to; there is no field for another root, so cross-root transactions
cannot be expressed. Selectors are resolved into exact IDs by a separate,
read-only step before a request is built.

Operations apply in order inside one publication; if any fails, nothing is
published. The canonical body is the request itself, so the same request
through the CLI or the API is the same operation and replays identically.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json

from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import TypedID, canonical_json, parse_id
from ledgislate.domain.provenance import origin_from_request
from ledgislate.domain.resets import apply_reset, preview_reset
from ledgislate.domain.results import EvidenceRef, record_result
from ledgislate.domain.tickets import issue_ticket

SCHEMA = 1
OUTCOMES = ("passed", "failed", "interrupted", "not_run")
EVIDENCE_KINDS = ("message", "file", "directory")
_FIELDS = {
    "request": ({"schema", "request_id", "expected", "operations"}, set()),
    "reset": ({"op", "qualification", "gates", "reason"}, {"expected_epochs"}),
    "record": ({"op", "qualification", "gate", "outcome"}, {"evidence", "actor", "import"}),
    "finish": ({"op", "qualification", "ticket", "outcome"}, {"evidence", "actor"}),
    "import": ({"run", "epoch"}, set()),
    "evidence": ({"capture", "kind"}, {"availability"}),
    "file": ({"file"}, set()),
    "message": ({"message"}, set()),
}
_WILDCARDS = set("*?[]")


@dataclass(frozen=True, slots=True)
class Operation:
    kind: str
    qualification: str
    fields: tuple[tuple[str, object], ...]


@dataclass(frozen=True, slots=True)
class BatchRequest:
    request_id: str
    expected: tuple[tuple[str, int], ...]
    operations: tuple[Operation, ...]


@dataclass(frozen=True, slots=True)
class Effect:
    operation: str
    qualification: str
    facts: tuple[tuple[str, str], ...]


def _pairs(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise InvalidRequest(f"duplicate key {key!r} in the request")
        seen[key] = value
    return seen


def _text(value, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidRequest(f"{where} is a nonblank string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidRequest(f"{where} is not valid Unicode text") from None
    return value


def _fields(value, kind: str, where: str) -> dict:
    if type(value) is not dict:
        raise InvalidRequest(f"{where} is an object")
    required, optional = _FIELDS[kind]
    unknown = set(value) - required - optional
    if unknown:
        raise InvalidRequest(f"{where} has unknown field {sorted(unknown)[0]!r}")
    missing = required - set(value)
    if missing:
        raise InvalidRequest(f"{where} needs {sorted(missing)[0]!r}")
    return value


def _gate(value, where: str) -> str:
    gate = _text(value, where)
    if _WILDCARDS & set(gate) or gate in ("all", "ALL"):
        raise InvalidRequest(f"{where} must be an exact gate ID; resolve selectors first")
    return gate


def _int_map(value, where: str) -> tuple[tuple[str, int], ...]:
    if type(value) is not dict:
        raise InvalidRequest(f"{where} maps names to integers")
    for key, number in value.items():
        _text(key, f"{where} key")
        if type(number) is not int or number < 0:
            raise InvalidRequest(f"{where}[{key!r}] is a nonnegative integer")
    return tuple(sorted(value.items()))


def parse_request(raw: bytes) -> BatchRequest:
    """Validate one request's structure; state-dependent checks happen at preview/apply."""
    if not isinstance(raw, (bytes, bytearray)):
        raise InvalidRequest("a request is UTF-8 JSON bytes")
    try:
        data = json.loads(bytes(raw).decode("utf-8"), object_pairs_hook=_pairs)
    except UnicodeDecodeError:
        raise InvalidRequest("the request is not UTF-8") from None
    except ValueError as error:
        if isinstance(error, InvalidRequest):
            raise
        raise InvalidRequest(f"the request is not valid JSON: {error}") from None
    if type(data) is dict and "schema" in data and data["schema"] != SCHEMA:
        raise InvalidRequest(f"unsupported request schema {data['schema']!r}; this "
                             f"version accepts schema {SCHEMA}")
    _fields(data, "request", "the request")
    request_id = _text(data["request_id"], "request_id")
    expected = _int_map(data["expected"], "expected")
    for name, _ in expected:
        parse_id(name, "qualification")
    if type(data["operations"]) is not list:
        raise InvalidRequest("operations is a list")
    if not data["operations"]:
        raise InvalidRequest("operations is empty; a request has at least one operation")
    operations = []
    touched = set()
    for index, raw_op in enumerate(data["operations"]):
        where = f"operations[{index}]"
        if type(raw_op) is not dict or raw_op.get("op") not in ("reset", "record", "finish"):
            raise InvalidRequest(f"{where}.op is 'reset', 'record' or 'finish'")
        op = _fields(raw_op, raw_op["op"], where)
        qualification = str(parse_id(_text(op["qualification"], f"{where}.qualification"),
                                     "qualification"))
        touched.add(qualification)
        if op["op"] == "reset":
            if type(op["gates"]) is not list or not op["gates"]:
                raise InvalidRequest(f"{where}.gates lists exact gate IDs")
            gates = tuple(_gate(g, f"{where}.gates[{i}]") for i, g in enumerate(op["gates"]))
            if len(set(gates)) != len(gates):
                raise InvalidRequest(f"{where}.gates names a gate twice")
            epochs = _int_map(op.get("expected_epochs", {}), f"{where}.expected_epochs")
            if set(dict(epochs)) - set(gates):
                raise InvalidRequest(f"{where}.expected_epochs names a gate it does not reset")
            fields = (("gates", gates), ("reason", _text(op["reason"], f"{where}.reason")),
                      ("expected_epochs", epochs))
        else:
            if op["outcome"] not in OUTCOMES:
                raise InvalidRequest(f"{where}.outcome is one of {', '.join(OUTCOMES)}")
            evidence = op.get("evidence", [])
            if type(evidence) is not list:
                raise InvalidRequest(f"{where}.evidence is a list")
            refs = []
            for i, item in enumerate(evidence):
                place = f"{where}.evidence[{i}]"
                if type(item) is dict and "file" in item:
                    item = _fields(item, "file", place)
                    path = _text(item["file"], f"{place}.file")
                    if not path.startswith("/"):
                        raise InvalidRequest(f"{place}.file is an absolute path")
                    refs.append(("file", path))
                elif type(item) is dict and "message" in item:
                    item = _fields(item, "message", place)
                    refs.append(("message", _text(item["message"], f"{place}.message")))
                else:
                    item = _fields(item, "evidence", place)
                    capture = str(parse_id(_text(item["capture"], "capture"), "capture"))
                    if item["kind"] not in EVIDENCE_KINDS:
                        raise InvalidRequest(f"{place}.kind is one of "
                                             f"{', '.join(EVIDENCE_KINDS)}")
                    refs.append(("capture", capture, item["kind"],
                                 item.get("availability", "owned_original")))
            named = [r[1] for r in refs if r[0] != "message"]
            if len(set(named)) != len(named):
                raise InvalidRequest(f"{where}.evidence names a capture or file twice")
            common = (("outcome", op["outcome"]),
                      ("actor", _text(op.get("actor", "script"), f"{where}.actor")),
                      ("evidence", tuple(refs)))
            if op["op"] == "finish":
                ticket = str(parse_id(_text(op["ticket"], f"{where}.ticket"), "ticket"))
                fields = (("ticket", ticket),) + common
            else:
                imported = None
                if "import" in op:
                    item = _fields(op["import"], "import", f"{where}.import")
                    if type(item["epoch"]) is not int or item["epoch"] < 0:
                        raise InvalidRequest(f"{where}.import.epoch is a nonnegative integer")
                    imported = (_text(item["run"], f"{where}.import.run"), item["epoch"])
                fields = (("gate", _gate(op["gate"], f"{where}.gate")),) + common + (
                    ("import", imported),)
        operations.append(Operation(op["op"], qualification, fields))
    named = {name for name, _ in expected}
    if touched - named:
        raise InvalidRequest(f"expected must name every affected qualification; missing "
                             f"{sorted(touched - named)[0]}")
    if named - touched:
        raise InvalidRequest(f"expected names {sorted(named - touched)[0]}, which no "
                             "operation touches")
    return BatchRequest(request_id, expected, tuple(operations))


def to_json(request: BatchRequest) -> dict:
    operations = []
    for op in request.operations:
        f = dict(op.fields)
        if op.kind == "reset":
            row = {"op": "reset", "qualification": op.qualification, "gates": list(f["gates"]),
                   "reason": f["reason"]}
            if f["expected_epochs"]:
                row["expected_epochs"] = dict(f["expected_epochs"])
        elif op.kind == "finish":
            row = {"op": "finish", "qualification": op.qualification, "ticket": f["ticket"],
                   "outcome": f["outcome"], "actor": f["actor"],
                   "evidence": [_evidence_json(item) for item in f["evidence"]]}
        else:
            row = {"op": "record", "qualification": op.qualification, "gate": f["gate"],
                   "outcome": f["outcome"], "actor": f["actor"],
                   "evidence": [_evidence_json(item) for item in f["evidence"]]}
            if f["import"] is not None:
                row["import"] = {"run": f["import"][0], "epoch": f["import"][1]}
        operations.append(row)
    return {"schema": SCHEMA, "request_id": request.request_id,
            "expected": dict(request.expected), "operations": operations}


def _evidence_json(item) -> dict:
    if item[0] == "file":
        return {"file": item[1]}
    if item[0] == "message":
        return {"message": item[1]}
    return {"capture": item[1], "kind": item[2], "availability": item[3]}


def body(request: BatchRequest) -> bytes:
    return canonical_json(to_json(request))


def operation_id(request: BatchRequest) -> TypedID:
    return TypedID("operation", hashlib.sha256(
        f"batch:{request.request_id}".encode()).hexdigest()[:32])


def _derived(request: BatchRequest, index: int) -> str:
    return hashlib.sha256(f"{request.request_id}#{index}".encode()).hexdigest()


def change_for(request: BatchRequest, effects: list, evidence: dict | None = None):
    """The case-book change applying every operation in order; it fills `effects`.

    `evidence` maps each record operation's index to its resolved
    (EvidenceRef, digest) pairs; without it, only capture references resolve.
    """
    resolved = evidence or {}

    def change(book):
        effects.clear()
        reset_in_batch: dict[tuple[str, str], set[str]] = {}
        for name, revision in request.expected:
            actual = book.get(parse_id(name, "qualification")).qualification.revision
            if actual != revision:
                raise Conflict(f"case {name} is at revision {actual}, not {revision}")
        for index, op in enumerate(request.operations):
            case_id = parse_id(op.qualification, "qualification")
            fields = dict(op.fields)
            if op.kind == "reset":
                current = {g.id: g.epoch for g in book.get(case_id).qualification.gates}
                for gate, epoch in fields["expected_epochs"]:
                    if current.get(gate) != epoch:
                        raise Conflict(f"gate {gate} is at epoch {current.get(gate)}, not {epoch}")
                preview = preview_reset(book, case_id, fields["gates"], reason=fields["reason"])
                case = book.get(case_id)
                for gate in fields["gates"]:
                    earlier = {r.id for r in case.qualification.results if r.gate_id == gate}
                    reset_in_batch.setdefault((op.qualification, gate), set()).update(
                        item.capture for row in case.evidence if row.result_id in earlier
                        for item in row.evidence)
                book = apply_reset(book, case_id, preview, reason=fields["reason"],
                                   request_id=f"{request.request_id}#{index}")
                effects.append(Effect("reset", op.qualification, tuple(
                    (gate, f"{old}->{new}") for gate, old, new in preview.targets)))
            else:
                digest = _derived(request, index)
                case = book.get(case_id)
                if op.kind == "finish":
                    ticket = parse_id(fields["ticket"], "ticket")
                    issued = next((t for t in case.tickets if t.id == ticket), None)
                    if issued is None:
                        raise InvalidRequest(f"unknown ticket {ticket} for this case")
                    gate = issued.gate
                    epoch_now = next(g.epoch for g in case.qualification.gates if g.id == gate)
                    if issued.epoch != epoch_now:
                        # Anti-laundering: a pre-reset attempt never clears the new epoch.
                        raise Conflict(f"ticket {ticket} was issued for epoch {issued.epoch} of "
                                       f"{gate}, which is now at epoch {epoch_now}; issue a "
                                       "fresh ticket and run the check again")
                else:
                    gate = fields["gate"]
                    ticket = TypedID("ticket", digest[:32])
                    book = issue_ticket(book, case_id, gate, ticket_id=ticket,
                                        request=digest)[0]
                result_id = f"result:{digest[:32]}"
                pairs = resolved.get(index)
                if pairs is None:
                    pairs = tuple((EvidenceRef(item[1], item[2], item[3]), "")
                                  for item in fields["evidence"])
                key = (op.qualification, gate)
                stale = reset_in_batch.get(key, set()) & {ref.capture for ref, _ in pairs}
                if stale:
                    raise Conflict(f"evidence {sorted(stale)[0]} supported a result of {gate} "
                                   "before this request reset it; a reset cannot relabel an "
                                   "earlier run as new")
                epoch = next(t.epoch for t in book.get(case_id).tickets if t.id == ticket)
                imported = fields.get("import")
                if imported is not None and imported[1] != epoch:
                    raise Conflict(f"the imported run claims epoch {imported[1]} of {gate}, "
                                   f"which is at epoch {epoch}")
                origin = (origin_from_request({"kind": "imported_report", "actor": fields["actor"],
                                               "run": imported[0], "epoch": imported[1]})
                          if imported is not None else
                          origin_from_request({"kind": "manual_assertion",
                                               "actor": fields["actor"]}))
                book = record_result(book, case_id, ticket, result_id=result_id,
                                     outcome=fields["outcome"],
                                     evidence=tuple(ref for ref, _ in pairs), origin=origin)
                effects.append(Effect(op.kind, op.qualification, (
                    ("gate", gate), ("outcome", fields["outcome"]),
                    ("result", result_id), ("epoch", str(epoch)),
                    ("evidence", ",".join(d for _, d in pairs)))))
        return book
    return change


def fingerprint(request: BatchRequest, effects) -> str:
    data = canonical_json({"request": body(request).decode(),
                           "effects": [[e.operation, e.qualification, [list(f) for f in e.facts]]
                                       for e in effects]})
    return "sha256:" + hashlib.sha256(data).hexdigest()


def recorded_effects(request: BatchRequest, book, ledger, root) -> tuple[Effect, ...]:
    """The effects a published request had, rebuilt from what it recorded."""
    effects = []
    for index, op in enumerate(request.operations):
        case = book.get(parse_id(op.qualification, "qualification"))
        q = case.qualification
        if op.kind == "reset":
            row = next(r for r in case.reset_requests if r[0] == f"{request.request_id}#{index}")
            event = next((e for e in q.reset_events if str(e.revision) == row[2]), None)
            effects.append(Effect("reset", op.qualification, () if event is None else tuple(
                (gate, f"{epoch - 1}->{epoch}") for gate, epoch in event.epochs)))
        else:
            result_id = f"result:{_derived(request, index)[:32]}"
            result = next(r for r in q.results if r.id == result_id)
            row = next((r for r in case.evidence if r.result_id == result_id), None)
            digests = [ledger.evidence_object(root, item.capture)
                       for item in (row.evidence if row else ())]
            effects.append(Effect(op.kind, op.qualification, (
                ("gate", result.gate_id), ("outcome", result.outcome), ("result", result.id),
                ("epoch", str(result.epoch)), ("evidence", ",".join(digests)))))
    return tuple(effects)


def _captures(request: BatchRequest) -> tuple[str, ...]:
    return tuple(item[1] for op in request.operations if op.kind in ("record", "finish")
                 for item in dict(op.fields)["evidence"] if item[0] == "capture")


def _check_references(ledger, root, request: BatchRequest) -> dict[str, str]:
    """Every referenced capture must exist and be usable; returns current statuses."""
    from ledgislate.domain.results import USABLE
    statuses = ledger.evidence_status(root, _captures(request))
    for capture, state in statuses.items():
        if state not in USABLE:
            raise InvalidRequest(f"evidence {capture} is {state}; the request cannot use it")
    return statuses


def _digest_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _resolve(ledger, root, request: BatchRequest, *, capture: bool) -> dict:
    """Resolve inline evidence: hash it (preview) or capture it (apply), outside any lock."""
    resolved = {}
    for index, op in enumerate(request.operations):
        if op.kind not in ("record", "finish"):
            continue
        pairs = []
        for item in dict(op.fields)["evidence"]:
            if item[0] == "capture":
                pairs.append((EvidenceRef(item[1], item[2], item[3]),
                              ledger.evidence_object(root, item[1])))
            elif capture:
                ref = ledger.capture_evidence(root, item[0], item[1])
                pairs.append((ref, ledger.evidence_object(root, ref.capture)))
            else:
                data = (item[1].encode("utf-8") if item[0] == "message"
                        else ledger.read_path(item[1]))
                pairs.append((EvidenceRef(f"preview:{index}", item[0], "owned_original"),
                              _digest_bytes(data)))
        resolved[index] = tuple(pairs)
    return resolved


def _readiness(book, request: BatchRequest, statuses: dict) -> tuple[tuple[str, bool, tuple], ...]:
    from ledgislate.domain.readiness import assess
    rows = []
    for name, _ in request.expected:
        result = assess(book, parse_id(name, "qualification"), now=0, evidence=statuses)
        rows.append((name, result.ready, tuple(g.gate for g in result.gates if not g.ready)))
    return tuple(rows)


def preview(ledger, root, request: BatchRequest
            ) -> tuple[tuple[Effect, ...], str, tuple[tuple[str, bool, tuple], ...]]:
    """Validate the whole request against current state; nothing is written.

    Inline files are read and hashed, not captured, so preview is no
    reservation: changed bytes or revisions later conflict with its fingerprint.
    Returns (effects, fingerprint, resulting readiness of each named case).
    """
    statuses = _check_references(ledger, root, request)
    resolved = _resolve(ledger, root, request, capture=False)
    effects: list = []
    book = ledger.load_cases(root)
    existing = tuple(sorted({e.capture for case in book.cases for row in case.evidence
                             for e in row.evidence}))
    statuses = {**ledger.evidence_status(root, existing), **statuses}
    after = change_for(request, effects, resolved)(book)
    return tuple(effects), fingerprint(request, effects), _readiness(after, request, statuses)


def apply(ledger, root, request: BatchRequest, *, expected_preview: str | None = None
          ) -> tuple[tuple[Effect, ...], str, dict]:
    """Publish once through the Ledger port; returns (effects, fingerprint, publication).

    Inline evidence is captured before the publication lock is taken; only the
    final validation and publication run under it. An identical retry does not
    run the change again: its effects are rebuilt from what was recorded.
    """
    book = ledger.load_cases(root)
    replay = any(r.id == f"result:{_derived(request, i)[:32]}"
                 for i, op in enumerate(request.operations) if op.kind in ("record", "finish")
                 for case in book.cases for r in case.qualification.results)
    _check_references(ledger, root, request)
    resolved = {} if replay else _resolve(ledger, root, request, capture=True)
    effects: list = []
    change = change_for(request, effects, resolved)
    seen: dict = {}

    def checked(current):
        result = change(current)
        seen["fingerprint"] = fingerprint(request, effects)
        if expected_preview is not None and seen["fingerprint"] != expected_preview:
            raise Conflict("the batch's effects differ from the reviewed preview "
                           "(changed inputs, revisions or epochs)")
        return result

    book = ledger.transact(root, operation_id(request), body(request), checked)
    publication = ledger.publications[-1]
    if publication["state"] == "replayed":
        effects = list(recorded_effects(request, book, ledger, root))
        seen["fingerprint"] = fingerprint(request, effects)
    return tuple(effects), seen["fingerprint"], publication


def effects_json(effects) -> list:
    return [{"operation": e.operation, "qualification": e.qualification,
             "facts": [list(f) for f in e.facts]} for e in effects]


__all__ = ["BatchRequest", "Effect", "Operation", "SCHEMA", "apply", "body", "change_for",
           "effects_json", "fingerprint", "operation_id", "parse_request", "preview",
           "recorded_effects", "to_json"]
