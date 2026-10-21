# Explicit reset and clearance epochs

## Contract

Reset means “do not allow the current satisfaction of these checks to qualify the
next action; require new clearance.” It is not evidence deletion, a Git reset, a
source edit, a failure result or a scope waiver. Preserve every historical result,
reason and action use.

A reset resolves exact gate instances in one or more explicitly named open cases.
It requires a nonblank reason, a request ID and the relevant captured revisions.
The interactive CLI may generate and return a request ID; agents retry using it.
Each target's epoch advances monotonically, even if it was already pending, and
its selected result/waiver/not-applicable decision is cleared. A new request is a
new reset; an exact retry advances once. An empty resolved set is an explicit no-op
receipt, not an assertion that checks were run.

```sh
# Implemented (08.03). QUAL is a qualification ID returned by begin or cases.
ledgislate reset --qualification QUAL --gate test/unit \
  --reason "The prior runner used the wrong environment" --dry-run --json
ledgislate reset --qualification QUAL --gate test/unit \
  --reason "The prior runner used the wrong environment" --request-id reset-17
ledgislate reset --qualification QUAL --all \
  --reason "Requalify after repairing the evidence capture setup" \
  --request-id reset-18
```

A dry run returns `expected_revision` and `expected_policy`. Passing both as
`--expect-revision` and `--expect-policy` binds the apply to the reviewed
preview, and a changed case then conflicts.

`--all` freezes every current gate instance in that case, including optional,
pending and disposition-satisfied instances. It never means all repositories or
all historical cases. A policy/population change between preview and apply is a
conflict requiring a new reviewed target set. Future gates start fresh but are not
claimed to have been reset by an earlier operation. Subsets are explicit IDs,
not live filters that expand at publication.

Task 07.01 implements reset proposals in `domain.resets`.
`preview_reset(book, case, targets, reason=...)` resolves targets (a definition
name to all its current instances, an instance ID to itself, `all` to every
current instance) and refuses unknown, duplicate or overlapping names as a
whole. It lists each target's old and new epoch, the selections and decisions
cleared, and every consuming gate made stale with its consumes path, and
captures the case and policy revisions. `apply_reset(..., request_id=...)`
applies it only if those revisions are unchanged; an exact retry is a no-op,
reusing the request ID for another reset conflicts, and an empty scope is
recorded as an explicit empty receipt. Results, candidates and evidence are
untouched, and dependents keep their own epochs.

## Late results and imports

A run ticket captures the current epoch at start. If a reset occurs before the run
finishes, its result can be retained as an old-epoch historical attempt, but cannot
clear the new epoch. Do not assign the current epoch when the report is attached.
The same rule applies to imported reports and queued bulk operations.

A new assertion may be made after reset where policy permits manual evidence, but
must be labeled a new assertion, not a reclassified direct execution. Reattaching
the same old report cannot make it a new observed run. There is no force option
that removes epoch validation. An explicitly permitted waiver remains possible
and visibly distinct from passing the check.

An exact content revert or history-rewrite mapping does not defeat an epoch.
There is no automatic “undo reset” or search for an older pass. Requalify with a
new valid result, or record an explicit allowed disposition under the new epoch.

Task 07.02 publishes resets and attempts through `storage.cases.transact`, which
applies a case-book change under the writer lock against the current
generation as one idempotent operation, so separate processes serialize. A
ticket issued before a reset keeps its old epoch: its result is recorded as
history but never selected, so the reset gate stays missing until a ticket
issued afterwards passes. Reattaching the same report as an import of the old
epoch is refused; a new manual assertion under the new epoch is recorded as a
new result. A repeated reset operation returns its original receipt and
advances the epoch once; a new request advances it again.

## Dependent checks

A reset affects exact named epochs. Results that `consume` a reset gate's selected
receipt become stale through their captured prerequisite vector, as do aggregates.
Their own epochs need not change unless they were explicitly named in the reset.
`requires` may block action readiness without claiming a result dependency; `after`
is ordering only. Independent unit checks remain current when integration alone
is reset.

Every reset preview lists direct targets, old/new epochs, cleared dispositions,
transitively stale consumed-result conclusions and invalidated prepared actions.
Derived staleness is mandatory correctness, not an unannounced destructive cascade.
No historical evidence is removed.

