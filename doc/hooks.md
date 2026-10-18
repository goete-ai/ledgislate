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
  repository text is interpolated. What each forwarder does is described
  below (14.02–14.06). A forwarder never runs a check, and only the
  pre-commit, pre-merge-commit and reference-transaction checks can stop Git.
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

## Merge hooks with mode-specific semantics (14.04)

Git has no universal pre-merge hook. Each integration mode is covered only
where Git actually runs an installed hook:

| Mode | Before | After | Concluding commit |
|---|---|---|---|
| Automatic (clean) merge | `pre-merge-commit` checks the result | `post-merge` observes and finalizes the merge commit | — |
| Conflicted or `--no-commit` merge | no merge hook runs | no merge hook runs | `pre-commit` checks and `post-commit` finalizes the commit that concludes the merge |
| Fast-forward | no hook runs | `post-merge` observes and finalizes the ref move | — |
| Squash (`--squash`) | no hook runs | `post-merge` (squash flag `1`) reports the staging and records nothing | `pre-commit` checks and `post-commit` finalizes the single-parent squash commit |

- **A conflicted merge must start in the wrapper.** Its resolution can be
  captured only for a merge that `ledgislate git merge` started, because the
  handoff records it. For a conflict started by plain `git merge`,
  `refresh --resolution` is refused and the concluding commit is refused with
  `resolution_not_captured`. The commit is never accounted for as qualified.
  Start the merge with the wrapper. It may then be concluded with
  `--continue`, and the installed `pre-commit`/`post-commit` hooks check and
  account for that commit (19.03).
- **Exact result binding.** When the named case is a `git.integration`, the
  `pre-merge-commit` and `pre-commit` checks compare the merge in progress
  with the qualified integration, not with an ordinary staged commit:
  - the tree of the index Git hands the hook equals the qualified
    `result_tree`, which is a captured resolution once one exists;
  - HEAD is the destination tip;
  - for a concluding merge commit, MERGE_HEAD is the source tip;
  - for a squash commit, a squash is staged with no MERGE_HEAD;
  - an uncaptured conflict resolution is refused (`resolution_not_captured`);
  - the named preparation is still usable, or, with only a case named, the
    case is ready.

  Git writes MERGE_HEAD only after `pre-merge-commit`, so that hook cannot
  see the merged commit. It says so. Both parents are verified when
  `post-merge` observes the commit. A refusal stops Git before the merge
  commit and leaves the merge in progress.
- **Same accounting path.** `post-merge` reuses the post-commit accounting
  (14.03), including spool first, request IDs derived from case, action, commit
  and hook, `hooks replay`, and unmatched entries for merges without a named
  prepared action. The `git.merge`, `git.fast_forward` and `git.squash` action
  adapters verify the outcome. The wrapper converges on the hook's record.
- **Squash is not consumption.** A staged squash is not an action outcome.
  Nothing is observed, consumed or spooled for it, whether or not an action is
  named. Only the later commit is the `git.squash` outcome.
- **Coverage is reported, not assumed.** `hooks status` lists in `accounting`
  only the owned, unchanged hooks this Git runs, and lists in `not_covered`
  the gaps: conflicted merges before their commit, nothing before a
  fast-forward or squash, `--no-verify` (which skips `pre-commit` and
  `pre-merge-commit`), and rebase, cherry-pick and `am`.

## Reference-transaction verification (14.05)

The optional `reference-transaction` forwarder (Git 2.28 or later) checks
the final ref update of an action. It does this only when the environment
carries an action token (`LEDGISLATE_QUALIFICATION` and `LEDGISLATE_ACTION`,
which the wrapper exports).

- **Absent token: explicit policy `allow-unchecked`.** Without a token the
  installed script exits before starting Python. Fetch, reset, rebase, gc and
  every other ref update proceed unchecked, and no action is guessed for
  them. `hooks status` reports this as
  `reference_transaction_without_token`.
