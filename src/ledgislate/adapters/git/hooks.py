"""Effective Git hook locations, capabilities and owned forwarding scripts (14.01).

Discovery asks Git where hooks run (`--git-path hooks`, which honours
`core.hooksPath`) and at which configuration scope that path is set. Writing
never replaces an existing file: a new script is linked into place only if the
name is still free, so a concurrent writer is never clobbered. Removal deletes
a file only if its bytes are exactly the ones Ledgislate wrote.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shlex
import tempfile

from ledgislate.domain.errors import Conflict, InvalidRequest, StorageFailure

from .discovery import discover, run_git

# Hooks a later member forwards; the minimum Git version that runs each one.
HOOKS = {"pre-commit": (0, 0), "commit-msg": (0, 0), "post-commit": (0, 0),
         "post-merge": (0, 0), "post-rewrite": (0, 0), "post-checkout": (0, 0),
         "pre-merge-commit": (2, 24), "reference-transaction": (2, 28)}
MARKER = b"# ledgislate-owned hook v1"
# Reference transactions are frequent (fetch, reset, rebase, gc): without an
# action token nothing is checked, so the forwarder does not even start Python.
_TOKEN_GATE = ('[ -n "${LEDGISLATE_ACTION:-}" ] && [ -n "${LEDGISLATE_QUALIFICATION:-}" ] '
               "|| exit 0  # No action token: allowed, unchecked.\n")


def _version(text: str) -> tuple[int, ...]:
    digits = text.split()[2] if len(text.split()) > 2 else "0"
    return tuple(int(part) for part in digits.split(".")[:2] if part.isdigit())


def hook_context(path: object, *, git: str = "git") -> dict:
    """Where hooks run for this worktree, and what this Git supports."""
    context = discover(path, git=git)
    cwd = Path(context.observed.worktree or context.observed.git_dir)
    hooks = run_git(("rev-parse", "--path-format=absolute", "--git-path", "hooks"), cwd,
                    git=git).stdout.decode().strip()
    configured = run_git(("config", "--show-scope", "--get", "core.hooksPath"), cwd, git=git,
                         check=False)
    config_scope = (configured.stdout.decode().split("\t", 1)[0]
                    if configured.returncode == 0 else None)
    version = run_git(("--version",), cwd, git=git).stdout.decode().strip()
    supported = {name: _version(version) >= minimum for name, minimum in HOOKS.items()}
    return {"hooks_dir": str(Path(hooks)), "scope": "hooks-path" if config_scope else "common",
            "config_scope": config_scope, "git_version": version, "supported": supported,
            "worktree": context.observed.worktree,
            "common_dir": context.observed.common_dir}


def script(name: str, state_root: str, python: str, runtime: str) -> bytes:
    """A forwarding script whose every path and argument is shell-quoted."""
    q = shlex.quote
    return (f"#!/bin/sh\n{MARKER.decode()} ({name}).\n"
            "# Installed by 'ledgislate hooks install'; 'ledgislate hooks uninstall' removes it\n"
            "# while it is unchanged. Edit it and it becomes yours.\n"
            + (_TOKEN_GATE if name == "reference-transaction" else "")
            + f"PYTHONPATH={q(runtime)} {q(python)} -m ledgislate hooks forward {q(name)} "
            f"--state-root {q(state_root)} -- \"$@\" >/dev/null\n").encode()


def digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def read_hook(path: object) -> bytes | None:
    """Current bytes of a hook file; None when absent. Non-files are refused."""
    target = Path(path)
    if not os.path.lexists(target):
        return None
    if target.is_symlink() or not target.is_file():
        raise Conflict(f"{target} is not a regular file; it is left untouched")
    return target.read_bytes()


def write_hook(path: object, data: bytes) -> bool:
    """Create an executable hook only if the name is free; True if a directory was made."""
    target = Path(path)
    created = False
    if not target.parent.exists():
        target.parent.mkdir(parents=True)
        created = True
    descriptor, temporary = tempfile.mkstemp(prefix=".ledgislate-hook-", dir=target.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o755)
        try:
            os.link(temporary, target)  # Fails if anything appeared at the name meanwhile.
        except FileExistsError:
            raise Conflict(f"{target} appeared during installation; it is left untouched") from None
        except OSError as error:
            raise StorageFailure(f"cannot install {target}: {error}") from None
    finally:
        os.unlink(temporary)
    return created


def remove_hook(path: object, expected: str) -> str:
    """Remove the file only while its bytes still have the recorded digest."""
    current = read_hook(path)
    if current is None:
        return "missing"
    if digest(current) != expected:
        return "edited"
    os.unlink(path)
    return "removed"


def head(path: object, *, git: str = "git") -> dict:
    """The commit and ref HEAD names now: what a post-commit hook just observed."""
    context = discover(path, git=git)
    return {"commit": context.head.commit, "ref": context.head.ref,
            "worktree": context.observed.worktree}


def object_present(path: object, object_id: str, *, git: str = "git") -> bool:
    """Whether the repository has the object now; nothing is fetched."""
    context = discover(path, git=git)
    algorithm, _, raw = object_id.partition(":")
    if algorithm != context.observed.object_format or not raw:
        return False
    cwd = Path(context.observed.worktree or context.observed.git_dir)
    return run_git(("cat-file", "-e", raw), cwd, git=git, check=False).returncode == 0
