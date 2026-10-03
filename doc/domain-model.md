# Domain model and invariants

## Identity graph

A repository registration has a local `repository_id`; each worktree has a
`worktree_id`. A qualification has a `qualification_id`, captured profile and
current candidate reference. Candidate and policy records are immutable. A gate
instance is addressed by qualification plus stable instance ID, optionally derived
from a definition and explicit platform/matrix dimensions.

A gate's current projection contains its `epoch`, selected result or disposition,
and references needed to evaluate current applicability. Attempts and results
retain `candidate_id`, input-contract/fingerprint, origin, original run ticket,
recorded policy, epoch, evidence attachments and consumed prerequisite vectors.
Identity and digest are different fields. A second real result after reset has a
new result identity even when its message and evidence bytes are identical.

## Separate dimensions

Results record `passed`, `failed`, `interrupted` or `not_run`. Applicability reports
`current`, `stale`, `unknown`, `reset_required`, `withdrawn` or `unavailable` with
typed reasons. Requirement policy is `required` or `optional`; current satisfaction
may instead be an explicitly labeled waiver or not-applicable decision. Do not
compress these into a single persisted “done” enumeration.

`ready` is derived across the entire current profile. Every required instance must
have an admissible satisfaction and satisfied readiness prerequisites. A partial
page of gates never defines this population. Aggregate gates are derived from
exact member identities and their current effective state.

Task 01.02 implements [frozen profile population binding](profile-resolution.md)
for the shared pure evaluator. Missing runtime rows are inspected against all
captured active instances, and disabled optional instances remain separately
visible. Matrix expansion never detects or drops unavailable host environments.

## Selected-result discipline

Record every attempt outcome. Select a concrete admissible result; do not search
history for any passing outcome when a current result fails. A newer relevant
failure invalidates the optimistic assumption that a prior pass still establishes
readiness. Resolution requires an explicit successful retry/selection policy or
an explicit waiver, never hiding that failure.

Input-equivalence reuse preserves `result.candidate_id`; the reuse/applicability
relation names a later candidate. A result is not relabeled as a new execution.
The still-selected result can become applicable after an exact content revert,
but only without an intervening reset, incompatible policy, evidence withdrawal,
expiry or unresolved relevant failure. No automatic alternate historical result
is selected. Manual reset clears the selection and requires a new epoch.

## Core invariants

INV-01: A pass applies only to its captured inputs or an explicitly verified
input-equivalent projection.

INV-02: The epoch on a selected result/ticket equals the current gate epoch;
manual resets cannot be undone by late completion, import, content revert or rewrite.

INV-03: Recorded result identity, original candidate and origin are immutable.

INV-04: A required unknown or missing obligation cannot count as ready.

INV-05: Consumed-result conclusions bind exact prerequisite identities and epochs;
prerequisite changes propagate staleness, not fictional failed executions.

INV-06: One complete request publishes one coherent generation or an explicitly
recoverable incomplete publication. External commands are excluded.

INV-07: A finalized action identifies exact policy, candidate, result vector and
verified external outcome. No newest-HEAD inference substitutes for this binding.

INV-08: Historical action receipts survive later resets, policy edits, branch
renames, rewrites and ordinary retention unchanged. Later challenges append facts.

INV-09: Retention modifies availability/representations and cannot increase the
claimed strength of provenance or recreate deleted original bytes.

INV-10: Ordinary inspection does not initialize, repair, run code, fetch or compact.

INV-11: All finite admitted gates/inputs/dependencies participate in correctness.
Resource exhaustion is an explicit failure/unknown result, never silent omission.

INV-12: Local state and evidence do not need a source Git commit or hidden Git ref.

## Dependencies

`requires` gates readiness/use. `after` gates start ordering only. `consumes` says a
result certifies an exact upstream result/artifact and therefore participates in
validity propagation. Every consumes relation also entails the needed readiness
condition; after alone never does. Organizational grouping and display order do
not create validity edges. Use iterative graph algorithms for arbitrary finite
depth and return exact edge-kind cycle witnesses. Task 01.03 implements these
[graph contracts](dependency-graphs.md), including authored instance mapping and
separate readiness and validity explanations in the shared evaluator.

See [lifecycle](lifecycle.md), [reset](reset.md), [invalidation](invalidation.md)
and the machine [requirements map](../spec/requirements.json).
