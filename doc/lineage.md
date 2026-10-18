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
  Since 19.03, `action finalize` and `action reconcile`, and so the
  wrapped commit, publish that event when an amend finalizes and the
  repository is named. Its request derives from the action, so a replay
  records nothing new. Without this, an amend made with no post-rewrite hook
  left no lineage. A post-rewrite callback for the same commits adds its
  own, agreeing, native event.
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

## Importing native and explicit mappings (15.02)

```sh
git ... | ledgislate rewrite import --repository /abs/repo --post-rewrite amend|rebase
ledgislate rewrite import --repository /abs/repo --file /abs/map.json [--request-id ID]
```

- **Native input.** `--post-rewrite` reads Git's post-rewrite input from
  standard input, as a `post-rewrite` hook receives it. Each line is
  `<old> <new>`, with object IDs in the repository's format. Several
  originals of one new commit (a squash or fixup in a rebase) become one
  `many_to_one` relation. Git reports an interactive fixup's internal amends
  as separate `amend` callbacks before the `rebase` summary. Each callback is
  its own import, and they agree under the 15.01 rules.
- **Native version policy.** Git documents optional, command-dependent extra
  information after the two IDs. Native input version 1 understands exactly
  two fields. A line with extra fields refuses the whole input instead of
  truncating it, and so does a last line without a newline. Non-ASCII input,
  IDs of the wrong length or format, unknown commands and empty input are
  refused too.
- **Explicit mapping files.** These serve tools that do not call the hook,
  and split, drop or unknown relations that Git never reports:

  ```json
  {"ledgislate_rewrite_map": 1, "operation": "split", "object_format": "sha1",
   "tool": "optional name",
   "relations": [{"originals": ["<id>"], "replacements": ["<id>", "<id>"]},
                 {"originals": ["<id>"], "dropped": true},
                 {"originals": ["<id>"], "unknown": true}]}
  ```

  An unknown version, any unknown field, a relation without exactly one fate,
  or an `object_format` other than the repository's is refused. IDs may be
  plain hexadecimal or tagged with the declared format.
- **Bytes, identity and idempotence.** The input is read once. Its sha256
  binds the event's `MappingSource`, and its exact text is kept in the
  publication's receipt. The default request ID derives from the repository,
  the source and the bytes. A repeated callback or import therefore replays
  the original publication, and the same request with other bytes is
  refused.
- **Publication.** Each import is one ordinary idempotent transaction. Its
  batch receipt (workflow `rewrite.import`) holds the event. The event is
  checked against all recorded lineage under the writer lock, so conflicts
  and cycles are refused there. Lineage is read back by folding these
  receipts in publication order, revalidating each event. A publication
  interrupted by a storage failure needs explicit storage recovery; the exact
  request then finishes once.
- **No heuristics.** The repository is resolved to its registered identity
  only. No branch name, ref, newest commit or reflog is consulted, so a
  commit Git did not report, such as one dropped in an interactive rebase,
  gets no invented relation. Object presence is checked outside the lock
  without fetching, and reported per relation as `verified` or `unknown`.
  `clearance_copied` is always false.

## Reevaluating results across rewritten objects (15.03)

```sh
ledgislate rewrite reuse --qualification TARGET --from SOURCE [--gate G]... [--request-id ID]
ledgislate rewrite suggest --repository /abs/repo --original REV... --candidate REV...
```

- **Commits of cases.** A branch case is about its tip (`source_tip`). A
  finalized commit or merge case is about its verified outcome commit. The
  target is an open case on the rewritten commit, usually a branch case.
  Branch candidates now carry the tip's `parents` and `message` identity as
  context values (adapter version 4), so gates can declare them.
- **A relation first.** A recorded rewrite relation must lead from the
  source's commit to the target's commit, transitively; otherwise the request
  is refused. Similarity is never a relation.
- **Then each gate is an explicit link (13.01).** A gate's pass is reused
  only when all of these hold:
  - the source's pass clears now (a reset in the source leaves nothing);
  - the target gate was never reset, since epochs survive every mapping;
  - the pass consumed no other results (action context);
  - both cases certify the same contract;
  - the pass's exact input projection, including declared context values,
    equals the target's.

  The linked result keeps its original candidate, epoch and evidence. Each
  gate's decision and reason are published in one idempotent transaction.
  Gates not reused are listed under `requalify`.
- **What this yields.**
  - A message-only amend keeps content and whole-tree passes but not a
    `message` gate.
  - A byte-equal tree on another parent keeps content passes but not a
    `parents`-sensitive gate.
  - A rebase onto a changed base invalidates base-sensitive and whole-tree
    passes.
  - For a squash, each original's pass applies only where that original saw
    exactly the squashed inputs. For a split, each part compares its own
    inputs. Nothing is stamped onto every new object.
- **Patch-id is only a suggestion.** `rewrite suggest` reports `git patch-id
  --stable` correspondences. They ignore whitespace, so different content can
  match. It records nothing and never makes a reuse decision.

## Reconciliation and lineage views (15.04)

```sh
ledgislate rewrite lineage --repository /abs/repo --commit C
ledgislate rewrite reconcile --repository /abs/repo [--apply]
```

- **Lineage views.** `rewrite lineage` follows recorded relations forward
  (what became of `C`) and backward (where it came from), transitively. Each
  edge names the event, operation, source and status. Its verification is
  computed now from object presence: `unknown` when an object is gone. For
  each commit the view lists:
  - its current labels (refs, or a detached HEAD naming it);
  - `orphaned` when no ref names it;
  - the cases whose historical identity it is.

  Labels are presentation only. A rename or deletion changes the labels and
  nothing else. Relations, case identities and receipts are never relabelled.
- **Reconciliation.** `rewrite reconcile` reports three things:
  1. retained mapping records, meaning pending `post-rewrite` spool entries;
  2. the current object verification of every recorded relation;
  3. reflog hints for commits whose fate is unrecorded and that no label names
     any more.

  Reflogs are local and expire, and their per-ref availability is reported.
  Only `commit (amend)` and `rebase` movements count as hints, never resets
  or checkouts. A hint is `unambiguous` (one replacement), `ambiguous`
  (several), `no_hint`, or `reflog_unavailable`.
- **Applying.** With `--apply`, retained spool records are imported as in
  `hooks replay`. An unambiguous hint whose objects both exist is recorded as
  a claimed relation with source `reflog`. Ambiguous, unavailable or
  unverifiable hints stay unresolved. Garbage-collected objects and expired
  reflogs therefore never produce continuity. Recording goes through the same
  locked validation as every import, so of two conflicting concurrent imports
  exactly one is recorded and the other is refused.

The owned `post-rewrite` forwarder (14.06) spools Git's input and imports it
through this same path; see
[checkout and rewrite observations](hooks.md#checkout-and-rewrite-observations-1406).

Required acceptance includes actual amend/rebase callbacks, squash mappings,
explicit split/drop imports, missing objects, changed target bases, branch rename,
late mapping arrival after reset and duplicate conflicting imports. See
[Git integration](git-integration.md), [invalidation](invalidation.md),
[actions](actions.md) and [sources](sources.md).
