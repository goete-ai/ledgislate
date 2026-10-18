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

## Rewrite relations and events (15.01)

`ledgislate.domain.lineage` defines the validated schema. It is pure. Storage,
post-rewrite parsing and mapping imports come later (15.02), as do
applicability reevaluation (15.03) and reconciliation and lineage views
(15.04).

- **Relations.** A `RewriteRelation` holds the original and replacement object
  IDs. Its shape is derived from them, not asserted:
  - `one_to_one`;
  - `many_to_one` (squash or fixup);
  - `one_to_many` (explicit split);
  - `dropped` (no replacement);
  - `unknown` (the replacement is not known).

  A many-to-many relation is ambiguous and refused. So is an object that
  replaces itself.
- **Events.** A `RewriteEvent` records:
  - the request identity and repository identity (`repo_…`);
  - the operation (`amend`, `rebase`, `cherry-pick`, `squash`, `fixup`,
    `split`, `drop`, `unknown`), which limits the shapes it may produce;
  - the relations;
  - a `MappingSource` (`verified_action` and `post-rewrite` are `observed`;
    `mapping-import` and `caller` are `claimed`) with a reference and an
    optional sha256 digest of the exact callback or file bytes;
  - the recording time.

  `encode_event`/`decode_event` give the strict schema-1 form. `amend_event`
  turns a verified amend action's `rewrite` relation (12.04) into an event.
- **Object formats.** Object IDs are full, algorithm-tagged `sha1:` or
  `sha256:` IDs. One event, and one repository's lineage, uses one format.
- **Duplicates and conflicts.** Exact duplicate relations collapse within an
  event. Repeating a request is idempotent, and the same request with other
  content is a conflict. Within an event, an original has one fate, and a
  replacement comes from one relation: Git's per-original squash lines must be
  recorded as one `many_to_one` relation. Across events:
  - an `unknown` relation may be resolved by a definite one;
  - a definite fate is never replaced by `unknown`;
  - dropped and mapped conflict;
  - two mappings of one original agree only when one refines or summarizes
    the other along recorded lineage.

  Git really reports an interactive fixup as intermediate `amend` mappings
  followed by a `rebase` summary, and in that order they agree. Cycles are
  refused within and across events.
- **Missing objects.** `verification(relation, present)` is `verified` only
  when every named object exists. Otherwise it is `unknown`, and the recorded
  relation still stands as a lineage claim. An `unknown` relation is never
  verified.
- **No clearance copying.** Lineage is separate from cases, results and gate
  selections. `reuse_basis` lists the originals a new object descends from,
  transitively, and states `clearance_copied: false`. It always requires input
  projection comparison, plus explicit coverage when a squash or split is
  involved.

Required acceptance includes actual amend/rebase callbacks, squash mappings,
explicit split/drop imports, missing objects, changed target bases, branch rename,
late mapping arrival after reset and duplicate conflicting imports. See
[Git integration](git-integration.md), [invalidation](invalidation.md),
[actions](actions.md) and [sources](sources.md).
