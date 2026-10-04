"""Explicit-path, single-file publication of validated authored catalogues.

This adapter preserves bytes outside the proposed edit and ordinary permission
bits. It is intended for a cooperating author, not concurrent compare-and-swap
or a durable ledger transaction. It refuses symlinks, multiply linked files,
special permission bits and detected extended attributes. ACLs not exposed as
extended attributes are outside this adapter's supported file contract.
"""

from dataclasses import dataclass
import errno
import os
from pathlib import Path
import stat
import tempfile

from ledgislate.domain.catalogue import Catalogue, parse_catalogue
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import digest_bytes
from ledgislate.services.authoring import Proposal, validate_catalogue
from ledgislate.services.catalogue import CatalogueEdit


@dataclass(frozen=True, slots=True)
class FileIdentity:
    """Identity and modification preconditions captured with the file's bytes."""

    device: int
    inode: int
    size: int
    modified_ns: int
    changed_ns: int
    owner: int
    group: int


@dataclass(frozen=True, slots=True)
class CatalogueFile:
    path: Path
    document: Catalogue
    mode: int
    identity: FileIdentity


def _identity(info: os.stat_result) -> FileIdentity:
    return FileIdentity(info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
                        info.st_ctime_ns, info.st_uid, info.st_gid)


def _supported(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode):
        raise InvalidRequest("A catalogue must be an ordinary regular file, not a symlink or special file")
    if info.st_nlink != 1:
        raise InvalidRequest("A catalogue file must have exactly one hard link")
    if stat.S_IMODE(info.st_mode) & ~0o777:
        raise InvalidRequest("Special catalogue permission bits are unsupported")


def _check_attributes(descriptor: int) -> None:
    if not hasattr(os, "listxattr"):
        return
    try:
        attributes = os.listxattr(descriptor)
    except OSError as error:
        if error.errno in {errno.ENOTSUP, errno.EOPNOTSUPP}:
            return  # This filesystem cannot store extended attributes.
        raise
    if attributes:
        raise InvalidRequest("Catalogue files with extended attributes are unsupported")


def _read_file(path: Path) -> tuple[bytes, os.stat_result]:
    """Read one stable regular file without following a terminal symlink."""
    initial = path.lstat()
    _supported(initial)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(path, flags)
    try:
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = -1  # The stream owns and closes the descriptor.
            before = os.fstat(stream.fileno())
            _supported(before)
            if _identity(before) != _identity(initial) or before.st_mode != initial.st_mode:
                raise Conflict("The catalogue changed while it was being opened")
            _check_attributes(stream.fileno())
            source = stream.read()
            after = os.fstat(stream.fileno())
            current = path.lstat()
            _supported(current)
            if (_identity(before) != _identity(after)
                    or _identity(after) != _identity(current)
                    or before.st_mode != after.st_mode or after.st_mode != current.st_mode):
                raise Conflict("The catalogue changed while it was being read")
    finally:
        if descriptor != -1:
            os.close(descriptor)
    return source, after


def read_catalogue(path: str | os.PathLike[str]) -> CatalogueFile:
    """Capture an explicit existing path; no catalogue discovery is performed."""
    try:
        selected = Path(path).absolute()
        source, info = _read_file(selected)
    except (OSError, TypeError, ValueError) as error:
        raise InvalidRequest(f"Cannot read catalogue file: {error}") from error
    return CatalogueFile(selected, parse_catalogue(source), stat.S_IMODE(info.st_mode),
                         _identity(info))


def _assert_current(snapshot: CatalogueFile) -> None:
    try:
        source, info = _read_file(snapshot.path)
    except (OSError, InvalidRequest) as error:
        raise Conflict(f"The captured catalogue is no longer available unchanged: {error}") from error
    if (source != snapshot.document.source or stat.S_IMODE(info.st_mode) != snapshot.mode
            or _identity(info) != snapshot.identity):
        raise Conflict("The catalogue bytes, permissions or identity changed after capture")


