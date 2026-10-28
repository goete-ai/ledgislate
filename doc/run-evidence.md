# Run evidence and historical imports (27.05, 27.06)

Development evidence and historical imports are recorded in ordinary cases, so
a store with a retention budget can age and reclaim them. Task 27.05 designed
the workflow and named its gaps; task 27.06 closed them and moved
`tools/evidence_store.py` onto it.

## Why case-less records were never reclaimed

Before 27.06, `tools/evidence_store.py` published each record as its own
transaction, with object references no case held. Retention reasons about
objects that cases reference ([live references](retention.md#live-references-and-holds-1602)),
and staging reclamation keeps every object a published transaction references.
Those records therefore never aged. `tools/evidence_store.py adopt` now
reclassifies them, without rewriting or recapturing anything (see below).

## The workflow

One development run, or one historical import, is one case:

| Step | Command |
| --- | --- |
| Configure an evidence-only profile and retention classes | `GATES.md`, `ledgislate.toml` |
| Open the run | `begin --profile run --context none:<task>-<run> --path DIR --include identity.json` |
| Record the summary and bulky captures with the run's outcome | `record --gate run/summary --outcome passed --message ... --request-id <run>:summary` |
| Record an executed command | `run`, or `attempt start` and `import-report` |
| Import history | `record ... --import-run CI-RUN [--import-candidate ID] --actor importer` |
| Keep a baseline | `retention pin --capture CAP --reason baseline` |
| Close the run | `close --qualification ID --reason TEXT [--accept-failure GATE]` |
| See availability | `status`, `evidence`, `retention holds` |

Every write takes a `--request-id`. Repeating a step after an interruption
replays it and reuses the captures of the earlier attempt (see below).

### Evidence-only profile

The gates of a `run` profile are slots, not acceptance obligations. Its action
is never prepared, so readiness is only descriptive and nothing consumes it.
Each result records the outcome the run itself observed (`passed`, `failed`,
`interrupted` or `not_run`). Its provenance says who asserted it:

- `manual_assertion` for a summary written by a person or an agent;
- `execution` when Ledgislate ran the command;
- `imported_report` for history.

```text
## Profile run — Retain one development run's evidence

<!-- profile: {"id":"run","action":"evidence.retain","gates":["run/summary","run/captures"]} -->
- [ ] **run/summary — Summarize the run**
<!-- gate: {"id":"run/summary","required":true,"inputs":{"mode":"candidate"},"evidence":{"accept":["message","file"]},"retention":"summary"} -->
- [ ] **run/captures — Keep the run's bulky output**
<!-- gate: {"id":"run/captures","required":false,"inputs":{"mode":"candidate"},"evidence":{"accept":["file","directory"]},"retention":"bulky"} -->
```

### Retention classes for summaries and captures

A gate may declare a `retention` class, as above. Evidence of a passed result
takes its gate's class, so compact summaries and bulky captures age on their
own schedules. Evidence of a result that did not pass takes `failing`, which is
usually the longest schedule. The class is storage policy, not certification:
changing it is a presentation-only policy revision that stales nothing.

```toml
[retention]
clock = "utc"
age_origin = "closed-use"
max_bytes = 21474836480
[retention.classes.summary]
stages = [{after_days = 30, operation = "lossless-pack"}]
[retention.classes.bulky]
stages = [{after_days = 7, operation = "lossless-pack"},
          {after_days = 60, operation = "delete-payloads"}]
[retention.classes.failing]
stages = [{after_days = 30, operation = "lossless-pack"},
          {after_days = 365, operation = "delete-payloads"}]
```

A class the policy does not define keeps its originals.

### Closing a run

`close --reason TEXT` (or `Qualification.close(reason=, request_id=)` in the
Python API) ends an open case without an action. It records `closed_at`, from
which retention ages the case's evidence, like a finalized case. The case
becomes `abandoned`, a closure that consumes no qualification.

A required gate whose selected result failed or was interrupted is reported
as `unresolved`. It holds the case's evidence (`unresolved_failure:CASE`) until
another case of the same context, closed after it, has that gate passing.
"After" is recorded order, not time (28.02). Each `close` records a
`close_sequence`, one more than every earlier close, assigned under the writer
lock. A pass closed earlier, even within the same second, never releases a
later failure, and a pass closed later releases it even within the same
second. A finalized case, or a close recorded before 28.02, has no sequence.
For those, only a strictly later closure time counts, and a closure in the
same second keeps the hold.
`--accept-failure GATE` records the failure as accepted instead, and naming a
gate that did not fail is refused. Pinned baselines stay held either way.

### Identity

- **Task and run.** The context name (`none:<task>-<run>`) and the request IDs
  carry them; `cases --context` lists a task's runs.
- **Source and build.** A file-set candidate binds the run to exact bytes,
  either the build's identity files or a single `identity.json` written for the
  run. For an import, that file describes the historical build, and
  `--import-candidate` records its original identity. Nothing invents a fresh
  build or execution.
- **Commands and outcomes.** These are the summary text and the result
  outcomes. An executed command keeps its argv, environment and exit status in
  the execution record.
- **Original provenance.** `--import-run` and `--import-candidate` record the
  original run and candidate of imported evidence. `history` shows them as
  `provenance imported_report`.

### Retries and interruptions

`record`, `done`, `attempt finish` and `stage --request-id` derive each
capture's ID from the request ID. A retry captures its input again only to
compare it: the same bytes reuse the earlier capture record, so a request that
died after capturing but before publishing leaves no second record, and
different bytes under the same request ID conflict. The replayed result and
its evidence are the original ones. A request killed while still streaming its
input can be retried at once: each attempt streams into its own temporary, so
the leftover never blocks the retry (29.01).

### Availability

A capture keeps its ID after packing, and inspection then reports
`owned_original` with a verified packed detail. After policy deletion it
reports `deleted_by_policy`, or `derivative_only` when only a derivative
remains, and its tombstone and receipts remain.

### Budget scope

The `[retention] max_bytes` budget counts the bytes of objects that captures
store and cases reference: a loose object's file, or a packed object's member.
It does not count:

- retained candidate source blobs (source copies);
- capture records, transactions, projections and other metadata, which
  `status` and `maintenance plan` report separately since 31.06
  ([case metadata](retention.md#case-metadata-beside-the-budget-3106));
- backups and exports, which live outside the state root;
- temporary files.

The budget is a retention target, not a filesystem ceiling. A write that
leaves the store over budget says so, and `status` shows the budget
([29.03](retention.md#reporting-an-over-budget-store-2903)). When held
evidence prevents meeting it, `maintenance plan` reports the shortfall and
what holds the rest.

## The self-hosting helper

`tools/evidence_store.py` uses this workflow with the `run` profile of
`tools/self/GATES.md`. The classes are in `tools/self/ledgislate.toml`; copy
that file into the store to enable them.

- `record TASK PATH [--outcome ...]` opens a run case in `none:task-TASK` over
  a one-file identity candidate. It records the path under `run/captures` and
  a summary under `run/summary`, then closes the case. Its request IDs are
  derived from everything the run asserts (task, source, content, outcome and
  note), so repeating it replays, and the same content with another outcome or
  note is a new run, never a replay of the earlier one (29.02). A run recorded
  before 29.02, whose identity omitted the outcome and note, replays only when
  its recorded summary asserts the same; otherwise it is left alone.
  `--run ID` identifies the run by the caller's own ID instead: the same ID
  with the same assertion replays, and with any other is refused. Explicit run
  identities are the better model for other adopters; content-derived ones
  are this helper's convenience. A run interrupted before closing and retried
  with another assertion stays open until its own assertion is retried.
- `import` records historical evidence as closed import cases in
  `none:import-TASK`, with `imported_report` provenance and outcome `not_run`
  (the original outcome is unknown).
- `adopt` holds every record published before 27.06 in a closed case in
  `none:legacy-TASK` that references the same capture, through the batch
  protocol. The old record recorded no outcome, so adoption records `not_run`,
  never a pass. An adoption interrupted at any point resumes when `adopt` runs
  again (28.05). The batch publishes the capture and summary together, so a
  case that already holds the capture goes straight to closing, and its
  request is never rebuilt with a different body. Completed adoptions replay.
- `show`, `verify`, `check` and `backup` read both cases and old records.

## Worked example (27.05, 2026-10-24)

The 27.05 design was checked against a fresh state root. `begin` in a non-Git
context with a file-set candidate, recording, an import with `--import-run`,
`retention holds` and `maintenance plan` all worked. A retried record stored
a second capture, and no command could close a run. Both are fixed by 27.06,
and `test_run_evidence.py` covers them.
