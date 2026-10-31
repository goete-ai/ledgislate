"""Ledger commands: thin argument handling over services and the Ledger port.

State-root precedence is explicit `--state-root`, then the LEDGISLATE_STATE_ROOT
environment variable; there is no discovery and no default. A context comes
from `--repository PATH` (registered as a repository and worktree) or an
explicit `--context none:NAME`; the current directory is never assumed. A
mutation takes `--request-id`, or receives a generated one in its receipt so a
retry can repeat it exactly.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import os
import sys

from ledgislate.domain.adoption import adopt, decision_json as adoption_json
from ledgislate.domain.cases import CaseBook, open_case, select_case
from ledgislate.domain.contracts import Gate, Projection, Qualification
from ledgislate.domain.coverage import InputPolicy, parse_input_policy
from ledgislate.domain.errors import (Conflict, IntegrityFailure, InvalidRequest, LedgislateError,
                                      NotReady, StorageFailure)
from ledgislate.domain.identity import TypedID, canonical_json, parse_id
from ledgislate.services.invalidation import gate_projections
from ledgislate.services.policy import capture_policy, create_qualification
from ledgislate.domain.refresh import freeze_policy
from ledgislate.services import commit_capture

from .locations import temporary_root

COMMANDS = ("init", "begin", "select", "cases", "run", "import-report", "result", "commit-modes")
ENVIRONMENT = "LEDGISLATE_STATE_ROOT"


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # argparse would print usage and exit the process.
        raise InvalidRequest(message)

    def parse_args(self, args=None, namespace=None):
        try:
            return super().parse_args(args, namespace)
        except argparse.ArgumentError as error:
            raise InvalidRequest(str(error)) from None


def _parser(command: str) -> _Parser:
    parser = _Parser(prog=f"ledgislate {command}", add_help=False, allow_abbrev=False,
                     exit_on_error=False)
    parser.add_argument("--json", action="store_true")
    if command != "init":
        parser.add_argument("--state-root")
    return parser


def state_root(value: str | None) -> str:
    chosen = value or os.environ.get(ENVIRONMENT)
    if not chosen:
        raise InvalidRequest(f"no state root: pass --state-root or set {ENVIRONMENT}")
    if not os.path.isabs(chosen):
        raise InvalidRequest("the state root is an absolute path")
    return chosen


def operation_for(request_id: str) -> TypedID:
    """A stable operation identity for a caller's request ID."""
    return TypedID("operation", hashlib.sha256(request_id.encode()).hexdigest()[:32])


def _request(args, ledger) -> str:
    if args.request_id is not None:
        if not args.request_id.strip():
            raise InvalidRequest("--request-id is nonblank")
        return args.request_id
    return str(ledger.new_id("operation"))


def _environment_options(parser) -> None:
    """Explicit declarations only; parsing these options never launches a runner."""
    parser.add_argument("--environment-file")
    parser.add_argument("--env", action="append", default=[])


def _input_environment(args, ledger):
    """Bind the same redacted declarations accepted by run, without observing code.

    An omitted dimension remains unknown. Caller JSON cannot supply observations,
    and omitted options preserve historical begin/refresh request identities.
    """
    if args.environment_file is None and not args.env:
        return None
    from ledgislate.services.execution import environment_declarations, read_document
    declarations = environment_declarations(read_document(ledger.read_path(args.environment_file))
                                            if args.environment_file is not None else {})
    variables = tuple(tuple(item.split("=", 1)) for item in args.env)
    return declarations.snapshot(variables=variables)


def _environment_fields(environment) -> dict:
    if environment is None:
        return {}
    from ledgislate.domain.codec import encode
    return {"environment_snapshot": encode(environment),
            "environment_identity": environment.content_id}


def _config(ledger, root) -> dict | None:
    import tomllib
    data = ledger.read_file(root, "ledgislate.toml")
    if data is None:
        return None
    try:
        return tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise InvalidRequest(f"ledgislate.toml is invalid: {error}") from None


def input_policy(ledger, root) -> InputPolicy:
    config = _config(ledger, root)
    return InputPolicy((), (), ()) if config is None else parse_input_policy(config)


def blob_reader(ledger, root, context, candidate):
    """File bytes of one candidate by blob identity, for gate normalizers (24.02).

    One reader per request (30.11): the repository is resolved once and its
    objects are read through one Git session, closed when the reader is.
    """
    from ledgislate.services.normalizers import MAX_BYTES
    if hasattr(ledger, "blob_reader"):
        return ledger.blob_reader(root, context, candidate)
    return lambda identity: ledger.candidate_blob(root, context, candidate, identity,
                                                  MAX_BYTES)[0]


def tracked_of(ledger, root):
    """The repository-relative catalogue this state root follows (23.03), or None."""
    from ledgislate.services.tracked_catalogue import tracked_setting
    from ledgislate.domain.coverage import unclassified
    config = _config(ledger, root)
    tracked = tracked_setting(config)
    # With tracked rules (26.01) the rules a case freezes classify the catalogue.
    if tracked is not None and rules_of(ledger, root) is None and unclassified(
            tracked.path.encode("utf-8"), parse_input_policy(config)):
        # Otherwise every catalogue edit would be an unknown input change that
        # invalidates required gates; its effect belongs to `policy refresh`.
        raise InvalidRequest(f"the tracked catalogue {tracked.path} must be classified, "
                             "normally in [[coverage.irrelevant]], so catalogue edits reach "
                             "gates only through policy refresh")
    return tracked


def rules_of(ledger, root):
    """The repository-relative input rules this state root follows (26.01), or None."""
    from ledgislate.services.tracked_rules import rules_setting
    return rules_setting(_config(ledger, root))


def case_policy(ledger, root, case) -> InputPolicy:
    """The input rules in force for a case: those it froze (26.01), else the state root's."""
    from ledgislate.services.tracked_rules import frozen
    rules = None if case is None else frozen(case)
    return input_policy(ledger, root) if rules is None else rules


def rules_json(revision, source: str = "tracked") -> dict:
    return {"source": source, "path": revision.path, "blob": revision.blob,
            "candidate": revision.candidate}


def tracked_fields(ledger, root, case) -> dict:
    """How followed tracked files differ from what the case froze; read-only."""
    from ledgislate.services.tracked_catalogue import compare
    fields = {}
    tracked = tracked_of(ledger, root)
    if tracked is not None:
        row = compare(ledger, root, case, tracked)
        change = row.pop("change")
        fields["tracked_catalogue"] = {**row, "change": None if change is None
                                       else _change_json(change)}
    rules = rules_of(ledger, root)
    if rules is not None:
        from ledgislate.services.tracked_rules import compare as compare_rules
        fields["tracked_rules"] = compare_rules(
            ledger, root, case, rules, input_policy(ledger, root),
            catalogue=None if tracked is None else tracked.path)
    elif case.rules:
        # The case keeps the rules it froze although the state root stopped following them.
        fields["tracked_rules"] = {"state": "not_followed", "frozen": rules_json(case.rules[-1]),
                                   "detail": "the state root no longer follows tracked rules; "
                                             "this case keeps the rules it froze"}
    return fields


SUBJECTS = ("git.branch", "git.integration")
MODES = ("merge", "squash", "fast-forward")


def _subject_options(parser) -> None:
    """Branch and integration subjects (13.01); identity is tips, never labels."""
    parser.add_argument("--branch")
    parser.add_argument("--integrate")
    parser.add_argument("--into")
    parser.add_argument("--mode", choices=MODES)
    parser.add_argument("--strategy-option", action="append", default=[])
    parser.add_argument("--merge-base")


def subject_of(args, previous=None) -> tuple[str, dict] | None:
    """The explicit branch/integration subject, defaulting to a previous capture's.

    A refresh without labels reuses the recorded ref names, mode and options
    only to find the subject again; a renamed or deleted label must be named.
    """
    branch, source = getattr(args, "branch", None), getattr(args, "integrate", None)
    into, mode = getattr(args, "into", None), getattr(args, "mode", None)
    options = tuple(getattr(args, "strategy_option", None) or ())
    base = getattr(args, "merge_base", None)
    kind = previous.kind if previous is not None and previous.kind in SUBJECTS else None
    if branch and (source or into or mode or options or base):
        raise InvalidRequest("--branch and --integrate/--into describe different subjects")
    if branch or kind == "git.branch":
        if kind not in (None, "git.branch"):
            raise InvalidRequest("this case qualifies an integration, not a branch")
        recorded = dict(previous.provenance.facts) if previous is not None else {}
        return "git.branch", {"ref": branch or recorded["source_ref"]}
    if source or into or mode or options or base or kind == "git.integration":
        if kind not in (None, "git.integration"):
            raise InvalidRequest("this case qualifies a branch, not an integration")
        recorded = dict(previous.provenance.facts) if previous is not None else {}
        context = dict(previous.context) if previous is not None else {}
        source = source or recorded.get("source_ref")
        into = into or recorded.get("destination_ref")
        if not source or not into:
            raise InvalidRequest("an integration names --integrate SOURCE and --into DESTINATION")
        if previous is not None and not options and not getattr(args, "strategy_option", None):
            options = tuple(json.loads(context.get("strategy_options", "[]")))
        # An explicitly chosen merge base is reused only while it still is one.
        base = base or (context["merge_base"].split(":", 1)[1] if "merge_base" in context
                        else None)
        return "git.integration", {"integration": (source, into, mode or context.get("mode")
                                                   or "merge", options, base)}
    return None


def capture_subject(ledger, root, args, candidate_id, previous=None, *, retain=True):
    explicit = any(getattr(args, name, None) for name in
                   ("branch", "integrate", "into", "mode", "strategy_option", "merge_base"))
    resolving = getattr(args, "resolution", False) or (
        previous is not None and not explicit
        and dict(previous.context).get("resolution") == "index")
    if resolving:
        # A stopped merge's staged resolution, recaptured exactly (13.03).
        if previous is None or previous.kind != "git.integration" or explicit:
            raise InvalidRequest("--resolution recaptures this integration case's stopped merge "
                                 "and takes no other subject options")
        if args.repository is None:
            raise InvalidRequest("a resolution is captured from --repository")
        return ledger.capture(root, "git.integration", candidate_id, args.repository,
                              retain=retain, resolution=previous)
    found = subject_of(args, previous)
    if found is None:
        raise InvalidRequest("name --branch, or --integrate with --into")
    if args.repository is None:
        raise InvalidRequest("a branch or integration is captured from --repository")
    kind, options = found
    try:
        return ledger.capture(root, kind, candidate_id, args.repository, retain=retain,
                              **options)
    except InvalidRequest as error:
        raise InvalidRequest(error.message + "; a renamed or deleted label must be named "
                             "explicitly (--branch, --integrate, --into)") from None


def subject_fields(candidate) -> dict:
    return ({"subject": [candidate.kind, [list(pair) for pair in candidate.context]]}
            if candidate.kind in SUBJECTS else {})


def context_of(args, ledger, root) -> str:
    if (args.repository is None) == (args.context is None):
        raise InvalidRequest("name exactly one of --repository PATH or --context none:NAME")
    if args.context is not None:
        if not args.context.startswith("none:") or len(args.context) <= 5:
            raise InvalidRequest("--context names an explicit non-Git context as none:NAME")
        return args.context
    if not os.path.isabs(args.repository):
        raise InvalidRequest("--repository is an absolute path")
    # Inspection resolves a repository without registering it (18.04).
    running = _RUNNING[-1] if _RUNNING else None
    return ledger.context(root, args.repository, index=args.index,
                          persist=running not in _READ_ONLY)


# Commands that only read a case; every other command resolving a case changes
# it or acts on it, which an imported case refuses up front (17.03).
_READS_CASE = frozenset({"check", "status", "history", "evidence", "impact", "attempt.show",
                         "action.verify", "action.diagnose", "action.uses"})
# Commands that never write state, even a first repository registration (18.04).
_READ_ONLY = _READS_CASE | {"cases"}
_RUNNING: list[str] = []


def run(command: str, argv: list[str], ledger) -> tuple[dict, int]:
    """Run one ledger command; returns (result, exit status)."""
    sub = argv[0] if argv and not argv[0].startswith("-") else None
    _RUNNING.append(f"{command}.{sub}" if sub else command)
    try:
        return _run(command, argv, ledger)
    finally:
        _RUNNING.pop()


