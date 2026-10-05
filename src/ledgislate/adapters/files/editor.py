"""Explicit editor invocation over a retained draft file.

An editor runs only when a command names `--edit`. The draft lives in the
state root's `drafts/` folder under a name derived from the request ID, so a
draft survives an editor failure, an empty result or a later conflict, and
repeating the same request reopens it. Only the header lines written here are
removed from the result; a message may itself contain lines starting with `#`.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shlex
import subprocess

from ledgislate.domain.errors import InvalidRequest, StorageFailure

HEADER = "# ledgislate: "


def draft_path(directory: Path, request: str) -> Path:
    return directory / f"{hashlib.sha256(request.encode()).hexdigest()[:24]}.txt"


def edit(command: str, directory: Path, request: str, header: str) -> tuple[str, Path]:
    """Open the draft for `request` in `command` and return its text and path."""
    try:
        argv = shlex.split(command)
    except ValueError as error:
        raise InvalidRequest(f"cannot parse the editor command: {error}") from None
    if not argv:
        raise InvalidRequest("the editor command is empty")
    try:
        directory.mkdir(mode=0o700, exist_ok=True)
        path = draft_path(directory, request)
        if not path.exists():
            lines = [HEADER + line for line in header.splitlines()]
            lines.append(HEADER + "lines starting with this prefix are ignored; "
                         "an empty message aborts.")
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            os.chmod(path, 0o600)
    except OSError as error:
        raise StorageFailure(f"cannot prepare the draft: {error.strerror}") from None
    try:
        status = subprocess.run([*argv, str(path)], check=False).returncode
    except OSError as error:
        raise InvalidRequest(f"cannot run the editor {argv[0]!r}: {error.strerror}; "
                             f"draft kept at {path}") from None
    if status != 0:
        raise InvalidRequest(f"the editor exited with status {status}; draft kept at {path}")
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise StorageFailure(f"cannot read the draft {path}: {error.strerror}") from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InvalidRequest(f"the draft is not valid UTF-8; draft kept at {path}") from None
    body = "\n".join(line for line in text.split("\n") if not line.startswith(HEADER))
    if not body.strip():
        raise InvalidRequest(f"the message is empty; draft kept at {path}")
    return body.strip("\n") + "\n", path


def discard(path: Path) -> None:
    """Remove a draft once its message is published; a missing draft is fine."""
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError as error:
        raise StorageFailure(f"cannot remove the draft {path}: {error.strerror}") from None
