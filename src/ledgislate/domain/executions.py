"""Explicit invocations and their original ticket/source bindings.

These are execution observations, not qualifying results. Starting or finishing
an invocation never changes the qualification, its selections or its epochs.
Process I/O and publication belong to the explicit runner and storage boundary.
"""

from dataclasses import dataclass, replace

from .candidates import CapturedCandidate, Inventory
from .errors import Conflict, InvalidRequest, UnsupportedCapability
from .environments import EnvironmentSnapshot, compare_environment, names, sensitive
from .identity import TypedID, parse_digest, parse_id
from .provenance import ExecutionReceipt
from .tickets import Ticket

Facts = tuple[tuple[str, str], ...]


def _text(value: object, label: str, *, empty: bool = False) -> None:
    if not isinstance(value, str) or (not empty and not value) or "\0" in value:
        raise InvalidRequest(f"{label} must be {'possibly empty ' if empty else ''}text without NUL")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidRequest(f"{label} must be valid Unicode") from None


def _environment(value: object, label: str) -> Facts:
    if not isinstance(value, tuple):
        raise InvalidRequest(f"{label} must be an immutable tuple of name/value pairs")
    for pair in value:
        if not isinstance(pair, tuple) or len(pair) != 2:
            raise InvalidRequest(f"{label} must contain name/value pairs")
        _text(pair[0], f"{label} name")
        _text(pair[1], f"{label} value", empty=True)
        if "=" in pair[0]:
            raise InvalidRequest("an environment name cannot contain '='")
    if len({pair[0] for pair in value}) != len(value):
        raise InvalidRequest(f"{label} contains a duplicate environment name")
    return tuple(sorted(value))


@dataclass(frozen=True, slots=True)
class Command:
    """Exact argv, a contained relative cwd, and explicitly declared environment.

    Nothing is read from the ambient process environment. ``environment`` is an
    overlay on the caller's explicit ``base_environment``. The caller must only
    supply nonsecret values: these declarations are retained in the receipt.
    Secret-like names and explicitly redacted names are removed from both layers
    before execution or persistence. Only their names, never value hashes, remain.
    Shell syntax has no meaning unless argv explicitly names a shell executable.
    """

    argv: tuple[str, ...]
    cwd: str = "."
    environment: Facts = ()
    base_environment: Facts = ()
    redacted_environment: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.argv, tuple) or not self.argv:
            raise InvalidRequest("argv must be a nonempty immutable tuple of strings")
        for index, argument in enumerate(self.argv):
            _text(argument, f"argv[{index}]", empty=index != 0)
        _text(self.cwd, "cwd")
        if self.cwd != "." and (self.cwd.startswith("/") or any(
                part in ("", ".", "..") for part in self.cwd.split("/"))):
            raise InvalidRequest("cwd must be '.' or a clean relative path within the execution root")
        overlay = _environment(self.environment, "environment overlay")
        base = _environment(self.base_environment, "base environment")
        dropped = set(names(self.redacted_environment, "redacted environment names"))
        if any("=" in name for name in dropped):
            raise InvalidRequest("an environment name cannot contain '='")
        dropped.update(name for name, _ in base + overlay if sensitive(name))
        object.__setattr__(self, "environment", tuple(p for p in overlay if p[0] not in dropped))
        object.__setattr__(self, "base_environment", tuple(p for p in base if p[0] not in dropped))
        object.__setattr__(self, "redacted_environment", tuple(sorted(dropped)))

    @property
    def effective_environment(self) -> Facts:
        return tuple(sorted({**dict(self.base_environment), **dict(self.environment)}.items()))


@dataclass(frozen=True, slots=True)
class CapturePolicy:
    """Bounded supervision settings, included in the invocation identity.

    The byte quota applies independently to stdout and stderr. Reaching the
    quota exactly is allowed; a further byte is an explicitly truncated run.
    Timeouts use a monotonic clock in the runner, not these wall-clock receipts.
    """

    timeout_ms: int = 300_000
    max_output_bytes: int = 16_777_216
    terminate_grace_ms: int = 250
    drain_timeout_ms: int = 250

    def __post_init__(self) -> None:
        for name in ("timeout_ms", "terminate_grace_ms", "drain_timeout_ms"):
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= 2_147_483_647:
                raise InvalidRequest(f"{name} must be a positive integer of at most 2147483647 milliseconds")
        if type(self.max_output_bytes) is not int or not 0 <= self.max_output_bytes <= 1 << 40:
            raise InvalidRequest("max_output_bytes must be a nonnegative integer of at most 1099511627776")