def _run(command: str, argv: list[str], ledger) -> tuple[dict, int]:
    if command == "commit-modes":
        parser = _parser(command)
        parser.parse_args(argv)
        return ledger.commit_modes(), 0
    if command == "completion":  # Metadata only: no state root, ledger or repository.
        from .completion import script
        parser = _Parser(prog="ledgislate completion", add_help=False, allow_abbrev=False,
                         exit_on_error=False)
        parser.add_argument("--json", action="store_true")
        parser.add_argument("--state-root")  # Accepted for uniform scripts; never read.
        parser.add_argument("shell")
        args = parser.parse_args(argv)
        return {"shell": args.shell, "script": script(args.shell)}, 0
    if command in ("run", "import-report", "result") or (command == "attempt" and argv[:1] == ["show"]):
        from .execution import dispatch
        return dispatch(command, argv, ledger)
    if command in RECORDING:
        return run_recording(command, argv, ledger)
    if command in ANALYSIS:
        return run_analysis(command, argv, ledger)
    if command in INSPECTION:
        return run_inspection(command, argv, ledger)
    if command in REQUESTS:
        return run_request(command, argv, ledger)
    if command == "policy":
        return run_policy(argv, ledger)
    if command == "close":
        return run_close(argv, ledger)
    if command == "git":
        from .git import run_git
        return run_git(argv, ledger)
    if command == "link":
        return run_link(argv, ledger)
    if command == "hooks":
        from .hooks import run_hooks
        return run_hooks(argv, ledger)
    if command == "rewrite":
        from .rewrite import run_rewrite
        return run_rewrite(argv, ledger)
    if command == "retention":
        from .retention import run_retention
        return run_retention(argv, ledger)
    if command == "maintenance":
        from .maintenance import run_maintenance
        return run_maintenance(argv, ledger)
    if command == "verify":
        return run_verify(argv, ledger)
    if command == "accept-loss":
        return run_accept_loss(argv, ledger)
    if command in ("diagnose", "recover", "rebuild"):
        return run_repair(command, argv, ledger)
    if command == "migrate-cases":
        return run_migrate_cases(argv, ledger)
    if command in ("export", "import"):
        from .portable import run_export, run_import
        return (run_export if command == "export" else run_import)(argv, ledger)
    if command in ("backup", "restore", "rebind"):
        from .backups import run_backup, run_rebind, run_restore
        return {"backup": run_backup, "restore": run_restore,
                "rebind": run_rebind}[command](argv, ledger)
    parser = _parser(command)
    if command == "init":
        parser.add_argument("--state-root")
        parser.add_argument("--source-root", action="append", default=[])
        parser.add_argument("--allow-inside-source", action="store_true")
        parser.add_argument("--exclude", action="append", default=[])
        args = parser.parse_args(argv)
        created = ledger.create_root(state_root(args.state_root),
                                     source_roots=tuple(args.source_root),
                                     allow_inside_source=args.allow_inside_source,
                                     excludes=tuple(args.exclude))
        return {**created, "temporary_root": temporary_root(created["state_root"])}, 0
    if command == "cases":
        parser.add_argument("--repository")
        parser.add_argument("--index")
        parser.add_argument("--context")
        parser.add_argument("--archived", action="store_true")
        args = parser.parse_args(argv)
        root = ledger.admit_root(state_root(args.state_root))
        book = ledger.load_cases(root)
        # Listing rows come from the case index, not by decoding each case (30.08).
        if args.repository is None and args.context is None:
            rows = book.summaries()
        else:
            rows = book.summaries(context_of(args, ledger, root), archived=args.archived)
        imported = ledger.imported_cases(root)
        return {"cases": [{"id": r["id"], "context": r["context"], "state": r["state"],
                           "archived": r["archived"], "current": r["current"],
                           "imported": r["id"] in imported, "profile": r["profile"]}
                          for r in rows]}, 0
    parser.add_argument("--repository")
    parser.add_argument("--index")
    parser.add_argument("--context")
    parser.add_argument("--request-id")
    if command == "select":
        parser.add_argument("--qualification", required=True)
        args = parser.parse_args(argv)
        root = ledger.admit_root(state_root(args.state_root))
        context = context_of(args, ledger, root)
        case_id = parse_id(args.qualification, "qualification")
        request = _request(args, ledger)
        ledger.transact(root, operation_for(request), canonical_json(
            {"select": str(case_id), "context": context}),
            lambda book: select_case(book, context, case_id))
        return {"selected": str(case_id), "context": context, "request_id": request}, 0
    # begin
    parser.add_argument("--profile", required=True)
    parser.add_argument("--catalogue")
    parser.add_argument("--path")
    parser.add_argument("--include", action="append", default=[])
    parser.add_argument("--qualification")
    parser.add_argument("--no-select", action="store_true")
    parser.add_argument("--successor-of")
    parser.add_argument("--no-adopt", action="store_true")
    parser.add_argument("--predecessor-policy", action="store_true")
    parser.add_argument("--commit-args")
    _subject_options(parser)
    _environment_options(parser)
    args = parser.parse_args(argv)
    subject = subject_of(args)
    if subject is not None and (args.commit_args is not None or args.path or args.context):
        raise InvalidRequest("a branch or integration case is captured from --repository only")
    if (args.no_adopt or args.predecessor_policy) and args.successor_of is None:
        raise InvalidRequest("--no-adopt and --predecessor-policy apply to --successor-of")
    if args.predecessor_policy and args.catalogue:
        raise InvalidRequest("--predecessor-policy freezes the predecessor's revision; "
                             "it takes no --catalogue")
    root = ledger.admit_root(state_root(args.state_root))
    environment = _input_environment(args, ledger)
    context = context_of(args, ledger, root)
    if args.predecessor_policy:
        # 23.02: the predecessor's own frozen revision, so its results can be
        # adopted and a later revision reconciled through explicit `policy refresh`.
        predecessor = ledger.load_cases(root).get(parse_id(args.successor_of, "qualification"))
        snapshot = predecessor.qualification.policy
        if snapshot is None or predecessor.qualification.population.profile_id != args.profile:
            raise InvalidRequest("the predecessor has no frozen policy for this profile")
        source, tracked = None, None
    else:
        tracked = None if args.catalogue else tracked_of(ledger, root)
        source = (ledger.read_path(args.catalogue) if args.catalogue
                  else None if tracked is not None else ledger.read_file(root, "GATES.md"))
        if source is None and tracked is None:
            raise InvalidRequest("no catalogue: pass --catalogue or add GATES.md to the "
                                 "state root")
        snapshot = capture_policy(source, args.profile) if source is not None else None
    policy = input_policy(ledger, root)
    request = _request(args, ledger)
    case_id = (parse_id(args.qualification, "qualification") if args.qualification
               else TypedID("qualification", operation_for("case:" + request).value))
    candidate_id = TypedID("candidate", operation_for("candidate:" + request).value)
    if args.context is not None:
        if args.commit_args is not None:
            raise InvalidRequest("--commit-args needs a Git repository")
        if not args.path or not args.include:
            raise InvalidRequest("a non-Git case captures --path DIR with --include relative paths")
        candidate = ledger.capture(root, "fileset", candidate_id, args.path,
                                   include=tuple(args.include))
    elif subject is not None:
        candidate = capture_subject(ledger, root, args, candidate_id)
    else:
        candidate = commit_capture.capture(ledger, root, candidate_id, args.repository,
                                           index=args.index, document=args.commit_args)
    catalogue = {"source": "predecessor" if args.predecessor_policy
                 else "file" if args.catalogue else "state_root"}
    if snapshot is None:
        # 23.03: the catalogue tracked in the repository, read from this very candidate.
        from ledgislate.services.tracked_catalogue import source as tracked_source
        source, found = tracked_source(ledger, root, context, candidate, tracked)
        snapshot = capture_policy(source, args.profile)
        catalogue = {"source": "tracked", "path": tracked.path, "blob": found["identity"]}
    frozen_rules, rules_row = (), None
    followed = rules_of(ledger, root)
    if followed is not None:
        # 26.01: the input rules tracked in the repository, frozen into the case.
        from ledgislate.domain.tracked_rules import RulesRevision
        from ledgislate.services.tracked_rules import frozen, load
        prior = (ledger.load_cases(root).get(parse_id(args.successor_of, "qualification"))
                 if args.predecessor_policy else None)
        if prior is not None and prior.rules:
            frozen_rules, policy = (prior.rules[-1],), frozen(prior)
            rules_row = rules_json(prior.rules[-1], "predecessor")
        else:
            text, policy, blob = load(ledger, root, context, candidate, followed,
                                      catalogue=None if tracked is None else tracked.path)
            frozen_rules = (RulesRevision(followed.path, blob, str(candidate.id), text,
                                          request, "begin"),)
            rules_row = rules_json(frozen_rules[0])
    # A branch or integration case is addressed by its qualification ID; it never
    # becomes the worktree's current commit case.
    select = not args.no_select and subject is None
    active = tuple(i.id for i in snapshot.population.instances if i.requirement != "disabled")
    empty = Qualification(str(case_id), candidate.admitted(), "unfrozen",
                          tuple(Gate(name, 0, Projection(complete=False)) for name in active))
    qualification = (freeze_policy(empty, snapshot) if source is None
                     else create_qualification(empty, source, args.profile))
    adoption: dict = {}

    def change(book: CaseBook) -> CaseBook:
        from dataclasses import replace
        origin = None
        if args.successor_of is not None:
            # A finalized case is never reset in place; its successor is a new case.
            origin = parse_id(args.successor_of, "qualification")
            if book.get(origin).context != context:
                raise InvalidRequest("a successor case belongs to its predecessor's context")
        opened = open_case(book, qualification, context, case_id=case_id,
                           select=select, origin=origin)
        case = replace(opened.get(case_id), candidates=(candidate,), rules=frozen_rules)
        rows = dict(gate_projections(case, candidate, policy, context=candidate.context,
                                     content=blob_reader(ledger, root, context, candidate),
                                     environment=environment))
        case = replace(case, qualification=replace(case.qualification, gates=tuple(
            replace(g, projection=rows[g.id]) for g in case.qualification.gates)))
        book = opened.replaced(case)
        if origin is not None and not args.no_adopt:
            # Evidence availability is read here, under the writer lock.
            statuses = ledger.evidence_status(root, clearing_captures(book.get(origin)))
            book, decisions = adopt(book, case_id, request=request, now=ledger.now(),
                                    evidence=statuses,
                                    imported=str(origin) in ledger.imported_cases(root))
            adoption["rows"] = [adoption_json(row) for row in decisions]
        return book

    body = canonical_json(
        {"begin": str(case_id), "profile": args.profile, "context": context,
         "candidate": str(candidate.content_id), "successor_of": args.successor_of,
         **({"no_adopt": True} if args.no_adopt else {}),
         **({"predecessor_policy": True} if args.predecessor_policy else {}),
         **({"rules": rules_row["blob"]} if rules_row else {}),
         **commit_capture.request_fields(candidate), **subject_fields(candidate),
         **_environment_fields(environment)})
    adopting = args.successor_of is not None and not args.no_adopt
    book = ledger.transact(root, operation_for(request), body, change,
                           **({"receipt": lambda: {"adoption": adoption.get("rows", [])}}
                              if adopting else {}))
    if adopting and "rows" not in adoption:  # A replay: report the original decisions.
        found = ledger.lookup_request(root, operation_for(request), body)
        adoption["rows"] = (found or {}).get("receipt", {}).get("adoption", [])
    case = book.get(case_id)
    return {"qualification": str(case_id), "context": context, "profile": args.profile,
            "policy": case.qualification.policy_id, "candidate": str(candidate.id),
            "candidate_content": str(candidate.content_id),
            "gates": [g.id for g in case.qualification.gates], "kind": candidate.kind,
            "subject": dict(candidate.context) if candidate.kind in SUBJECTS else None,
            "selected": select, "request_id": request, "catalogue": catalogue,
            **({"rules": rules_row} if rules_row else {}),
            **({"adoption": adoption["rows"]} if adopting else {}),
            **_environment_fields(environment)}, 0




# --- 08.02: attempts, recording, checks and refresh --------------------------

from ledgislate.domain.provenance import Origin, origin_from_request  # noqa: E402
from ledgislate.domain.readiness import assess, clearing_captures  # noqa: E402
from ledgislate.domain.results import record_result  # noqa: E402
from ledgislate.domain.tickets import issue_ticket  # noqa: E402
from ledgislate.services.invalidation import refresh_with_policy  # noqa: E402

RECORDING = ("attempt", "record", "done", "check", "refresh")
COMMANDS = COMMANDS + RECORDING
OUTCOMES = ("passed", "failed", "interrupted", "not_run")


def refuse_imported_source(ledger, root, source_id) -> None:
    """Imported results stay imported (17.03): they never clear a local gate."""
    if str(source_id) in ledger.imported_cases(root):
        raise InvalidRequest(f"case {source_id} was imported from another state root; its "
                             "results stay imported and cannot clear a local gate")


def _case_options(parser) -> None:
    parser.add_argument("--qualification")
    parser.add_argument("--repository")
    parser.add_argument("--index")
    parser.add_argument("--context")


