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
    "record": ({"op", "qualification", "gate", "outcome"}, {"evidence", "actor"}),
    "evidence": ({"capture", "kind"}, {"availability"}),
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
        if type(raw_op) is not dict or raw_op.get("op") not in ("reset", "record"):
            raise InvalidRequest(f"{where}.op is 'reset' or 'record'")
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
                item = _fields(item, "evidence", f"{where}.evidence[{i}]")
                capture = str(parse_id(_text(item["capture"], "capture"), "capture"))
                if item["kind"] not in EVIDENCE_KINDS:
                    raise InvalidRequest(f"{where}.evidence[{i}].kind is one of "
                                         f"{', '.join(EVIDENCE_KINDS)}")
                refs.append((capture, item["kind"], item.get("availability", "owned_original")))
            if len({c for c, _, _ in refs}) != len(refs):
                raise InvalidRequest(f"{where}.evidence names a capture twice")
            fields = (("gate", _gate(op["gate"], f"{where}.gate")), ("outcome", op["outcome"]),
                      ("actor", _text(op.get("actor", "script"), f"{where}.actor")),
                      ("evidence", tuple(refs)))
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
        else:
            row = {"op": "record", "qualification": op.qualification, "gate": f["gate"],
                   "outcome": f["outcome"], "actor": f["actor"],
                   "evidence": [{"capture": c, "kind": k, "availability": a}
                                for c, k, a in f["evidence"]]}
        operations.append(row)
    return {"schema": SCHEMA, "request_id": request.request_id,
            "expected": dict(request.expected), "operations": operations}


def body(request: BatchRequest) -> bytes:
    return canonical_json(to_json(request))


def operation_id(request: BatchRequest) -> TypedID:
    return TypedID("operation", hashlib.sha256(
        f"batch:{request.request_id}".encode()).hexdigest()[:32])


def _derived(request: BatchRequest, index: int) -> str:
    return hashlib.sha256(f"{request.request_id}#{index}".encode()).hexdigest()


def change_for(request: BatchRequest, effects: list):
    """The case-book change applying every operation in order; it fills `effects`."""
    def change(book):
        effects.clear()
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
                book = apply_reset(book, case_id, preview, reason=fields["reason"],
                                   request_id=f"{request.request_id}#{index}")
                effects.append(Effect("reset", op.qualification, tuple(
                    (gate, f"{old}->{new}") for gate, old, new in preview.targets)))
            else:
                digest = _derived(request, index)
                ticket = TypedID("ticket", digest[:32])
                book = issue_ticket(book, case_id, fields["gate"], ticket_id=ticket,
                                    request=digest)[0]
                result_id = f"result:{digest[:32]}"
                refs = tuple(EvidenceRef(c, k, a) for c, k, a in fields["evidence"])
                book = record_result(book, case_id, ticket, result_id=result_id,
                                     outcome=fields["outcome"], evidence=refs,
                                     origin=origin_from_request({"kind": "manual_assertion",
                                                                 "actor": fields["actor"]}))
                epoch = next(t.epoch for t in book.get(case_id).tickets if t.id == ticket)
                effects.append(Effect("record", op.qualification, (
                    ("gate", fields["gate"]), ("outcome", fields["outcome"]),
                    ("result", result_id), ("epoch", str(epoch)))))
        return book
    return change


def fingerprint(request: BatchRequest, effects) -> str:
    data = canonical_json({"request": body(request).decode(),
                           "effects": [[e.operation, e.qualification, [list(f) for f in e.facts]]
                                       for e in effects]})
    return "sha256:" + hashlib.sha256(data).hexdigest()


def recorded_effects(request: BatchRequest, book) -> tuple[Effect, ...]:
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
            effects.append(Effect("record", op.qualification, (
                ("gate", result.gate_id), ("outcome", result.outcome), ("result", result.id),
                ("epoch", str(result.epoch)))))
    return tuple(effects)


def preview(ledger, root, request: BatchRequest) -> tuple[tuple[Effect, ...], str]:
    """Validate the whole request against current state; nothing is written."""
    effects: list = []
    change_for(request, effects)(ledger.load_cases(root))
    return tuple(effects), fingerprint(request, effects)


def apply(ledger, root, request: BatchRequest, *, expected_preview: str | None = None
          ) -> tuple[tuple[Effect, ...], str, dict]:
    """Publish once through the Ledger port; returns (effects, fingerprint, publication).

    An identical retry does not run the change again: its effects are rebuilt
    from what the first application recorded.
    """
    effects: list = []
    change = change_for(request, effects)
    seen: dict = {}

    def checked(book):
        result = change(book)
        seen["fingerprint"] = fingerprint(request, effects)
        if expected_preview is not None and seen["fingerprint"] != expected_preview:
            raise Conflict("the batch's effects differ from the reviewed preview")
        return result

    book = ledger.transact(root, operation_id(request), body(request), checked)
    publication = ledger.publications[-1]
    if publication["state"] == "replayed":
        effects = list(recorded_effects(request, book))
        seen["fingerprint"] = fingerprint(request, effects)
    return tuple(effects), seen["fingerprint"], publication


def effects_json(effects) -> list:
    return [{"operation": e.operation, "qualification": e.qualification,
             "facts": [list(f) for f in e.facts]} for e in effects]


__all__ = ["BatchRequest", "Effect", "Operation", "SCHEMA", "apply", "body", "change_for",
           "effects_json", "fingerprint", "operation_id", "parse_request", "preview",
           "recorded_effects", "to_json"]
