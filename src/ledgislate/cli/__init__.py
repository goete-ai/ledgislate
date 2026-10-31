"""Small, import-safe bootstrap dispatcher shared by both executable entry points."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence

from ledgislate.domain.errors import (Conflict, InvalidRequest, LedgislateError, NotReady,
                                      UnsupportedCapability)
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
  commit-modes  list supported commit argv modes and precise refusals
  select        make a case current in its repository or context
  cases         list cases, or the cases of one context
  close         close a case without an action, recording when, for retention
  attempt       start a ticketed attempt, or finish one with an outcome
  run           capture an explicit argv once against an original ticket
  import-report validate an owned report against its preissued ticket and plan
  result evaluate interpret a recorded execution/report without executing it
  result select choose an exact recorded result with an inspected revision
  record, done  record an outcome (done records a pass) with evidence
  check         report readiness; exit 1 when not ready
  refresh       capture the current candidate and reevaluate applicability
  reset         preview (--dry-run) or apply a reset of named gates or --all
  impact        explain which gates the current sources retain or stale
  rules test    check input rules against before/after fixtures
  status        explain why each gate is or is not ready
  history       page through a case's recorded events, old passes included
  evidence      page through a case's evidence with its current availability
  evidence withdraw  preview (--dry-run) or apply withdrawing one capture, with a reason
  action prepare  freeze an exact, short-lived action preparation and pin evidence
  action verify   report whether a preparation is still usable; exit 1 if not
  action cancel   cancel a preparation with a reason and release its pins
  action observe  verify a claimed commit against the preparation and record it
  action finalize finalize an observed action, close the case and link its results
  action diagnose explain an action's state after a crash, with safe advice
  action reconcile record a proven outcome and finalize it, or keep it unresolved
  action uses   find the cases and results one action used, by exact ID
  apply         preview or apply one schema-1 JSON batch request (file or '-')
  request resolve  turn a selector into an exact request without applying it
  stage         capture and pin evidence now for later requests
  policy refresh  preview (--dry-run) or apply a catalogue revision to an open case
  git commit    prepare, run 'git commit ARGS' once, then observe and finalize it
  link          explicitly link another case's current pass for one gate into a case
  hooks         install, remove or inspect owned forwarding Git hooks (explicit --scope);
                replay or list spooled post-commit observations
  rewrite import  record Git post-rewrite input (stdin) or a versioned mapping file
  rewrite reuse   link a related case's passes where exact inputs still match
  rewrite suggest patch-id correspondence hints (never a reuse decision)
  rewrite lineage forward/backward lineage of a commit with current labels
  rewrite reconcile retained records, object checks and reflog hints (--apply)
  retention holds   live references, holds and retention-eligible objects (read-only)
  retention pin     pin or unpin evidence explicitly, with a reason
  retention pack    pack objects losslessly (verified); recover-packs resumes interrupted packs
  retention derive  create or verify an explicit lossy derivative (never the original)
  retention delete  tombstone payloads under a policy, then reclaim unshared bytes
  retention purge-metadata  explicitly erase an unreferenced deleted capture's metadata
  maintenance plan   list retention steps the policy allows now (read-only)
  maintenance apply  revalidate a plan under the collection guard and apply what still holds
  maintenance runs   list automatic budget maintenance runs and interrupted applies
  verify        check generations, records, cases and evidence (read-only); --payloads
                reads every retained representation; never test evidence
  diagnose      list everything needing attention and its explicit repair (read-only)
  recover       finish recognized interrupted publications and packs; --reclaim-staging
  rebuild       republish the projections records derive; lost ones need --restore-earlier
  accept-loss   record exact missing history, finished cases and payloads; --dry-run
  export        write a portable archive of cases, evidence and an integrity inventory
  import        validate and import an archive; imported cases stay imported and read-only
  backup        write a coherent, verified copy of one generation into a new directory
  restore       build a new state root from a verified backup; stale preparations are cancelled
  rebind        explicitly confirm or relocate a restored repository registration
  git merge     merge a qualified integration; --no-commit/conflicts hand off to --continue
  completion    print a bash, zsh or fish completion script (reads no state)

Commit capture: begin/refresh accept --commit-args '["--all","-m","message"]'.
Arguments are exact argv after git commit, relative to --repository; --index
names an explicit alternate index. Omitted argv on refresh/action preparation
preserves a captured invocation. 'git commit [case options] -- ARGS' runs the
real Git once per request ID; its output goes to stderr, the receipt to stdout.

Branch and integration cases: begin --branch REF, or --integrate SOURCE --into
DESTINATION [--mode merge|squash|fast-forward] [--strategy-option X]. Identity
is the exact tips, merge bases and options, never the ref names.

Text from standard input: '--message -', 'rules test --cases -' or
'apply --request -' (one '-' per command; never a terminal). '--edit' opens
--editor, VISUAL or EDITOR on a draft kept under the state root until the
message is published. Nothing
prompts when an argument is omitted.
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


# Exit statuses, frozen with the envelope schema. Scripts branch on these and
# on `error.code`, never on message text.
EXIT_OK, EXIT_NEGATIVE, EXIT_USAGE, EXIT_FAILURE, EXIT_OUTPUT = 0, 1, 2, 3, 4
_FAILURE_CODES = frozenset({"storage_failure", "integrity_failure", "internal_error",
                            "pending_recovery"})
# Commands with a negative but well-formed answer (exit 1) and its outcome name.
_NEGATIVE = {"check": "not_ready", "rules.test": "mismatch",
             "action.verify": "invalid", "run": "not_qualified",
             "import-report": "not_qualified", "result.evaluate": "not_qualified",
             "result.select": "not_ready", "git.commit": "not_finalized",
             "git.merge": "not_finalized", "verify": "integrity_problems",
             "diagnose": "attention_needed", "accept-loss": "losses_refused"}
_SUBCOMMANDS = {"attempt": ("start", "finish", "show"), "result": ("evaluate", "select"), "rules": ("test",), "request": ("resolve",),
                "evidence": ("withdraw",),
                "policy": ("refresh",), "git": ("commit", "merge"),
                "hooks": ("install", "uninstall", "status", "forward", "spool", "replay", "discard"),
                "rewrite": ("import", "reuse", "suggest", "lineage", "reconcile"),
                "retention": ("holds", "pin", "unpin", "pack", "recover-packs", "derive", "delete",
                      "purge-metadata"),
                "maintenance": ("plan", "apply", "runs"),
                "action": ("prepare", "verify", "cancel", "observe", "finalize",
                           "diagnose", "reconcile", "uses")}


class _Interrupted(LedgislateError):
    code = "interrupted"


class _Internal(LedgislateError):
    code = "internal_error"


class _OutputFailed(LedgislateError):
    code = "output_failed"


def command_id(args: Sequence[str]) -> str | None:
    """The stable identifier of a ledger command, such as `attempt.start`."""
    if not args:
        return None
    sub = _SUBCOMMANDS.get(args[0], ())
    return f"{args[0]}.{args[1]}" if len(args) > 1 and args[1] in sub else args[0]


def _envelope(command: str | None, *, result: dict | None = None,
              error: LedgislateError | None = None, outcome: str | None = None,
              publication: dict | None = None, budget: dict | None = None) -> str:
    return json.dumps({
        "schema": 1,
        "command": command,
        "ok": error is None,
        "outcome": outcome or ("succeeded" if error is None else "failed"),
        "result": result,
        "error": None if error is None else {"code": error.code, "message": error.message},
        "publication": publication,
        # Present only when the write left the store over its budget (29.03).
        **({"budget": budget} if budget is not None else {}),
    }, ensure_ascii=True, sort_keys=True)


def _exit_for(error: LedgislateError) -> int:
    if isinstance(error, _Interrupted):
        return 128 + error.signal
    return EXIT_FAILURE if error.code in _FAILURE_CODES else EXIT_USAGE


class _Observed:
    """The ledger as seen by one command: which requests it named and published."""

    def __init__(self, ledger):
        self._ledger = ledger
        self.generated: list[str] = []
        self.request_id: str | None = None
        self.started = 0
        self.published: list[dict] = []
        self.roots: list = []

    def __getattr__(self, name):
        return getattr(self._ledger, name)

    def admit_root(self, path):
        root = self._ledger.admit_root(path)
        self.roots.append(root)
        return root

    def new_id(self, kind):
        value = self._ledger.new_id(kind)
        if kind == "operation":
            self.generated.append(str(value))
        return value

    def transact(self, root, operation, request, change, *, receipt=None, policies=(),
                 unavailable=frozenset()):
        self._remember_request(request)
        self.started += 1
        before = len(getattr(self._ledger, "publications", ()))
        options = {} if receipt is None else {"receipt": receipt}
        if policies:
            options["policies"] = policies
        if unavailable:
            options["unavailable"] = unavailable
        try:
            book = self._ledger.transact(root, operation, request, change, **options)
        except (InvalidRequest, UnsupportedCapability, Conflict, NotReady):
            # A typed refusal of the request is raised before anything is
            # written: nothing was in flight, so nothing is reported (19.02).
            self.started -= 1
            raise
        after = getattr(self._ledger, "publications", ())
        self.published.extend(after[before:] or [{"state": "published"}])
        return book

    def migrate_cases(self, root, operation):
        """A migration publishes outside `transact` (31.02); report it the same way."""
        before = len(getattr(self._ledger, "publications", ()))
        self.started += 1
        result = self._ledger.migrate_cases(root, operation)
        after = getattr(self._ledger, "publications", ())[before:]
        if after:
            self.published.extend(after)
        else:
            self.started -= 1  # Nothing to migrate: nothing was published.
        return result

    def lookup_request(self, root, operation, request):
        self._remember_request(request)
        self.started += 1
        found = self._ledger.lookup_request(root, operation, request)
        if found is None:
            self.started -= 1
        else:
            self.published.append({key: found[key]
                                   for key in ("state", "generation", "sequence")})
        return found

    def _remember_request(self, request):
        # A batch derives its operation ID from the caller's request ID, so it
        # never calls new_id("operation"). Retain that exact public identity
        # before either lookup (which may recover) or publication can fail.
        # This is observational only: the shared service owns validation.
        try:
            body = json.loads(request)
        except (TypeError, ValueError):
            return
        if isinstance(body, dict) and isinstance(body.get("request_id"), str):
            self.request_id = body["request_id"]

    def publication(self, result: dict | None) -> dict | None:
        """Publication facts for the envelope; `unknown` while a write was in flight."""
        request = ((result or {}).get("request_id") or self.request_id
                   or (self.generated[-1] if self.generated else None))
        if self.started > len(self.published):
            return {"state": "unknown", "request_id": request}
        if not self.published:
            return None
        return {**self.published[-1], "request_id": request}


def _weight_source(entry: dict) -> str:
    if entry["source"] == "measured":
        count = len(entry["sample_runs"])
        return (f"measured median of {count} captured run{'s' if count != 1 else ''}, "
                f"rule {entry['rule']}")
    kind = {"authored_override": "override", "authored_fallback": "fallback"}
    return f"authored {kind.get(entry['reason'], entry['reason'])}"


def weight_warning(result: dict) -> str | None:
    """One aggregated advisory line for an exceeded ceiling, or None.

    An estimate (with its measured or authored source) is kept apart from the
    latest timed execution, which may be ineligible and never sets the estimate.
    Unknown estimates are listed as unknown, never as exceeded.
    """
    report = result.get("weight_limit") if isinstance(result, dict) else None
    if not isinstance(report, dict) or report.get("status") != "exceeded":
        return None
    ceiling = report["max_gate_weight_ms"]
    entries = {row["gate_id"]: row for row in report["gates"]}
    latest = {row["gate_id"]: row for row in result.get("latest_executions", ())}
    parts = []
    for gate in report["exceeded"]:
        entry, run = entries[gate], latest.get(gate)
        seen = ("no timed execution" if not run or run["run_id"] is None else
                f"latest execution {run['duration_ms']} ms, {run['run_id']} ({run['state']})")
        parts.append(f"{gate} estimate {entry['duration_ms']} ms "
                     f"({_weight_source(entry)}; {seen})")
    count = len(parts)
    text = (f"ledgislate: warning: weight_limit_exceeded: qualification "
            f"{result.get('qualification')} profile {report['profile_id']}: {count} required "
            f"gate instance{'s' if count != 1 else ''} exceed{'' if count != 1 else 's'} the "
            f"maximum gate weight of {ceiling} ms per instance: " + "; ".join(parts) + ".")
    if report["unknown"]:
        text += " Unknown estimates (not exceeded): " + ", ".join(report["unknown"]) + "."
    text += (" Advisory only: readiness, results and exit status are unchanged; "
             "see weight_limit in --json output.")
    return escape(text)


def _emit(text: str, stream) -> None:
    stream.write(text + "\n")
    stream.flush()


def _report(stream, text: str) -> None:
    """Best-effort diagnostics; a closed stderr must not turn into a traceback."""
    try:
        _emit(text, stream)
    except (OSError, ValueError):
        pass


def _quiet_stdout() -> None:
    # The interpreter flushes stdout at exit; after a failed write that flush
    # would fail again and print a traceback, so point it somewhere harmless.
    try:
        import os
        descriptor = os.open(os.devnull, os.O_WRONLY)
        os.dup2(descriptor, sys.stdout.fileno())
        os.close(descriptor)
    except (OSError, ValueError, AttributeError):
        pass


def _ledger_command(args: list[str], ledger, json_output: bool) -> int:
    import signal
    import threading

    from .commands import run

    command = command_id(args)
    observed = _Observed(ledger)
    restore = None

    def interrupted(signum, frame):
        raise KeyboardInterrupt(signum)

    if threading.current_thread() is threading.main_thread():
        restore = signal.signal(signal.SIGTERM, interrupted)
    try:
        try:
            result, status = run(args[0], args[1:], observed)
        except LedgislateError as exc:
            error = exc
        except KeyboardInterrupt as exc:
            signum = exc.args[0] if exc.args and type(exc.args[0]) is int else signal.SIGINT
            error = _Interrupted("interrupted; repeat the same request ID to learn whether "
                                 "it was published")
            error.signal = int(signum)
        except Exception as exc:  # A defect must still yield a typed envelope, not a trace.
            error = _Internal(f"unexpected {type(exc).__name__}: {exc}")
        else:
            error = None
    finally:
        if restore is not None:
            signal.signal(signal.SIGTERM, restore)
    publication = observed.publication(None if error else result)
    if error is not None:
        if json_output:
            _report(sys.stderr, _envelope(command, error=error, publication=publication))
        else:
            note = "" if publication is None else (
                f" (request {publication['request_id']}: {publication['state']})")
            _report(sys.stderr, f"ledgislate: {error.code}: {escape(error.message)}{note}")
        return _exit_for(error)
    outcome = _NEGATIVE.get(command, "succeeded") if status == EXIT_NEGATIVE else "succeeded"
    budget = _over_budget(command, observed)
    try:
        if json_output:
            _emit(_envelope(command, result=result, outcome=outcome, publication=publication,
                            budget=budget), sys.stdout)
        elif command == "completion":  # The script itself, ready to source.
            _emit(result["script"].rstrip("\n"), sys.stdout)
        else:
            _emit("\n".join(f"{key}: {escape(json.dumps(value, ensure_ascii=False))}"
                            for key, value in result.items()), sys.stdout)
    except (OSError, ValueError) as exc:
        _quiet_stdout()
        failure = _OutputFailed(
            f"standard output failed ({exc.__class__.__name__}) after the command completed"
            + ("; it was published and must not be repeated blindly: repeat the same request "
               "ID to read its receipt" if publication else ""))
        if json_output:
            _report(sys.stderr, _envelope(command, result=result, error=failure,
                                          publication=publication))
        else:
            note = "" if publication is None else (
                f" (request {publication['request_id']}: {publication['state']})")
            _report(sys.stderr, f"ledgislate: {failure.code}: {escape(failure.message)}{note}")
        return EXIT_OUTPUT
    if not json_output:
        warning = weight_warning(result)
        if warning is not None:  # Best effort: published work is never repeated for it.
            _report(sys.stderr, warning)
        located = result.get("temporary_root") if isinstance(result, dict) else None
        if isinstance(located, dict) and located.get("warning"):  # 32.08: advisory only.
            _report(sys.stderr, "ledgislate: warning: temporary_root: "
                    + escape(located["warning"]))
    _automatic_maintenance(command, observed, json_output, budget)
    return status


# Maintenance-family and inspection commands never start automatic maintenance.
_NO_AUTOMATIC = frozenset({"maintenance", "retention", "recover", "rebuild", "restore", "accept-loss",
                           "backup", "export", "import", "verify", "diagnose", "hooks", "init",
                           "completion", "rebind", "migrate-cases"})


def _writes(command: str | None, observed) -> bool:
    """Whether a command published (or staged evidence) into a store it admitted."""
    top = (command or "").split(".")[0]
    published = any(p.get("state") == "published" for p in observed.published)
    return (top not in _NO_AUTOMATIC and bool(observed.roots) and (published or top == "stage")
            and hasattr(observed._ledger, "maintenance_runs"))


def _over_budget(command: str | None, observed) -> dict | None:
    """The budget check after a write, when it left the store over budget (29.03).

    Metadata only: no payload is read or compressed. It never changes the
    command's outcome; a check that cannot run reports nothing.
    """
    if not _writes(command, observed):
        return None
    try:
        from .maintenance import budget_check
        budget = budget_check(observed._ledger, observed.roots[-1])
    except Exception:  # Reporting must not fail a finished command.
        return None
    if budget is None or budget["status"] != "over":
        return None
    return {**budget, "inspect": "ledgislate maintenance plan"}


def _budget_line(budget: dict) -> str:
    return (f"stored evidence is {budget['stored_bytes']} bytes, {budget['over_bytes']} over "
            f"the {budget['max_bytes']}-byte retention budget")


def _held_line(report: dict) -> str:
    from .maintenance import holding
    groups = holding(report)
    held = "; ".join(f"{escape(g['reason'])} ({g['objects']} object(s), {g['bytes']} bytes)"
                     for g in groups)
    return (f"a {report.get('shortfall_bytes', 0)}-byte shortfall remains"
            + (f", kept by {held}" if held else ""))


def _automatic_maintenance(command: str | None, observed, json_output: bool,
                           over: dict | None = None) -> None:
    """Opt-in budget maintenance after a write (25.02), once its output is written.

    It runs only when the command published (or staged evidence), never for
    reads or previews, and it cannot change the command's outcome: a failure
    is recorded under `maintenance-runs/` and, in human mode, reported on
    stderr; `--json` keeps successful stderr empty and leaves it to `status`.
    In human mode a store left over budget is reported (29.03): after the
    automatic run's outcome, including a shortfall it could not reclaim, or on
    its own when automatic maintenance is off.
    """
    if not _writes(command, observed):
        return
    record = None
    if over is not None and not over["automatic"]:
        pass  # Not configured: only the report below.
    else:
        try:
            from .maintenance import run_automatic
            record = run_automatic(observed._ledger, observed.roots[-1], command)
        except Exception as exc:  # Never let maintenance fail the finished command.
            record = {"state": "failed", "error": f"{type(exc).__name__}: {exc}"}
    if json_output:
        return
    try:
        budget = (record or {}).get("budget") or {}
        if record is not None and record["state"] == "failed":
            _report(sys.stderr, "ledgislate: warning: automatic maintenance failed: "
                    + escape(str(record.get("error"))) + "; it is recorded and resumable")
        elif record is not None and (record.get("deleted") or record.get("packed")):
            _report(sys.stderr, "ledgislate: automatic maintenance culled "
                    f"{len(record.get('deleted', []))} capture(s) and packed "
                    f"{len(record.get('packed', []))} object(s); budget "
                    f"{budget.get('status', 'unknown')}"
                    + (f"; {_held_line(budget)}" if budget.get("status") == "shortfall"
                       else ""))
            return
        elif record is not None and budget.get("status") == "shortfall":
            _report(sys.stderr, "ledgislate: warning: automatic maintenance could reclaim "
                    f"nothing: {_held_line(budget)}; see 'ledgislate retention holds'")
            return
        if over is not None and (record is None or record["state"] == "failed"
                                 or budget.get("status") != "met"):
            _report(sys.stderr, f"ledgislate: warning: {_budget_line(over)}; see "
                    "'ledgislate maintenance plan'")
    except (OSError, ValueError):
        pass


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
            text = (_HELP + (_LEDGER_HELP if ledger is not None else "")).rstrip("\n")
        else:
            result: dict = {"version": info.version}
            if command == "capabilities":
                result["capabilities"] = list(capabilities)
            if json_output:
                text = _envelope(command, result=result)
            elif command == "version":
                text = f"ledgislate {info.version}"
            else:
                text = f"ledgislate {info.version}\nCapabilities: {', '.join(capabilities)}"
    except LedgislateError as exc:
        if json_output:
            _report(sys.stderr, _envelope(command, error=exc))
        else:
            _report(sys.stderr, f"ledgislate: {exc.code}: {escape(exc.message)}")
        return EXIT_USAGE if isinstance(exc, (InvalidRequest, UnsupportedCapability)) \
            else EXIT_FAILURE
    try:
        _emit(text, sys.stdout)
    except (OSError, ValueError):
        _quiet_stdout()
        failure = _OutputFailed("standard output failed")
        _report(sys.stderr, _envelope(command, error=failure) if json_output
                else f"ledgislate: {failure.code}: {failure.message}")
        return EXIT_OUTPUT
    return EXIT_OK


def _ledger_commands() -> tuple[str, ...]:
    from .commands import COMMANDS
    return COMMANDS


__all__ = ["EXIT_FAILURE", "EXIT_NEGATIVE", "EXIT_OK", "EXIT_OUTPUT", "EXIT_USAGE",
           "command_id", "escape", "main"]
