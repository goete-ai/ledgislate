# Development tooling

Use the separate Queuetie checkout at `../queuetie` to manage Ledgislate's
root tracker. Run its launcher from the Ledgislate root so `--root .` selects this
project:

```sh
../queuetie/queuetie --root . plan --ready
../queuetie/queuetie --root . status 00.01 --context
../queuetie/queuetie --root . check --strict-evidence --generated
```

The launcher preserves the caller's working directory and manages a virtual
environment in the Queuetie checkout. `QUEUETIE_PYTHON` selects its bootstrap
interpreter; `QUEUETIE_VENV` optionally selects its environment directory. Consult
that checkout's README for its current development requirements. Do not copy its
source or environment into Ledgislate or add it to Ledgislate's runtime dependencies.
Ledgislate's runtime contract remains Python 3.11+ with the standard library.

The former embedded launcher, dependency archive and Queuetie reference snapshots
have been removed from repository history. Historical scaffold reports still
describe the original inputs and commands; see [where evidence lives](../doc/evidence-history.md).

## Self-hosted evidence

Use Ledgislate when verification output is worth keeping or a task explicitly
requires retained evidence. Store existing output; do not add test runs, reports,
snapshots or duplicate captures just for evidence bookkeeping. A concise note of
the command and outcome is sufficient for routine work unless its task requires
more. Store-wide checks are maintenance operations, not a per-task prerequisite;
an unavailable store need not block work that does not require retained evidence.

Retained task evidence belongs in a Ledgislate state root outside the repository.
The default is `~/.local/state/ledgislate/self`; `LEDGISLATE_EVIDENCE_ROOT` can name
another absolute path outside the checkout.

`tools/evidence_store.py` uses Ledgislate's production evidence capture and
transaction publisher: the reports are owned objects in a Ledgislate store. The harness runs
the checks; the helper captures their output with the task ID. Queuetie owns task
status and completion summaries, which can cite those stored objects. Recording a
report or checking store integrity does not by itself mark a qualification ready.
Run the helper from the repository root:

```sh
python3 -B tools/evidence_store.py record 08.02 /path/to/run-directory  # new work
python3 -B tools/evidence_store.py show 08.02       # runs and records for a task
python3 -B tools/evidence_store.py adopt            # hold pre-27.06 records in cases
python3 -B tools/evidence_store.py verify --source CHECKOUT/verification  # pre-21.02 tree
python3 -B tools/evidence_store.py check            # store structure, records and runs
python3 -B tools/evidence_store.py backup /path/to/new-copy
```

When using a harness that produces retained output, use `--output-dir` in a fresh
scratch directory outside the checkout and record that directory if useful or
required. Preserve its actual outcomes, including failures (`record --outcome
failed`), and put the completion summary in the Queuetie `done` message. Since
27.06 every record is a closed case of the `run` profile in
`tools/self/GATES.md`, so retention can age and reclaim it; copy
`tools/self/ledgislate.toml` into the store to enable its `summary`, `bulky` and
`failing` classes and its budget. A run is identified by everything it asserts
(task, source, content, outcome and note), so repeating a command replays its
original run, and recording the same content with another outcome or note is a
new run (29.02). `record --run ID` identifies a run by the caller's own ID
instead; repeating it with a different assertion is refused. Other adopters
should prefer such explicit run identities to content-derived ones.
Records published before 27.06 were case-less and never reclaimed; run `adopt`
once to hold them in closed cases, which references the same captures and
rewrites nothing. See [run evidence](../doc/run-evidence.md). Task 21.02 removed
`verification/` from the tree and history; `verify` compares the store with a
checkout of the pre-rewrite backup. The same store holds self-qualification cases
created with `ledgislate begin --profile task` from `tools/self/GATES.md` and
`tools/self/ledgislate.toml` (copied to the store as `GATES.md` and
`ledgislate.toml`; without an input policy every change is unclassified and
required gates stay unknown).

