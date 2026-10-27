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


_ALGORITHMS = {"sha1": 40, "sha256": 64}


def _checked(identity: str) -> tuple[str, str]:
    algorithm, _, oid = identity.partition(":")
    if (_ALGORITHMS.get(algorithm) != len(oid)
            or any(c not in string.hexdigits.lower() for c in oid)):
        raise InvalidRequest(f"not a Git object identity: {identity!r}")
    return algorithm, oid


class BlobSession:
    """Read many blobs through one `git cat-file --batch` process (30.11).

    The same guarantees as one `cat-file` per question: replacement objects are
    ignored, nothing is fetched, no filter or monitor runs, the type and size
    are checked before the bytes are used, and the bytes are hashed again. A
    blob over the limit is read past and refused, so the session stays in step.
    The process starts with the first read; close the session when done.
    """

    def __init__(self, git_dir: str, *, git: str = "git"):
        self.git_dir, self.git, self.process = git_dir, git, None

    def _start(self):
        import subprocess
        from .discovery import git_environment
        self.process = subprocess.Popen(
            (self.git, "--no-replace-objects", "--git-dir", self.git_dir, "cat-file", "--batch"),
            cwd=self.git_dir, env=git_environment(None), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def read(self, identity: str, *, max_bytes: int) -> bytes | None:
        """The blob named by `identity`, or None if the object is absent."""
        algorithm, oid = _checked(identity)
        if self.process is None:
            self._start()
        self.process.stdin.write(oid.encode() + b"\n")
        self.process.stdin.flush()
        header = self.process.stdout.readline().rstrip(b"\n").split(b" ")
        if header[-1:] == [b"missing"] or len(header) != 3:
            return None
        kind, size = header[1].decode("ascii", "replace"), int(header[2])
        body = self._body(size, keep=kind == "blob" and size <= max_bytes)
        if kind != "blob":
            raise InvalidRequest(f"{identity} is a {kind}, not a blob")
        if size > max_bytes:
            raise InvalidRequest(f"{identity} is {size} bytes, over the {max_bytes}-byte limit")
        digest = hashlib.new(algorithm, b"blob %d\0" % len(body) + body).hexdigest()
        if digest != oid:
            raise InvalidRequest(f"Git returned other bytes for {identity}")
        return body

    def _body(self, size: int, *, keep: bool) -> bytes:
        pieces, remaining = [], size
        while remaining:
            piece = self.process.stdout.read(min(1 << 20, remaining))
            if not piece:
                raise InvalidRequest("Git ended an object early")
            remaining -= len(piece)
            if keep:
                pieces.append(piece)
        self.process.stdout.read(1)  # The newline after each body.
        return b"".join(pieces)

    def close(self) -> None:
        if self.process is not None:
            for stream in (self.process.stdin, self.process.stdout):
                try:
                    stream.close()
                except OSError:
                    pass
            self.process.kill()
            self.process.wait()
            self.process = None

    def __enter__(self) -> "BlobSession":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def read_blob(git_dir: str, identity: str, *, max_bytes: int, git: str = "git") -> bytes | None:
    """The blob named by `identity` (`sha1:…`/`sha256:…`), or None if the object is absent."""
    _checked(identity)
    with BlobSession(git_dir, git=git) as session:
        return session.read(identity, max_bytes=max_bytes)


__all__ = ["BlobSession", "read_blob"]
