# Materializing captured candidates

Task 03.05 adds `adapters.files.materialize`. `materialize(candidate,
destination, store=None, repository=None, profile="raw")` writes a captured
candidate into a new private directory (mode `0700`) and returns a `Receipt`.

## The raw profile

`raw` is the only profile. Each file receives exactly the captured bytes with
its captured executable bit, each symbolic link its captured target, and absent
entries stay absent. Nothing else runs: no `git checkout`, no smudge or
end-of-line filter, no hook, no download. `git.commit` content is read from the
repository with `git cat-file --batch`; `fileset` and `git.workspace` content
is read from the state root's object store, so only candidates captured with a
store (cooperative snapshots, which also retain symlink targets) can be
materialized.

Before anything is written, every byte string is checked against its captured
identity (Git blob hash for commits, SHA-256 otherwise). Afterwards every entry
is read back; the receipt lists each path, type, mode and the SHA-256 of the
bytes actually present, which are the effective bytes a check will see.

## Explicit inability to qualify

Materialization raises `UnsupportedCapability` and leaves no destination when:

- the candidate's inventory is incomplete, or content was observed but not retained;
- an object is unavailable or does not match its identity;
- a path has a `filter`, `text`, `eol`, `working-tree-encoding` or `ident`
  attribute, because raw bytes would differ from a checkout;
- a file is a Git LFS pointer, whose real content is not present;
- the candidate contains submodule gitlinks;
- paths collide ignoring case or Unicode form.

The destination must not exist and may not be inside the source checkout.
Profiles that apply filters, fetch LFS content or materialize submodules would
each need their own explicit implementation and receipt.

Task 13.02 extends Git-blob handling to `git.branch` and `git.integration`
candidates. Their retained `owned_git_blobs` are verified against both the
SHA-256 store digest and the Git blob identity, and the captured attributes
are checked as for commits. A proposed merge result can therefore be
materialized and run after the source repository is gone.
