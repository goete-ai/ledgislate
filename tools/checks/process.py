"""Real subprocesses and named IPC checkpoints for development checks.

Timeouts bound liveness failures; a received checkpoint is the ordering witness.
Process-group cleanup and inherited checkpoint descriptors require POSIX. This is
a test harness, not a security sandbox or a publication implementation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from typing import Iterable, Mapping, Sequence
import uuid

from .errors import CheckError, ProtocolError, UnavailableEnvironment


def signal_group(pgid: int, number: int) -> bool:
    """Signal a process group; False when no member remains.

    Linux reports a group of only unreaped zombies as missing. macOS reports
    EPERM until they are reaped, so it is retried briefly there; a lasting
    EPERM is a real permission failure and is raised.
    """
    for attempt in range(100):
        try:
            os.killpg(pgid, number)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            if sys.platform != "darwin" or attempt == 99:
                raise
            time.sleep(0.02)
    raise AssertionError("unreachable")


_FD_VARIABLE = "LEDGISLATE_CHECKPOINT_FD"
_REGISTRY_VARIABLE = "LEDGISLATE_PROCESS_REGISTRY"
_MAX_FRAME = 4096


def _registry_write(path: Path, record: dict[str, object], *, create: bool = False) -> None:
    """Publish a complete registration/state record, never a truncated update."""
    temporary = path.with_suffix(f".{uuid.uuid4().hex}.pending")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(record, stream, indent=2, sort_keys=True, ensure_ascii=True)
            stream.write("\n")
            stream.flush()
        if create and path.exists():
            raise ProtocolError("process registration identity collision")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def cleanup_registered_processes(
    registry_dir: str | Path, *, owner_pid: int | None = None,
) -> list[dict[str, object]]:
    """Kill cooperatively registered groups after their root worker has exited.

    Only the root controller cleans the whole registry; a test controller may
    restrict cleanup to records owned by one exact process with ``owner_pid``.
    Nested workers otherwise share the same registry.
    Registration attests owned PID/PGID identity within this attempt, not OS-level
    identity against hostile edits or arbitrary PID reuse. This never scans the
    process table and does not claim to reap grandchildren adopted by the OS.
    """
    if os.name != "posix":
        raise UnavailableEnvironment("registered process-group cleanup requires POSIX")
    if owner_pid is not None and (type(owner_pid) is not int or owner_pid <= 1):
        raise ProtocolError("cleanup owner must be an exact positive process ID")
    directory = Path(registry_dir)
    if directory.is_symlink() or not directory.is_dir():
        raise ProtocolError("process registry must be an existing ordinary directory")
    registrations = []
    for path in sorted(directory.glob("*.json")):
        try:
            if path.is_symlink() or not path.is_file():
                raise ValueError("registration is not an ordinary file")
            record = json.loads(path.read_text(encoding="utf-8"))
            identifier = record["record_id"]
            if not isinstance(identifier, str) or uuid.UUID(identifier).hex != identifier:
                raise ValueError("invalid registration identity")
            if path.name != identifier + ".json" or type(record.get("schema")) is not int or record["schema"] != 1:
                raise ValueError("registration identity/schema mismatch")
            pid, pgid, owner = record["pid"], record["pgid"], record["owner_pid"]
            if any(type(value) is not int or value <= 1 for value in (pid, pgid, owner)) or pid != pgid:
                raise ValueError("registration lacks owned PID/PGID identity")
            if type(record["active"]) is not bool:
                raise ValueError("registration activity flag must be boolean")
            if owner_pid is not None and owner != owner_pid:
                continue
            if record["active"] and pgid in (os.getpgrp(), os.getpid()):
                raise ValueError("registry cleanup cannot target its controller")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ProtocolError(f"invalid process registration {path.name}: {exc}") from exc
        registrations.append((path, record))
    receipts = []
    for path, record in registrations:
        if not record["active"]:
            continue
        action = "kill_sent" if signal_group(record["pgid"], signal.SIGKILL) else "already_gone"
        receipt = {"record_id": record["record_id"], "pid": record["pid"],
                   "pgid": record["pgid"], "action": action}
        record.update(active=False, cleanup=receipt)
        _registry_write(path, record)
        receipts.append(receipt)
    return receipts


def _name(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 512:
        raise ValueError("checkpoint names must be nonblank strings of at most 512 characters")
    return value


def _timeout(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError("timeout must be finite and positive")
    return value


class InjectedFault(CheckError):
    """A requested fault was reached, with its exact named point preserved."""

    def __init__(self, point: str):
        self.point = point
        super().__init__(f"injected fault at {point}")


@dataclass(frozen=True)
class FaultPlan:
    """An explicit set of named points at which to raise; no random decisions."""

    points: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if isinstance(self.points, str):
            raise ValueError("fault points must be an iterable of names")
        object.__setattr__(self, "points", frozenset(_name(point) for point in self.points))

    def hit(self, point: str) -> None:
        if _name(point) in self.points:
            raise InjectedFault(point)


@dataclass(frozen=True)
class ProcessResult:
    command: tuple[str, ...]
    cwd: str
    returncode: int
    signal: int | None
    timed_out: bool
    stdout: str
    stderr: str

    @property
    def outcome(self) -> str:
        if self.timed_out:
            return "timed_out"
        if self.signal is not None:
            return "interrupted"
        return "passed" if self.returncode == 0 else "failed"


class ManagedProcess:
    """Start once, retain output, and reap the direct child on every exit path.

    On POSIX all descendants still in the owned process group receive cleanup
    signals, including when the direct child already exited. Deliberately escaped
    process groups are outside this cooperative-test boundary. Other platforms
    fail explicitly instead of claiming equivalent process-tree cleanup.
    """

    def __init__(
        self,
        command: Sequence[str],
        *,
        cwd: str | Path,
        output_dir: str | Path,
        env: Mapping[str, str] | None = None,
        pass_fds: Iterable[int] = (),
    ) -> None:
        if os.name != "posix":
            raise UnavailableEnvironment("managed process-group checks require POSIX")
        if isinstance(command, (str, bytes)) or not command or any(not isinstance(arg, str) for arg in command):
            raise ValueError("command must be a nonempty sequence of strings")
        self.command = tuple(command)
        self.cwd = str(Path(cwd).resolve())
        directory = Path(output_dir).resolve()
        directory.mkdir(parents=True, exist_ok=False)
        self.output_dir = directory
        self.stdout_path = directory / "stdout.bin"
        self.stderr_path = directory / "stderr.bin"
        self._write_record("command.json", {"command": self.command, "cwd": self.cwd})
        if not Path(self.cwd).is_dir():
            reason = f"subprocess working directory is unavailable: {self.cwd}"
            self._record_unavailable(reason)
            raise UnavailableEnvironment(reason)
        self._result: ProcessResult | None = None
        self._closed = False
        self._registration_path: Path | None = None
        self._registration: dict[str, object] | None = None
        environment = dict(os.environ if env is None else env)
        # An inner helper may receive an allowlisted fixture environment. Preserve
        # its root controller's ownership channel across that isolation boundary.
        registry = os.environ.get(_REGISTRY_VARIABLE) or environment.get(_REGISTRY_VARIABLE)
        if registry is not None:
            directory = Path(registry)
            if not directory.is_absolute() or directory.is_symlink() or not directory.is_dir():
                raise ProtocolError("process registry must be an existing absolute ordinary directory")
            environment[_REGISTRY_VARIABLE] = str(directory)
        try:
            with self.stdout_path.open("xb") as stdout, self.stderr_path.open("xb") as stderr:
                self.process = subprocess.Popen(
                    self.command,
                    cwd=self.cwd,
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout,
                    stderr=stderr,
                    pass_fds=tuple(pass_fds),
                    start_new_session=True,
                )
        except (FileNotFoundError, PermissionError) as exc:
            reason = f"cannot start prerequisite {self.command[0]!r}: {exc}"
            self._record_unavailable(reason)
            raise UnavailableEnvironment(reason) from exc
        if registry is not None:
            identifier = uuid.uuid4().hex
            self._registration_path = directory / (identifier + ".json")
            self._registration = {
                "schema": 1, "record_id": identifier,
                "pid": self.process.pid, "pgid": self.process.pid,
                "owner_pid": os.getpid(), "active": True,
                "command": self.command, "cwd": self.cwd,
            }
            try:
                _registry_write(self._registration_path, self._registration, create=True)
            except BaseException:
                self.kill()
                self.process.wait(timeout=10)
                self._closed = True
                raise

    def _write_record(self, name: str, record: dict[str, object]) -> None:
        (self.output_dir / name).write_text(
            json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
            encoding="utf-8",
        )

    def _record_unavailable(self, reason: str) -> None:
        self._write_record("result.json", {
            "command": self.command,
            "cwd": self.cwd,
            "outcome": "unavailable",
            "reason": reason,
            "returncode": None,
            "signal": None,
            "timed_out": False,
        })

    def __enter__(self) -> ManagedProcess:
        return self

    def _signal_group(self, number: int) -> None:
        if self._closed:
            return
        signal_group(self.process.pid, number)

    def terminate(self) -> None:
        """Request group termination; wait or context exit still performs cleanup."""
        self._signal_group(signal.SIGTERM)

    def kill(self) -> None:
        """Kill the owned group; wait or context exit reaps its direct child."""
        self._signal_group(signal.SIGKILL)

    def wait(self, timeout: float = 10.0) -> ProcessResult:
        _timeout(timeout)
        if self._result is not None:
            return self._result
        expired = False
        try:
            returncode = self.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            expired = True
            self.kill()
            returncode = self.process.wait(timeout=timeout)
        # A parent that exits successfully must not leave background descendants
        # alive. This does not reinterpret its exit status as descendant success.
        self.kill()
        self._closed = True
        if self._registration is not None:
            self._registration.update(active=False, returncode=returncode, timed_out=expired)
            _registry_write(self._registration_path, self._registration)
        self._result = ProcessResult(
            self.command,
            self.cwd,
            returncode,
            -returncode if returncode < 0 else None,
            expired,
            str(self.stdout_path),
            str(self.stderr_path),
        )
        self._write_record("result.json", {**asdict(self._result), "outcome": self._result.outcome})
        return self._result

    def close(self) -> None:
        if not self._closed:
            self.kill()
            self.wait()

    def __exit__(self, *exc: object) -> None:
        self.close()


def run_process(command: Sequence[str], *, timeout: float = 10.0, **kwargs: object) -> ProcessResult:
    """Run exactly once. An unavailable prerequisite raises UnavailableEnvironment."""
    _timeout(timeout)
    with ManagedProcess(command, **kwargs) as process:
        return process.wait(timeout)


class _Endpoint:
    def __init__(self, connection: socket.socket):
        self.connection = connection
        self._buffer = bytearray()
        self._broken = False

    def send(self, kind: str, name: str, timeout: float) -> None:
        if self._broken:
            raise ProtocolError("checkpoint endpoint is unusable after a protocol failure")
        self.connection.settimeout(_timeout(timeout))
        payload = json.dumps({"kind": kind, "name": name}, ensure_ascii=True).encode("ascii") + b"\n"
        if len(payload) > _MAX_FRAME:
            raise ValueError("checkpoint name exceeds the encoded frame limit")
        try:
            self.connection.sendall(payload)
        except OSError as exc:
            self._broken = True
            raise ProtocolError(f"checkpoint send failed: {exc}") from exc

    def receive(self, kind: str, name: str, timeout: float) -> None:
        if self._broken:
            raise ProtocolError("checkpoint endpoint is unusable after a protocol failure")
        deadline = time.monotonic() + _timeout(timeout)
        try:
            while b"\n" not in self._buffer:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("checkpoint deadline expired")
                self.connection.settimeout(remaining)
                block = self.connection.recv(_MAX_FRAME + 1 - len(self._buffer))
                if not block:
                    raise ProtocolError(f"checkpoint peer closed before {kind}:{name}")
                self._buffer.extend(block)
                if len(self._buffer) > _MAX_FRAME:
                    raise ProtocolError("checkpoint frame is too large")
            raw, _, rest = self._buffer.partition(b"\n")
            self._buffer = bytearray(rest)
            frame = json.loads(raw)
            if frame != {"kind": kind, "name": name}:
                raise ProtocolError(f"expected checkpoint {kind}:{name}; received {frame!r}")
        except (OSError, ValueError, ProtocolError) as exc:
            self._broken = True
            if isinstance(exc, ProtocolError):
                raise
            raise ProtocolError(f"checkpoint receive failed before {kind}:{name}: {exc}") from exc

    def wait_closed(self, timeout: float) -> None:
        self.connection.settimeout(_timeout(timeout))
        try:
            if self._buffer or self.connection.recv(1):
                raise ProtocolError("checkpoint data received while awaiting peer closure")
        except OSError as exc:
            raise ProtocolError(f"checkpoint peer did not close: {exc}") from exc
        finally:
            self._broken = True

    def close(self) -> None:
        self.connection.close()


class CheckpointClient:
    """Child-side injectable callback: ``client.checkpoint('before-root-switch')``."""

    def __init__(self, connection: socket.socket, *, timeout: float = 10.0, faults: FaultPlan | None = None):
        self._endpoint = _Endpoint(connection)
        self.timeout = _timeout(timeout)
        self.faults = FaultPlan() if faults is None else faults

    @classmethod
    def from_environment(cls, *, env: Mapping[str, str] | None = None, **kwargs: object) -> CheckpointClient:
        environment = os.environ if env is None else env
        try:
            descriptor = int(environment[_FD_VARIABLE])
            if descriptor < 0:
                raise ValueError("negative descriptor")
            connection = socket.socket(fileno=descriptor)
        except (KeyError, ValueError, OverflowError, OSError) as exc:
            raise UnavailableEnvironment("inherited checkpoint descriptor is unavailable") from exc
        try:
            return cls(connection, **kwargs)
        except BaseException:
            connection.close()
            raise

    def checkpoint(self, name: str) -> None:
        _name(name)
        self.faults.hit(f"before:{name}")
        self._endpoint.send("reached", name, self.timeout)
        self._endpoint.receive("release", name, self.timeout)
        self.faults.hit(f"after:{name}")

    def __enter__(self) -> CheckpointClient:
        return self

    def close(self) -> None:
        self._endpoint.close()

    def __exit__(self, *exc: object) -> None:
        self.close()


class ProcessBarrier:
    """One child and one controller, with explicit named reach/release handshakes."""

    def __init__(self) -> None:
        if os.name != "posix":
            raise UnavailableEnvironment("inherited descriptor process barriers require POSIX")
        parent, self._child = socket.socketpair()
        self._endpoint = _Endpoint(parent)
        self._spawned = False
        self._pending: str | None = None

    def spawn(
        self, command: Sequence[str], *, env: Mapping[str, str] | None = None,
        pass_fds: Iterable[int] = (), **kwargs: object,
    ) -> ManagedProcess:
        if self._spawned:
            raise ProtocolError("a process barrier can only spawn one child")
        self._spawned = True
        environment = dict(os.environ if env is None else env)
        environment[_FD_VARIABLE] = str(self._child.fileno())
        try:
            return ManagedProcess(command, env=environment,
                                  pass_fds=(self._child.fileno(), *pass_fds), **kwargs)
        finally:
            # Without this close, child failure would not produce EOF for parent.
            self._child.close()

    def wait_until(self, name: str, timeout: float = 10.0) -> None:
        _name(name)
        if not self._spawned or self._pending is not None:
            raise ProtocolError("wait_until requires a spawned child and no unreleased checkpoint")
        self._endpoint.receive("reached", name, timeout)
        self._pending = name

    def release(self, name: str, timeout: float = 10.0) -> None:
        _name(name)
        if name != self._pending:
            raise ProtocolError("release must name the checkpoint actually reached")
        self._endpoint.send("release", name, timeout)
        self._pending = None

    def wait_closed(self, timeout: float = 10.0) -> None:
        """Witness EOF after termination, including inherited descendant handles."""
        self._endpoint.wait_closed(timeout)
        self._pending = None

    def __enter__(self) -> ProcessBarrier:
        return self

    def close(self) -> None:
        self._child.close()
        self._endpoint.close()

    def __exit__(self, *exc: object) -> None:
        self.close()
