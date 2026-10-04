# Sources and design provenance

## Basis and separation

The original Ledgislate design brief supplies the product requirements: local state
outside Git, qualification of patch/branch/similar actions, evidence messages/files/
directories, action-time ledger finalization, optional hooks, configurable staged
compaction/deletion, explicit rewrite following, agent-written bulk scripts, and
some/all reset with file-sensitive invalidation. The documents and task decomposition
in this bundle are new design work, not claims that the Queuetie source
already implements Ledgislate.

Two supplied Queuetie reference files established catalogue style, named sequence
metadata, task metadata, completion-cycle history and explicit correction/recovery
concepts. Their existing completion evidence was never copied into the new root
tracker. The references were illustrative, not a complete Queuetie
distribution; their snapshots have since been removed from repository history.

An unchanged Queuetie 0.20.1 source archive was separately obtained
for native tracker creation and checking. That original dependency archive
has also been removed from repository history. Development now uses the separate
checkout at `../queuetie`, via `../queuetie/queuetie --root .` from the
Ledgislate root. Queuetie's version and environment belong to that checkout; they
are independent of Ledgislate's Python 3.11+ standard-library runtime contract.
The original fresh root state used Queuetie's native minimal schema; the supplied
historical schema-7 state is not a template for invented Ledgislate completions.

## Historical input identities

These identities describe the original scaffold inputs, not files in the current
checkout. Retained verification reports may name these former paths and hashes:

- `reference/queuetie/TASKS.md` — 227740 bytes; SHA-256 `72dcbc495fca4e66b95cc9fd42b533f064af6b6d39c4b87cf7c1358a79a33e7b`.
- `reference/queuetie/task-state.json` — 140152 bytes; SHA-256 `22c8d3b5a970f71ae180615723f4065ec94f17e1462735d8d84ddc88f0db1b8a`.
- `tools/queuetie-0.20.1.zip` — 3737424 bytes; SHA-256 `3320e03c5b8ddcfb7ea4c851535e0579e69675ac037220bd64efbd49a12a7d99`.

The former machine-readable input inventory and embedded-source metadata were
removed with those inputs. The [verification evidence](evidence-history.md) distinguishes
the original scaffold evidence from current-checkout validation.

## External verification

The following official Git manuals were consulted on
2026-10-02 (UTC). They ground the limited Git behavioral summaries; adapter support
still requires actual version/platform tests. No public website was used as a source
for the private Queuetie configuration or historical evidence.

### S-GIT-HOOKS

Git `githooks` manual: `https://git-scm.com/docs/githooks`.
Used for available hook phases, bypass/post-action limitations, conflict-resolved
commit routing, reference-transaction phases and native post-rewrite input.

### S-GIT-COMMIT

Git `git-commit` manual: `https://git-scm.com/docs/git-commit`.
Used for effective content-selection modes and amend/commit behavior.

### S-GIT-MERGE

Git `git-merge` manual: `https://git-scm.com/docs/git-merge`.
Used for fast-forward, squash, no-commit and conflict-resolution distinctions.

### S-GIT-WORKTREE

Git `git-worktree` manual: `https://git-scm.com/docs/git-worktree`.
Used for shared repository versus per-worktree state and `.git` path assumptions.

### S-GIT-DIFF

Git `git-diff` manual: `https://git-scm.com/docs/git-diff`.
Used for raw machine output, NUL-safe path framing and rename-detection semantics.

## Verification scope

Actual scaffold results are in the [evidence store](evidence-history.md). They
establish native tracker validity, contract/example consistency and packaging of
this scaffold only. They do not establish a runtime implementation, Git hook
qualification, durability guarantees or full supported-platform execution.
