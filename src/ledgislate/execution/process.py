"""Bounded process and output observations for the explicit execution boundary.

The supported cleanup profile is Linux with POSIX sessions, nonblocking pipes,
``waitid(WNOWAIT)`` and readable ``/proc`` process-group metadata. The direct
child remains waitable until group supervision ends: its PID cannot be reused
while this module signals its group. Another component must not reap this child.
Unsupported profiles are rejected before a caller publishes an execution claim.

Cleanup covers the newly created process group, not arbitrary descendants.
Descendants can escape by creating another session/group, and privileged or
kernel-blocked processes may resist cleanup. Their inherited output pipes are
closed after a bounded drain, and incomplete observation is retained. No result
here certifies that every descendant finished or constitutes a passed gate.

There are no reader threads, unbounded output buffers, blocking pipe reads,
``communicate`` calls, or ledger locks. Deadlines govern normal process and pipe
supervision; they cannot bound an uninterruptible operating-system operation.
"""

from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import threading
import time
from typing import BinaryIO, Callable, Iterator

from ledgislate.domain.errors import InvalidRequest, UnsupportedCapability
from ledgislate.domain.executions import CapturePolicy, Command, OutputCapture
from ledgislate.storage.execution import ExecutionOutput


_CHUNK = 1 << 16
_POLL_SECONDS = 0.02
_INTERRUPTIONS = frozenset({"timeout", "cancelled", "signal"})


def _diagnostic(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}".encode(
        "utf-8", "backslashreplace").decode("utf-8").replace("\0", "\\0")


def _milliseconds() -> int:
    return time.time_ns() // 1_000_000


def _read(descriptor: int, size: int) -> bytes:
    """One bounded nonblocking pipe read; a seam for actual read-failure tests."""
    return os.read(descriptor, size)


def _stat_identity(data: bytes) -> tuple[str, int]:
    # The parenthesized command name can contain spaces, newlines and ')'. All
    # fields after its final ')' are kernel-produced ASCII numbers/state codes.
    _, separator, tail = data.rpartition(b")")
    fields = tail.split()
    if not separator or len(fields) < 4:
        raise OSError("unreadable Linux process-group stat record")
    try:
        return fields[0].decode("ascii"), int(fields[2])
    except (UnicodeError, ValueError):
        raise OSError("invalid Linux process-group stat record") from None


def _proc_pids() -> Iterator[int]:
    with os.scandir("/proc") as entries:
        for entry in entries:
            if entry.name.isdecimal():
                yield int(entry.name)


def _read_identity(pid: int | str) -> tuple[str, int]:
    with open(f"/proc/{pid}/stat", "rb") as stream:
        return _stat_identity(stream.read(131_072))


def _read_status(pid: int | str) -> dict[str, tuple[int, ...]]:
    with open(f"/proc/{pid}/status", "rb") as stream:
        data = stream.read(131_072)
    fields = {}
    try:
        for line in data.splitlines():
            key, separator, value = line.partition(b":")
            if separator and key in (b"NSpid", b"NSpgid", b"PPid"):
                fields[key.decode("ascii")] = tuple(int(part) for part in value.split())
    except ValueError:
        raise OSError("invalid Linux process namespace status record") from None
    return fields


def _namespace_key(pid: int | str) -> tuple[int, int]:
    namespace = os.stat(f"/proc/{pid}/ns/pid")
    return namespace.st_dev, namespace.st_ino


@dataclass(frozen=True, slots=True)
class _ProcNamespace:
    identity: tuple[int, int]
    depth: int
    proc_pid: int
    proc_group: int


def _namespace_profile() -> _ProcNamespace:
    """Verify the relation between caller-local and procfs-visible PID values.

    A container can legitimately expose a /proc mounted in an ancestor PID
    namespace. In that case stat/PPid use ancestor-visible IDs while waitid,
    Popen and killpg use caller-local IDs. Neither coordinate system may be
    substituted for the other when inspecting or signalling a child.
    """
    status = _read_status("self")
    pids, groups = status.get("NSpid", ()), status.get("NSpgid", ())
    _, proc_group = _read_identity("self")
    if (not pids or len(pids) != len(groups) or pids[-1] != os.getpid()
            or groups[-1] != os.getpgrp() or groups[0] != proc_group):
        raise OSError("/proc namespace identity does not map to this process")
    return _ProcNamespace(_namespace_key("self"), len(pids), pids[0], proc_group)


