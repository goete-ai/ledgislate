# Staged commit capture

Task 03.03 adds `adapters.git.staged`: `capture_staged(candidate_id, path,
index_file=None)` and the `StagedCommitAdapter` for the `git.commit` kind. It
captures what `git commit` with no pathspec would commit from the selected
index. Task 12.01 adds an explicit [invocation adapter](commit-invocations.md) for
`--all`, pathspecs, `--only`, `--include` and alternate-index selection. The
legacy staged adapter described here retains its original contract.

## What is captured

The index is listed with `git ls-files -z --stage --debug --sparse`. Every
committed entry becomes an inventory entry with its exact path bytes, mode and
object-format-tagged object ID. The tree identity is computed from those
entries with the repository's own hash and Git's tree ordering, producing the
same ID as `git write-tree` without writing any object. The candidate context
records that tree and the expected parents: HEAD (none when unborn) and
`MERGE_HEAD` during a merge. Capture facts record the Git directory, index
path, HEAD state and ref, the number of skip-worktree entries and the
intent-to-add paths.

- Partially staged files contribute their staged blob, not the working file.
- Deletions, executable-bit changes and file/symlink changes are exact.
- Intent-to-add entries are not committed by Git; they are excluded from the
  tree and named in the facts.
- Skip-worktree and sparse-checkout entries remain part of the commit. A sparse
  index is read without expansion (expanding it inside Git refreshes object
  timestamps); each sparse directory is expanded with `git ls-tree`.
- Gitlinks are recorded by commit ID; submodule content is not read or fetched.
- An alternate index is used only when passed explicitly.

## What capture refuses or marks unknown

Unmerged entries raise a conflict naming the paths; capture never resolves
them. An index mode other than regular, executable, symlink or gitlink is
unsupported. A bare repository has no index to capture. A blob missing from the
local object store is checked with `git cat-file --batch-check` under
`GIT_NO_LAZY_FETCH=1` and makes the inventory incomplete with the object named,
so dependent results are `unknown`; nothing is fetched.

Capture stages nothing, refreshes nothing and writes nothing: the index bytes,
its timestamp and every file and object in the repository are unchanged.
See [repositories](repositories.md) and [candidates](candidates.md).
