# Policy revisions and explicit refresh

Task 01.04 freezes the effective policy of a qualification when it is created
and changes it only through an explicit, receipted refresh. These are pure
internal operations over supplied catalogue bytes and admitted facts. They do not
discover configuration, compile input rules, run commands or publish ledger state.

## What a revision captures

`services.policy.capture_policy(source, profile_id, input_rules=(), runners=())`
resolves one profile and returns a self-contained `domain.policy.PolicySnapshot`:
the complete population, the dependency graph and one `GateRevision` per active
instance. A gate revision keeps the title, acceptance prose, input contract,
evidence policy, requirement disposition, the identity of every input rule its
contract names and its runner definition identity. Rule and runner identities are
supplied facts; a declared input name without one stays explicitly unbound and
never equals a later bound rule. A fact naming nothing in the profile rejects.

Each gate revision has a `contract` digest over what a result certifies:
acceptance prose, inputs, evidence policy, rule identities and runner. The
snapshot `id` is the semantic revision over profile, action, empty-profile policy,
every instance disposition, every edge and every contract. Task 22.02 also
includes an optional per-required-instance maximum gate weight. `presentation_id`
covers the profile/gate titles and authored gate weight estimates. Identities are SHA-256 over canonical
JSON and are rechecked whenever a snapshot is admitted, so an edited snapshot
cannot keep its old identity. Definition order, member order and profile prose
are not part of either identity.

## Freezing at creation

`create_qualification(qualification, source, profile_id, ...)` binds a new
qualification to the captured revision. `policy_id` becomes the snapshot ID and
each runtime gate takes its revision's contract, requirement and relationships.
Only a qualification without results can be frozen. Ordinary replacements,
`record` and `reset` cannot swap, drop or reorder the snapshot or its receipts.

The shared evaluator already reports a selected result whose contract differs
from its gate as `stale`. A result therefore qualifies only the revision it was
recorded under; recording an old-contract report after a refresh leaves the gate
stale rather than current.

## Refresh

`preview_refresh` returns a `PolicyChange` with the exact added and removed
instances, added and removed edges, per-gate changed aspects and every scope
narrowing. `propose_refresh` applies a revision to an open qualification and
requires the caller's `expected_revision` and `expected_policy_id`; a concurrent
record, reset or refresh conflicts and leaves the supplied value unchanged.

| Change | Effect on existing results |
| --- | --- |
| Title or authored weight estimate only | `presentation` change; every result retained |
| Maximum gate weight added or changed | Semantic policy change; gate contracts and results retained, target support checked |
| Acceptance prose, inputs, evidence, input rule or runner | That gate's selection becomes stale |
| Requirement tightened, or `requires`/`after` edge added | Result retained; readiness follows the new policy |
| `consumes` edge added or removed | Dependent result stale until it certifies the declared set |
| Gate added | Missing obligation; the case is not ready |
| Gate removed or disabled | Runtime row dropped; results stay in history |

Every recorded result is retained verbatim. No history search or relabeling makes
an older report satisfy a changed contract. An identical revision is a no-op only
after checking that its required weights still support its ceiling.
A refresh cannot change the profile ID or action; that needs a new case.

`ledgislate policy refresh` also projects every changed or added gate under
its new contract. It uses the case's latest candidate and the current input
policy, with no environment declarations, as a plain refresh without them
would. A result recorded after the revision therefore stays current until its
own inputs change. Before 19.01, the gate kept its old projection. Such a
result went stale at the next refresh even when nothing it reads had changed,
until an operation trace found it.

A state root may follow a repository-tracked catalogue (23.03). `status` and
`check` then report its pending difference from each open case's frozen
policy, and `policy refresh` applies it from the case's candidate; see
[repository-tracked catalogue](configuration.md#repository-tracked-catalogue-2303).
Tracked input rules (26.01) are frozen per case the same way. A refresh that
changes them reprojects every gate and records the rules revision beside any
catalogue change; see
[repository-tracked input rules](configuration.md#repository-tracked-input-rules-2601).

## Scope decisions

A revision that demands less than the previous one needs a `ScopeDecision` with a
reason and exactly the computed `Narrowing` values, no more and no fewer:

- `gate_removed`: a required instance left the active population;
- `requirement_weakened`: a required instance became optional;
- `relationship_removed`: a surviving gate lost a `requires` or `consumes` edge;
- `empty_profile_allowed`: the profile newly permits an empty population;
- `weight_limit_relaxed`: the profile's maximum gate weight is raised or removed
  (the subject is the exact profile ID).

Removing an optional gate, dropping an `after` edge or tightening a requirement
needs no decision but is still recorded.

## Receipts and history

Each applied refresh appends a `PolicyRefresh` receipt holding the revision, the
reason, the complete previous snapshot, the exact change, retained and
to-recertify selections, the scope decision and the epoch of every retired gate.
A gate restored by a later revision resumes one epoch beyond its retired epoch
with an incomplete projection, so a ticket issued before its removal cannot
satisfy the restored obligation.

For a bounded target, the receipt also retains its full required weight check,
including exact durations, provenance, derivation rules and contributing run IDs.
A scope decision cannot approve a target that still exceeds its limit or has
unknown required costs. Explicit population/estimate/ceiling changes can make a
supported target; required instances are never silently filtered. Case-aware
refresh uses current captured weights and the durable CLI rechecks inside the
transaction. Later measured growth remains an explicit diagnostic and does not
change readiness. See [maximum-weight policies](weight-limits.md).

A closed qualification refuses refresh. A prepared action keeps the qualification
it captured, including its original snapshot, and `validate_preparation`
conflicts once a refresh intervenes. Refresh never edits a historical action.

## Limits

Durable storage of snapshots and receipts, request deduplication, input-rule
compilation, runner definitions, reset composition (07.05) and public authoring
proposals (01.05) remain their own tasks. See [testing](testing.md#policy-revision-checks).
