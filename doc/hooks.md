# Optional Git hooks

## Principle

Hooks are optional adapters over the same readiness/action services as the wrapper
and API. Installation is explicit. A local workspace owner can bypass or modify
cooperative hooks/state; no adversarial enforcement is claimed.

Git offers `pre-commit`, `pre-merge-commit`, `post-commit`, `post-merge`,
`post-rewrite` and `reference-transaction` with different timing and scope.
`pre-merge-commit` is for successful automatic merge creation; conflict resolution
committed separately follows the commit path. Pre-commit can be bypassed, and post
hooks cannot undo the completed operation. Reference-transaction exposes prepared,
committed and aborted phases [S-GIT-HOOKS].

## Adapter responsibilities

| Hook | Intended Ledgislate role | Important boundary |
|---|---|---|
| pre-commit | Check actual effective candidate and preparation. | No implicit test run or assumption of final message. |
| commit-msg, when needed | Validate policy-relevant final message input. | Changes require matching metadata qualification. |
| post-commit | Observe exact resulting commit and finalize/spool. | Failure is ledger accounting failure, not rollback. |
| pre-merge-commit | Check known automatic merge-result candidate. | Not a universal pre-merge hook. |
| post-merge | Observe mode-specific result, including squash preparation. | Do not assume every call created a new commit. |
| reference-transaction | Optional final short check for token-scoped old/new refs. | Do not block unrelated ref transactions or rewrite intermediates. |
| post-rewrite | Capture explicit native mapping input. | Mapping is lineage, not new clearance. |
| post-checkout, optional | Record useful label/tip observations. | Only hints; no blanket reset or automatic requalification. |

The installer tests the actual hook/version capabilities before claiming coverage.
Unavailable hooks produce explicit reduced-coverage status. A plain Git invocation
without sufficient matching context cannot silently choose any open qualification.

## Ownership and composition

Discover effective hook paths, including configured hook directories and worktree
scope. Record ownership of installed files/config. Preserve existing hooks through
an explicitly supported chain or refuse ambiguous composition with clear manual
integration instructions. Do not overwrite user hooks or assume invocation order
that has not been established. Removal deletes only unchanged owned components;
edited files and unrelated configuration are retained.

Forward action/request IDs and effective index context as explicit parameters or
carefully scoped environment values. The [wrapped commit](commit-wrapper.md)
(12.02) already exports `LEDGISLATE_ACTION` and related names to the hooks of
the Git it runs. Quote paths safely. Do not concatenate
repository-controlled text into a shell command. Avoid recursive invocations and
never hold the ledger writer lock around Git, because callbacks may re-enter it.

## Failure behavior

Callbacks perform short checks/observations, not test execution, compaction or
network access. Durable spools retain observations that could not be finalized.
Wrapper and hook duplicates converge on the same receipt. A post-commit failure
reports external success plus pending accounting. An unmatched callback becomes an
unmatched observation, not an instruction to search for the newest open case.

Reset invalidates unused preparation. When a reset races the external action and
ordering cannot be proved, retain unresolved or observed-unqualified facts. A
narrow reference hook may improve verification timing but does not authorize
ignoring epoch changes.

## Installing and removing owned hooks (14.01)

```sh
ledgislate hooks status    --repository /abs/repo [--hook NAME]...
ledgislate hooks install   --repository /abs/repo --scope common|hooks-path --hook NAME...
ledgislate hooks uninstall --repository /abs/repo [--hook NAME]...
```

- **Discovery.** Git reports where hooks run for the worktree
  (`--git-path hooks`, which honours `core.hooksPath`) and at which
  configuration scope a hooks path is set (local, global, system or worktree).
  `status` also lists the hook names this Git version runs and the worktree.
  The repository's own hooks directory is shared by every linked worktree
  (`scope: common`). A worktree-specific `core.hooksPath` gives that worktree
  its own `hooks-path` scope.
- **Explicit scope.** `install` requires `--scope` to match the discovered
  scope, so installing into a shared common directory, or into a global
  `core.hooksPath`, is always a deliberate choice.
- **Forwarders.** Each installed hook is a small POSIX `sh` script that runs
  `ledgislate hooks forward NAME --state-root … -- "$@"`. Every path is
  shell-quoted, so spaces and metacharacters stay single words, and no
  repository text is interpolated. Apart from the `pre-commit` check and
  `post-commit` accounting below (14.02, 14.03), the forwarders account for
  nothing yet (14.04–14.06) and always succeed.
- **No clobbering.** Every requested name is checked first. If any target is
  an existing non-Ledgislate hook, or a Ledgislate hook that was edited, the
  whole request is refused with the exact line to add for manual composition.
  Nothing is overwritten, chained, backed up over or reordered. New files are
  linked into place only while the name is still free.
- **Ownership.** `hooks.json` in the state root records each file's path and
  SHA-256 before the file is written (`pending`, then `installed`). An
  interrupted install can still be removed.
- **Uninstall.** Only files whose bytes still have the recorded digest are
  removed. Edited files are left in place, reported, and released from
  ownership. Unrelated hooks are untouched, and a hooks directory Ledgislate
  created is removed again only when empty. Git configuration is never read
  for changes and never written.

Coverage is cooperative: `--no-verify`, tools that skip hooks and other clones
are not seen.

