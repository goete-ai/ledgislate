"""Input preparation for explicit execution, without running project code.

Private runs use the existing raw materializer. Workspace runs reobserve the
captured coverage at the original source root; they never convert an observation
into an immutable execution. All filesystem and Git work stays outside ledger
publication callbacks.
"""

import os
from pathlib import Path
import shutil

from ledgislate.domain.candidates import CapturedCandidate, Inventory, InventoryEntry
from ledgislate.domain.errors import InvalidRequest, UnsupportedCapability
from ledgislate.domain.executions import ExecutionInputs
from ledgislate.storage.files import StateRoot, read_regular

from ..git.discovery import discover, run_git
from .materialize import materialize
from .workspace import capture_workspace, observe


def _absolute(value: object, label: str) -> Path:
    if not isinstance(value, (str, Path)) or not str(value) or not Path(value).is_absolute():
        raise InvalidRequest(f"{label} is an absolute path")
    try:
        return Path(value).resolve()
    except (OSError, RuntimeError) as error:
        raise InvalidRequest(f"cannot resolve {label}: {error}") from None


def _overlap(one: Path, two: Path) -> bool:
    return one == two or one in two.parents or two in one.parents


def _reserved(path: bytes) -> bool:
    parts = path.split(b"/")
    return b".git" in parts or parts[0] == b":external"


def _repository(candidate: CapturedCandidate) -> Path:
    """Locate the recorded checkout, including older linked-worktree captures."""
    facts = dict(candidate.provenance.facts)
    git_dir = facts.get("git_dir")
    if not git_dir:
        raise UnsupportedCapability("the captured Git repository is not identified")
    directory = _absolute(git_dir, "captured Git directory")
    worktree = facts.get("worktree")
    if worktree is None:
        backlink = directory / "gitdir"
        if backlink.exists():
            try:
                pointer = read_regular(backlink).decode("utf-8").removesuffix("\n")
            except UnicodeError:
                raise UnsupportedCapability("the recorded worktree backlink is not UTF-8") from None
            if not Path(pointer).is_absolute():
                raise UnsupportedCapability("the recorded worktree backlink is not absolute")
            worktree = str(Path(pointer).parent)
        else:
            configured = run_git(("config", "--path", "--get", "core.worktree"),
                                 directory, check=False)
            if configured.returncode == 0:
                try:
                    setting = configured.stdout.decode("utf-8").removesuffix("\n")
                except UnicodeError:
                    raise UnsupportedCapability("the recorded worktree path is not UTF-8") from None
                worktree = str(directory / setting)
            elif configured.returncode != 1:
                raise UnsupportedCapability("cannot inspect the captured repository's worktree")
            elif directory.name == ".git":
                worktree = str(directory.parent)
    if worktree is None:
        raise UnsupportedCapability("the capture does not identify its original worktree")
    repository = _absolute(worktree, "captured worktree")
    if not repository.is_dir():
        raise UnsupportedCapability("the captured worktree is unavailable")
    found = discover(repository)
    if Path(found.observed.git_dir) != directory:
        raise UnsupportedCapability("the worktree now names a different Git repository")
    return repository


def _externals(facts: dict[str, str]) -> tuple[tuple[str, str], ...]:
    encoded = facts.get("externals", "")
    if not encoded:
        return ()
    result = []
    for item in encoded.split(","):
        pair = item.split("=", 1)
        if len(pair) != 2 or not pair[0].isidentifier() or not Path(pair[1]).is_absolute():
            raise UnsupportedCapability("the capture's external input declaration is ambiguous")
        result.append(tuple(pair))
    return tuple(result)


def _safe_links(root: Path, inventory: Inventory) -> None:
    """Refuse links outside the tree, unavailable targets and directory cycles."""
    directories: dict[Path, set[Path]] = {root: set()}
    for entry in inventory.entries:
        if entry.type == "absent":
            continue
        path = root / os.fsdecode(entry.path)
        parent = path.parent
        while parent != root:
            directories.setdefault(parent.parent, set()).add(parent)
            directories.setdefault(parent, set())
            parent = parent.parent
    for entry in inventory.entries:
        if entry.type != "symlink":
            continue
        path = root / os.fsdecode(entry.path)
        try:
            target = path.resolve(strict=True)
        except (OSError, RuntimeError) as error:
            raise UnsupportedCapability(
                f"private source link {os.fsdecode(entry.path)} is dangling or cyclic: {error}") from None
        if not target.is_relative_to(root):
            raise UnsupportedCapability(
                f"private source link {os.fsdecode(entry.path)} escapes the materialized tree")
        if target.is_dir():
            directories.setdefault(path.parent, set()).add(target)
            directories.setdefault(target, set())
    # Actual subdirectories and symlinked directories form one traversal graph.
    # A link to '.' or two mutually linked directories must not claim a private
    # finite source tree merely because resolving each individual link succeeds.
    active, visited = set(), set()
    for directory in directories:
        if directory in visited:
            continue
        pending = [(directory, False)]
        while pending:
            current, leaving = pending.pop()
            if leaving:
                active.remove(current)
                visited.add(current)
                continue
            if current in active:
                raise UnsupportedCapability("private source directory links form a cycle")
            if current in visited:
                continue
            active.add(current)
            pending.append((current, True))
            pending.extend((child, False) for child in directories[current])


def _private_paths(root: Path) -> tuple[set[bytes], set[str]]:
    """Enumerate leaves without following links or entering reserved metadata."""
    base = os.fsencode(root)
    pending = [b""]
    paths, problems = set(), set()
    while pending:
        relative = pending.pop()
        directory = os.path.join(base, relative)
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    path = entry.name if not relative else relative + b"/" + entry.name
                    if _reserved(path):
                        problems.add(f"reserved execution path appeared: {os.fsdecode(path)}")
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(path)
                        else:
                            paths.add(path)
                    except OSError as error:
                        problems.add(f"cannot inspect {os.fsdecode(path)}: {error.strerror}")
        except OSError as error:
            problems.add(f"cannot enumerate {os.fsdecode(relative) or '.'}: {error.strerror}")
    return paths, problems


