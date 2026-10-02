# Glossary

| Term | Meaning |
|---|---|
| Qualification | Stable local case asking whether a specific candidate may undergo a specific action under a captured profile. |
| Candidate | Immutable descriptor and complete/explicitly incomplete input inventory of the thing being qualified. |
| Candidate revision | Successor candidate chosen within a qualification; not an edit to an old candidate record. |
| Profile | Authored action policy selecting exact gates and requirement rules. |
| Gate definition | Reusable obligation, acceptance text, input contract and evidence requirements. |
| Gate instance | A concrete obligation in a qualification, optionally one environment/matrix dimension of a definition. |
| Check | User-facing synonym for performing an obligation; `gate` is the canonical domain/API term. |
| Attempt | One initiated effort to satisfy a gate, whether it finishes or not. |
| Run ticket | Captured attempt binding: gate, epoch, candidate, policy, inputs and prerequisite identities. It is not a pass. |
| Result | Immutable recorded outcome of an attempt or explicitly new assertion, with original provenance and evidence. |
| Outcome | Passed, failed, interrupted or not-run; distinct from present applicability. |
| Clearance | A current satisfaction selection backed by a result or separately labeled policy disposition. |
| Selected result | The specific retained result considered for current clearance; not an arbitrary historical pass search. |
| Applicability | Whether that selected result's captured inputs, epoch, policy and evidence requirements hold for the current candidate. |
| Stale | Known input, contract or consumed-result mismatch; the original result is not altered. |
| Unknown | Insufficient reliable information to determine applicability or action identity. Not success. |
| Reset | Explicit operation advancing selected gate epochs and removing current satisfaction choices while preserving history. |
| Gate epoch | Monotonic per-instance clearance generation. A pre-reset ticket cannot clear a later epoch. |
| Invalidation | Derivation that a result no longer clears a gate; content invalidation normally does not advance a manual-reset epoch. |
| Input set | Named set of candidate paths selected under the deterministic rule grammar. |
| Input contract | Versioned declaration of all material path, environment, toolchain, artifact and optional action-context inputs for a gate. |
| Input projection | Complete selected inventory plus non-file inputs used to compare a result against a candidate. |
| Input fingerprint | Digest of the projection and its semantic contract, not necessarily the whole candidate ID. |
| Coverage classification | Explicit classification of changed paths as belonging to declared input sets or declared irrelevant classes. Whole-candidate checks do not by themselves classify dependencies. |
| Global input | Input required by every gate in the profile; local exclusions cannot remove it. |
| Requires edge | Prerequisite needed for readiness/use; not automatically a claim that one result certified another. |
| After edge | Explicit execution ordering constraint; by itself not evidence dependence. |
| Consumes edge | A result/artifact validity dependency on an exact upstream selection and epoch. |
| Aggregate gate | Recomputed obligation over exact member instances; never a permanently green summary bit. |
| Waiver | Explicit reasoned authorization to proceed without an ordinary result, where policy permits. Not a pass. |
| Not applicable | Explicit scoped decision or newly evaluated predicate saying the obligation does not apply. Not a run. |
| Evidence attachment | Identity linking a claim/result to captured payload or explicit external reference. |
| Evidence object | Owned captured message, file, directory manifest, output stream or derivative. |
| Representation | Storage encoding of evidence, such as original bytes or a lossless compressed form. |
| Derivative | New evidence produced by a lossy transformation or extraction, with original lineage and loss annotations. |
| Pin / hold | Reference preventing collection while a case, action, request or user policy needs evidence. |
| Tombstone | Retained metadata explaining identity and deletion/retirement without retaining deleted payload bytes. |
| Preparation | Durable binding of an intended action to exact candidate, gate selection and preconditions. Not action success. |
| Observation | Recorded external facts about what actually happened, with origin and verification scope. |
| Finalization | Ledger transition binding a verified observed action to the qualifying results that it consumed. |
| Action receipt | Immutable accounting for a finalized or explicitly nonqualifying observed action. |
| Observed-unqualified | External action happened, but the selected qualification cannot validly be said to have qualified it. |
| Reconciliation | Explicit recovery of a recognized pending publication or external action using retained facts. Never repeating the external action by default. |
| Lineage relation | Explicit old/new relationship across rewrite, squash, split or candidate succession. Not proof of valid result reuse. |
| Request ID | Idempotency identity for one canonical request body; not the body's content digest. |
| Batch | Explicit ordered operations validated and logically published together within one state root. |
| Snapshot | Detached coherent read of one ledger generation; not a live mutable handle or filesystem freeze. |
| Generation | A coherently published local ledger state rooted in one durable root pointer. |
| Retention age | Storage-lifecycle age. Independent of result freshness and manual-reset epochs. |
| Queuetie task | An implementation-plan item in this repository's TASKS.md, not a Ledgislate runtime gate. |
| Queuetie sequence | Ordered implementation tasks with native ordering edges and an acceptance gate; does not impose order on runtime gates. |

Names are deliberately literal. Use “finalize” for ledger accounting, reserving
“commit” for the relevant external Git operation or explicitly qualified storage
terminology. Do not call every successful result a “certification.”