- **Owned, matching scope only.** Only lines updating the prepared action's
  ref are in scope (`HEAD` for a detached commit). Within those, only an
  update *from the prepared HEAD* is the action's transition. An all-zero
  old value means the ref's current value. Other refs (tags, notes,
  `ORIG_HEAD`, `AUTO_MERGE`, remote-tracking refs, rebase intermediates) and
  an update of the ref from any other value, such as a stale token after the
  action finished, are never blocked. A token naming no usable preparation
  is reported and not enforced.
- **Prepared phase decides.** At `prepared`, the in-scope update is refused
  (exit 1, so Git aborts the whole multi-ref transaction) when:
  - the preparation is no longer usable (reset, policy or selection change,
    expiry, cancellation or case closed);
  - the proposed new value is not the prepared outcome: for `git.commit`,
    tree and parents; for `git.merge`/`git.squash`, `result_tree` and
    `result_parents`; for `git.fast_forward`, the source tip;
  - the update deletes the ref, or makes it symbolic.

  `committed` and `aborted` are only reported. `preparing` and unknown
  phases are passed through.
- **Never the accounting.** Nothing is recorded or spooled here.
  Observation and finalization stay with `post-commit`/`post-merge` and the
  wrapper. A refusal turns a racing reset into a verified abort (the ref
  never moved) instead of a commit judged `observed-unqualified` afterwards.
  It does not replace the observation's own reset and epoch checks.
- **Lock ordering.** The callback only reads. It takes no ledger writer lock
  and runs no ref-updating Git command; it only reads objects and refs. Git's
  ref locks and the ledger lock are therefore never held in opposite orders.
  A commit completes even while another process holds the ledger lock, and
  hooks running inside a wrapped commit may start their own unrelated ref
  transactions.

## Checkout and rewrite observations (14.06)

- **`post-checkout`: label and tip hints.** A branch checkout (Git's flag `1`)
  publishes a `checkout.observe` receipt holding:
  - the repository identity;
  - the previous and new HEAD;
  - the label: the checked-out ref, or `detached`.

  A file checkout (flag `0`) moves no tip and records nothing. Identical
  observations (same label and tips) collapse into one, because the request
  identity derives from the facts. Hints are never used to select, refresh,
  reset or clear anything. A hint that cannot be published is reported and
  dropped, since nothing depends on it.
- **`post-rewrite`: mappings through the lineage service.** Git's `amend` or
  `rebase` input is read once and written to the spool first (`hook:
  post-rewrite`, with its exact input). It is then imported through the same
  path as `rewrite import --post-rewrite` (15.02), under the same request
  identity. So the hook, `hooks replay` and a manual import of the same bytes
  converge on one event. On success the entry is removed. If the import cannot
  finish (for example a storage failure), the entry stays `pending` for `hooks
  replay`: this is lost-callback recovery. Input that the lineage rules refuse
  (bad input, version policy or a conflicting mapping) is kept as a `refused`
  entry that changes no lineage. Only `hooks discard` removes it. An
  interactive fixup's internal `amend` callbacks and its `rebase` summary are
  imported one by one, and they agree.
- **No unsafe inference.** No reflog, branch name or newest commit is
  followed. Commits Git did not report (cherry-pick, `am`, a dropped rebase
  commit) get no relation. No check is cleared, no result is reused, and no
  history is reset. Evidence, selections, executions, preparations and
  actions are unchanged.
- **Small, idempotent, nonexecuting.** Forwarders start no process of their
  own and only read Git. They cannot reach the execution or
  maintenance/compaction code, so compaction never runs in a Git callback. A
  forwarder sets `LEDGISLATE_HOOK_ACTIVE` for anything it starts. A hook fired
  inside another forwarder's activity does nothing, so hook activity cannot
  recurse.

See [actions](actions.md), [Git integration](git-integration.md),
[lineage](lineage.md) and [sources](sources.md).
