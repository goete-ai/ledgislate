"""Local repository and worktree identities, independent of how they are observed.

An identity is assigned when a location is first registered and belongs to that
exact location on this machine: the common Git directory's path together with
its filesystem identity. Nothing about content, remotes or HEAD is identity, so
a copy or a clone is a different repository, and a moved or replaced directory
is never matched silently. Worktrees of one repository share its identity and
have their own; a qualification context also names the index it reads.
"""

from dataclasses import dataclass

from .errors import Conflict, InvalidRequest
from .identity import TypedID

FileIdentity = tuple[int, int]  # (device, inode)


def _location(path: object, identity: object, label: str) -> None:
    if not isinstance(path, str) or not path.startswith("/"):
        raise InvalidRequest(f"{label} path must be absolute")
    if (not isinstance(identity, tuple) or len(identity) != 2
            or any(type(part) is not int or part < 0 for part in identity)):
        raise InvalidRequest(f"{label} identity must be a (device, inode) pair")


@dataclass(frozen=True, slots=True)
class Observed:
    """What an adapter saw: resolved locations and their filesystem identities."""

    common_dir: str
    common_identity: FileIdentity
    git_dir: str
    git_identity: FileIdentity
    worktree: str | None
    object_format: str

    def __post_init__(self) -> None:
        _location(self.common_dir, self.common_identity, "common directory")
        _location(self.git_dir, self.git_identity, "Git directory")
        if self.worktree is not None and (
                not isinstance(self.worktree, str) or not self.worktree.startswith("/")):
            raise InvalidRequest("worktree path must be absolute")
        if self.object_format not in ("sha1", "sha256"):
            raise InvalidRequest(f"unknown object format: {self.object_format!r}")


@dataclass(frozen=True, slots=True)
class Repository:
    id: TypedID
    common_dir: str
    identity: FileIdentity
    object_format: str


@dataclass(frozen=True, slots=True)
class Worktree:
    id: TypedID
    repository: TypedID
    git_dir: str
    identity: FileIdentity
    path: str | None


@dataclass(frozen=True, slots=True)
class ContextKey:
    """Where a qualification's current candidate lives: worktree and index.

    Two worktrees of one repository, or one worktree read through two index
    files, are different contexts and never share current qualification state.
    """

    repository: TypedID
    worktree: TypedID
    index: str


@dataclass(frozen=True, slots=True)
class Registrations:
    """Every registered repository and worktree of one state root."""

    repositories: tuple[Repository, ...] = ()
    worktrees: tuple[Worktree, ...] = ()

    def __post_init__(self) -> None:
        if (not isinstance(self.repositories, tuple) or not isinstance(self.worktrees, tuple)
                or any(not isinstance(item, Repository) for item in self.repositories)
                or any(not isinstance(item, Worktree) for item in self.worktrees)):
            raise InvalidRequest("registrations hold Repository and Worktree values")
        for items, kind in ((self.repositories, "repository"), (self.worktrees, "worktree")):
            identities = [item.id for item in items]
            if len(set(identities)) != len(identities) or any(
                    not isinstance(item, TypedID) or item.kind != kind for item in identities):
                raise InvalidRequest(f"{kind} registrations need distinct {kind} IDs")
        known = {item.id for item in self.repositories}
        if any(item.repository not in known for item in self.worktrees):
            raise InvalidRequest("a worktree is registered under an unknown repository")
        for items, key in ((self.repositories, lambda r: r.common_dir),
                           (self.worktrees, lambda w: w.git_dir)):
            keys = [key(item) for item in items]
            if len(set(keys)) != len(keys):
                raise InvalidRequest("two registrations claim one location")


def _match(path: str, identity: FileIdentity, known: tuple, location, label: str):
    """Find the registration for an observed location, refusing near matches."""
    by_path = next((item for item in known if location(item) == path), None)
    by_identity = next((item for item in known if item.identity == identity), None)
    if by_path is not None and by_path.identity == identity:
        return by_path
    if by_path is not None:
        raise Conflict(
            f"{label} at {path} was replaced since it was registered as {by_path.id}; "
            "register it as new or relocate explicitly")
    if by_identity is not None:
        raise Conflict(
            f"{label} {by_identity.id} moved from {location(by_identity)} to {path}; "
            "relocate it explicitly")
    return None


def resolve(registrations: Registrations, observed: Observed
            ) -> tuple[Repository | None, Worktree | None]:
    """Look up an observation without registering anything."""
    if not isinstance(registrations, Registrations) or not isinstance(observed, Observed):
        raise InvalidRequest("resolution needs registrations and an observation")
    observed.__post_init__()
    repository = _match(observed.common_dir, observed.common_identity,
                        registrations.repositories, lambda r: r.common_dir, "repository")
    if repository is None:
        return None, None
    if repository.object_format != observed.object_format:
        raise Conflict(f"repository {repository.id} changed object format")
    worktree = _match(observed.git_dir, observed.git_identity,
                      tuple(w for w in registrations.worktrees if w.repository == repository.id),
                      lambda w: w.git_dir, "worktree")
    if worktree is not None and worktree.path != observed.worktree:
        raise Conflict(f"worktree {worktree.id} moved from {worktree.path} to "
                       f"{observed.worktree}; relocate it explicitly")
    return repository, worktree


def register(registrations: Registrations, observed: Observed, *, repository_id: TypedID,
             worktree_id: TypedID) -> tuple[Registrations, Repository, Worktree]:
    """Register an observation, reusing exact existing identities.

    The supplied IDs are used only for locations not yet registered. A moved or
    replaced location conflicts instead of acquiring or inheriting an identity.
    """
    repository, worktree = resolve(registrations, observed)
    repositories, worktrees = registrations.repositories, registrations.worktrees
    if repository is None:
        repository = Repository(repository_id, observed.common_dir, observed.common_identity,
                                observed.object_format)
        repositories += (repository,)
    if worktree is None:
        worktree = Worktree(worktree_id, repository.id, observed.git_dir,
                            observed.git_identity, observed.worktree)
        worktrees += (worktree,)
    return Registrations(repositories, worktrees), repository, worktree


def relocate(registrations: Registrations, repository_id: TypedID, observed: Observed
             ) -> Registrations:
    """Explicitly accept that a registered repository now lives where observed.

    The observation must be the same directory (same filesystem identity) at a
    new path, or the same path with a new identity; a location that matches in
    neither way is a different repository and cannot be relocated onto.
    """
    if not isinstance(registrations, Registrations) or not isinstance(observed, Observed):
        raise InvalidRequest("relocation needs registrations and an observation")
    current = next((item for item in registrations.repositories if item.id == repository_id),
                   None)
    if current is None:
        raise InvalidRequest(f"unknown repository: {repository_id}")
    if (current.identity != observed.common_identity
            and current.common_dir != observed.common_dir):
        raise Conflict("observed location shares neither path nor identity with the "
                       "registered repository")
    if current.object_format != observed.object_format:
        raise Conflict(f"repository {current.id} changed object format")
    moved = Repository(current.id, observed.common_dir, observed.common_identity,
                       current.object_format)
    # Worktree locations under the old place are stale; they are re-registered
    # on their next observation rather than guessed from the move.
    return Registrations(
        tuple(moved if item.id == current.id else item for item in registrations.repositories),
        tuple(item for item in registrations.worktrees if item.repository != current.id))
