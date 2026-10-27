# Storage format, upgrades and backups

Task 02.06 implements `storage.format` and `storage.versions`.

## Format admission

The storage format version is independent of the API, catalogue, record and
policy schemas. A root without `format.json` is format 1, the layout first
shipped; otherwise `format.json` is `{"schema":1,"storage":N}`. Format 1 is
currently both the oldest supported and the current format, and no migration is
shipped. Format 2 (`format.ENTRIES`, 31.01) stores cases as
[history entries](case-storage-design.md#as-implemented-3101); the code reads
and writes it, but admission refuses it until its migration ships (31.02).

Every read and write admits the format first. A root declaring a newer format
is refused with `UnsupportedVersion` (`unsupported_capability`) by `read_root`,
`load`, `snapshot`, `transactions`, `submit`, `stage_object`, `backup` and
`upgrade`, and nothing is changed. A malformed marker is invalid. Reads never
upgrade: inspecting an older supported root leaves it byte-identical.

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