class CandidateExecutionSource:
    """A concrete execution source tied to one admitted candidate object store."""

    def __init__(self, root: StateRoot):
        if not isinstance(root, StateRoot):
            raise InvalidRequest("execution inputs need an admitted state root")
        self.root = root

    def _outside_state(self, location: Path) -> None:
        if _overlap(location, self.root.path):
            raise InvalidRequest("execution inputs and the ledger state root must be separate")

    def prepare(self, candidate: CapturedCandidate, destination: object) -> ExecutionInputs:
        if not isinstance(candidate, CapturedCandidate):
            raise InvalidRequest("execution needs a captured candidate")
        if isinstance(destination, (str, Path)) and os.path.lexists(destination):
            raise InvalidRequest("the private execution destination must not exist")
        location = _absolute(destination, "private destination")
        self._outside_state(location)
        if os.path.lexists(location):
            raise InvalidRequest("the private execution destination must not exist")
        for entry in candidate.inventory.entries:
            if _reserved(entry.path):
                raise UnsupportedCapability(
                    f"reserved or external source path cannot be privately executed: "
                    f"{os.fsdecode(entry.path)}")
        facts = dict(candidate.provenance.facts)
        repository = _repository(candidate) if candidate.kind == "git.commit" else None
        source_roots = [facts[key] for key in ("base", "worktree", "git_dir") if facts.get(key)]
        if repository is not None:
            source_roots.append(str(repository))
        for source in source_roots:
            if _overlap(location, _absolute(source, "captured source root")):
                raise InvalidRequest("private execution never writes into the original source tree")
        # If another caller creates the destination between the checks and
        # materialize's exclusive mkdir, it belongs to that caller. Never remove
        # a directory merely because it appeared while preparation was failing.
        receipt = materialize(candidate, location, store=self.root, repository=repository)
        try:
            entries = tuple(InventoryEntry(path, kind, mode, digest)
                            for path, kind, mode, digest in receipt.entries)
            entries += tuple(entry for entry in candidate.inventory.entries if entry.type == "absent")
            inventory = Inventory(entries, True)
            _safe_links(location, inventory)
        except Exception:
            if location.is_dir() and not location.is_symlink():
                shutil.rmtree(location)
            raise
        return ExecutionInputs(str(candidate.id), str(candidate.content_id), "private",
                               str(location), receipt.profile, inventory)

    def observe(self, candidate: CapturedCandidate, workspace: object) -> Inventory:
        if not isinstance(candidate, CapturedCandidate):
            raise InvalidRequest("execution needs a captured candidate")
        if candidate.kind not in ("fileset", "git.workspace"):
            raise UnsupportedCapability("workspace execution needs a captured fileset or workspace")
        location = _absolute(workspace, "execution workspace")
        self._outside_state(location)
        facts = dict(candidate.provenance.facts)
        original = facts.get("worktree") or facts.get("base")
        if not original or not Path(original).is_absolute():
            raise UnsupportedCapability("the candidate does not identify its original workspace")
        if location != Path(original):
            raise InvalidRequest("workspace execution must use the candidate's original source root")
        if not location.is_dir():
            raise UnsupportedCapability("the original execution workspace is unavailable")
        externals = _externals(facts)
        if candidate.kind == "git.workspace":
            if any(facts.get(name) not in ("true", "false") for name in ("untracked", "ignored")):
                raise UnsupportedCapability("the workspace capture does not declare its file coverage")
            return capture_workspace(candidate.id, location,
                                     untracked=facts["untracked"] == "true",
                                     ignored=facts["ignored"] == "true",
                                     externals=externals).inventory
        try:
            includes = tuple(bytes.fromhex(item) for item in facts.get("includes", "").split(",")
                             if item)
        except ValueError:
            raise UnsupportedCapability("the fileset capture has an invalid input declaration") from None
        if not includes:
            raise UnsupportedCapability("the fileset capture does not declare its input coverage")
        return observe(location, includes, externals=externals)[0]

    def inspect_private(self, inputs: ExecutionInputs) -> Inventory:
        if not isinstance(inputs, ExecutionInputs) or inputs.mode != "private":
            raise InvalidRequest("private inspection needs materialized execution inputs")
        location = Path(inputs.root)
        try:
            if location.is_symlink() or location.resolve(strict=True) != location or not location.is_dir():
                return Inventory((), False, ("private execution root was replaced or is unavailable",))
        except (OSError, RuntimeError):
            return Inventory((), False, ("private execution root was replaced or is unavailable",))
        before, problems = _private_paths(location)
        # Old missing paths are observed as absent. Do not traverse an old path
        # whose parent is now a symlink, regular file or other observed leaf.
        requested = set(before)
        for entry in inputs.inventory.entries:
            parts = entry.path.split(b"/")
            if not any(b"/".join(parts[:index]) in before for index in range(1, len(parts))):
                requested.add(entry.path)
        try:
            inventory = observe(location, tuple(sorted(requested)))[0] if requested else Inventory((), True)
        except (InvalidRequest, OSError) as error:
            inventory = Inventory((), False, (f"cannot observe the private execution tree: {error}",))
        after, later_problems = _private_paths(location)
        problems.update(later_problems)
        problems.update(inventory.unknown)
        if before != after:
            problems.add("private execution tree population changed during observation")
        return Inventory(inventory.entries, not problems, tuple(sorted(problems)))
