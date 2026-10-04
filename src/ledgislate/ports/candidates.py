"""The contract a trusted candidate adapter implements.

An adapter is ordinary trusted code supplied explicitly by the caller. Its
declared name, version, kinds and capabilities are plain attributes that can be
read without running any adapter logic; methods are called only when a service
needs that capability for that kind.
"""

from typing import Protocol

from ledgislate.domain.actions import (ActionDescriptor, OutcomeClaim, OutcomeVerification,
                                       PreparedAction)
from ledgislate.domain.candidates import CapturedCandidate, Facts, Inventory
from ledgislate.domain.identity import TypedID

CONTRACT_VERSION = 1
CAPABILITIES = ("capture", "enumerate_inputs", "describe_action", "verify_result")


class CandidateAdapter(Protocol):
    """Version 1 of the candidate and action adapter contract."""

    contract: int
    name: str
    version: str
    kinds: tuple[str, ...]
    capabilities: tuple[str, ...]

    def capture(self, candidate_id: TypedID, kind: str, request: Facts) -> CapturedCandidate:
        """Capture one subject of `kind`, including its complete-or-unknown inventory."""

    def enumerate_inputs(self, candidate: CapturedCandidate, selection: Facts) -> Inventory:
        """Enumerate the inputs of a captured candidate a contract selects."""

    def describe_action(self, candidate: CapturedCandidate, action: str,
                        parameters: Facts) -> ActionDescriptor:
        """Describe the exact action proposed for a candidate without performing it."""

    def verify_result(self, prepared: PreparedAction,
                      claim: OutcomeClaim) -> OutcomeVerification:
        """Inspect the external outcome of a prepared action."""
