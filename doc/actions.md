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
state changes nothing. An outcome recorded as `unresolved` may later be
resolved once its facts become conclusive. A definite judgment of an outcome
is never revised, and an observation of another action is a conflict. Only `observed` can be
`finalize`d, so an unknown, overlapping, unmatched or failed outcome never
becomes a successful finalization. Repeating `finalize` on a finalized record
changes nothing.

A qualified success records a `ResultDescriptor` whose facts are fixed per
kind:

| Kind | Facts |
|---|---|
| `git.commit` | `commit`, `parents`, `tree`, `ref` |
| `git.merge` | `commit`, `parents`, `tree`, `ref` (13.03) |
| `git.squash` | `commit`, `parents`, `tree`, `ref` (13.04; single parent) |
| `git.fast_forward` | `ref`, `old`, `new` |
| `artifact.publish` | `destination`, `digest`, `size` |

A result of the wrong kind is refused. Durable storage of action records and
the adapters that produce verified observations come later, in 11.02 onward.

## Implemented preparation

Task 11.02 adds `ledgislate.domain.preparations` and three CLI commands.

`action prepare --action ID [--kind K] [--ttl SECONDS]` works through these
steps, without holding a lock across them:

1. Capture the current candidate, and the repository's HEAD commit and ref as
   the expected external state.
2. Pin the evidence behind every selected result with a storage hold that
   expires with the preparation (600 seconds by default). Evidence that cannot
   be read is `not_ready`.
3. In one transaction, refresh the case if the candidate changed, reassess
   readiness with current evidence availability, and record a `Preparation`.
   The preparation holds the intent (11.01), the case revision, every gate's
   epoch, the candidate content, the pins and the expiry.

A failed preparation releases its pin. An exact retry replays. Another request
for the same action ID is a conflict. Preparation never executes the action,
closes the case or records an action use.

`action verify --action ID` captures the candidate and HEAD again. It exits 0
when the preparation is still usable, and otherwise exits 1 with every
problem code:

| Code | Meaning |
|---|---|
| `cancelled`, `consumed` | the preparation is no longer active |
| `expired` | its lifetime has passed |
| `case_<state>` | the case is no longer open |
| `reset` | a gate's epoch changed |
| `selection_changed` | the selected results differ |
| `policy_changed` | the frozen policy was revised |
| `candidate_changed` | the captured or current candidate differs (stale input) |
| `external_state_changed` | HEAD or its ref moved (ref drift) |
| `revision_changed` | any other recorded change to the case |

Expiry is checked against the clock rather than stored.

`action cancel --action ID --reason TEXT` records the cancellation and
releases the pins. Consuming a preparation by observing and finalizing an
action comes later, in 11.03 onward.

## Implemented observation and finalization

Task 11.03 adds `action observe --action ID --commit OID` and
`action finalize --action ID`.

**Observation.** The claimed commit only says where to look. The Git verifier
(`adapters/git/verify.py`) reads the object's actual tree and parents and the
prepared ref's current value. Inside the transaction, the preparation's
validity is rechecked (`problems`), and `domain.observations.derive` decides
the state:

| Facts | State | Reason codes |
|---|---|---|
| no such commit | `unresolved` | `object_missing` |
| the claim names the prepared HEAD | `unresolved` | `commit_is_prepared_head` |
| the ref does not point at the commit | `unresolved` | `ref_not_at_commit` |
| tree or parents differ from the prepared candidate | `observed-unqualified` | `tree_differs`, `parents_differ` |
| the preparation was invalidated first | `observed-unqualified` | its problem codes, e.g. `reset` |
| otherwise | `observed` | none |

The actual facts are kept as the result descriptor, even when unqualified. A
repeated observation of a judged commit, such as a late post-commit hook,
returns the original judgment. With only `--repository`, these commands find
the context's case that holds the preparation, even after finalization
unselected it.

**Finalization.** `action finalize` accepts only an `observed` record. It
marks the record finalized with a receipt (request ID and time), consumes the
preparation, and closes the case. The case's action uses are linked to the
exact prepared results, even if a later reset changed the current
selections. It also releases the pins. A retry with the same request ID
replays. Any other request reports `already_finalized` with the original
receipt.

## Implemented diagnosis and reconciliation

Task 11.04 adds `action diagnose` (read-only) and `action reconcile`. Both
start from the durable preparation and action record. They read the prepared
ref's current value and inspect that one commit. No history is searched, and
nothing is fetched or written to the repository.

