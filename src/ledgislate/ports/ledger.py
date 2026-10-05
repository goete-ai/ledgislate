"""What command handlers need from the outside world, as one explicit protocol.

The composition layer supplies the real implementation backed by the state
root store, Git and filesystem adapters. Tests may supply their own. Handlers
never import storage or adapters directly.
"""

from typing import Protocol

from ledgislate.domain.candidates import CapturedCandidate
from ledgislate.domain.cases import CaseBook
from ledgislate.domain.identity import TypedID


class Ledger(Protocol):
    publications: list[dict]
    """One entry per completed `transact`: state (`published` or `replayed`),
    generation and sequence. The CLI reports the last in its envelope."""

    def new_id(self, kind: str) -> TypedID:
        """A fresh random identity of the given kind."""

    def create_root(self, path: str, *, source_roots: tuple[str, ...],
                    allow_inside_source: bool, excludes: tuple[str, ...]) -> dict:
        """Create a state root and return facts about it."""

    def admit_root(self, path: str) -> object:
        """Admit an existing state root; returns an opaque handle."""

    def read_file(self, root: object, name: str) -> bytes | None:
        """Bytes of a configuration file in the state root, or None."""

    def read_path(self, path: str) -> bytes:
        """Bytes of an explicitly named file."""

    def load_cases(self, root: object) -> CaseBook:
        """The current case book."""

    def transact(self, root: object, operation: TypedID, request: bytes, change) -> CaseBook:
        """Apply a case-book change idempotently and return the resulting book."""

    def capture(self, root: object, kind: str, candidate: TypedID, path: str, *,
                index: str | None = None, include: tuple[str, ...] = ()) -> CapturedCandidate:
        """Capture a candidate: staged commit, workspace or file set."""

    def context(self, root: object, path: str, *, index: str | None = None) -> str:
        """Register the repository and worktree at `path` and return its case context."""

    def capture_evidence(self, root: object, kind: str, value: str) -> object:
        """Capture message, file or directory evidence and return an EvidenceRef."""

    def evidence_status(self, root: object, captures: tuple[str, ...]) -> dict[str, str]:
        """Current availability of each named capture or reference."""

    def inspect_evidence(self, root: object, captures: tuple[str, ...]) -> dict[str, dict]:
        """Ownership, availability, detail, withdrawal reason and origin of each capture.

        A damaged record reports `corrupt` and an unknown one `missing`; neither raises.
        """

    def now(self) -> int:
        """The current time in whole seconds since the epoch."""

    def head(self, path: str) -> dict:
        """The repository's HEAD: kind, ref and commit."""

    def inspect_commit(self, path: str, commit: str, ref: str | None) -> dict | None:
        """Actual commit, tree, parents and current ref value; None if no such commit."""

    def action_adapter(self, kind: str) -> object:
        """The trusted adapter (ledgislate.ports.actions.ActionAdapter) for one kind."""

    def ref_value(self, path: str, ref: str) -> str | None:
        """The commit `ref` names now, or None."""

    def pin(self, root: object, request: str, captures: tuple[str, ...], expires: int) -> str:
        """Keep the named evidence until `expires`; NotReady if any is missing. Returns a token."""

    def unpin(self, root: object, token: str) -> None:
        """Release a pin; releasing an absent pin is fine."""

    def edit_message(self, root: object, editor: str, request: str,
                     header: str) -> tuple[str, object]:
        """Run the named editor on the retained draft for `request`; (text, draft)."""

    def discard_draft(self, draft: object) -> None:
        """Remove a draft after its message was published."""

    def evidence_object(self, root: object, capture: str) -> str:
        """The content digest of one owned capture (a directory's is its manifest's)."""

    def evidence_entries(self, root: object, capture: str) -> dict:
        """Kind, size and (path bytes, kind, size) entries of one owned capture."""