def _case_id(args, ledger, root, book) -> TypedID:
    """The named case, or the current case of an explicitly named context."""
    if args.qualification is not None:
        case_id = parse_id(args.qualification, "qualification")
        if not book.has(case_id):
            raise InvalidRequest(f"unknown case: {case_id}")
    elif args.repository is None and args.context is None:
        raise InvalidRequest("name --qualification, or a --repository/--context with a current case")
    else:
        # The ID only (31.08): whatever runs next reads as much of the case as it needs.
        case_id = book.current_id(context_of(args, ledger, root))
        if case_id is None:
            raise InvalidRequest("that context has no current case; name --qualification")
    running = _RUNNING[-1] if _RUNNING else None
    if running not in _READS_CASE and str(case_id) in ledger.imported_cases(root):
        raise InvalidRequest(
            f"case {case_id} was imported from another state root: its receipts stay "
            "imported and cannot be changed, extended or used for local actions here")
    return case_id


def _evidence_options(parser) -> None:
    parser.add_argument("--message", action="append", default=[])
    parser.add_argument("--edit", action="store_true")
    parser.add_argument("--editor")
    parser.add_argument("--file", action="append", default=[])
    parser.add_argument("--directory", action="append", default=[])
    parser.add_argument("--max-bytes", type=int)
    parser.add_argument("--actor", default="cli")
    parser.add_argument("--import-run")
    parser.add_argument("--import-candidate")
    parser.add_argument("--import-epoch", type=int)


STDIN_LIMIT = 64 << 20


def _stdin_reader():
    """A chunk reader over standard input for streamed evidence (27.01); never a terminal."""
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise InvalidRequest("standard input is not available")
    try:
        if stream.isatty():
            raise InvalidRequest("standard input is a terminal; pipe the text in or use --edit")
    except (OSError, ValueError) as error:
        raise InvalidRequest(f"cannot read standard input: {error}") from None
    return stream.read


def _captured(ledger, root, max_bytes, messages, files=(), directories=(), *,
              request: str | None = None) -> list:
    """Capture evidence under the limit in force; '-' streams standard input (27.01).

    With a request ID each capture's ID is derived from it (27.06), so a retried
    request reuses the records its earlier attempt captured instead of adding
    new ones, and different evidence under the same request ID conflicts.
    """
    items = ([("stdin", None) if value == "-" else ("message", value) for value in messages]
             + [(kind, value) for kind, values in (("file", files), ("directory", directories))
                for value in values])

    def capture_id(index):
        return (None if request is None else
                str(TypedID("capture", operation_for(f"capture:{request}:{index}").value)))

    return [ledger.capture_evidence(root, kind, _stdin_reader() if kind == "stdin" else value,
                                    max_bytes=max_bytes, capture=capture_id(index))
            for index, (kind, value) in enumerate(items)]


def _read_stdin() -> bytes:
    """All of standard input, which must be a pipe or file, never a terminal."""
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise InvalidRequest("standard input is not available")
    try:
        if stream.isatty():
            raise InvalidRequest("standard input is a terminal; pipe the text in or use --edit")
        data = stream.read(STDIN_LIMIT + 1)
    except (OSError, ValueError) as error:
        raise InvalidRequest(f"cannot read standard input: {error}") from None
    if len(data) > STDIN_LIMIT:
        raise InvalidRequest(f"standard input exceeds {STDIN_LIMIT} bytes")
    return data


def _one_stdin(*values) -> None:
    """A literal '-' means standard input in documented positions; only one may use it."""
    if sum(value == "-" for group in values for value in group) > 1:
        raise InvalidRequest("only one argument may read standard input ('-')")


def _evidence(args, ledger, root, request: str, header: str) -> tuple[tuple, object]:
    """Capture evidence before any lock; returns the references and an editor draft."""
    _one_stdin(args.message)
    if args.editor is not None and not args.edit:
        raise InvalidRequest("--editor needs --edit")
    for kind, values in (("file", args.file), ("directory", args.directory)):
        for value in values:
            if not os.path.isabs(value):
                raise InvalidRequest(f"--{kind} takes an absolute path; '-' is not read "
                                     "here (use --message - for text)")
    messages = list(args.message)
    draft = None
    if args.edit:
        editor = args.editor or os.environ.get("VISUAL") or os.environ.get("EDITOR")
        if not editor:
            raise InvalidRequest("--edit needs --editor CMD, VISUAL or EDITOR")
        text, draft = ledger.edit_message(root, editor, request, header)
        messages.append(text)
    try:
        refs = _captured(ledger, root, args.max_bytes, messages, args.file, args.directory,
                         request=request)
    except LedgislateError as error:
        if draft is None:
            raise
        raise type(error)(f"{error.message}; draft kept at {draft}") from None
    return tuple(refs), draft


def _origin(args) -> Origin:
    if args.import_run is None:
        if args.import_candidate is not None or args.import_epoch is not None:
            raise InvalidRequest("--import-candidate and --import-epoch need --import-run")
        return origin_from_request({"kind": "manual_assertion", "actor": args.actor})
    request = {"kind": "imported_report", "actor": args.actor, "run": args.import_run}
    if args.import_candidate is not None:
        request["candidate"] = args.import_candidate
    if args.import_epoch is not None:
        request["epoch"] = args.import_epoch
    return origin_from_request(request)


def _ticket_for(case_id: TypedID, request: str) -> TypedID:
    return TypedID("ticket", operation_for(f"ticket:{case_id}:{request}").value)


def run_recording(command: str, argv: list[str], ledger) -> tuple[dict, int]:
    if command == "attempt":
        if not argv or argv[0] not in ("start", "finish"):
            raise InvalidRequest("use 'attempt start' or 'attempt finish'")
        command, argv = f"attempt {argv[0]}", argv[1:]
    parser = _parser(command)
    _case_options(parser)
    if command in ("attempt start", "record", "done"):
        parser.add_argument("--gate", required=True)
        parser.add_argument("--environment", action="append", default=[])
    if command == "attempt start":
        parser.add_argument("--report-plan")
    if command == "attempt finish":
        parser.add_argument("--ticket", required=True)
    if command in ("attempt finish", "record"):
        parser.add_argument("--outcome", required=True, choices=OUTCOMES)
    if command in ("attempt finish", "record", "done"):
        _evidence_options(parser)
        parser.add_argument("--result-id")
    if command in ("attempt start", "attempt finish", "record", "done", "refresh"):
        parser.add_argument("--request-id")
    if command == "refresh":
        parser.add_argument("--commit-args")
        _subject_options(parser)
        parser.add_argument("--resolution", action="store_true")
        _environment_options(parser)
        parser.add_argument("--path")
        parser.add_argument("--include", action="append", default=[])
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    book = ledger.load_cases(root)
    case_id = _case_id(args, ledger, root, book)

    if command == "check":
        # Current state only (31.08): a schema-2 case is read without its history.
        case = book.view(case_id)
        # Only clearing evidence can change readiness (18.02; equal to all captures).
        result = assess(CaseBook((case,)), case_id, now=ledger.now(),
                        evidence=ledger.evidence_status(root, clearing_captures(case)))
        return {"qualification": str(case_id), "ready": result.ready,
                "missing_runtime": list(result.missing_runtime),
                "gates": [{"gate": g.gate, "required": g.required, "outcome": g.outcome,
                           "applicability": g.applicability, "satisfied_by": g.satisfied_by,
                           "ready": g.ready, "reasons": list(g.reasons)} for g in result.gates],
                **weight_fields(case), **imported_fields(ledger, root, case_id),
                **tracked_fields(ledger, root, case)}, (0 if result.ready else 1)

    request = _request(args, ledger)
    operation = operation_for(request)
    if command == "refresh":
        environment = _input_environment(args, ledger)
        case = book.get(case_id)
        kind = case.candidates[-1].kind if case.candidates else "git.commit"
        candidate_id = TypedID("candidate", operation_for("candidate:" + request).value)
        if args.resolution and kind not in SUBJECTS:
            raise InvalidRequest("--resolution applies only to integration cases")
        if kind == "fileset":
            if args.commit_args is not None:
                raise InvalidRequest("--commit-args applies only to Git commit cases")
            if not args.path or not args.include:
                raise InvalidRequest("refreshing a file-set case needs --path and --include")
            candidate = ledger.capture(root, "fileset", candidate_id, args.path,
                                       include=tuple(args.include))
        elif kind in SUBJECTS:
            if args.commit_args is not None:
                raise InvalidRequest("--commit-args applies only to Git commit cases")
            if args.resolution and not any(h.state == "in_progress" for h in case.handoffs):
                raise InvalidRequest("--resolution needs a merge started with 'git merge' "
                                     "that is still in progress for this case")
            candidate = capture_subject(ledger, root, args, candidate_id, case.candidates[-1])
        else:
            if args.repository is None:
                raise InvalidRequest("refreshing a repository case needs --repository")
            if kind == "git.commit":
                candidate = commit_capture.capture(ledger, root, candidate_id, args.repository,
                    index=args.index, document=args.commit_args, previous=case.candidates[-1])
            else:
                if args.commit_args is not None:
                    raise InvalidRequest("--commit-args applies only to Git commit cases")
                candidate = ledger.capture(root, kind, candidate_id, args.repository, index=args.index)
        policy = case_policy(ledger, root, case)
        book = ledger.transact(root, operation, canonical_json(
            {"refresh": str(case_id), "candidate": str(candidate.content_id),
             **commit_capture.request_fields(candidate), **subject_fields(candidate),
             **_environment_fields(environment)}),
            lambda current: refresh_with_policy(
                current, case_id, candidate, policy,
                expected_revision=current.get(case_id).qualification.revision,
                context=candidate.context, environment=environment,
                content=blob_reader(ledger, root, current.get(case_id).context, candidate)))
        q = book.get(case_id).qualification
        return {"qualification": str(case_id), "candidate": str(book.get(case_id).candidates[-1].id),
                "unknown_inputs": list(q.candidate.unknown_inputs), "request_id": request,
                **_environment_fields(environment)}, 0

    if command == "attempt start":
        ticket_id = _ticket_for(case_id, request)
        environment = tuple(tuple(item.split("=", 1)) for item in args.environment)
        if any(len(pair) != 2 or not pair[0] for pair in environment):
            raise InvalidRequest("--environment takes KEY=VALUE")
        from ledgislate.services import execution
        plan = (execution.read_document(ledger.read_path(args.report_plan))
                if args.report_plan else None)
        return execution.start(ledger, root, case_id, args.gate, request_id=request,
                               environment=environment, plan=plan), 0

    outcome = "passed" if command == "done" else args.outcome
    target = getattr(args, "gate", None) or getattr(args, "ticket", None)
    evidence, draft = _evidence(args, ledger, root, request,
                                f"{command} {outcome} for {target} in case {case_id}")
    origin = _origin(args)
    result_id = args.result_id or f"result:{operation.value}"
    # Bind evidence content, not just its shape: the same request ID with a
    # different message or report must conflict rather than replay.
    body = canonical_json({"record": str(case_id), "outcome": outcome, "result": result_id,
                           "evidence": [[e.kind, e.availability,
                                         ledger.evidence_object(root, e.capture)]
                                        for e in evidence],
                           "ticket": getattr(args, "ticket", None),
                           "gate": getattr(args, "gate", None)})
    if command == "attempt finish":
        ticket_id = parse_id(args.ticket, "ticket")

        def change(current):
            return record_result(current, case_id, ticket_id, result_id=result_id,
                                 outcome=outcome, evidence=evidence, origin=origin)
    else:
        ticket_id = _ticket_for(case_id, request)
        environment = tuple(tuple(item.split("=", 1)) for item in args.environment)

        def change(current):
            current = issue_ticket(current, case_id, args.gate, ticket_id=ticket_id,
                                   request=request, environment=environment)[0]
            return record_result(current, case_id, ticket_id, result_id=result_id,
                                 outcome=outcome, evidence=evidence, origin=origin)
    try:
        book = ledger.transact(root, operation, body, change)
    except LedgislateError as error:
        if draft is None:
            raise
        raise type(error)(f"{error.message}; draft kept at {draft}") from None
    if draft is not None:
        ledger.discard_draft(draft)
    q = book.get(case_id).qualification
    result = next(r for r in q.results if r.id == result_id)
    gate = next(g for g in q.gates if g.id == result.gate_id)
    return {"qualification": str(case_id), "result": result_id, "gate": result.gate_id,
            "outcome": result.outcome, "epoch": result.epoch, "selected": gate.selected == result_id,
            "evidence": [e.capture for e in evidence], "request_id": request}, 0


# --- 08.03: reset, impact and rule tests -------------------------------------

from ledgislate.domain.candidates import Inventory, InventoryEntry  # noqa: E402
from ledgislate.domain.catalogue import InputContract  # noqa: E402
from ledgislate.domain.resets import ALL, apply_reset, preview_reset  # noqa: E402
from ledgislate.services.impact import (RuleCase, explain, rule_exclusions,  # noqa: E402
                                       rule_test)

ANALYSIS = ("reset", "impact", "rules")
COMMANDS = COMMANDS + ANALYSIS


