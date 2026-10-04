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
every instance disposition, every edge and every contract. `presentation_id`
covers the profile and gate titles only. Identities are SHA-256 over canonical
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
| Title only | `presentation` change; every result retained |
| Acceptance prose, inputs, evidence, input rule or runner | That gate's selection becomes stale |
| Requirement tightened, or `requires`/`after` edge added | Result retained; readiness follows the new policy |
| `consumes` edge added or removed | Dependent result stale until it certifies the declared set |
| Gate added | Missing obligation; the case is not ready |
| Gate removed or disabled | Runtime row dropped; results stay in history |

Every recorded result is retained verbatim. No history search or relabeling makes
an older report satisfy a changed contract. An identical revision is a no-op.
A refresh cannot change the profile ID or action; that needs a new case.

## Scope decisions

A revision that demands less than the previous one needs a `ScopeDecision` with a
reason and exactly the computed `Narrowing` values, no more and no fewer:

- `gate_removed`: a required instance left the active population;
- `requirement_weakened`: a required instance became optional;
- `relationship_removed`: a surviving gate lost a `requires` or `consumes` edge;
- `empty_profile_allowed`: the profile newly permits an empty population.

Removing an optional gate, dropping an `after` edge or tightening a requirement
needs no decision but is still recorded.

## Receipts and history

Each applied refresh appends a `PolicyRefresh` receipt holding the revision, the
reason, the complete previous snapshot, the exact change, retained and
to-recertify selections, the scope decision and the epoch of every retired gate.
A gate restored by a later revision resumes one epoch beyond its retired epoch
with an incomplete projection, so a ticket issued before its removal cannot
satisfy the restored obligation.

A closed qualification refuses refresh. A prepared action keeps the qualification
it captured, including its original snapshot, and `validate_preparation`
conflicts once a refresh intervenes. Refresh never edits a historical action.

## Limits

Durable storage of snapshots and receipts, request deduplication, input-rule
compilation, runner definitions, reset composition (07.05) and public authoring
proposals (01.05) remain their own tasks. See [testing](testing.md#policy-revision-checks).
