# Rebase and history rewriting

## Preserve events; add relationships

Original candidate/result/action receipts are immutable. A rewrite imports an
explicit relation between old and new objects, with repository identity, operation
kind, mapping provenance and observed/caller-claimed status. Branch names are
labels. A branch rename updates presentation; deletion leaves historical/orphaned
accounting intact.

Represent one-to-one amend/rebase, many-to-one squash/fixup, explicit one-to-many
split, dropped objects and unknown/unresolved mappings. Validate duplicate and
conflicting relations, object formats and cycles. A mapping does not automatically
create a new qualification or copy gate selections.

Git's post-rewrite input provides old/new mappings for supported rewriting commands;
not all history-writing tools invoke it [S-GIT-HOOKS]. Provide a separate explicit
versioned mapping import for other tools and callers. Preserve exact callback or
mapping-file bytes as evidence where policy requests them, and publish idempotently.

## Reuse is a separate decision

After establishing lineage, compare each result's actual input projection to the
new candidate. Metadata-only changes may leave source checks applicable while
invalidating message/parent checks. Rebase onto a changed base generally changes
integration inputs even when a patch resembles its predecessor. Squash/split
requires explicit coverage; do not stamp all new objects with every old pass.

Reset epochs are local gate barriers and survive mappings. A mapping cannot turn a
pre-reset run into a post-reset attempt. Original candidate/epoch/provenance remain
visible on reused evidence.

Patch correspondence tools may suggest candidate relationships, but their output
is not sufficient evidence that complete input projections are equal. The initial
implementation need not depend on patch-id at all; explicit mappings plus exact
inventories are the correctness path. Similarity is never a readiness predicate.

## Missing information and recovery

Retain your own observations and supplied mappings. Reflogs and live refs may help
locate candidates but are not the ledger's durable accounting authority. If an
object is missing, preserve the claimed relation and mark content verification
unknown. Do not fetch or reconstruct a guessed mapping automatically.

Reconciliation accepts only unambiguous matching facts. Multiple plausible new
objects, conflicting imports or unprovable action/reset ordering remain unresolved.
Read-only forward/backward lineage views expose all recorded relations and their
verification scope without relabeling the past.

Required acceptance includes actual amend/rebase callbacks, squash mappings,
explicit split/drop imports, missing objects, changed target bases, branch rename,
late mapping arrival after reset and duplicate conflicting imports. See
[Git integration](git-integration.md), [invalidation](invalidation.md),
[actions](actions.md) and [sources](sources.md).