def _preview_result(preview, applied: bool, request: str | None) -> dict:
    return {"qualification": preview.case, "applied": applied,
            "targets": [{"gate": g, "old_epoch": old, "new_epoch": new}
                        for g, old, new in preview.targets],
            "cleared_selections": [{"gate": g, "result": r} for g, r in preview.cleared_selections],
            "cleared_decisions": list(preview.cleared_decisions),
            "stale_dependents": [{"gate": g, "via": list(path)}
                                 for g, path in preview.stale_dependents],
            "expected_revision": preview.revision, "expected_policy": preview.policy_id,
            "request_id": request}


def _inventory(value) -> Inventory:
    if type(value) is not dict:
        raise InvalidRequest("an inventory maps paths to {type, mode, identity}")
    entries = []
    for path, spec in sorted(value.items()):
        if type(spec) is not dict or any(type(v) is not str for v in spec.values()):
            raise InvalidRequest(f"inventory entry {path!r} is an object of strings")
        entries.append(InventoryEntry(path.encode("utf-8"), spec.get("type", "file"),
                                      spec.get("mode", "100644"), spec.get("identity", "")))
    return Inventory(tuple(entries), True)


def _rule_cases(document: dict) -> tuple[dict, tuple]:
    """Validate a rule-test document; a malformed one is a typed request error (18.04)."""
    if type(document["gates"]) is not dict or type(document["cases"]) is not list:
        raise InvalidRequest("rule cases map 'gates' to an object and 'cases' to a list")
    from ledgislate.domain.catalogue import InputExclusion
    from ledgislate.domain.selectors import parse_selector
    gates = {}
    for name, spec in document["gates"].items():
        sets = spec.get("sets", []) if type(spec) is dict else None
        if (type(spec) is not dict or type(spec.get("mode", "declared")) is not str
                or type(sets) is not list or any(type(item) is not str for item in sets)):
            raise InvalidRequest(f"rule gate {name!r} is an object with a string 'mode' "
                                 "and a list of string 'sets'")
        rules = spec.get("exclude", [])
        if type(rules) is not list or any(
                type(r) is not dict or set(r) != {"include", "reason"}
                or type(r["include"]) is not list or not r["include"] for r in rules):
            raise InvalidRequest(f"rule gate {name!r} 'exclude' lists {{include, reason}} rules")
        # The same per-gate exclusions (24.01) a catalogue gate declares.
        exclude = tuple(InputExclusion(tuple(parse_selector(i) for i in r["include"]),
                                       r["reason"]) for r in rules)
        gates[name] = (InputContract(spec.get("mode", "declared"), tuple(sets),
                                     exclude=exclude),
                       bool(spec.get("required", True)))
    cases = []
    for number, case in enumerate(document["cases"], 1):
        if (type(case) is not dict or not {"name", "before", "after", "expected"} <= set(case)
                or type(case["name"]) is not str or type(case["expected"]) is not dict
                or any(type(v) is not str for v in case["expected"].values())):
            raise InvalidRequest(f"rule case {number} has a string 'name', 'before' and "
                                 "'after' inventories, and 'expected' gate decisions")
        cases.append(RuleCase(case["name"], _inventory(case["before"]),
                              _inventory(case["after"]), tuple(sorted(case["expected"].items()))))
    return gates, tuple(cases)


def run_analysis(command: str, argv: list[str], ledger) -> tuple[dict, int]:
    if command == "rules":
        if not argv or argv[0] != "test":
            raise InvalidRequest("use 'rules test --cases FILE'")
        parser = _parser("rules test")
        parser.add_argument("--cases", required=True)
        parser.add_argument("--rules")
        args = parser.parse_args(argv[1:])
        root = ledger.admit_root(state_root(args.state_root))
        if args.rules is not None:
            # 26.01: a tracked rules file, such as the working copy being edited.
            from ledgislate.services.tracked_rules import parse_rules
            policy = parse_rules(ledger.read_path(args.rules), args.rules)
        elif rules_of(ledger, root) is not None:
            raise InvalidRequest("the state root follows tracked rules; pass --rules FILE "
                                 "to test a rules file")
        else:
            policy = input_policy(ledger, root)
        import json
        raw = _read_stdin() if args.cases == "-" else ledger.read_path(args.cases)
        try:
            document = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError) as error:
            raise InvalidRequest(f"rule cases are not valid JSON: {error}") from None
        if type(document) is not dict or set(document) != {"gates", "cases"}:
            raise InvalidRequest("rule cases have exactly 'gates' and 'cases'")
        gates, cases = _rule_cases(document)
        report = rule_test(policy, gates, cases)
        failures = [{"case": name, "mismatches": list(rows)} for name, rows in report if rows]
        return {"cases": len(report), "failed": failures,
                "exclusions": list(rule_exclusions(policy, gates, cases))}, (
                    1 if failures else 0)

    parser = _parser(command)
    _case_options(parser)
    if command == "impact":
        parser.add_argument("--path")
        parser.add_argument("--include", action="append", default=[])
        args = parser.parse_args(argv)
        root = ledger.admit_root(state_root(args.state_root))
        book = ledger.load_cases(root)
        case_id = _case_id(args, ledger, root, book)
        case = book.get(case_id)
        kind = case.candidates[-1].kind if case.candidates else "git.commit"
        observed_id = ledger.new_id("candidate")
        if kind == "fileset":
            if not args.path or not args.include:
                raise InvalidRequest("a file-set case is observed with --path and --include")
            observed = ledger.capture(root, "fileset", observed_id, args.path,
                                      include=tuple(args.include), retain=False)
        elif kind in SUBJECTS:
            observed = capture_subject(ledger, root, args, observed_id, case.candidates[-1],
                                       retain=False)  # Impact is read-only.
        else:
            if args.repository is None:
                raise InvalidRequest("impact on a repository case needs --repository")
            if kind == "git.commit":
                observed = commit_capture.capture(ledger, root, observed_id, args.repository,
                    index=args.index, previous=case.candidates[-1] if case.candidates else None,
                    retain=False)
            else:
                observed = ledger.capture(root, kind, observed_id, args.repository,
                                          index=args.index, retain=False)
        rows = explain(book, case_id, observed, case_policy(ledger, root, case),
                       content=blob_reader(ledger, root, case.context, observed))
        return {"qualification": str(case_id), "recorded": False,
                "gates": [{"gate": r.gate, "decision": r.decision, "explanation": r.text(),
                           "changed_inputs": list(r.changed_inputs),
                           "unclassified": list(r.unknown_paths),
                           "consumed_changed": list(r.dependencies),
                           "excluded": [{"path": path, "rule": rule, "reason": reason}
                                        for path, rule, reason in r.excluded],
                           "ignored": [{"path": path, "normalizer": name}
                                       for path, name in r.ignored]}
                          for r in rows]}, 0

    # reset
    parser.add_argument("--gate", action="append", default=[])
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--reason", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--expect-revision", type=int)
    parser.add_argument("--expect-policy")
    parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    if bool(args.gate) == args.all:
        raise InvalidRequest("name gates with --gate, or --all, not both or neither")
    root = ledger.admit_root(state_root(args.state_root))
    book = ledger.load_cases(root)
    case_id = _case_id(args, ledger, root, book)
    targets = ALL if args.all else tuple(args.gate)
    preview = preview_reset(book, case_id, targets, reason=args.reason)
    if args.dry_run:
        return _preview_result(preview, False, None), 0
    if (args.expect_revision is None) != (args.expect_policy is None):
        raise InvalidRequest("--expect-revision and --expect-policy go together")
    request = _request(args, ledger)
    expected = (args.expect_revision, args.expect_policy)

    def change(current):
        fresh = preview_reset(current, case_id, targets, reason=args.reason)
        if expected[0] is not None and (fresh.revision, fresh.policy_id) != expected:
            from ledgislate.domain.errors import Conflict
            raise Conflict("the case changed since the reviewed preview "
                           f"(revision {fresh.revision}, policy {fresh.policy_id}); preview again")
        return apply_reset(current, case_id, fresh, reason=args.reason, request_id=request)

    ledger.transact(root, operation_for(request), canonical_json(
        {"reset": str(case_id), "targets": [t for t, _, _ in preview.targets],
         "reason": args.reason, "expected": list(expected)}), change)
    return _preview_result(preview, True, request), 0



# --- 08.04: status, history, evidence and action-use inspection ---------------

from ledgislate.domain.history import history, page  # noqa: E402

INSPECTION = ("status", "history", "evidence", "action")
COMMANDS = COMMANDS + INSPECTION + ("completion",)
LIMIT = 50
MAX_LIMIT = 1000
_WHY = {
    "missing": "no result is recorded for the current epoch",
    "stale": "its declared inputs changed since the selected result",
    "unknown": "unclassified changes may affect it",
    "consumed_result_changed": "a result it consumed was replaced or reset",
    "unavailable": "the selected result's evidence is unavailable",
    "withdrawn": "the selected result's evidence was withdrawn",
}


def why(reason: str) -> str:
    """A sentence for one readiness reason code; unknown codes are shown as is."""
    kind, _, subject = reason.partition(":")
    if kind == "outcome":
        return f"the selected result's outcome is {subject}"
    if kind == "requires":
        return f"it requires {subject}, which is not ready"
    if kind == "consumes":
        return f"it consumes {subject}, which has no current passing result"
    if kind == "satisfied_by":
        return f"satisfied by a {subject.replace('_', '-')} decision, not a result"
    return _WHY.get(reason, reason)


def _paging(parser) -> None:
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=LIMIT)


def _history_row(event, clearing) -> dict:
    row = {"kind": event.kind, "subject": event.subject, "basis": event.basis,
           "revision": event.revision, "facts": [list(pair) for pair in event.facts]}
    if event.kind == "result":
        row["clearance"] = ("current" if clearing.get(dict(event.facts)["gate"]) == event.subject
                            else "historical")
    return row


def _window(rows: list, args) -> tuple[list, dict]:
    if args.offset < 0 or not 1 <= args.limit <= MAX_LIMIT:
        raise InvalidRequest(f"--offset is nonnegative and --limit is 1 to {MAX_LIMIT}")
    shown = rows[args.offset:args.offset + args.limit]
    return shown, {"offset": args.offset, "limit": args.limit, "displayed": len(shown)}


def _assessment(ledger, root, case):
    """Readiness from the clearing evidence only (18.02; equal to inspecting every capture)."""
    details = ledger.inspect_evidence(root, clearing_captures(case))
    statuses = {capture: row["availability"] for capture, row in details.items()}
    return assess(CaseBook((case,)), case.id, now=ledger.now(), evidence=statuses), details


def _clearance(case, assessment) -> dict[str, str]:
    """The result that currently clears each gate; every other result is historical."""
    gates = {g.id: g for g in case.qualification.gates}
    return {row.gate: gates[row.gate].selected for row in assessment.gates
            if row.satisfied_by == "passed" and gates[row.gate].selected is not None}


def imported_fields(ledger, root, case_id) -> dict:
    """For an imported case only: its provenance, so its clearance is never read as local."""
    if str(case_id) not in ledger.imported_cases(root):
        return {}
    marker = ledger.read_file(root, f"imports/{case_id}.json")
    value = json.loads(marker) if marker is not None else {}
    return {"imported": {"source": value.get("source"), "archive": value.get("archive"),
                         "source_projection": value.get("source_projection"),
                         "note": "imported results stay imported: they never clear local "
                                 "gates or enforce local actions"}}


def weight_fields(case) -> dict:
    """The current weight limit diagnostic, derived for this response only.

    It is never stored in a receipt: a replayed request shows today's report
    beside its original receipt. Readiness and exit status do not depend on it.
    """
    from ledgislate.domain.weights import case_weight_limit, latest_executions
    report = case_weight_limit(case)
    return {"weight_limit": asdict(report),
            "latest_executions": [asdict(row) for row in latest_executions(case, report)]}


def maintenance_fields(ledger, root) -> dict:
    """Automatic budget maintenance (25.02): configured, its latest run and interrupted applies.

    Shown only when it is configured or has run, so failures are never hidden.
    """
    from .retention import _policy
    policy = _policy(ledger, root)
    runs = ledger.maintenance_runs(root)
    if not runs and (policy is None or not policy.automatic):
        return {}
    return {"automatic_maintenance": {
        "configured": bool(policy is not None and policy.automatic),
        "runs": len(runs), "last": runs[-1] if runs else None,
        "interrupted": sorted(ledger.maintenance_intents(root))}}


def budget_fields(ledger, root) -> dict:
    """The retention budget (29.03), shown whenever `[retention] max_bytes` is set.

    Stored bytes come from metadata alone; with automatic maintenance the
    latest run's outcome is included, so a shortfall it left stays visible.
    """
    from .maintenance import budget_check, holding
    try:
        budget = budget_check(ledger, root)
    except Exception:  # An unreadable policy is reported by the commands that need it.
        return {}
    if budget is None:
        return {}
    if budget["automatic"]:
        runs = ledger.maintenance_runs(root)
        last = runs[-1] if runs else None
        report = (last or {}).get("budget") or {}
        budget["last_automatic"] = None if last is None else {
            "state": last.get("state"), "started_at": last.get("started_at"),
            "status": report.get("status"), "shortfall_bytes": report.get("shortfall_bytes"),
            "held_by": holding(report)}
    return {"budget": budget}


