"""Small, import-safe bootstrap dispatcher shared by both executable entry points."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence

from ledgislate.domain.errors import InvalidRequest, LedgislateError, UnsupportedCapability
from ledgislate.services.introspection import runtime_info


_HELP = """usage: ledgislate [-h] [--version] [--json] [help|version|capabilities]

Inspect Ledgislate's version and implemented capabilities.

commands:
  help          show this help message (also the default)
  version       show the package version
  capabilities  list implemented operations

options:
  -h, --help    show this help message
  --version     show the package version
  --json        emit version/capabilities or errors as JSON

Ledger, workspace and Git operations are not implemented yet.
"""
_LEDGER_HELP = """
ledger commands (state root: --state-root or LEDGISLATE_STATE_ROOT):
  init          create a state root outside the source tree
  begin         open a case for a profile and a captured candidate
  select        make a case current in its repository or context
  cases         list cases, or the cases of one context
  attempt       start a ticketed attempt, or finish one with an outcome
  record, done  record an outcome (done records a pass) with evidence
  check         report readiness; exit 1 when not ready
  refresh       capture the current candidate and reevaluate applicability
  reset         preview (--dry-run) or apply a reset of named gates or --all
  impact        explain which gates the current sources retain or stale
  rules test    check input rules against before/after fixtures
  status        explain why each gate is or is not ready
  history       page through a case's recorded events, old passes included
  evidence      page through a case's evidence with its current availability
  action uses   find the cases and results one action used, by exact ID
"""


def _parse(args: list[str]) -> tuple[str | None, set[str]]:
    # argparse's gettext setup probes locale files. This small, exact grammar
    # keeps bootstrap inspection independent of filesystem and locale state.
    flags: set[str] = set()
    commands: list[str] = []
    options = True
    for arg in args:
        if options and arg == "--":
            options = False
        elif options and arg.startswith("-"):
            if arg not in ("-h", "--help", "--version", "--json"):
                raise InvalidRequest(f"Unknown option {arg!r}.")
            flags.add("--help" if arg == "-h" else arg)
        else:
            commands.append(arg)
    if len(commands) > 1:
        raise InvalidRequest("Expected one command: help, version, or capabilities.")
    return (commands[0] if commands else None), flags


def escape(text: str) -> str:
    """Make text inert on a terminal: every nonprintable character becomes \\u{XXXX}.

    That covers C0 and C1 controls (including ESC and CSI), bidirectional and
    other format characters, line and paragraph separators, and the surrogates
    that stand for undecodable bytes.
    """
    return "".join(ch if ch.isprintable() or ch == " " else f"\\u{{{ord(ch):04x}}}"
                   for ch in text)


def _envelope(command: str | None, *, result: dict | None = None,
              error: LedgislateError | None = None) -> str:
    return json.dumps({
        "schema": 1,
        "command": command,
        "ok": error is None,
        "result": result,
        "error": None if error is None else {"code": error.code, "message": error.message},
    }, ensure_ascii=True, sort_keys=True)


def _ledger_command(args: list[str], ledger, json_output: bool) -> int:
    from .commands import run

    command = args[0]
    try:
        result, status = run(command, args[1:], ledger)
    except LedgislateError as exc:
        if json_output:
            print(_envelope(command, error=exc), file=sys.stderr)
        else:
            print(f"ledgislate: {exc.code}: {escape(exc.message)}", file=sys.stderr)
        return 3 if exc.code in ("storage_failure", "integrity_failure", "internal_error") else 2
    if json_output:
        print(_envelope(command, result=result))
    else:
        for key, value in result.items():
            print(f"{key}: {escape(json.dumps(value, ensure_ascii=False))}")
    return status


def main(argv: Sequence[str] | None = None, *, ledger=None) -> int:
    """Return an exit status; importing this module never dispatches a command.

    Without a `ledger` only the bootstrap commands exist. The composition root
    (`ledgislate.wiring`) supplies one for the ledger commands.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    option_args = args[:args.index("--")] if "--" in args else args
    json_output = "--json" in option_args
    if ledger is not None and args and args[0] in _ledger_commands():
        return _ledger_command(args, ledger, json_output)
    command = None
    try:
        command, flags = _parse(args)
        info = runtime_info()
        capabilities = info.capabilities + (_ledger_commands() if ledger is not None else ())
        if command in _ledger_commands() and ledger is not None:
            raise InvalidRequest(f"put {command!r} first; it takes its own options")
        if command is not None and command not in capabilities:
            raise UnsupportedCapability(f"Command {command!r} is not implemented.")
        if "--version" in flags and (command is not None or "--help" in flags):
            raise InvalidRequest("Use --version alone or with --json.")
        if "--version" in flags:
            command = "version"
        elif "--help" in flags or command is None:
            command = "help"
        if command == "help":
            if json_output:
                raise InvalidRequest("--json requires version or capabilities.")
            print(_HELP + (_LEDGER_HELP if ledger is not None else ""), end="")
        else:
            result: dict = {"version": info.version}
            if command == "capabilities":
                result["capabilities"] = list(capabilities)
            if json_output:
                print(_envelope(command, result=result))
            elif command == "version":
                print(f"ledgislate {info.version}")
            else:
                print(f"ledgislate {info.version}\nCapabilities: {', '.join(capabilities)}")
        return 0
    except LedgislateError as exc:
        if json_output:
            print(_envelope(command, error=exc), file=sys.stderr)
        else:
            print(f"ledgislate: {exc.code}: {escape(exc.message)}", file=sys.stderr)
        return 2 if isinstance(exc, (InvalidRequest, UnsupportedCapability)) else 3


def _ledger_commands() -> tuple[str, ...]:
    from .commands import COMMANDS
    return COMMANDS


__all__ = ["escape", "main"]
