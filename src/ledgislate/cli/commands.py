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
import hashlib
import os

from ledgislate.domain.cases import CaseBook, open_case, select_case
from ledgislate.domain.contracts import Gate, Projection, Qualification
from ledgislate.domain.coverage import InputPolicy, parse_input_policy
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import TypedID, canonical_json, parse_id
from ledgislate.services.invalidation import gate_projections
from ledgislate.services.policy import capture_policy, create_qualification

COMMANDS = ("init", "begin", "select", "cases")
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


def input_policy(ledger, root) -> InputPolicy:
    import tomllib
    data = ledger.read_file(root, "ledgislate.toml")
    if data is None:
        return InputPolicy((), (), ())
    try:
        config = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise InvalidRequest(f"ledgislate.toml is invalid: {error}") from None
    return parse_input_policy(config)


def context_of(args, ledger, root) -> str:
    if (args.repository is None) == (args.context is None):
        raise InvalidRequest("name exactly one of --repository PATH or --context none:NAME")
    if args.context is not None:
        if not args.context.startswith("none:") or len(args.context) <= 5:
            raise InvalidRequest("--context names an explicit non-Git context as none:NAME")
        return args.context
    if not os.path.isabs(args.repository):
        raise InvalidRequest("--repository is an absolute path")
    return ledger.context(root, args.repository, index=args.index)


def run(command: str, argv: list[str], ledger) -> tuple[dict, int]:
    """Run one ledger command; returns (result, exit status)."""
    parser = _parser(command)
    if command == "init":
        parser.add_argument("--state-root")
        parser.add_argument("--source-root", action="append", default=[])
        parser.add_argument("--allow-inside-source", action="store_true")
        parser.add_argument("--exclude", action="append", default=[])
        args = parser.parse_args(argv)
        return ledger.create_root(state_root(args.state_root),
                                  source_roots=tuple(args.source_root),
                                  allow_inside_source=args.allow_inside_source,
                                  excludes=tuple(args.exclude)), 0
    if command == "cases":
        parser.add_argument("--repository")
        parser.add_argument("--index")
        parser.add_argument("--context")
        parser.add_argument("--archived", action="store_true")
        args = parser.parse_args(argv)
        root = ledger.admit_root(state_root(args.state_root))
        book = ledger.load_cases(root)
        if args.repository is None and args.context is None:
            cases = book.cases
            current = {str(cid) for _, cid in book.selected}
        else:
            context = context_of(args, ledger, root)
            cases = book.history(context, archived=args.archived)
            chosen = book.current(context)
            current = {str(chosen.id)} if chosen else set()
        return {"cases": [{"id": str(c.id), "context": c.context, "state": c.state,
                           "archived": c.archived, "current": str(c.id) in current,
                           "profile": c.qualification.population.profile_id
                           if c.qualification.population else None}
                          for c in cases]}, 0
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
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    context = context_of(args, ledger, root)
    source = ledger.read_path(args.catalogue) if args.catalogue else ledger.read_file(
        root, "GATES.md")
    if source is None:
        raise InvalidRequest("no catalogue: pass --catalogue or add GATES.md to the state root")
    snapshot = capture_policy(source, args.profile)
    policy = input_policy(ledger, root)
    request = _request(args, ledger)
    case_id = (parse_id(args.qualification, "qualification") if args.qualification
               else TypedID("qualification", operation_for("case:" + request).value))
    candidate_id = TypedID("candidate", operation_for("candidate:" + request).value)
    if args.context is not None:
        if not args.path or not args.include:
            raise InvalidRequest("a non-Git case captures --path DIR with --include patterns")
        candidate = ledger.capture(root, "fileset", candidate_id, args.path,
                                   include=tuple(args.include))
    else:
        candidate = ledger.capture(root, "git.commit", candidate_id, args.repository,
                                   index=args.index)
    active = tuple(i.id for i in snapshot.population.instances if i.requirement != "disabled")
    empty = Qualification(str(case_id), candidate.admitted(), "unfrozen",
                          tuple(Gate(name, 0, Projection(complete=False)) for name in active))
    qualification = create_qualification(empty, source, args.profile)

    def change(book: CaseBook) -> CaseBook:
        from dataclasses import replace
        opened = open_case(book, qualification, context, case_id=case_id,
                           select=not args.no_select)
        case = replace(opened.get(case_id), candidates=(candidate,))
        rows = dict(gate_projections(case, candidate, policy))
        case = replace(case, qualification=replace(case.qualification, gates=tuple(
            replace(g, projection=rows[g.id]) for g in case.qualification.gates)))
        return CaseBook(tuple(case if c.id == case_id else c for c in opened.cases),
                        opened.selected)

    book = ledger.transact(root, operation_for(request), canonical_json(
        {"begin": str(case_id), "profile": args.profile, "context": context,
         "candidate": str(candidate.content_id)}), change)
    case = book.get(case_id)
    return {"qualification": str(case_id), "context": context, "profile": args.profile,
            "policy": case.qualification.policy_id, "candidate": str(candidate.id),
            "candidate_content": str(candidate.content_id),
            "gates": [g.id for g in case.qualification.gates],
            "selected": not args.no_select, "request_id": request}, 0


__all__ = ["COMMANDS", "run"]
