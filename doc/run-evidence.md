# Run evidence and historical imports (27.05 design)

This design covers recording development evidence and historical imports in a
store with a retention budget. It builds on cases rather than on a parallel
record system. It records which needs today's mechanisms already meet and
which need product changes. Task 27.06 implements the changes and moves
`tools/evidence_store.py` onto the workflow.

## Why the current helper cannot be copied

`tools/evidence_store.py` publishes each record as its own transaction whose
object references are not attached to any case. Retention reasons about
objects that cases reference ([live references](retention.md#live-references-and-holds-1602)),
and staging reclamation keeps every object a published transaction references.
Those records are therefore never aged and never reclaimed, as
[tools/README](../tools/README.md) says. A store with a budget would fill up
and report a permanent shortfall.

## The workflow

One development run, or one historical import, is one case:

| Step | Command | Status |
| --- | --- | --- |
| Configure an evidence-only profile and retention classes | `GATES.md`, `ledgislate.toml` | works |
| Open the run | `begin --profile run --context none:<task>/<run> --path BUILD --include ...` | works |
| Record the summary and bulky captures with the run's outcome | `record --gate run/summary --outcome passed --message ... --file ... --request-id <run>:summary` | works; retry gap D |
| Record an executed command | `run` / `attempt start` + `import-report` | works |
| Import history | `record ... --import-run CI-RUN [--import-candidate ID] --actor importer` | works; identity gap E |
| Keep a baseline | `retention pin --capture CAP --reason baseline` | works |
| Close the run | none | gap B |
| Age summaries and captures separately | none | gap A |
| See availability | `status`, `evidence --capture CAP` | works |

### Evidence-only profile

The gates of a `run` profile are slots, not acceptance obligations: a required
`run/summary` and optional slots such as `run/captures`. The profile's action is
never prepared, so readiness is only descriptive and nothing consumes it. Each
result records the outcome the run itself observed (`passed`, `failed`,
`interrupted` or `not_run`). That is a record of the run, not an acceptance
claim, and its provenance says who asserted it:

- `manual_assertion` for a summary written by a person or an agent;
- `execution` when Ledgislate ran the command (`run`);
- `imported_report` for history.

```text
## Profile run — Retain one development run's evidence

<!-- profile: {"id":"run","action":"evidence.retain","gates":["run/summary","run/captures"]} -->
- [ ] **run/summary — Completion summary**
<!-- gate: {"id":"run/summary","required":true,"inputs":{"mode":"candidate"},"evidence":{"accept":["message","file"]}} -->
- [ ] **run/captures — Bulky captures**
<!-- gate: {"id":"run/captures","required":false,"inputs":{"mode":"candidate"},"evidence":{"accept":["file","directory"]}} -->
```

### Identity

- **Task and run.** The context name (`none:<task>/<run>`) and the request IDs
  (`<run>:summary`) carry them. The case ID is stable, and `cases --context`
  finds the run.
- **Source and build.** A file-set candidate over the build's identity files
  (a version file, a lock file, a build manifest) binds the run to exact
  bytes. A Git checkout uses `--repository` instead.
- **Commands and outcomes.** These are the summary text and the result
  outcomes. An executed command keeps its argv, environment and exit status in
  the execution record.
- **Original provenance.** `--import-run` and `--import-candidate` record the
  original run and candidate of imported evidence. They are visible in
  `history` as `provenance imported_report`.

### Budget scope

The `[retention] max_bytes` budget counts the bytes of objects that captures
store and cases reference: a loose object's file, or a packed object's member.
It does not count:

- retained candidate source blobs (source copies);
- capture records, transactions, projections and other metadata;
- backups and exports, which live outside the state root;
- temporary files.

The budget is a retention target, not a filesystem ceiling.

## Gaps for 27.06

- **A. Separate retention for summaries and bulky captures.** A capture's
  class is chosen by its result's outcome only: `default` for passed and
  `failing` otherwise ([`domain.holds`](retention.md#live-references-and-holds-1602)).
  Proposal: a gate declares a retention class in its catalogue entry (for
  example `"retention": "bulky"`), applied to the evidence recorded for it. A
  failing outcome still adds `failing`, and the least lossy class wins. The
  class is excluded from the gate contract, so changing it never stales a
  result.
- **B. Closing a run.** No command closes a case without an action. The domain
  can record abandonment, but an abandoned case records no closure time, so
  retention holds it forever (`closure_time_unknown`). The only closure that
  ages is action finalization. Proposal: a `close --reason TEXT` command that
  closes an open case with a recorded `closed_at`, from which retention ages
  its evidence like a finalized case. Closing with a failed required result
  records the hold `unresolved_failure` until a successor run of the same
  context closes with that gate passing, or until the failure is explicitly
  accepted. Baselines stay pinned.
- **C. Unresolved failures.** These are covered by B's hold and the existing
  `failing` class, whose schedule can be longer.
- **D. Retries capture again.** `record`, `done` and `stage` capture their
  evidence before looking up the request ID. A retried request then stores a
  second capture record of the same bytes and reports it, while the replayed
  result keeps the original capture. Until staging reclamation removes the
  stray record, it is an unreferenced attachment that blocks degrading the
  shared object. Proposal: look the request up first, and replay the original
  response without capturing.
- **E. Historical identity.** An import case still needs a candidate. Today it
  is a file-set over files describing the historical build, with the original
  identity in `--import-candidate`. Proposal: document this, and let the
  candidate be a single identity file that the import writes. Nothing invents
  a fresh build.

Stable references and availability need no change. A capture keeps its ID
after packing, which reads as `owned_original` with a verified packed detail.
After policy deletion it reads `deleted_by_policy`, or `derivative_only` when
only a derivative remains, and its tombstone and receipts remain. Retried
imports are idempotent at the result once D is fixed.

## Worked example (2026-10-24)

The commands of the workflow were run against a fresh state root with the
`run` profile above, a 1 MB budget and `default` and `failing` classes:

- `begin` in `none:run-123` with a file-set candidate over `build/VERSION`
  worked.
- A summary (message and file, outcome `passed`) and a trace (outcome
  `passed`) were recorded and selected.
- Retrying the trace request returned the original result. It also stored and
  reported a new capture, an unreferenced attachment of the same object (gap
  D).
- An import case `none:import-ci-777` recorded a `failed` report with
  `--import-run ci-777`. `history` shows `provenance imported_report`, and its
  capture is classed `failing`.
- `retention holds` reported every object held by `open_case`, and
  `maintenance plan` was below budget.
- `close` and `abandon` are not commands (gap B), so neither case could be
  closed, and none of their evidence can ever age.
