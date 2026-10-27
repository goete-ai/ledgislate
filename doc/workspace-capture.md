# Workspace and file-set capture

Task 03.04 adds `adapters.files.workspace` for two candidate kinds that read a
live directory: `fileset` (explicitly declared files, directories and external
named inputs) and `git.workspace` (a Git working tree as it is on disk).

## What is inventoried

Inputs are declared explicitly as clean relative paths; directories are walked
without following links. Each input records exact path bytes, type, an
executable-bit mode and a SHA-256 identity of file bytes or of the symlink
target. A declared path that does not exist is `absent`. An external input is a
`(name, absolute path)` pair stored as `:external/<name>`.

For `git.workspace`, every tracked path is an input, and a deleted tracked file
is `absent`. Untracked files and ignored files are inputs only when declared
with `untracked=True` or `ignored=True`. Excluded untracked or ignored files
that exist are named in the capture facts (`excluded_present`), so a check that
reads them cannot be mistaken for one that tested only declared content.

## Consistency

A live directory cannot be snapshotted atomically. Capture observes every input
twice, comparing content, type, mode, inode, change time and modification time.
Each file read is also checked for replacement or modification while it was
read. Any difference, appearance, disappearance, special file or unreadable
entry is named in the inventory's unknown reasons; that path is left out and the
inventory is incomplete, so dependent checks are `unknown`, never unchanged.

Without a store the provenance level is `observation`. Passing a state root as
`store` copies each file's bytes into its object store as they are hashed; the
level is then `immutable`, a cooperative snapshot whose retained bytes are
exactly the bytes the identities name. Symlink targets are retained too, so
such candidates can be [materialized](materialization.md).

Since 30.10 every file is read in 1 MiB chunks and never held whole: hashed as
it is read and, with a store, streamed into the object store as it is hashed
(through the capture path's locked temporary, so a killed capture's leftover is
swept like any other). Only the first observation stages; the second hashes
again and must agree, so content is never staged twice. Memory stays at a few
chunks whatever the file size.

`verify_unchanged(candidate, base)` observes the inputs again after a check ran
and returns every path that drifted.

## What cannot be detected

A change made and completely undone between the two passes is detected only if
it changes the inode's change time, which ordinary writes do once the
filesystem's timestamp granule has moved. Writes inside one granule (a kernel
tick on Linux ext4) can leave the change time equal, so an undone same-size
change there is not seen; the bytes captured are then the restored ones. A change before
the first pass is simply captured; a change after the last pass is outside the
capture and is what `verify_unchanged` is for. Neither result proves the
directory was constant while a process ran; it proves no difference was seen.
Paths are handled as bytes throughout, but APFS refuses non-UTF-8 names, so that
row has not been executed on the macOS host.
