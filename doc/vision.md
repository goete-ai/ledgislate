# Vision

## A qualification is a case, not a checkbox file

The central object is a stable qualification case with an intended action and an
exact gate population. Its candidate may change repeatedly. Each candidate and
result retains its own identity, while the case records which results are selected
and currently applicable. Final action receipts preserve what actually qualified
an observed outcome, not whatever the current policy says today.

The normal loop is:

```text
capture candidate → perform or import checks → inspect readiness
        ↑                    ↓
        └── edit / refresh / targeted reset

ready → prepare exact action → observe external result → finalize ledger
```

These arrows are domain transitions, not a promise of one transaction across Git
and the ledger. A crash can leave an observed action awaiting reconciliation.

## Product principles

**Evidence is bound.** Record exact content and relevant environment/action inputs.
HEAD and branch labels alone are not adequate candidate identity. A report retains
its original tested candidate even when it is later reused under an explicit
input-equivalence decision.

**Completion and applicability differ.** A run can have passed and no longer
clear the gate. A manual reset changes the clearance epoch. Automatic content
staleness evaluates declared dependencies. Neither destroys the original result.

**Reuse is explainable.** Keep a selected result across unrelated changes only
when its complete declared input projection is equal, policy remains compatible,
evidence requirements hold and no reset/failure barrier intervened. Every retained
or rejected result has machine-readable reasons.

**Unknown is not unaffected.** Users may declare a closed input contract, but
Ledgislate cannot infer all semantic dependencies from file locations. Incomplete
inventory, unknown changes or unobserved material inputs block required checks
conservatively. A rule misclassification is a policy error; the UI makes the
assertion visible rather than claiming proof of independence.

**Temporary scripts are normal users.** Scripts receive immutable snapshots,
explicit targets, stable errors and idempotent receipts. They never have to edit
JSON state, scrape human output or import internal parsers. Large operations use
the same validation and publication protocol as small ones.

**The local record stays local.** No evidence needs a Git commit, Git note, hidden
Git ref or cloud upload. Local backup/export is explicit. Optional hooks are
cooperative integrations, not protection against a workspace owner who controls
both code and ledger.

**Retention is honest.** A compressed representation can preserve original bytes.
A summary cannot. Deletion changes availability, not what was historically
recorded. Future reuse can require evidence that is no longer retained.

## Required flows

The complete plan covers patch-to-commit, amend, branch qualification, integration
against a target tip, merge commits, fast-forwards, squash preparation followed by
commit, conflict resolution, rebase/rewrite lineage and one generic local
artifact-action adapter. Each mode has its own capability and verification
contract. Unsupported options fail explicitly rather than reducing the claim to
a simpler action.

A minimal workflow does not require sequences, complex matrices, execution
capture, hooks or a daemon. One profile, a candidate, three gates and attached
messages/files/directories must suffice. More structured projects can add
result-sensitive dependencies, platform instances, input sets and retention
classes without changing those concepts.

## Finish line and exclusions

A feature-complete release has working public interfaces, exact-input regression
coverage, tested installation, honest platform claims and recoverable failure
paths for every required capability. The [implementation plan](../TASKS.md)
provides independent sequence gates rather than one vague “finish everything” item.

No hosted accounts, remote enforcement service, agent scheduler, arbitrary rule
programming language, background notification system, automatic model-generated
certification or silent Git repair is included. A native Windows port and arbitrary
network-filesystem durability require separate implementation and evidence.

See [glossary](glossary.md), [architecture](architecture.md) and
[implementation strategy](implementation-strategy.md).