def _locate_group(local_pid: int, profile: _ProcNamespace) -> tuple[int, int]:
    """Map the still-owned leader to its procfs PID/group without namespace aliases."""
    for proc_pid in _proc_pids():
        try:
            status = _read_status(proc_pid)
            pids = status.get("NSpid", ())
            if (len(pids) != profile.depth or pids[-1] != local_pid
                    or pids[0] != proc_pid or status.get("PPid") != (profile.proc_pid,)):
                continue
            # The same local PID can occur in arbitrarily many sibling PID
            # namespaces. Its number alone is never an ownership check.
            if _namespace_key(proc_pid) != profile.identity:
                continue
            _, group = _read_identity(proc_pid)
        except (FileNotFoundError, ProcessLookupError):
            continue
        groups = status.get("NSpgid", ())
        if (len(groups) != profile.depth or groups[-1] != local_pid
                or groups[0] != group):
            raise OSError("the owned child does not map to its fresh process group")
        return proc_pid, group
    raise OSError("the owned child cannot be located in readable /proc namespace metadata")


def _group_members(group: int, leader: int) -> tuple[tuple[int, str], ...]:
    """Observe members without inferring absence of escaped descendants."""
    members = []
    for pid in _proc_pids():
        if pid == leader:
            continue
        try:
            state, pgid = _read_identity(pid)
        except (FileNotFoundError, ProcessLookupError):
            # Exiting unrelated processes are an ordinary /proc race.
            continue
        if pgid == group:
            members.append((pid, state))
    return tuple(members)


def validate_capture_support() -> None:
    """Reject an unsupported supervisor before the runner claims a ticket."""
    required = ("waitid", "P_PID", "WEXITED", "WNOHANG", "WNOWAIT", "CLD_EXITED",
                "CLD_KILLED", "CLD_DUMPED", "killpg", "set_blocking")
    if os.name != "posix" or not sys.platform.startswith("linux") or any(
            not hasattr(os, name) for name in required):
        raise UnsupportedCapability(
            "execution capture requires Linux POSIX process groups, nonblocking pipes "
            "and waitid(WNOWAIT)")
    if signal.getsignal(signal.SIGCHLD) != signal.SIG_DFL:
        raise UnsupportedCapability(
            "execution capture requires the default SIGCHLD disposition and exclusive "
            "ownership of its child wait status")
    try:
        profile = _namespace_profile()
        _group_members(profile.proc_group, profile.proc_pid)
    except OSError as error:
        raise UnsupportedCapability(
            f"execution capture requires readable Linux /proc process-group metadata: "
            f"{_diagnostic(error)}") from None


@dataclass(slots=True)
class Cancellation:
    """An explicit cancellation event and main-thread termination observations."""

    event: threading.Event | None = None
    received_signal: int | None = None
    signal_count: int = 0

    def is_set(self) -> bool:
        return self.received_signal is not None or (
            self.event is not None and self.event.is_set())


@contextmanager
def capture_signal_scope(cancel: threading.Event | None = None) -> Iterator[Cancellation]:
    """Keep SIGINT/SIGTERM cooperative through process and ledger finalization.

    The public runner can keep this scope open through its final transaction.
    Main-thread handlers record cancellation instead of raising during cleanup;
    both exact prior handlers are restored. Worker threads use only the explicit
    event and leave global handlers untouched. A second signal shortens the
    cooperative grace period, but still lets the runner retain its observation.
    After process/pipe supervision completes, this scope protects publication:
    later requests do not retroactively change the completed observation.
    """
    if cancel is not None and not isinstance(cancel, threading.Event):
        raise InvalidRequest("cancel must be a threading.Event or None")
    cancellation = Cancellation(cancel)
    previous = {}

    def requested(number, _frame):
        if cancellation.received_signal is None:
            cancellation.received_signal = number
        cancellation.signal_count += 1

    try:
        if threading.current_thread() is threading.main_thread():
            for number in (signal.SIGINT, signal.SIGTERM):
                previous[number] = signal.getsignal(number)
                signal.signal(number, requested)
        yield cancellation
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


