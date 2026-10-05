# Action preparation, observation and finalization

## Separate three facts

A gate result passed. A candidate is ready under a profile. An external action
actually occurred using that candidate. Ledgislate records these separately.
Finalization is the ledger equivalent of consuming a qualification; it is not a
second Git commit or a hidden evidence commit.

An action descriptor names its kind, candidate, expected external state, repository
and worktree (where relevant), intended parameters and verification contract.
Preparation freezes the profile revision, exact gate-instance population, selected
result/disposition vector, epochs, input fingerprints and action preconditions.
It pins required evidence and returns an action ID. Preparation is not an indefinite
permission: expiry, reset, input drift or policy changes invalidate it.

## State machine

```text
prepared → observed → finalized
    │           ├── unresolved
    │           └── observed-unqualified
    ├── aborted
    └── unresolved
```

`observed` records actual external facts before the final verification decision.
A no-op action outcome is explicit and need not consume a case. `aborted` requires
support that the action did not produce the intended outcome; missing observation
alone is not proof of abort. `observed-unqualified` records success outside a valid
qualification rather than rewriting history to look green.

## Verification

A Git commit verifier checks the actual object tree, parents and policy-relevant
metadata against the prepared descriptor. A ref-update verifier checks old/new
references and expected operation context. An artifact verifier checks actual
manifest/digest and destination conditions. Caller-supplied IDs are claims to be
verified; newest HEAD or a familiar branch label is never enough.

A result reused from another candidate retains its original provenance. The
preparation binds the verified applicability relation to the exact final candidate,
not a fabricated new run. A finalization cannot silently substitute another
selected result or waiver after preparation.

## Reset and concurrency ordering

A prepared permission becomes invalid when one of its captured epochs or input
bindings changes. Before the external call, the wrapper verifies that permission.
It cannot hold a ledger lock across Git, because hooks may re-enter the ledger.
Optional narrowly scoped reference callbacks improve the last verification point,
but do not create a transaction with arbitrary workspace activity.

An observation must be recorded against a still-valid preparation and verified
outcome, with a durable ordering witness sufficient for the claim. When reset
overlaps the action and no such ordering can be established, preserve the observed
Git outcome and classify it unresolved or observed-unqualified. Do not infer that
a wall-clock timestamp proves the reset happened later. A preparation is not a
validity lease that allows ignoring subsequent resets.

A durable verified observation recorded before a later reset may be finalized from
its frozen verified facts. A mere commit object found after a crash is weaker: if
an intervening reset destroyed provable ordering, reconciliation cannot manufacture
qualified consumption. Conservative refusal is preferable to rewriting evidence.

## Crash outcomes and responses

| Failure point | Required behavior |
|---|---|
| Before Git invocation | Preserve/cancel preparation; no action claim. |
| Git reports failure with no matching result | Record verified abort/failure; keep open case. |
| Git succeeded; observation/finalization failed | Report external success and pending ledger reconciliation; never advise a second commit. |
| Mismatched result after Git success | Record actual outcome as observed-unqualified/unresolved; no automatic amend/reset. |
| Finalized; stdout lost | Exact request returns original receipt; do not repeat Git. |
| Ambiguous external state | Keep unresolved with exact missing facts. |

Wrappers expose separate `external_outcome` and `ledger_outcome`, including an
operation/request identity even on partial completion. Optional hooks call the same
services and deduplicate observations. Compaction pins all data needed for recovery.

## Generic extension

A trusted action adapter describes capabilities and verifies an observed outcome.
It receives immutable values, not mutable storage handles. Loading/execution is
explicit and outside locks. A local artifact-publication adapter demonstrates that
this model is not hard-coded to commits. Cross-root transactions, remote-host merge
enforcement and automatic external action retries are not in scope.

See [hooks](hooks.md), [Git integration](git-integration.md),
[reset](reset.md) and [storage/recovery](storage-and-recovery.md).

## Implemented action states

Task 11.01 adds `ledgislate.domain.action_states` (state machine version 1).
`intent_of` freezes what a preparation means: the action ID and kind, the
repository and worktree scope, the candidate, the expected external state,
the frozen policy, and the selected result of every gate. Readiness alone
produces no intent; a qualification that is ready but not prepared authorizes
nothing.

| From | Permitted next states |
|---|---|
| `prepared` | `observed`, `aborted`, `unresolved`, `observed-unqualified` |
| `unresolved` | `observed`, `aborted`, `unresolved`, `observed-unqualified` |
| `observed` | `finalized` |
| `finalized`, `aborted`, `observed-unqualified` | none (terminal) |

`observe` applies one verified observation, moving the record to the state
that observation derives. Repeating the same outcome with the same derived
state changes nothing; the same outcome with a different state, or an
observation of another action, is a conflict. Only `observed` can be
`finalize`d, so an unknown, overlapping, unmatched or failed outcome never
becomes a successful finalization. Repeating `finalize` on a finalized record
changes nothing.

A qualified success records a `ResultDescriptor` whose facts are fixed per
kind:

| Kind | Facts |
|---|---|
| `git.commit` | `commit`, `parents`, `tree`, `ref` |
| `git.fast_forward` | `ref`, `old`, `new` |
| `artifact.publish` | `destination`, `digest`, `size` |

A result of the wrong kind is refused. Durable storage of action records and
the adapters that produce verified observations come later, in 11.02 onward.
