"""Candidate input operations supplied to the explicit process runner.

The runner receives the source adapter explicitly. Neither this protocol nor
its imports discovers a workspace, materializes files or invokes a command.
"""

from typing import Protocol

from ledgislate.domain.candidates import CapturedCandidate, Inventory
from ledgislate.domain.executions import ExecutionInputs


class ExecutionSource(Protocol):
    """Prepare private inputs or observe the original declared workspace."""

    def prepare(self, candidate: CapturedCandidate, destination: object) -> ExecutionInputs:
        """Materialize the captured bytes outside the source and state trees."""

    def observe(self, candidate: CapturedCandidate, workspace: object) -> Inventory:
        """Observe the candidate's original coverage at its original source root."""

    def inspect_private(self, inputs: ExecutionInputs) -> Inventory:
        """Observe the private tree after execution, including generated files."""
