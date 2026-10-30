# Multi-stage evidence retention

## Independent from validity

Retention controls stored representations and payload availability. Gate validity
controls whether a result's inputs, epoch, policy and evidence requirements still
hold. A brand-new result can be stale after an edit. A losslessly compressed old
result can remain fully inspectable. A derivative-only result may retain historical
accounting but fail future reuse policies requiring the original bytes.

The default planning example is illustrative, not a mandatory product lifetime:
original representation for seven days after closure; lossless packing after seven
days; selected structured reports/explicit derivatives after thirty days; payload
deletion after 180 days. Configuration may define additional ordered stages and
different passing, failing, benchmark or release classes.

## Age, holds and policy

Age is based on recorded UTC lifecycle/use times under an injected clock. Open
cases, current required selections, staged requests, prepared/unresolved actions
and explicit pins hold the necessary evidence. Shared objects are retained until
every live reference permits collection. A new use establishes its own reference
and age/hold policy; changing one old attachment's age cannot override it.

When clocks move backward or imported time provenance is uncertain, do not infer
that destructive eligibility advanced. Display the uncertainty and preserve data
until explicit policy can decide. Threshold comparisons and class precedence must
be deterministic and tested. Retention policy revisions are captured in maintenance
receipts; an ordinary read does not apply them.

## Stage types

**Lossless representation:** compress or pack bytes, verify the original digest on
round-trip, then update representation locators through the publication protocol.
Original evidence identity and provenance remain unchanged. Removing duplicate
original storage after a verified lossless representation does not mean evidence
was summarized.

**Lossy derivative:** produce a new object with source identities, transformation
version/configuration and explicit loss/completeness annotations. Examples include
extracting a structured summary report or retaining selected failure excerpts.
A model-written summary is optional explicit external code, never required or
automatically called. It cannot invent missing coverage facts or be mislabeled as
the original log.

**Payload deletion:** publish deletion/availability records, then reclaim eligible
unreferenced bytes. Keep minimal identity, digest, origin, result/action-use and
policy-stage receipts. An original digest does not recreate its bytes. Historical
lookup states that the original proof is unavailable.

**Structural metadata compaction:** checkpoints or indexes may reduce read cost,
but ordinary evidence retention preserves action accounting, reset barriers,
necessary request receipts and lineage. Full metadata purge is a separate explicit
operation and must describe loss of history/idempotency/recovery ability.

## Crash-safe maintenance

`maintenance plan` captures a complete proposed affected object set and reasons.
`maintenance apply` revalidates current references/holds and policy before destructive
publication. A preview is not a lock or reservation. New pins, captures and action
preparations must either appear in the revalidation or conflict; GC must not delete
their objects using an earlier reachability snapshot.