| Diagnosis | When | Advice |
|---|---|---|
| `not_performed` / `not_performed_expired` | the ref is still at the prepared HEAD | perform the action or cancel, or prepare again |
| `external_succeeded_ledger_pending` | the ref names a commit with exactly the prepared tree and parents | reconcile; do not perform the action again |
| `ambiguous` | the ref moved elsewhere, for example past the action or to a partial commit | do not perform it again; reconcile with `--commit` |
| `observed`, `finalized`, `observed-unqualified`, `aborted` | the record's own state | finalize, nothing, or investigate |

No diagnosis after the ref has moved advises performing the action again. The
newest HEAD counts as proof only when it matches exactly. An older commit must
be named with `--commit` and be reachable from the ref.

`reconcile` records what is proven and finalizes it in one transaction. It
records an unproven move as an `unresolved` observation (reason `ambiguous`),
which it keeps rather than guesses about. It changes nothing when the action
has not happened or is already settled. Competing reconciliations produce a
single finalization: later ones report `already_finalized`, or fail with a
retryable lock conflict.

## Action adapters and artifact publication

Task 11.05 makes verification pluggable through the public, trusted protocol
`ledgislate.ports.actions.ActionAdapter`. The caller always performs the
action; the ledger never does. An adapter only:

- describes the expected external state at preparation (`expected_state`);
- recomputes that state for `action verify` (`current_state`);
- inspects an outcome, or the destination as it is now (`verify`), returning
  a `Verification` whose status is `absent`, `not_performed`, `elsewhere` or
  `present`, with result facts and mismatch codes.

Observation, finalization, diagnosis and reconciliation apply the same domain
rules to every kind. Readiness, resets, evidence pins and recovery are
therefore identical for Git and non-Git actions. Adapters are selected
explicitly by the action kind and imported only then; they run before any
ledger lock is taken.

`git.commit` is now one such adapter. `artifact.publish` is a second one, for
a local destination file in a file-set case. It is prepared with
`--destination ABS --artifact REL`. The artifact's expected digest is the
captured candidate's own inventory identity for that path, rechecked against
the bytes on disk. The preparation also records the artifact's size and what
the destination held before.

| Destination afterwards | Verification |
|---|---|
| unchanged since preparation | `not_performed` |
| removed, when it existed before | `absent` |
| exactly the qualified bytes | `present` |
| other bytes | `present` with `digest_differs` |
| not a regular file | `present` with `destination_not_regular_file` |

Writing the destination before the action makes `action verify` report
`external_state_changed`. No hosted release integration is included.
`tests/action_conformance.py` is the conformance harness every adapter must
pass; it runs for both adapters.

## Invocation-aware Git inputs (12.01)

[Effective invocation capture](commit-invocations.md) supplies the existing
preparation and object-verification operations with a native tree, parents, exact
argv, directory and index. Preparation recaptures the same selection; preflight
remains read-only. A real hook changing the produced tree yields an
observed-unqualified receipt, not successful clearance consumption. This member
does not add a wrapper or claim final commit metadata/amend qualification.

## Wrapped commit (12.02)

`ledgislate git commit -- ARGS` composes `action prepare` (with explicit
`--commit-args`), one real Git run with no lock held, then `action observe` and
`action finalize`. Durable `launch` and `exit` records under the wrapper's
request ID mean Git runs at most once per request. A Git failure with the ref
unchanged records `aborted` and cancels the preparation. Git success followed
by a ledger failure is reported as `pending`, and the exact retry settles it.
The receipt keeps `external_outcome` and `ledger_outcome` separate. `action
prepare` and `action verify` accept `--commit-args` to bind an explicit
invocation. See the [wrapped commit contract](commit-wrapper.md).

## Produced trees, parents and final metadata (12.03)

The `git.commit` verifier reads the actual commit object: its algorithm-tagged
ID, tree, parent vector and message. Tree and parents are always compared with
the prepared candidate. A correct tree with moved parents is
`observed-unqualified` (`parents_differ`).

Final metadata is compared only when the frozen policy certifies it. An active
gate binds the message by naming the input context key `message`, for example
`"inputs":{"mode":"candidate","context":["message"]}`. The qualified identity
is the prepared invocation's `message` context: the digest of the message
Git's default cleanup builds from its `-m` values. The actual identity exists
only once the commit does, so it is never assumed before the action. Results:

