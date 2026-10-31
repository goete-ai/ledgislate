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
not permission to reconstruct passing claims from branch names. To bound the
space evidence uses, set a retention
[size budget](retention.md#aggregate-size-budget-2501) and run
`maintenance plan` and `apply`, or opt in to
[automatic maintenance](retention.md#automatic-budget-maintenance-2502) after
writes; held evidence is never removed to meet it. Check `maintenance runs`
or `status` for failed or interrupted runs.

## State root location

Keep a state root where nothing deletes old files, for example
`~/.local/state/ledgislate/<name>`. Do not put it in `/tmp`, `/var/tmp` or the
per-user `$TMPDIR`: macOS `tmp_cleaner` deletes files under `/tmp` whose
access, modification and change times are all older than three days, macOS
`dirhelper` cleans the per-user directory, and Linux systemd-tmpfiles or
distribution defaults clean `/tmp` and `/var/tmp`. Lock files and old history
are never read, so they disappear first; one consumer lost history,
41 finished cases and 109 evidence payloads this way (see 32.07 for
acknowledging such losses).

Since 32.08, `init`, `status`, `verify` and `diagnose` report such a root in
their `temporary_root` result field and, in human mode, on standard error. The
report changes no outcome or exit status and moves nothing. To move a root,
take a [backup](#backups-and-disaster-recovery-1704) and restore it at the new
location. Set `LEDGISLATE_ALLOW_TEMPORARY_ROOT=1` for deliberately short-lived
roots such as test fixtures; the field records the opt-out. See
[state roots](state-files.md#temporary-directories-3208).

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
imported and cannot automatically enforce current local actions. `backup`,
`restore` and `rebind` (17.04) implement the backup part; `export` and
`import` (17.03) implement this; see
[portable export and import](storage-and-recovery.md#portable-export-and-import-1703).

## Backups and disaster recovery (17.04)

```sh
ledgislate backup --output /new/backup/dir
ledgislate restore --backup /new/backup/dir --state-root /new/state/root
ledgislate rebind --repository PATH [--relocate REPOSITORY]
```

- **What a backup is.** `backup` copies one generation that writers had
  published, while they continue. Collection and retention maintenance wait
  for it. It copies everything that generation needs (see
  [backups](storage-and-recovery.md#backups-restore-and-rebinding-1704)),
  verifies the copy completely, and only then writes `BACKUP.json`. A copy
  of a live state root made with `cp`, `rsync` or a sync client is **not** a
  backup: it can mix files from different moments, and `restore` refuses it.
  If the source changes destructively while copying, the backup fails and
  removes its partial copy; run it again.
- **Local-state loss.** The state root is the only record of local
  qualification. A Git clone, branch names or CI logs do not contain it.
  Losing the state root loses that accounting. Do not reconstruct passing
  claims from memory or branch names. Restore the newest backup, or export
  cases you need elsewhere (17.03).
- **What restore does.** It restores into a new path only, and re-verifies
  every payload. Epochs, reset barriers, results and receipts are exactly as
  they were at backup time. History after the backup is not there, and the
  restore is recorded as its own transaction. Every preparation that was
  active at backup time is cancelled: its external observation is stale and
  is no longer permission to commit or merge. Diagnose the repository and
  prepare again. Interrupted publications, packs and maintenance applies at
  backup time are listed in the backup manifest rather than copied. Repeat
  them in the restored root if they still matter.
- **Rebinding.** Restored repository registrations are not trusted
  implicitly. Run `rebind --repository PATH` for each one. If a repository
  moved, run `--relocate REPOSITORY` with its restored identity. Until then,
  commands that resolve it by path refuse. A repository that was never
  registered registers as new. Cases keep their recorded context: after a
  move to a new path, address them with `--qualification`.
- **Retention behavior.** A backup copies the payloads that the backed-up
  generation still retains. Payloads already deleted by policy stay deleted
  (their tombstones are copied), and payloads an import declared absent stay
  absent. Live-root retention never reaches into a backup. Backups follow
  their own keep-or-discard policy, so an old backup may hold payloads that
  live retention has since deleted.
- **Filesystems.** Backup and restore rely on the same primitives as the
  state root: atomic rename, `fsync` of files and directories, and advisory
  `flock` locks on a local filesystem. Network filesystems, cloud-synced
  folders and filesystems without these guarantees are not supported for
  state roots, backups or restores. Store backups on separate storage, and
  copy the finished backup directory as a whole; `restore` re-verifies it
  wherever it lands.
- **Disaster recovery.**
  1. Stop writers on the damaged root.
  2. Run `ledgislate diagnose` and `verify --payloads` on it.
  3. Restore the newest backup to a new path.
  4. Run `verify --payloads` on the restored root.
  5. Rebind each repository.
  6. Inspect `diagnose` for unsettled actions, then reconcile or prepare
     them again against the real repository.
  7. Re-run the checks whose evidence was produced after the backup.

  Never copy files from the damaged root into the restored one.

## Maintenance

Preview stage transitions and deletion with exact object counts, affected
qualifications, active holds and expected policy/generation. Apply explicitly.
Open/unresolved actions and active required evidence remain pinned. Revalidate
pins and live references immediately before destructive effects. Backups may still
contain old payloads; their policy is separate from live-root retention.

## Support claims

Initial implementation targets tested Python 3.11+ Linux/macOS local-filesystem
behavior. The [platform matrix](platform-matrix.md) lists the rows actually
executed, from unchanged inputs, and every row that was not. Native Windows and
arbitrary network filesystem durability are not included by implication. The
Git commands and versions each adapter needs are listed there too. No commands
in a design document establish a supported platform or executed test.

See [actions](actions.md), [storage/recovery](storage-and-recovery.md),
[retention](retention.md) and [testing](testing.md).
