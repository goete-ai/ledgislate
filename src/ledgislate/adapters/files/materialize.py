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
from ledgislate.domain.identity import verify_bytes
from ledgislate.storage.evidence import colliding
from ledgislate.storage.files import StateRoot, read_regular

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


def _git_blobs(repository: Path, oids: list[str]) -> dict[str, bytes]:
    """Read blobs with `git cat-file --batch`; a missing object is refused."""
    if not oids:
        return {}
    raw = run_git(("cat-file", "--batch"), repository,
                  stdin=b"".join(oid.encode() + b"\n" for oid in oids)).stdout
    blobs, position = {}, 0
    for oid in oids:
        end = raw.index(b"\n", position)
        header = raw[position:end].decode()
        position = end + 1
        if header.endswith(" missing"):
            raise UnsupportedCapability(f"object {oid} is unavailable; cannot materialize")
        name, kind, size = header.split(" ")
        if kind != "blob":
            raise UnsupportedCapability(f"object {oid} is a {kind}, not a blob")
        blobs[name] = raw[position:position + int(size)]
        position += int(size) + 1
    return blobs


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


def _source(candidate: CapturedCandidate, store: StateRoot | None, repository: Path | None
            ) -> dict[bytes, bytes]:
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
            data = {}
            for entry in entries:
                digest = owned[entry.identity]
                path = store.path / "objects" / digest.algorithm / digest.hex
                if not path.exists():
                    raise UnsupportedCapability(f"retained commit blob {digest} is unavailable")
                body = read_regular(path)
                verify_bytes(digest, body)
                data[entry.path] = body
            return data
        if repository is None:
            raise InvalidRequest(f"a {candidate.kind} candidate is materialized from its "
                                 "repository or its retained blobs")
        blobs = _git_blobs(repository, sorted({e.identity.split(":", 1)[1] for e in entries}))
        return {e.path: blobs[e.identity.split(":", 1)[1]] for e in entries}
    if store is None:
        raise UnsupportedCapability(
            f"{candidate.kind} content was observed, not retained; capture it with a store")
    data = {}
    for entry in entries:
        algorithm, digest = entry.identity.split(":", 1)
        path = store.path / "objects" / algorithm / digest
        if not path.exists():
            raise UnsupportedCapability(f"content of {os.fsdecode(entry.path)} is unavailable")
        data[entry.path] = read_regular(path)
    return data


def _object_id(candidate: CapturedCandidate, data: bytes) -> str:
    algorithm = candidate.inventory.entries[0].identity.split(":", 1)[0] if \
        candidate.inventory.entries else "sha256"
    if candidate.kind in GIT_BLOB_KINDS:
        return f"{algorithm}:" + _HASH[algorithm](b"blob %d\0" % len(data) + data).hexdigest()
    return "sha256:" + hashlib.sha256(data).hexdigest()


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
    content = _source(candidate, store, repository)
    by_path = {e.path: e for e in candidate.inventory.entries}  # Once, not per path (30.03).
    for path, data in content.items():
        entry = by_path[path]
        if entry.type == "file" and data.startswith(LFS_POINTER):
            raise UnsupportedCapability(
                f"{os.fsdecode(path)} is a Git LFS pointer; its content is not available")
        if _object_id(candidate, data) != entry.identity:
            raise UnsupportedCapability(f"content of {os.fsdecode(path)} does not match its identity")
    if candidate.kind in GIT_BLOB_KINDS:
        paths = [entry.path for entry in candidate.inventory.entries if entry.type == "file"]
        attributes = {path: content[path] for path in paths
                      if path.rsplit(b"/", 1)[-1] == b".gitattributes"}
        conflicting = _attributes(paths, attributes, temporary_parent=resolved.parent)
        if conflicting:
            path, attribute = sorted(conflicting.items())[0]
            raise UnsupportedCapability(
                f"{os.fsdecode(path)} has captured attribute {attribute}; the raw profile cannot "
                "apply filters or text conversion")
    os.mkdir(destination, 0o700)
    root = os.fsencode(destination)
    for entry in candidate.inventory.entries:
        if entry.type == "absent":
            continue
        target = os.path.join(root, entry.path)
        os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
        if entry.type == "symlink":
            os.symlink(content[entry.path], target)
        else:
            descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o700 if entry.mode == "100755" else 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(content[entry.path])
    rows = []
    for entry in candidate.inventory.entries:
        if entry.type == "absent":
            if os.path.lexists(os.path.join(root, entry.path)):
                raise UnsupportedCapability(f"{os.fsdecode(entry.path)} should be absent")
            continue
        target = os.path.join(root, entry.path)
        if entry.type == "symlink":
            written = os.readlink(target)
            mode = "120000"
        else:
            with open(target, "rb") as stream:
                written = stream.read()
            mode = "100755" if os.stat(target).st_mode & 0o100 else "100644"
        if written != content[entry.path] or mode != entry.mode:
            raise UnsupportedCapability(f"{os.fsdecode(entry.path)} did not materialize exactly")
        rows.append((entry.path, entry.type, mode, "sha256:" + hashlib.sha256(written).hexdigest()))
    return Receipt(str(candidate.id), profile, str(destination), tuple(rows))
