# Qualification cases

Task 05.01 adds `domain.cases`, a storable codec for qualification values in
`domain.codec`, and `storage.cases`.

## Cases and states

A `Case` wraps one frozen qualification (see [policy revisions](policy-revisions.md))
under a stable qualification ID, in one context: a repository worktree and
index (`ContextKey`), or an explicit non-Git context named `none:<name>`. Its
state is `open`, `closed_finalized` (a verified action consumed it),
`abandoned` (closed without an action) or `unresolved` (an action was attempted
and its outcome is unknown). Only an open case has an open qualification; once
closed, recording, reset and policy refresh all refuse it, and further work
happens in a successor case that names its origin.

## Operations

- `open_case(book, qualification, context, case_id=...)` adds an open case and
  selects it as the context's current case unless `select=False`. An existing
  ID conflicts; the qualification must be frozen, unrecorded and open. A new
  candidate never creates a case by itself.
- `select_case(book, context, case_id)` makes an open case of that context
  current. Each context selects at most one case, so two worktrees, or two
  indexes of one worktree, never share current state.
- `close_case(..., action_id=...)` records consumption by a finalized action;
  `close_case(..., reason=...)` records abandonment, which is never a successful
  qualification. Exactly one is required, with the expected revision.
- `mark_unresolved` and `resolve_case` handle actions whose outcome is unknown.
- `archive_case` hides a settled case from `history(context)`; `history(...,
  archived=True)` still shows it, and nothing is deleted.

## Storage

`save_cases(root, before, after, operation=..., generation=..., request=...)`
publishes the changed cases as per-case projections of one generation through
the idempotent publisher; a book computed from stale state is refused.
`load_cases(root)` rebuilds the whole book from the current generation. The
codec encodes only allowlisted value types, never stores private capture fields,
and rebuilds every value through its constructor, so data read from disk passes
the same validation as values built in memory.
