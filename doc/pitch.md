# Pitch

## The problem

A coding agent can run the right checks and still commit the wrong version of a
patch. It can also waste time rerunning everything after a harmless edit because
it lacks a precise account of what each result depended on. Chat transcripts and
checkboxes record assertions, but do not by themselves connect those assertions
to the exact inputs and final action.

Ledgislate is a local command-line qualification ledger. It records the checks
that must be cleared, their evidence, their input bindings and the commit, merge
or other action that ultimately relied on them. State and evidence live in the
agent's workspace, outside Git. The source history stays about the software;
the local ledger preserves the qualification accounting.

## What makes it useful

A unit-test pass stays usable when only an independently declared integration-test
file changes. A shared fixture, source file, dependency lockfile or runner change
invalidates the affected checks. An unclassified change is uncertainty, not
permission to pretend nothing matters. `impact` explains the exact distinction.

An agent can explicitly reset one check, a named set or every check. Resetting
creates a new clearance epoch without erasing history. An old run that finishes
after the reset cannot quietly clear the new epoch. A reset is stronger than a
changed-input comparison, and it remains effective even if the source is reverted.

An action handoff separates “ready to commit” from “this commit used these
results.” The ledger prepares exact preconditions, observes the external outcome
and finalizes an immutable action receipt. Interrupted bookkeeping is reconciled
without repeating a commit that already succeeded.

Agents can write temporary programs against a supported Python API or produce
JSON batches from any language. A batch names exact targets, validates every
operation and publishes one logical generation. Bulk convenience does not bypass
candidate binding, reset epochs or evidence checks.

Evidence is captured as a message, file or directory, then retained under explicit
staged policies. Lossless compression, lossy derivatives and deletion are distinct.
Historical accounting can survive after bulky evidence is deleted, while the
interface clearly states that the original bytes are no longer available.

## Positioning

Queuetie answers “what work is planned, and what work was completed?” Ledgislate
answers “what establishes that this exact candidate may undergo this action?”
They share readable Markdown with structured metadata and careful completion
history, not a runtime database or a common global done bit.

Ledgislate is not a CI replacement, universal dependency detector, adversarial
security boundary or hosted workflow system. It is a precise, programmable local
record of claims, evidence, applicability and action use. Optional runners and
hooks improve capture and convenience without becoming necessary for the core
model.

**Promise:** retain useful work, invalidate what actually changed, and never
silently substitute an old pass for a current qualification.

See [vision](vision.md), [requirements](requirements.md) and
[scope decisions](decisions.md).
