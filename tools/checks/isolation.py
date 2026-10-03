"""Exact development inputs and disposable filesystem/Git fixtures.

This is verification tooling, independent of both Ledgislate and Queuetie. Input
trees exclude ``__pycache__`` explicitly and never follow symbolic links. These
checks detect accidental drift; they are not a sandbox for hostile test code.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import tempfile

from .errors import InputChanged, ProtocolError, UnavailableEnvironment
from .process import run_process


def _name(value: str) -> str:
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value:
        raise ProtocolError(f"unsafe input path: {value!r}")
    try:
        value.encode("utf-8")
    except UnicodeError as error:
        raise ProtocolError("input paths must be UTF-8") from error
    if value == ".":
        return value
    if value.startswith("/") or any(part in ("", ".", "..") for part in value.split("/")):
        raise ProtocolError(f"unsafe input path: {value!r}")
    return value


def _within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _safe_path(root: Path, name: str) -> Path:
    name = _name(name)
    path = root / name
    # Parents must be directories, not links into an unrecorded tree.
    parent = path.parent
    while parent != root and _within(parent, root):
        if parent.is_symlink():
            raise ProtocolError(f"symbolic-link input parent: {name}")
        parent = parent.parent
    return path


def _identity(raw: bytes) -> dict:
    return {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def _link_bytes(path: Path, root: Path) -> bytes:
    target = os.readlink(path)
    try:
        raw = target.encode("utf-8")
    except UnicodeError as error:
        raise ProtocolError(f"non-UTF-8 link target: {path}") from error
    if Path(target).is_absolute() or not _within((path.parent / target).resolve(), root):
        raise ProtocolError(f"symbolic link escapes the captured root: {path}")
    return raw


def _file_bytes(path: Path) -> bytes:
    def stamp(info):
        return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
                info.st_mtime_ns, info.st_ctime_ns)

    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise InputChanged(f"input is no longer a regular file: {path}")
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                         | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(descriptor, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if stamp(before) != stamp(opened) or not stat.S_ISREG(opened.st_mode):
            raise InputChanged(f"input changed before reading: {path}")
        raw = stream.read()
        after = os.fstat(stream.fileno())
    current = path.lstat()
    if not (stamp(before) == stamp(opened) == stamp(after) == stamp(current)):
        raise InputChanged(f"input changed during capture: {path}")
    return raw


def capture_inputs(root: Path, paths: tuple[str, ...]) -> dict[str, dict]:
    """Capture complete selected trees, including directory modes and empty dirs.

    ``selected`` records the caller's roots so a fresh capture detects additions
    and removals. Absolute/escaping symlinks and special files are refused rather
    than silently omitted. Symlink targets inside the root remain links; select
    their target trees too when the test needs those bytes.
    """
    root = Path(root).resolve(strict=True)
    if not root.is_dir() or not paths:
        raise ProtocolError("capture requires a directory and nonempty input roots")
    selected = {_name(value) for value in paths}
    if any("__pycache__" in PurePosixPath(name).parts for name in selected):
        raise ProtocolError("bytecode caches are explicitly excluded inputs")
    result = {}
    pending = sorted(selected, reverse=True)
    while pending:
        name = pending.pop()
        if name in result:
            continue
        path = _safe_path(root, name)
        metadata = path.lstat()
        entry = {"mode": stat.S_IMODE(metadata.st_mode), "selected": name in selected}
        if stat.S_ISLNK(metadata.st_mode):
            raw = _link_bytes(path, root)
            entry.update(type="symlink", target=raw.decode("utf-8"), **_identity(raw))
        elif stat.S_ISREG(metadata.st_mode):
            entry.update(type="file", **_identity(_file_bytes(path)))
        elif stat.S_ISDIR(metadata.st_mode):
            entry["type"] = "directory"
            children = sorted(child.name for child in path.iterdir() if child.name != "__pycache__")
            pending.extend(str(PurePosixPath(name) / child) for child in reversed(children))
        else:
            raise ProtocolError(f"unsupported input file type: {name}")
        result[name] = entry
    return dict(sorted(result.items()))


def selected_roots(manifest: dict[str, dict]) -> tuple[str, ...]:
    return tuple(sorted(name for name, entry in manifest.items() if entry.get("selected")))


def _fresh(root: Path, manifest: dict[str, dict]) -> None:
    try:
        fresh = capture_inputs(root, selected_roots(manifest))
    except OSError as error:
        raise InputChanged(f"input disappeared or became unreadable: {error}") from error
    if fresh != manifest:
        raise InputChanged("selected inputs changed")


def retain_inputs(root: Path, manifest: dict[str, dict], destination: Path) -> None:
    """Retain exact original bytes before execution; never overwrite an attempt."""
    root = Path(root).resolve(strict=True)
    destination = Path(destination).absolute()
    if any(entry["type"] == "directory" and _within(destination.resolve(), root / name)
           for name, entry in manifest.items() if entry.get("selected")):
        raise ProtocolError("retained inputs must be outside selected input trees")
    _fresh(root, manifest)
    destination.mkdir(parents=True, exist_ok=False)
    objects = destination / "objects"
    objects.mkdir()
    (destination / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for name, entry in manifest.items():
        if entry["type"] == "directory":
            continue
        path = _safe_path(root, name)
        raw = _link_bytes(path, root) if entry["type"] == "symlink" else _file_bytes(path)
        if _identity(raw) != {key: entry[key] for key in ("sha256", "bytes")}:
            raise InputChanged(f"input changed while retaining: {name}")
        target = objects / (entry["sha256"] + ".input")
        if target.exists():
            if target.read_bytes() != raw:
                raise InputChanged("retained object identity collision")
        else:
            target.write_bytes(raw)
    _fresh(root, manifest)


def materialize_inputs(retained: Path, manifest: dict[str, dict], destination: Path) -> None:
    """Build a new disposable checkout from retained bytes and recorded modes."""
    retained = Path(retained).resolve(strict=True)
    if json.loads((retained / "manifest.json").read_text(encoding="utf-8")) != manifest:
        raise InputChanged("retained manifest differs from the requested input identity")
    destination = Path(destination).absolute()
    if destination.is_symlink() or (destination.exists() and (
            not destination.is_dir() or any(destination.iterdir()))):
        raise ProtocolError("materialization requires a new or empty directory")
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    # Create directories first, using writable modes until all children exist.
    for name, entry in manifest.items():
        path = _safe_path(destination, name)
        if entry["type"] == "directory":
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
    # Files precede links so no later write can traverse a created link.
    for kind in ("file", "symlink"):
        for name, entry in manifest.items():
            if entry["type"] != kind:
                continue
            path = _safe_path(destination, name)
            raw = (retained / "objects" / (entry["sha256"] + ".input")).read_bytes()
            if _identity(raw) != {key: entry[key] for key in ("sha256", "bytes")}:
                raise InputChanged(f"retained bytes changed: {name}")
            if kind == "file":
                path.write_bytes(raw)
                path.chmod(entry["mode"])
            else:
                target = raw.decode("utf-8")
                if target != entry["target"] or Path(target).is_absolute():
                    raise ProtocolError(f"unsafe retained symlink: {name}")
                if not _within((path.parent / target).resolve(), destination):
                    raise ProtocolError(f"retained link escapes destination: {name}")
                path.symlink_to(target)
    for name, entry in sorted(manifest.items(), key=lambda item: len(PurePosixPath(item[0]).parts), reverse=True):
        if entry["type"] == "directory":
            (destination / name).chmod(entry["mode"])
    _fresh(destination, manifest)


def isolated_environment(home: Path, temporary: Path) -> dict[str, str]:
    """Return an allowlisted process environment without ambient Git/Python state."""
    env = {key: value for key, value in os.environ.items()
           if key in ("PATH", "SYSTEMROOT", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT")}
    env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home / ".config"),
               TMPDIR=str(temporary), TMP=str(temporary), TEMP=str(temporary),
               LC_ALL="C", LANG="C", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
               PYTHONNOUSERSITE="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_SYSTEM=os.devnull,
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_COUNT="0", GIT_TERMINAL_PROMPT="0",
               GIT_AUTHOR_NAME="Ledgislate fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
               GIT_COMMITTER_NAME="Ledgislate fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid",
               GIT_AUTHOR_DATE="2000-01-01T00:00:00+0000", GIT_COMMITTER_DATE="2000-01-01T00:00:00+0000")
    return env


class TemporaryWorkspace:
    """Explicit workspace, state and process home, all outside the source root."""

    def __init__(self, source_root: Path, *, git: str = "git"):
        self.source_root = Path(source_root).resolve()
        self.git_executable = git
        self._temporary = None
        self.git_history: list[dict] = []

    def __enter__(self):
        candidates = (Path(tempfile.gettempdir()), Path("/tmp"), Path("/var/tmp"))
        parent = next((path.resolve() for path in candidates
                       if path.is_dir() and not _within(path.resolve(), self.source_root)), None)
        if parent is None:
            raise UnavailableEnvironment("no temporary directory outside the source root")
        self._temporary = tempfile.TemporaryDirectory(prefix="ledgislate-checks-", dir=parent)
        self.root = Path(self._temporary.name).resolve()
        for name in ("workspace", "state", "home", "tmp", "hooks", "template"):
            value = self.root / name
            value.mkdir()
            setattr(self, name, value)
        self.env = isolated_environment(self.home, self.tmp)
        self.env.update(GIT_TEMPLATE_DIR=str(self.template),
                        GIT_CEILING_DIRECTORIES=str(self.root))
        return self

    def __exit__(self, *exc):
        if self._temporary is not None:
            self._temporary.cleanup()
            self._temporary = None

    def run_git(self, *arguments: str, timeout: float = 30) -> subprocess.CompletedProcess:
        executable = shutil.which(self.git_executable, path=self.env.get("PATH"))
        if executable is None:
            self.git_history.append({"command": [self.git_executable, *arguments],
                                     "cwd": str(self.workspace), "returncode": None,
                                     "status": "unavailable", "stdout": "", "stderr": ""})
            raise UnavailableEnvironment(f"Git executable unavailable: {self.git_executable}")
        command = [executable, "-c", f"core.hooksPath={self.hooks}",
                   "-c", "commit.gpgSign=false", "-c", "core.autocrlf=false", *arguments]
        receipt = {"command": command, "cwd": str(self.workspace),
                   "environment": dict(self.env)}
        try:
            outcome = run_process(command, cwd=self.workspace, env=self.env, timeout=timeout,
                                  output_dir=self.root / "git-commands" / f"{len(self.git_history) + 1:04d}")
        except (OSError, UnavailableEnvironment) as error:
            receipt.update(returncode=None,
                           status="unavailable" if isinstance(error, UnavailableEnvironment) else "launch_error",
                           stdout="", stderr=str(error))
            self.git_history.append(receipt)
            raise
        stdout, stderr = Path(outcome.stdout).read_bytes(), Path(outcome.stderr).read_bytes()
        result = subprocess.CompletedProcess(command, outcome.returncode,
                                             stdout.decode("utf-8", errors="replace"),
                                             stderr.decode("utf-8", errors="replace"))
        receipt.update(returncode=result.returncode, signal=outcome.signal,
                       timed_out=outcome.timed_out, status=outcome.outcome,
                       stdout=result.stdout, stderr=result.stderr,
                       stdout_hex=stdout.hex(), stderr_hex=stderr.hex())
        self.git_history.append(receipt)
        if outcome.timed_out:
            raise subprocess.TimeoutExpired(command, timeout, output=stdout, stderr=stderr)
        result.check_returncode()
        return result

    def init_git(self, initial_files: dict[str, bytes] | None = None) -> Path:
        self.run_git("init", "--initial-branch=main", ".")
        for name, raw in (initial_files or {}).items():
            path = _safe_path(self.workspace, name)
            if name == "." or ".git" in PurePosixPath(name).parts:
                raise ProtocolError("fixture contents cannot replace Git metadata")
            if not isinstance(raw, bytes):
                raise ProtocolError("fixture contents must be bytes")
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ProtocolError(f"fixture target must be a regular file: {name}")
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC
                                 | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), 0o666)
            with os.fdopen(descriptor, "wb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ProtocolError(f"fixture target is no longer a regular file: {name}")
                stream.write(raw)
        if initial_files:
            self.commit("Initial fixture")
        return self.workspace

    def commit(self, message: str) -> str:
        self.run_git("add", "--all")
        self.run_git("commit", "--allow-empty", "--message", message)
        return self.run_git("rev-parse", "HEAD").stdout.strip()


class FakeClock:
    """Logical time advances only when the test explicitly requests it."""

    def __init__(self, now: float = 0):
        if isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now):
            raise ProtocolError("clock value must be finite")
        self._now = now

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> float:
        if (isinstance(seconds, bool) or not isinstance(seconds, (int, float))
                or not math.isfinite(seconds) or seconds < 0 or not math.isfinite(self._now + seconds)):
            raise ProtocolError("clock advancement must be finite and nonnegative")
        self._now += seconds
        return self._now


class SequenceIDs:
    def __init__(self, prefix: str = "id", start: int = 1):
        if not isinstance(prefix, str) or not prefix or type(start) is not int or start < 0:
            raise ProtocolError("ID source requires a nonempty prefix and nonnegative integer start")
        self.prefix = prefix
        self.next_value = start

    def __call__(self) -> str:
        result = f"{self.prefix}-{self.next_value}"
        self.next_value += 1
        return result
