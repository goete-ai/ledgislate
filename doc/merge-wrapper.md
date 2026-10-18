# Wrapped merge and resumed conflict resolution (13.03)

`ledgislate git merge` performs one `git.merge` action for a `git.integration`
case in `merge` mode whose profile action is `git.merge`. One action identity
runs from the start of the merge through any stopped state, conflict
resolution and requalification to the verified merge commit. It reuses the
[wrapped commit](commit-wrapper.md) phases: durable `launch`/`exit`/`complete`
records, at most one Git run per request ID, no ledger lock held around Git,
Git output on stderr and the receipt on stdout.

```sh
ledgislate git merge --qualification Q --repository /abs/repo --request-id m1 \
  [--message TEXT] [--no-commit]
ledgislate refresh --qualification Q --repository /abs/repo --resolution --request-id r1
ledgislate git merge --qualification Q --repository /abs/repo --continue --action A --request-id m2
ledgislate git merge --qualification Q --repository /abs/repo --abort --action A --request-id m3
```

## Start

The destination branch must be checked out at the captured destination tip,
with no merge in progress. The wrapper merges the exact source tip commit,
never a label. It runs `git merge --no-ff` with the same explicit merge
settings (`-c`) and strategy options (`-X`) that produced the qualified
proposed result. An integration captured with an explicitly chosen
`--merge-base` is refused, because `git merge` cannot use one.

- **Ready, clean integration, no `--no-commit`.** The wrapper prepares the
  action, runs the merge, and finalizes it after verification. The commit's
  tree must be the qualified result tree and its parents exactly the
  destination and source tips.
- **`--no-commit`, or a conflicted (incomplete) integration.** A merge handoff
  (`MergeHandoff`, `history --kind merge_handoff`) is published *before* Git
  runs, so a crash cannot lose the action identity. Then
  `git merge --no-commit` runs. With MERGE_HEAD at the source tip, the receipt
  is `handed_off` (exit 1, outcome `not_finalized`) and lists the conflicted
  paths. This is an intermediate state: nothing is prepared or consumed, and
  the case stays open. If Git does not start the merge, the handoff is
  `aborted`.

## Resolution and requalification

Resolve and stage the conflicts, then run `refresh --resolution`. This needs
the handoff in progress, HEAD at the destination tip, MERGE_HEAD at the
source tip and no unmerged entries. It captures the staged tree from a copy
of the index, which is never refreshed, as the integration's complete result.
The candidate adds context `resolution=index`. Its blobs are retained, so it
can be materialized and run. Any gate whose inputs the resolution changed
becomes stale or missing and must be requalified. An edit made during a
`--no-commit` handoff is treated the same way.

## Continue, abort and boundaries

`--continue --action A` refuses before Git unless all of these hold:

- the handoff for `A` is in progress;
- the repository is still stopped in exactly that merge;
- no conflicts remain;
- a resolution was captured if the merge conflicted;
- the staged index equals the qualified result tree;
- the case is ready.

It then prepares `A` (one preparation per action, reused by later continues)
and runs `git commit --no-edit`. It finalizes only a commit with the qualified
tree and both parents, and the handoff becomes `completed`. A failed commit,
such as a rejecting hook, leaves the merge stopped and the action and
preparation usable for another `--continue`.

`--abort --action A` runs `git merge --abort`. It checks that MERGE_HEAD is
gone and HEAD is the destination tip, records the handoff `aborted`, and
cancels any preparation. The case stays open.

An unrelated later commit can never finalize the merge action, because its
parents are not the destination and source tips. If the merge was aborted
outside Ledgislate, `--continue` refuses, and an explicit `action observe` of
that commit is `observed-unqualified`. Fast-forward and squash are separate
actions (13.04). Requalification explanations are 13.05.

## Fast-forward, squash and no action (13.04)

The integration's mode selects the action kind, and the case's profile action
must match it:

- **`merge` → `git.merge`.** As above.
- **`fast-forward` → `git.fast_forward`.** One step:
  `git merge --ff-only <source tip>`. No commit is created or expected.
  - The result facts are the destination `ref` and its `old` and `new` values.
  - It is observed only when `new` is the source tip; any other value is
    `observed-unqualified` (`new_differs`).
  - A destination that diverged since qualification is refused before Git by
    the preparation's recapture.
  - If the destination moves after the last check, Git's own `--ff-only`
    refusal is recorded `unresolved` (`ref_moved_after_git_failure`). The
    other commit is not attributed.
  - `--no-commit`, `--message`, `--continue` and `--abort` do not apply.
- **`squash` → `git.squash`.** `git merge --squash` only stages content.
  - The start is always a non-consuming handoff: nothing is prepared and the
    case stays open, with SQUASH_MSG and no MERGE_HEAD.
  - Edits are captured with `refresh --resolution` and requalified as for a
    merge.
  - `--continue` prepares `git.squash` and commits with Git's squash message.
    It finalizes only a commit whose tree is the qualified result and whose
    *only* parent is the destination tip.
  - Source and destination context stay in the candidate.
  - Git cannot abort a staged squash. Restore the index yourself (for example
    `git reset --merge`); `--abort` then records the abandonment, and it
    refuses while the index still differs from HEAD.
  - A destination that moves while a squash is staged blocks `--continue`.

When the destination already contains the source, the start is recorded as
`no_action` (exit 0, `external_outcome` `not_run`) without running Git:

- for a merge or squash, the source tip is a merge base;
- for a fast-forward, the tips are equal.

The receipt replays, nothing is prepared and the case stays open.

## Verification

`tests/test_merge_wrapper.py` runs every wrapper call as a separate process
with real Git. It covers:

- a clean merge;
- a `--no-commit` handoff followed by `--continue`;
- a resolution edit that stales checks until they are requalified;
- conflicts, resolution, requalification and `--continue` on one action;
- `--abort` followed by a new start;
- a rejected continue followed by an unrelated commit, which never finalizes
  the action;
- interrupted continue and start, both finalized once by the exact retry;
- refusals before Git for the wrong checkout or the wrong action kind.

`tests/test_ff_squash.py` (13.04) covers:

- a fast-forward with old/new ref facts and no new commit;
- an impossible fast-forward refused before Git;
- `--ff-only` failing under a destination race, recorded `unresolved` and not
  attributed;
- no action for up-to-date fast-forward and merge integrations;
- a staged squash that stays open, then edit, requalify and a single-parent
  commit;
- a squash blocked by a destination move;
- recording an abandoned squash.

With the optional merge hooks installed (14.04), `pre-merge-commit`,
`post-merge`, `pre-commit` and `post-commit` check and observe the same
actions, and the wrapper converges on their records; see
[merge hooks](hooks.md#merge-hooks-with-mode-specific-semantics-1404).