- `message_differs`: a `commit-msg` hook, cleanup configuration or another
  commit changed the message;
- `message_unbound`: no qualified value was available.

Either one makes the observation `observed-unqualified`. `diagnose` then
reports `ambiguous` rather than `external_succeeded_ledger_pending`, and
`reconcile` records the mismatch without finalizing. Nothing resets, amends or
reverts the produced commit. An invocation without `-m` (an editor message)
has no qualified message identity. A message-bound gate is therefore unknown,
and preparation refuses before Git runs.

Without such a gate, message differences are not obligations and do not block
finalization. Author, committer and signature are not yet bindable metadata.
They are not qualified, and nothing claims otherwise.

A claimed commit is a hexadecimal object ID: abbreviated, or tagged with the
repository's object format. A revision expression such as `HEAD` is refused.
A claim tagged with another format, or naming a non-commit object, is
`unresolved` (`object_missing`). The stored result facts remain `commit`,
`parents`, `tree` and `ref`. The message identity travels as verification
metadata and is never stored as a result fact.

## First, detached and amended commits (12.04)

- **First commit.** On an unborn branch, the candidate's `parents` context is
  the explicit empty vector `""`. The expected external state is `head=none`.
  The produced root commit must have no parents; no HEAD is fabricated.
  `--amend` on an unborn branch is refused at capture.
- **Detached commit.** A detached HEAD is prepared with `ref=detached`, and the
  verifier inspects `HEAD` itself. The result fact `ref` is `HEAD`, and no
  branch is moved or consulted.
- **Amend is a rewrite-related action.** The capture's private native
  `git commit --amend` is the oracle for the new tree and for the parent
  vector, which is HEAD's own parents. The candidate context adds
  `amends=<replaced commit>`. The message identity comes from `-m`. With
  `--no-edit` it is the replaced commit's own message after whitespace cleanup.
  Without either, an editor writes it, so it is unknown. `--no-edit` is
  accepted only with `--amend`, and `--amend --only` without paths is the
  native message-only form.
- **Reuse within a case.** A refresh from `--amend -m A` to `--amend -m B`
  changes only the `message` context. Content-scoped results stay current and
  are not re-recorded. A gate bound to `message` becomes stale, and changed
  content makes content gates stale as usual. Reusing results *across* cases
  or related objects is 15.03.
- **Mapping.** A verified amend exposes `rewrite`: `operation=amend`, `old`
  (from the frozen intent), `new` (the verified commit), `source=verified_action`,
  `action` and `qualified`. It appears in action results and wrapper receipts,
  for the later rewrite subsystem (sequence 15). The action that produced the
  replaced commit keeps its case, records, uses and exact replayable receipt.
  The replaced object is not deleted.

A rewrite that reproduces a byte-identical object, so that the ref does not
move, is reported as `pending` (`git_succeeded_without_commit`). It is not
claimed as a rewrite.

## Merge actions (13.03)

The `git.merge` adapter expects the destination branch checked out at the
captured destination tip. It verifies the destination ref's commit against the
integration candidate's `result_tree` (or a captured resolution) and its
`result_parents`, so an unrelated later commit is `observed-unqualified`. A
stopped merge is a durable `MergeHandoff` that carries the action identity
until `--continue` prepares and finalizes it, or `--abort` records it aborted.
See the [wrapped merge](merge-wrapper.md).

## Imported observations (13.05)

`action observe --imported-from SOURCE [--ref REF]` records an outcome
performed elsewhere. It is verified locally, on the named ref, against the
prepared candidate, and is never claimed as local enforcement. The finalization
receipt carries `observation: imported`, `imported_from` and
`local_enforcement: none`. See
[requalifying merge-context changes](integration-candidates.md#requalifying-merge-context-changes-1305).

## Commit races and unverifiable modes (12.05)

The [wrapped commit](commit-wrapper.md#races-and-coverage-1205) refuses before Git:

- non-`git.commit` cases;
- unsupported invocations;
- an invalid preparation at its last pre-launch check (reset, moved ref, drift
  or policy change).

Afterwards the ordering witness is the observation transaction. A reset not
provably after a verified observation leaves the outcome `observed-unqualified`.
A later reset is never undone by finalization. A failed Git with a moved ref
is `unresolved` and attributes nothing. The `commit-modes` matrix and
`coverage` statement make the boundary explicit: native commits outside the
wrapper and explicit observation are not covered.
