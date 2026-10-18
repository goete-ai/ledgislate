# Wrapped Git commit (12.02)

`ledgislate git commit` runs the real `git commit` once and accounts for it as
one action. It composes the existing [action](actions.md) operations:
preparation, observation and finalization. There is no separate wrapper
ledger. Produced tree, parent and bound-message checks (12.03) apply through
the shared observation step. First, detached and amended commits (12.04)
are supported, and an amend receipt includes its `rewrite` mapping. The
reset-race audit (12.05), author/signature qualification and hook
installation (sequence 14) are not claimed.

```sh
ledgislate git commit --state-root /absolute/state \
  --repository /absolute/repository --request-id commit-42 --json -- -m "Add parser"
```

Everything after `--` is the exact argument array **after `git commit`**. It is
not shell-expanded, and the same closed grammar as
[invocation capture](commit-invocations.md) applies. `--repository` is the
absolute invocation directory. `--qualification` names the case, and
`--index /absolute/path` names an alternate index. Options: `--action ID`
(default: derived from the request ID), `--request-id` and `--ttl SECONDS`
for the preparation. Unsupported arguments, such as `--amend`, and an unready
case refuse before Git runs.

## One invocation, one action

1. **Prepare.** `action prepare` recaptures the candidate *with exactly these
   arguments* (`--commit-args`), assesses readiness, pins evidence and freezes
   the expected HEAD/ref. Its request ID is `REQUEST:prepare`. The case's
   profile action and candidate kind must be `git.commit`; anything else is
   refused before preparation.
   Immediately before launch, `action verify` checks the preparation again.
   This happens on every run, including the first. A reset, policy change,
   moved ref or index/source drift since capture cancels the preparation and
   returns `not_launched` without running Git (12.05).
2. **Launch.** A `launch` record is published under the wrapper's request ID
   before Git starts. No ledger lock is held while Git, its hooks and any
   editor run.
3. **Run Git.** The capture's own Git executable runs in `--repository`.
   Standard input and standard error are the caller's, so editors, prompts and
   Git's messages behave as usual. Git's standard output also goes to standard
   error, so standard output carries only the machine receipt (the envelope
   with `--json`, otherwise `key: value` lines). Git's output is never stored in
   the ledger. The exit status or signal is published as an `exit` record.
4. **Settle.** The prepared ref is inspected, not the newest HEAD:
   - ref moved to a commit: `action observe` and then `action finalize`
     (`REQUEST:observe`, `REQUEST:finalize`). A tree or parent mismatch, for
     example from a hook, is `observed-unqualified` and consumes nothing.
   - ref unchanged and Git failed: the action is recorded `aborted` with outcome
     `git-exit:N`, the preparation is cancelled and its pins are released. The
     case stays open.
5. **Complete.** A final receipt is published. Repeating the exact request
   returns it with publication state `replayed`, without running Git.

The receipt has separate `external_outcome` (`succeeded`, `failed`, `unknown`,
`not_run`) and `ledger_outcome` (`finalized`, `aborted`, `observed-unqualified`,
`unresolved`, `pending`, `not_launched`). It also includes `action`, `request_id`,
`argv`, `git` (`exit_status`, `signal`, `interrupted`), `commit`, `reasons`,
`case_state` and `advice`. Exit 0 means `finalized`. Every other settled
outcome exits 1 with outcome `not_finalized`. Refusals before Git use the
ordinary typed errors (exit 2/3).

## Hand-off to cooperating hooks

Git and its hooks inherit `LEDGISLATE_STATE_ROOT`, `LEDGISLATE_QUALIFICATION`,
`LEDGISLATE_ACTION`, `LEDGISLATE_REQUEST_ID`, `LEDGISLATE_REPOSITORY` and
`LEDGISLATE_WRAPPER_PID`, plus `GIT_INDEX_FILE` for an alternate index. Because
no lock is held, a hook may read the case or observe/finalize the outer action
with the ordinary commands:

```sh
ledgislate action observe --state-root "$LEDGISLATE_STATE_ROOT" \
  --qualification "$LEDGISLATE_QUALIFICATION" --repository "$PWD" \
  --action "$LEDGISLATE_ACTION" --commit "$(git rev-parse HEAD)"
```