Back up the store with `backup`. It writes a verified, complete copy with a
`BACKUP.json` inventory: transactions, every projection, capture records,
annotations and payloads (see
[backups](../doc/operations.md#backups-and-disaster-recovery-1704)). Restore it
with `ledgislate restore --backup DIR --state-root NEW`. Copying the directory
while no command runs gives a usable state root, but it is not a verified
backup, and `restore` refuses it. `verify` reads every payload and
checks its digest; `check` verifies structure and record references.

## Codette automation

The root `codette.toml` defaults to Codex with `gpt-6.1-sol` and `xhigh` reasoning;
`--backend claude` selects Claude with its own model default. Set `--work-dir` to
this checkout. Native Queuetie tasks and gates own sequencing, integration review
and release acceptance; Codette's additional series loop is disabled.

Implementation turns select eligible tasks, record progress and run the checks
the task needs. Use Ledgislate for evidence worth retaining as described above;
storage is not mandatory for every turn or task. Only the completion hook runs
Queuetie `done`, after checking actual acceptance and existing results. Only the
commit hooks create task commits, preserving unrelated changes and excluding raw
evidence, Codette state/logs and build output. Retrying
a hook must preserve an existing completion cycle or commit. Status and commit
turns reuse applicable verification rather than rerunning tests for bookkeeping.

`no_task` means no required planned work remains. Deferred or externally blocked
work stays pending; an explained `blocked` result deliberately stops Codette
through its error path. Keep `stop_on_task_error` enabled. Do not use Codette's
`--tracker-backup` or legacy `--dry-run` Markdown audit with this native tracker.

The `[queuetie]` setting loads task-specific model overrides; it does not replace
the prompt-driven task lifecycle. Its executable path is used literally, so
update the absolute path if the external checkout moves. Overrides must match
the selected backend. The current Codette implementation still has an initial
`no_task` Markdown fallback and does not mechanically verify the completion
command's success before advancing to its commit hook. The prompts require
native validation at both hooks; these runtime limitations require Codette
changes to eliminate fully.

## Development checks and frozen seed

`plan-seed.json` and `seed_plan.py` reproduce FIRST initialization through native
CLI calls. The seeder refuses any destination containing tracker files. It creates
tasks through the external Queuetie launcher in topological order, then native
named sequences, and runs sync plus strict generated validation. This seed is
archival creation input; root TASKS.md becomes
the maintained authority after initialization.

```sh
python3 tools/seed_plan.py /tmp/new-ledgislate-plan \
  --transcript /tmp/new-ledgislate-plan-seed.jsonl
```

A reproduced tracker may be byte-equivalent for definition/state files where native
rendering is deterministic; recorded transcript timing/path fields naturally vary.
No production tasks are completed by seeding. Use ordinary Queuetie add/edit/done
commands for future changes, not the generator.

`validate_bundle.py` checks maintained root catalogue/graph, crosswalk, documents,
reference fixtures and JSON examples, reporting actual task completions. Its
delivery contract and sequence checks apply to planned work. Retained unplanned
and rejected items are counted separately; their dispositions, dependency references
and any sequence membership still receive structural checks. Native Queuetie
remains responsible for readiness and planning decisions.

Use `--initial-scaffold` to check the archival all-pending seed contract instead.
It does not replace native Queuetie validation or qualify a Ledgislate runtime.

`run_bootstrap_checks.py` verifies task 00.01's package from source and an isolated
installed wheel built from an extracted sdist. See [testing](../doc/testing.md#package-bootstrap-checks)
for setup, retained evidence and the limits of this focused check.

`run_domain_checks.py --output-dir <new-report-directory>` records task 00.02's
pure production-domain checks, all 40 independent fixture expectations, retained
seeded replay, affected source bootstrap checks and twelve failing mutation
controls. It snapshots inputs and mutates only temporary copies. See
[domain checks](../doc/testing.md#domain-contract-checks) for scope and limitations;
it does not implement a general test-reporting service or qualify Git/storage.

`run_checks.py` and the reusable `checks` package implement task 00.03's development
verification harness. They freeze complete selected inputs and the worker, run
unittest cases in isolated workspaces, retain incremental case events and actual
process outcomes, and protect source tracker bytes. The package also supplies
real Git fixtures, deterministic clocks/IDs, named IPC checkpoints and controlled
faults. See [the harness contract](../doc/verification-harness.md) for CLI/Python
usage, retained negative controls and POSIX limits. It has no runtime/Queuetie
dependency and does not certify ledger publication or Git qualification.

`check_architecture.py` checks the actual runtime import graph, maintained local
links, requirement/verification ownership and the delivered public API reports.
The `architecture` package is standard-library development tooling outside the
runtime. Checks return structured facts and fail explicitly; they never modify
native tracker files. See [architecture checks](../doc/architecture-checks.md)
for policy, focused acceptance and retained negative controls.

`run_foundations_checks.py` and `foundations` orchestrate G00.1's integrated
source/installed acceptance. The source row inventories eighteen foundation test
modules; the installed row inventories six modules and admits only the freshly
installed runtime. A real sdist-to-wheel build, offline installation, package
identity checks and twelve detected domain mutations accompany the independent
case journals. Build tools belong to a separate development interpreter, never
the runtime. See [the foundations gate](../doc/foundations-gate.md) for the exact
command, required environment, retained failures and scope.

`run_scaffold_tests.py --output-dir <new-report-directory>` runs only the named
scaffold/specification/development-tool test modules, excluding runtime bootstrap
tests, and records its discovery IDs, individual outcomes and unchanged
input hashes. It does not implement the planned runtime execution/reporting service.
The retained original report describes its Linux run; it does not qualify an
unexecuted production or platform environment.

`run_execution_gate_checks.py --output-dir <new-absolute-directory>` qualifies
G10.1 with frozen source regressions, source/installed public process/report
workflows, exact runtime/distribution identities and independent complete-case
accounting. The reused `run_execution_workflow_checks.py` inventories and journals
both public rows. See [the execution gate](../doc/execution-gate.md). These tools
neither transition tracker state nor claim unrelated release/platform acceptance.

`run_platform_row.py --output-dir <new-absolute-directory> --build-python <python>`
executes one 20.01 runtime/platform row with the interpreter that runs it. It
retains the host, interpreter, Git, shell, filesystem and user identities, the
installed workflows and full test discovery. Only executed rows count; see
[the platform matrix](../doc/platform-matrix.md).

`build_release.py --output-dir <new-absolute-directory> --build-python <python>`
builds the 20.02 source ZIP, sdist and wheel from frozen tracked inputs. It
checks members against those inputs, inspects declarations, installs the wheel
offline, smoke-tests it and runs the complete suites. See
[the release build](../doc/release-build.md).

`verify_archive.py --archive <zip> --tested-inputs <inputs.json> --output-dir
<new-absolute-directory> --build-python <python>` verifies the delivered 20.03
source ZIP against a tested build. It records the external checksum, checks
member safety, reports source-versus-tracker differences and runs the final
checks on a fresh extraction. See
[archive verification](../doc/archive-verification.md).

`audit_closure.py [--previous-inputs A --current-inputs B] [--output FILE]`
is the read-only 20.04 closure audit. It covers Queuetie's strict check,
every sequence and gate, and each completion record's verification, and it
can compare two deliverable manifests. See
[the operational handoff](../doc/handoff.md#release-records).
