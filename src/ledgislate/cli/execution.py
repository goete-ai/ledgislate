"""Thin argv adapters for optional execution, import and explicit selection."""

import argparse
import os

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.executions import CapturePolicy, Command
from ledgislate.domain.identity import parse_id
from ledgislate.services import execution
from .commands import _parser, _case_options, _case_id, _request, state_root, weight_fields


def dispatch(command, argv, ledger):
    if command in ("result", "attempt"):
        allowed = ("evaluate", "select") if command == "result" else ("show",)
        if not argv or argv[0] not in allowed:
            raise InvalidRequest(f"{command} needs one of: {', '.join(allowed)}")
        command, argv = command + " " + argv[0], argv[1:]
    parser = _parser(command)
    _case_options(parser)
    if command != "attempt show":
        parser.add_argument("--request-id")
    if command != "result select":
        parser.add_argument("--ticket", required=True)
    if command in ("run", "import-report", "result evaluate"):
        parser.add_argument("--auto-select", action="store_true")
    if command == "run":
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--destination")
        source.add_argument("--workspace")
        parser.add_argument("--allow-workspace", action="store_true")
        parser.add_argument("--cwd", default=".")
        parser.add_argument("--env", action="append", default=[])
        parser.add_argument("--environment-file")
        parser.add_argument("--timeout-ms", type=int, default=300_000)
        parser.add_argument("--max-output-bytes", type=int, default=16_777_216)
        parser.add_argument("--terminate-grace-ms", type=int, default=250)
        parser.add_argument("--drain-timeout-ms", type=int, default=250)
        parser.add_argument("argv", nargs=argparse.REMAINDER)
    elif command == "import-report":
        parser.add_argument("--file", required=True)
        parser.add_argument("--max-bytes", type=int)
        parser.add_argument("--actor", default="cli")
    elif command == "result evaluate":
        parser.add_argument("--source", choices=("execution", "report"), required=True)
        parser.add_argument("--source-id", required=True)
    elif command == "result select":
        parser.add_argument("--result", required=True)
        parser.add_argument("--expect-revision", type=int, required=True)
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    case_id = _case_id(args, ledger, root, ledger.load_cases(root))
    if command == "result select":
        receipt = execution.select(ledger, root, case_id, args.result,
                                   request_id=_request(args, ledger),
                                   expected_revision=args.expect_revision)
        return _with_weights(ledger, root, case_id, receipt), 0 if receipt["ready"] else 1
    ticket_id = parse_id(args.ticket, "ticket")
    if command == "attempt show":
        return execution.inspect_attempt(ledger, root, case_id, ticket_id), 0
    if command == "run":
        if not args.argv or args.argv[0] != "--" or len(args.argv) == 1:
            raise InvalidRequest("run requires an explicit argv after '--'")
        if args.allow_workspace and not args.workspace:
            raise InvalidRequest("--allow-workspace needs --workspace")
        pairs = tuple(tuple(item.split("=", 1)) for item in args.env)
        command_value = Command(tuple(args.argv[1:]), args.cwd, environment=pairs)
        environment = (execution.environment_declarations(execution.read_document(
            ledger.read_path(args.environment_file))) if args.environment_file else None)
        receipt = execution.run(ledger, root, case_id, ticket_id, command_value,
            request_id=_request(args, ledger), destination=args.destination, workspace=args.workspace,
            require_immutable=not args.allow_workspace, environment=environment,
            capture_policy=CapturePolicy(args.timeout_ms, args.max_output_bytes,
                                         args.terminate_grace_ms, args.drain_timeout_ms),
            auto_select=args.auto_select)
    elif command == "import-report":
        if not os.path.isabs(args.file):
            raise InvalidRequest("--file needs an absolute report path")
        receipt = execution.import_report(ledger, root, case_id, ticket_id, args.file,
            request_id=_request(args, ledger), actor=args.actor, auto_select=args.auto_select,
            max_bytes=args.max_bytes)
    else:
        receipt = execution.evaluate(ledger, root, case_id, ticket_id,
            source=args.source, source_id=args.source_id, request_id=_request(args, ledger),
            auto_select=args.auto_select)
    negative = receipt["evaluation"]["outcome"] in ("failed", "interrupted", "not_run")
    negative = negative or (args.auto_select and not receipt["selection"]["selected"])
    return _with_weights(ledger, root, case_id, receipt), int(negative)


def _with_weights(ledger, root, case_id, receipt):
    # Read after publication, outside the receipt: the advisory can never
    # alter what was recorded, selected or replayed, nor rerun anything.
    return {**receipt, **weight_fields(ledger.load_cases(root).get(case_id))}
