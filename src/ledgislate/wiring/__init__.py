"""Composition root: the real Ledger behind the console script and `python -m`.

Importing this module performs no I/O; storage and adapters act only when a
command calls them.
"""

from __future__ import annotations

from collections.abc import Sequence
import sys

from ledgislate.cli import main as cli_main


def _writer_wait() -> float:
    """CLI writes wait for the writer lock under the explicit policy (18.03)."""
    from ledgislate.storage.files import writer_wait_seconds
    return writer_wait_seconds()


class FileLedger:
    """Ledger operations backed by a state root on the local filesystem."""

    def __init__(self):
        self.publications: list[dict] = []

    def new_id(self, kind):
        from ledgislate.storage.ids import random_id
        return random_id(kind)

    def create_root(self, path, *, source_roots, allow_inside_source, excludes):
        from ledgislate.storage.files import create_root
        root = create_root(path, source_roots=tuple(source_roots),
                           allow_inside_source=allow_inside_source,
                           candidate_excludes=tuple(excludes))
        return {"state_root": str(root.path), "warnings": list(root.warnings)}

    def admit_root(self, path):
        from ledgislate.storage.files import admit_root
        from ledgislate.storage.format import admit_version
        root = admit_root(path)
        admit_version(root)
        return root

    def read_file(self, root, name):
        from ledgislate.storage.files import read_regular
        path = root.path / name
        return read_regular(path) if path.exists() else None

    def read_path(self, path):
        from ledgislate.storage.files import read_regular
        return read_regular(path)

    def load_cases(self, root):
        from ledgislate.storage.cases import load_cases
        return load_cases(root)

    def load_cases_snapshot(self, root):
        from ledgislate.storage.cases import load_cases_snapshot
        return load_cases_snapshot(root)

    def transact(self, root, operation, request, change, *, receipt=None, policies=(),
                 unavailable=frozenset()):
        from ledgislate.storage.cases import transact
        published, book = transact(root, operation, request, change, receipt=receipt,
                                   policies=tuple(policies), unavailable=frozenset(unavailable),
                                   wait=_writer_wait())
        self.publications.append({"state": "replayed" if published.replayed else "published",
                                  "generation": str(published.pointer.generation),
                                  "sequence": published.pointer.sequence})
        return book

    def lookup_request(self, root, operation, request):
        from ledgislate.storage.cases import lookup_request
        found = lookup_request(root, operation, request, wait=_writer_wait())
        if found is None:
            return None
        published, receipt = found
        return {"state": "replayed", "generation": str(published.pointer.generation),
                "sequence": published.pointer.sequence, "receipt": receipt}

    def load_request_cases(self, root, operation, request):
        from ledgislate.storage.cases import load_request_cases
        return load_request_cases(root, operation, request)

    def capture(self, root, kind, candidate, path, *, index=None, include=(),
                commit_args=None, retain=True, ref=None, integration=None, resolution=None):
        if kind == "git.branch":
            from ledgislate.adapters.git.integration import capture_branch
            return capture_branch(candidate, path, ref, store=root if retain else None)
        if kind == "git.integration" and resolution is not None:
            from ledgislate.adapters.git.integration import capture_resolution
            return capture_resolution(candidate, path, resolution,
                                      store=root if retain else None)
        if kind == "git.integration":
            from ledgislate.adapters.git.integration import capture_integration
            source, destination, mode, options, base = integration
            return capture_integration(candidate, path, source, destination, mode,
                                       options=tuple(options), merge_base=base,
                                       store=root if retain else None)
        if commit_args is not None:
            from ledgislate.adapters.git.invocation import (_staged_only, capture_invocation,
                                                            parse_invocation)
            from ledgislate.domain.errors import Conflict, InvalidRequest
            if kind != "git.commit":
                raise InvalidRequest("commit argv applies only to git.commit candidates")
            if _staged_only(parse_invocation(tuple(commit_args))):
                # The staged selection is computed from one frozen index
                # snapshot, and the capture itself observes the repository,
                # the index and its configuration twice (30.07): a second
                # whole capture would compare the same bytes again.
                return capture_invocation(candidate, path, commit_args, index_file=index,
                                          store=root if retain else None)
            first = capture_invocation(candidate, path, commit_args, index_file=index)
            second = capture_invocation(candidate, path, commit_args, index_file=index,
                                        store=root if retain else None)
            if (first.content_id, first.context) != (second.content_id, second.context):
                raise Conflict("effective commit inputs changed during capture; capture again")
            return second
        if kind == "git.commit":
            from ledgislate.adapters.git.staged import capture_staged
            return capture_staged(candidate, path, index_file=index)
        if kind == "git.workspace":
            from ledgislate.adapters.files.workspace import capture_workspace
            return capture_workspace(candidate, path, untracked=True,
                                     store=root if retain else None)
        from ledgislate.adapters.files.workspace import capture_fileset
        return capture_fileset(candidate, path, tuple(include),
                               store=root if retain else None)

    def commit_modes(self):
        from ledgislate.adapters.git.invocation import capabilities
        return capabilities()

    def run_candidate(self, root, case_id, ticket_id, command, *, destination=None,
                      workspace=None, require_immutable=True, capture_policy=None,
                      cancel=None, duration_clock=None, environment=None):
        """Run only an explicitly supplied command against a ticket's captured inputs."""
        from ledgislate.adapters.files.execution import CandidateExecutionSource
        from ledgislate.execution.runner import execute
        return execute(root, case_id, ticket_id, command,
                       source=CandidateExecutionSource(root), destination=destination,
                       workspace=workspace, require_immutable=require_immutable,
                       capture_policy=capture_policy, cancel=cancel,
                       duration_clock=duration_clock, environment=environment)

    def capture_limit(self, root, max_bytes=None):
        """(bytes, source) of the capture size limit in force (27.01)."""
        import tomllib
        from ledgislate.domain.errors import InvalidRequest
        from ledgislate.services.capture_limits import capture_limit
        data = self.read_file(root, "ledgislate.toml")
        try:
            config = None if data is None else tomllib.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
            raise InvalidRequest(f"ledgislate.toml is invalid: {error}") from None
        return capture_limit(config, max_bytes)

    def _limited(self, root, max_bytes, capture):
        from ledgislate.services.capture_limits import refusal
        from ledgislate.storage.evidence import LimitExceeded
        limit, source = self.capture_limit(root, max_bytes)
        try:
            return capture(limit)
        except LimitExceeded as error:
            raise refusal(error, limit, source) from None

    def capture_report(self, root, path, max_bytes=None):
        """Capture exact report bytes, including an empty malformed report."""
        from ledgislate.storage.evidence import capture_file
        from ledgislate.storage.inspection import evidence_ref
        capture = self.new_id("capture")
        self._limited(root, max_bytes, lambda limit: capture_file(
            root, capture, path, allow_empty=True, limit=limit))
        return evidence_ref(root, capture)

    def validate_report(self, root, case_id, ticket_id, capture_id, *, operation, origin):
        """Validate an owned imported file against its originally issued test plan."""
        from ledgislate.execution.reports import validate_import
        return validate_import(root, case_id, ticket_id, capture_id, operation=operation, origin=origin)

    def context(self, root, path, *, index=None, persist=True):
        from ledgislate.adapters.git.discovery import discover
        from ledgislate.domain.cases import context_name
        from ledgislate.domain.repositories import register
        from ledgislate.storage.registrations import load_registrations, save_registrations
        found = discover(path, index_file=index)
        registrations, digest = load_registrations(root)
        updated, repository, worktree = register(
            registrations, found.observed, repository_id=self.new_id("repository"),
            worktree_id=self.new_id("worktree"))
        from ledgislate.storage.backups import require_rebound
        require_rebound(root, str(repository.id))  # A restored root rebinds explicitly (17.04).
        if persist and updated != registrations:
            save_registrations(root, updated, digest, wait=_writer_wait())
        return context_name(found.key(repository, worktree))

    def capture_evidence(self, root, kind, value, max_bytes=None, capture=None):
        """Capture evidence; a given `capture` ID makes a retry reuse its record (27.06).

        A request derives its capture IDs from its request ID. If the record
        already exists (an earlier attempt captured it), the input is captured
        again only to compare: the same bytes return the existing record and
        nothing new is kept; different bytes conflict.
        """
        from ledgislate.domain.errors import Conflict
        from ledgislate.domain.identity import parse_id
        from ledgislate.storage import evidence
        from ledgislate.storage.inspection import evidence_ref
        store = {"message": evidence.capture_message, "file": evidence.capture_file,
                 "directory": evidence.capture_directory,
                 # 27.01: standard input streams as UTF-8 text, never read whole.
                 "stdin": lambda r, c, v, limit: evidence.capture_stream(r, c, v, text=True,
                                                                          limit=limit)}[kind]
        wanted = self.new_id("capture") if capture is None else parse_id(capture, "capture")
        try:
            prior = evidence.read_capture_metadata(root, wanted) if capture is not None else None
        except Exception:
            prior = None
        if prior is None:
            try:
                self._limited(root, max_bytes, lambda limit: store(root, wanted, value,
                                                                   limit=limit))
                return evidence_ref(root, wanted)
            except Conflict:
                # A concurrent attempt of the same request recorded it first
                # (29.01): compare with its record like any other retry.
                if capture is None:
                    raise
                prior = evidence.read_capture_metadata(root, wanted)
        probe = self.new_id("capture")
        again = self._limited(root, max_bytes, lambda limit: store(root, probe, value,
                                                                   limit=limit))
        evidence.discard(root, probe)
        if (again.object, again.kind) != (prior.object, prior.kind):
            raise Conflict(f"capture {wanted} of this request holds other evidence; use a new "
                           "request ID for different evidence")
        # The same bytes were just supplied and stored again, as for a fresh
        # capture, so the request body binds them the same way even when
        # retention has since deleted the earlier payload; a published request
        # then replays unchanged.
        from ledgislate.domain.results import EvidenceRef
        return EvidenceRef(str(wanted), evidence_ref(root, wanted).kind, "owned_original")


    def evidence_status(self, root, captures):
        # A lossy derivative (16.04) is never usable as original evidence.
        return {capture: "derivative" if row["derived_from"] else row["availability"]
                for capture, row in self.inspect_evidence(root, captures).items()}

    def derive_evidence(self, root, source, transformation, config, document=None):
        """Run or verify a declared transformation outside locks; record the derivative."""
        import json
        from ledgislate.adapters.files.derivatives import derive, verify
        from ledgislate.domain.identity import parse_id
        from ledgislate.storage.evidence import read_capture
        from ledgislate.storage.inspection import record_derivation
        from ledgislate.storage.representations import read_object
        original = parse_id(source, "capture")
        record = read_capture(root, original)  # Verified original bytes, or refused.
        data = read_object(root, record.object)
        if record.kind == "directory" or data is None:
            from ledgislate.domain.errors import InvalidRequest
            raise InvalidRequest("a transformation reads one file or message capture")
        if document is None:
            made = derive(transformation, config, data, capture=source,
                          object_id=str(record.object))
        else:
            made = verify(document, data, capture=source, object_id=str(record.object))
        text = json.dumps(made, sort_keys=True, indent=2) + "\n"
        ref = self.capture_evidence(root, "message", text)
        record_derivation(root, parse_id(ref.capture, "capture"), original,
                          transformation=made["transformation"]["id"], lossy=True,
                          details={"config": made["transformation"]["config"],
                                   "source_object": str(record.object),
                                   "completeness": made["completeness"],
                                   "annotation_unverified": made["annotation"] is not None})
        return {"derivative": ref.capture, "source": source, "document": made}

    def inspect_evidence(self, root, captures):
        from ledgislate.domain.errors import IntegrityFailure, LedgislateError
        from ledgislate.domain.identity import parse_id
        from ledgislate.storage.inspection import Inspector
        # One inspection for all of them: each object hashed once, and the
        # derivation records read once (30.05).
        inspector = Inspector(root)
        rows = {}
        for capture in captures:
            try:
                found = inspector.inspect(parse_id(capture, "capture"))
            except IntegrityFailure as error:  # A damaged record, not merely absent.
                rows[capture] = {"ownership": "unknown", "availability": "corrupt",
                                 "detail": error.message, "withdrawal": None,
                                 "derived_from": None}
            except LedgislateError as error:
                rows[capture] = {"ownership": "unknown", "availability": "missing",
                                 "detail": error.message, "withdrawal": None,
                                 "derived_from": None}
            else:
                rows[capture] = {"ownership": found.ownership, "availability": found.availability,
                                 "detail": found.detail, "withdrawal": found.withdrawal,
                                 "derived_from": found.derived_from}
        return rows

    def candidate_blob(self, root, context, candidate, identity, max_bytes):
        """One file's bytes in a captured candidate, by its recorded blob identity.

        Retained candidate bytes are used when present; otherwise the stored Git
        object is read from the case's registered repository, running nothing.
        Returns (bytes or None, detail); None means unavailable here.
        """
        reader = self.blob_reader(root, context, candidate)
        try:
            return reader.read(identity, max_bytes)
        finally:
            reader.close()

    def blob_reader(self, root, context, candidate):
        """A reader of one candidate's blobs for one request (30.11).

        The repository is resolved once and every Git object is read through one
        `cat-file --batch` session; close it when the request is done.
        """
        return _CandidateBlobs(root, context, candidate)

    def tracked_catalogue(self, root, context, candidate, path, max_bytes):
        def row(state, identity=None, data=None, detail=""):
            return {"state": state, "identity": identity, "data": data, "detail": detail}

        from ledgislate.domain.candidates import GIT_BLOB_KINDS
        if candidate.kind not in GIT_BLOB_KINDS:
            return row("unsupported", detail=f"a {candidate.kind} candidate has no tracked files")
        wanted = path.encode("utf-8")
        entry = next((e for e in candidate.inventory.entries if e.path == wanted), None)
        if entry is None or entry.type != "file":
            return row("missing", detail=f"{path} is not a file in candidate {candidate.id}")
        data, detail = self.candidate_blob(root, context, candidate, entry.identity, max_bytes)
        if data is None:
            state = "unsupported" if "not a registered repository" in detail else "unreadable"
            return row(state, entry.identity, detail=detail)
        return row("found", entry.identity, data)

    def withdraw_evidence(self, root, capture, reason, request):
        from ledgislate.domain.identity import parse_id
        from ledgislate.storage.inspection import withdraw
        return withdraw(root, parse_id(capture, "capture"), reason, request=request)

    def withdrawals(self, root):
        from ledgislate.storage.inspection import load_withdrawals
        return load_withdrawals(root)

    def now(self):
        import time
        return int(time.time())

    def head(self, path):
        from ledgislate.adapters.git.discovery import discover
        head = discover(path).head
        return {"kind": head.state, "ref": head.ref, "commit": head.commit}

    def inspect_commit(self, path, commit, ref):
        from ledgislate.adapters.git.verify import inspect_commit
        return inspect_commit(path, commit, ref)

    def action_adapter(self, kind):
        # Imported only once a kind is selected; never during reads or listings.
        if kind == "git.commit":
            from ledgislate.adapters.git.commit_action import GitCommitAction
            return GitCommitAction()
        if kind == "artifact.publish":
            from ledgislate.adapters.files.artifact import ArtifactPublication
            return ArtifactPublication()
        if kind == "git.merge":
            from ledgislate.adapters.git.merge_action import GitMergeAction
            return GitMergeAction()
        if kind == "git.squash":
            from ledgislate.adapters.git.merge_action import GitSquashAction
            return GitSquashAction()
        if kind == "git.fast_forward":
            from ledgislate.adapters.git.merge_action import GitFastForwardAction
            return GitFastForwardAction()
        from ledgislate.domain.errors import UnsupportedCapability
        raise UnsupportedCapability(f"no action adapter for {kind!r}")

    # 14.01: hook discovery, owned hook files and their ownership records.
    def hook_context(self, path):
        from ledgislate.adapters.git.hooks import hook_context
        return hook_context(path)

    def hook_script(self, name, state_root, python, runtime):
        from ledgislate.adapters.git.hooks import script
        return script(name, state_root, python, runtime)

    def read_hook(self, path):
        from ledgislate.adapters.git.hooks import read_hook
        return read_hook(path)

    def write_hook(self, path, data):
        from ledgislate.adapters.git.hooks import write_hook
        return write_hook(path, data)

    def remove_hook(self, path, expected):
        from ledgislate.adapters.git.hooks import remove_hook
        return remove_hook(path, expected)

    def hook_manifest(self, root):
        from ledgislate.storage.hooks import load_hook_manifest
        return load_hook_manifest(root)

    def save_hook_manifest(self, root, value, expected):
        from ledgislate.storage.hooks import save_hook_manifest
        return save_hook_manifest(root, value, expected, wait=_writer_wait())

    def retention_inputs(self, root):
        """Cases with their generation, attachments, leases and pins (16.02)."""
        from ledgislate.storage.cases import load_cases_snapshot
        from ledgislate.storage.retention import load_attachments, load_leases, load_pins
        from ledgislate.storage.capture_index import facts_of
        book, generation = load_cases_snapshot(root)
        # Every case's reference facts, from the capture index (31.07).
        return (facts_of(root, book), generation, load_attachments(root), load_leases(root),
                load_pins(root)[0])

    def retention_attachments(self, root):
        from ledgislate.storage.retention import load_attachments
        return load_attachments(root)

    def delete_payloads(self, root, captures, policy, revalidate=None):
        from ledgislate.storage.deletion import delete_payloads
        return delete_payloads(root, captures, policy=policy, revalidate=revalidate,
                               wait=_writer_wait())

    def create_backup(self, root, output):
        from ledgislate.storage.backups import create_backup
        return create_backup(root, output, now=self.now())

    def restore_backup(self, source, destination):
        from ledgislate.storage.backups import restore_backup
        return restore_backup(source, destination)

    def mark_restored(self, root, manifest):
        from ledgislate.storage.backups import mark_restored
        return mark_restored(root, manifest)

    def restore_receipt(self, manifest, cancelled):
        from ledgislate.storage.backups import restore_receipt
        return restore_receipt(manifest, cancelled)

    def rebind_repository(self, root, path, relocate):
        from ledgislate.adapters.git.discovery import discover
        from ledgislate.domain.errors import InvalidRequest
        from ledgislate.domain.repositories import relocate as move, resolve
        from ledgislate.storage.backups import mark_rebound
        from ledgislate.storage.registrations import load_registrations, save_registrations
        found = discover(path)
        registrations, digest = load_registrations(root)
        if relocate is not None:
            save_registrations(root, move(registrations, relocate, found.observed), digest)
            repository = str(relocate)
        else:
            known, _ = resolve(registrations, found.observed)  # A moved one conflicts.
            if known is None:
                raise InvalidRequest(f"{path} matches no restored registration; it registers "
                                     "as a new repository without rebinding")
            repository = str(known.id)
        marker = mark_rebound(root, repository)
        return {"repository": repository, "path": path, "relocated": relocate is not None,
                "rebound": marker["rebound"],
                "remaining": sorted(set(marker["repositories"]) - set(marker["rebound"]))}

    def imported_cases(self, root):
        from ledgislate.storage.cases import imported_cases
        return imported_cases(root)

    def export_records(self, root, cases, metadata_only):
        from ledgislate.storage.portable import export_records
        return export_records(root, cases, metadata_only=metadata_only)

    def export_to(self, root, output, cases, metadata_only):
        """Stream the archive into a new file (27.04); its size and manifest."""
        from ledgislate.storage.portable import export_to
        return export_to(root, output, cases, metadata_only=metadata_only)

    def write_new_file(self, path, data):
        import os
        from ledgislate.domain.errors import InvalidRequest, StorageFailure
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                                 | os.O_CLOEXEC, 0o600)
        except FileExistsError:
            raise InvalidRequest(f"{path} already exists; exports never overwrite") from None
        except OSError as error:
            raise StorageFailure(f"cannot create {path}: {error.strerror}") from None
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(descriptor, view):]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def plan_import(self, root, data, attach):
        from ledgislate.storage.portable import plan_import
        return plan_import(root, data, attach=attach)

    def stage_import(self, root, plan):
        from ledgislate.storage.files import collection_guard
        from ledgislate.storage.portable import stage_import
        with collection_guard(root):
            return stage_import(root, plan)

    def import_receipt(self, plan):
        from ledgislate.storage.portable import import_receipt
        return import_receipt(plan)

    def diagnose_state(self, root, payloads, grace, recent=None, progress=None):
        from ledgislate.storage.repair import diagnose
        return diagnose(root, now=self.now(), payloads=payloads, grace=grace, recent=recent,
                        progress=progress)

    def recover_state(self, root, reclaim_staging, grace):
        from ledgislate.storage.lifetimes import reclaim
        from ledgislate.storage.recovery import recover, recreate_lost_locks
        from ledgislate.storage.representations import recover_packs
        # A lost lock is recreated only here, by explicit recovery (32.02).
        recreated = recreate_lost_locks(root, now=self.now(), wait=_writer_wait())
        acted = recover(root, wait=_writer_wait())
        result = {"locks_recreated": recreated,
                  "publication": {"state": acted.state, "operation": acted.operation,
                                  "detail": acted.detail},
                  "packs": recover_packs(root, wait=_writer_wait()), "staging": None,
                  "not_touched": "external actions, maintenance applies and anything "
                                 "unrecognized; see 'ledgislate diagnose'"}
        if reclaim_staging:
            done = reclaim(root, now=self.now(), grace=grace, wait=_writer_wait())
            result["staging"] = {"abandoned_captures": list(done.abandoned_captures),
                                 "deleted_objects": [str(o) for o in done.deleted_objects],
                                 "expired_holds": list(done.expired_holds),
                                 "stale_temporaries": list(done.stale_temporaries)}
        return result

    def rebuild_preview(self, root, restore, accept_loss):
        from ledgislate.storage.repair import rebuild_plan
        plan = rebuild_plan(root, restore_earlier=restore, accept_loss=accept_loss)
        return {"dry_run": True, "republished": plan["republished"],
                "restored": plan["restored"], "lost": plan["lost"],
                "changed": bool(plan["changes"])}

    def loss_preview(self, root, progress=None):
        from ledgislate.storage.losses import plan
        return plan(root, progress=progress)

    def accept_loss(self, root, operation, confirm, expected, progress=None):
        from ledgislate.storage.losses import accept
        result = accept(root, operation, confirm=confirm, expected=expected,
                        progress=progress, wait=_writer_wait())
        self.publications.append({"state": "replayed" if result["replayed"] else "published",
                                  "generation": result["generation"], "sequence": result["sequence"]})
        return result

    def rebuild_projections(self, root, operation, restore, accept_loss):
        from ledgislate.storage.repair import rebuild_projections
        return rebuild_projections(root, operation, restore_earlier=restore,
                                   accept_loss=accept_loss, wait=_writer_wait())

    def history_page(self, book, case_id, case, withdrawals, *, offset, limit, kinds=()):
        from ledgislate.storage.case_pages import history_page
        return history_page(book, case_id, case, withdrawals, offset=offset, limit=limit,
                            kinds=kinds)

    def evidence_page(self, book, case_id, *, offset, limit):
        from ledgislate.storage.case_pages import evidence_page
        return evidence_page(book, case_id, offset=offset, limit=limit)

    def upgrade_format(self, root, operation):
        from ledgislate.storage.versions import upgrade
        return upgrade(root, operation)

    def migrate_cases(self, root, operation):
        from ledgislate.storage.migration import migrate_cases
        result = migrate_cases(root, operation, wait=_writer_wait())
        if result["generation"] is not None:
            self.publications.append({"state": "replayed" if result["replayed"] else "published",
                                      "generation": result["generation"],
                                      "sequence": result["sequence"]})
        return result

    def verify_integrity(self, root, payloads, recent=None, progress=None):
        from ledgislate.storage.integrity import verify
        return verify(root, payloads=payloads, recent=recent, progress=progress)

    def collection_guard(self, root):
        from ledgislate.storage.files import collection_guard
        return collection_guard(root, exclusive=True)

    def maintenance_intents(self, root):
        from ledgislate.storage.maintenance import read_intents
        return read_intents(root)

    def write_maintenance_intent(self, root, plan, value):
        from ledgislate.storage.maintenance import write_intent
        return write_intent(root, plan, value)

    def record_maintenance_run(self, root, name, value):
        from ledgislate.storage.maintenance import write_run
        return write_run(root, name, value)

    def maintenance_runs(self, root):
        from ledgislate.storage.maintenance import read_runs
        return read_runs(root)

    def clear_maintenance_intent(self, root, plan):
        from ledgislate.storage.maintenance import clear_intent
        return clear_intent(root, plan)

    def metadata_usage(self, root):
        """Metadata files and bytes by kind; reads no file but the head manifest (31.06)."""
        from ledgislate.storage.metadata import usage
        return usage(root)

    def object_storage(self, root, digests):
        """Representation and stored bytes from metadata; no payload is read (27.02)."""
        from ledgislate.storage.representations import storage_sizes
        return storage_sizes(root, digests)

    def object_packed_size(self, root, digest):
        """The exact packed size of a loose object; reads and compresses it."""
        from ledgislate.storage.representations import packed_size
        return packed_size(root, digest)

    def object_representations(self, root, digests):
        from ledgislate.domain.identity import parse_digest
        from ledgislate.storage.representations import representation
        return {d: representation(root, parse_digest(d)) for d in digests}

    def tombstoned(self, root):
        import os
        folder = root.path / "tombstones"
        return ({n[:-5] for n in os.listdir(folder) if n.endswith(".json")}
                if folder.is_dir() else set())

    def purge_metadata(self, root, capture):
        from ledgislate.domain.holds import references_from
        from ledgislate.storage.capture_index import current_facts
        from ledgislate.storage.deletion import purge_metadata
        referenced = set(references_from(current_facts(root)))
        return purge_metadata(root, capture, referenced=referenced)

    def pack_objects(self, root, digests, pack):
        from ledgislate.storage.representations import pack_objects
        return pack_objects(root, digests, pack=pack, wait=_writer_wait())

    def recover_packs(self, root):
        from ledgislate.storage.representations import recover_packs
        return recover_packs(root, wait=_writer_wait())

    def retention_pins(self, root):
        from ledgislate.storage.retention import load_pins
        return load_pins(root)

    def save_retention_pins(self, root, pins, expected):
        from ledgislate.storage.retention import save_pins
        return save_pins(root, pins, expected, wait=_writer_wait())

    def load_lineage(self, root):
        from ledgislate.storage.lineage import load_lineage
        return load_lineage(root)

    def load_checkout_hints(self, root):
        from ledgislate.storage.lineage import load_checkout_hints
        return load_checkout_hints(root)

    def rewrite_repository(self, root, path):
        """The registered repository identity and object format of `path`."""
        from ledgislate.adapters.git.discovery import discover
        context = self.context(root, path)
        return context.split("/", 1)[0], discover(path).observed.object_format

    def commit_labels(self, path, commits):
        from ledgislate.adapters.git.verify import labels
        return labels(path, tuple(commits))

    def reflog_moves(self, path):
        from ledgislate.adapters.git.verify import reflog_moves
        return reflog_moves(path)

    def patch_ids(self, path, commits):
        from ledgislate.adapters.git.verify import patch_ids
        return patch_ids(path, tuple(commits))

    def object_present(self, path, object_id):
        from ledgislate.adapters.git.hooks import object_present
        return object_present(path, object_id)

    def hook_head(self, path):
        from ledgislate.adapters.git.hooks import head
        return head(path)

    def save_spool_entry(self, root, value):
        from ledgislate.storage.hooks import save_spool_entry
        return save_spool_entry(root, value)

    def load_spool(self, root):
        from ledgislate.storage.hooks import load_spool
        return load_spool(root)

    def remove_spool_entry(self, root, entry_id):
        from ledgislate.storage.hooks import remove_spool_entry
        return remove_spool_entry(root, entry_id)

    def merge_state(self, path):
        from ledgislate.adapters.git.integration import merge_state
        return merge_state(path)

    def index_tree(self, path, index=None):
        from ledgislate.adapters.git.integration import index_tree
        return index_tree(path, index_file=index)

    def merge_config(self):
        from ledgislate.adapters.git.integration import MERGE_CONFIG
        return MERGE_CONFIG

    def ref_value(self, path, ref):
        from ledgislate.adapters.git.verify import ref_value
        return ref_value(path, ref)

    def pin(self, root, request, captures, expires):
        import hashlib
        from ledgislate.domain.errors import IntegrityFailure, InvalidRequest, NotReady
        from ledgislate.domain.identity import TypedID, parse_id
        from ledgislate.storage.lifetimes import bind, handle, hold
        handles = []
        for capture in captures:
            try:
                handles.append(handle(root, parse_id(capture, "capture")))
            except (IntegrityFailure, InvalidRequest) as error:
                raise NotReady(f"evidence {capture} cannot be pinned: {error.message}") from None
        token = TypedID("capture", hashlib.sha256(f"pin:{request}".encode()).hexdigest()[:32])
        hold(root, token, bind(tuple(handles)), expires=expires)
        return str(token)

    def unpin(self, root, token):
        from ledgislate.domain.identity import parse_id
        from ledgislate.storage.lifetimes import release
        release(root, parse_id(token, "capture"))

    def edit_message(self, root, editor, request, header):
        from ledgislate.adapters.files.editor import edit
        return edit(editor, root.path / "drafts", request, header)

    def discard_draft(self, draft):
        from ledgislate.adapters.files.editor import discard
        discard(draft)

    def evidence_object(self, root, capture):
        from ledgislate.domain.identity import parse_id
        from ledgislate.storage.evidence import read_capture
        return str(read_capture(root, parse_id(capture, "capture")).object)

    def recorded_evidence_object(self, root, capture):
        from ledgislate.domain.identity import parse_id
        from ledgislate.storage.evidence import read_capture_metadata
        return str(read_capture_metadata(root, parse_id(capture, "capture")).object)

    def evidence_entries(self, root, capture):
        from ledgislate.domain.identity import parse_id
        from ledgislate.storage.evidence import directory_manifest, read_capture
        record = read_capture(root, parse_id(capture, "capture"))
        if record.kind != "directory":
            return {"kind": record.kind, "size": record.size, "entries": ()}
        manifest = directory_manifest(root, record)
        return {"kind": "directory", "size": record.size, "entries": tuple(
            (bytes.fromhex(path), kind, size) for path, kind, _mode, _identity, size
            in manifest["entries"])}


