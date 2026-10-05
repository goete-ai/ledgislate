"""Inspect a claimed commit and a ref without trusting the claim.

The caller supplies a commit ID; this adapter reads the object's actual tree
and parents from the repository and the ref's current value. Nothing is
fetched or written. A missing or non-commit object yields `None`.
"""

from __future__ import annotations

from pathlib import Path

from ledgislate.domain.errors import InvalidRequest

from .discovery import discover, run_git


def inspect_commit(path: str, commit: str, ref: str | None) -> dict | None:
    """Actual facts for `commit` and `ref`, with algorithm-tagged object IDs."""
    if not isinstance(commit, str) or not commit.strip() or commit.startswith("-"):
        raise InvalidRequest("a commit is named by its object ID")
    context = discover(path)
    cwd = Path(context.observed.worktree or context.observed.git_dir)
    algorithm = context.observed.object_format
    raw = commit.split(":", 1)[1] if ":" in commit else commit
    kind = run_git(("cat-file", "-t", raw), cwd, check=False)
    if kind.returncode != 0 or kind.stdout.strip() != b"commit":
        return None
    full = run_git(("rev-parse", "--verify", "--end-of-options", raw + "^{commit}"), cwd)
    body = run_git(("cat-file", "commit", raw), cwd).stdout.split(b"\n\n", 1)[0]
    tree, parents = None, []
    for line in body.split(b"\n"):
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
    return {"commit": f"{algorithm}:{full.stdout.decode().strip()}", "tree": tree,
            "parents": " ".join(parents), "ref": ref, "ref_value": current}
