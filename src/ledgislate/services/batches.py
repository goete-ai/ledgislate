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

from ledgislate.domain.errors import Conflict, InvalidRequest, LedgislateError
from ledgislate.domain.identity import TypedID, canonical_json, parse_id
from ledgislate.domain.provenance import origin_from_request
from ledgislate.domain.resets import apply_reset, preview_reset
from ledgislate.domain.results import EvidenceRef, record_result
from ledgislate.domain.tickets import issue_ticket
from ledgislate.domain.revisions import consumed_closure
from ledgislate.services.expectations import (ExpectedFields, binding, bindings_json,
                                              expected_fields, expected_json,
                                              parse_expected, validate_expected,
                                              validate_qualification_expected)

SCHEMA = 1
OUTCOMES = ("passed", "failed", "interrupted", "not_run")
EVIDENCE_KINDS = ("message", "file", "directory")
_FIELDS = {
    "request": ({"schema", "request_id", "expected", "operations"}, set()),
    "reset": ({"op", "qualification", "gates", "reason"}, {"expected_epochs"}),
    "record": ({"op", "qualification", "gate", "outcome"}, {"evidence", "actor", "import"}),
    "finish": ({"op", "qualification", "ticket", "outcome"}, {"evidence", "actor"}),
    "adopt": ({"op", "qualification", "from"}, {"gates"}),
    "import": ({"run", "epoch"}, {"candidate"}),
    "evidence": ({"capture", "kind"}, {"availability"}),
    "file": ({"file"}, set()),
    "message": ({"message"}, set()),
}
_WILDCARDS = set("*?")


@dataclass(frozen=True, slots=True)
class Operation:
    kind: str
    qualification: str
    fields: tuple[tuple[str, object], ...]


@dataclass(frozen=True, slots=True)
class BatchRequest:
    request_id: str
    expected: tuple[tuple[str, int | ExpectedFields], ...]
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
    # Canonical matrix instances contain brackets. Their existence is checked
    # against the captured runtime population, without expanding a definition.
    bracketed = "[" in gate or "]" in gate
    matrix = (gate.count("[") == gate.count("]") == 1 and gate.endswith("]")
              and "=" in gate.split("[", 1)[1]) if bracketed else True
    if _WILDCARDS & set(gate) or gate in ("all", "ALL") or not matrix:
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


def parse_operation(raw_op, index: int) -> Operation:
    """Validate one operation of a request, as `operations[index]` (30.04).

    `parse_request` admits every operation with this, and the Python batch
    builder admits each new operation with it once, so both refuse exactly
    the same rows with the same errors.
    """
    where = f"operations[{index}]"
    if type(raw_op) is not dict or raw_op.get("op") not in ("reset", "record", "finish",
                                                             "adopt"):
        raise InvalidRequest(f"{where}.op is 'reset', 'record', 'finish' or 'adopt'")
    op = _fields(raw_op, raw_op["op"], where)
    qualification = str(parse_id(_text(op["qualification"], f"{where}.qualification"),
                                 "qualification"))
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
    elif op["op"] == "adopt":
        # 23.02: carry the named predecessor's current selections forward.
        source = str(parse_id(_text(op["from"], f"{where}.from"), "qualification"))
        if source == qualification:
            raise InvalidRequest(f"{where}.from names the case's predecessor")
        gates = None
        if "gates" in op:
            if type(op["gates"]) is not list or not op["gates"]:
                raise InvalidRequest(f"{where}.gates lists exact gate IDs")
            gates = tuple(_gate(g, f"{where}.gates[{i}]") for i, g in enumerate(op["gates"]))
            if len(set(gates)) != len(gates):
                raise InvalidRequest(f"{where}.gates names a gate twice")
        fields = (("from", source), ("gates", gates))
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
                # Absence is meaningful: retain legacy request bodies and
                # never substitute the current candidate for unknown claims.
                if "candidate" in item:
                    imported += (_text(item["candidate"], f"{where}.import.candidate"),)
            fields = (("gate", _gate(op["gate"], f"{where}.gate")),) + common + (
                ("import", imported),)
    return Operation(op["op"], qualification, fields)


def admit_operation(request_id, expected: dict, row: dict, index: int) -> Operation:
    """Admit one more operation as parsing the request so far would (30.04).

    `expected` holds the entry of the case `row` touches first, or nothing
    when an earlier operation already touched it. The request ID, that entry
    and the row are checked in the order `parse_request` checks them, after a
    JSON round trip that gives them the types a request file has, so the
    batch builder refuses exactly what a request of the same rows would.
    """
    data = json.loads(json.dumps({"expected": expected, "operation": row}),
                      object_pairs_hook=_pairs)
    _text(request_id, "request_id")
    for name, value in data["expected"].items():
        parse_id(name, "qualification")
        parse_expected(value, f"expected[{name!r}]")
    return parse_operation(data["operation"], index)


