"""Canonical encoding of qualification values for storage.

Only the dataclasses listed here can be encoded or decoded. Every decoded value
is rebuilt through its constructor, so the same validation that guards values
in memory guards values read from disk. Private capture fields (those whose
names start with an underscore) are never stored; constructors re-derive them.
"""

from dataclasses import fields, is_dataclass

from .action_states import ActionIntent, ActionRecord, ResultDescriptor
from .candidates import CapturedCandidate, Inventory, InventoryEntry, Provenance
from .catalogue import (AuthoredWeight, EvidencePolicy, InputContract, InputExclusion,
                        InputNormalization)
from .selectors import Selector
from .contracts import Candidate, Gate, Projection, Qualification, ResetEvent, Result, Selection
from .errors import InvalidRequest
from .executions import CapturePolicy, Command, ExecutionInputs, ExecutionRun, OutputCapture
from .environments import (EnvironmentComparison, EnvironmentDeclarations, EnvironmentFact,
                           EnvironmentSnapshot)
from .graphs import Edge, Graph
from .identity import TypedID, parse_id
from .links import ResultLink
from .adoption import Adoption
from .tracked_rules import RulesRevision
from .handoffs import MergeHandoff
from .policy import (GateChange, GateRevision, Narrowing, PolicyChange, PolicyRefresh,
                     PolicySnapshot, ScopeDecision)
from .population import ProfileInstance, ProfilePopulation
from .preparations import Preparation
from .provenance import ExecutionReceipt, Origin, issue_execution_receipt
from .results import EvidenceRef, ResultEvidence
from .report_contract import (ReportBinding, ReportCheck, ReportPlan, ReportPolicy, ReportProof,
                              ReportShard, ShardPlan, TestInstance, TestOutcome)
from .reports import ReportValidation
from .outcomes import OutcomeEvaluation, ResultChoice
from .satisfaction import Decision, PredicateFact
from .tickets import Ticket
from .weight_limits import WeightLimitEntry, WeightLimitReport

_TYPES = {cls.__name__: cls for cls in (
    Candidate, Gate, Projection, Qualification, ResetEvent, Result, Selection, Edge, Graph,
    ProfileInstance, ProfilePopulation, GateRevision, PolicySnapshot, PolicyChange, GateChange,
    Narrowing, PolicyRefresh, ScopeDecision, InputContract, InputExclusion, Selector,
    InputNormalization,
    EvidencePolicy, AuthoredWeight,
    CapturedCandidate,
    Inventory, InventoryEntry, Provenance, Ticket, Origin, EvidenceRef, ResultEvidence,
    ExecutionReceipt, Decision, PredicateFact, ActionIntent, Preparation,
    ActionRecord, ResultDescriptor, CapturePolicy, Command, ExecutionInputs, ExecutionRun,
    OutputCapture, EnvironmentComparison, EnvironmentDeclarations, EnvironmentFact,
    EnvironmentSnapshot, WeightLimitEntry, WeightLimitReport, ReportBinding, ReportCheck,
    ReportPlan, ReportPolicy, ReportProof, ReportShard, ShardPlan, TestInstance, TestOutcome,
    ReportValidation, OutcomeEvaluation, ResultChoice, ResultLink, MergeHandoff, Adoption,
    RulesRevision)}


def encode(value: object) -> object:
    """Turn an allowlisted value into JSON data with explicit type tags."""
    if value is None or type(value) in (bool, int, str):
        return value
    if isinstance(value, TypedID):
        return {"$id": str(value)}
    if type(value) is bytes:
        return {"$bytes": value.hex()}
    if type(value) is tuple:
        return [encode(item) for item in value]
    if is_dataclass(value) and type(value).__name__ in _TYPES and \
            _TYPES[type(value).__name__] is type(value):
        data = {"$type": type(value).__name__}
        for field in fields(value):
            if not field.name.startswith("_"):
                data[field.name] = encode(getattr(value, field.name))
        return data
    raise InvalidRequest(f"{type(value).__name__} is not a storable qualification value")


def decode(data: object) -> object:
    """Rebuild a value from `encode` output, validating it through constructors."""
    if data is None or type(data) in (bool, int, str):
        return data
    if type(data) is list:
        return tuple(decode(item) for item in data)
    if type(data) is dict:
        if data.keys() == {"$id"}:
            return parse_id(data["$id"])
        if data.keys() == {"$bytes"}:
            try:
                return bytes.fromhex(data["$bytes"])
            except (TypeError, ValueError):
                raise InvalidRequest("malformed stored bytes") from None
        name = data.get("$type")
        if name not in _TYPES:
            raise InvalidRequest(f"unknown stored value type: {name!r}")
        cls = _TYPES[name]
        if cls is ExecutionReceipt:
            # Receipts in the ledger were issued by the runner when recorded;
            # rebuilding one from the store re-issues it with the same facts.
            if set(data) != {"$type", "run_id", "candidate_id", "epoch", "facts"}:
                raise InvalidRequest("stored ExecutionReceipt is malformed")
            return issue_execution_receipt(data["run_id"], data["candidate_id"], data["epoch"],
                                           decode(data["facts"]))
        allowed = {field.name for field in fields(cls) if not field.name.startswith("_")}
        given = set(data) - {"$type"}
        if not given <= allowed:
            raise InvalidRequest(f"stored {name} has unknown fields: {sorted(given - allowed)}")
        try:
            return cls(**{key: decode(value) for key, value in data.items() if key != "$type"})
        except TypeError as error:
            raise InvalidRequest(f"stored {name} is malformed: {error}") from None
    raise InvalidRequest(f"cannot decode stored {type(data).__name__}")
