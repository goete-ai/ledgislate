"""Public API v1: runtime introspection and the ledger scripting surface.

Importing this package performs no storage, Git or file work; `Ledger.open`
loads the composition root only when a script opens a state root.
"""

from ledgislate.domain.errors import (
    Conflict,
    IntegrityFailure,
    InvalidRequest,
    LedgislateError,
    NotReady,
    PendingRecovery,
    StorageFailure,
    UnsupportedCapability,
)
from ledgislate.domain.runtime import RuntimeInfo
from ledgislate.services.introspection import runtime_info

from .ledger import (Batch, CandidateHandle, CaseSummary, Effect, Event, EvidenceHandle,
                     GateBinding, GateSnapshot, Ledger, Preview, Qualification,
                     QualificationBinding, Readiness, Receipt, ResultSnapshot, Snapshot)

__all__ = [
    "Batch", "CandidateHandle", "CaseSummary", "Conflict", "Effect", "Event", "EvidenceHandle",
    "GateBinding", "GateSnapshot", "IntegrityFailure", "InvalidRequest", "Ledger", "LedgislateError",
    "NotReady", "PendingRecovery", "Preview", "Qualification", "QualificationBinding", "Readiness", "Receipt",
    "ResultSnapshot",
    "RuntimeInfo", "Snapshot", "StorageFailure", "UnsupportedCapability", "runtime_info",
]
