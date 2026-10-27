"""Materialize a captured candidate into a private execution directory.

The only supported profile is `raw`: every file gets exactly the captured
bytes and mode, symbolic links get their captured target, and nothing else
runs - no checkout, no smudge or end-of-line filter, no hook and no download.
Content that `raw` cannot reproduce faithfully is refused, not approximated:
submodule gitlinks, Git LFS pointers, paths with filter or text-conversion
attributes, unavailable objects and paths that collide on the destination.
The receipt is built by reading back what was written, so it names the bytes a
check will actually see.
"""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from ledgislate.domain.candidates import GIT_BLOB_KINDS, CapturedCandidate, retained_git_blobs
from ledgislate.domain.errors import InvalidRequest, UnsupportedCapability
from ledgislate.storage.evidence import colliding
from ledgislate.storage.files import StateRoot

from ..git.discovery import run_git

PROFILE = "raw"
LFS_POINTER = b"version https://git-lfs.github.com/spec/v1"
_HASH = {"sha1": hashlib.sha1, "sha256": hashlib.sha256}


@dataclass(frozen=True, slots=True)
class Receipt:
    """What was materialized: candidate, profile, location and effective bytes."""

    candidate: str
    profile: str
    destination: str
    entries: tuple[tuple[bytes, str, str, str], ...]  # path, type, mode, sha256 of bytes


CHUNK = 1 << 20