def metadata_fields(ledger, root) -> dict:
    """Case and generation metadata on disk (31.06), beside the evidence budget.

    Retention never reclaims it and `max_bytes` does not count it, so its
    files and bytes by kind are shown, from file sizes alone.
    """
    try:
        return {"metadata": ledger.metadata_usage(root)}
    except Exception:  # An unreadable root is reported by the commands that need it.
        return {}


def capture_limit_fields(ledger, root) -> dict:
    """The capture size limit in force (27.01), shown when [evidence] configures it."""
    config = _config(ledger, root)
    if not config or "evidence" not in config:
        return {}
    limit, source = ledger.capture_limit(root)
    return {"capture_limit": {"bytes": limit, "source": source}}


def gate_exclusions(ledger, root, case) -> dict[str, list]:
    """Per gate, the candidate's unclassified paths its own rules exclude (24.01)."""
    from ledgislate.domain.coverage import excluded_for, unclassified
    if not case.candidates or case.qualification.policy is None:
        return {}
    policy = case_policy(ledger, root, case)
    unknown = [e.path for e in case.candidates[-1].inventory.entries
               if e.type != "absent" and unclassified(e.path, policy)]
    found = {}
    for revision in case.qualification.policy.gates:
        rows = excluded_for(revision.instance_id, revision.inputs, unknown)
        if rows:
            found[revision.instance_id] = [{"path": _path_text(path), "rule": rule,
                                            "reason": reason} for path, rule, reason in rows]
    return found


def _path_text(path: bytes) -> str:
    return path.decode("utf-8", "backslashreplace")


def run_inspection(command: str, argv: list[str], ledger) -> tuple[dict, int]:
    if command == "evidence" and argv and argv[0] == "withdraw":
        return run_withdraw(argv[1:], ledger)
    if command == "action" and argv and argv[0] in ("observe", "finalize", "diagnose",
                                                    "reconcile"):
        return run_observation(argv[0], argv[1:], ledger)
    if command == "action" and argv and argv[0] in ("prepare", "verify", "cancel"):
        return run_preparation(argv[0], argv[1:], ledger)
    if command == "action":
        if not argv or argv[0] != "uses":
            raise InvalidRequest("use 'action prepare|verify|cancel|observe|finalize|"
                                 "diagnose|reconcile|uses'")
        parser = _parser("action uses")
        parser.add_argument("--action", required=True)
        args = parser.parse_args(argv[1:])
        if not args.action.strip():
            raise InvalidRequest("--action is nonblank")
        root = ledger.admit_root(state_root(args.state_root))
        book = ledger.load_cases(root)
        uses = []
        for case in book.cases:
            results = {r.id: r for r in case.qualification.results}
            evidence = {row.result_id: row for row in case.evidence}
            for action, used in case.action_uses:
                if action != args.action:  # Exact identity; no prefix or pattern match.
                    continue
                uses.append({"qualification": str(case.id), "context": case.context,
                             "state": case.state, "results": [{
                                 "result": rid, "gate": results[rid].gate_id if rid in results
                                 else None, "outcome": results[rid].outcome if rid in results
                                 else None, "epoch": results[rid].epoch if rid in results
                                 else None, "recorded": rid in results,
                                 "evidence": [e.capture for e in evidence[rid].evidence]
                                 if rid in evidence else []} for rid in used]})
        return {"action": args.action, "matched": len(uses), "uses": uses}, 0

    parser = _parser(command)
    _case_options(parser)
    parser.add_argument("--gate", action="append", default=[])
    if command == "status":
        parser.add_argument("--not-ready", action="store_true")
        parser.add_argument("--weight-environment",
                            help="select an exact reported weight environment for one --gate")
        parser.add_argument("--excluded-runs", action="store_true",
                            help="list every run each shown gate's weight excludes")
    else:
        _paging(parser)
    if command == "history":
        parser.add_argument("--kind", action="append", default=[])
    if command == "evidence":
        parser.add_argument("--availability", action="append", default=[])
        parser.add_argument("--capture")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    book = ledger.load_cases(root)
    case_id = _case_id(args, ledger, root, book)
    # Current state only (31.09); a history or evidence page reads its own rows (31.03).
    case = book.view(case_id)
    q = case.qualification
    names = {g.instance_id for g in q.policy.gates}
    unknown = sorted(set(args.gate) - names)
    if unknown:
        raise InvalidRequest(f"no gate {unknown[0]!r} in this case")
    assessment, details = _assessment(ledger, root, case)
    clearing = _clearance(case, assessment)
    header = {"qualification": str(case_id), "context": case.context, "state": case.state,
              "ready": assessment.ready, "revision": q.revision, "policy": q.policy_id}

    if command == "status":
        from ledgislate.domain.current import summary, weight_view
        from ledgislate.domain.weights import gate_weight
        if args.weight_environment is not None and len(args.gate) != 1:
            raise InvalidRequest("--weight-environment requires exactly one --gate")
        # Whole-history derivations, kept with a schema-2 record or derived here.
        derived = book.derived(case_id)
        whole = None
        if derived is None or args.weight_environment is not None or args.excluded_runs:
            whole = book.get(case_id)  # These read the whole history.
            derived = derived or summary(whole)
        revisions = derived["revisions"]
        gates = {g.id: g for g in q.gates}
        exclusions = gate_exclusions(ledger, root, case)
        adopted = {a.result: {"case": a.source_case, "result": a.source_result,
                              "candidate": a.source_candidate, "epoch": a.source_epoch}
                   for a in case.adoptions}
        consumed = {a.gate: [edge.prerequisite for edge in q.policy.graph.edges
                             if edge.dependent == a.gate and edge.kind == "consumes"]
                    for a in assessment.gates}
        weights = {}
        for a in assessment.gates:
            chosen = args.weight_environment if a.gate in args.gate else None
            if chosen is None and not args.excluded_runs:
                weights[a.gate] = derived["weights"][a.gate]
            else:
                weights[a.gate] = weight_view(asdict(gate_weight(
                    whole, a.gate, environment_id=chosen)), runs=args.excluded_runs)
        rows = [{"gate": a.gate, "required": a.required, "ready": a.ready,
                 "applicability": a.applicability, "outcome": a.outcome,
                 "satisfied_by": a.satisfied_by,
                 "epoch": gates[a.gate].epoch if a.gate in gates else None,
                 "revision": revisions.get(a.gate), "consumes": consumed[a.gate],
                 "selected": gates[a.gate].selected if a.gate in gates else None,
                 "runtime_present": a.gate in gates, "clearing": clearing.get(a.gate),
                 "adopted_from": adopted.get(gates[a.gate].selected) if a.gate in gates
                 else None,
                 "weight": weights[a.gate], "exclusions": exclusions.get(a.gate, []),
                 "reasons": list(a.reasons), "why": [why(r) for r in a.reasons]
                 if not a.ready or a.satisfied_by != "passed" else []}
                for a in assessment.gates]
        matched = [r for r in rows if (not args.gate or r["gate"] in args.gate)
                   and (not args.not_ready or not r["ready"])]
        fields = {"candidate_id": q.candidate.id, **{
            k: derived["fields"][k] for k in ("candidate_epoch", "policy_epoch")},
                  "policy_revision": q.policy_id,
                  "population_revision": derived["fields"]["population_revision"]}
        return {**header, **fields,
                **weight_fields(case), **imported_fields(ledger, root, case_id),
                **tracked_fields(ledger, root, case), **maintenance_fields(ledger, root),
                **capture_limit_fields(ledger, root), **budget_fields(ledger, root),
                **metadata_fields(ledger, root), "missing_runtime": list(assessment.missing_runtime),
                "total": len(rows), "matched": len(matched), "displayed": len(matched),
                "gates": matched,
                "temporary_root": temporary_root(state_root(args.state_root))}, 0

    if command == "history":
        from ledgislate.services.withdrawals import with_withdrawals
        _window([], args)  # Validate the window before reading anything.
        paged = None if args.gate else ledger.history_page(
            book, case_id, case, ledger.withdrawals(root), offset=args.offset,
            limit=args.limit, kinds=tuple(args.kind))
        if paged is not None:
            events, total, matched = paged
            shown = [_history_row(event, clearing) for event in events]
            return {**header, "total": total, "matched": matched, "offset": args.offset,
                    "limit": args.limit, "displayed": len(shown), "read": "page",
                    "events": shown}, 0
        # A gate filter must see every event to count matches exactly.
        case = book.get(case_id)
        events = with_withdrawals(history(case), case, ledger.withdrawals(root))
        rows = []
        for event in events:
            facts = dict(event.facts)
            if args.kind and event.kind not in args.kind:
                continue
            if args.gate and facts.get("gate", event.subject if event.kind == "selection"
                                       else None) not in args.gate:
                continue
            rows.append(_history_row(event, clearing))
        shown, window = _window(rows, args)
        return {**header, "total": len(events), "matched": len(rows), **window,
                "read": "whole case", "events": shown}, 0

    # evidence
    def listed(row, item, gate):
        return {"capture": item.capture, "kind": item.kind, "result": row.result_id,
                "gate": gate, "provenance": row.origin.kind,
                "recorded_availability": item.availability,
                "clearance": "current" if gate and clearing.get(gate) == row.result_id
                else "historical"}

    missing = {"availability": "missing", "detail": "", "ownership": "unknown",
               "withdrawal": None, "derived_from": None}

    def detailed(selection):
        # Inspect only the evidence a response shows (18.02): a page, or every
        # matching row when an availability filter must count them exactly.
        found = ledger.inspect_evidence(root, tuple(sorted({r["capture"] for r in selection})))
        return [{**r, **found.get(r["capture"], missing)} for r in selection]

    _window([], args)
    paged = (None if args.gate or args.capture is not None or args.availability
             else ledger.evidence_page(book, case_id, offset=args.offset, limit=args.limit))
    if paged is not None:
        items, total = paged
        shown = detailed([listed(row, row.evidence[index], gate) for row, index, gate in items])
        return {**header, "total": total, "matched": total, "offset": args.offset,
                "limit": args.limit, "displayed": len(shown), "read": "page",
                "evidence": shown}, 0
    # A gate, capture or availability filter must see every row to count exactly.
    case = book.get(case_id)
    results = {r.id: r for r in case.qualification.results}
    rows = []
    for row in case.evidence:
        gate = results[row.result_id].gate_id if row.result_id in results else None
        rows += [listed(row, item, gate) for item in row.evidence]
    total = len(rows)
    rows = [r for r in rows if (not args.gate or r["gate"] in args.gate)
            and (args.capture is None or r["capture"] == args.capture)]

    if args.availability:
        rows = [r for r in detailed(rows) if r["availability"] in args.availability]
        shown, window = _window(rows, args)
    else:
        shown, window = _window(rows, args)
        shown = detailed(shown)
    result = {**header, "total": total, "matched": len(rows), **window, "read": "whole case",
              "evidence": shown}
    if args.capture is not None:
        if not rows:
            raise InvalidRequest(f"this case records no evidence {args.capture}")
        try:
            content = ledger.evidence_entries(root, args.capture)
        except (InvalidRequest, IntegrityFailure, StorageFailure) as error:
            result["content"] = {"available": False, "detail": error.message}
        else:
            entries = [{"path": _path_text(path), "path_hex": path.hex(), "kind": kind,
                        "size": size} for path, kind, size in content["entries"]]
            listed, window = _window(entries, args)
            result["content"] = {"available": True, "kind": content["kind"],
                                 "size": content["size"], "total": len(entries), **window,
                                 "entries": listed}
    return result, 0


# --- 23.01: explicit evidence withdrawal ---------------------------------------