Stage transformations and compression run outside the writer lock. Publish new
verified representations before removing old ones. Retain progress/intent so
process death before/after representation switches or unlink can be diagnosed and
safely resumed. A failed transformation leaves original qualifying evidence intact.
Task 16.06 implements this; see
[maintenance plan and apply](#maintenance-plan-and-apply-1606).
Read-only commands and Git hooks never compact or delete data. An opt-in explicit
maintenance invocation policy can run due stages; no resident scheduler is needed.

A size budget (`max_bytes`, below) is met through the same stages
([25.01](#aggregate-size-budget-2501)). An opt-in setting runs that maintenance
automatically, as a separate request, after new evidence takes the store over
budget ([25.02](#automatic-budget-maintenance-2502)).

## Policy classes, stages and clocks (16.01)

`ledgislate.domain.retention` implements the policy model. It is pure: callers
supply the policy snapshot, the reference facts and the clock.

```toml
[retention]
clock = "utc"              # the only clock
age_origin = "closed-use"  # latest closure or use of every reference
skew_seconds = 0           # optional tolerance, at most 86400
[[retention.stages]]       # the "default" class
after_days = 7
operation = "lossless-pack"
[retention.classes.failing]
stages = [{after_days = 30, operation = "lossless-pack"},
          {after_days = 365, operation = "delete-payloads"}]
```

- **Snapshots.** `parse_retention` admits `[retention]` strictly, and
  `ledgislate.toml` loading validates it, so an invalid policy is an invalid
  configuration. A `RetentionPolicy` is an explicit snapshot with a `digest`
  that every evaluation reports.
- **Stage kinds are fixed.**
  - `lossless-pack` is `lossless`.
  - `retain-declared-derivatives` is `lossy-derivative`.
  - `delete-payloads` is `payload-deletion`.

  A configuration cannot set a kind, invent an operation, repeat a threshold
  or place a less lossy stage after a more lossy one.
- **Age.** Age is UTC seconds from the latest closure or use across every
  reference to an object, so a successor case's use keeps it young.
  Thresholds compare `age >= after_days × 86400` exactly.
- **Classes.** A passed result's evidence takes its gate's declared
  `retention` class, or `default`. Evidence of a result that did not pass
  takes `failing` (27.06). A capture cited by several results, in one case
  or many, keeps every class they give it as a separate reference (28.03),
  and the least lossy due stage among them applies. No class is assumed to
  protect more than another: a capture cited by a non-deleting `summary`
  gate and a deleting gate is never deleted, and a budget plan cannot
  delete it either, because not every class referencing it configures
  `delete-payloads`.
- **Conservative cases.**
  - An open or reopened case, a pin, or any supplied hold (a current
    selection, a staged request, a prepared or unresolved action) blocks
    lossy and deleting stages. A due lossless stage may still apply.
  - A recorded time later than the injected clock beyond `skew_seconds` makes
    age uncertain, and then no stage becomes eligible.
  - A class the policy does not define keeps originals.
  - When references have different classes, the least lossy due stage wins,
    and the conflict is reported.
- **Validity is separate.** Evaluation reports storage stages only and states
  that validity is unaffected.
- **Proposals only.** `evaluate` reports what is due relative to the object's
  current representation. It never proposes going back, and a revised longer
  policy reports that nothing is restored. Applying a stage is explicit
  maintenance (16.03–16.06). Ordinary reads never apply retention, even under
  a policy that deletes payloads at age zero.

## Live references and holds (16.02)

```sh
ledgislate retention holds [--at UTC-SECONDS|ISO-8601-WITH-OFFSET]
ledgislate retention pin --capture CAPTURE --reason TEXT
ledgislate retention unpin --capture CAPTURE
```

`ledgislate.domain.holds` builds a reachability-based proposal tied to one
generation, read with the cases as a single snapshot, and to one policy
snapshot. `retention holds` reports it read-only.

- **Per object, not per attachment.** Each stored object (a blob, or a
  directory manifest and every member file) lists every capture that
  stores it and every case that references those captures. The cases
  reference captures through all result evidence, execution outputs and
  report captures. An object is collectible only when every reference,
  through every attachment, permits payload deletion and nothing holds it.
  One aged-out attachment is never enough.
- **References.**
  - An open or reopened case holds.
  - A finalized case is aged from its recorded `finalized_at` and its latest
    preparation (`prepared_at`).
  - An abandoned case records no closure time, which is a hold
    (`closure_time_unknown`), not an age. A case closed with `close` (27.06)
    records `closed_at` and is aged from it.
  - A closed case whose failed required gates `close` recorded as
    unresolved is held (`unresolved_failure:CASE`). The hold lasts until
    another case of the same context, closed after it in recorded order,
    has each of those gates passing. Each `close` records a strict
    `close_sequence`; a finalized case, which has none, counts only with a
    strictly later closure time (28.02).
- **Holds.**
  - Unsettled actions (prepared, observed or unresolved) hold their case's
    selected evidence, so deletion cannot break action recovery or an active
    qualification requirement.
  - Unexpired staging leases hold their captures.
  - Explicit pins hold, with their reason.
  - A pinned derivative is held itself. It never holds its original's
    payload, and the original lists its derivatives.
- **Traversal.** Captures, objects and derivation edges are walked to a
  fixed point with an explicit worklist, so sharing, depth and cycles are
  finite. Captures referenced without a record are reported as
  `unknown_captures`. An object no case references is left to staging
  reclamation, not retention.
- **Nothing is deleted.** The proposal says that maintenance must revalidate
  this generation and every hold before any destructive step (16.05/16.06).

## Lossless packing (16.03)

```sh
ledgislate retention pack --object sha256:HEX [--object ...] [--request-id ID]
ledgislate retention recover-packs
```

`ledgislate.storage.representations` moves loose objects into packs without
changing what they are.

- **Identity is unchanged.** A packed object keeps its SHA-256, size,
  capture records and provenance. Only its representation moves:
  - before: a loose file `objects/sha256/HEX`;
  - after: a zlib member of `packs/PACK.pack`, found through
    `objects/packed/HEX.json`.

  Duplicate content is one object and is packed once. Packing an
  already-packed object is skipped.
- **Every read is verified.** All object readers go through `read_object`,
  which returns the exact original bytes or raises. Those readers are:
  - capture verification and directory manifests and members;
  - reclamation's directory expansion;
  - publication's required-object check;
  - snapshot verification;
  - version migration, which writes verified loose bytes.

  A member that does not decompress to the recorded size and digest is
  corrupt. A corrupt or truncated pack is never reported as available
  original evidence: inspection says `corrupt`, while a verified packed
  object is `owned_original` with the detail "lossless packed representation,
  verified". A loose copy, when present, is preferred.
- **Crash-safe order.**
  1. The pack is written and every member is verified, outside the writer
     lock.
  2. Under the lock, each loose original is verified again and the locators
     are published.
  3. The loose copies are removed.

  An intent file records each phase, starting with `writing`, which is durable
  before the pack's first byte (28.01). From then on the pack has an owner:
  orphan cleanup never removes a pack that an intent or a locator names, and
  it reads both under the writer lock immediately before each removal, so a
  pack that published while cleanup waited is kept. Rewriting a pack to drop
  members records the replacement's intent the same way. It marks it
  `located` before any locator moves, so recovery finishes an interrupted
  switch, and drops an unswitched replacement while the old pack still holds
  every member. `recover-packs` finishes a pack whose
  locators all verify. It rolls back any other pack (removing its locators
  and pack file) while the loose originals are still present, so a failure
  before or after locator publication never loses an original. Packing never
  runs implicitly; deciding what to pack is maintenance (16.06).
- **Bounded memory (27.04).** Packing streams: each loose original is read,
  hashed and compressed in 1 MiB chunks straight into the pack, so a pack of
  multi-gigabyte objects needs a fixed buffer, not the objects' size. An
  original whose bytes no longer match its digest aborts the write. The pack
  is written after a `writing` intent and before the intent that records the
  members' offsets (28.01). A pack left without any intent, by an older
  version, has no locators and is swept as an orphan before its name is
  reused. Verification decompresses each member from a
  range of its pack, chunk by chunk, rather than reading the whole pack.
  Rewriting a pack to drop members (16.05) copies the kept members' compressed
  bytes after verifying them. The format is unchanged: streamed compression
  produces the same zlib member as one-shot compression, so earlier packs
  read exactly as before.

## Explicit lossy derivatives (16.04)

```sh
ledgislate retention derive --capture CAPTURE --transformation junit-summary.v1|log-excerpts.v1 \
  [--config JSON] [--document FILE] [--request-id ID]
```

- **Declared, deterministic transformations only.** `junit-summary.v1` reports
  totals and failing test cases, with `max_failures`. `log-excerpts.v1` keeps
  matching lines, with `patterns` and `max_lines`. They run only when
  requested, outside every lock, over the original's verified bytes, read
  through 16.03. No model or other external code is called.
- **The document says what it is.** A derivative is new message evidence (a
  JSON document) holding:
  - its source capture, object and size;
  - the transformation id and config;
  - the extracted facts;
  - a completeness annotation: `lossy`, `known`, `unknown` (facts the source
    does not state, never guessed), `truncated` and `dropped`.

  The derivation record keeps the config, source object and completeness
  beside the relation.
- **No laundering.** A supplied `--document`, for example from other explicit
  tooling, is accepted only if recomputing its transformation from the source
  yields exactly its facts, completeness and source. It cannot claim a
  missing fact, mark an unknown field as known or hide truncation. Free
  `annotation` text is stored and flagged unverified. Failed or partial
  transformations (malformed or truncated XML, non-UTF-8 logs, unknown
  transformations) and sources without verified bytes record nothing.
- **Never the original.** A derivative capture's own bytes are available, but
  `evidence_status` reports it as `derivative`, which is not usable for a
  gate. A gate requirement for retained or verified evidence refuses it. When
  an original's payload is deleted and only derivatives remain, it is
  `derivative_only`: results that need it become unavailable for readiness,
  while their history and the derivative stay. Reclamation keeps recorded
  derivatives, and retention pins on the original still hold it.

## Payload deletion and metadata purge (16.05)

```sh
ledgislate retention delete --capture CAPTURE [--capture ...] --policy LABEL [--request-id ID]
ledgislate retention purge-metadata --capture CAPTURE --confirm-history-loss
```

`ledgislate.storage.deletion` deletes per attachment and reclaims per object.

- **Availability first.** Each capture gets a tombstone naming the policy
  before any byte is removed. From then on it is `deleted_by_policy`, or
  `derivative_only` when derivatives remain, even while bytes still await
  reclamation. It is never usable, never `corrupt` and never passed anew.
- **Then reclamation.** An object (a blob, a manifest or a member) is removed
  only when every capture that stores it is tombstoned. Otherwise it is
  reported under `kept_shared`. Loose files are unlinked. A packed member is
  removed by rewriting its pack without it and switching the remaining
  locators, so no copy survives in any pack. Orphan packs are swept.
- **Minimal receipts, no bodies.** The capture record (identity, kind,
  digest, size), the tombstone and the derivation records remain, along with
  a `retention.delete` publication receipt listing captures, policy and
  reclaimed objects. No message or log text is copied anywhere. After
  deletion, no file or pack member in the state root contains it.
- **History stays.** Transactions, projections, results, evidence rows,
  reset epochs, request identities (exact replays still return `replayed`)
  and action uses are untouched. Repeating a deletion request finishes any
  interrupted reclamation and replays the receipt. A capture whose bytes were
  already missing becomes `deleted_by_policy`, not corrupt.
- **Metadata purge is separate and explicit.** `purge-metadata` requires
  `--confirm-history-loss`. It works only on a capture already deleted under
  a policy that no case and no derivative names, and its receipt lists what
  is lost. Ordinary retention never purges metadata.

## Maintenance plan and apply (16.06)

```sh
ledgislate maintenance plan [--at TIME] > plan.json
ledgislate maintenance apply --plan plan.json [--request-id ID]
```

`maintenance plan` is read-only. It evaluates the configured policy at one
instant against one generation, using the 16.02 proposal, and lists three kinds
of step:

- `delete`: captures whose every stored object is collectible;
- `pack`: loose objects due a lossless stage;
- `derive`: objects due a lossy derivative.

Derive steps are listed only and never applied. Make derivatives explicitly
with `retention derive`. A plan is named by the digest of its content
(`plan_id`). An edited plan is refused.

`maintenance apply` treats the plan as a request, not a reservation:

- **Coordination.** Apply takes the `objects/` directory and the legacy
  `collect.lock` guard exclusively. Captures, which store bytes and record
  their use, and staging holds take the guard shared. So an object cannot be deleted between a
  capture finding it already present (deduplication) and recording that use.
  A capture that is already running delays apply, which then sees it. A
  capture that starts during apply waits, and then stores its bytes anew.
  The guard checks both names after locking and before publishing durable
  state, and maintenance checks again immediately before destructive unlinks
  of loose payloads, packed representations and cleanup metadata (32.06).
  A removed or replaced name gives a typed `conflict`, retaining the intent
  for an exact apply retry. An in-flight guard never recreates its own file;
  new acquisitions create it lazily only after locking `objects/`.
- **Revalidation.** Apply refuses outright if the policy changed since the
  plan was made. Otherwise it recomputes the proposal from the current
  generation, attachments, leases and pins at the plan's instant. The
  deletion check is repeated under the writer lock immediately before any
  tombstone is written, so a reference, preparation or pin published after
  the plan either appears in that check or is serialized after the
  deletion. A pin of a capture whose payload was already deleted fails with a
  visible conflict. Only steps that both the plan and the fresh proposal
  allow are applied. Every other step is reported under `dropped` with its
  reason, for example `held: pin:audit` or an unreferenced new attachment.
- **Resume.** Before its first destructive step, including pack recovery,
  apply records an intent in `maintenance/PLAN.json`. Interrupted packs are
  recovered before applying the plan's steps (16.03).
  The tombstone-first deletion (16.05) and packing are idempotent. The
  `maintenance.apply` receipt is published, and only then is the intent
  removed. After a disk failure or a killed process, repeating the exact
  apply finishes the work and publishes the receipt; repeating it again
  replays. Unrelated retained objects are never touched.
- **Reachability.** Snapshot verification treats a missing object whose
  every storing capture is tombstoned as a recorded deletion, not a missing
  object. Any other unreachable object is still reported.

Hooks, `status`, `holds` and `plan` never run maintenance.

## Aggregate size budget (25.01)

`[retention] max_bytes = N` sets an aggregate budget for stored evidence: the
bytes on disk of every object a capture stores, counting a loose object's file
and a packed object's pack member. Because it is part of the retention policy
snapshot (and of its digest only when set), changing the budget is a captured
policy revision. A plan made under another budget is refused at apply.

`maintenance plan` first counts the age-driven steps. If the store is still
over budget, it adds steps, oldest evidence first, limited to the operations
that every class referencing an object configures:

1. lossless packing of loose objects. The saving is exact: the plan computes
   the zlib member a pack would store, writing nothing, but only for objects
   it considers while over budget (see below). Held evidence may be packed,
   because it stays exactly recoverable;
2. explicit derivatives, listed for `retention derive` for the captures about
   to be deleted whose class declares `retain-declared-derivatives` (never
   made implicitly);
3. payload deletion of whole captures. A shared object is freed only with its
   last capture.

Evidence that is held is never deleted or degraded. Holds are open cases,
which include current and adopted selections, unsettled (prepared or
unresolved) actions, unexpired staging leases and explicit pins. So is
evidence of unknown age, clock-uncertain evidence and evidence with an
attachment no case references. The plan's `budget` reports:

- `max_bytes`, `stored_bytes`, `before` (`below`, `at` or `over`) and
  `after_age_stages_bytes`;
- `after_plan_bytes` and `status` (`met` or `shortfall`, with
  `shortfall_bytes`);
- when short, `remaining`: each object still counted, with its bytes and what
  keeps it (`held: ...`, an unconfigured operation, or a shared capture).

Budget steps are applied exactly like age-driven ones. `maintenance apply`
recomputes both under the collection guard, judges packing before any
deletion, and revalidates every deletion under the writer lock. It writes the
same tombstones (`retention-policy:DIGEST`) and receipt, which also carries
the plan's `budget` report. A pin, reference or lease taken after planning
drops the step with its reason.

### Accounting without reading payloads (27.02)

Whether the store is over budget is decided from metadata alone. A loose
object counts its file's size and a packed object its member's length in the
pack locator. Which objects a capture stores comes from its capture record,
plus, for a directory, its manifest: a small object read and checked against
its digest. No file payload is read or verified, and nothing is compressed.
Each object is counted once however many captures store it. The sizes are
read afresh on each check rather than kept in an index, so nothing derived
can be stale.

A pack's saving is estimated only while the planned total is over budget, and
only for objects being considered for packing. Compression can expand
incompressible data, so age-due packing that has not been estimated counts at
zlib's worst case for its size: n + n/4096 + n/16384 + n/2²⁵ + 13 bytes
(`pack_bound`, 28.04). Every `after_*` figure is therefore a true upper bound
of what applying the plan stores, and `met` means that bound is within the
budget. So an ordinary write, and the automatic pass that follows it, never
reads or recompresses the existing collection while the store and that bound
are within budget. When age-due packing could push an at-budget store over, the
plan estimates those packs rather than claim a bound it cannot show. Payload integrity is checked by `verify`, not by
planning. A directory whose manifest is damaged counts only its record's own
object until it is repaired, because its manifest is what names its files.

### Incremental planning (27.03)

Over budget, the plan considers candidates one at a time and stops as soon
as the planned steps cover the shortfall. Packing that is already due by age
is applied anyway, so its savings are estimated first, oldest first, and only
while still needed. Then budget packing proceeds oldest first, then
whole-capture deletion, as above. Each step adjusts a running total rather
than recounting the store, and each object's saving is estimated at most
once. The steps are exactly those a plan knowing every saving in advance
would choose, with the same eligibility, order and holds. The reported
figures may be higher than what applying the plan stores, because age-due
packing that was not needed is counted at its bound, but never lower (28.04).
A budget pack is chosen only when its estimate is smaller than the object
stores now, so an object that would grow is never packed to meet a budget.
Apply recomputes the plan under the collection guard and revalidates
deletions under the writer lock, refuses a plan made under another budget,
and an interrupted apply resumes from its intent and publishes one receipt.
That receipt also reports `stored_bytes_after`, what the store holds once the
plan is applied, read from metadata.

## Automatic budget maintenance (25.02)

`[retention] automatic = true` (it needs `max_bytes`) culls old evidence as
new evidence arrives, with no resident scheduler. It is off unless configured
and, like the budget, part of the retention policy snapshot.

- **When.** After a ledger command has published a request (or `stage` has
  captured evidence), and only after that command has written its output and
  fixed its exit status. Reads, previews (`--dry-run`, `maintenance plan`),
  hooks and the maintenance, retention, recovery and interchange commands
  never trigger it.
- **What.** One pass first resumes any interrupted maintenance apply, then
  plans. Only when the store is `over` budget does it apply the plan as an
  ordinary `maintenance apply` with the request ID `auto:PLAN_ID`. It gets
  the same collection guard, the same revalidation under the writer lock
  (taken only around tombstones, never across capture or packing work), and
  the same tombstones and receipt. Held evidence is never culled, and an
  unreachable budget is recorded as a shortfall.
- **Never fails the trigger.** Any error is recorded, the interrupted apply
  is left resumable (its intent stays under `maintenance/`), and the
  triggering command keeps its result and exit status. A process that dies
  mid-run leaves its run record `running` and its intent. The next automatic
  run, or `maintenance apply --plan` with that plan, finishes it.
- **Visible.** Each run is recorded under `maintenance-runs/` with its
  trigger, start time, state (`running`, `completed` or `failed`), plan,
  request, budget report, and what it deleted, reclaimed, packed, kept shared,
  dropped or listed for derivation. `maintenance runs` lists every run and
  interrupted apply. `status` reports `automatic_maintenance` (configured,
  run count, last run, interrupted applies) whenever it is configured or has
  run. In human mode a run that culled something, or failed, adds one stderr
  line after the command's output; `--json` leaves stderr empty and relies on
  `status` and `maintenance runs`.

## Reporting an over-budget store (29.03)

The budget is a retention target, never a write refusal, so an over-budget
store has to be reported to stay noticed. After a command that published a
request (or `stage`), under the same conditions that trigger automatic
maintenance, Ledgislate compares the stored total with `max_bytes` from
metadata alone, exactly as the plan counts `stored_bytes`, reading and
compressing no payloads. Since 30.01 the check reads only capture records and
object sizes: the plan's rows are exactly the objects of the capture records,
so it loads no case and builds no retention proposal. Reporting never changes a command's result, outcome
or exit status, and a check that cannot run reports nothing.

- **`--json`.** When the write left the store over budget, the envelope gains a
  `budget` member: `max_bytes`, `stored_bytes`, `status` (`over`),
  `over_bytes`, `automatic` and `inspect` (`ledgislate maintenance plan`).
  Within budget the envelope is unchanged. The member reflects the store
  after the write and before any automatic run, which follows the output;
  with `automatic: true` the run's outcome is in `status` and `maintenance
  runs`. Successful stderr stays empty.
- **Human mode.** Without automatic maintenance, one stderr line after the
  output: `ledgislate: warning: stored evidence is N bytes, D over the
  M-byte retention budget; see 'ledgislate maintenance plan'`. With it, the
  run's outcome: its existing culled-and-packed line, followed by any
  shortfall left, and a warning when it could reclaim nothing, each naming
  what holds the rest, grouped by reason (`held: pin:baseline (2 object(s),
  35 bytes)`). A failed run adds its failure warning and the plain
  over-budget line.
- **`status`.** Whenever `max_bytes` is set, `status` reports `budget`:
  `max_bytes`, `stored_bytes`, `status` (`below`, `at` or `over`),
  `over_bytes`, `automatic`, and with automatic maintenance `last_automatic`
  (the latest run's state, start time, budget status, shortfall and what
  holds it).

Disk exhaustion is unrelated: a write that cannot store its bytes fails with a
storage error and captures nothing.

## Case metadata beside the budget (31.06)

Retention reclaims evidence payloads only, and `max_bytes` counts only them
([budget scope](run-evidence.md#budget-scope)). The metadata that records
cases and generations is never reclaimed, so its growth is reported beside
the budget. `status` always reports `metadata`, and so does
`maintenance plan`; there it is outside the `plan_id` and is ignored by
`apply`, so a plan saved without it still applies. The report gives `files`
and `bytes` in total and by kind:

- `transactions` (`transactions/`) and `manifests` (`generations/`), one each
  per publication;
- `current_projections`: the projections the head generation names, which
  are schema-1 projections or schema-2 current records;
- `superseded_projections`: every other projection file, kept for the
  earlier generation that names it;
- `history`: schema-2 history files (batches, log, row-map, position and
  shared nodes);
- `policies`: retained policy revisions.

The figures come from directory listings and file sizes alone. Only
`root.json` and the head manifest are opened, and temporary files are not
counted. `storage.metadata.usage` computes them; `tests/test_metadata_accounting.py`
checks them against an independent count at format 1, at format 2, after
`migrate-cases` and after a restore.

**Measured growth.** `tools/measure_metadata.py` records results one at a
time into a fresh root and reports these figures, next to an independent
count, after 10, 100 and 500 results:

| Results | Format 1 | Format 2 |
| --- | --- | --- |
| 10 | 33 files, 208 KB | 138 files, 168 KB |
| 100 | 303 files, 10.3 MB | 2,030 files, 2.3 MB |
| 500 | 1,503 files, 235 MB | 12,067 files, 14.0 MB |

At format 2 a write adds about 28 KB at 500 results:

- its batch;
- about 20 log, row-map and position nodes; with the batch, about 19 KB;
- a 7.8 KB current record, which the next write supersedes;
- a transaction and a manifest, together about 1 KB.

The full measurements, including storing a write's nodes in one file, are in
the [case storage design](case-storage-design.md#accounting-of-retained-metadata).

**No compaction (31.06).** Of the 14.0 MB at 500 results, the head
generation reaches 1.5 MB of history (925 files) and one 7.8 KB current
record. The rest is needed only to read and verify earlier generations:

- 8.0 MB of history (9,639 files): superseded right edges of the log, row-map
  paths and position trees;
- 3.9 MB of superseded current records.

Every generation is retained: `verify`, backups, `history` over earlier
generations and `rebuild --restore-earlier` read them. Superseded current
records and nodes cannot be rebuilt from transactions. Compacting them would
therefore remove what a retained generation needs, so no compaction is done.
Growth is linear, about 28 KB per write, instead of quadratic at format 1,
where `migrate-cases` is the remedy. Reclaiming earlier generations would
need a separate, explicit operation that stops retaining them, like
`purge-metadata` ([16.05](#payload-deletion-and-metadata-purge-1605)),
naming what is lost. It would reach about 85% of this root's metadata. No
such operation exists. The reported figures show when one would be worth
designing.

## Required acceptance cases

Advance an injected clock through at least two different compaction stages and
payload deletion. Include a shared blob with a younger reference, an unresolved
commit action, a new concurrent pin, a withdrawn result, derivative-only reuse
refusal, transformed messages containing secret canaries, partial pack failures and
crashes before/after deletion. Verify that deleted payload text is absent from
all ordinary persistent copies, not merely its original pathname.

See [evidence](evidence.md), [operations](operations.md) and
[storage/recovery](storage-and-recovery.md).
