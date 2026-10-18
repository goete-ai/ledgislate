# Local operations and recovery

## Routine work

Use a distinct state root per intended local writer domain. Register repository and
worktree identities explicitly and keep current qualification context unambiguous.
Inspect why a case is not ready before rerunning every check. Use targeted resets
when evidence or execution assumptions were wrong, and candidate refresh/impact
when source inputs changed. Do not edit machine state or generated LEDGER views.

Back up policy and reachable state/evidence generations. Evidence retention is not
a backup strategy. A source Git clone does not contain the local qualification
record unless it was explicitly exported. Treat state-root loss as lost accounting,
not permission to reconstruct passing claims from branch names.

## Pending action

First distinguish external outcome from ledger outcome. When Git already succeeded,
retain the action ID and actual object/ref observation and run explicit reconciliation.
Do not repeat commit/merge. When observation is ambiguous, inspect the exact expected
candidate/tree/parents/ref transition and any reset/policy barriers. Leave unresolved
claims unresolved when proof is missing.

Pre-action hook rejection can stop a cooperative invocation. Post-action failure
cannot undo it. Spool errors and recovery warnings must be visible, including when
the state disk is full. Repair availability and replay the same request identity;
do not generate a fresh successful-looking event.

## Integrity and repair

`verify [--payloads]` (17.01) checks structure and, with `--payloads`, every
retained payload; see [integrity checking](storage-and-recovery.md#integrity-checking-1701).
A check without payloads reports itself as partial. `diagnose`, `recover` and
`rebuild` (17.02) implement the rest of this section; see
[diagnosis, recovery and rebuild](storage-and-recovery.md#diagnosis-recovery-and-rebuild-1702).

`diagnose` is read-only and explains missing objects, corrupt projections, mismatched
policy and pending publications. Explicit reconciliation/rebuild handles only
recognized states. Missing/corrupt evidence is not the same as deleted-by-policy;
retain that distinction. Never “repair” a failure by setting checkboxes or assigning
current epochs to old reports.

Restore backups into a new local location, verify full reachability/integrity and
explicitly rebind repository/worktree identity. Do not assume restored preparations
are still valid against the current external repository. Imported receipts remain
imported and cannot automatically enforce current local actions. `export` and
`import` (17.03) implement this; see
[portable export and import](storage-and-recovery.md#portable-export-and-import-1703).

## Maintenance

Preview stage transitions and deletion with exact object counts, affected
qualifications, active holds and expected policy/generation. Apply explicitly.
Open/unresolved actions and active required evidence remain pinned. Revalidate
pins and live references immediately before destructive effects. Backups may still
contain old payloads; their policy is separate from live-root retention.

## Support claims

Initial implementation targets tested Python 3.11+ Linux/macOS local-filesystem
behavior. This is a target until actual release rows pass. Native Windows and
arbitrary network filesystem durability are not included by implication. Exact
Git capability support is reported by the adapter/version matrix. No commands in
a design document establish a supported platform or executed test.

See [actions](actions.md), [storage/recovery](storage-and-recovery.md),
[retention](retention.md) and [testing](testing.md).