@dataclass(frozen=True, slots=True)
class ProcessObservation:
    state: str
    returncode: int | None
    error: str | None
    pid: int | None
    pgid: int | None
    process_started_at: int | None
    process_ended_at: int | None
    signal: int | None
    cancel_signal: int | None
    termination_reason: str | None
    cleanup: str
    stdout: OutputCapture
    stderr: OutputCapture
    duration_ms: int | None = None


@dataclass(slots=True)
class _Pipe:
    output: ExecutionOutput
    stream: BinaryIO | None = None
    descriptor: int | None = None
    eof: bool = False
    interrupted: bool = False


class _Supervisor:
    def __init__(self, command: Command, cwd: Path, executable: str | None,
                 policy: CapturePolicy, stdout: ExecutionOutput, stderr: ExecutionOutput,
                 cancellation: Cancellation, duration_clock: Callable[[], int]):
        self.command, self.cwd, self.executable = command, cwd, executable
        self.policy, self.cancellation = policy, cancellation
        self.pipes = (_Pipe(stdout), _Pipe(stderr))
        self.selector: selectors.BaseSelector | None = None
        self.process: subprocess.Popen | None = None
        self.proc_pid: int | None = None
        self.proc_group: int | None = None
        self.started_at: int | None = None
        self.ended_at: int | None = None
        self.ended_monotonic: float | None = None
        self.duration_clock = duration_clock
        self.duration_started_ns: int | None = None
        self.duration_observed = False
        self.duration_ms: int | None = None
        self.returncode: int | None = None
        self.deadline = 0.0
        self.reason: str | None = None
        # Latch only requests consumed by supervision, alongside their reason.
        # The signal scope stays live during evidence/ledger publication, when
        # a new request must not contradict already-frozen stream observations.
        self.observed_cancel_signal: int | None = None
        self.errors: list[str] = []
        self.cleanup = "not_started"
        self.term_at: float | None = None
        self.kill_at: float | None = None
        self.owned = True
        self.group_retired = False
        self.reaped = False
        self.launch_failed = False

    def _problem(self, reason: str, message: str) -> None:
        if self.reason is None:
            self.reason = reason
        if message not in self.errors:
            self.errors.append(message)

    def _duration_sample(self) -> int:
        value = self.duration_clock()
        if type(value) is not int or value < 0:
            raise InvalidRequest("duration clock must return nonnegative integer nanoseconds")
        return value

    def _finish_duration(self) -> None:
        """Sample only the first observed parent exit, excluding output publication.

        Timing is independent of the supervisor's real monotonic timeout clock.
        A faulty injected clock cannot turn an unknown duration into zero or
        discard the observed parent exit and its retained output.
        """
        if self.duration_started_ns is None or self.duration_observed:
            return
        self.duration_observed = True
        try:
            ended = self._duration_sample()
            if ended < self.duration_started_ns:
                raise InvalidRequest("duration clock moved backwards")
        except (Exception, KeyboardInterrupt, SystemExit) as error:
            self._problem("timing_error", f"process duration unavailable: {_diagnostic(error)}")
        else:
            self.duration_ms = (ended - self.duration_started_ns) // 1_000_000

    def _observe_parent(self) -> None:
        if self.process is None or self.reaped or not self.owned:
            return
        try:
            observed = os.waitid(os.P_PID, self.process.pid,
                                 os.WEXITED | os.WNOHANG | os.WNOWAIT)
        except ChildProcessError as error:
            self.owned = False
            self.cleanup = "failed"
            self._problem("process_error", "direct child wait ownership was lost; "
                          f"no further group signals are safe: {_diagnostic(error)}")
            return
        if observed is None or observed.si_pid == 0:
            return
        if observed.si_code == os.CLD_EXITED:
            code = observed.si_status
        elif observed.si_code in (os.CLD_KILLED, os.CLD_DUMPED):
            code = -observed.si_status
        else:
            raise OSError("waitid returned an unsupported terminal child status")
        if self.returncode is None:
            self.returncode = code
            self._finish_duration()
            self.ended_at = max(_milliseconds(), self.started_at)
            self.ended_monotonic = time.monotonic()
        if code < 0:
            self._problem("signal", f"direct child terminated by signal {-code}")

    def _close_pipe(self, pipe: _Pipe, *, interrupted: bool = False) -> None:
        pipe.interrupted = pipe.interrupted or interrupted
        descriptor, pipe.descriptor = pipe.descriptor, None
        if descriptor is not None and self.selector is not None:
            try:
                self.selector.unregister(descriptor)
            except (KeyError, ValueError, OSError):
                pass
        if pipe.stream is not None:
            stream, pipe.stream = pipe.stream, None
            try:
                stream.close()
            except OSError as error:
                pipe.interrupted = True
                self._problem("output_error", f"cannot close {pipe.output.stream} pipe: "
                              f"{_diagnostic(error)}")

    def _check_outputs(self) -> None:
        for pipe in self.pipes:
            if pipe.output.failed:
                self._problem(pipe.output.failure_reason or "output_error",
                              pipe.output.error or f"{pipe.output.stream} capture failed")

    def _send_group(self, number: int) -> None:
        if self.process is None or self.reaped or self.group_retired or not self.owned:
            return
        # Do not reap here. The still-owned child reserves this numerical PGID.
        self._observe_parent()
        if not self.owned:
            return
        try:
            os.killpg(self.process.pid, number)
        except ProcessLookupError:
            self.group_retired = True
        except OSError as error:
            self.cleanup = "failed"
            self._problem("process_error", f"cannot signal owned process group with {number}: "
                          f"{_diagnostic(error)}")
        else:
            if self.cleanup != "failed":
                self.cleanup = "kill_sent" if number == signal.SIGKILL else "term_sent"

    def _begin_cleanup(self, now: float) -> None:
        if self.term_at is None:
            self.term_at = now
            self._send_group(signal.SIGTERM)

    def _drain(self, wait: float) -> None:
        if not any(pipe.descriptor is not None for pipe in self.pipes):
            time.sleep(wait)
            return
        try:
            events = self.selector.select(wait)
        except (OSError, ValueError) as error:
            self._problem("output_error", f"output selector failed: {_diagnostic(error)}")
            for pipe in self.pipes:
                self._close_pipe(pipe, interrupted=True)
            return
        for key, _mask in events:
            pipe = key.data
            # A finite batch makes both streams and cancellation responsive
            # even when one pipe is continuously readable.
            for _ in range(4):
                if pipe.descriptor is None:
                    break
                try:
                    data = _read(pipe.descriptor, _CHUNK)
                except (BlockingIOError, InterruptedError):
                    break
                except (OSError, ValueError) as error:
                    self._problem("output_error", f"cannot read {pipe.output.stream} pipe: "
                                  f"{_diagnostic(error)}")
                    self._close_pipe(pipe, interrupted=True)
                    break
                if not data:
                    pipe.eof = True
                    self._close_pipe(pipe)
                    break
                pipe.output.feed(data)
                self._check_outputs()

    def _loop(self) -> None:
        while True:
            self._observe_parent()
            now = time.monotonic()
            if self.cancellation.is_set():
                number = self.cancellation.received_signal
                self.observed_cancel_signal = number
                self._problem("signal" if number is not None else "cancelled",
                              f"execution cancellation requested by signal {number}"
                              if number is not None else "execution cancellation requested")
            self._check_outputs()
            if self.returncode is None and now >= self.deadline:
                self._problem("timeout", f"direct child exceeded its {self.policy.timeout_ms}ms timeout")

            members = ()
            group_unknown = False
            if self.returncode is not None and self.owned:
                try:
                    members = _group_members(self.proc_group, self.proc_pid)
                except OSError as error:
                    group_unknown = True
                    self._problem("process_error", f"process-group observation failed: "
                                  f"{_diagnostic(error)}")
                if members:
                    # Zombies require no further signal, but remain evidence
                    # that the parent's exit did not account for all members.
                    self._problem("background_descendants",
                                  "process-group members remained after the direct child exited "
                                  "(procfs-visible PIDs): "
                                  + ", ".join(f"{pid} ({state})" for pid, state in members))
            live_members = any(state not in ("Z", "X", "x") for _pid, state in members)
            open_pipes = any(pipe.descriptor is not None for pipe in self.pipes)
            if self.returncode is not None and not live_members and not group_unknown and not open_pipes:
                break
            if not self.owned:
                break
            if (self.ended_monotonic is not None and open_pipes
                    and now >= self.ended_monotonic + self.policy.drain_timeout_ms / 1000):
                self._problem("pipe_timeout", "output pipes remained open beyond the bounded "
                              "post-exit drain; escaped descendants may still hold them")
                for pipe in self.pipes:
                    if pipe.descriptor is not None:
                        self._close_pipe(pipe, interrupted=True)
                open_pipes = False
            if self.reason is not None:
                self._begin_cleanup(now)
                grace = self.policy.terminate_grace_ms / 1000
                if self.kill_at is None and (now >= self.term_at + grace
                                              or self.cancellation.signal_count > 1):
                    self.kill_at = now
                    if self.returncode is None or live_members or group_unknown:
                        self._send_group(signal.SIGKILL)
                if self.kill_at is not None and now >= (
                        self.kill_at + self.policy.drain_timeout_ms / 1000):
                    if self.returncode is None or live_members or group_unknown:
                        self.cleanup = "failed"
                        self._problem("process_error", "bounded process-group cleanup ended "
                                      "without confirming the direct child/group stopped")
                    break
                if self.returncode is not None and not live_members and not group_unknown and not open_pipes:
                    break
            deadlines = [now + _POLL_SECONDS]
            if self.returncode is None and self.reason is None:
                deadlines.append(self.deadline)
            if self.ended_monotonic is not None and open_pipes:
                deadlines.append(self.ended_monotonic + self.policy.drain_timeout_ms / 1000)
            if self.term_at is not None and self.kill_at is None:
                deadlines.append(self.term_at + self.policy.terminate_grace_ms / 1000)
            if self.kill_at is not None:
                deadlines.append(self.kill_at + self.policy.drain_timeout_ms / 1000)
            self._drain(max(0.0, min(deadlines) - time.monotonic()))

    def _emergency_cleanup(self) -> None:
        """Bound cleanup even if an unexpected exception interrupted the loop."""
        for pipe in self.pipes:
            self._close_pipe(pipe, interrupted=True)
        now = time.monotonic()
        grace_end = now + self.policy.terminate_grace_ms / 1000
        stop = grace_end + self.policy.drain_timeout_ms / 1000
        try:
            self._begin_cleanup(now)
            while self.owned and time.monotonic() < stop:
                self._observe_parent()
                if self.kill_at is None and time.monotonic() >= grace_end:
                    self.kill_at = time.monotonic()
                    self._send_group(signal.SIGKILL)
                if (self.kill_at is not None and self.returncode is not None
                        and self.proc_group is not None):
                    members = _group_members(self.proc_group, self.proc_pid)
                    if not any(state not in ("Z", "X", "x") for _pid, state in members):
                        return
                time.sleep(_POLL_SECONDS)
        except (OSError, ValueError, KeyboardInterrupt, SystemExit) as error:
            self._problem("process_error", f"emergency process cleanup failed: {_diagnostic(error)}")
        self.cleanup = "failed"

    def _reap(self) -> None:
        if self.process is None or self.reaped or not self.owned:
            return
        try:
            # WNOWAIT retained the status. Even after cleanup failure this is
            # an immediate probe, never an unbounded wait for a hanging child.
            code = self.process.wait(timeout=0)
        except subprocess.TimeoutExpired:
            self.cleanup = "failed"
            self._problem("process_error", "direct child was not reapable after bounded cleanup")
        except (OSError, ValueError) as error:
            self.cleanup = "failed"
            self._problem("process_error", f"direct child reap failed: {_diagnostic(error)}")
        else:
            self.reaped = True
            if self.returncode is None:
                self.returncode = code
                self._finish_duration()
                self.ended_at = max(_milliseconds(), self.started_at)
            elif self.returncode != code:
                self._problem("process_error", "the reaped child status contradicted its waitid observation")
            if code < 0:
                self._problem("signal", f"direct child terminated by signal {-code}")

    def run(self) -> ProcessObservation:
        try:
            self._check_outputs()
            if self.cancellation.is_set():
                number = self.cancellation.received_signal
                self.observed_cancel_signal = number
                self._problem("signal" if number is not None else "cancelled",
                              "execution cancelled before process launch")
            if self.reason is None:
                namespace = _namespace_profile()
                self.selector = selectors.DefaultSelector()
                self.duration_started_ns = self._duration_sample()
                try:
                    self.process = subprocess.Popen(
                        self.command.argv, executable=self.executable, cwd=self.cwd,
                        env=dict(self.command.effective_environment), shell=False,
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        close_fds=True, start_new_session=True, bufsize=0)
                except OSError as error:
                    self.launch_failed = True
                    self.errors.append(_diagnostic(error))
                else:
                    self.started_at = _milliseconds()
                    self.deadline = time.monotonic() + self.policy.timeout_ms / 1000
                    self.cleanup = "not_needed"
                    for pipe, stream in zip(self.pipes, (self.process.stdout, self.process.stderr)):
                        pipe.stream = stream
                    self.proc_pid, self.proc_group = _locate_group(self.process.pid, namespace)
                    # Own both descriptors before any fallible setup so a
                    # failure registering the first cannot leak the second.
                    for pipe in self.pipes:
                        pipe.descriptor = pipe.stream.fileno()
                        os.set_blocking(pipe.descriptor, False)
                        self.selector.register(pipe.descriptor, selectors.EVENT_READ, pipe)
                    self._loop()
        except (KeyboardInterrupt, SystemExit) as error:
            # Explicit exceptions (as opposed to our cooperative OS handlers)
            # also leave a durable interrupted observation after cleanup.
            self._problem("cancelled", f"process observation interrupted: {_diagnostic(error)}")
            if self.process is not None:
                self._emergency_cleanup()
        except Exception as error:
            self._problem("process_error", f"process observation failed: {_diagnostic(error)}")
            if self.process is not None:
                self._emergency_cleanup()
        finally:
            for pipe in self.pipes:
                self._close_pipe(pipe, interrupted=not pipe.eof)
            self._reap()
            if self.selector is not None:
                try:
                    self.selector.close()
                except OSError as error:
                    self._problem("output_error", f"cannot close output selector: {_diagnostic(error)}")

        interrupted = self.reason in _INTERRUPTIONS or self.term_at is not None
        outputs = []
        for pipe in self.pipes:
            output = pipe.output.finish(eof=pipe.eof,
                                        interrupted=interrupted or pipe.interrupted)
            outputs.append(output)
            if not output.complete and not self.launch_failed:
                self._problem(pipe.output.failure_reason or "output_error",
                              output.error or f"{output.stream} evidence is incomplete")
        if self.launch_failed:
            state = "launch_failed"
        elif self.reason in _INTERRUPTIONS:
            state = "interrupted"
        elif self.reason is not None:
            state = "incomplete"
        else:
            state = "finished"
        pid = self.process.pid if self.process is not None else None
        return ProcessObservation(
            state=state, returncode=self.returncode,
            error="; ".join(self.errors) if self.errors else None,
            pid=pid, pgid=pid, process_started_at=self.started_at,
            process_ended_at=self.ended_at,
            signal=-self.returncode if self.returncode is not None and self.returncode < 0 else None,
            cancel_signal=self.observed_cancel_signal,
            termination_reason=self.reason, cleanup=self.cleanup,
            stdout=outputs[0], stderr=outputs[1], duration_ms=self.duration_ms)


