# Repository and worktree discovery

Task 03.02 adds `adapters.git.discovery`, `domain.repositories` and
`storage.registrations`.

## Discovery

`discover(path, index_file=None)` asks Git, through `git rev-parse`, for the
common Git directory, the worktree's own Git directory, the top level, the
index path, the object format (`sha1` or `sha256`) and HEAD. It never guesses
at `.git`, so linked worktrees (where `.git` is a file), separate Git
directories and bare repositories resolve as Git resolves them. HEAD is
`branch` (ref and commit), `unborn` (ref, no commit) or `detached` (commit);
commits carry their object-format tag.
Since 30.07 one `rev-parse` answers the bare, object-format, common-directory,
Git-directory and index queries a line each; if a path itself contains a
newline the line count differs, and each query is asked on its own as before.
The top level is asked separately, and only outside a bare repository.

Git runs without a shell, with optional locks disabled, and with inherited
location variables (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`,
`GIT_COMMON_DIR`, `GIT_OBJECT_DIRECTORY` and similar) removed, so ambient state
cannot redirect discovery. An alternate index is used only when passed as an
absolute path. Discovery writes nothing into the repository.

## Identities

A repository identity is a `repo_…` ID assigned when its common Git directory
is first registered and bound to that path and its filesystem identity
(device, inode). A worktree identity (`wt_…`) is bound to its own Git
directory, worktree path and filesystem identity. Remote URLs, HEAD and content
are not identity, so clones with identical remotes and copied directories are
different repositories.

Worktrees of one repository share the repository ID and have distinct worktree
IDs. A `ContextKey` (repository, worktree, index path) names where current
qualification state lives, so two worktrees, or one worktree read through two
indexes, never share it.

`resolve` looks an observation up without registering. `register` reuses exact
existing identities and uses the supplied IDs only for new locations. A
registered directory seen at a new path, or a different directory at a
registered path, conflicts instead of being matched; `relocate` accepts a move
explicitly when path or filesystem identity still agrees, and drops the
repository's worktree registrations so they are re-registered when next seen.

## Storage

Registrations are kept in `registrations.json` in the state root, never in Git.
`save_registrations` replaces the file atomically under the writer lock and
only if it still has the digest the caller read.

Paths that are not valid UTF-8 are refused for registration. Identity by inode
assumes a local filesystem that keeps inode numbers stable.