def run_withdraw(argv: list[str], ledger) -> tuple[dict, int]:
    """Preview (--dry-run) or apply the withdrawal of one capture with a reason."""
    from ledgislate.services import withdrawals
    parser = _parser("evidence withdraw")
    parser.add_argument("--capture", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--expect-preview")
    parser.add_argument("--expect-revision", action="append", default=[])
    parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    expected = None
    if args.expect_revision:
        expected = {}
        for item in args.expect_revision:
            name, sep, number = item.rpartition("=")
            if not sep or not name or not number.isdigit() or name in expected:
                raise InvalidRequest("--expect-revision is QUALIFICATION=REVISION, once per case")
            expected[name] = int(number)
    if args.dry_run and (args.expect_preview is not None or expected is not None
                         or args.request_id is not None):
        raise InvalidRequest("--dry-run only previews; it takes no expectations or request ID")
    root = ledger.admit_root(state_root(args.state_root))
    if args.dry_run:
        found = withdrawals.preview(ledger, root, args.capture, args.reason)
        return {"capture": found.capture, "reason": found.reason, "applied": False,
                "availability": found.availability, "fingerprint": found.fingerprint,
                "expected_revisions": dict(found.expected),
                "cases": [asdict(row) for row in found.cases],
                "not_ready": list(found.not_ready)}, 0
    if args.expect_preview is None and expected is None:
        raise InvalidRequest("apply a withdrawal with --expect-preview FINGERPRINT or "
                             "--expect-revision QUALIFICATION=REVISION from its --dry-run")
    request = _request(args, ledger)
    receipt = withdrawals.apply(ledger, root, args.capture, args.reason, request_id=request,
                                expected_preview=args.expect_preview, expected=expected)
    return {"applied": True, **{k: v for k, v in receipt.items()
                                if k not in ("schema", "workflow", "publication")}}, 0


# --- 11.02: action preparation ------------------------------------------------

from ledgislate.domain.actions import ActionDescriptor  # noqa: E402
from ledgislate.domain.preparations import (cancel as cancel_preparation, find,  # noqa: E402
                                            prepare_case, problems, required_pins)

DEFAULT_TTL = 600


def _pin_token(request: str) -> str:
    return str(TypedID("capture", hashlib.sha256(f"pin:{request}".encode()).hexdigest()[:32]))


def _options(args) -> dict:
    """What an action adapter may read from the command line."""
    return {name: getattr(args, name, None)
            for name in ("repository", "index", "path", "include", "destination", "artifact")}


def _capture_current(args, ledger, root, case, request: str, *, retain=True):
    """Recapture the selected invocation, legacy staged commit, or file set."""
    kind = case.candidates[-1].kind if case.candidates else "git.commit"
    candidate_id = TypedID("candidate", operation_for("candidate:" + request).value)
    if kind == "fileset":
        if not args.path or not args.include:
            raise InvalidRequest("a file-set case is observed with --path and --include")
        return ledger.capture(root, "fileset", candidate_id, args.path,
                              include=tuple(args.include), retain=retain)
    if kind in SUBJECTS:
        return capture_subject(ledger, root, args, candidate_id, case.candidates[-1],
                               retain=retain)
    if args.repository is None:
        raise InvalidRequest("a repository case is observed with --repository")
    if kind == "git.commit":
        # Explicit argv binds exactly the invocation about to run (the 12.02
        # wrapper); omission preserves the recorded invocation, as before.
        return commit_capture.capture(ledger, root, candidate_id, args.repository,
            index=args.index, document=getattr(args, "commit_args", None),
            previous=case.candidates[-1] if case.candidates else None, retain=retain)
    return ledger.capture(root, kind, candidate_id, args.repository, index=args.index,
                          retain=retain)


def _preparation_result(case_id, preparation, request=None) -> dict:
    return {"qualification": str(case_id), "action": preparation.action_id,
            "kind": preparation.intent.kind, "state": preparation.state,
            "prepared_at": preparation.prepared_at, "expires": preparation.expires,
            "revision": preparation.revision,
            "epochs": [{"gate": g, "epoch": e} for g, e in preparation.epochs],
            "selected": [{"gate": g, "result": r} for g, r in preparation.intent.selected],
            "expected_external_state": [list(p) for p in
                                        preparation.intent.expected_external_state],
            "pins": list(preparation.pins), "pin": _pin_token(preparation.request),
            "request_id": request}


def run_preparation(sub: str, argv: list[str], ledger) -> tuple[dict, int]:
    parser = _parser(f"action {sub}")
    _case_options(parser)
    parser.add_argument("--action", required=True)
    if sub in ("prepare", "verify"):
        parser.add_argument("--path")
        parser.add_argument("--include", action="append", default=[])
        parser.add_argument("--commit-args")
    if sub == "prepare":
        parser.add_argument("--kind")
        parser.add_argument("--ttl", type=int, default=DEFAULT_TTL)
        parser.add_argument("--destination")
        parser.add_argument("--artifact")
    if sub == "cancel":
        parser.add_argument("--reason", required=True)
    if sub in ("prepare", "cancel"):
        parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    if not args.action.strip():
        raise InvalidRequest("--action is nonblank")
    root = ledger.admit_root(state_root(args.state_root))
    book = ledger.load_cases(root)
    case_id = _case_id(args, ledger, root, book)
    case = book.get(case_id)

    if sub == "verify":
        preparation = find(case, args.action)
        observed = _capture_current(args, ledger, root, case, ledger.new_id("operation").value,
                                    retain=False)
        adapter = ledger.action_adapter(preparation.intent.kind)
        external = adapter.current_state(preparation.intent, observed, _options(args))
        found = problems(case, preparation, now=ledger.now(),
                         observed_content=str(observed.content_id), external=external)
        return {**_preparation_result(case_id, preparation), "valid": not found,
                "problems": list(found)}, (1 if found else 0)

    request = _request(args, ledger)
    if sub == "cancel":
        preparation = find(case, args.action)
        ledger.transact(root, operation_for(request), canonical_json(
            {"cancel": str(case_id), "action": args.action, "reason": args.reason}),
            lambda current: cancel_preparation(current, case_id, args.action, args.reason))
        ledger.unpin(root, _pin_token(preparation.request))
        cancelled = find(ledger.load_cases(root).get(case_id), args.action)
        return {**_preparation_result(case_id, cancelled, request), "reason": cancelled.reason}, 0

    # prepare: refresh, assess, pin, then record; no lock is held across these steps.
    if args.ttl <= 0:
        raise InvalidRequest("--ttl is a positive number of seconds")
    if case.qualification.population is None and args.kind is None:
        raise InvalidRequest("name the action with --kind")
    kind = args.kind or case.qualification.population.action
    observed = _capture_current(args, ledger, root, case, request)
    # The adapter is selected explicitly by kind and runs here, outside any lock.
    external = ledger.action_adapter(kind).expected_state(observed, _options(args))
    policy = case_policy(ledger, root, case)
    captures = tuple(sorted({e.capture for row in case.evidence for e in row.evidence}))
    statuses = ledger.evidence_status(root, captures)
    now = ledger.now()
    pins = required_pins(case)
    retry = any(p.request == request for p in case.preparations)
    token = None if retry else ledger.pin(root, request, pins, now + args.ttl)

    def change(current):
        c = current.get(case_id)
        if (str(observed.content_id) != c.qualification.candidate.content_id
                or (c.candidates and observed.context != c.candidates[-1].context)):
            current = refresh_with_policy(current, case_id, observed, policy,
                                          expected_revision=c.qualification.revision,
                                          context=observed.context,
                                          content=blob_reader(ledger, root, c.context, observed))
            c = current.get(case_id)
        descriptor = ActionDescriptor(kind, c.qualification.candidate.id,
                                      expected_external_state=external,
                                      context=(("context", c.context),))
        ready = assess(current, case_id, now=now, evidence=statuses).ready
        return prepare_case(current, case_id, action_id=args.action, descriptor=descriptor,
                            repository=c.context, worktree=None, request=request, now=now,
                            ttl=args.ttl, ready=ready, pins=pins)[0]

    try:
        book = ledger.transact(root, operation_for(request), canonical_json(
            {"prepare": str(case_id), "action": args.action, "kind": kind, "ttl": args.ttl,
             "candidate": str(observed.content_id), "external": [list(p) for p in external],
             **commit_capture.request_fields(observed)}),
            change)
    except LedgislateError:
        if token is not None:
            ledger.unpin(root, token)
        raise
    preparation = find(book.get(case_id), args.action)
    return _preparation_result(case_id, preparation, request), 0


# --- 11.03: observation and finalization --------------------------------------

from ledgislate.domain.action_states import ActionRecord, record_observation  # noqa: E402
from ledgislate.domain.action_states import finalize as finalize_record  # noqa: E402
from ledgislate.domain.cases import close_case  # noqa: E402
from ledgislate.domain.observations import (ADVICE, Verification, derive, diagnose,  # noqa: E402
                                            metadata_mismatches, metadata_obligations)


def _record_of(case, action_id: str):
    return next((r for r in case.actions if r.intent.action_id == action_id), None)


def _with_case(book, case):
    return book.replaced(case)


def rewrite_of(record) -> dict | None:
    """The amend relation an action produced, for the later rewrite subsystem.

    The replaced commit is frozen in the prepared intent; the replacement is
    the verified result. Neither case's original receipt is changed by it.
    """
    amends = dict(record.intent.expected_external_state).get("amends")
    if not amends or record.result is None:
        return None
    return {"operation": "amend", "old": amends, "new": dict(record.result.facts)["commit"],
            "source": "verified_action", "action": record.intent.action_id,
            "qualified": record.state in ("observed", "finalized")}


def _action_result(case_id, record, **extra) -> dict:
    return {"qualification": str(case_id), "action": record.intent.action_id,
            "state": record.state, "observations": [list(o) for o in record.observations],
            "result": None if record.result is None else dict(record.result.facts),
            "receipt": dict(record.receipt), "rewrite": rewrite_of(record),
            "observation": ("imported" if any(o.startswith("imported(")
                                              for o, _ in record.observations) else "local"),
            **extra}


def _verification_data(verification) -> dict:
    return {"status": verification.status, "outcome": verification.outcome,
            "facts": [list(f) for f in verification.facts],
            "mismatches": list(verification.mismatches), "reason": verification.reason,
            "notes": list(verification.notes),
            "metadata": [list(m) for m in verification.metadata]}


def _bound(case, prepared, verification):
    """Add mismatches for metadata the frozen policy binds (12.03).

    The qualified identity is the prepared candidate's context value; the
    actual one exists only now that the outcome does.
    """
    from dataclasses import replace
    extra = metadata_mismatches(metadata_obligations(case.qualification.policy),
                                prepared.context if prepared is not None else (), verification)
    return replace(verification, mismatches=verification.mismatches + extra) if extra \
        else verification


def _apply_observation(current, case_id, action_id, intent, verification, outcome, now,
                       derived):
    """Record one verified observation under the lock; repeats keep their judgment."""
    from dataclasses import replace
    case = current.get(case_id)
    known = _record_of(case, action_id)
    judged = dict(known.observations) if known else {}
    if judged.get(outcome, "unresolved") != "unresolved":
        derived.update(state=judged[outcome], reasons=("already_observed",))
        return current
    preparation = find(case, action_id)
    valid = problems(case, preparation, now=now)  # Checked under the lock.
    state, result, found = derive(preparation, verification, valid)
    derived.update(state=state, reasons=found)
    record = known or ActionRecord(intent)
    updated = record_observation(record, outcome, state, result)
    actions = tuple(updated if r.intent.action_id == action_id else r for r in case.actions)
    if known is None:
        actions += (updated,)
    return _with_case(current, replace(case, actions=actions))


def _apply_finalize(current, case_id, action_id, request, now, flags):
    from dataclasses import replace
    case = current.get(case_id)
    record = _record_of(case, action_id)
    if record is None:
        raise NotReady(f"action {action_id} has no observation to finalize")
    if record.state == "finalized":
        flags["already"] = True
        return current
    imported = sorted({o[len("imported("):o.index("):")] for o, state in record.observations
                       if o.startswith("imported(") and state == "observed"})
    facts = (("request_id", request), ("finalized_at", str(now)))
    if imported:
        facts += (("observation", "imported"), ("imported_from", ", ".join(imported)),
                  ("local_enforcement", "none"))
    finalized = finalize_record(record, facts)
    case = replace(case, actions=tuple(finalized if r is record else r for r in case.actions),
                   preparations=tuple(replace(p, state="consumed")
                                      if p.action_id == action_id else p
                                      for p in case.preparations))
    used = tuple(result for _, result in finalized.intent.selected)
    return close_case(_with_case(current, case), case_id, action_id=action_id,
                      expected_revision=case.qualification.revision, used=used)


def _finalized_result(ledger, root, book, case_id, action_id, preparation, flags, **extra):
    case = book.get(case_id)
    record = _record_of(case, action_id)
    uses = [list(r) for a, r in case.action_uses if a == action_id]
    if record is not None and record.state == "finalized":
        ledger.unpin(root, _pin_token(preparation.request))
    return _action_result(case_id, record, case_state=case.state,
                          action_uses=uses[0] if uses else [],
                          already_finalized=bool(flags.get("already")), **extra)


def run_observation(sub: str, argv: list[str], ledger) -> tuple[dict, int]:
    result, status = _run_observation(sub, argv, ledger)
    rewrite = result.get("rewrite") if isinstance(result, dict) else None
    if (sub in ("finalize", "reconcile") and rewrite and rewrite["qualified"]
            and result.get("state") == "finalized" and "--repository" in argv):
        # A finalized amend is lineage too (19.03): record its verified relation once,
        # so the wrapper alone, without the post-rewrite hook, leaves no gap.
        from .rewrite import record_verified_amend
        root = ledger.admit_root(state_root(_option(argv, "--state-root")))
        result = {**result, "lineage": record_verified_amend(
            ledger, root, _option(argv, "--repository"), rewrite)}
    return result, status


def _option(argv: list[str], name: str) -> str | None:
    """The value of `name` in an already parsed argument list."""
    for index, item in enumerate(argv[:-1]):
        if item == name:
            return argv[index + 1]
    return None


def _run_observation(sub: str, argv: list[str], ledger) -> tuple[dict, int]:
    parser = _parser(f"action {sub}")
    _case_options(parser)
    parser.add_argument("--action", required=True)
    if sub != "diagnose":
        parser.add_argument("--request-id")
    if sub in ("observe", "reconcile"):
        parser.add_argument("--commit")  # The claimed outcome; verified, never trusted.
    if sub == "observe":
        # An outcome made elsewhere (for example a hosted merge), observed here.
        parser.add_argument("--imported-from")
        parser.add_argument("--ref")
    if sub != "finalize":
        parser.add_argument("--path")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    book = ledger.load_cases(root)
    if args.qualification is None and (args.repository or args.context):
        # A late hook names only its repository: use the context's case that
        # holds this exact preparation, even after finalization unselected it.
        context = context_of(args, ledger, root)
        holders = [c for c in book.history(context, archived=True)
                   if any(p.action_id == args.action for p in c.preparations)]
        if len(holders) != 1:
            raise InvalidRequest(f"{len(holders)} cases in that context prepared action "
                                 f"{args.action}; name --qualification")
        case_id = holders[0].id
    else:
        case_id = _case_id(args, ledger, root, book)
    case = book.get(case_id)
    preparation = find(case, args.action)
    now = ledger.now()
    options = _options(args)
    prepared = [c for c in case.candidates if str(c.content_id) == preparation.candidate_content]
    prepared = prepared[-1] if prepared else None
    adapter = ledger.action_adapter(preparation.intent.kind)  # Explicit selection by kind.

    if sub in ("diagnose", "reconcile"):
        record = _record_of(case, args.action)
        current = _bound(case, prepared, adapter.verify(preparation.intent, prepared, options,
                                                        None, explicit=False))
        diagnosis, proven = diagnose(preparation, record, current, now=now)
        facts = {"diagnosis": diagnosis, "advice": ADVICE[diagnosis],
                 "current": _verification_data(current)}
        if sub == "diagnose":
            return {**(_action_result(case_id, record) if record else
                       {"qualification": str(case_id), "action": args.action,
                        "state": "prepared"}), **facts}, 0

    request = _request(args, ledger)
    operation = operation_for(request)
    derived, flags = {}, {}

    if sub == "observe":
        if args.ref is not None and not args.imported_from:
            raise InvalidRequest("--ref inspects another ref only for an --imported-from "
                                 "observation")
        if args.imported_from is not None and (not args.imported_from.strip() or not args.commit
                                               or ")" in args.imported_from):
            raise InvalidRequest("an imported observation names its --imported-from source "
                                 "(without ')') and the --commit it reports")
        if args.ref is not None:
            options = {**options, "ref": args.ref}
        # Verify outside any lock; the claimed ID only says where to look.
        verification = _bound(case, prepared, adapter.verify(
            preparation.intent, prepared, options, args.commit, explicit=False))
        outcome = verification.outcome or args.commit or verification.reason
        if args.imported_from:
            # Verified here, performed elsewhere: never a locally enforced action.
            outcome = f"imported({args.imported_from}):{outcome}"
        book = ledger.transact(root, operation, canonical_json(
            {"observe": str(case_id), "action": args.action, "claimed": args.commit,
             "verified": _verification_data(verification),
             **({"imported_from": args.imported_from, "ref": args.ref}
                if args.imported_from else {})}),
            lambda current: _apply_observation(current, case_id, args.action,
                                               preparation.intent, verification, outcome, now,
                                               derived))
        record = _record_of(book.get(case_id), args.action)
        return _action_result(case_id, record, observed=derived.get("state"),
                              reasons=list(derived.get("reasons", ())),
                              request_id=request), 0

    if sub == "finalize":
        book = ledger.transact(root, operation, canonical_json(
            {"finalize": str(case_id), "action": args.action}),
            lambda current: _apply_finalize(current, case_id, args.action, request, now,
                                            flags))
        return _finalized_result(ledger, root, book, case_id, args.action, preparation, flags,
                                 request_id=request), 0

    # reconcile: record what is proven, keep ambiguity, never act on the destination.
    if diagnosis in ("finalized", "observed-unqualified", "aborted") and args.commit is None:
        return {**_action_result(case_id, record), **facts, "reconciled": False,
                "request_id": None}, 0
    if diagnosis.startswith("not_performed") and args.commit is None:
        return {"qualification": str(case_id), "action": args.action, "state": "prepared",
                **facts, "reconciled": False, "request_id": None}, 0
    verification = None
    if args.commit is not None:
        verification = _bound(case, prepared, adapter.verify(
            preparation.intent, prepared, options, args.commit, explicit=True))
        outcome = verification.outcome or args.commit
    elif proven is not None:
        verification, outcome = current, proven
    elif diagnosis != "observed":
        # Unproven: keep the ambiguity as an unresolved observation of what is there.
        outcome = current.outcome or f"unproven:{current.reason}"
        verification = Verification("elsewhere", outcome=current.outcome, reason="ambiguous")

    def change(current_book):
        if verification is not None:
            current_book = _apply_observation(current_book, case_id, args.action,
                                              preparation.intent, verification, outcome, now,
                                              derived)
        record_now = _record_of(current_book.get(case_id), args.action)
        if record_now is not None and record_now.state in ("observed", "finalized"):
            current_book = _apply_finalize(current_book, case_id, args.action, request, now,
                                           flags)
        return current_book

    book = ledger.transact(root, operation, canonical_json(
        {"reconcile": str(case_id), "action": args.action, "claimed": args.commit,
         "verified": None if verification is None else _verification_data(verification),
         "diagnosis": diagnosis}), change)
    return _finalized_result(ledger, root, book, case_id, args.action, preparation, flags,
                             **facts, reconciled=True, observed=derived.get("state"),
                             reasons=list(derived.get("reasons", ())), request_id=request), 0


# --- 09.02: declarative batch requests ----------------------------------------

from ledgislate.services import batches  # noqa: E402

REQUESTS = ("apply", "request", "stage")
COMMANDS = COMMANDS + REQUESTS
RESOLVABLE = ("all", "not-ready", "failed", "missing", "stale")


def run_request(command: str, argv: list[str], ledger) -> tuple[dict, int]:
    if command == "request":
        if not argv or argv[0] != "resolve":
            raise InvalidRequest("use 'request resolve'")
        parser = _parser("request resolve")
        _case_options(parser)
        parser.add_argument("--select", required=True, choices=RESOLVABLE)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--request-id", required=True)
        parser.add_argument("--granular", action="store_true",
                            help="bind exact gates and candidate/policy/population fields")
        args = parser.parse_args(argv[1:])
        root = ledger.admit_root(state_root(args.state_root))
        book = ledger.load_cases(root)
        case_id = _case_id(args, ledger, root, book)
        case = book.get(case_id)
        captures = tuple(sorted({e.capture for row in case.evidence for e in row.evidence}))
        result = assess(book, case_id, now=ledger.now(),
                        evidence=ledger.evidence_status(root, captures))
        chosen = [g for g in result.gates if args.select == "all"
                  or (args.select == "not-ready" and not g.ready)
                  or (args.select == "failed" and g.outcome not in (None, "passed"))
                  or (args.select == "missing" and g.applicability == "missing")
                  or (args.select == "stale" and g.applicability == "stale")]
        epochs = {g.id: g.epoch for g in case.qualification.gates}
        request = {"schema": batches.SCHEMA, "request_id": args.request_id,
                   "expected": {str(case_id): batches.expected_fields(
                       case, [g.gate for g in chosen]) if args.granular and chosen
                       else case.qualification.revision},
                   "operations": [{"op": "reset", "qualification": str(case_id),
                                   "gates": [g.gate for g in chosen], "reason": args.reason,
                                   "expected_epochs": {g.gate: epochs[g.gate]
                                                       for g in chosen}}] if chosen else []}
        # Resolution only reads; the exact request is applied separately with `apply`.
        return {"selector": args.select, "matched": len(chosen), "request": request}, 0

    if command == "stage":
        parser = _parser("stage")
        parser.add_argument("--file", action="append", default=[])
        parser.add_argument("--directory", action="append", default=[])
        parser.add_argument("--message", action="append", default=[])
        parser.add_argument("--max-bytes", type=int)
        parser.add_argument("--ttl", type=int, default=3600)
        parser.add_argument("--request-id")
        args = parser.parse_args(argv)
        _one_stdin(args.message)
        if args.ttl <= 0:
            raise InvalidRequest("--ttl is a positive number of seconds")
        for kind, values in (("file", args.file), ("directory", args.directory)):
            if any(not os.path.isabs(v) for v in values):
                raise InvalidRequest(f"--{kind} takes an absolute path")
        if not (args.file or args.directory or args.message):
            raise InvalidRequest("stage at least one --file, --directory or --message")
        root = ledger.admit_root(state_root(args.state_root))
        # 27.06: with --request-id a retried stage reuses its captures.
        request = args.request_id
        refs = _captured(ledger, root, args.max_bytes, (), args.file, args.directory,
                         request=None if request is None else f"stage:{request}")
        refs += _captured(ledger, root, args.max_bytes, args.message,
                          request=None if request is None else f"stage-messages:{request}")
        captures = tuple(r.capture for r in refs)
        expires = ledger.now() + args.ttl
        token = ledger.pin(root, "stage:" + ",".join(captures), captures, expires)
        # Staging is an explicit, visible write: pinned captures for later requests.
        return {"staged": [{"capture": r.capture, "kind": r.kind, "availability": r.availability,
                            "object": ledger.evidence_object(root, r.capture)} for r in refs],
                "pin": token, "expires": expires}, 0

    parser = _parser("apply")
    parser.add_argument("--request", required=True)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--expected-preview")
    args = parser.parse_args(argv)
    raw = _read_stdin() if args.request == "-" else ledger.read_path(args.request)
    request = batches.parse_request(raw)
    root = ledger.admit_root(state_root(args.state_root))
    if args.preview:
        effects, fingerprint, readiness = batches.preview(ledger, root, request)
        return {"request_id": request.request_id, "applied": False, "fingerprint": fingerprint,
                "effects": batches.effects_json(effects),
                "readiness": [{"qualification": q, "ready": r, "not_ready": list(g)}
                              for q, r, g in readiness]}, 0
    effects, fingerprint, publication = batches.apply(ledger, root, request,
                                                      expected_preview=args.expected_preview)
    return {"request_id": request.request_id, "applied": True, "state": publication["state"],
            "fingerprint": fingerprint, "effects": batches.effects_json(effects),
            "bindings": publication["receipt"]["bindings"]}, 0


# --- 07.05: policy refresh -----------------------------------------------------

from ledgislate.domain.policy import Narrowing, ScopeDecision  # noqa: E402
from ledgislate.services.policy import preview_refresh, propose_refresh  # noqa: E402

COMMANDS = COMMANDS + ("policy", "git", "close")


def run_close(argv: list[str], ledger) -> tuple[dict, int]:
    """Close an open case without an action, recording when (27.06)."""
    from ledgislate.services.closing import close
    parser = _parser("close")
    _case_options(parser)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--accept-failure", action="append", default=[])
    parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    case_id = _case_id(args, ledger, root, ledger.load_cases(root))
    request = _request(args, ledger)
    return close(ledger, root, case_id, reason=args.reason, accept_failure=args.accept_failure,
                 operation_id=operation_for(request), request=request), 0


def _change_json(change) -> dict:
    return {"kind": change.kind, "from": change.old_id, "to": change.new_id,
            "added": [list(a) for a in change.added], "removed": [list(r) for r in change.removed],
            "changed": [{"gate": c.gate_id, "aspects": list(c.aspects),
                         "recertify": c.recertify} for c in change.changed],
            "narrowings": [f"{n.kind}:{n.subject}" for n in change.narrowings],
            "weight_limit_change": (list(change.weight_limit_change)
                                    if change.weight_limit_change is not None else None),
            "weight_limit": asdict(change.weight_limit) if change.weight_limit is not None else None}


def run_policy(argv: list[str], ledger) -> tuple[dict, int]:
    if not argv or argv[0] != "refresh":
        raise InvalidRequest("use 'policy refresh'")
    parser = _parser("policy refresh")
    _case_options(parser)
    parser.add_argument("--catalogue")
    parser.add_argument("--reason", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--expect-revision", type=int)
    parser.add_argument("--expect-policy")
    parser.add_argument("--accept-narrowing", action="append", default=[])
    parser.add_argument("--request-id")
    args = parser.parse_args(argv[1:])
    root = ledger.admit_root(state_root(args.state_root))
    book = ledger.load_cases(root)
    case_id = _case_id(args, ledger, root, book)
    case = book.get(case_id)
    tracked = None if args.catalogue else tracked_of(ledger, root)
    catalogue = {"source": "file" if args.catalogue else "state_root"}
    if tracked is not None:
        # 23.03: the tracked catalogue at the case's latest captured candidate;
        # `refresh` captures a newer candidate first.
        from ledgislate.services.tracked_catalogue import source as tracked_source
        if not case.candidates:
            raise InvalidRequest("the case has no captured candidate to read the tracked "
                                 "catalogue from")
        source, found = tracked_source(ledger, root, case.context, case.candidates[-1],
                                       tracked)
        catalogue = {"source": "tracked", "path": tracked.path, "blob": found["identity"],
                     "candidate": str(case.candidates[-1].id)}
    else:
        source = ledger.read_path(args.catalogue) if args.catalogue else ledger.read_file(
            root, "GATES.md")
    if source is None:
        raise InvalidRequest("no catalogue: pass --catalogue or add GATES.md to the state root")
    q = case.qualification
    change = preview_refresh(q, source, case=case)
    followed = rules_of(ledger, root)
    rules_row, new_rules = None, None
    if followed is not None:
        # 26.01: the tracked input rules at the case's latest captured candidate.
        from ledgislate.services.tracked_rules import frozen, load
        from ledgislate.domain.tracked_rules import rules_changes
        if not case.candidates:
            raise InvalidRequest("the case has no captured candidate to read the tracked "
                                 "rules from")
        latest = case.candidates[-1]
        text, new_rules, blob = load(ledger, root, case.context, latest, followed,
                                     catalogue=None if tracked is None else tracked.path)
        latest_text = text
        current_rules = case.rules[-1] if case.rules else None
        unchanged = (current_rules is not None
                     and (current_rules.path, current_rules.text) == (followed.path, text))
        rules_row = {"source": "tracked", "path": followed.path, "blob": blob,
                     "candidate": str(latest.id),
                     "from": ({"source": "state_root"} if current_rules is None
                              else rules_json(current_rules)),
                     "change": None if unchanged else rules_changes(
                         frozen(case) or input_policy(ledger, root), new_rules)}
    result = {"qualification": str(case_id), "change": _change_json(change),
              "catalogue": catalogue, **({"rules": rules_row} if rules_row else {}),
              "expected_revision": q.revision, "expected_policy": q.policy_id}
    if args.dry_run:
        return {**result, "applied": False}, 0
    if args.expect_revision is None or args.expect_policy is None:
        raise InvalidRequest("applying a policy refresh needs --expect-revision and "
                             "--expect-policy from its dry run")
    from ledgislate.domain.tracked_rules import NARROWINGS as RULE_NARROWINGS
    narrowings, rule_narrowings = [], []
    for item in args.accept_narrowing:
        kind, _, subject = item.partition(":")
        if kind in RULE_NARROWINGS:
            rule_narrowings.append(item)
        else:
            narrowings.append(Narrowing(kind, subject))
    rule_change = None if rules_row is None else rules_row["change"]
    if rule_change is not None or rule_narrowings:
        # Narrowed rules are accepted only by naming each one exactly, like obligations.
        expected = set(rule_change["narrowings"] if rule_change else ())
        if set(rule_narrowings) != expected or len(set(rule_narrowings)) != len(rule_narrowings):
            detail = "; ".join(f"{label}: " + ", ".join(sorted(rows)) for label, rows in (
                ("undecided", expected - set(rule_narrowings)),
                ("not narrowed", set(rule_narrowings) - expected)) if rows)
            raise Conflict(f"scope decision must name exactly the narrowed rules ({detail})")
    # Narrowed obligations are accepted only by naming each one exactly.
    decision = ScopeDecision(args.reason, tuple(narrowings)) if narrowings else None
    request = _request(args, ledger)

    def change_book(current):
        from dataclasses import replace
        c = current.get(case_id)
        refreshed = propose_refresh(c.qualification, source, reason=args.reason,
                                    expected_revision=args.expect_revision,
                                    expected_policy_id=args.expect_policy,
                                    scope_decision=decision, case=c)
        updated = replace(c, qualification=refreshed)
        if rule_change is not None:
            # 26.01: every gate is reprojected under the new rules and the revision recorded.
            from ledgislate.domain.tracked_rules import RulesRevision, apply_rules
            from ledgislate.services.invalidation import reproject
            if c.rules != case.rules:
                raise Conflict("the case's rules changed since the dry run")
            latest = updated.candidates[-1]
            rows, unknown = reproject(updated, new_rules, content=blob_reader(
                ledger, root, updated.context, latest))
            revision = RulesRevision(followed.path, rules_row["blob"], rules_row["candidate"],
                                     latest_text, request, args.reason,
                                     tuple(sorted(rule_narrowings)))
            book = current.replaced(updated)
            return apply_rules(book, case_id, revision, rows,
                               expected_revision=refreshed.revision, unknown_inputs=unknown)
        # A changed or added gate is projected under its new contract (19.01):
        # otherwise a result recorded after the refresh carries the old
        # projection and goes stale at the next refresh with nothing changed.
        before = {g.id: g.contract for g in c.qualification.gates}
        changed = {g.id for g in refreshed.gates if before.get(g.id) != g.contract}
        if changed and updated.candidates:
            latest = updated.candidates[-1]
            rows = dict(gate_projections(updated, latest, policy, context=latest.context,
                                         content=blob_reader(ledger, root, updated.context,
                                                             latest)))
            updated = replace(updated, qualification=replace(refreshed, gates=tuple(
                replace(g, projection=rows[g.id]) if g.id in changed else g
                for g in refreshed.gates)))
        return current.replaced(updated)

    policy = case_policy(ledger, root, case)
    book = ledger.transact(root, operation_for(request), canonical_json(
        {"policy_refresh": str(case_id), "source": hashlib.sha256(source).hexdigest(),
         "reason": args.reason, "expected": [args.expect_revision, args.expect_policy],
         **({"rules": rules_row["blob"]} if rules_row else {}),
         "narrowings": sorted(args.accept_narrowing)}), change_book)
    q = book.get(case_id).qualification
    return {**result, "applied": True, "policy": q.policy_id, "revision": q.revision,
            "request_id": request}, 0


# --- 13.01: explicitly linking source evidence ---------------------------------

COMMANDS = COMMANDS + ("link", "hooks", "rewrite", "retention", "maintenance", "verify",
                         "diagnose", "recover", "rebuild", "export", "import",
                         "backup", "restore", "rebind", "migrate-cases", "accept-loss")


def run_link(argv: list[str], ledger) -> tuple[dict, int]:
    """Link a source case's clearing pass for one gate into the named case."""
    from ledgislate.domain.links import link_result
    parser = _parser("link")
    _case_options(parser)
    parser.add_argument("--from", dest="source", required=True)
    parser.add_argument("--gate", required=True)
    parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    book = ledger.load_cases(root)
    case_id = _case_id(args, ledger, root, book)
    source_id = parse_id(args.source, "qualification")
    refuse_imported_source(ledger, root, source_id)
    source = book.get(source_id)
    request = _request(args, ledger)
    result_id = "result:" + operation_for("link:" + request).value
    captures = tuple(sorted({e.capture for row in source.evidence for e in row.evidence}))
    statuses = ledger.evidence_status(root, captures)
    now = ledger.now()
    book = ledger.transact(root, operation_for(request), canonical_json(
        {"link": str(case_id), "from": str(source_id), "gate": args.gate}),
        lambda current: link_result(current, case_id, source_id, args.gate,
                                    result_id=result_id, request=request, now=now,
                                    evidence=statuses))
    case = book.get(case_id)
    link = next(item for item in case.links if item.request == request)
    gate = next(row for row in assess(book, case_id, now=ledger.now(), evidence=statuses).gates
                if row.gate == args.gate)
    return {"qualification": str(case_id), "gate": link.gate, "result": link.result,
            "source_case": link.source_case, "source_result": link.source_result,
            "source_candidate": link.source_candidate, "source_epoch": link.source_epoch,
            "applicability": gate.applicability, "ready": gate.ready,
            "request_id": request}, 0


# --- 17.01: structural and payload integrity ------------------------------------

def run_verify(argv: list[str], ledger) -> tuple[dict, int]:
    """Read-only integrity check; exit 1 when anything does not hold.

    Without --payloads only object presence is checked and the result says it
    is partial. Either way it is storage evidence, never test evidence.
    """
    parser = _parser("verify")
    parser.add_argument("--payloads", action="store_true")
    _scope_options(parser)
    args = parser.parse_args(argv)
    _check_scope(args)
    root = ledger.admit_root(state_root(args.state_root))
    report = ledger.verify_integrity(root, args.payloads, args.recent, _progress(args))
    report = {**report, "temporary_root": temporary_root(state_root(args.state_root))}
    return report, 0 if report["ok"] else 1


def run_accept_loss(argv: list[str], ledger) -> tuple[dict, int]:
    """Acknowledge exact missing payloads without making absent evidence available."""
    parser = _parser("accept-loss")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--confirm-history-loss", action="store_true")
    parser.add_argument("--plan-digest")
    parser.add_argument("--request-id")
    parser.add_argument("--progress", action="store_true")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    if args.dry_run:
        result = ledger.loss_preview(root, _progress(args))
        return result, 0 if result["can_accept"] else 1
    request = _request(args, ledger)
    result = ledger.accept_loss(root, operation_for("accept-loss:" + request),
                                args.confirm_history_loss, args.plan_digest, _progress(args))
    return {"request_id": request, **result}, 0


def _scope_options(parser) -> None:
    """`--recent N` and `--progress` for `verify` and `diagnose` (32.04)."""
    parser.add_argument("--recent", type=int, metavar="N",
                        help="check projections and cases of the head and N earlier "
                             "generations only; the default checks every generation")
    parser.add_argument("--progress", action="store_true",
                        help="report each step as a JSON line on standard error")


def _check_scope(args) -> None:
    if args.recent is not None and args.recent < 0:
        raise InvalidRequest("--recent is a nonnegative number of generations")


def _progress(args):
    """One JSON line per step on standard error; standard output is unchanged."""
    if not args.progress:
        return None

    def report(step: dict) -> None:
        sys.stderr.write(json.dumps(step, sort_keys=True) + "\n")
        sys.stderr.flush()
    return report


# --- 17.02: diagnosis, explicit recovery and projection rebuild -----------------

def run_repair(command: str, argv: list[str], ledger) -> tuple[dict, int]:
    """`diagnose` is read-only; `recover` and `rebuild` act only on recognized states.

    Anything unrecognized is refused with the visible decision it needs; Git
    actions are never resolved here, and history is never rewritten.
    """
    parser = _parser(command)
    if command == "diagnose":
        parser.add_argument("--payloads", action="store_true")
        parser.add_argument("--grace", type=int, default=3600)
        _scope_options(parser)
    elif command == "recover":
        parser.add_argument("--reclaim-staging", action="store_true")
        parser.add_argument("--grace", type=int, default=3600)
    else:
        parser.add_argument("--restore-earlier", action="append", default=[])
        parser.add_argument("--accept-loss", action="store_true")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    if command != "rebuild" and args.grace < 0:
        raise InvalidRequest("--grace is a nonnegative number of seconds")
    root = ledger.admit_root(state_root(args.state_root))
    if command == "diagnose":
        _check_scope(args)
        report = ledger.diagnose_state(root, args.payloads, args.grace, args.recent,
                                       _progress(args))
        report = {**report, "temporary_root": temporary_root(state_root(args.state_root))}
        return report, 1 if report["attention"] else 0
    if command == "recover":
        return ledger.recover_state(root, args.reclaim_staging, args.grace), 0
    restore = [str(parse_id(case, "qualification")) for case in args.restore_earlier]
    if args.dry_run:
        return ledger.rebuild_preview(root, restore, args.accept_loss), 0
    request = _request(args, ledger)
    result = ledger.rebuild_projections(root, operation_for("rebuild:" + request), restore,
                                        args.accept_loss)
    return {"request_id": request, **result}, 0


def run_migrate_cases(argv: list[str], ledger) -> tuple[dict, int]:
    """Upgrade the root to case history entries and migrate its cases (31.02).

    Both steps are explicit and repeatable under the same request ID: the
    format upgrade changes no recorded byte, and the migration is one ordinary
    publication, refused unless every case rebuilds to its schema-1 value.
    """
    parser = _parser("migrate-cases")
    parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    request = _request(args, ledger)
    version = ledger.upgrade_format(root, operation_for("upgrade:" + request))
    result = ledger.migrate_cases(root, operation_for("migrate-cases:" + request))
    return {"request_id": request, "format": version.version,
            "format_replayed": version.replayed, **result}, 0


__all__ = ["COMMANDS", "run"]
