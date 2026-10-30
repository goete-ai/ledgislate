# Storage format, upgrades and backups

Task 02.06 implements `storage.format` and `storage.versions`.

## Format admission

The storage format version is independent of the API, catalogue, record and
policy schemas. A root without `format.json` is format 1, the layout first
shipped; otherwise `format.json` is `{"schema":1,"storage":N}`. Format 1 is
the oldest supported format. Format 2 (`format.ENTRIES`, current since 31.02)
stores cases as [history entries](case-storage-design.md#as-implemented-3101).
A root reaches it only explicitly: the shipped `1 -> 2` upgrade step changes no
file and only declares the format, and `migrate-cases` then moves existing
cases ([migration](#migrating-cases-3102)). A root without `format.json` stays
format 1 and keeps writing schema-1 projections.

Every read and write admits the format first. A root declaring a newer format
is refused with `UnsupportedVersion` (`unsupported_capability`) by `read_root`,
`load`, `snapshot`, `transactions`, `submit`, `stage_object`, `backup` and
`upgrade`, and nothing is changed. A malformed marker is invalid. Reads never
upgrade: inspecting an older supported root leaves it byte-identical.
The CLI composition root and public `Ledger.open` perform this admission at
startup, before loading cases or entering a write operation. The error names
both the root's declared storage version and the maximum supported version;
using a pinned older installation cannot silently write a newer root (32.05).

## Upgrades

`preview_upgrade(root, target, steps)` lists the single-version transitions an
upgrade would run and whether one was interrupted; it changes nothing.
`upgrade(root, operation, target, steps)` runs them under the writer lock, after
refusing a pending publication. For each step it:

1. records `upgrades/<from>-<to>.json` with the operation and a digest of all
   authoritative content: `root.json` and every transaction, manifest,
   projection, policy and evidence object;
2. calls the step, which may create derived files and may replace a derived
   file only after `retain(path)` has kept the original under
   `upgrades/<from>-<to>/` as the rollback source;
3. recomputes the authoritative digest and refuses the step if it changed;
4. atomically replaces `format.json`.

Because authoritative content must be byte-identical afterwards, a step cannot
add a result, alter a reset epoch, change execution provenance or mark anything
complete; a step that tries leaves the format where it was. A killed upgrade
leaves exactly the original format with its record, or the migrated format.
Rerunning the same operation resumes or reports `replayed`; a different
operation cannot take over an interrupted step, and content changed since the
interruption is refused. Downgrades are not offered; restore the retained source.

## Backups

`backup(root, destination)` writes a new state root containing one complete
reachable generation: every transaction and manifest back to the first
generation, the current projections and policies, every evidence object the
history references and the format marker, each verified against its digest,
with `root.json` written last. The result is an ordinary independent root. A
missing, altered or unreadable reachable file fails the backup and removes the
partial destination; an existing destination is a conflict. Pending intents,
unreferenced files and views are not part of a generation and are not copied.
Superseded projections of earlier generations are not copied either: history is
the transactions, and projections can be [rebuilt](snapshots.md).

Export to an interchange format and restore workflows belong to 17.03–17.04.

## Migrating cases (31.02)

```sh
ledgislate migrate-cases --state-root /absolute/state [--request-id ID]
```

`migrate-cases` first runs `upgrade` to format 2 (a no-op once there), then
`storage.migration.migrate_cases`: one ordinary publication that re-encodes
every current schema-1 case as a schema-2 record over history entries. Each
record is rebuilt before publishing and must equal the case's schema-1 value
byte for byte and decode to the same case; any difference refuses the whole
migration and publishes nothing. The receipt (`batch_receipt`, workflow
`migrate-cases`) names each migrated case's schema-1 projection digest and the
comparison. The same request ID replays that receipt; a migration killed at
any point resumes through the ordinary pending-intent protocol; a later
request finds nothing to migrate.

Earlier generations keep their schema-1 projections, which history still
reads. A backup taken before migration restores as a format-1 root. A binary
that only knows format 1 refuses a migrated root by its format version.
`tests/migration_oracle.py` migrates a copy of every root the named suites
leave behind and compares every decoded case and `verify` outcome.