def write_catalogue(snapshot: CatalogueFile, edit: CatalogueEdit) -> CatalogueFile:
    """Publish a fully validated edit with stale-input checks and atomic replace.

    Invalid proposals and detected conflicts create no replacement; a no-op
    leaves the existing inode, mode and modification time alone. The second
    precondition check narrows, but cannot eliminate, the race before replace.
    Failures after replace can report that publication already occurred.
    """
    if not isinstance(snapshot, CatalogueFile) or not isinstance(edit, CatalogueEdit):
        raise InvalidRequest("A captured catalogue file and a catalogue edit are required")
    if (not isinstance(snapshot.path, Path) or not snapshot.path.is_absolute()
            or not isinstance(snapshot.identity, FileIdentity)
            or not isinstance(snapshot.document, Catalogue)
            or not isinstance(edit.before, Catalogue) or not isinstance(edit.after, Catalogue)):
        raise InvalidRequest("The catalogue capture or edit is malformed")
    # Revalidate bytes even for a manually constructed CatalogueEdit. Nothing
    # has been opened for writing when either complete document is rejected.
    before = parse_catalogue(edit.before.source)
    after = parse_catalogue(edit.after.source)
    if before.source != snapshot.document.source:
        raise Conflict("The proposed edit was based on a different catalogue")
    _assert_current(snapshot)
    if after.source == before.source:
        return CatalogueFile(snapshot.path, before, snapshot.mode, snapshot.identity)

    temporary: Path | None = None
    descriptor = -1
    committed = False
    try:
        descriptor, name = tempfile.mkstemp(prefix=f".{snapshot.path.name}.",
                                            suffix=".tmp", dir=snapshot.path.parent)
        temporary = Path(name)
        with os.fdopen(descriptor, "wb") as stream:
            descriptor = -1
            stream.write(after.source)
            stream.flush()
            current = os.fstat(stream.fileno())
            if (current.st_uid, current.st_gid) != (snapshot.identity.owner, snapshot.identity.group):
                if not hasattr(os, "fchown"):
                    raise InvalidRequest("Catalogue ownership cannot be preserved on this platform")
                os.fchown(stream.fileno(), snapshot.identity.owner, snapshot.identity.group)
            if hasattr(os, "fchmod"):
                os.fchmod(stream.fileno(), snapshot.mode)
            else:
                os.chmod(temporary, snapshot.mode)
            prepared = os.fstat(stream.fileno())
            if (stat.S_IMODE(prepared.st_mode) != snapshot.mode
                    or (prepared.st_uid, prepared.st_gid)
                    != (snapshot.identity.owner, snapshot.identity.group)):
                raise InvalidRequest("Catalogue permissions or ownership could not be preserved")
            _check_attributes(stream.fileno())
            os.fsync(stream.fileno())
            _assert_current(snapshot)
            os.replace(temporary, snapshot.path)
            temporary = None
            committed = True
            result = os.fstat(stream.fileno())
        return CatalogueFile(snapshot.path, after, stat.S_IMODE(result.st_mode), _identity(result))
    except OSError as error:
        state = "Replacement occurred but finalization failed" if committed else "Cannot publish catalogue file"
        raise InvalidRequest(f"{state}: {error}") from error
    finally:
        if descriptor != -1:
            os.close(descriptor)
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_proposal(snapshot: CatalogueFile, proposal: Proposal) -> CatalogueFile:
    """Publish a whole authoring proposal, or write nothing.

    The proposal must be based on exactly the captured bytes and its complete
    result is validated again, including every reference, before any temporary
    file is created. Publishing a catalogue file does not refresh the policy of
    any existing qualification.
    """
    if not isinstance(snapshot, CatalogueFile) or not isinstance(proposal, Proposal):
        raise InvalidRequest("A captured catalogue file and a proposal are required")
    if proposal.base != digest_bytes(snapshot.document.source):
        raise Conflict("The proposal was based on a different catalogue revision")
    after = parse_catalogue(proposal.after.source)
    if (proposal.before.source != snapshot.document.source
            or digest_bytes(after.source) != proposal.result):
        raise InvalidRequest("The proposal does not match its recorded revisions")
    validate_catalogue(after)
    return write_catalogue(snapshot, CatalogueEdit(proposal.before, after))