def capture_process(command: Command, cwd: Path, executable: str | None,
                    policy: CapturePolicy, stdout: ExecutionOutput, stderr: ExecutionOutput,
                    *, cancel: threading.Event | Cancellation | None = None,
                    duration_clock: Callable[[], int] | None = None) -> ProcessObservation:
    """Capture one explicit argv without claiming output/descendant completeness.

    Call ``validate_capture_support`` before publishing a claim. A supplied
    ``Cancellation`` retains the caller's signal scope through final publication;
    otherwise this function owns a scope covering process cleanup and capture.
    Already requested cancellation records an interrupted run without launching.
    Cancellation facts freeze when process/pipe supervision completes. A later
    request during evidence finalization or terminal publication is handled by
    the scope without rewriting the completed process and stream observations.

    ``duration_clock`` is trusted instrumentation returning integer nanoseconds;
    by default it is ``time.monotonic_ns``. It is sampled immediately before
    launch and once when the parent completion is first observed, independently
    of timeout supervision. It is never a caller-supplied elapsed duration.
    """
    if duration_clock is not None and not callable(duration_clock):
        raise InvalidRequest("duration_clock must be a callable nanosecond clock or None")
    clock = time.monotonic_ns if duration_clock is None else duration_clock
    if isinstance(cancel, Cancellation):
        return _Supervisor(command, cwd, executable, policy, stdout, stderr, cancel, clock).run()
    with capture_signal_scope(cancel) as cancellation:
        return _Supervisor(command, cwd, executable, policy, stdout, stderr, cancellation, clock).run()
