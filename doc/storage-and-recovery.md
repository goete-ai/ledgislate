# Storage, publication and recovery

## Local layout

A runtime root belongs outside the source repository by default:

```text
agent-workspace/ledgislate/
    ledgislate.toml
    GATES.md
    root.json
    lock
    policy/<digest>.json
    transactions/<sequence>-<operation-id>.json
    generations/<generation-id>/manifest.json
    projections/<digest>.json
    objects/<algorithm>/<digest>/...
    objects/packed/<digest>.json        (16.03: lossless pack locators)
    packs/<pack>.pack, <pack>.intent.json
    pending/<operation-id>.json
    staging/<capture-id>/...
    views/<qualification-id>/LEDGER.md
```

Task 16.03 realizes representations as verified lossless pack locators and
packs ([lossless packing](retention.md#lossless-packing-1603)). Names are a proposed storage contract, not a demand to maintain several redundant
authorities. `root.json` names the currently published generation and transaction
head. Immutable transaction records preserve structural decisions. Generation
manifests reference current per-case projections, policy snapshots and object
references. Projections are reproducible, digest-bound caches of current state;
full histories stay in immutable records. Views are generated and nonauthoritative.

The initial implementation may rewrite a small root manifest but must not copy all
history into every mutation. Sequence 18 measures scaling and can introduce
compatible sharded indexes; no storage optimization may alter readiness semantics.

Task 02.01 implements the [typed identities, digests, canonical serialization
and transaction envelopes](identities-and-records.md) these files will contain.
No file layout, lock or root pointer is implemented by that task. Task 02.02
adds [state-root admission and durable file primitives](state-files.md), and
task 02.03 implements [generation publication](publication.md) with the layout
it actually uses. Task 02.04 adds [request identity, diagnosis and recovery](recovery.md) and
task 02.05 adds [read-only snapshots, verification and rebuild](snapshots.md).
Task 02.06 adds [format admission, upgrades and backups](storage-versions.md).
[G02.1](storage-gate.md) accepts their integration.

## Logical publication protocol

Acquire input and stage evidence before the short publication lock. A dry-run
may read/hash inputs without creating managed objects; an explicit capture/stage
operation creates owned staging handles and holds. Under the writer lock,
revalidate relevant case/gate/epoch/policy/candidate identities and all proposed
operations. Persist an intent naming request ID, canonical body digest, old root,
new root, affected records and necessary staged object references.

Write and sync immutable evidence representations before publishing records that
reference them. Write/sync the complete transaction and new projections/manifest.
Atomically replace and sync the root pointer, then record cleanup progress and
refresh optional views. Root publication is the logical linearization point.
A failure refreshing a view does not undo the published transaction.

This protocol promises coherent publication to cooperating readers on tested local
filesystems. It does not promise arbitrary filesystem rollback, durability on every
network mount, or atomicity with Git. Validate the actual OS/filesystem primitives
in supported platform rows.

## Readers

Readers load a root and referenced immutable records, validate consistency and
return one generation. They may use shared locking or validated root rereads;
that choice must not create a missing lock on a read-only path. A stable initialized
lock inode is never deleted as normal unlock behavior. Reject special-file or
changed-inode admission rather than blocking on a FIFO or locking the wrong object.

Noncooperating edits can be detected through captured identities where observable;
there is no hostile-directory security guarantee. Invalid/missing projections are
diagnosed, not silently treated as empty successful state. Explicit rebuild may
reconstruct derived records from verified authority.

## Request identity and recovery

A request ID belongs to exactly one canonical request. Same ID and body returns the
original receipt or resumes recognized publication. Same ID and different body
conflicts. Result-cycle IDs remain distinct from payload digests. Store references
and necessary digests in durable request records, not copies of secrets/messages
that ordinary retention is supposed to delete.

Recovery admits only exact recognized old/new states. Before root advancement,
complete staging and publication from a verified intent; after root advancement,
finish only recognized cleanup. Contradictory edits are conflicts, never an excuse
to overwrite the user's current files. Unrelated writes do not implicitly finish
another request. Read-only diagnosis identifies safe next actions.

## Evidence and collection

No published result references unavailable uncommitted evidence. Staging handles,
open cases, unresolved actions and explicit pins prevent premature collection.
Retention publishes representation/availability changes before unlinking eligible
unreferenced bytes. New references and GC coordinate through generation validation
and the writer protocol. A stale deletion preview cannot remove a newly pinned
object.

Messages, logs, original requests and source filenames can be sensitive. Separate
minimal accounting facts from deletable payloads and define what metadata ordinary
retention intentionally leaves. Explicit full metadata purge is a different
operation with stronger scope warnings.

## Integrity checking (17.01)

```sh
ledgislate verify [--payloads] [--recent N] [--progress]
```

`verify` (`ledgislate.storage.integrity`) leaves the state root read-only: it
never locks, writes or repairs that root. Large inspections use disposable
metadata indexes in the system temporary directory, outside the state root.
It exits 0 when everything holds and 1, with outcome
`integrity_problems`, when anything does not. Each problem names its kind
(`missing`, `corrupt`, `unreadable` or `unknown_schema`), its subject and the
exact file, record or capture.

- **Generation chain.** Every transaction from the head back to sequence 1 is
  present, matches its digest and names its predecessor. Every generation
  manifest agrees with its transaction and predecessor and keeps every earlier
  policy revision. A gap makes the history scope `partial`.
- **Records.** Record identities never repeat. Every non-object reference
  resolves to an earlier or same-transaction record with the same digest.
  Every `qualification` record's projection is the one its generation's
  manifest names. This is how an edited historical manifest is found: only
  the head manifest is bound by `root.json`.
- **Projections and policy revisions.** Every projection that any generation
  names is checked against its digest, not only the current ones. So is every
  retained policy revision. A projection with an unknown schema is reported
  as `unknown_schema` and is not interpreted. At storage format 2 a schema-2
  projection is checked with everything it reaches (31.07): every history
  file's digest and schema, the log, entry version chains, complete rows,
  the row map naming each row's newest version, and the located rows and kept
  derivations against the decoded case. Damage to any of these is reported
  against the case's projection, so `rebuild` treats it as that projection's
  loss. Below format 2 a schema-2 projection is an unknown schema.
- **Cases.** Every current case decodes through the shared domain types. Values
  the domain refuses are reported as undecodable: for example a selection of
  an unrecorded result, or a policy snapshot that differs from `policy_id`.
  Checks beyond the domain constructors:
  - a selected result must belong to its gate and to the gate's current epoch;
  - no result may be from a future epoch;
  - every evidence row must bind a recorded result;
  - owned evidence must name a retained capture record;
  - across all generations, case revisions, gate epochs and selection
    revisions never decrease.
- **Policy revisions.** Refresh receipts follow one another in strictly
  increasing revisions, none after the case's revision. Each leads to the
  next captured policy revision, and the last leads to the current one.
  Across generations, earlier receipts never change or disappear.
- **Annotations.** A tombstone must name exactly its deleting policy. A
  malformed or unknown-schema tombstone deletes nothing, so the bytes it
  claims to cover are reported as missing. A derivation record must name
  retained derivative and original capture records.
- **Unknown schemas.** A transaction, generation manifest, capture record,
  tombstone or derivation record that names another integer schema is
  reported as `unknown_schema` and is not interpreted.
- **Evidence.** Every capture record parses. Directory manifests parse, their
  members are present, and their file sizes add up to the record's size. An
  object whose every storing capture carries a retention tombstone is
  reported under `deleted_by_policy`, not as missing. A tombstoned capture
  whose bytes remain is reported under `awaiting_reclamation`. A missing
  object that a live capture or a published record needs is a problem.
- **Payloads.** `--payloads` reads every retained representation: each loose
  object against its digest, each packed member decompressed and checked even
  when a loose copy also exists, and each capture's recorded size. Without
  it, objects are checked for presence only. The result's `scope.complete`
  is then false and `partial` says that evidence integrity is not
  established.

**Cost on large roots (32.04).** The check holds one decoded projection at a
time plus a summary per case, whatever the number of generations. That
summary is the case's revision, gate epochs and selection revisions, and
policy refresh receipts. Each projection any generation names is checked against its digest.
A previously seen version that becomes current again may be read again for
its summary; the check keeps no parsed historical value to reuse. Bytes that match their recorded digest are
parsed without a canonical re-encode, since only canonical bytes are ever
recorded, while duplicate keys and fractions are still refused. Each
projection is decoded for its summary and then released. The head
generation's cases are decoded once more, one at a time, for their bindings.
Peak memory follows the largest projection, and the time follows the total
projection bytes ([performance](performance.md#integrity-checks-at-scale-3204)).

Generation pointers, record-reference identities, projection digests, capture
metadata and history-file identities use `storage.inspection_index`. All
indexes of a pass share a limit of 512 rows or 256 KiB of encoded metadata;
above it they spill into a private SQLite database with a 512 KiB page cache.
The database contains metadata, never projection or evidence payload bytes,
and is removed when the pass finishes or raises an exception. Temporary disk
space grows with the metadata checked. A full or unwritable temporary
directory causes `storage_failure`; a check is never silently shortened.
`TMPDIR` must be outside the state root. Returned problem lists and other
report inventories necessarily occupy memory proportional to the output.
At schema 2 the projection bound means the reconstructed case, with a fixed
16 MiB budget for cached history-file bytes.

- **`--recent N`** checks projections and cases of the head and N earlier
  generations only, the costly part. The transaction chain, records,
  receipts and evidence are still checked whole. The report's
  `scope.projections_checked` names the window. Excluding any generation's
  projections makes `scope.complete` false, even with `--payloads`.
  The default checks every generation, with or
  without `--payloads`.
- **`--progress`** writes one JSON line per step on standard error:
  `{"phase", "generation", "bytes"}`. The phases are `generations`,
  `records`, one `projections` line per generation with the projection bytes
  read so far, `captures`, one `cases` line per current case, `evidence` and
  `payloads`. Standard output and the report are unchanged.

A successful check is storage evidence only. It is never test execution
evidence: it records nothing and makes no gate ready. Diagnosis, recovery
and rebuild commands are 17.02, and export, import and backups are
17.03–17.04.

Task 17.01 also fixed `lifetimes.reclaim`. Case evidence names captures in
projections rather than as envelope object references, so reclaim used to
treat the capture records of recorded evidence as abandoned staging once they
passed the grace period. It now keeps every capture that a case names.

## Diagnosis, recovery and rebuild (17.02)

```sh
ledgislate diagnose [--payloads] [--grace SECONDS] [--recent N] [--progress]
ledgislate recover [--reclaim-staging] [--grace SECONDS]
ledgislate rebuild [--dry-run] [--restore-earlier CASE ... --accept-loss] [--request-id ID]
```

**`diagnose`** (`ledgislate.storage.repair`) never locks, writes or repairs
the state root. It uses the same private temporary-index bounds as `verify`.
It exits 0 when nothing needs attention, and 1 with outcome
`attention_needed` otherwise. Each finding is either `recognized`, with the
exact `repair` command, or carries the `decision_required`. It covers:

- an interrupted publication, with its storage recovery state;
- interrupted packs and maintenance applies;
- prepared or unsettled Git actions;
- hook spool entries;
- orphan staging: captures that no case, live hold or derivation names,
  older than `--grace`;
- a stale projection map;
- every 17.01 integrity problem.

Since 32.04 `diagnose` runs one integrity check, with the same `--recent` and
`--progress` as `verify`, and reuses its report for the stale-map plan. It
used to run two. The plan walks the transactions one at a time and keeps the
latest projection digest per case, not lists of historical digests or
projection bytes. Prepared actions and missing capture-index facts are found
by decoding the current cases one at a time, without retaining a case book.
Its extra work is transaction metadata and a bounded number of reads per
current case; it never repeats the historical projection scan.

**`recover`** acts only on recognized states:

- a pending publication whose root is exactly its `before` (roll forward a
  fully staged generation, or abandon an incomplete one) or its `after`
  (clean up);
- interrupted packs;
- with `--reclaim-staging`, abandoned staging older than `--grace`. Captures
  that a case names are never staging.

Ambiguous, damaged or contradictory publication state is refused, and
nothing changes. Recovery never resolves an external Git action, because
whether Git applied it is decided only through `action diagnose`, followed by
an explicit observe, reconcile or cancel. It never resumes a maintenance
apply, which needs its plan.

**`rebuild`** republishes the projection map the authoritative records
derive: each case's latest `qualification` record names its projection by
digest. Bytes that verify are republished through the ordinary publisher as
a new generation, so history is appended to, never rewritten, and earlier
receipts stay byte-identical and still replay. A projection whose bytes are
lost or altered cannot be reconstructed from records. Rebuild refuses unless
the caller decides explicitly with `--restore-earlier CASE --accept-loss`,
which restores the case's latest earlier intact projection. The decision is
kept in the generation's `repair.rebuild` receipt (restored projection, lost
projections), and `verify` then lists the loss under `acknowledged_losses`
instead of as an open problem. Any other integrity problem refuses the whole
rebuild, including `--dry-run`, as unrecognized corruption to restore from a
backup: for example an altered policy revision, a damaged capture or object,
or an unknown schema.

### Explicit acknowledgement of unrecoverable losses (32.07)

```sh
ledgislate accept-loss --state-root /absolute/root --dry-run --progress --json
ledgislate accept-loss --state-root /absolute/root --confirm-history-loss \
  --plan-digest sha256:DIGEST_FROM_DRY_RUN --request-id accept-reviewed-losses --json
```

`accept-loss` records a decision about missing files. It restores no evidence
and grants no qualification. The dry run uses the full integrity checker,
including hashing retained payloads, and returns `receipt`, `plan_digest`,
`problem_count` and `refusals`. It leaves the state root unchanged. Refusals
exit 1 (`losses_refused`); applying a refused plan fails without publication.
There is no presence-only or recent-generation shortcut for accepting loss.

Applying requires `--confirm-history-loss`. Supply the dry run's
`--plan-digest` to bind that decision to its exact losses and root; a changed
set, restored file or intervening publication conflicts. Without a digest,
the command checks and accepts the losses found during that invocation.
The same request ID and options replay the original receipt, even if further
damage subsequently occurs. A new decision needs a new request ID.
Applying takes the collection guard exclusively, then the writer lock, so a
capture cannot restore a missing payload between inspection and publication.
Other captures and writers wait for the operation; the dry run remains read-only.

One ordinary generation publication records an `integrity.accept_loss`
receipt with the preceding root pointer and:

- the exact transaction/manifest pointer at the start of the intact history
  suffix, the preceding lost sequence interval, and known earlier generation
  identities; unknown identities are not invented;
- each wholly lost, finished, unselected case's ID, context, last known
  `closed_finalized` state, current digest and all known lost projection
  digests. Its matching derived case index is labelled as the source of its
  last known facts. Unknown state, an open or selected case, or an earlier
  surviving projection refuses removal;
- every missing payload digest and the exact capture, directory or record
  that needed it, plus exact dangling record references across a lost prefix.

The new projection map omits the wholly lost cases. Case and capture index
queries follow that map; existing cache files need not be removed. Surviving
capture identities are retained as receipt audit references when case ownership
was lost. They do not become orphan staging merely because those cases were
removed; a later missing capture record is still an integrity problem. These
references assert no invented case ownership and confer no gate clearance.
Surviving
cases, their selections and surviving evidence, policies, projections and history files
are preserved. Missing payloads used by open cases can be explicitly
acknowledged too: the receipt records their exact capture/directory/record
dependencies and verification reports declared absence. Evidence inspection
and readiness still see unavailable bytes; no result or gate is cleared by
the acknowledgement. The command refuses altered files and missing open-case
projections/state. A surviving earlier projection needs an
explicit rebuild/restore decision instead.

`verify` and `diagnose` list native receipts under `loss_acknowledgements`,
the history boundary under `verifiable_history_start`, lost projection
digests under `acknowledged_losses`, and missing payloads under
`declared_absent` with reason `acknowledged_loss`. They still check every
surviving byte in their declared scope. A history scope of
`acknowledged suffix` says that the lost prefix was accepted, not verified;
`complete` with `--payloads` means the retained suffix was fully checked.
Further missing files, altered returned files and new references outside the
receipt remain problems. An acknowledgement never makes absent evidence
available or clears a gate.

Backups preserve the native receipt and retained suffix, omit only the exact
acknowledged absent files, and must still pass full payload verification.
Restore preserves the acknowledgement while recording its own publication.
Portable exports and import receipts carry `source_loss_acknowledgements` as
source audit information: an imported receipt never shortens local history or
waives local integrity checks.

## Portable export and import (17.03)

```sh
ledgislate export (--qualification CASE ... | --all) [--metadata-only] --output FILE
ledgislate import --archive FILE [--attach CASE (--repository PATH | --context C)] [--request-id ID]
```

`ledgislate.storage.portable` writes an uncompressed tar of regular files in
a fixed order, owner, mode and time. Its `MANIFEST.json` declares:

- the format;
- the source: the state root's first generation, and the exported
  generation and sequence;
- the scope: the cases, and `full` or `metadata_only` payloads;
- each case's projection digest and source context;
- the captures;
- every payload left out, with the reason (`not_exported`,
  `deleted_by_policy` or `unavailable`);
- an inventory with the SHA-256 and size of every other member.

The members are the exact case projections, capture records, tombstones and
derivation records (with their originals), payload objects (including
directory members, candidate Git blobs and execution or report output) and
retained policy revisions. `export` creates a new file and never overwrites.
A schema-2 case (31.07) is exported as the schema-1 value it stands for, so an
archive is the same whatever the source's storage format, and `import`
publishes in the destination's format.

`import` validates the whole archive in memory before writing anything:

- **Members.** Each must be a regular file under an expected name.
  Absolute or `..` paths, links, directories, devices, duplicate members,
  undeclared or tampered members, a missing manifest, an unknown format and
  compressed archives are refused.
- **Content.** Every digest must match. Schemas and capture records are
  validated, and every case decodes through the shared domain types.
- **Completeness.** Every capture a case names, and every payload it needs,
  is either present or declared absent.
- **Conflicts.** A case already present with identical facts is reported
  under `already_present`. Differing facts are a conflicting history, and so
  are differing capture records, tombstones or derivations: the import is
  refused and nothing is written.

New cases are published through the ordinary publisher, together with the
captures, payloads and policy revisions, and with a `records.import` receipt.
The receipt keeps the archive digest, the source, each case's source
projection and context, and the declared-absent payloads. The exact request
replays.

Imported cases stay imported:

- they are never selected for, or matched to, a local repository;
- they are read-only: every command that resolves a case to change or act on
  it is refused, and the shared case transaction refuses any change to them,
  so results, reset epochs and action history stay exactly as exported;
- their results cannot clear a local gate through `link` or
  `rewrite reuse`.

Attaching an imported case to a local worktree is explicit:
`--attach CASE --repository PATH` rebinds only its context. After that,
`select` may choose it for that worktree, still read-only. `cases` marks
imported cases, and `check` and `status` add an `imported` block with their
provenance. `verify` checks import markers against receipts. It reports
payloads that an import declared absent under `declared_absent`, not as
missing, while their evidence stays honestly `missing` for present use.

## Backups, restore and rebinding (17.04)

`ledgislate.storage.backups` creates and restores coherent backups. For the
operational guidance, see
[backups and disaster recovery](operations.md#backups-and-disaster-recovery-1704).

**`backup --output DIR`.** The output directory must be new. Backup holds the
collection guard shared, so maintenance waits while captures and
publications continue. It reads `root.json` once and copies:

- every transaction and generation manifest back to the first;
- every projection any generation names, and the retained policy revisions;
- every case history file those projections reach (31.07);
- the capture records and append-only annotations (`staging`, `tombstones`,
  `derivations`, `withdrawals`, `references`, `imports`);
- the hook `spool`;
- configuration (`ledgislate.toml`, `GATES.md`, `retention-pins.json`,
  `hooks.json`, `registrations.json`, `format.json`);
- every payload a retained capture, directory manifest or published record
  needs, written as verified original bytes, so a packed object becomes loose.

The copy is checked with `verify --payloads` at the backed-up generation.
Only then is `BACKUP.json` written: the format, the source (store, path,
generation, sequence, time), the pending work at backup time, the excluded
data with reasons, and the SHA-256 and size of every copied file. Leases,
views, pending intents, pack intents and maintenance intents are excluded.
Any failure, including an object removed while copying, deletes the partial
copy.

**Memory (31.05).** Backup walks the generations one at a time and streams
each file into the copy while hashing it. A transaction, manifest,
projection, policy revision or history file must match the digest that names
it; otherwise the backup is refused. Only each file's name, SHA-256 and size
are kept for the inventory. A history file is read once, however many
versions reach it. Restore hashes and copies each file in chunks. Both then
run `verify`, which keeps one projection at a time: per case version, only
its revision, gate epochs, selection revisions and policy refresh receipts;
each generation's root pointer, rereading transactions and manifests for
each pass; and a bounded cache of decoded history files (`HISTORY_BUDGET`).
Peak memory therefore follows the largest case, which any whole-case read
decodes, not the number of versions or the bytes of metadata history.
Inventories and verification are unchanged.

**`restore --backup DIR`.** The destination is the new state root given by
`--state-root`, and it must not exist. Restore accepts only a directory whose
files exactly match its `BACKUP.json` inventory (no missing, unlisted or
altered files, and no links). It copies those files, re-runs
`verify --payloads`, and requires the backed-up generation. It then:

- writes `restored.json`, listing the restored repository registrations;
- publishes one `backup.restore` transaction through the ordinary publisher,
  which cancels every preparation active at backup time with the shared
  domain `cancel`.

**`rebind --repository PATH`.** This confirms a restored registration whose
location still matches by path and filesystem identity. With
`--relocate REPOSITORY`, it applies the domain `relocate` to a moved
repository. Until a restored repository is rebound, every command that
resolves it by path refuses.

## Bounded memory for large objects (27.04)

Every path that may touch a whole evidence object streams it in 1 MiB chunks:
`representations.iter_object` yields its original bytes and checks the
digest (and a packed member's recorded size) after the last chunk, and
`verify_object` consumes it. That covers:

- capture verification and directory members;
- snapshot and `verify --payloads` integrity checks, and the loose-object
  sweep;
- recovery's check of a pending publication's objects;
- pack writing, verification, recovery and rewriting;
- budget estimates;
- export, which verifies each payload when planning the archive and streams
  it into the tar file, verifying it again;
- backup and restore, which copy objects and backup files chunk by chunk;
- format migration.

Reclamation recognizes a directory manifest from an object's first chunk
before reading it whole. Working memory is therefore independent of object
size. `read_object` still returns whole bytes, for small objects such as
manifests and derivation sources (at most 64 MiB). A portable import still
reads its archive into memory.

## Locks, ordering and wait policy (18.03)

A state root has two locks. Both are advisory `flock` locks on directories
that cannot be removed while the root holds anything (32.03). Each is also
taken on its legacy file, which earlier versions lock, whenever that file
exists.

| Lock | Mode | Held by | Wait |
| --- | --- | --- | --- |
| writer: the root directory, then `lock` | exclusive | the short critical section of every publication and of every save of registrations, pins and the hook manifest; recovery, rebuild, deletion, packing and reclamation | CLI writes wait up to `LEDGISLATE_WRITER_WAIT` seconds (default 30; 0 fails at once), then fail with a typed `conflict` that is safe to retry with the same request. Library callers fail at once unless they pass a wait. |
| collection guard: `objects/`, then `collect.lock` | shared for captures, staging holds, imports and backups; exclusive for `maintenance apply` and format upgrades | storing bytes and recording their use, and destructive collection | Polls for up to 600 seconds, then fails with a typed `conflict`. |

- **Lost lock files (32.03).** Deleting every regular file at the root's top
  level except `root.json`, the lock files included, leaves the root
  lockable. A writer in flight keeps the root directory locked and finishes
  its publication, and everyone else waits for it. `writer_active`, the
  in-flight probe, takes a shared non-blocking lock on the root directory,
  and on `lock` when present. Writers never recreate `lock`.
  `collect.lock` is still created on first use, after taking the `objects/`
  directory lock, as earlier versions did. Losing only that file does not
  require `recover`; no held guard recreates its own missing name (32.06).
  `recover` recreates
  the files for earlier versions when `lock` is gone (32.02). Roots created
  before 32.03 work unchanged, with no format change or upgrade step
  ([state files](state-files.md#writer-lock)).
- **Separate descriptors.** Each lock uses its own descriptors on its own
  inodes: the root directory and `objects/`, then the two files. `flock`
  conflicts between any two descriptors, even within one process, so the
  locks are independent of each other and exclusive among writers.
- **A replaced collection guard (32.06).** After taking both locks, the
  guard checks that `objects/` and `collect.lock` still name their locked
  inodes. Captures and staging pins re-check before publishing durable
  state. Exclusive maintenance re-checks immediately before every destructive
  unlink, including loose objects, pack members/locators, pack recovery and
  intent cleanup. A removed or replaced name is a typed `conflict`; the
  operation stops instead of continuing beside an older file-only client.
  Maintenance records its intent before pack recovery too, and leaves it
  for the exact `maintenance apply` retry. Once that guard releases, a new
  acquisition may recreate the missing legacy file under the directory
  lock. Explicit retention pins still serialize with tombstones under the
  writer lock. These advisory checks coordinate cooperating clients; they
  do not contain a hostile process replacing names between system calls.
- **A replaced writer lock file (32.02).** Every durable write under the
  writer lock re-checks, with one `lstat`, that the legacy `lock` name still
  holds the locked inode. It refuses with `conflict` if another file
  replaced it, so a writer of an earlier version on a recreated file can
  never publish beside this one. A removed file is no conflict
  ([recovery](recovery.md#recovery)).
- **Order.** When both locks are needed, the collection guard is taken first
  and the writer lock second, as maintenance does. Nothing takes the guard
  while it holds the writer lock. Waits are bounded, so even a violation
  could not hang forever, but a tracer confirms the order holds.
- **No external work under the writer lock.** Git, runners, scripts, editors,
  capture of files or directories, and transformations all run before or
  after the critical section, never inside it. Inside it, only storage reads,
  domain decisions and durable writes happen, which is what bounds every
  wait.
- **Hooks.** A Git hook that re-enters the ledger during a wrapped commit
  runs while the wrapper holds no lock, so it cannot deadlock finalization.
  Spool entries are written without the writer lock, so a busy ledger still
  records the commit.
- **Temporary-file sweeps.** A publication removes stale temporaries only
  from what is written under the writer lock: `root.json`,
  `registrations.json`, `retention-pins.json`, `hooks.json`, `format.json`,
  `transactions/`, `generations/`, `projections/`, `policy/` and `pending/`.
  Captures, holds, the spool, import markers, packs and maintenance intents
  are written without the writer lock, so their temporaries may belong to a
  live process. They are never swept, except by a format upgrade. An upgrade
  takes the collection guard exclusively and then the writer lock, so no
  capture can be in flight, and it sweeps every temporary outside `objects/`
  that a killed upgrade step may have left.

**Audit.** The 18.03 audit found two defects.

1. Concurrent writers to independent cases failed: the writer lock never
   waited, and 5 of 8 racing `done` commands were refused.
2. The sweep deleted live capture temporaries. This turned a concurrent
   capture into a `storage_failure`, or a sweep into one when another sweeper
   removed the same file first.

Both are fixed. A tracer then followed every lock descriptor and every child
process across 440 tests on macOS and 332 tests on Linux (including
execution, runs, reports, wrapped commits, hooks, batches, recovery and
maintenance). It found no process spawned, and no guard requested, while
product code held the writer lock. The only hits were tests that hold the
lock on purpose to prove hooks never block on it.

**Live writers versus interruptions (G18.1).** A pending intent exists both
while a writer is publishing and after a writer was killed. `verify` and
`diagnose` tell the two apart with a nonblocking shared probe of the writer
lock on a read-only descriptor, released at once (it writes nothing and never
waits). While another process holds the lock, its intents are reported as
`in_flight` (`verify`) and `publication_in_flight` (`diagnose`): they are not
problems and `recover` is not offered. Verify again once the writer finishes
to check its result. Only an intent with no live writer is an interrupted
publication. Before this, a `verify` racing an ordinary `done` failed with
`ok: false`. The probe is momentary, so a library writer that passes no wait
could see a typed `conflict` during it and retry, like any other contention.

**Known gap (2026-10-27).** Both lock files were removed from a consumer's
root holding 1,003 generations by something outside Ledgislate; nothing else
in the root changed. `acquire_writer_lock` then reported the root as not
initialized (`invalid_request`, the usage exit code), `writer_active`
answered that no writer was active, `diagnose` had no finding for the state
and `recover` could not run, since it needs the lock. Until 32.01–32.03
land, restore such a root by recreating `lock` exactly as `create_root`
does (`O_CREAT|O_EXCL|O_NOFOLLOW`, mode 0600, file and directory fsync)
while no writer can be running; `collect.lock` is recreated on first use.

## Abrupt death and exact retries (19.04)

A process can be killed between any two file operations. The
[abrupt-death matrix](testing.md#abrupt-death-matrix-checks-1904) kills real
commands before every boundary and retries them. It found that a retry could
be refused forever by what the dead process left behind:

- **Temporaries.** Every durable write's temporary name now carries a
  per-process suffix after the operation's token. A temporary left by a dead
  process therefore never blocks a later attempt: holds, tombstones, staged
  objects and capture records were all affected. Recovery still removes
  stale temporaries only where the writer lock owns them. Elsewhere they are
  inert files that anything listing a directory already ignores.
- **Completed writes.** An exclusive write whose final name already holds
  exactly the same bytes is that write, already published by the earlier
  attempt. It succeeds. Different bytes are still a conflict.
- **Holds.** Writing the hold for the same token replaces it, so a retry
  refreshes the dead attempt's lease instead of failing on it.
- **Scans ignore temporaries.** Every scan that reads records, intents,
  locators, tombstones or transactions by name now skips temporaries
  (`files.entries`). The matrix found an evidence-loss bug that predates
  19.04. A pack killed while advancing its intent left a complete temporary
  holding the next phase, whose name ends in `.intent.json`. Pack recovery
  read it as an intent and finished the pack, removing the loose originals.
  It then rolled back the real intent, removing the pack and its locators,
  so every copy was lost. A stray temporary locator also made `verify` fail.
  Pack recovery now refuses, in every phase, to roll back while any loose
  original is missing.

With these, every killed publication, wrapped commit, deletion, pin and
maintenance step in the matrix recovers and retries to exactly the
uninterrupted outcome. Git runs at most once.

## Whole-root readers and the capture index (31.07)

Reclamation (`lifetimes.reclaim`), orphan staging in `diagnose`, metadata
purge and retention proposals (`maintenance plan`, `retention holds`) need
every case's references to captures. They read
`capture-index/<case>.json`, which the writer keeps after each publication:
the case's raw reference facts (`domain.holds.case_facts`) beside the digest
of the projection they came from. An entry is used only while that digest is
the one the generation names; anything else is decoded in memory. Holds that
depend on the clock or on other cases are decided when read
(`references_from`). The index is derived data outside the published format,
and reads never write it.

## External action boundary

Preparation and observation have durable IDs. Do not hold ledger locks over Git,
editors, runners or transformation code. A crash after external success but before
ledger finalization is pending bookkeeping. Reconciliation inspects exact recorded
facts; it never reruns Git automatically. Reset/observation ordering that cannot be
proven does not get a qualified receipt.

See [actions](actions.md), [retention](retention.md), [operations](operations.md)
and [security](security.md).
