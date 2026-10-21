# Lifecycle and transition rules

## Qualifications

A new case is open, with a captured profile, candidate and exact gate population.
A case remains open while candidates are refreshed, checks are reset, attempts
finish and applicable selections are revised. Preparing an action does not close
it. A verified finalized action closes the case for that action; an abandoned case
closes without a successful action claim. An unresolved external action remains
explicitly visible and keeps necessary evidence pinned.

A historical closed case is not reused as mutable current work. Start a successor
case linked to its origin. Ordinary archival changes presentation/location, not
result truth or retention permission.

Task 05.01 implements [cases, selection and closure](cases.md); task 05.02 adds
[run tickets and attempt events](cases.md#run-tickets-and-attempts).

**Continuity across commits (sequence continuity).** Evidence stays good
until it is shown not to be. A successor case opened after a finalized action
adopts the predecessor's selected results whose captured inputs still match,
under the same policy, so only affected gates need new work; see
[adoption](cases.md#carrying-results-forward-2302). Adopted selections keep
their original provenance and link to their origin. The explicit way to say
that old evidence no longer counts is
[evidence withdrawal](evidence.md#explicit-withdrawal-2301); gate-level
invalidation remains `reset`.

## Attempts and outcomes

Attempt start issues a captured run ticket. Finish records immutable outcome and
evidence. Cancel/interruption is recorded where known, not converted to passed or
not-applicable. A late result can be historical without being admissible for
current clearance. Same request/body is an exact retry; another attempt has another
identity even if it uses identical evidence bytes.

A selected result is considered for applicability under the current gate epoch and
input contract. Refresh may leave it current, stale or unknown. Reset clears it and
advances the epoch. Result/evidence withdrawal appends a reasoned fact and removes
admissibility without deleting the original record. No normal edit rewrites an
outcome in place.

## Satisfaction and action readiness

A passed applicable selected result may clear a required gate. A waiver or explicit
not-applicable decision may satisfy policy separately, with scope and expiry.
Optional checks may remain unmet, but they still retain their actual status.
Requires edges block readiness/use; after constrains starts; consumes binds result
validity. A result can remain current while use is blocked by a readiness-only
prerequisite. Aggregate gates derive all current member obligations.

## Transition summary

| Event | Result/history | Selected satisfaction | Epoch |
|---|---|---|---|
| Record an admissible new pass | Append result | Explicitly choose according to policy | Unchanged |
| Record failure | Append failure | No silent older-pass fallback | Unchanged |
| Candidate refresh | Preserve origins | Reevaluate current selection | Unchanged |
| Input revert | Preserve origins | Same selected result may regain applicability absent barriers | Unchanged |
| Manual reset | Append reason/targets | Clear targeted choices | Increment targeted epochs |
| Policy change | Preserve old policy | Explicitly reconcile changed obligations | Changed contracts/barriers prevent silent reuse |
| Evidence withdrawal | Append withdrawal | Consumers become inadmissible | Not itself a manual reset |
| Finalize external action | Append exact action receipt | Freeze action-used vector | Historical snapshot retained |
| Evidence retention/deletion | Preserve accounting | Reevaluate future evidence requirements | Unchanged |

## Ordering and truthfulness

Timestamps are observations, not a concurrency ordering oracle. Gate epochs,
request identities and durable transaction ordering establish local transitions.
The ledger cannot always reconstruct whether an unobserved external action happened
before an intervening reset. Reconciliation refuses qualification when that ordering
is unprovable; it can still record the external action facts.

No explicit reset, policy removal, rejection, skipped test or abandoned case is a
successful check. No zero-obligation profile automatically claims tests ran.

See [reset](reset.md), [actions](actions.md), [domain model](domain-model.md) and
[retention](retention.md).