class _GitBlobs:
    """One `git cat-file --batch` session, streaming a blob per request (30.10).

    Each request writes one object ID and reads that object's answer before
    the next is asked for, so requests and answers cannot fall out of step
    and Git never blocks on a full pipe; each body is read in bounded chunks.
    """

    def __init__(self, repository: Path, oids: list[str]):
        from ..git.discovery import git_environment
        self.process = subprocess.Popen(
            ("git", "cat-file", "--batch"), cwd=repository, env=git_environment(None),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def chunks(self, oid: str):
        self.process.stdin.write(oid.encode() + b"\n")
        self.process.stdin.flush()
        header = self.process.stdout.readline().decode().rstrip("\n")
        if not header or header.endswith(" missing"):
            raise UnsupportedCapability(f"object {oid} is unavailable; cannot materialize")
        name, kind, size = header.split(" ")
        if kind != "blob":
            raise UnsupportedCapability(f"object {oid} is a {kind}, not a blob")
        remaining = int(size)
        while remaining:
            piece = self.process.stdout.read(min(CHUNK, remaining))
            if not piece:
                raise UnsupportedCapability(f"object {oid} was truncated; cannot materialize")
            remaining -= len(piece)
            yield piece
        self.process.stdout.read(1)  # The newline after each body.

    def close(self) -> None:
        for stream in (self.process.stdin, self.process.stdout):
            try:
                stream.close()
            except OSError:
                pass
        self.process.kill()
        self.process.wait()


def _git_missing(repository: Path, oids: list[str]) -> None:
    """Refuse an unavailable blob before reading any bytes, as reading them all did."""
    if not oids:
        return
    listed = run_git(("cat-file", "--batch-check"), repository,
                     stdin=b"".join(oid.encode() + b"\n" for oid in oids)).stdout
    for oid, row in zip(oids, listed.decode().splitlines()):
        if row.endswith(" missing"):
            raise UnsupportedCapability(f"object {oid} is unavailable; cannot materialize")
        if row.split(" ")[1] != "blob":
            raise UnsupportedCapability(f"object {oid} is a {row.split(' ')[1]}, not a blob")


def _file_chunks(path: Path):
    with open(path, "rb") as stream:
        while piece := stream.read(CHUNK):
            yield piece


def _attributes(paths: list[bytes], attributes: dict[bytes, bytes], *,
                temporary_parent: Path) -> dict[bytes, str]:
    """Evaluate only verified captured attributes using Git's native grammar.

    The original worktree, index and configuration may have changed since the
    candidate was captured. A separate empty Git repository supplies attribute
    parsing and macro/precedence semantics without borrowing any of those inputs.
    No candidate tree object needs to exist in the original repository.
    """
    if not paths:
        return {}
    executable = shutil.which("git")
    if executable is None:
        raise UnsupportedCapability("Git executable is unavailable for captured attribute evaluation")
    environment = {"PATH": os.defpath, "LC_ALL": "C", "GIT_CONFIG_GLOBAL": os.devnull,
                   "GIT_CONFIG_NOSYSTEM": "1", "GIT_ATTR_NOSYSTEM": "1",
                   "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"}
    with tempfile.TemporaryDirectory(prefix="ledgislate-attributes-",
                                     dir=temporary_parent) as directory:
        root = Path(directory)

        def git(arguments: tuple[str, ...], data: bytes = b"") -> bytes:
            try:
                result = subprocess.run((executable, "-c", f"core.attributesFile={os.devnull}",
                                         *arguments), cwd=root, env=environment,
                                        input=data, capture_output=True, timeout=30, check=False)
            except (OSError, subprocess.TimeoutExpired) as error:
                raise UnsupportedCapability(f"cannot evaluate captured Git attributes: {error}") from None
            if result.returncode != 0:
                reason = result.stderr.decode("utf-8", "backslashreplace").strip()
                raise UnsupportedCapability(f"cannot evaluate captured Git attributes: {reason}")
            return result.stdout

        git(("init", "--quiet", "--template=", "."))
        for path, data in attributes.items():
            if any(part.lower() == b".git" for part in path.split(b"/")):
                raise UnsupportedCapability("captured attributes overlap reserved Git metadata")
            target = os.path.join(os.fsencode(root), path)
            os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
            descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(data)
        raw = git(("check-attr", "-z", "--stdin", "filter", "text", "eol",
                   "working-tree-encoding", "ident"), b"\0".join(paths) + b"\0")
    fields = raw.split(b"\0")
    if fields[-1] != b"" or (len(fields) - 1) % 3:
        raise UnsupportedCapability("Git returned an invalid captured attribute report")
    found = {}
    for index in range(0, len(fields) - 2, 3):
        path, name, value = fields[index:index + 3]
        if value not in (b"unspecified", b"unset"):
            found.setdefault(path, f"{name.decode()}={value.decode('utf-8', 'backslashreplace')}")
    return found


def _sources(candidate: CapturedCandidate, store: StateRoot | None,
             repository: Path | None):
    """Check every source is present, then return a reader of each entry's chunks.

    Presence is checked for every entry before any byte is read, so the same
    refusal comes first as when all content was read up front. Bytes are then
    streamed one object at a time (30.10).
    """
    entries = [e for e in candidate.inventory.entries if e.type in ("file", "symlink")]
    gitlinks = [e.path for e in candidate.inventory.entries if e.type == "gitlink"]
    if gitlinks:
        raise UnsupportedCapability("submodule content is not available to materialize: "
                                    + ", ".join(os.fsdecode(p) for p in gitlinks))
    if candidate.kind in GIT_BLOB_KINDS:
        if "owned_git_blobs" in dict(candidate.provenance.facts):
            if store is None:
                raise UnsupportedCapability("retained commit blobs need their owning state root")
            owned = dict(retained_git_blobs(candidate))
            for entry in entries:
                digest = owned[entry.identity]
                if not (store.path / "objects" / digest.algorithm / digest.hex).exists():
                    raise UnsupportedCapability(f"retained commit blob {digest} is unavailable")

            def owned_chunks(entry):
                from ledgislate.storage.representations import iter_object
                digest = owned[entry.identity]
                # Loose or packed, verified against the owned digest as it streams.
                return iter_object(store, digest)
            return owned_chunks, None
        if repository is None:
            raise InvalidRequest(f"a {candidate.kind} candidate is materialized from its "
                                 "repository or its retained blobs")
        oids = [e.identity.split(":", 1)[1] for e in entries]
        _git_missing(repository, sorted(set(oids)))
        session = _GitBlobs(repository, oids)
        return (lambda entry: session.chunks(entry.identity.split(":", 1)[1])), session
    if store is None:
        raise UnsupportedCapability(
            f"{candidate.kind} content was observed, not retained; capture it with a store")
    for entry in entries:
        algorithm, digest = entry.identity.split(":", 1)
        if not (store.path / "objects" / algorithm / digest).exists():
            raise UnsupportedCapability(f"content of {os.fsdecode(entry.path)} is unavailable")
    return (lambda entry: _file_chunks(store.path / "objects" / entry.identity.replace(":", "/", 1))), None


def _hasher(candidate: CapturedCandidate, size: int):
    """The identity hash of `size` bytes, fed incrementally (30.10)."""
    algorithm = candidate.inventory.entries[0].identity.split(":", 1)[0] if \
        candidate.inventory.entries else "sha256"
    if candidate.kind in GIT_BLOB_KINDS:
        hasher = _HASH[algorithm]()
        hasher.update(b"blob %d\0" % size)
        return algorithm, hasher
    return "sha256", hashlib.sha256()


def _write(target: bytes, chunks, mode: int) -> None:
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(descriptor, "wb") as stream:
        for piece in chunks:
            stream.write(piece)


def _verify(candidate: CapturedCandidate, entry, target: bytes) -> str:
    """Check a staged file's identity and return the SHA-256 of its bytes.

    One streamed read of what was written: the LFS pointer check, the
    captured identity and the receipt digest all come from it.
    """
    size = os.lstat(target).st_size
    _, identity = _hasher(candidate, size)
    receipt = hashlib.sha256()
    first = True
    with open(target, "rb") as stream:
        while piece := stream.read(CHUNK):
            if first and entry.type == "file" and piece.startswith(LFS_POINTER):
                raise UnsupportedCapability(
                    f"{os.fsdecode(entry.path)} is a Git LFS pointer; its content is not available")
            first = False
            identity.update(piece)
            receipt.update(piece)
    algorithm = entry.identity.split(":", 1)[0]
    if f"{algorithm}:{identity.hexdigest()}" != entry.identity:
        raise UnsupportedCapability(f"content of {os.fsdecode(entry.path)} does not match its identity")
    return "sha256:" + receipt.hexdigest()


def _stage(candidate: CapturedCandidate, staging: Path, chunks_of) -> list:
    root = os.fsencode(staging)
    written: dict[str, bytes] = {}  # Identity -> a file already holding its bytes.
    digests: dict[bytes, str] = {}
    for entry in candidate.inventory.entries:
        if entry.type not in ("file", "symlink"):
            continue
        target = os.path.join(root, entry.path)
        os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
        mode = 0o700 if entry.mode == "100755" else 0o600
        if entry.type == "symlink":
            data = b"".join(chunks_of(entry))  # A link target: small by nature.
            _, identity = _hasher(candidate, len(data))
            identity.update(data)
            if f"{entry.identity.split(':', 1)[0]}:{identity.hexdigest()}" != entry.identity:
                raise UnsupportedCapability(
                    f"content of {os.fsdecode(entry.path)} does not match its identity")
            os.symlink(data, target)
            continue
        if written.get(entry.identity):
            # The same blob for another path: copy what is already verified.
            _write(target, _file_chunks(written[entry.identity]), mode)
        else:
            _write(target, chunks_of(entry), mode)
        digests[entry.path] = _verify(candidate, entry, target)
        written[entry.identity] = target
    if candidate.kind in GIT_BLOB_KINDS:
        paths = [entry.path for entry in candidate.inventory.entries if entry.type == "file"]
        attributes = {path: b"".join(_file_chunks(os.path.join(root, path))) for path in paths
                      if path.rsplit(b"/", 1)[-1] == b".gitattributes"}
        conflicting = _attributes(paths, attributes, temporary_parent=staging.parent)
        if conflicting:
            path, attribute = sorted(conflicting.items())[0]
            raise UnsupportedCapability(
                f"{os.fsdecode(path)} has captured attribute {attribute}; the raw profile cannot "
                "apply filters or text conversion")
    rows = []
    for entry in candidate.inventory.entries:
        if entry.type == "absent":
            if os.path.lexists(os.path.join(root, entry.path)):
                raise UnsupportedCapability(f"{os.fsdecode(entry.path)} should be absent")
            continue
        if entry.type not in ("file", "symlink"):
            continue
        target = os.path.join(root, entry.path)
        if entry.type == "symlink":
            written_target = os.readlink(target)
            mode, digest = "120000", "sha256:" + hashlib.sha256(written_target).hexdigest()
        else:
            mode = "100755" if os.stat(target).st_mode & 0o100 else "100644"
            digest = digests[entry.path]
        if mode != entry.mode:
            raise UnsupportedCapability(f"{os.fsdecode(entry.path)} did not materialize exactly")
        rows.append((entry.path, entry.type, mode, digest))
    return rows


def materialize(candidate: CapturedCandidate, destination: object, *,
                store: StateRoot | None = None, repository: object = None,
                profile: str = PROFILE) -> Receipt:
    """Write a candidate into a new private directory and return its receipt."""
    if not isinstance(candidate, CapturedCandidate):
        raise InvalidRequest("materialization needs a captured candidate")
    if profile != PROFILE:
        raise UnsupportedCapability(f"unknown materialization profile: {profile!r}")
    if not candidate.inventory.complete:
        raise UnsupportedCapability("an incomplete candidate cannot be materialized faithfully")
    if not isinstance(destination, (str, Path)) or not Path(destination).is_absolute():
        raise InvalidRequest("the destination is an absolute path")
    destination = Path(destination)
    worktree = dict(candidate.provenance.facts).get("worktree") or (
        str(Path(repository).resolve()) if repository is not None else None)
    resolved = destination.parent.resolve() / destination.name
    if worktree and (resolved == Path(worktree) or Path(worktree) in resolved.parents):
        raise InvalidRequest("materialization never writes into the source checkout")
    repository = None if repository is None else Path(repository)
    clashes = colliding(tuple(e.path for e in candidate.inventory.entries if e.type != "absent"))
    if clashes:
        raise UnsupportedCapability("paths collide on a case- or normalization-insensitive "
                                    "destination: " + ", ".join(os.fsdecode(p) for p in clashes[0]))
    # Each object is streamed into a private staging directory beside the
    # destination, checked there, and the directory becomes the destination only
    # after every check passed (30.10): memory stays bounded by one chunk, and a
    # refused candidate publishes no destination.
    chunks_of, session = _sources(candidate, store, repository)
    try:
        os.mkdir(destination, 0o700)  # Claimed, as before: an existing one is refused.
        try:
            staging = Path(tempfile.mkdtemp(prefix=".ledgislate-materialize-",
                                            dir=resolved.parent))
            try:
                rows = _stage(candidate, staging, chunks_of)
                os.rename(staging, destination)  # Replaces only the empty claim.
            except BaseException:
                shutil.rmtree(staging, ignore_errors=True)
                raise
        except BaseException:
            shutil.rmtree(destination, ignore_errors=True)
            raise
    finally:
        if session is not None:
            session.close()
    return Receipt(str(candidate.id), profile, str(destination), tuple(rows))
