# User workflows

All `ledgislate` commands below are proposed production syntax. They demonstrate
required behavior; only the Queuetie/scaffold commands in the root README run now.

## Minimal patch qualification

```sh
ledgislate init --state-root ../agent-state/ledgislate
ledgislate begin --profile commit --candidate index
# Receive qualification and candidate IDs; use those exact IDs below.
ledgislate done test/unit --qualification Q42 --candidate C1 \
  --file /tmp/unit-results.json --message "Unit obligation satisfied"
ledgislate done review/diff --qualification Q42 --candidate C1 \
  --message-file /tmp/review.txt
ledgislate done package --qualification Q42 --candidate C1 \
  --directory /tmp/package-verification
ledgislate check --qualification Q42 --for git.commit --json
ledgislate git commit --qualification Q42 -- -m "Implement the change"
```

The final wrapper returns a verified action receipt or separate external/ledger
failure facts. The examples do not claim that attaching any file proves tests ran;
each gate's evidence policy controls what those attachments can establish.

## Integration-only edit

Start with both unit and integration cleared for C1. Edit and stage
`test/integration/test_sync.py`. `impact` shows unit retained under its source,
shared and unit input projection; integration stale because its selected test
population changed. `refresh` records C2 without modifying old result candidate IDs.
Run or import a genuinely new integration result, then check readiness again.
Changing `test/support/fixtures.py` would instead invalidate both.

## Explicit reset

The agent discovers that the runner environment was wrong. Reset integration alone
with a reason and request ID. Its epoch advances. Unit remains current unless it
consumes that result. An old integration run finishing now remains historical and
cannot clear the new epoch. A valid new attempt or visibly permitted waiver is
needed. `reset --all` freezes every instance in the case and follows the same rule.

## Bulk import

A temporary script reads a detached snapshot and structured reports, verifies the
original report candidate/ticket/epoch, captures their files/directories and submits
one exact batch. Preview lists every gate and outcome. A mismatched last report
rejects the entire logical request. The script retries the same request ID if
output is lost. It never edits `state.json` or changes a report's provenance tag.

## Branch to integration

First qualify source-scoped branch obligations. Open a separate integration case
against the exact destination tip and capture the proposed merge result. Link
applicable source evidence explicitly. Target movement invalidates context-sensitive
gates. A clean merge, conflict-resolved merge, fast-forward and squash-then-commit
have distinct observed action receipts; neither a branch name nor source-only tests
substitute for result qualification.

## Crash after Git success

Git created commit X, but the ledger process died. The next invocation finds the
prepared action and retained observation/recovery data. It verifies X's tree,
parents and relevant metadata rather than choosing newest HEAD. Where ordering and
bindings are provable, reconciliation finalizes once. Where an intervening reset
makes the claim unprovable, it records unresolved/observed-unqualified facts. It
never creates another commit simply to repeat the handoff.

## Rewrite and evidence aging

An amend/rebase callback or explicit mapping import adds old/new relations. Original
action receipts remain unchanged. Input-equivalent source checks may be reusable,
but changed integration/metadata obligations require requalification and reset
epochs still apply. Later maintenance compresses, reduces or deletes eligible
payloads. History continues to identify what was used and explicitly states whether
original bytes remain available.

See [example inputs](../examples/README.md), [reset](reset.md),
[Git integration](git-integration.md) and [retention](retention.md).

## Branch to integration, implemented (13.01)

```sh
ledgislate begin --repository /abs/repo --profile commit --branch feature --request-id b1
ledgislate begin --repository /abs/repo --profile commit \
  --integrate feature --into main --mode merge --request-id i1
ledgislate link --qualification INTEGRATION --from BRANCH --gate test/unit --request-id l1
```

Each `begin` returns its qualification ID. A link succeeds only where the
proposed integration keeps the inputs the branch result qualified.
Integration-bound gates are qualified in the integration case itself. After
the destination moves, `refresh --qualification INTEGRATION --repository
/abs/repo` stales what changed. See
[branch and integration cases](integration-candidates.md#branch-and-integration-cases-1301).

## Merging and resuming a conflicted merge (13.03)

Qualify the integration case. Then run `ledgislate git merge --qualification
INTEGRATION --repository /abs/repo --request-id m1`.

On conflicts, or with `--no-commit`, the receipt is `handed_off` with an
action ID. To finish:

1. Resolve and stage the conflicts.
2. Run `refresh --resolution`.
3. Requalify the stale gates.
4. Run `git merge --continue --action ACTION --request-id m2`.

Use `--abort --action ACTION` to abandon the merge. See the
[wrapped merge](merge-wrapper.md).

## Capturing a supported commit invocation (12.01)

Use the [implemented invocation workflow](commit-invocations.md) with explicit
`begin/refresh --commit-args` JSON, absolute invocation directory and optional
alternate index. `commit-modes --json` is metadata-only. Refresh, impact and
action preparation/preflight preserve the selected invocation; use the returned
qualification ID to continue an alternate-index case without selecting the
default-index case. This captures and verifies inputs through the shared ledger,
not an automatic replacement for the user's `git commit` command.

## Wrapping the commit itself (12.02)

`ledgislate git commit --repository ABS --request-id ID -- ARGS` prepares the
action for exactly `ARGS` and runs the real Git once. It then verifies and
finalizes the produced commit, or records a verified abort. After a crash,
repeat the same request ID: Git is not run again. See the
[wrapped commit](commit-wrapper.md).