## Pre-commit candidate checks (14.02)

The installed `pre-commit` forwarder makes a short readiness check of the
candidate Git is about to commit. It acts only when the environment names a
context, and it never chooses an open case by itself:

| Environment | Check |
|---|---|
| Wrapper hand-off (`LEDGISLATE_QUALIFICATION` and `LEDGISLATE_ACTION`, from [`ledgislate git commit`](commit-wrapper.md)), or the same names set by hand for an action prepared with `action prepare` | The preparation is still usable: active, unexpired, case open, no reset, policy or selection change, the same candidate content, the prepared HEAD and ref, and the prepared tree. |
| `LEDGISLATE_QUALIFICATION` alone | The case is open and ready from its recorded evidence, and the effective candidate has the qualified content, tree and parents (for an amend, the amended HEAD). |
| `LEDGISLATE_ACTION` without a case | Refused (`action_without_qualification`). |
| Neither name | Not checked. One stderr line says the commit is neither checked nor accounted for, and Git continues. |
| `LEDGISLATE_STATE_ROOT` naming another state root | Not checked here; that ledger's own hook or wrapper owns the action. |

- **Effective candidate.** The candidate is the index Git hands the hook in
  `GIT_INDEX_FILE`. This is the temporary index for `-a` or pathspec commits,
  or an alternate index. It is captured privately as staged content, without
  writing into the repository. A hook earlier in a manually composed chain that
  changes the index is therefore seen as `candidate_changed`/`tree_differs`.
  Git's `GIT_PREFIX` is ignored, because hooks run at the worktree top. Other
  ambient Git location overrides still refuse the capture, and the commit.
- **Short.** No gate runs, no test suite runs and no evidence is collected.
  The check reads recorded results and captures one candidate. No ledger lock
  is held while Git runs.
- **Not finalization.** A pass records nothing. A wrapped commit is still
  observed and finalized by the wrapper after Git exits. A plain commit that
  passes is accounted for only by post-commit accounting (14.03), and only
  for a prepared action. A refusal exits 1, so Git does not commit; a wrapped commit then
  settles as `aborted`.
- **No early message.** The final message does not exist before `commit-msg`.
  When the policy binds `message`, the hook says it is not checked here. The
  wrapper's observation still checks it.
- **Output.** The verdict, reasons and notes go to standard error. The
  forwarder discards standard output.

`--no-verify`, `core.hooksPath` pointing elsewhere, other clients and other
clones bypass the check. It is cooperative accounting for willing users, not
enforcement.

## Post-commit observation and recovery spools (14.03)

```sh
ledgislate hooks spool   --state-root S            # list pending and unmatched entries
ledgislate hooks replay  --state-root S            # finish pending accounting
ledgislate hooks discard --state-root S --entry ID # drop one unmatched entry
```

The installed `post-commit` forwarder accounts for the commit HEAD now names:

- **Matching.** Only an explicitly named case and an action prepared in it
  match. The names come from the wrapper hand-off, or from
  `LEDGISLATE_QUALIFICATION` and `LEDGISLATE_ACTION` set for an action prepared
  with `action prepare`. Anything else is recorded as an `unmatched` spool
  entry with its reason: `no_action_named`, `action_without_qualification`,
  `unknown_qualification` or `action_not_prepared_in_case`. It is never
  attributed to the newest, the current or the only open case. A hand-off
  naming another state root is left to that ledger.
- **Spool first.** For a match, a durable entry is written to `spool/` in the
  state root before any accounting starts. The write takes no ledger writer
  lock. The hook then runs the ordinary `action observe --commit HEAD` and,
  when the observation is `observed`, `action finalize`. Their request IDs
  derive from the case, action and commit (`hook-post-commit-…:observe`,
  `…:finalize`). When accounting finishes, the entry is removed. The shared
  observation step verifies the commit against the prepared descriptor. A
  mismatch is recorded as `observed-unqualified` and consumes nothing.
- **Idempotent.** A duplicate callback replays the same requests and changes
  nothing. The wrapper's own observation and finalization converge on the
  hook's record (`already_finalized`), and the reverse holds too. One commit
  never yields two records.
- **Failure cannot undo Git.** If observation or finalization fails, for
  example because a state-root write fails, the lock is busy or a publication
  is pending, the hook reports that the commit exists and its accounting is
  pending. It advises against committing again, and the spool entry remains
  for `hooks replay`. Replay uses the same request identities and removes
  entries that settle. An interruption anywhere after the spool write leaves
  that replayable entry, or the accounting already done. If the spool cannot
  be written either, as on a full or read-only state disk, the hook names the
  commit and the exact `action reconcile` command to run once storage is
  writable and any pending publication has been recovered. Git ignores a
  post-commit hook's exit status. The forwarder exits 1 only when nothing
  durable was recorded.
- **Unmatched entries.** These are records of commits the ledger saw but did
  not attribute. `hooks replay` leaves them. `hooks discard` removes only
  unmatched entries; a pending entry must be replayed. `hooks status` reports
  both counts.

`git commit --no-verify` skips `pre-commit` but still runs `post-commit`.
Commits made with hooks disabled or elsewhere are not seen at all.

See [actions](actions.md), [Git integration](git-integration.md),
[lineage](lineage.md) and [sources](sources.md).
