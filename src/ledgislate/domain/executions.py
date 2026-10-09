"""Explicit invocations and their original ticket/source bindings.

These are execution observations, not qualifying results. Starting or finishing
an invocation never changes the qualification, its selections or its epochs.
Process I/O and publication belong to the explicit runner and storage boundary.
"""

from dataclasses import dataclass, replace

from .candidates import CapturedCandidate, Inventory
from .errors import Conflict, InvalidRequest, UnsupportedCapability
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
    Shell syntax has no meaning unless argv explicitly names a shell executable.
    """

    argv: tuple[str, ...]
    cwd: str = "."
    environment: Facts = ()
    base_environment: Facts = ()

    def __post_init__(self) -> None:
        if not isinstance(self.argv, tuple) or not self.argv:
            raise InvalidRequest("argv must be a nonempty immutable tuple of strings")
        for index, argument in enumerate(self.argv):
            _text(argument, f"argv[{index}]", empty=index != 0)
        _text(self.cwd, "cwd")
        if self.cwd != "." and (self.cwd.startswith("/") or any(
                part in ("", ".", "..") for part in self.cwd.split("/"))):
            raise InvalidRequest("cwd must be '.' or a clean relative path within the execution root")
        object.__setattr__(self, "environment", _environment(self.environment, "environment overlay"))
        object.__setattr__(self, "base_environment",
                           _environment(self.base_environment, "base environment"))

    @property
    def effective_environment(self) -> Facts:
        return tuple(sorted({**dict(self.base_environment), **dict(self.environment)}.items()))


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
        if self.state not in ("running", "finished", "launch_failed", "interrupted"):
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
            elif self.returncode is not None or not isinstance(self.error, str) or not self.error:
                raise InvalidRequest("unsuccessful observation needs an error, not an invented exit code")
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
        if self.output_capture != "not_captured" or self.process_completeness != "parent_only":
            raise InvalidRequest("this runner does not certify captured output or descendant completion")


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
               after=None, drift=(), receipt=None) != existing:
        raise Conflict("terminal execution does not match its original published start")
    return _with(book, replace(case, executions=tuple(
        run if row.ticket.id == run.ticket.id else row for row in case.executions)))
