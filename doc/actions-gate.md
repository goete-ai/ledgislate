# Actions sequence gate

G11.1 accepts the integration of tasks 11.01–11.05, with 07.05, through
`tests/test_actions_gate.py`. Every step runs as a real `python -m ledgislate`
process outside the repository and the state root. Faults are injected by
killing the process (`os._exit`) before or after its transaction, and by
closing its standard output.

**Local artifact publication** (`artifact.publish`, file-set case):

1. The case is prepared against the qualified `src/app.py`.
2. Before the copy, the diagnosis is `not_performed`.
3. A partial copy is diagnosed `ambiguous`.
4. The caller then completes the copy, and the observing process dies before
   recording anything.
5. The diagnosis is now `external_succeeded_ledger_pending`, with advice
   never to repeat the action.
6. Reconciliation finalizes once, linking exactly the prepared results and
   releasing the pins.
7. A second reconciliation changes nothing, and `action uses` finds the one
   use.

**Git commit observation** (`git.commit`):

1. The observing process dies after recording, so the diagnosis is
   `observed`.
2. Finalization publishes, but its stdout is closed (exit 4,
   `output_failed`, `published`). Retrying the request replays the same
   linked results.
3. A late post-commit hook keeps the original judgment.
4. A successor case prepares a second action. A commit that is not the
   qualified tree is diagnosed `ambiguous`, kept `unresolved` by
   reconciliation, and cannot be finalized.

Focused evidence that still applies covers every other row: the transition
model (11.01); preparation expiry, drift and pins (11.02); verified
observation and finalization (11.03); crashes around each step and competing
reconciliations (11.04); the adapter conformance harness for both kinds,
including adapter crashes (11.05); and resets and policy revisions meeting
actions (07.05).
