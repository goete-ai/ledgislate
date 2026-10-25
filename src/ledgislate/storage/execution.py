"""Bounded, partial-capable output evidence for the explicit process runner.

Unlike ordinary attachment capture, a stopped process stream may retain a
useful prefix. The returned domain value distinguishes the bytes made durable
from the bytes observed and never labels a failed or interrupted capture as
complete. Neither streaming nor publication acquires the ledger writer lock.
"""

import errno
import hashlib
import os

from ledgislate.domain.errors import (Conflict, IntegrityFailure, InvalidRequest,
                                      LedgislateError)
from ledgislate.domain.executions import OutputCapture
from ledgislate.domain.identity import ObjectID, TypedID, canonical_json

from .evidence import Captured, _check, _record_path, open_temporary
from .files import FileOps, StateRoot, _OS, _open_same, sync_directory
from .publication import _object_path


CHUNK = 1 << 16
_RESERVED_FACTS = frozenset({"stream", "encoding", "observed_bytes", "eof", "complete",
                              "truncated", "interrupted", "error"})


def _diagnostic(error: BaseException) -> str:
    """Exception text is diagnostic data, including undecodable path names."""
    return f"{type(error).__name__}: {error}".encode(
        "utf-8", "backslashreplace").decode("utf-8").replace("\0", "\\0")


