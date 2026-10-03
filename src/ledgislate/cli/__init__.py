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


def _envelope(command: str | None, *, result: dict | None = None,
              error: LedgislateError | None = None) -> str:
    return json.dumps({
        "schema": 1,
        "command": command,
        "ok": error is None,
        "result": result,
        "error": None if error is None else {"code": error.code, "message": error.message},
    }, ensure_ascii=True, sort_keys=True)


def main(argv: Sequence[str] | None = None) -> int:
    """Return an exit status; importing this module never dispatches a command."""
    args = list(sys.argv[1:] if argv is None else argv)
    option_args = args[:args.index("--")] if "--" in args else args
    json_output = "--json" in option_args
    command = None
    try:
        command, flags = _parse(args)
        info = runtime_info()
        if command is not None and command not in info.capabilities:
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
            print(_HELP, end="")
        else:
            result: dict = {"version": info.version}
            if command == "capabilities":
                result["capabilities"] = list(info.capabilities)
            if json_output:
                print(_envelope(command, result=result))
            elif command == "version":
                print(f"ledgislate {info.version}")
            else:
                print(f"ledgislate {info.version}\nCapabilities: {', '.join(info.capabilities)}")
        return 0
    except LedgislateError as exc:
        if json_output:
            print(_envelope(command, error=exc), file=sys.stderr)
        else:
            print(f"ledgislate: {exc.code}: {exc.message}", file=sys.stderr)
        return 2 if isinstance(exc, (InvalidRequest, UnsupportedCapability)) else 3


__all__ = ["main"]