@dataclass(frozen=True, slots=True)
class OutputCapture:
    """One stream's owned bytes and the limits of their observation.

    ``observed_bytes`` counts bytes read from the pipe, not an estimate of all
    bytes the command intended to emit. ``size`` is the durably retained prefix.
    EOF alone is not completeness when cancellation or a capture error occurred.
    Identical stream bytes may share a blob, while their capture IDs stay distinct.
    """

    stream: str
    capture_id: str | None
    object_id: str | None
    size: int
    observed_bytes: int
    eof: bool
    complete: bool
    truncated: bool
    interrupted: bool
    error: str | None

    def __post_init__(self) -> None:
        if self.stream not in ("stdout", "stderr"):
            raise InvalidRequest("an execution output stream is stdout or stderr")
        if (self.capture_id is None) != (self.object_id is None):
            raise InvalidRequest("retained output needs both a capture and an object identity")
        if self.capture_id is not None:
            parse_id(self.capture_id, "capture")
            parse_digest(self.object_id)
        for name in ("size", "observed_bytes"):
            if type(getattr(self, name)) is not int or getattr(self, name) < 0:
                raise InvalidRequest(f"output {name} must be a nonnegative integer")
        if self.size > self.observed_bytes or (self.capture_id is None and self.size):
            raise InvalidRequest("retained output cannot exceed observed or available bytes")
        for name in ("eof", "complete", "truncated", "interrupted"):
            if type(getattr(self, name)) is not bool:
                raise InvalidRequest(f"output {name} must be a boolean")
        if self.error is not None:
            _text(self.error, "output error")
        if self.complete and (self.capture_id is None or not self.eof or self.truncated
                              or self.interrupted or self.error is not None
                              or self.size != self.observed_bytes):
            raise InvalidRequest("complete output requires retained exact bytes, EOF and no loss or interruption")
        if not self.complete and not (self.truncated or self.interrupted or self.error or not self.eof):
            raise InvalidRequest("incomplete output needs an observed limitation")


@dataclass(frozen=True, slots=True)
class ExecutionInputs:
    """Effective initial bytes, distinct from the original candidate inventory.

    Git candidate entries use Git blob identities; a raw materialization records
    SHA-256 of the actual file/symlink bytes. Both inventories are retained.
    """

    candidate: str
    content_id: str
    mode: str
    root: str
    profile: str
    inventory: Inventory

    def __post_init__(self) -> None:
        parse_id(self.candidate, "candidate")
        parse_digest(self.content_id)
        _text(self.root, "execution root")
        _text(self.profile, "materialization profile")
        if self.mode not in ("private", "workspace"):
            raise InvalidRequest("execution mode is private or workspace")
        if not isinstance(self.inventory, Inventory):
            raise InvalidRequest("execution inputs need an effective inventory")
        self.inventory.__post_init__()
        if not self.inventory.complete:
            raise UnsupportedCapability("execution requires a complete initial inventory")
        if self.mode == "private" and self.profile != "raw":
            raise UnsupportedCapability("private execution supports only raw materialization")
        if self.mode == "workspace" and self.profile != "none":
            raise InvalidRequest("workspace observation has no materialization profile")

    @property
    def consistency(self) -> str:
        return "immutable" if self.mode == "private" else "observation"


