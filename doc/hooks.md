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

See [actions](actions.md), [Git integration](git-integration.md),
[lineage](lineage.md) and [sources](sources.md).
