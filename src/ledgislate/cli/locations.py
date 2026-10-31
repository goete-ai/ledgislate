"""Whether a state root sits where the operating system deletes old files (32.08).

A root under `/tmp` lost its lock files, old history, finished cases and
evidence payloads to macOS `tmp_cleaner` (32.01, 32.04, 32.07). This only
reports: it never refuses a root, changes an outcome or exit status, or moves
or deletes anything.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile

OPT_OUT = "LEDGISLATE_ALLOW_TEMPORARY_ROOT"
"""Set to `1` to acknowledge a temporary root: the field records it and no
warning is given (tests and tools that create roots in temporary directories)."""

_SYSTEM = ("/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp")


def _cleaning(kind: str, directory: str, system: str) -> str:
    if system == "darwin":
        if kind == "per_user":
            return ("macOS dirhelper (com.apple.bsd.dirhelper) removes files left unused for "
                    "three days from the per-user temporary directory")
        if directory == "/private/tmp":
            return ("macOS tmp_cleaner (com.apple.tmp_cleaner, daily at midnight) deletes files "
                    "whose access, modification and change times are all older than three days")
        return (f"{directory} is a temporary directory that macOS and administrators may clean "
                "without notice")
    if system.startswith("linux"):
        return ("systemd-tmpfiles (by default /tmp after 10 days and /var/tmp after 30 days) or "
                "the distribution's defaults, such as a tmpfs /tmp emptied at reboot, delete "
                "files here")
    return f"{directory} is a temporary directory the operating system may clean"


def _directories(environ, gettempdir) -> list[tuple[str, str]]:
    """(kind, resolved directory) pairs, most specific first."""
    found = []
    candidates = [("system", path) for path in _SYSTEM]
    candidates += [("per_user", environ.get("TMPDIR")), ("platform", gettempdir())]
    for kind, path in candidates:
        if not path or not os.path.isabs(path) or not os.path.isdir(path):
            continue
        resolved = os.path.realpath(path)
        if resolved == "/":  # A misconfigured TMPDIR would make every path temporary.
            continue
        if all(resolved != seen for _, seen in found):
            found.append((kind, resolved))
    # A per-user directory under /tmp is still per-user; the deepest match wins.
    return sorted(found, key=lambda item: -len(item[1]))


def temporary_root(path: str, *, environ=None, gettempdir=tempfile.gettempdir,
                   system: str | None = None) -> dict | None:
    """The report for a root inside an automatically cleaned directory, or None.

    Symbolic links are resolved first, so `/tmp` and `/private/tmp` are the
    same place. The opt-out is recorded, never hidden.
    """
    environ = os.environ if environ is None else environ
    system = sys.platform if system is None else system
    resolved = os.path.realpath(path)
    for kind, directory in _directories(environ, gettempdir):
        if resolved != directory and not resolved.startswith(directory.rstrip("/") + "/"):
            continue
        name = Path(resolved).name or "state"
        suggested = str(Path(environ.get("HOME") or Path.home()) / ".local" / "state"
                        / "ledgislate" / name)
        cleaning = _cleaning(kind, directory, system)
        allowed = environ.get(OPT_OUT) == "1"
        return {
            "path": resolved, "directory": directory, "kind": kind, "cleaning": cleaning,
            "suggested": suggested, "allowed": allowed,
            "opt_out": f"{OPT_OUT}=1" if allowed else None,
            "warning": None if allowed else (
                f"state root {resolved} is inside {directory}, which the operating system "
                f"cleans automatically: {cleaning}. Files that are not read, such as old "
                f"history and lock files, can disappear first. Move it outside, for example "
                f"to {suggested}, or set {OPT_OUT}=1 to accept the risk. Nothing was changed."),
        }
    return None


__all__ = ["OPT_OUT", "temporary_root"]