@dataclass(frozen=True, slots=True)
class ExecutionRun:
    """One claimed invocation, then its observed terminal state.

    The start is published before spawning. A start without a terminal record
    is unresolved and cannot be retried as another process. A terminal record
    does not assert test coverage or complete descendants/output capture.
    """

    ticket: Ticket
    command: Command
    request: str
    inputs: ExecutionInputs
    started_at: int
    state: str = "running"
    ended_at: int | None = None
    returncode: int | None = None
    error: str | None = None
    after: Inventory | None = None
    drift: tuple[str, ...] = ()
    receipt: ExecutionReceipt | None = None
    executable: str | None = None
    output_capture: str = "not_captured"
    process_completeness: str = "parent_only"
    capture_policy: CapturePolicy | None = None
    stdout: OutputCapture | None = None
    stderr: OutputCapture | None = None
    pid: int | None = None
    pgid: int | None = None
    process_started_at: int | None = None
    process_ended_at: int | None = None
    signal: int | None = None
    cancel_signal: int | None = None
    termination_reason: str | None = None
    cleanup: str = "not_started"
    duration_ms: int | None = None
    environment_snapshot: EnvironmentSnapshot | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.ticket, Ticket) or not isinstance(self.command, Command):
            raise InvalidRequest("a run binds a ticket and an explicit Command")
        self.ticket.__post_init__()
        self.command.__post_init__()
        parse_digest(self.request)
        if not isinstance(self.inputs, ExecutionInputs):
            raise InvalidRequest("a run binds its execution inputs")
        self.inputs.__post_init__()
        if self.inputs.candidate != self.ticket.candidate:
            raise InvalidRequest("execution inputs belong to another ticket candidate")
        if type(self.started_at) is not int or self.started_at < 0:
            raise InvalidRequest("run start is a nonnegative millisecond timestamp")
        if self.state not in ("running", "finished", "launch_failed", "interrupted", "incomplete"):
            raise InvalidRequest("unknown execution state")
        if self.state == "running":
            if any(value is not None for value in (self.ended_at, self.returncode, self.error,
                                                   self.after, self.receipt)) or self.drift:
                raise InvalidRequest("a running invocation has no terminal observations")
        else:
            if type(self.ended_at) is not int or self.ended_at < 0:
                raise InvalidRequest("terminal execution needs an end timestamp")
            if self.state == "finished":
                if type(self.returncode) is not int or self.error is not None:
                    raise InvalidRequest("finished execution records the actual parent return code")
                if not isinstance(self.receipt, ExecutionReceipt):
                    raise InvalidRequest("finished execution needs a runner-issued receipt")
            else:
                if not isinstance(self.error, str) or not self.error:
                    raise InvalidRequest("unsuccessful observation needs an error")
                if self.returncode is not None and type(self.returncode) is not int:
                    raise InvalidRequest("an observed parent return code must be an integer")
                if self.state == "launch_failed" and self.returncode is not None:
                    raise InvalidRequest("a failed launch has no parent exit code")
            if self.error is not None:
                _text(self.error, "execution error")
        if self.receipt is not None:
            self.receipt.__post_init__()
            if (self.receipt.run_id, self.receipt.candidate_id, self.receipt.epoch) != (
                    str(self.ticket.id), self.ticket.candidate, self.ticket.epoch):
                raise InvalidRequest("execution receipt contradicts its original ticket")
            if dict(self.receipt.facts).get("request") != self.request:
                raise InvalidRequest("execution receipt belongs to another command request")
        if self.after is not None:
            if not isinstance(self.after, Inventory):
                raise InvalidRequest("the after observation must be an Inventory")
            self.after.__post_init__()
        if (not isinstance(self.drift, tuple) or any(not isinstance(p, str) or not p
                for p in self.drift) or tuple(sorted(set(self.drift))) != self.drift):
            raise InvalidRequest("drift is a sorted immutable tuple of changed paths or unknown reasons")
        if self.executable is not None:
            _text(self.executable, "resolved executable")
        if self.process_completeness != "parent_only":
            raise InvalidRequest("a process exit does not certify completion of every descendant")
        timing = dict(self.receipt.facts) if self.receipt is not None else {}
        if self.environment_snapshot is not None:
            if not isinstance(self.environment_snapshot, EnvironmentSnapshot):
                raise InvalidRequest("execution environment needs an EnvironmentSnapshot")
            self.environment_snapshot.__post_init__()
            if self.capture_policy is None:
                raise InvalidRequest("historical uncaptured runs have no observed environment")
            if self.receipt is not None:
                from .codec import encode
                from .identity import canonical_json
                if (timing.get("environment_manifest") != canonical_json(encode(self.environment_snapshot)).decode()
                        or timing.get("environment_binding") != canonical_json(encode(self.environment_binding)).decode()):
                    raise InvalidRequest("execution environment must agree with its runner-issued receipt")
        elif "environment_manifest" in timing or "environment_binding" in timing:
            raise InvalidRequest("an environment receipt needs its retained snapshot")
        if self.duration_ms is not None:
            if type(self.duration_ms) is not int or self.duration_ms < 0:
                raise InvalidRequest("execution duration is a nonnegative integer in milliseconds")
            if self.capture_policy is None or self.pid is None or self.process_ended_at is None:
                raise InvalidRequest("a measured duration needs a captured process and observed exit")
            if timing.get("duration_ms") != str(self.duration_ms):
                raise InvalidRequest("measured duration must agree with its runner-issued receipt")
            if timing.get("duration_method") != "monotonic_ns_v1":
                raise InvalidRequest("measured duration needs its monotonic clock method")
        elif (("duration_ms" in timing or "duration_method" in timing)
              and timing.get("duration_ms") != "unknown"):
            raise InvalidRequest("unknown duration requires absent historical timing or an explicit "
                                 "unknown runner-issued receipt duration")
        if self.capture_policy is None:
            # Historical task-10.01 records remain honest and readable. They
            # cannot acquire new capture or supervision facts on decode.
            if self.output_capture != "not_captured" or any(value is not None for value in (
                    self.stdout, self.stderr, self.pid, self.pgid, self.process_started_at,
                    self.process_ended_at, self.signal, self.cancel_signal, self.termination_reason)) \
                    or self.cleanup != "not_started":
                raise InvalidRequest("legacy executions have no captured process or output facts")
            return
        if not isinstance(self.capture_policy, CapturePolicy):
            raise InvalidRequest("execution supervision needs a CapturePolicy")
        self.capture_policy.__post_init__()
        if self.cleanup not in ("not_started", "not_needed", "term_sent", "kill_sent", "failed"):
            raise InvalidRequest("unknown process-group cleanup observation")
        for name in ("pid", "pgid", "signal", "cancel_signal"):
            value = getattr(self, name)
            if value is not None and (type(value) is not int or value <= 0):
                raise InvalidRequest(f"execution {name} must be a positive integer when observed")
        for name in ("process_started_at", "process_ended_at"):
            value = getattr(self, name)
            if value is not None and (type(value) is not int or value < 0):
                raise InvalidRequest(f"execution {name} must be a nonnegative millisecond timestamp")
        if self.termination_reason is not None:
            _text(self.termination_reason, "execution termination reason")
        if (self.pid is None) != (self.pgid is None) or (self.pid is None) != (self.process_started_at is None):
            raise InvalidRequest("process start records its PID, owned group and observed start together")
        if self.pid is not None and self.pid != self.pgid:
            raise InvalidRequest("the runner owns a fresh session with its leader as process-group ID")
        if (self.returncode is None) != (self.process_ended_at is None):
            raise InvalidRequest("an observed parent exit records both return code and observation time")
        if self.returncode is not None and self.pid is None:
            raise InvalidRequest("an observed parent exit needs a launched process")
        expected_signal = -self.returncode if self.returncode is not None and self.returncode < 0 else None
        if self.signal != expected_signal:
            raise InvalidRequest("the signal must agree with the actual parent return code")
        if self.state == "running":
            if self.output_capture != "pending" or any(value is not None for value in (
                    self.stdout, self.stderr, self.pid, self.pgid, self.process_started_at,
                    self.process_ended_at, self.signal, self.cancel_signal, self.termination_reason)) \
                    or self.cleanup != "not_started":
                raise InvalidRequest("a claimed run has no process or output observations yet")
        else:
            if self.output_capture not in ("complete", "incomplete"):
                raise InvalidRequest("a captured terminal run states output completeness explicitly")
            for name in ("stdout", "stderr"):
                output = getattr(self, name)
                if not isinstance(output, OutputCapture) or output.stream != name:
                    raise InvalidRequest(f"terminal execution needs its separate {name} capture observation")
                output.__post_init__()
                if output.size > self.capture_policy.max_output_bytes:
                    raise InvalidRequest("retained output exceeds its declared per-stream quota")
            if self.stdout.capture_id is not None and self.stdout.capture_id == self.stderr.capture_id:
                raise InvalidRequest("stdout and stderr have separate capture identities")
            complete = self.stdout.complete and self.stderr.complete
            if (self.output_capture == "complete") != complete:
                raise InvalidRequest("execution output completeness must match both streams")
            if self.state == "finished" and (not complete or self.termination_reason is not None
                                              or self.signal is not None or self.cancel_signal is not None
                                              or self.cleanup != "not_needed"):
                raise InvalidRequest("an incomplete or interrupted observation cannot be a finished execution")
            if self.state == "launch_failed" and self.pid is not None:
                raise InvalidRequest("a failed launch has no observed process")
            if self.state in ("interrupted", "incomplete") and self.termination_reason is None:
                raise InvalidRequest("an interrupted or incomplete execution needs its controlling reason")
            if self.pid is not None and not isinstance(self.receipt, ExecutionReceipt):
                raise InvalidRequest("a launched process needs its observed execution receipt")


    @property
    def environment_binding(self):
        """Original declared obligations versus this run; never gate clearance."""
        return compare_environment(self.ticket.projection, self.ticket.environment_dimensions,
                                   self.environment_snapshot)

    @property
    def source_binding(self) -> str:
        """Before/after equality is only an observation, including in a workspace."""
        if self.after is None or not self.after.complete:
            return "unknown"
        return "changed" if self.drift else "matched"


