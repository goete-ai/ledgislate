"""Read one blob by its recorded object ID, running no repository program (23.03).

`cat-file blob` returns stored object bytes: no clean/smudge filter, textconv,
hook or file-system monitor runs, replacement objects are ignored and missing
objects are never fetched. The size is checked before the bytes are read, and
the bytes are hashed again so a reply can never stand in for another object.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import string

from ledgislate.domain.errors import InvalidRequest

from .discovery import run_git

_ALGORITHMS = {"sha1": 40, "sha256": 64}


def read_blob(git_dir: str, identity: str, *, max_bytes: int, git: str = "git") -> bytes | None:
    """The blob named by `identity` (`sha1:…`/`sha256:…`), or None if the object is absent."""
    algorithm, _, oid = identity.partition(":")
    if (_ALGORITHMS.get(algorithm) != len(oid)
            or any(c not in string.hexdigits.lower() for c in oid)):
        raise InvalidRequest(f"not a Git object identity: {identity!r}")
    base = ("--no-replace-objects", "--git-dir", git_dir, "cat-file")
    where = Path(git_dir)
    kind = run_git(base + ("-t", oid), where, git=git, check=False)
    if kind.returncode != 0:
        return None
    if kind.stdout.strip() != b"blob":
        raise InvalidRequest(f"{identity} is a {kind.stdout.strip().decode('ascii', 'replace')}, "
                             "not a blob")
    size = int(run_git(base + ("-s", oid), where, git=git).stdout.strip())
    if size > max_bytes:
        raise InvalidRequest(f"{identity} is {size} bytes, over the {max_bytes}-byte limit")
    data = run_git(base + ("blob", oid), where, git=git).stdout
    digest = hashlib.new(algorithm, b"blob %d\0" % len(data) + data).hexdigest()
    if digest != oid:
        raise InvalidRequest(f"Git returned other bytes for {identity}")
    return data


__all__ = ["read_blob"]
