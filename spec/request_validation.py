"""Independent, stdlib validation of the executable workflow example subset.

This is a fixture checker, not a public runtime API or a substitute for preview.
It covers reset and imported-record requests emitted by examples; the runtime
parser additionally supports other records, tickets and staged captures. Only
an installed ledger can verify identities, evidence and current state.
"""
from __future__ import annotations

import re


def _keys(value, required, optional=()):
    if type(value) is not dict or not set(required) <= value.keys() \
            or value.keys() - set(required) - set(optional):
        raise ValueError("Unexpected/missing fields")


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Nonblank string required")
    value.encode("utf-8")


def _number(value):
    if type(value) is not int or value < 0:
        raise ValueError("Nonnegative integer required")


def _gate(value):
    _text(value)
    if value in ("all", "ALL") or "*" in value or "?" in value:
        raise ValueError("Exact gate required")
    if "[" in value or "]" in value:
        if not (value.count("[") == value.count("]") == 1 and value.endswith("]")
                and "=" in value.split("[", 1)[1]):
            raise ValueError("Exact matrix gate required")


def _digest(value):
    _text(value)
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        raise ValueError("SHA-256 revision required")


def _expected(value):
    if type(value) is int:
        _number(value)
        return
    _keys(value, {"candidate_id", "candidate_epoch", "policy_revision", "policy_epoch",
                  "population_revision", "gates"}, {"revision"})
    for field in ("candidate_id", "policy_revision"):
        _text(value[field])
    for field in ("candidate_epoch", "policy_epoch"):
        _number(value[field])
    if "revision" in value:
        _number(value["revision"])
    _digest(value["population_revision"])
    if type(value["gates"]) is not dict or not value["gates"]:
        raise ValueError("Exact expected gates required")
    for name, binding in value["gates"].items():
        _gate(name)
        _keys(binding, {"epoch", "revision"})
        _number(binding["epoch"])
        _digest(binding["revision"])


def validate(request: dict) -> None:
    _keys(request, {"schema", "request_id", "expected", "operations"})
    if type(request["schema"]) is not int or request["schema"] != 1:
        raise ValueError("Unsupported schema")
    _text(request["request_id"])
    if type(request["expected"]) is not dict or not request["expected"]:
        raise ValueError("Expected snapshots required")
    for qualification, expected in request["expected"].items():
        _text(qualification)
        if not re.fullmatch(r"qual_[0-9a-f]{32}", qualification):
            raise ValueError("Qualification identity required")
        _expected(expected)
    if type(request["operations"]) is not list or not request["operations"]:
        raise ValueError("Operations required")
    touched = set()
    for operation in request["operations"]:
        if type(operation) is not dict:
            raise ValueError("Operation object required")
        qualification = operation.get("qualification")
        _text(qualification)
        if qualification not in request["expected"]:
            raise ValueError("Unbound qualification")
        touched.add(qualification)
        expected = request["expected"][qualification]
        if operation.get("op") == "reset":
            _keys(operation, {"op", "qualification", "gates", "expected_epochs", "reason"})
            _text(operation["reason"])
            gates = operation["gates"]
            if type(gates) is not list or not gates:
                raise ValueError("Gate ID list required")
            for gate in gates:
                _gate(gate)
            if len(gates) != len(set(gates)):
                raise ValueError("Duplicate gate")
            epochs = operation["expected_epochs"]
            if type(epochs) is not dict or set(gates) != epochs.keys():
                raise ValueError("Exact epoch targets required")
            for epoch in epochs.values():
                _number(epoch)
        elif operation.get("op") == "record":
            _keys(operation, {"op", "qualification", "gate", "outcome", "actor",
                              "import", "evidence"})
            _gate(operation["gate"])
            gates = [operation["gate"]]
            _text(operation["actor"])
            if operation["outcome"] not in ("passed", "failed", "interrupted", "not_run"):
                raise ValueError("Invalid outcome")
            origin = operation["import"]
            _keys(origin, {"run", "candidate", "epoch"})
            _text(origin["run"])
            _text(origin["candidate"])
            _number(origin["epoch"])
            epochs = {operation["gate"]: origin["epoch"]}
            if type(expected) is dict and origin["candidate"] != expected["candidate_id"]:
                raise ValueError("Original candidate mismatch")
            evidence = operation["evidence"]
            if type(evidence) is not list or not evidence:
                raise ValueError("Evidence required")
            paths = set()
            for item in evidence:
                if type(item) is not dict or set(item) not in ({"file"}, {"message"}):
                    raise ValueError("Inline file or message evidence required")
                key = next(iter(item))
                _text(item[key])
                if key == "file":
                    if not item[key].startswith("/") or item[key] in paths:
                        raise ValueError("Distinct absolute evidence file required")
                    paths.add(item[key])
        else:
            raise ValueError("Unsupported example operation")
        if type(expected) is dict:
            for gate in gates:
                if gate not in expected["gates"]:
                    raise ValueError("Unbound gate")
                # Runtime validation owns ordered reset/result composition.
                if operation["op"] == "record" and \
                        epochs[gate] != expected["gates"][gate]["epoch"]:
                    raise ValueError("Original epoch mismatch")
    if touched != request["expected"].keys():
        raise ValueError("Unused qualification binding")
