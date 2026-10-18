# User workflows

The blocks marked as executed run unchanged in
`tests/test_end_to_end_workflows.py`. They run from source and from an installed
wheel, with `sh -eu`. The test supplies only these placeholders: `$STATE`, a new
absolute state root; `$REPO`, a repository with `src/`, `test/unit/`,
`test/integration/`, `test/support/` and `doc/` files staged; `$EXAMPLES`, a copy
of [examples](../examples/README.md); and `$WORK`, scratch space. Each command
names its case by repository, so no identity needs copying between commands.

## Minimal patch qualification

<!-- executed: minimal-patch -->
```sh
export LEDGISLATE_STATE_ROOT="$STATE"
ledgislate init --state-root "$STATE"
cp "$EXAMPLES/GATES.md" "$EXAMPLES/ledgislate.toml" "$STATE/"
ledgislate begin --repository "$REPO" --profile commit --request-id begin-1
ledgislate done --repository "$REPO" --gate test/unit \
  --file "$EXAMPLES/example-evidence/unit.json" --request-id unit-1
ledgislate done --repository "$REPO" --gate review/diff \
  --message "Reviewed the exact staged diff" --request-id review-1
ledgislate done --repository "$REPO" --gate test/integration \
  --directory "$EXAMPLES/example-evidence/integration" --request-id integration-1
ledgislate check --repository "$REPO" --json > "$WORK/check.json"
ledgislate git commit --repository "$REPO" --request-id commit-1 -- -m "Implement the change"
ledgislate history --qualification "$(ledgislate cases --json | python3 -c \
  'import json,sys; print(json.load(sys.stdin)["result"]["cases"][0]["id"])')" --json \
  > "$WORK/history.json"
```

The wrapper prepares the action for exactly that invocation and runs Git once.
It then verifies the produced commit and finalizes the case, or reports
separate external and ledger failure facts. Attaching a file does not prove
tests ran. Each gate's evidence policy controls what an attachment can establish.

## Integration-only edit

<!-- executed: integration-only-edit -->
```sh
export LEDGISLATE_STATE_ROOT="$STATE"
ledgislate init --state-root "$STATE"
cp "$EXAMPLES/GATES.md" "$EXAMPLES/ledgislate.toml" "$STATE/"
ledgislate begin --repository "$REPO" --profile commit --request-id begin-1
for gate in test/unit test/integration review/diff; do
  ledgislate done --repository "$REPO" --gate "$gate" --message "passed" \
    --request-id "pass-$gate"
done
printf 'changed\n' >> "$REPO/test/integration/test_sync.py"
git -C "$REPO" add test/integration/test_sync.py
ledgislate impact --repository "$REPO" --json > "$WORK/impact.json"
ledgislate refresh --repository "$REPO" --request-id refresh-1
ledgislate check --repository "$REPO" --json > "$WORK/after-integration.json" || true
printf 'changed\n' >> "$REPO/test/support/fixtures.py"
git -C "$REPO" add test/support/fixtures.py
ledgislate refresh --repository "$REPO" --request-id refresh-2
ledgislate check --repository "$REPO" --json > "$WORK/after-fixture.json" || true
```

`impact` shows unit retained under its source, shared and unit inputs, and
integration and review stale. `refresh` records the new candidate without
changing the candidate IDs of earlier results. Run or import a genuinely new
integration result, then check readiness again. The shared fixture edit
invalidates both test gates.

## Explicit reset

<!-- executed: explicit-reset -->
```sh
export LEDGISLATE_STATE_ROOT="$STATE"
ledgislate init --state-root "$STATE"
cp "$EXAMPLES/GATES.md" "$EXAMPLES/ledgislate.toml" "$STATE/"
ledgislate begin --repository "$REPO" --profile commit --request-id begin-1
for gate in test/unit test/integration review/diff; do
  ledgislate done --repository "$REPO" --gate "$gate" --message "passed" \
    --request-id "pass-$gate"
done
ledgislate attempt start --repository "$REPO" --gate test/integration \
  --request-id old-run --json > "$WORK/old-ticket.json"
ledgislate reset --repository "$REPO" --gate test/integration \
  --reason "The runner environment was wrong" --request-id reset-1
ledgislate attempt finish --repository "$REPO" --outcome passed --message "late" \
  --ticket "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["result"]["ticket"])' \
  "$WORK/old-ticket.json")" --request-id old-finish
ledgislate check --repository "$REPO" --json > "$WORK/after-reset.json" || true
ledgislate reset --repository "$REPO" --all --reason "Requalify everything" \
  --request-id reset-all
ledgislate check --repository "$REPO" --json > "$WORK/after-reset-all.json" || true
```

The agent discovers that the runner environment was wrong and resets
integration alone, with a reason and request ID. Its epoch advances. Unit stays
current unless it consumes that result. The old integration run, finishing
afterwards, stays historical and cannot clear the new epoch. A valid new attempt
or a visibly permitted waiver is needed. `reset --all` freezes every instance in
the case under the same rule.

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