def main(argv: Sequence[str] | None = None) -> int:
    return cli_main(sys.argv[1:] if argv is None else list(argv), ledger=FileLedger())


__all__ = ["FileLedger", "main"]


class _CandidateBlobs:
    """`FileLedger.blob_reader`: retained bytes first, then one Git session (30.11)."""

    def __init__(self, root, context, candidate):
        self.root, self.context, self.candidate = root, context, candidate
        self._owned = self._repository = self._session = None

    def read(self, identity, max_bytes):
        from ledgislate.domain.candidates import GIT_BLOB_KINDS, retained_git_blobs
        from ledgislate.domain.errors import LedgislateError
        if self.candidate.kind not in GIT_BLOB_KINDS:
            return None, f"a {self.candidate.kind} candidate has no stored blobs"
        try:
            if self._owned is None:
                self._owned = dict(retained_git_blobs(self.candidate))
            if identity in self._owned:
                from ledgislate.storage.representations import read_object
                data = read_object(self.root, self._owned[identity])
                if data is not None:
                    if len(data) > max_bytes:
                        return None, f"{identity} is over the {max_bytes}-byte limit"
                    return data, ""
            if self._repository is None:
                from ledgislate.storage.registrations import load_registrations
                repository = self.context.split("/", 1)[0]
                registrations, _ = load_registrations(self.root)
                known = next((r for r in registrations.repositories
                              if str(r.id) == repository), None)
                self._repository = known if known is not None else False
            if self._repository is False:
                return None, "the case's context is not a registered repository"
            if self._session is None:
                from ledgislate.adapters.git.blobs import BlobSession
                self._session = BlobSession(self._repository.common_dir)
            data = self._session.read(identity, max_bytes=max_bytes)
        except LedgislateError as error:
            return None, error.message
        if data is None:
            return None, f"object {identity} is not in the repository"
        return data, ""

    def __call__(self, identity, max_bytes=None):
        from ledgislate.services.normalizers import MAX_BYTES
        return self.read(identity, MAX_BYTES if max_bytes is None else max_bytes)[0]

    def close(self):
        if self._session is not None:
            self._session.close()
            self._session = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
