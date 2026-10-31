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

    def load_cases_snapshot(self, root: object) -> tuple[CaseBook, str | None]:
        """Cases and generation identity captured together in one read-only view."""

    def transact(self, root: object, operation: TypedID, request: bytes, change, *,
                 receipt=None) -> CaseBook:
        """Apply a case-book change idempotently and return its original resulting book.

        An optional receipt callback runs after validation under publication;
        its detached JSON object is durable in the same transaction.
        """

    def lookup_request(self, root: object, operation: TypedID, request: bytes) -> dict | None:
        """Recognize an exact retry before recapturing any mutable inputs.

        Returns replayed state, generation, sequence and the stored service
        receipt (None for older publications), or None for an unknown request.
        May recover this request's pending publication, never another's.
        """

    def load_request_cases(self, root: object, operation: TypedID, request: bytes) -> CaseBook:
        """Read the original published case book for a legacy request receipt."""

    def capture(self, root: object, kind: str, candidate: TypedID, path: str, *,
                index: str | None = None, include: tuple[str, ...] = (), commit_args: tuple[str, ...] | None = None,
                retain: bool = True, ref: str | None = None,
                integration: tuple | None = None, resolution=None) -> CapturedCandidate:
        """Capture a candidate: staged commit, workspace, file set, branch or integration.

        `ref` names a `git.branch` tip; `integration` is the exact
        (source, destination, mode, strategy options, merge base or None)
        of a `git.integration`; `retain` stages result blobs for materialization.
        `resolution` (the previous merge candidate) captures a stopped merge's
        staged resolution instead (13.03).
        """

    def hook_context(self, path: str) -> dict:
        """Effective hooks directory, its scope, the Git version and supported hooks (14.01)."""

    def hook_script(self, name: str, state_root: str, python: str, runtime: str) -> bytes:
        """The exact bytes of an owned, fully quoted forwarding hook script."""

    def read_hook(self, path: str) -> bytes | None:
        """A hook file's bytes, or None when absent; non-regular files are refused."""

    def write_hook(self, path: str, data: bytes) -> bool:
        """Create a hook file only if its name is free; True if a directory was created."""

    def remove_hook(self, path: str, expected: str) -> str:
        """Remove a hook only if its digest is `expected`: removed, edited or missing."""

    def hook_manifest(self, root: object) -> tuple[dict, object]:
        """Hook ownership records and the digest to present when saving them."""

    def save_hook_manifest(self, root: object, value: dict, expected: object) -> object:
        """Replace hook ownership records if unchanged since they were read."""

    def retention_inputs(self, root: object) -> tuple:
        """Cases and their generation, attachments, staging leases and pins (16.02)."""

    def retention_attachments(self, root: object) -> tuple:
        """Every capture record as an attachment, from metadata alone; no cases (30.01)."""

    def derive_evidence(self, root: object, source: str, transformation: str, config,
                        document=None) -> dict:
        """Create or verify a declared lossy derivative of one capture (16.04)."""

    def delete_payloads(self, root: object, captures: list, policy: str,
                        revalidate=None) -> dict:
        """Tombstone captures, then reclaim objects no live attachment stores (16.05).

        `revalidate(captures) -> {capture: reason}` runs under the writer lock
        before any tombstone; named captures are skipped (16.06).
        """

    def create_backup(self, root: object, output: str) -> dict:
        """Write a coherent, verified backup of one generation into a new directory (17.04)."""

    def restore_backup(self, source: str, destination: str) -> tuple[object, dict]:
        """Build and verify a new state root from a verified backup; publishes nothing."""

    def mark_restored(self, root: object, manifest: dict) -> list:
        """Record the restored registrations that need explicit rebinding."""

    def restore_receipt(self, manifest: dict, cancelled: list) -> dict:
        """The receipt a restore publishes."""

    def rebind_repository(self, root: object, path: str, relocate: object) -> dict:
        """Explicitly confirm (or relocate) one restored repository registration."""

    def imported_cases(self, root: object) -> frozenset:
        """Cases imported from another state root; read-only locally (17.03)."""

    def export_records(self, root: object, cases, metadata_only: bool) -> tuple[bytes, dict]:
        """A portable archive of cases and evidence with its manifest (17.03)."""

    def export_to(self, root: object, output: str, cases, metadata_only: bool
                  ) -> tuple[int, dict]:
        """Stream the archive into a new file with bounded memory (27.04)."""

    def write_new_file(self, path: str, data: bytes) -> None:
        """Create a new file outside the state root; an existing path is refused."""

    def plan_import(self, root: object, data: bytes, attach: dict) -> dict:
        """Validate an archive against local state; nothing is written."""

    def stage_import(self, root: object, plan: dict) -> None:
        """Write an import's captures, payloads and markers before its publication."""

    def import_receipt(self, plan: dict) -> dict:
        """The receipt an import publishes: source identities and scope."""

    def diagnose_state(self, root: object, payloads: bool, grace: int,
                       recent: int | None = None, progress=None) -> dict:
        """Read-only findings with their recognized repair or required decision (17.02)."""

    def recover_state(self, root: object, reclaim_staging: bool, grace: int) -> dict:
        """Resolve recognized interrupted publications and packs; optionally reclaim staging."""

    def loss_preview(self, root: object, progress=None) -> dict:
        """Exact proposed loss receipt and refusals, without changing the root."""

    def accept_loss(self, root: object, operation: object, confirm: bool,
                    expected: str | None, progress=None) -> dict:
        """Acknowledge exact missing files once; preserve cases and evidence availability."""

    def rebuild_preview(self, root: object, restore: list, accept_loss: bool) -> dict:
        """What a projection rebuild would publish, or the decision it still needs."""

    def rebuild_projections(self, root: object, operation: object, restore: list,
                            accept_loss: bool) -> dict:
        """Republish the projections the records derive as one new generation."""

    def verify_integrity(self, root: object, payloads: bool, recent: int | None = None,
                         progress=None) -> dict:
        """A read-only structural (and optionally payload) integrity report (17.01)."""

    def collection_guard(self, root: object):
        """A context holding off captures and pins during maintenance (16.06)."""

    def maintenance_intents(self, root: object) -> dict:
        """Interrupted maintenance applies by plan (16.06)."""

    def write_maintenance_intent(self, root: object, plan: str, value: dict) -> None:
        """Durably record a maintenance apply before its first destructive step."""

    def record_maintenance_run(self, root: object, name: str, value: dict) -> None:
        """Write (or update) one automatic maintenance run record (25.02)."""

    def maintenance_runs(self, root: object) -> list[dict]:
        """Every automatic maintenance run record, oldest first."""

    def clear_maintenance_intent(self, root: object, plan: str) -> None:
        """Remove a maintenance intent once its receipt is published."""

    def metadata_usage(self, root: object) -> dict:
        """Case and generation metadata files and bytes by kind, from sizes alone (31.06)."""

    def object_storage(self, root: object, digests: list) -> dict:
        """Representation and stored bytes of each object, from metadata alone (27.02)."""

    def object_packed_size(self, root: object, digest: str) -> int:
        """The exact size packing would store a loose object in; reads its payload."""

    def object_representations(self, root: object, digests: list) -> dict:
        """Each object's representation: loose, packed or None (16.03)."""

    def tombstoned(self, root: object) -> set:
        """Captures whose payload a retention policy deleted (16.05)."""

    def purge_metadata(self, root: object, capture: str) -> dict:
        """Explicitly erase an unreferenced deleted capture's remaining metadata."""

    def pack_objects(self, root: object, digests: list, pack: str) -> dict:
        """Pack loose objects losslessly, verified before locators change (16.03)."""

    def recover_packs(self, root: object) -> dict:
        """Finish or roll back interrupted packs without losing an original."""

    def retention_pins(self, root: object) -> tuple[dict, object]:
        """Explicit retention pins and the digest to present when saving."""

    def save_retention_pins(self, root: object, pins: dict, expected: object) -> None:
        """Replace explicit pins if they are unchanged since they were read."""

    def load_lineage(self, root: object) -> object:
        """Every published rewrite event, folded and revalidated (15.02)."""

    def load_checkout_hints(self, root: object) -> list[dict]:
        """Recorded branch-checkout label/tip hints (14.06)."""

    def rewrite_repository(self, root: object, path: str) -> tuple[str, str]:
        """The registered repository identity and object format of a worktree."""

    def commit_labels(self, path: str, commits: tuple[str, ...]) -> dict:
        """Refs naming each commit now (15.04); presentation, never identity."""

    def reflog_moves(self, path: str) -> dict:
        """Reflog movements with explicit per-ref availability; hints only."""

    def patch_ids(self, path: str, commits: tuple[str, ...]) -> dict:
        """Patch-id correspondence hints for commits; never an applicability decision."""

    def object_present(self, path: str, object_id: str) -> bool:
        """Whether a tagged object ID names an object in the repository now."""

    def hook_head(self, path: str) -> dict:
        """The commit and ref HEAD names now, as a post-commit hook sees it (14.03)."""

    def save_spool_entry(self, root: object, value: dict) -> None:
        """Durably write one hook observation spool entry without the writer lock."""

    def load_spool(self, root: object) -> list[dict]:
        """Every complete hook spool entry, ordered by ID."""

    def remove_spool_entry(self, root: object, entry_id: str) -> bool:
        """Remove one spool entry; False if it was already gone."""

    def merge_state(self, path: str) -> dict:
        """HEAD, its ref, MERGE_HEAD and unmerged paths of a worktree, read-only (13.03)."""

    def index_tree(self, path: str, index: str | None = None) -> str:
        """The tree a commit of the worktree's (or an explicit) index would record."""

    def merge_config(self) -> tuple[tuple[str, str], ...]:
        """The explicit merge settings used for proposed results and wrapped merges."""

    def commit_modes(self) -> dict:
        """Static commit invocation capabilities, without repository discovery."""

    def context(self, root: object, path: str, *, index: str | None = None,
                persist: bool = True) -> str:
        """Return the case context of the repository and worktree at `path`.

        With `persist`, a first or changed registration is saved; inspection
        passes `persist=False` and resolves it without writing (18.04).
        """

    def capture_limit(self, root: object, max_bytes: int | None = None) -> tuple[int, str]:
        """(bytes, source) of the capture size limit in force (27.01)."""

    def capture_evidence(self, root: object, kind: str, value: object,
                         max_bytes: int | None = None, capture: str | None = None) -> object:
        """Capture message, file, directory or stdin evidence and return an EvidenceRef.

        `max_bytes` overrides the configured capture limit under the operator's
        ceiling (27.01); `stdin` takes a reader of byte chunks.
        """

    def evidence_status(self, root: object, captures: tuple[str, ...]) -> dict[str, str]:
        """Current availability of each named capture or reference."""

    def inspect_evidence(self, root: object, captures: tuple[str, ...]) -> dict[str, dict]:
        """Ownership, availability, detail, withdrawal reason and origin of each capture.

        A damaged record reports `corrupt` and an unknown one `missing`; neither raises.
        """

    def candidate_blob(self, root: object, context: str, candidate, identity: str,
                       max_bytes: int) -> tuple[bytes | None, str]:
        """One file's bytes in a captured candidate by blob identity, and a detail (24.02).

        None when unavailable; no repository program runs.
        """

    def blob_reader(self, root: object, context: str, candidate) -> object:
        """A reader of one candidate's blobs for one request: call it with an identity
        for its bytes or None; `close()` ends its single Git session (30.11)."""

    def tracked_catalogue(self, root: object, context: str, candidate, path: str,
                          max_bytes: int) -> dict:
        """The bytes of a repository-relative catalogue in a captured candidate (23.03).

        Returns `state` (`found`, `missing`, `unsupported` or `unreadable`),
        the blob `identity`, the `data` when found and a `detail`. It reads a
        stored object only; no repository program runs.
        """

    def withdraw_evidence(self, root: object, capture: str, reason: str, request: str) -> bool:
        """Append the withdrawal record of one capture (23.01); False if this request wrote it."""

    def withdrawals(self, root: object) -> dict[str, dict]:
        """Every recorded withdrawal by capture: its `reason` and `request`."""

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

    def recorded_evidence_object(self, root: object, capture: str) -> str:
        """The digest in validated retained metadata, for historical receipts only.

        This does not assert current payload availability. New evidence uses
        must use ``evidence_object`` and the ordinary availability checks.
        """

    def evidence_entries(self, root: object, capture: str) -> dict:
        """Kind, size and (path bytes, kind, size) entries of one owned capture."""

    def run_candidate(self, root, case_id, ticket_id, command, *, destination=None,
                      workspace=None, require_immutable=True, capture_policy=None,
                      environment=None):
        """Explicitly capture a command once for the original ticket; never select."""

    def capture_report(self, root, path, max_bytes=None):
        """Capture an owned file, retaining even empty/malformed report bytes.

        `max_bytes` overrides the configured capture limit (27.01).
        """

    def validate_report(self, root, case_id, ticket_id, capture_id, *, operation, origin):
        """Validate owned bytes against the frozen ticket without executing code."""