<!-- executed: branch-to-integration -->
```sh
export LEDGISLATE_STATE_ROOT="$STATE"
ledgislate init --state-root "$STATE"
cp "$EXAMPLES/GATES.md" "$EXAMPLES/ledgislate.toml" "$STATE/"
git -C "$REPO" commit --quiet -m "base"
git -C "$REPO" switch --quiet -c feature
printf 'feature\n' >> "$REPO/src/app.py"
git -C "$REPO" commit --quiet -am "feature work"
git -C "$REPO" switch --quiet main
qualification() {
  python3 -c 'import json,sys; print(json.load(sys.stdin)["result"]["qualification"])'
}
BRANCH=$(ledgislate begin --repository "$REPO" --profile commit --branch feature \
  --request-id b1 --json | qualification)
for gate in test/unit test/integration review/diff; do
  ledgislate done --qualification "$BRANCH" --gate "$gate" --message "passed on the branch" \
    --request-id "branch-$gate"
done
INTEGRATION=$(ledgislate begin --repository "$REPO" --profile commit \
  --integrate feature --into main --mode merge --request-id i1 --json | qualification)
ledgislate link --qualification "$INTEGRATION" --from "$BRANCH" --gate test/unit \
  --request-id l1
for gate in test/integration review/diff; do
  ledgislate done --qualification "$INTEGRATION" --gate "$gate" \
    --message "passed on the proposed merge" --request-id "integration-$gate"
done
ledgislate check --qualification "$INTEGRATION" --json > "$WORK/integration.json"
printf 'destination\n' >> "$REPO/test/integration/test_sync.py"
git -C "$REPO" commit --quiet -am "main moves"
ledgislate refresh --qualification "$INTEGRATION" --repository "$REPO" --request-id r1
ledgislate check --qualification "$INTEGRATION" --json > "$WORK/after-move.json" || true
```

Each `begin` returns its qualification ID. A link succeeds only where the
proposed integration keeps the inputs the branch result qualified.
Integration-bound gates are qualified in the integration case itself. Once the
destination moves, `refresh` stales what changed: here integration and review,
while the linked unit result stays current. See
[branch and integration cases](integration-candidates.md#branch-and-integration-cases-1301).

## Merging and resuming a conflicted merge (13.03)

A merge case's profile action is `git.merge`.
[MERGE-GATES.md](../examples/MERGE-GATES.md) is the example catalogue with the
same gates.

<!-- executed: conflicted-merge -->
```sh
export LEDGISLATE_STATE_ROOT="$STATE"
ledgislate init --state-root "$STATE"
cp "$EXAMPLES/GATES.md" "$EXAMPLES/ledgislate.toml" "$STATE/"
git -C "$REPO" commit --quiet -m "base"
git -C "$REPO" switch --quiet -c feature
printf 'feature line\n' > "$REPO/src/app.py"
git -C "$REPO" commit --quiet -am "feature edits app"
git -C "$REPO" switch --quiet main
printf 'main line\n' > "$REPO/src/app.py"
git -C "$REPO" commit --quiet -am "main edits app"
field() {
  python3 -c 'import json,sys; print(json.load(sys.stdin)["result"][sys.argv[1]])' "$1"
}
INTEGRATION=$(ledgislate begin --repository "$REPO" --profile merge \
  --catalogue "$EXAMPLES/MERGE-GATES.md" --integrate feature --into main --mode merge \
  --request-id i1 --json | field qualification)
for gate in test/unit test/integration review/diff; do
  ledgislate done --qualification "$INTEGRATION" --gate "$gate" \
    --message "passed on the proposed merge" --request-id "proposed-$gate"
done
ACTION=$(ledgislate git merge --qualification "$INTEGRATION" --repository "$REPO" \
  --request-id m1 --json | field action)
printf 'resolved line\n' > "$REPO/src/app.py"
git -C "$REPO" add src/app.py
ledgislate refresh --qualification "$INTEGRATION" --repository "$REPO" --resolution \
  --request-id r1
ledgislate check --qualification "$INTEGRATION" --json > "$WORK/resolution.json" || true
for gate in test/unit test/integration review/diff; do
  ledgislate done --qualification "$INTEGRATION" --gate "$gate" \
    --message "passed on the resolution" --request-id "resolved-$gate"
done
ledgislate git merge --continue --qualification "$INTEGRATION" --repository "$REPO" \
  --action "$ACTION" --request-id m2 --json > "$WORK/merged.json"
```

On conflicts, or with `--no-commit`, the merge receipt is `handed_off` with an
action ID. `refresh --resolution` captures the staged resolution, and the
gates it changed must be requalified before `git merge --continue --action
ACTION` commits it, verifies the commit and finalizes the case once. Use
`--abort --action ACTION` to abandon the merge. See the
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
