"""Inspect a claimed commit and a ref without trusting the claim.

The caller supplies a commit ID; this adapter reads the object's actual tree
and parents from the repository, the ref's current value, and whether the
commit is reachable from it. Nothing is fetched or written, and no history is
searched for a commit that was not named. A missing or non-commit object
yields `None`.
"""

from __future__ import annotations

from pathlib import Path

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import digest_bytes

from .discovery import discover, run_git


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
