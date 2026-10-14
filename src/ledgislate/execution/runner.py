"""Run one explicitly supplied argv against the original ticket's inputs.

Only this opt-in boundary spawns the process. Preparation, observation and the
process itself run outside the writer lock. The two case transactions retain a
claim and its terminal observation, never a qualifying result. Separate bounded
output captures and cooperative process-group cleanup retain incomplete outcomes;
report interpretation and qualification remain separate operations.
"""

from dataclasses import replace
import os
from pathlib import Path
import time

from ledgislate.domain.candidates import Inventory
from ledgislate.domain.codec import encode
from ledgislate.domain.errors import (Conflict, InvalidRequest, LedgislateError,
                                      UnsupportedCapability)
from ledgislate.domain.executions import (CapturePolicy, Command, ExecutionInputs, ExecutionRun,
                                          OutputCapture,
                                          bound_candidate, claim_execution, finish_execution)
from ledgislate.domain.identity import TypedID, canonical_json, digest_bytes
from ledgislate.domain.environments import EnvironmentDeclarations, sensitive
from ledgislate.domain.provenance import issue_execution_receipt
from ledgislate.ports.execution import ExecutionSource
from ledgislate.storage.cases import (load_cases, load_request_cases, lookup_request,
                                      transact)
from ledgislate.storage.files import StateRoot
from ledgislate.storage.execution import ExecutionOutput

from .process import capture_process, capture_signal_scope, validate_capture_support
from .environment import observe_environment

VERSION = "3"


def _location(value: object, label: str) -> str:
    if not isinstance(value, (str, Path)):
        raise InvalidRequest(f"{label} must be an absolute path")
    path = Path(value)
    if not path.is_absolute() or "\0" in str(path):
        raise InvalidRequest(f"{label} must be an absolute path without NUL")
    return str(path)


def _operation(ticket: TypedID, phase: str) -> TypedID:
    digest = digest_bytes(f"ledgislate.execution.v1/{ticket}/{phase}".encode())
    return TypedID("operation", digest.hex[:32])


def _cwd(inputs: ExecutionInputs, command: Command) -> Path:
    root = Path(inputs.root)
    if not root.is_absolute():
        raise InvalidRequest("the source adapter returned a relative execution root")
    try:
        root = root.resolve(strict=True)
        path = (root / command.cwd).resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise InvalidRequest(f"cwd is unavailable: {error}") from None
    if path != root and root not in path.parents:
        raise InvalidRequest("cwd escapes the execution root")
    if not path.is_dir():
        raise InvalidRequest("cwd must name a directory within the execution root")
    try:
        str(path).encode("utf-8")
    except UnicodeEncodeError:
        raise UnsupportedCapability("resolved cwd is not UTF-8 and cannot be recorded as a command path") from None
    return path


def _executable(command: Command, cwd: Path) -> str | None:
    """Resolve using only the declared PATH, relative to the child's cwd.

    An omitted PATH uses the operating system's documented default search path,
    not the parent's PATH. The exact resolution is retained separately from argv.
    A missing executable is still attempted, producing an actual launch error.
    """
    name = command.argv[0]
    if os.sep in name or (os.altsep and os.altsep in name):
        choices = (Path(name) if os.path.isabs(name) else cwd / name,)
    else:
        paths = dict(command.effective_environment).get("PATH", os.defpath).split(os.pathsep)
        choices = tuple((Path(path) if os.path.isabs(path) else cwd / path) / name
                        for path in paths)
    for path in choices:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path.absolute())
    return None


def _drift(before: Inventory, after: Inventory) -> tuple[str, ...]:
    old = {entry.path: entry for entry in before.entries}
    new = {entry.path: entry for entry in after.entries}
    paths = {path.decode("utf-8", "backslashreplace") for path in old.keys() | new.keys()
             if old.get(path) != new.get(path)}
    return tuple(sorted(paths | set(after.unknown)))


