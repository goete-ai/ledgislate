"""Inspect a claimed commit and a ref without trusting the claim.

The caller supplies a commit ID; this adapter reads the object's actual tree
and parents from the repository, the ref's current value, and whether the
commit is reachable from it. Nothing is fetched or written, and no history is
searched for a commit that was not named. A missing or non-commit object
yields `None`.
"""

from __future__ import annotations

from pathlib import Path
import subprocess

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import digest_bytes

from .discovery import discover, git_environment, run_git


def inspect_commit(path: str, commit: str, ref: str | None) -> dict | None:
    """Actual facts for `commit` and `ref`, with algorithm-tagged object IDs.

    A claim is a (possibly abbreviated) hexadecimal object ID, optionally tagged
    with the repository's object format; a revision expression is not an ID.
    A claim tagged with another object format names no object here.
    """
    if not isinstance(commit, str) or not commit.strip() or commit.startswith("-"):
        raise InvalidRequest("a commit is named by its object ID")
    tag, _, raw = commit.rpartition(":")
    if len(raw) < 4 or any(c not in "0123456789abcdef" for c in raw.lower()):
        raise InvalidRequest("a commit is named by its hexadecimal object ID")
    context = discover(path)
    cwd = Path(context.observed.worktree or context.observed.git_dir)
    algorithm = context.observed.object_format
    if tag and tag != algorithm:
        return None
    kind = run_git(("cat-file", "-t", raw), cwd, check=False)
    if kind.returncode != 0 or kind.stdout.strip() != b"commit":
        return None
    full = run_git(("rev-parse", "--verify", "--end-of-options", raw + "^{commit}"), cwd)
    header, _, message = run_git(("cat-file", "commit", raw), cwd).stdout.partition(b"\n\n")
    tree, parents = None, []
    for line in header.split(b"\n"):
        if line.startswith(b"tree "):
            tree = f"{algorithm}:{line[5:].decode()}"
        elif line.startswith(b"parent "):
            parents.append(f"{algorithm}:{line[7:].decode()}")
    current = None
    if ref is not None:
        value = run_git(("rev-parse", "--verify", "--quiet", "--end-of-options", ref), cwd,
                        check=False)
        if value.returncode == 0:
            current = f"{algorithm}:{value.stdout.decode().strip()}"
    oid = full.stdout.decode().strip()
    reachable = False
    if current is not None:
        ancestry = run_git(("merge-base", "--is-ancestor", oid, current.split(":", 1)[1]), cwd,
                           check=False)
        reachable = ancestry.returncode == 0
    return {"commit": f"{algorithm}:{oid}", "tree": tree, "parents": " ".join(parents),
            "ref": ref, "ref_value": current, "reachable": reachable,
            "message": str(digest_bytes(message))}


def ref_value(path: str, ref: str) -> str | None:
    """The commit a ref names now, algorithm-tagged, or None if it does not exist."""
    context = discover(path)
    cwd = Path(context.observed.worktree or context.observed.git_dir)
    value = run_git(("rev-parse", "--verify", "--quiet", "--end-of-options", ref + "^{commit}"),
                    cwd, check=False)
    if value.returncode != 0:
        return None
    return f"{context.observed.object_format}:{value.stdout.decode().strip()}"


def patch_ids(path: str, commits: tuple[str, ...]) -> dict[str, str | None]:
    """`git patch-id --stable` of each commit's change against its first parent.

    A correspondence hint only: patch-ids ignore whitespace and line numbers,
    so different content can share one. Nothing here decides applicability.
    """
    context = discover(path)
    cwd = Path(context.observed.worktree or context.observed.git_dir)
    algorithm = context.observed.object_format
    found = {}
    for commit in commits:
        tag, _, raw = commit.rpartition(":")
        if tag and tag != algorithm:
            found[commit] = None
            continue
        diff = run_git(("diff-tree", "-p", "--root", "--no-color", "--no-renames",
                        "--end-of-options", raw), cwd, check=False)
        if diff.returncode != 0:
            found[commit] = None
            continue
        identity = subprocess.run(["git", "patch-id", "--stable"], cwd=cwd, input=diff.stdout,
                                  capture_output=True, env=git_environment(), check=False)
        value = identity.stdout.decode().split()
        found[commit] = value[0] if value else None
    return found


def labels(path: str, commits: tuple[str, ...]) -> dict[str, list[str]]:
    """The refs (and a detached HEAD) naming each commit now: presentation only."""
    context = discover(path)
    cwd = Path(context.observed.worktree or context.observed.git_dir)
    algorithm = context.observed.object_format
    listed = run_git(("for-each-ref", "--format=%(objectname) %(refname)"), cwd).stdout
    by_commit: dict[str, list[str]] = {}
    for line in listed.decode().splitlines():
        oid, _, ref = line.partition(" ")
        by_commit.setdefault(f"{algorithm}:{oid}", []).append(ref)
    head = context.head
    if head.ref is None and head.commit:
        by_commit.setdefault(head.commit, []).append("HEAD (detached)")
    return {commit: sorted(by_commit.get(commit, [])) for commit in commits}


def reflog_moves(path: str) -> dict:
    """Recorded ref movements from Git's reflogs, with explicit availability.

    Reflogs are local, expire and may be disabled; an absent log is reported as
    unavailable, never read as "no rewrite happened". Each move is the old and
    new value Git logged and its message; nothing here decides a relation.
    """
    context = discover(path)
    cwd = Path(context.observed.worktree or context.observed.git_dir)
    algorithm = context.observed.object_format
    refs = ["HEAD"] + run_git(("for-each-ref", "--format=%(refname)", "refs/heads"),
                              cwd).stdout.decode().split()
    logs, moves = {}, []
    for ref in refs:
        log = Path(run_git(("rev-parse", "--path-format=absolute", "--git-path", f"logs/{ref}"),
                           cwd).stdout.decode().strip())
        if not log.is_file() or log.stat().st_size == 0:
            logs[ref] = "unavailable"
            continue
        logs[ref] = "available"
        for line in log.read_text(errors="replace").splitlines():
            head, _, message = line.partition("\t")
            fields = head.split(" ")
            if len(fields) < 2:
                continue
            old, new = fields[0], fields[1]
            moves.append({"ref": ref, "old": None if set(old) <= {"0"} else f"{algorithm}:{old}",
                          "new": None if set(new) <= {"0"} else f"{algorithm}:{new}",
                          "message": message})
    return {"logs": logs, "moves": moves}
