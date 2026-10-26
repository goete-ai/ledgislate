"""Discover a Git repository, worktree, index and HEAD by asking Git itself.

Paths are resolved through `git rev-parse`, never by guessing at `.git`, so
linked worktrees, separate Git directories and alternate indexes are reported
as Git sees them. Discovery is read-only: it runs no hooks, takes no optional
locks, writes nothing into the repository and ignores ambient `GIT_*` location
variables; an alternate index is used only when passed explicitly.
"""

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess

from ledgislate.domain.errors import InvalidRequest, StorageFailure, UnsupportedCapability
from ledgislate.domain.repositories import ContextKey, Observed, Repository, Worktree

_TIMEOUT = 30
# Inherited variables that would silently point Git at another repository,
# worktree, index or object store. Configuration variables are left alone.
_LOCATION_OVERRIDES = frozenset({
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX",
    "GIT_CEILING_DIRECTORIES", "GIT_DISCOVERY_ACROSS_FILESYSTEM"})


@dataclass(frozen=True, slots=True)
class Head:
    """`branch` with a commit, `unborn` branch without one, or `detached`."""

    state: str
    ref: str | None
    commit: str | None


@dataclass(frozen=True, slots=True)
class GitContext:
    observed: Observed
    index: str
    head: Head
    bare: bool
    linked: bool

    def key(self, repository: Repository, worktree: Worktree) -> ContextKey:
        return ContextKey(repository.id, worktree.id, self.index)


def git_environment(index_file: str | None = None, *,
                    exact_config: bool = False) -> dict[str, str]:
    """A child environment without inherited Git location overrides.

    `exact_config` leaves configuration unoverridden, for `git config` reads
    that inspect the very values the overrides would mask; they run no program.
    """
    environment = {name: value for name, value in os.environ.items()
                   if name not in _LOCATION_OVERRIDES}
    # No optional index refresh, no prompts and no fetching of missing objects.
    environment.update(GIT_OPTIONAL_LOCKS="0", LC_ALL="C", GIT_TERMINAL_PROMPT="0",
                       GIT_NO_LAZY_FETCH="1")
    if not exact_config:
        # Never run a repository-configured file-system monitor program (18.04):
        # environment configuration outranks the repository's own.
        try:
            count = int(environment.get("GIT_CONFIG_COUNT", "0"))
        except ValueError:
            count = 0
        environment.update({"GIT_CONFIG_COUNT": str(count + 1), f"GIT_CONFIG_KEY_{count}":
                            "core.fsmonitor", f"GIT_CONFIG_VALUE_{count}": "false"})
    if index_file is not None:
        environment["GIT_INDEX_FILE"] = index_file
    return environment


def run_git(arguments: tuple[str, ...], cwd: Path, *, index_file: str | None = None,
            git: str = "git", check: bool = True, stdin: bytes | None = None,
            exact_config: bool = False) -> subprocess.CompletedProcess:
    """Run one explicit Git command with bytes output and no shell."""
    try:
        result = subprocess.run([git, *arguments], cwd=cwd,
                                env=git_environment(index_file, exact_config=exact_config),
                                capture_output=True, timeout=_TIMEOUT, check=False,
                                input=stdin if stdin is not None else b"")
    except FileNotFoundError:
        raise UnsupportedCapability(f"Git executable is unavailable: {git}") from None
    except (OSError, subprocess.TimeoutExpired) as error:
        raise StorageFailure(f"cannot run git {arguments[0]}: {error}") from None
    if check and result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise InvalidRequest(f"git {arguments[0]} failed in {cwd}: {message}")
    return result


def _value(result: subprocess.CompletedProcess) -> str:
    # Remove only Git's terminating newline: a path may itself end in whitespace.
    raw = result.stdout[:-1] if result.stdout.endswith(b"\n") else result.stdout
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise UnsupportedCapability("a Git path is not valid UTF-8; it cannot be registered") from None


def _identity(path: str) -> tuple[int, int]:
    try:
        info = os.stat(path)
    except OSError as error:
        raise StorageFailure(f"cannot inspect {path}: {error.strerror}") from None
    return info.st_dev, info.st_ino


def discover(path: object, *, index_file: object = None, git: str = "git") -> GitContext:
    """Describe the repository context of a directory, as Git resolves it."""
    if not isinstance(path, (str, Path)) or not Path(path).is_absolute():
        raise InvalidRequest("discovery starts from an absolute directory path")
    start = Path(path)
    if not start.is_dir():
        raise InvalidRequest(f"{start} is not a directory")
    if index_file is not None:
        if not isinstance(index_file, (str, Path)) or not Path(index_file).is_absolute():
            raise InvalidRequest("an alternate index is named by an absolute path")
        index_file = str(index_file)

    def ask(*arguments: str) -> str:
        return _value(run_git(("rev-parse", *arguments), start, index_file=index_file, git=git))

    # One rev-parse answers these queries, a line each (30.07). A path that
    # itself contains a newline makes the line count differ; then each query
    # is asked on its own, exactly as before.
    queries = (("--is-bare-repository",), ("--show-object-format",),
               ("--path-format=absolute", "--git-common-dir"),
               ("--path-format=absolute", "--git-dir"),
               ("--path-format=absolute", "--git-path", "index"))
    raw = run_git(("rev-parse", *(part for query in queries for part in query)), start,
                  index_file=index_file, git=git).stdout
    lines = raw[:-1].split(b"\n") if raw.endswith(b"\n") else None
    if lines is None or len(lines) != len(queries):
        answers = [ask(*query) for query in queries]
    else:
        answers = [_value(subprocess.CompletedProcess((), 0, line + b"\n", b""))
                   for line in lines]
    bare = answers[0] == "true"
    object_format = answers[1]
    common = os.path.realpath(answers[2])
    git_dir = os.path.realpath(answers[3])
    index = os.path.realpath(answers[4])
    # A bare repository has no top level, and asking would fail.
    worktree = None if bare else os.path.realpath(ask("--path-format=absolute",
                                                       "--show-toplevel"))
    symbolic = run_git(("symbolic-ref", "--quiet", "HEAD"), start, index_file=index_file,
                       git=git, check=False)
    verified = run_git(("rev-parse", "--quiet", "--verify", "HEAD^{commit}"), start,
                       index_file=index_file, git=git, check=False)
    commit = f"{object_format}:{_value(verified)}" if verified.returncode == 0 else None
    if symbolic.returncode == 0:
        head = Head("branch" if commit else "unborn", _value(symbolic), commit)
    elif commit is not None:
        head = Head("detached", None, commit)
    else:
        raise InvalidRequest(f"HEAD of {git_dir} is neither a branch nor a commit")
    observed = Observed(common, _identity(common), git_dir, _identity(git_dir), worktree,
                        object_format)
    return GitContext(observed, index, head, bare, git_dir != common)