def parse_request(raw: bytes) -> BatchRequest:
    """Validate one request's structure; state-dependent checks happen at preview/apply."""
    if not isinstance(raw, (bytes, bytearray)):
        raise InvalidRequest("a request is UTF-8 JSON bytes")
    try:
        data = json.loads(bytes(raw).decode("utf-8"), object_pairs_hook=_pairs)
    except UnicodeDecodeError:
        raise InvalidRequest("the request is not UTF-8") from None
    except RecursionError:
        raise InvalidRequest("the request is nested too deeply") from None
    except ValueError as error:
        if isinstance(error, InvalidRequest):
            raise
        raise InvalidRequest(f"the request is not valid JSON: {error}") from None
    if type(data) is dict and "schema" in data and (
            type(data["schema"]) is not int or data["schema"] != SCHEMA):
        raise InvalidRequest(f"unsupported request schema {data['schema']!r}; this "
                             f"version accepts schema {SCHEMA}")
    _fields(data, "request", "the request")
    request_id = _text(data["request_id"], "request_id")
    if type(data["expected"]) is not dict:
        raise InvalidRequest("expected maps qualifications to revisions or expected fields")
    expected = []
    for name, value in data["expected"].items():
        parse_id(name, "qualification")
        expected.append((name, parse_expected(value, f"expected[{name!r}]")))
    expected = tuple(sorted(expected))
    if type(data["operations"]) is not list:
        raise InvalidRequest("operations is a list")
    if not data["operations"]:
        raise InvalidRequest("operations is empty; a request has at least one operation")
    operations = []
    touched = set()
    for index, raw_op in enumerate(data["operations"]):
        operation = parse_operation(raw_op, index)
        touched.add(operation.qualification)
        operations.append(operation)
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
        elif op.kind == "adopt":
            row = {"op": "adopt", "qualification": op.qualification, "from": f["from"]}
            if f["gates"] is not None:
                row["gates"] = list(f["gates"])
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
                if len(f["import"]) == 3:
                    row["import"]["candidate"] = f["import"][2]
        operations.append(row)
    return {"schema": SCHEMA, "request_id": request.request_id,
            "expected": {name: expected_json(value) for name, value in request.expected},
            "operations": operations}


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


def _read_sets(request: BatchRequest, book) -> dict[str, set[str]]:
    """Resolve exact targets and any consumed-result inputs before mutations."""
    read_sets = {name: set() for name, _ in request.expected}
    for op in request.operations:
        case = book.get(parse_id(op.qualification, "qualification"))
        fields = dict(op.fields)
        if op.kind == "reset":
            names = fields["gates"]
        elif op.kind == "adopt":
            names = fields["gates"] or tuple(g.id for g in case.qualification.gates)
        elif op.kind == "record":
            names = (fields["gate"],)
        else:
            ticket = next((t for t in case.tickets if str(t.id) == fields["ticket"]), None)
            if ticket is None:
                raise InvalidRequest(f"unknown ticket {fields['ticket']} for this case")
            names = (ticket.gate,)
        known = {g.id for g in case.qualification.gates}
        for name in names:
            if name not in known:
                raise InvalidRequest(f"unknown exact gate {name}; resolve definition selectors "
                                     "before constructing a batch")
        read_sets[op.qualification].update(
            names if op.kind in ("reset", "adopt") else consumed_closure(case, names))
    return read_sets