def bound_candidate(case, ticket_id: TypedID) -> tuple[Ticket, CapturedCandidate]:
    """Find the ticket's historical candidate; never substitute current inputs."""
    if not isinstance(ticket_id, TypedID) or ticket_id.kind != "ticket":
        raise InvalidRequest("execution needs a ticket ID")
    ticket = next((t for t in case.tickets if t.id == ticket_id), None)
    if ticket is None:
        raise InvalidRequest(f"unknown ticket: {ticket_id}")
    if ticket.qualification != str(case.id):
        raise Conflict("ticket belongs to another qualification")
    candidate = next((c for c in case.candidates if str(c.id) == ticket.candidate), None)
    if candidate is None:
        raise InvalidRequest("the ticket has no retained captured candidate")
    if not candidate.inventory.complete:
        raise UnsupportedCapability("an incomplete candidate cannot be executed faithfully")
    return ticket, candidate


def claim_execution(book, case_id: TypedID, run: ExecutionRun):
    """Durably reserve one process per ticket through the shared transaction."""
    from .cases import _with
    case = book.get(case_id)
    if case.state != "open":
        raise Conflict("execution needs an open case")
    ticket, candidate = bound_candidate(case, run.ticket.id)
    if ticket != run.ticket or str(candidate.content_id) != run.inputs.content_id:
        raise Conflict("execution no longer matches the original ticket and candidate")
    if run.state != "running":
        raise InvalidRequest("claiming an execution needs its running record")
    if any(row.ticket == ticket.id for row in case.reports):
        raise Conflict("this ticket already has an imported report; issue a new ticket for execution")
    if any(row.ticket.id == run.ticket.id for row in case.executions):
        raise Conflict("this ticket already has an execution; use its receipt or issue a new ticket")
    return _with(book, replace(case, executions=case.executions + (run,)))


def finish_execution(book, case_id: TypedID, run: ExecutionRun):
    """Append the outcome to its claim even if reset/refresh occurred meanwhile."""
    from .cases import _with
    case = book.get(case_id)
    existing = next((row for row in case.executions if row.ticket.id == run.ticket.id), None)
    if existing is None:
        raise InvalidRequest("execution has no published start")
    if run.state == "running":
        raise InvalidRequest("finishing an execution needs terminal observations")
    if replace(run, state="running", ended_at=None, returncode=None, error=None,
               after=None, drift=(), receipt=None,
               output_capture="pending" if run.capture_policy is not None else "not_captured",
               stdout=None, stderr=None, pid=None, pgid=None, process_started_at=None,
               process_ended_at=None, signal=None, cancel_signal=None,
               termination_reason=None, cleanup="not_started", duration_ms=None) != existing:
        raise Conflict("terminal execution does not match its original published start")
    return _with(book, replace(case, executions=tuple(
        run if row.ticket.id == run.ticket.id else row for row in case.executions)))