The wrapper's own observation and finalization then converge on the hook's
judgment and receipt. They never produce a second record. `LEDGISLATE_GIT_WRAPPER`
marks the environment, and a nested `ledgislate git commit` inside a hook is
refused. These variables identify an action for cooperating code; they are not
an authorization mechanism. Installing and owning hooks is sequence 14.
Capture-based commands such as `action verify` still refuse the ambient Git
index override that Git sets for hooks. The installed `pre-commit` forwarder
(14.02) instead treats that index as the explicit effective candidate and
checks the handed-off action; see
[pre-commit candidate checks](hooks.md#pre-commit-candidate-checks-1402).
The installed `post-commit` forwarder (14.03) observes and finalizes the same
action, and the wrapper converges on its record; see
[post-commit observation](hooks.md#post-commit-observation-and-recovery-spools-1403).

## Failure and recovery

| Situation | Result | Retry of the exact request |
| --- | --- | --- |
| Not ready, unsupported argv, nested wrapper | typed error; Git not run | prepares again |
| Preparation invalid at the last check before launch (reset, drift, moved ref, policy change) | `not_launched`, preparation cancelled | replays |
| Profile action or candidate kind is not `git.commit`; active merge; ambient Git location | typed error; Git not run | — |
| Reset while Git runs, or before the outcome is observed | `observed-unqualified` (`reset`); the reset stands | replays |
| Git fails because another commit moved the ref | `failed` / `unresolved` (`ref_moved_after_git_failure`); the other commit is not attributed | replays |
| The same request runs concurrently | Git runs once; the other call is `pending` | settles from the first run |
| Git fails (hook rejection, editor failure, empty message, signing failure, interrupt) and the ref is unchanged | `failed` / `aborted`, case open | replays; use a new request ID to try again |
| Git succeeded, ledger write failed | `pending` with `ledger_error`; no final receipt | settles after any required storage recovery; Git is not rerun |
| Wrapper killed after Git created the commit | no output | observes and finalizes that commit once (`git` is `null`) |
| Wrapper killed after launch, no commit visible | — | `unknown` / `pending` (`git_exit_unknown_no_commit`); never reruns Git |

A pending storage publication left by a failed write must first be resolved by
explicit [storage recovery](recovery.md). That recovery never runs Git.
`action diagnose` reports `external_succeeded_ledger_pending` for a commit that
is made but not yet accounted for, and advises against committing again.
Interrupting the wrapper (SIGINT/SIGTERM) waits for Git to end. The outcome is
then settled and `git.interrupted` is true.

## Races and coverage (12.05)

After the last check, the ordering boundary is the shared observation step. It
rechecks reset epochs, selections and policy under the writer lock. A reset
that may have happened before the outcome was recorded therefore makes it
`observed-unqualified` and is never undone. A verified observation recorded
*before* a reset can still finalize its frozen prepared results. The gate's
reset epoch and missing selection remain, and the action uses name the
pre-reset results. If the wrapper's Git fails and the ref moved anyway, the
commit there is not attributed to the action.

One limit remains. A competing commit that lands after this action's Git
succeeded, but before settlement, is the commit the ref names. Its tree and
parents cannot match the prepared candidate, so it can only be recorded as
non-qualifying, never as finalized.

`commit-modes --json` publishes the `coverage` statement and a `matrix` of
supported modes, refusals and race outcomes. Three things account for
commits: this wrapper, explicit `action observe`/`action reconcile`, and,
since the [optional hooks](hooks.md) (14.x), installed hooks for a native
commit that names a prepared action. Any other native `git commit` is never
inferred or qualified. Installed hooks record it only as unmatched, and with
hooks disabled it is not seen at all. Merges on a hosting service are not
enforced locally; `action observe --imported-from` records them as imported.
The statement was corrected in 19.03: until then it still said that no hooks
are installed.

## Verification

`tests/test_git_commit_wrapper.py` runs each wrapper as a separate process
around the real Git. It covers:

- success, with Git output separated from the receipt and an exact replay;
- the hook hand-off variables;
- human output;
- pre-commit rejection followed by a new request;
- editor failure, an emptied message (cancellation) and an interrupt during
  the editor;
- signing failure through `commit.gpgSign` with a failing `gpg.program`;
- refusals before launch;
- nested hook callbacks: a status read, a refused nested wrapper, and hook
  observation/finalization converging with the wrapper;
- a crash after commit, by killing the wrapper from `post-commit`;
- a crash before exit with no commit;
- a ledger write failure after Git succeeded, with storage recovery and an
  exact retry.

```sh
python3 -B -m unittest discover -s tests -t tests -p 'test_git_commit_wrapper.py' -v
```