Task 07.03 verifies this propagation against the shared evaluator and
[readiness assessment](cases.md#readiness-assessment) without new runtime code:
only explicitly targeted epochs advance; consuming certifications go stale
transitively through consumes paths, as the reset preview lists them; matrix
aggregates over consuming instances become unsatisfied; readiness-only
dependents keep their own current results and are blocked with typed reasons;
`after` edges carry no validity; and requalifying a reset gate does not
silently restore dependents that consumed its old result.

## Dispositions and closed cases

A reset clears stored waivers/not-applicable decisions by default. A deterministic
applicability predicate can still evaluate false for the new epoch and report a
fresh not-applicable evaluation; that is not restoration of the old disposition.
Gates requiring an actual rerun should not use a predicate that exempts the run.

A finalized case is historical and cannot be reset in place. Start a successor
case for new action qualification. A later discovery that the original evidence
was wrong can append a challenge or withdraw the evidence; historical action
receipts remain intact with that later annotation.

## Actions and races

Before external execution, reset invalidates the matching unconsumed preparation.
During an external action, local locks cannot create a distributed transaction.
A reset overlapping an action whose qualification ordering cannot be established
must lead to unresolved or observed-unqualified accounting. It must never result
in a stale green finalization. Preserve actual Git outcome facts and do not advise
repeating a commit merely because accounting is pending.

After a finalized action, subsequent resets in a successor case do not retroactively
alter what the original receipt recorded. See [actions](actions.md) for observation
ordering and the conservative reconciliation rule.

## Required witnesses

Test named/all/pending resets; reset twice with same/different request IDs; late
run/import; integration-only reset; consumed-result diamonds; reset plus stale
completion in one batch; policy population races; exact content revert; rewrite
mapping; prepared-action invalidation; overlap with Git success; and closed-case
refusal. Preserve original results byte-for-byte in all cases.

## Resets in batches

Task 07.04 composes resets with results in the batch protocol
([scripting](scripting.md)). Operations apply in the order written. A reset
raises each named gate's epoch, and later operations in the same request see
the new epoch. The preview lists every epoch change, and all effects publish
together; an interrupted publication is resumed by retrying the identical
request. Fresh results are not imported history, and three rules keep it
that way:

- A `finish` of a ticket issued before a reset is refused, whether the reset
  came earlier in the same request or was published by someone else. A fresh
  ticket and a new run are required.
- A result recorded after a reset of that gate in the same request may not
  reuse evidence that backed the gate's pre-reset results, so a reset cannot
  relabel the old run as new. Outside such a request, re-attaching evidence
  is an ordinary manual assertion with its own provenance.
- A recorded result that imports a run (`"import": {"run", "epoch"}`) must
  claim the gate's current epoch at that point in the request.

## Resets, policy revisions and actions

Task 07.05 connects resets and policy revisions to actions:

- **Preparations.** A reset or policy revision after an action was prepared
  makes `action verify` report `reset` or `policy_changed`. An observation
  recorded afterwards, including one whose verification overlapped a reset,
  is `observed-unqualified` and can never be finalized. An observation
  ordered before a later reset can still be finalized, and its action uses
  link the exact prepared results. A reset never claims to undo a commit.
- **Policy refresh.**
  `ledgislate policy refresh --dry-run [--catalogue FILE] --reason R` shows
  exactly what changes: added, removed and recertified gates, plus any
  narrowings. Applying it needs the dry run's `--expect-revision` and
  `--expect-policy`. Every narrowing must be accepted by name with
  `--accept-narrowing KIND:SUBJECT`; a missing or extra acceptance conflicts.
  Results under a changed contract stay recorded but become stale.
- **Closed cases.** A closed case refuses resets and policy refreshes,
  whether through the CLI or a batch. A challenge to a finalized
  qualification is a new case opened with `begin --successor-of QUAL` in the
  same context; it records its origin and leaves the finalized case and its
  action uses untouched. It adopts only the predecessor's current selections
  whose inputs still match ([23.02](cases.md#carrying-results-forward-2302)),
  never a reset or withdrawn pass; `--no-adopt` starts from nothing.