def _observe(source: ExecutionSource, candidate, inputs: ExecutionInputs) -> Inventory:
    try:
        observed = (source.inspect_private(inputs) if inputs.mode == "private"
                    else source.observe(candidate, inputs.root))
        if not isinstance(observed, Inventory):
            raise InvalidRequest("the source adapter did not return an Inventory")
        # File names stay exact bytes in entries. Human diagnostics may contain
        # surrogateescape characters from an undecodable newly created name;
        # escape those characters so an unknown input cannot destroy the receipt.
        unknown = tuple(sorted({reason.encode("utf-8", "backslashreplace").decode("utf-8")
                                for reason in observed.unknown}))
        return Inventory(observed.entries, observed.complete, unknown)
    except (LedgislateError, OSError, RuntimeError) as error:
        # A lost after observation remains explicitly unknown. It cannot erase
        # the process outcome or acquire the initial inventory's completeness.
        detail = f"after observation unavailable: {type(error).__name__}: {error}"
        return Inventory((), False, (detail.encode("utf-8", "backslashreplace").decode("utf-8"),))


def _recorded(root: StateRoot, operation: TypedID, request: bytes, case_id: TypedID,
              ticket_id: TypedID) -> ExecutionRun | None:
    if lookup_request(root, operation, request) is None:
        return None
    case = load_request_cases(root, operation, request).get(case_id)
    run = next((row for row in case.executions if row.ticket.id == ticket_id), None)
    if run is None:
        raise InvalidRequest("published execution receipt is missing its invocation")
    return run