class ExecutionOutput:
    """One separate stdout/stderr capture, streamed to a private spool file.

    ``feed`` counts every observed byte, but after a quota or write failure it
    discards subsequent bytes. The supervising runner must stop the process on
    ``failed``; accepting further data permits bounded cleanup drains. ``finish``
    attempts to publish the exact prefix even after an earlier write failure.
    A durability/publication failure returns no claimed capture or object.

    Both spool and metadata temporary files live beneath ``objects/``. Other
    writers may publish while the command runs, and their abandoned-writer
    sweep must not remove an active, unlocked evidence capture.
    """

    def __init__(self, root: StateRoot, capture: TypedID, stream: str, *, limit: int,
                 facts: tuple[tuple[str, str], ...] = (), ops: FileOps = _OS):
        if not isinstance(root, StateRoot):
            raise InvalidRequest("execution output requires an admitted state root")
        if not isinstance(capture, TypedID) or capture.kind != "capture":
            raise InvalidRequest("execution output needs a capture ID")
        if stream not in ("stdout", "stderr"):
            raise InvalidRequest("execution output names stdout or stderr")
        if type(limit) is not int or limit < 0:
            raise InvalidRequest("an output limit is a nonnegative integer")
        if (not isinstance(facts, tuple) or any(not isinstance(pair, tuple)
                or len(pair) != 2 or any(not isinstance(part, str) or not part
                    or "\0" in part for part in pair) for pair in facts)):
            raise InvalidRequest("output facts are immutable nonblank text pairs")
        if len({key for key, _ in facts}) != len(facts):
            raise InvalidRequest("output facts contain duplicate keys")
        if {key for key, _ in facts} & _RESERVED_FACTS:
            raise InvalidRequest("output facts cannot override capture observations")
        try:
            canonical_json(facts)
        except (UnicodeEncodeError, ValueError):
            raise InvalidRequest("output facts must be valid Unicode") from None
        self.root, self.capture, self.stream = root, capture, stream
        self.limit, self.facts, self.ops = limit, tuple(sorted(facts)), ops
        self.size = 0
        self.observed_bytes = 0
        self.truncated = False
        self.error: str | None = None
        self._failure_reason: str | None = None
        self._digest = hashlib.sha256()
        self._descriptor: int | None = None
        # Assigned when opened: each attempt has its own temporaries (29.01).
        self._temporary = self._metadata_temporary = None
        self._owns_temporary = False
        self._owns_metadata_temporary = False
        self._result: OutputCapture | None = None
        self._abandoned = False
        try:
            _check(root, capture, limit, True, ops)
            self._temporary, self._descriptor = open_temporary(
                root.path / "objects" / "sha256", f"execution-{capture.value}-{stream}", ops)
            self._metadata_temporary = self._temporary.with_name(
                self._temporary.name + "-metadata")
            self._owns_temporary = True
        except (OSError, LedgislateError) as error:
            self._fail(f"cannot open {stream} output evidence: {_diagnostic(error)}")

    @property
    def failed(self) -> bool:
        return self._failure_reason is not None

    @property
    def failure_reason(self) -> str | None:
        return self._failure_reason

    def _fail(self, message: str, reason: str = "output_error") -> None:
        if self._failure_reason is None:
            self._failure_reason = reason
        self.error = message if self.error is None else self.error + "; " + message

    def feed(self, data: bytes) -> None:
        """Retain at most the quota, in bounded writes, while counting input."""
        if not isinstance(data, bytes):
            raise InvalidRequest("process output must be exact bytes")
        if self._result is not None or self._abandoned:
            raise InvalidRequest("a closed execution output cannot accept more bytes")
        self.observed_bytes += len(data)
        if not data:
            return
        if self.failed:
            self.truncated = True
            return
        remaining = self.limit - self.size
        view = memoryview(data)[:remaining]
        try:
            while view:
                chunk = view[:CHUNK]
                written = self.ops.write(self._descriptor, chunk)
                if type(written) is not int or written <= 0 or written > len(chunk):
                    raise OSError(errno.EIO, "output write made invalid progress")
                self._digest.update(chunk[:written])
                self.size += written
                view = view[written:]
        except OSError as error:
            self.truncated = True
            self._fail(f"cannot write {self.stream} output evidence: {_diagnostic(error)}")
            return
        if len(data) > remaining:
            self.truncated = True
            self._fail(f"{self.stream} output exceeded its {self.limit}-byte limit",
                       "output_limit")

    def _verify_existing(self, identity: ObjectID) -> None:
        """Verify a deduplicated object without reading the log into memory."""
        descriptor, before = _open_same(_object_path(self.root, identity), os.O_RDONLY,
                                         self.ops, "read existing execution output")
        try:
            digest, size = hashlib.sha256(), 0
            while True:
                chunk = self.ops.read(descriptor, CHUNK)
                if not isinstance(chunk, bytes):
                    raise OSError(errno.EIO, "object read did not return bytes")
                if not chunk:
                    break
                size += len(chunk)
                if size > self.size:
                    raise IntegrityFailure("existing output object has unexpected size")
                digest.update(chunk)
            after = self.ops.fstat(descriptor)
            if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns,
                  before.st_ctime_ns) !=
                    (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns,
                     after.st_ctime_ns) or size != self.size
                    or digest.hexdigest() != identity.hex):
                raise IntegrityFailure("existing output object is changed or corrupt")
        finally:
            self.ops.close(descriptor)

    def _publish_metadata(self, record: Captured) -> None:
        descriptor = self.ops.open(self._metadata_temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        self._owns_metadata_temporary = True
        try:
            view = memoryview(canonical_json(record.encoded()))
            while view:
                chunk = view[:CHUNK]
                written = self.ops.write(descriptor, chunk)
                if type(written) is not int or written <= 0 or written > len(chunk):
                    raise OSError(errno.EIO, "output metadata write made invalid progress")
                view = view[written:]
            self.ops.sync_file(descriptor)
        finally:
            self.ops.close(descriptor)
        try:
            self.ops.link(self._metadata_temporary, _record_path(self.root, self.capture))
        except FileExistsError:
            raise Conflict("execution output capture identity is already published") from None
        sync_directory(self.root.path / "staging", ops=self.ops)

    def _cleanup(self) -> None:
        if self._descriptor is not None:
            descriptor, self._descriptor = self._descriptor, None
            try:
                self.ops.close(descriptor)
            except OSError as error:
                self._fail(f"cannot close {self.stream} output evidence: {_diagnostic(error)}")
        for attribute, path in (("_owns_temporary", self._temporary),
                                ("_owns_metadata_temporary", self._metadata_temporary)):
            if not getattr(self, attribute):
                continue
            try:
                self.ops.unlink(path)
            except FileNotFoundError:
                setattr(self, attribute, False)
            except OSError as error:
                self._fail(f"cannot remove {self.stream} output temporary: {_diagnostic(error)}")
            else:
                setattr(self, attribute, False)

    def finish(self, *, eof: bool, interrupted: bool) -> OutputCapture:
        """Publish the exact retained prefix and freeze its completeness facts."""
        if type(eof) is not bool or type(interrupted) is not bool:
            raise InvalidRequest("output EOF and interruption observations must be booleans")
        if self._result is not None:
            return self._result
        self.truncated = self.truncated or not eof or self.observed_bytes > self.size
        if not eof and self.error is None:
            self.error = f"{self.stream} output ended without observed EOF"
        if interrupted and self.error is None:
            self.error = f"{self.stream} output observation was interrupted"
        identity = None
        published = False
        if self._descriptor is not None and not self._abandoned:
            try:
                self.ops.sync_file(self._descriptor)
                identity = ObjectID("sha256", self._digest.hexdigest())
                # Linked while the locked descriptor is open, so reclamation
                # cannot remove the temporary first (29.01).
                try:
                    self.ops.link(self._temporary, _object_path(self.root, identity))
                except FileExistsError:
                    self._verify_existing(identity)
                descriptor, self._descriptor = self._descriptor, None
                self.ops.close(descriptor)
                sync_directory(_object_path(self.root, identity).parent, ops=self.ops)
                complete = eof and not interrupted and not self.truncated and self.error is None
                observations = (("stream", self.stream), ("encoding", "binary"),
                    ("observed_bytes", str(self.observed_bytes)), ("eof", str(eof).lower()),
                    ("complete", str(complete).lower()), ("truncated", str(self.truncated).lower()),
                    ("interrupted", str(interrupted).lower()))
                if self.error is not None:
                    observations += (("error", self.error),)
                self._publish_metadata(Captured(self.capture, "file", identity, self.size,
                                                  tuple(sorted(self.facts + observations))))
                published = True
            except (OSError, LedgislateError) as error:
                self._fail(f"cannot publish {self.stream} output evidence: {_diagnostic(error)}")
        previous_error = self.error
        self._cleanup()
        if previous_error != self.error:
            # A final cleanup error must remain visible, even when a capture
            # name was linked before that error. Do not promise its publication.
            published = False
        size = self.size if published else 0
        self.truncated = self.truncated or self.observed_bytes > size
        complete = bool(published and eof and not interrupted and not self.truncated
                        and self.error is None)
        self._result = OutputCapture(
            stream=self.stream, capture_id=str(self.capture) if published else None,
            object_id=str(identity) if published else None, size=size,
            observed_bytes=self.observed_bytes, eof=eof, complete=complete,
            truncated=self.truncated, interrupted=interrupted, error=self.error)
        return self._result

    def close(self) -> None:
        """Release an unfinished capture without publishing invented evidence."""
        if self._result is None and not self._abandoned:
            self._abandoned = True
            self._fail(f"{self.stream} output capture was closed before finalization")
        self._cleanup()