def change_for(request: BatchRequest, effects: list, evidence: dict | None = None):
    """The case-book change applying every operation in order; it fills `effects`.

    `evidence` maps each record operation's index to its resolved
    (EvidenceRef, digest) pairs; without it, only capture references resolve.
    """
    resolved = {} if evidence is None else evidence

    def change(book):
        effects.clear()
        reset_in_batch: dict[tuple[str, str], set[str]] = {}
        # A removed target can be evidence that a valid inspected population
        # changed. Check its qualification fences before treating the target
        # as an invalid name in the current population.
        for name, expected in request.expected:
            validate_qualification_expected(book.get(parse_id(name, "qualification")), expected)
        read_sets = _read_sets(request, book)
        for name, expected in request.expected:
            validate_expected(book.get(parse_id(name, "qualification")), expected,
                              read_sets[name])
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
            elif op.kind == "adopt":
                from ledgislate.domain.adoption import ADOPTED, adopt
                if str(book.get(case_id).origin) != fields["from"]:
                    raise InvalidRequest(f"{fields['from']} is not the predecessor of "
                                         f"{op.qualification}; adoption is never a search")
                statuses, now, imported = resolved[index]
                book, decisions = adopt(book, case_id, request=f"{request.request_id}#{index}",
                                        now=now, evidence=statuses, gates=fields["gates"],
                                        imported=imported)
                effects.append(Effect("adopt", op.qualification, (("from", fields["from"]),) + tuple(
                    (row.gate, f"{row.status}:{row.result if row.status == ADOPTED else row.reason}")
                    for row in decisions)))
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
                                               "run": imported[0], "epoch": imported[1],
                                               **({"candidate": imported[2]}
                                                  if len(imported) == 3 else {})})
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
        if op.kind == "adopt":
            # Adoption (23.02) postdates durable batch receipts (09.04).
            raise InvalidRequest("an adopt request always replays from its receipt")
        if op.kind == "reset":
            row = next(r for r in case.reset_requests if r[0] == f"{request.request_id}#{index}")
            event = next((e for e in q.reset_events if str(e.revision) == row[2]), None)
            # Reset events use qualification order; the original effect used
            # request target order, which is part of the receipt fingerprint.
            epochs = {} if event is None else dict(event.epochs)
            effects.append(Effect("reset", op.qualification, () if event is None else tuple(
                (gate, f"{epochs[gate] - 1}->{epochs[gate]}")
                for gate in dict(op.fields)["gates"])))
        else:
            result_id = f"result:{_derived(request, index)[:32]}"
            result = next(r for r in q.results if r.id == result_id)
            row = next((r for r in case.evidence if r.result_id == result_id), None)
            digests = [ledger.recorded_evidence_object(root, item.capture)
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


def _adoption_inputs(ledger, root, request: BatchRequest, book) -> dict:
    """Current evidence of each named predecessor, the clock and whether it was imported."""
    from ledgislate.domain.readiness import clearing_captures
    inputs = {}
    imported = ledger.imported_cases(root)
    for index, op in enumerate(request.operations):
        if op.kind == "adopt":
            source = dict(op.fields)["from"]
            statuses = ledger.evidence_status(root, clearing_captures(
                book.get(parse_id(source, "qualification"))))
            inputs[index] = (statuses, ledger.now(), source in imported)
    return inputs


def _resolve(ledger, root, request: BatchRequest, *, capture: bool) -> dict:
    """Resolve inline evidence: hash it (preview) or capture it (apply), outside any lock."""
    resolved = {}
    captures = {}
    if any(op.kind == "adopt" for op in request.operations):
        resolved.update(_adoption_inputs(ledger, root, request, ledger.load_cases(root)))
    for index, op in enumerate(request.operations):
        if op.kind not in ("record", "finish"):
            continue
        pairs = []
        for item in dict(op.fields)["evidence"]:
            if item[0] == "capture":
                if item[1] not in captures:
                    stored_kind = ledger.evidence_entries(root, item[1])["kind"]
                    # Stream captures have always been exposed as message
                    # evidence. Other kinds belong to the immutable capture,
                    # not to the caller: relabeling can bypass an evidence policy.
                    kind = "message" if stored_kind == "stdin" else stored_kind
                    captures[item[1]] = kind, ledger.evidence_object(root, item[1])
                kind, digest = captures[item[1]]
                if item[2] != kind:
                    raise InvalidRequest(f"evidence kind for {item[1]} is {kind}, "
                                         f"not {item[2]}")
                pairs.append((EvidenceRef(item[1], kind, item[3]), digest))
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


def _readiness(book, request: BatchRequest, statuses: dict, *,
               now: int) -> tuple[tuple[str, bool, tuple], ...]:
    from ledgislate.domain.readiness import assess
    rows = []
    for name, _ in request.expected:
        result = assess(book, parse_id(name, "qualification"), now=now, evidence=statuses)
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
    after = change_for(request, effects, resolved)(book)
    # Readiness is reported for the named cases only (30.08), so only stored
    # evidence those cases can hold is checked: their own, and what adoption
    # carries in from their predecessors. Unrelated and archived cases are
    # neither decoded nor inspected. Inline evidence is not captured during a
    # preview, so it keeps the availability its row records, as before.
    sources = set()
    for name, _ in request.expected:
        case_id = parse_id(name, "qualification")
        for source in (case_id, after.get(case_id).origin):
            if source is not None and book.has(source):
                sources.add(source)
    stored = {e.capture for source in sources for row in book.get(source).evidence
              for e in row.evidence}
    existing = tuple(sorted({e.capture for name, _ in request.expected
                             for row in after.get(parse_id(name, "qualification")).evidence
                             for e in row.evidence} & stored))
    statuses = {**ledger.evidence_status(root, existing), **statuses}
    return (tuple(effects), fingerprint(request, effects),
            _readiness(after, request, statuses, now=ledger.now()))


def apply(ledger, root, request: BatchRequest, *, expected_preview: str | None = None
          ) -> tuple[tuple[Effect, ...], str, dict]:
    """Publish once through the Ledger port; returns (effects, fingerprint, publication).

    Recognized retries return their durable receipt before reading any current
    inputs. Fresh evidence is captured outside the lock. The effects, revision
    bindings and fingerprint are then recorded in the same publication as the
    case changes, including requests recovered after loss of their output.
    """
    operation, canonical = operation_id(request), body(request)

    def original(publication):
        recorded = publication["receipt"]
        if recorded is None:
            # Pre-09.04 publications did not carry a batch receipt. Rebuild
            # their old public shape from the original generation, not today.
            historical = ledger.load_request_cases(root, operation, canonical)
            effects = recorded_effects(request, historical, ledger, root)
            recorded = {"schema": 1, "effects": effects_json(effects),
                        "fingerprint": fingerprint(request, effects), "bindings": []}
        effects = tuple(Effect(row["operation"], row["qualification"],
                               tuple(tuple(pair) for pair in row["facts"]))
                        for row in recorded["effects"])
        return effects, recorded["fingerprint"], {**publication, "receipt": recorded}

    published = ledger.lookup_request(root, operation, canonical)
    if published is not None:
        return original(published)
    try:
        _check_references(ledger, root, request)
        # Refuse a request that is already invalid before capturing any of its
        # evidence (19.02); the authoritative check still runs under the lock.
        change_for(request, [], _resolve(ledger, root, request, capture=False))(
            ledger.load_cases(root))
        resolved = _resolve(ledger, root, request, capture=True)
    except (LedgislateError, OSError):
        # Another caller could have published the identical request since the
        # first lookup, then removed its mutable input. Prefer its receipt to
        # an acquisition error once that publication can be recognized.
        published = ledger.lookup_request(root, operation, canonical)
        if published is not None:
            return original(published)
        raise
    effects: list = []
    change = change_for(request, effects, resolved)
    seen: dict = {}

    def checked(current):
        # Evidence availability is part of validation, not merely acquisition.
        # Recheck after any concurrent withdrawal while inputs were captured.
        _check_references(ledger, root, request)
        # Adoption judges the predecessor's evidence as it is under the lock.
        resolved.update(_adoption_inputs(ledger, root, request, current))
        from ledgislate.domain.results import USABLE
        captures = tuple(ref.capture for index, pairs in resolved.items()
                         if request.operations[index].kind != "adopt" for ref, _ in pairs)
        for capture, status in ledger.evidence_status(root, captures).items():
            if status not in USABLE:
                raise InvalidRequest(f"evidence {capture} is {status}; the request cannot use it")
        result = change(current)
        seen["fingerprint"] = fingerprint(request, effects)
        if expected_preview is not None and seen["fingerprint"] != expected_preview:
            raise Conflict("the batch's effects differ from the reviewed preview "
                           "(changed inputs, revisions or epochs)")
        read_sets = _read_sets(request, current)
        bindings = []
        for name, expected in request.expected:
            case_id = parse_id(name, "qualification")
            names = ({g.id for g in expected.gates} if isinstance(expected, ExpectedFields)
                     else read_sets[name])
            bindings.append(binding(current.get(case_id), result.get(case_id), names))
        seen["receipt"] = {"schema": 1, "fingerprint": seen["fingerprint"],
                           "effects": effects_json(effects), "bindings": bindings_json(bindings)}
        return result

    ledger.transact(root, operation, canonical, checked, receipt=lambda: seen["receipt"])
    publication = ledger.publications[-1]
    if publication["state"] == "replayed":
        # A competing identical caller may have won while we acquired input.
        return original(ledger.lookup_request(root, operation, canonical))
    return tuple(effects), seen["fingerprint"], {**publication, "receipt": seen["receipt"]}


def effects_json(effects) -> list:
    return [{"operation": e.operation, "qualification": e.qualification,
             "facts": [list(f) for f in e.facts]} for e in effects]


__all__ = ["BatchRequest", "Effect", "Operation", "SCHEMA", "admit_operation", "apply", "body",
           "change_for", "effects_json", "expected_fields", "fingerprint", "operation_id",
           "parse_operation", "parse_request", "preview", "recorded_effects", "to_json"]
