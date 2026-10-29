# Case storage whose current state does not grow with history (design, 30.12)

Status: design, reviewed in task 30.12; implementation is tracked as the
`case-storage` sequence (31.01–31.09). Task 31.01 implements the storage
layout ([as implemented](#as-implemented-3101)); since 31.02 storage format 2,
which writes it, is current, and `migrate-cases` moves an existing root to it
([migrating cases](storage-versions.md#migrating-cases-3102)).

## The problem, measured

A case's projection holds its whole history: every candidate, ticket, attempt,
evidence row, decision, revocation, predicate, action use, reset request,
preparation, action, execution, report, evaluation, result choice, link,
handoff, adoption and rule, and the full qualification with every result,
reset event and policy event. A change re-encodes the whole case, and
publication keeps a new digest-named projection for every change.

Measured on this repository's fixture (one case, three gates, successive
manual `done` results with short messages on one gate,
`tests/test_storage_performance.py` fixtures, macOS, 2026-10-26), the same
shape as the 2026-10-26 audit:

| Results | Current projection | All retained projections | Transactions directory |
| ---: | ---: | ---: | ---: |
| 10 | 27,295 B | 201,180 B | 7,016 B |
| 100 | 192,716 B | 10,200,811 B | 65,338 B |
| 500 | 928,316 B | 234,848,211 B | 324,938 B |

Each result adds four rows, about 1,837 bytes: a ticket (about 783), an
attempt (about 54), an evidence row (about 446) and the result (about 554).
The rest is constant in the fixture: the qualification without its results
(about 3.4 KB, plus a 3.1 KB frozen policy), the candidate (about 1.6 KB)
and the case header. The current projection is therefore O(H) for H results,
and the retained projections O(H²). Messages themselves total about 5 KB at
500 results. Retention never reclaims this metadata, and the `max_bytes`
budget does not count it.

Not every row is written once. Preparations, actions, executions and
handoffs change state by replacing their row in place (for example
`preparations.cancel`, `action_states.observe`, a finishing execution), and
writes look rows up by ID: issuing a ticket checks for a retry with the same
ticket ID, and `preparations.find` searches by action ID. A layout must
support both without reading the history.

## The layout

**History entries.** Every row of the collections above, and every reset
event and policy event, is stored as an entry: `{kind, key, previous, row}`.

- A row with an identity (a ticket, result, evidence row, decision,
  predicate, preparation, action, execution, handoff or other row with an ID)
  has that identity as its `key`. A row that changes state gets a new entry
  whose `previous` names the exact location and digest of the version it
  replaces, so a version chain is explicit and verifiable; nothing is
  resolved by "latest".
- A row without an identity that only ever appends (attempt events, action
  uses, reset requests, revocations, reset and policy events) has a null
  `key` and is identified by its location. Several attempt events of one
  ticket are therefore separate rows, never replacements.

They are called entries, not records, because transaction records
([identities and records](identities-and-records.md)) already exist and keep
their meaning.

**Batches.** The entries one write appends to one case are stored together as
one immutable batch, canonical JSON stored by digest under `history/`. A
write therefore adds one batch per changed case, never one file per row (it
also adds log and row-map nodes; see the file count below).
Candidates and frozen policies are separate entries stored once by digest and
shared by every case and version that names them.

**The log.** A case's batches are listed in order in an append-only 64-ary
tree of batch digests. Full nodes are immutable; a write adds new nodes along
the right edge only (about 0.8 KB at 10 batches, 4.5 KB at 500).

**The row map.** A persistent radix trie keyed by the SHA-256 of
`kind:key` (16-way interior nodes, leaves of at most 16 keys) maps each keyed
row to the batch and position of its current version. A write rewrites only
the paths to the leaves it changes. It serves every lookup by ID and names
the current version of every changed row. It also holds keys the writer
derives:

- `attempts:<ticket>`, listing that ticket's attempt events, for writes that
  check a ticket's progress;
- `withdrawn:<result>` and `unavailable:<result>`, present while the result
  is in that set. Today `withdrawn` and `unavailable` are sorted sets the
  qualification replaces whole, and a result can leave `unavailable`, so they
  are stored as keys that are added and deleted, not as appended entries;
- `predicate:<gate>:<epoch>:<inputs digest>`, naming the newest predicate for
  those inputs, so a candidate refresh finds the fresh predicate of each gate
  with one lookup.

**A compact current-case record.** The projection named by the manifest
becomes schema 2 and holds only what current state needs:

- the case header: ID, context, state, archived flag, origin, closing facts
  and the contexts it is selected in (as today);
- the qualification without its results and events: gates with their
  selections and epochs, population, graph, policy ID, revision and flags;
- the frozen policy and the current candidate by digest;
- for each gate, the locations of what readiness reads: the selected result,
  its evidence rows and the results it consumes; the decisions of the gate's
  current epoch and their revocations; and the newest predicate fresh for
  the gate's current inputs. Today `_with_evidence` and `satisfied` scan every
  evidence row, decision, revocation and predicate, although only these can
  change the outcome; the lists are bounded by the current epoch's
  decisions, and a reset empties them;
- the log's root digest and length, the row map's root digest, and counts
  per kind.

In the transaction, the `qualification` record keeps naming the case's
projection by digest, now the current record's.

**Reads.** Current state (`check`, `status`, readiness) reads the current
record, the frozen policy and the batches its per-gate locations name.
Readiness evaluates over those rows only; the full-scan evaluation stays as
its oracle.
A lookup by ID reads one row-map path and one batch. A full `Case` is rebuilt
by walking the log: each collection lists its rows in the order of their first
version, each at the version the row map names, which is exactly today's
tuple order, since replacement keeps a row's position. `withdrawn` and
`unavailable` are rebuilt, sorted, from their keys.

## As implemented (31.01)

`storage.case_entries` writes and reads the layout above at storage format
`ENTRIES` (2). Admission refused that format until 31.02 shipped its
migration, after 31.07 had taught every other storage operation the layout;
format-1 roots are written exactly as before.

- **Entries** are `[collection, epoch, position, row, previous]`. Every
  collection, including the qualification's `results`, `reset_events`,
  `policy_events`, `withdrawn` and `unavailable`, keeps each row at a
  position. A row replaced in place gets a new entry at its position whose
  `previous` is the location the row map names for its identity. Any other
  change (a removal, a reordering, or a replacement of a row with no
  identity) rewrites that collection under a new epoch, so `withdrawn` and
  `unavailable` are ordinary collections rather than added and deleted keys.
- **Rebuild** walks the log and takes each collection's rows of its current
  epoch by position; the record's counts must match exactly. The result is
  the schema-1 value byte for byte, so a schema-2 case decodes through the
  same domain constructors.
- **The row map** holds identities only (candidates, tickets, evidence rows by
  result, decisions, preparations, executions by ticket, links, handoffs,
  adoptions and results), each naming its newest entry; a lookup ignores an
  entry of an earlier epoch. Rows without an identity are found through the
  log.
- **Writes** encode the changed cases as before and diff each against its
  previous schema-1 value in memory; the only history they read are the
  row-map paths of replaced rows and the log's right edge. A case whose
  previous projection is schema 1 is written whole once.
- **Publication** writes the new files through `writer-staging/` under
  `history/<two hex digits>/`, and the pending intent lists them, so recovery
  rolls them forward or abandons them with the rest.
- **Replay** of a recorded request returns a lazy book of its generation.

Measured with the implementation on the same fixture (macOS, 2026-10-26),
against the model below:

| Results | Current record | Written by one `done` | Retained (history + projections) | History files |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 4,933 B | 10,047 B (6 files) | 0.11 MB | 54 |
| 100 | 4,939 B | 15,277 B (10 files) | 1.4 MB | 794 |
| 500 | 4,939 B | 19,048 B (10 files) | 8.0 MB | 4,724 |

The record is about 0.6 KB larger than modelled (each collection's epoch and
count); retained bytes include the schema-1 projections written before the
case reached format 2.

`tests/test_case_entries.py` holds the layout's guarantees on real roots: a
constant record, write growth, the full-decode oracle, lookups that read one
map path and one batch, version chains and epoch rewrites, recovery after a
crash at every publication point, damage, pure reads, earlier schema-1
generations and format admission. `tests/case_entries_oracle.py` reruns other
suites with every root at format 2, child processes included, and checks every
write against its schema-1 value. (Child processes are patched through a
chained `sitecustomize` since 31.07; the earlier `usercustomize` never loaded
in a virtual environment, so before then only in-process writes were checked.)

Storing a write's new nodes in one file was measured and rejected in 31.06
([accounting](#accounting-of-retained-metadata)).

## Reading current state (31.08)

`domain.current.current_rows` names, from the whole case at each write, the
rows its current state reads:

- each gate's selected result, and the evidence rows of it and of the results
  it consumes;
- the decisions of each gate's current epoch and their revocations;
- the newest predicate fresh for each gate's inputs;
- the latest candidate and rules;
- under a weight limit, the executions its report samples and each checked
  gate's newest timed run, with the tickets, candidates and reports those
  name.

The schema-2 record keeps their locations under `current`. They come from the
write itself, the previous record, the row map, or, only for an older row
with no identity that has just become current, one walk of the log.
`StoredCases.view` (and `CaseBook.view`) decodes a partial case of exactly
those rows through the ordinary constructors, and `check` reads it. A case is
resolved by context to its ID without being decoded (`CaseBook.current_id`).

On the storage fixture `check` then reads the record, the shared policy and
candidate and one batch, the same files at every history length, where
decoding the whole case read every batch (macOS, 2026-10-27):

| Results | `check`: history files, bytes read (history + record) | Decoding the whole case |
| ---: | ---: | ---: |
| 10 | 4, 14.3 KB | 13, 36.6 KB |
| 100 | 4, 14.3 KB | 105, 226 KB |
| 500 | 4, 14.3 KB | 511, 1.07 MB |

That is about 5 KB more than the model's 9.6 KB, which left out the shared
candidate and the record's locations and collection counts. Readiness, satisfaction, clearing
captures, the weight limit report and the latest candidate and rules of the
partial case equal the whole case's. `case_entries_oracle.py` checks that on
every write of the suites it runs, under two clocks and two evidence states.

## Reading status (31.09)

`status` reads the same partial case, plus what it derives from the whole
history, which the writer keeps in the record under `derived`
(`domain.current.summary`): each gate's opaque revision, the expectation
fields (`candidate_epoch`, `policy_epoch`, `population_revision`) and each
gate's weight. The partial case also holds the selected results' adoptions.
A weight's excluded runs grow with every run of its gate, so `status` now
counts them (`excluded_count`, `excluded_reasons`) and lists them only with
`--excluded-runs`. That option and `--weight-environment` read the whole case,
as `history` and `evidence` do. Schema-1 roots derive the same values from the
decoded case, so both formats give the same output.

On the storage fixture (macOS, 2026-10-27) `status` reads 4 history files and
about 15.9 KB (8.9 KB of history, a 7.0 KB record with its derivations) at
10, 100 and 500 results, where decoding the whole case read 13, 105 and 511
history files (26 KB, 215 KB and 1.06 MB of history).

## Storage operations over schema 2 (31.07)

- `verify` checks everything a schema-2 record reaches with
  `case_entries.check` and reports problems against the case's projection;
  `diagnose` reports them.
- `rebuild` treats a record as intact only when everything it reaches
  verifies, so `--restore-earlier` steps back to the newest such record.
- Since `snapshot`'s `Projection.value()` is the rebuilt schema-1 value, views
  and the snapshot API need no other change.
- `export` writes that schema-1 value, so no new archive format is needed:
  an archive of a schema-2 root equals one of the equivalent schema-1 root.
  `import` publishes through the ordinary writer, in the destination's
  format.
- Both backups copy every history file the records they copy reach.
- An upgrade's authoritative digest covers `history/`.
- The upgrade's whole-root sweep skips `history/`, which only writer staging
  feeds; the explicit recovery sweep never listed it.
- Whole-root readers use the capture index
  ([storage and recovery](storage-and-recovery.md#whole-root-readers-and-the-capture-index-3107)).
  `verify`, and therefore `diagnose`, still read every history file, by
  definition.

On the storage fixture (macOS, 2026-10-27) the whole-root readers' facts come
from one index file per case: 1.1 KB, 5.7 KB and 26.1 KB at 10, 100 and 500
results, about 50 bytes per capture. Decoding every case instead read 13, 105
and 511 history files. The references they give equal the full walk's at
every size. The index entry is rewritten with each write of its case, so that
write grows by about the same 50 bytes per capture; it is a cache, replaced
in place, not retained history.

## Paged history and evidence (31.03)

Each collection keeps a position tree: an append-only 16-ary tree whose
leaves list, by position in the collection's current epoch, where each row's
newest version is. An evidence row's item also carries the count of evidence
items before it and its result's gate; a result's item carries the position
of its evidence row. Interior items carry the evidence count before their
first row, so an item offset is found by descending the tree. The row map
lists the evidence rows citing each capture (`capture:<id>`). An evidence row
replaced in place rewrites its collection, so the counts stay exact; a
result whose evidence row is appended later has its item updated.

`storage.case_pages` builds a page from the rows it shows with the same
per-collection event functions as the whole listing
(`domain.history.SEGMENTS`); totals come from the record's counts, and
withdrawal events from the captures the store withdrew. `history`,
`evidence` and the Python API's `history_page` use it. A filter that must see
every row (`--gate`, `--capture`, `--availability`) decodes the whole case,
and the response says which it did (`read`). A record from before 31.03 has
no `positions`: it is listed whole until its next write indexes every row
once.

A page reads the position-tree nodes over its rows and each row's batch. On
the storage fixture (macOS, 2026-10-27), history files read by a 50-row page:

| Results | First 50 events | 50 results from mid-history | 50 evidence items from mid-history | Whole case |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 20 | 11 | 10 | 17 |
| 100 | 58 | 64 | 59 | 109 |
| 500 | 59 | 68 | 61 | 515 |

A page costs about one batch per row it shows; the trees add a level at 16
and 256 rows, so a page reads one more node at those sizes. Measured again
with everything since 31.01 (located rows and kept derivations in the record,
position trees and capture keys):

| Results | Current record | Written by one `done` | Retained (history + projections) | History files |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 8,016 B | 16,803 B (10 files) | 0.16 MB | 105 |
| 100 | 8,029 B | 24,144 B (20 files) | 2.2 MB | 1,739 |
| 500 | 8,031 B | 32,671 B (24 files) | 13.5 MB | 10,556 |

against 928 KB written and 235 MB retained at 500 results with schema 1. The
record stays constant, and a write grows only with the depth of the log, the
row map and the position trees.

Writes still decode the whole case, so located rows are simply recomputed;
the derived `attempts:` and `predicate:` keys above are needed only once writes
stop decoding history.

## Worked size and work model

Derived by encoding the fixture's actual rows in the layout above (canonical
JSON, one batch per `done`, four row-map keys per `done`) and counting the
files each `done` adds. All 500 fixture results are on one gate, so one gate
has a selection and no decision or predicate. The
"today" columns count case projections only; transactions, manifests, the
case index and evidence are written and read the same way in both layouts.

| Results | Current record | Metadata written by one `done` | Retained case metadata | Read by `check` |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 4.3 KB (27.3 KB today) | 10.2 KB (27.3 KB) | 0.10 MB (0.20 MB) | 9.6 KB (27.3 KB) |
| 100 | 4.3 KB (193 KB) | 15.9 KB (193 KB) | 1.5 MB (10.2 MB) | 9.6 KB (193 KB) |
| 500 | 4.3 KB (928 KB) | 19.2 KB (928 KB) | 8.8 MB (235 MB) | 9.6 KB (928 KB) |

- **Current record:** constant: 3.4 KB of qualification without results,
  the header, digests of the policy and candidate, the per-gate locations
  and the two roots. It grows with gates, contexts, kinds and the current
  epoch's decisions, not with history.
- **One write** at 500 results: the batch (2.2 KB), the log's right edge
  (4.5 KB), the changed row-map paths (8.2 KB for four keys) and the current
  record (4.3 KB). It grows as O(log H), from the depth of the log and the
  row map.
- **Retained in total:** O(H log H) instead of O(H²): 8.8 MB at 500 results
  instead of 235 MB.
- **Files:** about 12 per write (one batch, log and row-map nodes, one
  current record) instead of one projection: 6,157 files at 500 results
  instead of about 500. `history/` fans out by the first two digest hex
  digits. 31.06 reports file counts beside bytes and measured storing a
  write's log and row-map nodes in one file: fewer files, but lookups read
  about ten times as many bytes, so nodes stay separate
  ([accounting](#accounting-of-retained-metadata)).
- **Reads:** the current record (4.3 KB), the frozen policy (3.1 KB) and one
  batch per location (one 2.2 KB batch in the fixture), so `check` is
  constant in H. A history page reads the log nodes
  and batches it shows.

Execution-rich cases have larger rows but the same shape. Gates selected
from different batches each add one batch to a `check`.

## Guarantees, and how each is kept

- **Exactly-once receipts.** Unchanged. A transaction's envelope and intent
  name the batches, log and map nodes and current records it publishes; a
  retry is recognized by the request index (30.09) and returns the original
  receipt. Today a replay returns the original generation's cases decoded in
  full (`_load_cases_at`); it must return a lazy book instead (31.01).
- **Deterministic replay.** Every file is canonical JSON named by digest, and
  a request's entries depend only on its inputs, so replaying a request
  produces the same digests. Transaction bytes stay the authority.
- **Recovery.** Batches and nodes are immutable content files like
  projections and policies. A pending intent lists them; recovery rolls the
  publication forward (all present and verified) or abandons it, exactly as
  today. Nothing is reachable until the root names the generation.
- **Snapshot coherence.** A generation's manifest names its current records;
  everything they reach is immutable, so a book over one manifest (30.08's
  lazy book) stays one snapshot however late a batch is read.
- **Damage isolation.** A damaged batch or node affects the cases that reach
  it and is refused when used. Unlike today, history is shared between a
  case's versions: a damaged early batch is reached by every later current
  record of that case, so `--restore-earlier` cannot step around it (see the
  contract table). Shared candidates and policies are reached by every case
  that names them, as policy revisions are today.
- **Independent oracles.** Every implementation task keeps the full decode as
  an oracle: rebuilding the complete `Case` from the current record, log and
  row map must equal decoding the schema-1 projection, for every case of every
  fixture and of migrated roots.
- **Selected-result provenance.** A selection names its result's batch,
  position and digest, so the exact selected result, with its evidence and
  consumed inputs, is verified when read.
- **Format versioning.** Schema-2 projections are a new storage format
  version. Readers decode both schemas, so earlier generations, whose
  projections stay schema 1 and byte-identical, remain readable; an older
  binary refuses the root by its format version instead of misreading it.
  `upgrade` keeps its rule of changing no transaction or projection: it only
  declares the format. Migration is an ordinary, idempotent publication.

## Checked against the existing storage contract

Each rule of [publication](publication.md), [recovery](recovery.md),
[storage and recovery](storage-and-recovery.md),
[storage versions](storage-versions.md), [snapshots](snapshots.md),
[cases](cases.md) and the [architecture](architecture.md), and what the layout
does with it:

| Rule | With history entries |
| --- | --- |
| Every file but `root.json` and an intent is immutable, written exclusively; a content-addressed file that already exists is verified (02.03) | Batches, nodes, shared entries and current records are content-addressed files. Sharing makes an existing file common: it is verified, not rewritten |
| The intent names every changed file before any is written; the root replacement is the linearization point (02.03) | The intent also lists the new batches and nodes, written in step 5 with the projections, before the root |
| Abandoning removes only the attempt's transaction and manifest; shared content-addressed files are kept (02.04) | Unchanged: an abandoned attempt's batches and nodes stay as unreferenced content files, as its projections do today |
| Publication makes its temporaries in `writer-staging/`, and explicit `recover` and `rebuild` sweep temporaries anywhere but `objects/` (30.09, 19.04) | Publication is unchanged. The explicit sweep would list every history file; it should skip `history/`, whose files are written only through `writer-staging/` (31.07) |
| No external work under the writer lock (18.03) | Only encoding and durable writes of the change's own files happen under it |
| Readers take no lock and write nothing; the case index is written only by the writer (02.03, 30.08) | Readers never write history files. A case index entry names the current record's digest |
| A request ID publishes once; a retry reads only its own transaction and manifest (02.04, 30.09) | Unchanged, once a replay returns a lazy book rather than decoding every case of its generation (31.01) |
| Whole-root readers decode every case: reclamation's `case_references`, retention holds and classes, `diagnose`, export (17.02, 17.03) | Read from batches, they would open one file per batch instead of one per case. 31.07 adds a derived per-generation index of the captures and holds that cases name, written by the writer like the case index, so these readers do not walk history. It stores raw facts (captures, classes, closure times, unsettled actions), since holds depend on the clock and on other cases and are decided when read; export still reads the cases it exports |
| `verify` checks every transaction, manifest, every projection any generation names, and every current case through the domain (17.01) | It also checks every batch and node any generation's current record reaches: digest, schema, version chains, log order and counts, and that the row map names each row's newest version. The full `Case` is rebuilt and checked as today, at a cost linear in retained metadata |
| `rebuild` republishes the projection each case's latest `qualification` record names; lost bytes need `--restore-earlier CASE --accept-loss` (17.02) | The `qualification` record names the current record. A lost current record or right-edge node can still be stepped around by restoring an earlier current record. A lost batch or shared node that every later version reaches cannot: the case's history is then partial, and the remedy is a backup or an acknowledged loss naming the files (31.07) |
| `diagnose` never writes the state root, and captures a case names are never staging (17.02) | Entries name captures exactly as projections do. Since 32.04, large inspections may use private disposable indexes outside the root |
| Export members are exact projections, capture records and payloads; import validates everything in memory first (17.03) | The archive format gains current records, batches and nodes; a format-1 archive is still imported. Import compares decoded facts as today and publishes in the root's format; its receipt keeps each source projection's digest |
| Both backups, `backups.create_backup` (17.04) and `versions.backup` (02.06), copy projections and are verified | Both also copy every batch, node and shared entry their generations reach, and the copies are verified the same way (31.07) |
| `snapshot` exposes projections as values, and views render them (02.05) | A schema-2 projection value is the current record; `Projection` and views rebuild the full `Case` where they need history (31.07) |
| Every read and write admits the format; an upgrade step changes no authoritative byte (02.06) | Schema-2 current records are written only at the new format version, which an older binary refuses. The authoritative digest of an upgrade also covers `history/` |
| Packing and retention act on evidence objects ([retention](retention.md), 16.03) | History files are not evidence: they are never packed or reclaimed, and they reference payloads by digest |
| Large messages and request bodies are not copied into permanent metadata (architecture) | Entries hold exactly the fields today's rows hold; payloads stay objects |
| Imported cases stay read-only, checked against their receipts (17.03) | Unchanged: the read-only marker and receipt bind the case, not its encoding |

Because `verify`, `rebuild`, export, import, backups and the snapshot API all
read projections directly, they must handle schema 2 before any root writes
it. That work is 31.07, and 31.02, which enables the format, requires it.

## Migration of existing roots

1. `upgrade` raises the format version (no byte of history changes).
2. `migrate-cases` publishes one generation that re-encodes every current case
   in the new layout, under the writer lock, resumable through the ordinary
   pending-intent protocol and repeatable by request ID. Its receipt records
   each case's schema-1 projection digest and the oracle's equality result.
3. Before publishing, every rebuilt `Case` is compared with its schema-1
   decode; any difference refuses the migration and publishes nothing.
4. Earlier generations keep their schema-1 projections. History reads decode
   whichever schema a generation names.

A root with no publication after migration is unchanged in meaning; a backup
taken before migration restores as a schema-1 root. Implemented in 31.02 as
`ledgislate migrate-cases`
([migrating cases](storage-versions.md#migrating-cases-3102)).

## Accounting of retained metadata

Superseded current records and log and row-map nodes cannot be rebuilt from
transactions, which name only each case's projection; epochs, selections and
events live in the case files alone. So, like today's projections, they are
retained with their generations and never reclaimed. With this layout they
grow as O(H log H) instead of O(H²). Since 31.06, `status` and
`maintenance plan` report metadata files and bytes by kind beside the
evidence budget ([case metadata](retention.md#case-metadata-beside-the-budget-3106)).
The kinds are transactions, manifests, current and superseded projections,
history files and policies.

Measured with `tools/measure_metadata.py` (one case, `done` results recorded
one at a time, format 2):

| Results | Files | Bytes | History | Superseded records | Transactions and manifests |
| --- | --- | --- | --- | --- | --- |
| 10 | 138 | 168 KB | 105 files, 70 KB | 10, 79 KB | 22, 11 KB |
| 100 | 2,030 | 2.3 MB | 1,727 files, 1.4 MB | 100, 0.78 MB | 202, 107 KB |
| 500 | 12,067 | 14.0 MB | 10,564 files, 9.5 MB | 500, 3.9 MB | 1,002, 531 KB |

**One file per write for log and row-map nodes (31.06): rejected.** A write
adds about 1.9 log nodes and 8.4 row-map nodes at 500 results, beside its
batch and about 9.8 position-tree nodes. Storing a write's log and row-map
nodes in one file would cut its files from about 21 to about 12, but every
read of a node would read the file of the write that made it:

| Results | Log and row-map files per write | Bytes per row-map lookup | Bytes to list the log |
| --- | --- | --- | --- |
| 10 | 5.2 → 1 | 1,575 → 5,487 | 786 → 3,439 |
| 100 | 8.8 → 1 | 2,706 → 24,619 | 7,686 → 22,075 |
| 500 | 10.3 → 1 | 3,597 → 38,772 | 38,006 → 108,063 |

The lookups that make `check` constant in H would read about ten times as
many bytes, and the ratio grows with H. Files stay one per node.

**Compaction (31.06): none.** At 500 results the head generation reaches
925 history files (1.5 MB) and its 7.8 KB current record. The other 9,639
history files (8.0 MB) and 3.9 MB of superseded current records are needed
only by earlier generations. Every generation is retained and they cannot
be rebuilt from transactions, so nothing is compacted. The reasons and what
a future operation would need are in
[retention](retention.md#case-metadata-beside-the-budget-3106).

## Related changes

- **Bounded decode cache.** The process-local decoded-projection cache held
  up to 4,096 entries regardless of size and cleared wholesale. Since 31.04 it
  is bounded by bytes, keeps one version per case and evicts per entry
  ([performance](performance.md#measured-work-1802)).
- **Backups.** `create_backup` kept every copied metadata file's bytes in
  memory until its inventory was written, and the `verify` that backup and
  restore both run kept every version of every case. Since 31.05 a backup
  streams each file and keeps only its name, digest and size, reading each
  history file once, and `verify` holds one projection at a time
  ([memory](storage-and-recovery.md#backups-restore-and-rebinding-1704)).
- **History pages.** `history` and the Python API should page through the log
  with exact counts (31.03), instead of decoding the whole case and slicing.

## Implementation plan

| Task | Scope |
| --- | --- |
| 31.01 | Entries, batches, the log, the row map and schema-2 current records: write and read paths, version chains for replaced rows, lookups by ID, transaction references, publication and recovery, lazy replay, and the full-decode oracle; written only at the new format version |
| 31.08 | Located current rows in the record, and `check` and readiness over a partial case without decoding history |
| 31.09 | `status` without decoding history, with its per-gate weight detail bounded |
| 31.07 | `verify`, `diagnose`, `rebuild`, export, import, both backups, restore, the snapshot API and views over schema-2 cases, whole-root readers and the explicit sweep, so that every storage operation handles the new layout before any root uses it |
| 31.02 | Format version and `migrate-cases`: resumable, idempotent, oracle-checked migration of existing roots |
| 31.03 | Paged history and evidence from the log, CLI and Python API |
| 31.04 | A byte-bounded decode cache with per-entry eviction |
| 31.05 | Streamed metadata in backups and restore |
| 31.06 | Metadata accounting in `status` and `maintenance plan`, the measurement of storing a write's nodes in one file, and the compaction decision |

See [performance](performance.md#known-gaps-from-the-2026-10-26-audit),
[publication](publication.md), [recovery](recovery.md) and
[cases](cases.md).
