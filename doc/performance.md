# Performance without weaker correctness

## Work model

Normal status should read a coherent current projection and the exact inputs needed
for live applicability, not reconstruct every historical message. Large history
and evidence inventories use explicit pages with full counts. Readiness always
uses the complete gate population, irrespective of output pagination.

Input projections cache only immutable captured inventories, selector contracts and
context values. Reuse common named input sets across gates. Index changed paths
and reverse consumes edges; propagate affected validity rather than scanning every
possible history combination. For any optimization retain a simple independent
full-enumeration oracle in tests.

Per-case projections hold current state and references, not duplicated history.
Transaction records append structural decisions; evidence is content-addressed and
streamed. Avoid rewriting all prior results on each completion/reset and avoid
hydrating all payloads for a one-gate lookup. A small root manifest is acceptable
initially if measured; compatible sharded indexes may follow without semantic
changes.

## Concurrency

Locks, their order and the explicit wait policy are described under
[locks, ordering and wait policy](storage-and-recovery.md#locks-ordering-and-wait-policy-1803).

Capture files, run scripts, launch editors and invoke Git outside short publication
locks. Validate proposed changes before lock acquisition and revalidate relevant
identities under lock. Granular expected-gate revisions can permit independent
result submissions, but exact all-population or policy revisions still conflict
where necessary. Simplicity and correctness take precedence over optimistic
admission that cannot be explained.

## No semantic caps

There is no arbitrary limit on the number of checks, paths, graph depth, reset
targets or evidence directory entries that silently discards work. Use iterative
graph walks, streaming and spill paths. Explicit resource budgets may refuse work,
but must report incomplete/unknown/nonready results and never claim full evidence.
No “first N matches only” optimization is permitted in applicability.

## Measured work (18.02)

`tools/measure_storage.py --shape CASESxHISTORY` builds real state roots and
runs single ordinary commands with a cold projection cache, as a fresh CLI
process would. It reports, per command:

- file opens by state-root directory;
- bytes read and writes;
- directory entries listed;
- peak traced memory and time;
- the environment.

The work counts below are comparable across runs; times are observations from
one machine (macOS 26.6.2 arm64, Python 3.14.5, Git 2.54.0, 8 CPUs).

| Shape | Command | Before: transactions, manifests, captures, objects opened, time | After |
| --- | --- | --- | --- |
| 1 case, 200 results | `check` | 202, 202, 603, 402; 1026 ms | 0, 1, 6, 4; 176 ms |
| 1 case, 200 results | `status` | 202, 202, 603, 402; 984 ms | 0, 1, 6, 4; 231 ms |
| 1 case, 200 results | `evidence` (one 50-row page) | 202, 202, 603, 402; 969 ms | 0, 1, 156, 104; 298 ms |
| 1 case, 200 results | `cases` | 202, 202, 0, 0; 368 ms | 0, 1, 0, 0; 92 ms |
| 1 case, 200 results | `done` | 404, 405, 7, 5; 1247 ms | 2, 5, 7, 5; 480 ms |
| 120 cases, 5 results | `done` (projection reads) | 242; 1699 ms | 122; 698 ms |

Changes:

- **The current generation reads only its head.** `snapshot(history=False)`
  and case loading used to walk and verify the whole transaction chain, then
  keep only its head. They now read just the root pointer, its manifest, the
  head transaction (for `snapshot`) and the named projections. History,
  manifests and policies are verified by `verify` (17.01), not by every read.
  A request replay walks back only as far as its own transaction.
- **Readiness reads only clearing evidence.** `check`, `status`, `history` and
  the commit hooks inspect only the evidence of results a gate selects, and of
  the results those consume (`readiness.clearing_captures`). Evidence of
  superseded results is history. Tests hold the outcome equal to inspecting
  every capture, including after the deletion of superseded or clearing
  evidence. An oracle sweep over the state roots of about 50 suites also found
  identical assessments for all 296 cases.
- **The evidence view inspects the page it shows.** With `--availability`, it
  inspects every matching row, because the filtered count must stay exact.
- **Each projection is decoded once per process.** A decode cache keyed by
  projection digest is revalidated on every use against the file's device,
  inode, size, modification time and mode. A file changed or replaced since it
  was decoded is read and verified again, never served from memory. Since
  31.04 the cache is bounded by bytes (`storage.cases.DecodeCache`, 32 MiB of
  the canonical JSON its cases stand for, and 8 MiB of schema-2 records): it
  keeps one version per case and evicts the least recently used entries one at
  a time. Reading 100 versions of four cases in one process traced about 1 MiB
  retained, where the earlier cache, which kept every version, traced 53 MiB;
  `tests/test_decode_cache.py` holds those bounds.
- **Unchanged cases are neither re-encoded nor rewritten.** A publication
  writes only the projections that changed.

Each command still read every case's projection, about 8.7 KB per case in
these shapes: resolving `--repository` needed the selections recorded inside
them, and `cases` listed them all. Since 30.08 a one-case command decodes only
that case through a per-generation case index ([cases](cases.md)), and `cases`
lists from the index. Since 30.09 a request's prior publication is found
through the request index ([recovery](recovery.md#request-index-3009)), without
listing the transaction directory.

**Many gates and dependencies.** A catalogue of 302 gates was tested, with a
150-gate `requires` chain and a 150-wide diamond between a root and a sink.
Results:

- `check` reports every gate: 302 rows in 0.22 s on the machine above.
- Recording 302 passes with message evidence in one `apply` took 10.4 s,
  dominated by 302 durable evidence captures.
- Readiness equals a simple model in which a failed gate and every gate that
  transitively requires it are not ready. Failing the chain's tail affects 1
  gate, its head affects 150, and the diamond root then affects all 302.

No count limits changed: directory capture, gate populations and graph walks
remain uncapped. The explicit budgets are 64 MiB of standard input, 1 GiB
per capture, 8 MiB per structured report and 100,000 archive members. Each
refuses typed work before publication, and a retry within the budget succeeds.

## Known gaps from the 2026-10-26 audit

An external performance audit of commit 61b5522 measured synthetic
workloads on Linux (Python 3.12, Git 2.51; in-process medians unless noted).
Its findings, spot-checked against the source, show where the implementation
falls short of the work model above. Each gap has an owning task; until it
lands, these describe current behaviour.

| Gap | Measured | Task |
| --- | --- | --- |
| Fixed by 30.01: a retention proposal listed each object's derivatives by scanning every attachment, and since 29.03 every write and `status` with `max_bytes` built one. Derivatives are now indexed once, and the budget check builds no proposal | 593 ms at 5,000 objects; 15 ms after | 30.01 |
| Fixed by 30.02: gate projection recomputed the whole inventory digest per gate, and the indexed projection helpers had no production caller. The service now uses one digest and one set index per candidate | 100 gates × 5,000 paths: 1.0 s, versus 19 ms with one digest; mixed modes on macOS 7.0 s before, 0.9 s after | 30.02 |
| Fixed by 30.03: materialization looked up each path's entry linearly; it now indexes entries by path once | 12,000 files: 2.2 s (Linux); on macOS 11.6 s before, 5.3 s after, the rest being file creation | 30.03 |
| Fixed by 30.04: the Python batch builder re-parsed the whole request per operation; it now admits each operation once | 900 operations: 3.5 s, versus 7 ms parsed once; on macOS 406,350 row admissions and 8.4 s before, 1,800 and 0.1 s after | 30.04 |
| Fixed by 30.05: inspection verified a capture's object twice (a directory's manifest three times) and read every derivation record per capture; objects are now verified once per inspection and derivations indexed once | 20 captures of identical bytes: 40 object reads before, 1 after; 30 captures, 10 derivations: 410 record reads before, 20 after | 30.05 |
| Fixed by 30.06: readiness evaluated twice and scanned all edges per gate; it now evaluates once with indexed edges, decisions and report policies | 3,200 chain gates: 742 ms (Linux); on macOS 1,065 ms before, 162 ms after | 30.06 |
| Fixed by 30.07: a pre-commit hook capture built a private Git object database twice; an ordinary staged commit is now computed from the frozen index, observed twice within one capture | 300 tiny files: 0.28 s, versus 0.03 s staged; 4.3 s and 270 MiB with a 64 MiB binary. On macOS 96 Git processes and 1.3–5.1 s before, 15 processes and about 0.15 s after at 0–64 MiB | 30.07 |
| Fixed by 30.08: a one-case operation decoded every case in the root; it now decodes only the cases it uses | 120 cases: 130 ms, versus 7 ms for one. Projection opens for `status`, `check`, `evidence` and an API snapshot: 1, for `done` and an API batch: 3, for the `cases` listing: 0, among 1, 120 and 1,000 cases | 30.08 |
| Fixed by 30.09: each write listed every transaction name under the writer lock, and an old retry walked every later transaction. A derived request index and a bounded writer staging directory replace both | 500 transactions: 2,029 entries listed per write. On macOS a write listed 2,508 entries and an oldest retry read 1,503 history files (656 ms) before; 10 entries and 2 files (1 ms) after, at 10–500 transactions | 30.09 |
| Fixed by 30.10: workspace observation and materialization held whole files and candidates in memory; both now stream in 1 MiB chunks | 64 MiB file: 256 MiB peak. On macOS observation 16 / 64 / 128 MiB (32 / 128 / 256 with a store) and materialization 24 / 72 / 136 MiB before; about 2 MiB after, at every size | 30.10 |
| Fixed by 30.11: each Git blob read spawned three processes and normalized identities were not reused; a request now reads through one Git session and reuses identities in memory | 300 files: 900 processes, 1.6 s. On macOS 900 processes and 16.1 s before, 1 process and 83 ms after | 30.11 |
| Fixed by 31.05: `create_backup` held every copied metadata file, and the `verify` that backup and restore run held every version of every case and every generation's manifest. Now each file is streamed into the copy and only its name, digest and size are kept, each history file is read once, and `verify` keeps one projection at a time ([memory](storage-and-recovery.md#backups-restore-and-rebinding-1704)) | Traced peak, backup / restore, at 10 / 100 / 500 results. Format 1 (228 KB / 10 MB / 236 MB copied): 2.4 / 51 / 1,139 MiB and 1.8 / 41 / 916 MiB before; 1.6 / 2.5 / 11.3 MiB and 1.3 / 2.6 / 12.3 MiB after. Format 2 (0.2 / 2.7 / 16 MB copied): 2.2 / 13 / 202 MiB and 1.8 / 12 / 198 MiB before; 2.0 / 7.4 / 39 MiB and 1.6 / 8.4 / 45 MiB after, most of it one whole-case decode and the `verify` history cache (16 MiB of canonical JSON at most). `tests/test_backup_streaming.py` | 31.05 |
| A changed case is re-encoded whole, with all its history, and every version is retained. Designed in 30.12 ([case storage](case-storage-design.md)): immutable history batches, a row map and a compact current record; implementation is the `case-storage` sequence (31.01–31.09) | 500 tiny results: 926 KB current projection, 223 MiB retained, for 4.9 KB of messages; modeled at 4.3 KB and 8.8 MB | 30.12 (design), 31.01–31.09 |

The last gap contradicts "per-case projections hold current state and
references, not duplicated history" above. That metadata is not evidence:
retention never reclaims it and the `max_bytes` budget does not count it
([budget scope](run-evidence.md#budget-scope)). Since 31.06 `status` and
`maintenance plan` report it by kind, and `tools/measure_metadata.py`
measures its growth
([case metadata](retention.md#case-metadata-beside-the-budget-3106)). Every
fix keeps the guarantees the audit itself names: full-snapshot coherence, exact provenance,
byte-level integrity checks, race detection, publication order and recovery,
each with an independent oracle and a negative control on the previous code.

**Observed 2026-10-27 on a consumer's root** (1,003 generations, 779
projection files, 21 GB, the largest 90 MB): presence-only `verify` reads,
hashes, canonically re-parses and decodes every projection any generation
names and retains each parsed value, so it ran for over 70 minutes with
memory still growing before it was stopped, and `diagnose` ran for 26
minutes before it was interrupted; neither reports progress. Since 31.05,
`verify` keeps one parsed projection at a time, plus each version's marks
and each generation's root pointer (see the backup row above). Since 32.04,
memory follows the largest projection, `diagnose` runs one check, and
progress and a recent-only scope are offered
([integrity checks at scale](#integrity-checks-at-scale-3204)).

## Integrity checks at scale (32.04)

Presence-only `verify` and `diagnose` now hold one decoded projection plus a
small summary per case, whatever the number of generations. That summary is
the case's revision, gate epochs and selection revisions, and policy refresh
receipts.

Historical metadata uses `storage.inspection_index`: at most 512 rows or
256 KiB of encoded metadata remain in Python indexes before they spill to a
private temporary SQLite database with a 512 KiB page cache. That covers
generation pointers, record and projection identities, captures and their
annotations, directory names and schema-2 history accounting. The current
case's reconstructed value and its 16 MiB history-file cache are released or
reused before the next case. Required report output is additional memory.
Temporary disk use follows metadata count; no projection payload is copied
there. Inspection never writes to or locks the state root. Temporary-space
failure is a storage error, with no reduced-scope success.

- **No canonical re-encode.** Bytes that match their recorded digest are
  parsed without one.
- **Head cases one at a time.** The head generation's cases are decoded one
  at a time for their bindings.
- **One check in `diagnose`.** It runs one integrity check, not two. Its
  rebuild plan streams transactions and keeps just the latest digest per
  case. Actions and uncached capture-reference facts decode one current case
  at a time. It does not build a book retaining all decoded cases.
- **Unchanged reports.** `tests/test_integrity_scale.py` compares every
  report with the previous implementation's (commit `0202471`) on a clean
  root and on each kind of injected damage. It also holds memory flat as
  versions and as large cases are added. On `0202471`, the many-cases test
  fails, with 2.1 MB of growth against a 0.3 MB limit, and so does the
  single-check test (two checks). The original version-count fixture also
  failed on `7db6f7d`, before 31.05: 7.6 MB of growth for 30 more versions.
  The current witness uses equal-size versions and warms interpreter
  freelists while clearing application caches before tracing. On Python
  3.11, `0202471` exceeds its unchanged bound for both commands at 10 versus
  40 versions; the streaming implementation passes. Missing format-2
  position nodes are tested separately: the predecessor raised a storage
  exception, whereas both inspections now return unreadable projection
  findings.

Measured on macOS 26.6.2 arm64/APFS with Python 3.14.5 under shared host
load. Every check uses the public CLI in a fresh process. The fixed-size
fixtures have distinct versions: a structured inventory makes the 1 MB shape,
and a schema-valid retained provenance fact fills the 50 MB shape. These
isolate retained-version memory; the real consumer root below separately
covers dense inventories. Sizes use decimal MB/GB, memory uses MiB.

| Projection shape | Generations checked | Projection bytes | `verify` | `diagnose` |
| --- | --- | --- | --- | --- |
| 1 MB inventory | 10 | 0.008 GB | 1.75 s, 50 MiB | 2.24 s, 50 MiB |
| 1 MB inventory | 100 | 0.098 GB | 17.71 s, 50 MiB | 17.99 s, 49 MiB |
| 1 MB inventory | 1,000 | 0.997 GB | 182.29 s, 45 MiB | 260.34 s, 46 MiB |
| 50 MB inventory/provenance | 10 | 0.400 GB | 3.54 s, 243 MiB | 5.27 s, 252 MiB |
| 50 MB inventory/provenance | 100 | 4.900 GB | 35.43 s, 244 MiB | 37.73 s, 242 MiB |
| 50 MB inventory/provenance | 1,000 | 49.900 GB | 454.01 s, 241 MiB | 456.05 s, 241 MiB |

`tools/measure_integrity.py --projection-mb 1` (or `50`) generates the
fixtures. `--existing-root PATH --checkpoint 10 --checkpoint 100 --checkpoint
1000 --base NEW-DIR` makes independent reader views of an existing fixture:
immutable files are hardlinked, mutable root-level files are copied, and
each view selects the complete chain ending at its checkpoint. Later
unreachable generations are counted separately. No original root is
modified. All six final rows had identical runtime source identities and
no source drift.

Storage work is linear in the checked history. For these two-case fixtures,
`verify` opens G + 2 projections (G distinct versions plus the two current
cases), 5G transactions and 7G - 1 manifests. `diagnose` opens G + 6
projections, 7G transactions and 10G manifests: one historical projection
scan, plus bounded current-case and planning work. At 1,000 generations the
50 MB shape reads 49.957 GB for `verify` and 50.060 GB for `diagnose`.
Counters cover storage FileOps, excluding private temporary-index I/O.

The retention negative control uses the pre-31.05 implementation (`7db6f7d`)
on the same bounded 1 MB fixture. Its `verify` RSS rises from 80 MiB at
10 generations to 512 MiB at 100; `diagnose` rises from 82 to 515 MiB.
The final implementation stays near 49–52 MiB on that fixture. The previously
recorded direct-predecessor (`0202471`) many-case control also retained full
decoded cases, growing by 2.1 MB against a 0.3 MB limit. The final many-case
tests cover both verification and diagnosis, including missing capture indexes.

Memory depends on decoded projection size, bounded caches, per-case summaries
and returned report output, rather than historical projection count. A dense
inventory needs considerably more memory and CPU per stored byte than a
single large provenance value. Hashing, parsing and full domain admission
remain necessary: a version that fails to decode is still a problem.
`--recent N` limits costly projections to the last N + 1 generations;
transaction/reference checks still cover the full chain. If an older version
becomes current again it may be reread for its summary; the work formulas
above describe distinct-version fixtures. `--progress` reports
phases and cumulative projection bytes on stderr.

The real consumer-root run uses a guarded APFS clone at sequence 1,307:
573 projection files, 13.525 GB, the largest 89.9 MB. `verify --progress`
completed in 2822.5 seconds (47.0 minutes),
with 751 MiB peak RSS; `diagnose --progress` took
2879.7 seconds (48.0 minutes), with
792 MiB peak RSS. CPU user+system time was
23.9 and
25.9 minutes respectively.
The readers overlapped under shared host load; these are observed wall times,
not idle-host latency guarantees. A full dense-history check remains expensive.

The original intact 1,003-generation/21 GB state is no longer available:
its historical files were deleted. The clone reports partial history and
checks generations 586–1,307 (722 generations), with 613 named projections.
Both commands complete with the same 1,339 integrity problems: one missing
manifest, 41 missing projections and 1,297 missing objects. Neither claims
the damaged root is healthy or its missing history was checked. This is the
timed real-root evidence; the complete 1,000-generation scale rows above
are separate intact histories. Progress produced 795 and
795 JSON lines, respectively. A progress byte counter also
includes bytes read from corrupt projections, while reporting the same
corruption on stdout.

## Measurement

Measure operation counts, bytes read/written, peak retained memory, lock hold time
and end-to-end process costs separately. Use exact identical workloads and recorded
environments; do not claim a helper speedup is a whole-CLI speedup. Ordinary tests
use deterministic work-count and semantic assertions, not brittle wall-clock
thresholds. Include deep chains, wide diamonds, broad globs, many cases, mostly
unchanged candidates, large bulk resets and shared evidence collection.

The independent reference model in this scaffold is intentionally simple. Passing
its fixtures demonstrates the specified decision examples, not production scaling
or Git capture performance. See [testing](testing.md) and
[implementation strategy](implementation-strategy.md).