def execute(root: StateRoot, case_id: TypedID, ticket_id: TypedID, command: Command, *,
            source: ExecutionSource, destination: object = None, workspace: object = None,
            require_immutable: bool = True, capture_policy: CapturePolicy | None = None,
            cancel=None, duration_clock=None,
            environment: EnvironmentDeclarations | None = None) -> ExecutionRun:
    """Explicitly invoke one already issued ticket, preserving its exact inputs.

    Specify exactly one of a new private ``destination`` or an explicit live
    ``workspace``. Workspace mode additionally needs ``require_immutable=False``;
    it is categorically unavailable for staged Git commit tickets. All environment
    variables are explicitly whitelisted by ``Command``; secrets are removed
    before launch. ``environment`` supplies only nonsecret declarations of tools,
    platform, runner flags, services and data. Runner observations are separate;
    missing material dimensions stay unknown. No catalogue command is consulted.
    ``capture_policy`` binds time, output and cleanup limits into the request.
    ``cancel`` is an optional threading.Event; handled cancellation returns its
    durable interrupted observation. On the main thread SIGINT and SIGTERM also
    request cancellation, with the caller's original signal handlers restored.
    ``duration_clock`` is an optional trusted nanosecond clock for measured
    elapsed duration. It is independent of timeout supervision and is not part
    of the command request or an asserted duration supplied by a report.

    Exact terminal retries return the original stored observation without touching
    source paths. A claim without a terminal record refuses retry: the external
    process may already have had effects. Issue a fresh ticket to request a new run.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("execution requires an admitted state root")
    if not isinstance(case_id, TypedID) or case_id.kind != "qualification":
        raise InvalidRequest("execution requires a qualification ID")
    if not isinstance(ticket_id, TypedID) or ticket_id.kind != "ticket":
        raise InvalidRequest("execution requires a ticket ID")
    if not isinstance(command, Command):
        raise InvalidRequest("execution requires an explicit Command argv")
    command.__post_init__()
    default_environment = environment is None
    environment = EnvironmentDeclarations() if default_environment else environment
    if not isinstance(environment, EnvironmentDeclarations):
        raise InvalidRequest("execution environment must be EnvironmentDeclarations, not supplied observations")
    environment.__post_init__()
    default_policy = capture_policy is None
    capture_policy = CapturePolicy() if default_policy else capture_policy
    if not isinstance(capture_policy, CapturePolicy):
        raise InvalidRequest("capture_policy must be a CapturePolicy")
    capture_policy.__post_init__()
    if type(require_immutable) is not bool:
        raise InvalidRequest("require_immutable must be a boolean")
    if duration_clock is not None and not callable(duration_clock):
        raise InvalidRequest("duration_clock must be a callable nanosecond clock or None")
    if (destination is None) == (workspace is None):
        raise InvalidRequest("choose exactly one private destination or explicit workspace")
    mode = "private" if destination is not None else "workspace"
    location = _location(destination if mode == "private" else workspace, mode)
    if mode == "workspace" and require_immutable:
        raise UnsupportedCapability("workspace observation cannot satisfy immutable input execution")
    request_body = {"schema": 1, "runner": VERSION, "qualification": str(case_id),
                    "ticket": str(ticket_id), "command": encode(command),
                    "mode": mode, "location": location,
                    "require_immutable": require_immutable,
                    "capture_policy": encode(capture_policy),
                    "environment": encode(environment)}
    request = canonical_json(request_body)
    claim, finish = _operation(ticket_id, "claim"), _operation(ticket_id, "finish")
    if default_environment and not command.redacted_environment:
        # Read exact old requests without acquiring new environmental facts.
        # An explicit new declaration never upgrades or reruns old evidence.
        versions = ("2", "1") if default_policy else ("2",)
        for version in versions:
            legacy_body = {key: value for key, value in request_body.items() if key != "environment"}
            legacy_body["command"] = {key: value for key, value in encode(command).items()
                                      if key != "redacted_environment"}
            legacy_body["runner"] = version
            if version == "1":
                del legacy_body["capture_policy"]
            legacy_request = canonical_json(legacy_body)
            for operation in (finish, claim):
                try:
                    legacy = _recorded(root, operation, legacy_request, case_id, ticket_id)
                except Conflict:
                    legacy = None  # The ticket may name another exact request.
                if legacy is None:
                    continue
                if legacy.environment_snapshot is not None or ((version == "1") !=
                                                               (legacy.capture_policy is None)):
                    raise Conflict("a historical request names contradictory execution facts")
                if operation == finish:
                    return legacy
                raise Conflict("this historical ticket has a published execution start without a "
                               "terminal receipt; its unresolved process will not be run again")
    previous = _recorded(root, finish, request, case_id, ticket_id)
    if previous is not None:
        return previous
    previous = _recorded(root, claim, request, case_id, ticket_id)
    if previous is not None:
        raise Conflict("this ticket has a published execution start without a terminal receipt; "
                       "its process outcome is unresolved, so it will not be run again")
    validate_capture_support()
    case = load_cases(root).get(case_id)
    if case.state != "open":
        raise Conflict("execution needs an open case")
    ticket, candidate = bound_candidate(case, ticket_id)
    if any(sensitive(name) for name, _ in ticket.environment):
        raise InvalidRequest("a new execution cannot copy secret-named ticket declarations")
    if mode == "workspace":
        if candidate.kind not in ("git.workspace", "fileset"):
            raise UnsupportedCapability("workspace execution cannot stand in for staged or other "
                                        "immutable candidate kinds")
        observed = source.observe(candidate, location)
        if not observed.complete:
            raise UnsupportedCapability("workspace initial inventory is incomplete")
        if observed != candidate.inventory:
            raise Conflict("workspace inputs differ from the ticket's captured candidate")
        inputs = ExecutionInputs(ticket.candidate, str(candidate.content_id), "workspace",
                                 location, "none", observed)
    else:
        if candidate.provenance.consistency != "immutable" or candidate.materialization == "none":
            raise UnsupportedCapability("private execution needs retained immutable candidate inputs")
        inputs = source.prepare(candidate, location)
    if (not isinstance(inputs, ExecutionInputs) or inputs.candidate != ticket.candidate
            or inputs.content_id != str(candidate.content_id) or inputs.mode != mode):
        raise InvalidRequest("the prepared inputs do not bind the ticket's candidate and mode")
    inputs.__post_init__()
    cwd = _cwd(inputs, command)
    executable = _executable(command, cwd)
    snapshot = observe_environment(command, environment, runner_version=VERSION,
                                   capture_policy=capture_policy, mode=mode,
                                   require_immutable=require_immutable, executable=executable,
                                   ticket_environment=ticket.environment)
    run = ExecutionRun(ticket, command, str(digest_bytes(request)), inputs,
                       time.time_ns() // 1_000_000, executable=executable,
                       capture_policy=capture_policy, output_capture="pending",
                       environment_snapshot=snapshot)
    # The signal scope extends through the terminal publication, so a repeated
    # cancellation cannot interrupt cleanup or discard the first observation.
    with capture_signal_scope(cancel) as cancellation:
        return _run_claimed(root, case_id, run, source, candidate, cwd, request,
                            claim, finish, cancellation, duration_clock)


def _absent_output(stream: str, error: str) -> OutputCapture:
    return OutputCapture(stream, None, None, 0, 0, False, False, False, False, error)


def _run_claimed(root, case_id, run, source, candidate, cwd, request, claim, finish,
                 cancellation, duration_clock):
    """Publish one intent and its observation; all external work is between them."""
    inputs, command, ticket = run.inputs, run.command, run.ticket
    ticket_id = ticket.id
    published, _ = transact(root, claim, request,
                           lambda current: claim_execution(current, case_id, run))
    if published.replayed:
        # Another caller won the claim while this caller prepared its inputs.
        raise Conflict("another caller already claimed this ticket; the command will not be repeated")

    before_spawn = _observe(source, candidate, inputs)
    changed = _drift(inputs.inventory, before_spawn)
    cwd_error = None
    try:
        if _cwd(inputs, command) != cwd:
            cwd_error = "cwd changed after execution was claimed"
    except (InvalidRequest, UnsupportedCapability) as failure:
        cwd_error = str(failure)
    if cwd_error is not None:
        state, code, error = "launch_failed", None, cwd_error
    elif not before_spawn.complete or changed:
        state, code, error = "launch_failed", None, "execution inputs changed before process launch"
    else:
        facts = (("request", run.request), ("ticket", str(ticket_id)),
                 ("candidate", ticket.candidate), ("epoch", str(ticket.epoch)))
        outputs = []
        try:
            for stream in ("stdout", "stderr"):
                identity = digest_bytes(f"ledgislate.execution.v2/{ticket_id}/{stream}".encode())
                capture = TypedID("capture", identity.hex[:32])
                outputs.append(ExecutionOutput(root, capture, stream,
                                               limit=run.capture_policy.max_output_bytes,
                                               facts=facts))
            observation = capture_process(command, cwd, run.executable, run.capture_policy,
                                          outputs[0], outputs[1], cancel=cancellation,
                                          duration_clock=duration_clock)
        finally:
            for output in outputs:
                output.close()
        state, code, error = observation.state, observation.returncode, observation.error

    # Source-binding refusals have no process or fabricated stream object. A
    # launch/storage failure from the supervisor carries its own exact captures.
    if cwd_error is not None or not before_spawn.complete or changed:
        process_facts = {"stdout": _absent_output("stdout", error),
                         "stderr": _absent_output("stderr", error)}
    else:
        process_facts = {name: getattr(observation, name) for name in (
            "stdout", "stderr", "pid", "pgid", "process_started_at", "process_ended_at",
            "signal", "cancel_signal", "termination_reason", "cleanup", "duration_ms")}
    output_capture = ("complete" if process_facts["stdout"].complete
                      and process_facts["stderr"].complete else "incomplete")

    after = _observe(source, candidate, inputs)
    drift = _drift(inputs.inventory, after)
    ended_at = time.time_ns() // 1_000_000
    receipt = None
    if process_facts.get("pid") is not None:
        facts = (("request", run.request), ("runner", VERSION),
                 ("argv", canonical_json(list(command.argv)).decode()),
                 ("cwd", str(cwd)), ("executable", run.executable or command.argv[0]),
                 ("source_mode", inputs.mode), ("consistency", inputs.consistency),
                 ("materialization", inputs.profile), ("candidate_content", inputs.content_id),
                 ("initial_inventory", str(inputs.inventory.content_id)),
                 ("after_inventory", str(after.content_id)),
                 ("environment", canonical_json(command.effective_environment).decode()),
                 ("ticket_environment", canonical_json(ticket.environment).decode()),
                 ("environment_manifest", canonical_json(encode(run.environment_snapshot)).decode()),
                 ("environment_binding", canonical_json(encode(run.environment_binding)).decode()),
                 ("path_search", dict(command.effective_environment).get("PATH", os.defpath)
                  or "(empty PATH)"),
                 ("started_at", str(run.started_at)), ("ended_at", str(ended_at)),
                 ("duration_ms", str(process_facts["duration_ms"])
                  if process_facts["duration_ms"] is not None else "unknown"),
                 ("duration_method", "monotonic_ns_v1"),
                 ("state", state), ("error", error or "none"),
                 ("returncode", str(code)), ("drift", canonical_json(drift).decode()),
                 ("output_capture", output_capture), ("process_completeness", "parent_only"),
                 ("capture_policy", canonical_json(encode(run.capture_policy)).decode()),
                 ("process", canonical_json({name: encode(value)
                                             for name, value in process_facts.items()}).decode()))
        receipt = issue_execution_receipt(str(ticket_id), ticket.candidate, ticket.epoch, facts)
    completed = replace(run, state=state, ended_at=ended_at, returncode=code,
                        error=error, after=after, drift=drift, receipt=receipt,
                        output_capture=output_capture, **process_facts)
    _, result = transact(root, finish, request,
                         lambda current: finish_execution(current, case_id, completed))
    return next(row for row in result.get(case_id).executions if row.ticket.id == ticket_id)
