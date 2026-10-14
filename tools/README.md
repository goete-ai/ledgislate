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

Task evidence is recorded in a Ledgislate state root, not in the repository.
The store is `~/.local/state/ledgislate/self` unless `LEDGISLATE_EVIDENCE_ROOT`
names another absolute path outside the checkout. `tools/evidence_store.py`:

```sh
python3 -B tools/evidence_store.py record 08.02 /path/to/run-directory  # new work
python3 -B tools/evidence_store.py show 08.02       # records for a task
python3 -B tools/evidence_store.py verify --source CHECKOUT/verification  # pre-21.02 tree
python3 -B tools/evidence_store.py check            # store structure and records
python3 -B tools/evidence_store.py backup /path/to/new-copy
```

Run the harness with `--output-dir` in a scratch directory outside the
checkout, record that directory, and put the completion text in the Queuetie
`done` message. Task 21.02 removed `verification/` from the tree and history; `verify`
compares the store with a checkout of the pre-rewrite backup. `import` recorded
the historical `verification/` tree once as
`imported_report` evidence; new runs are `development_evidence`. Records are
published transactions, so they are never reclaimed, and repeating a command
replays its original record. The same store holds self-qualification cases
created with `ledgislate begin --profile task` from `tools/self/GATES.md` and
`tools/self/ledgislate.toml` (copied to the store as `GATES.md` and
`ledgislate.toml`; without an input policy every change is unclassified and
required gates stay unknown).

Back up the store with `backup` (a verified, complete copy) or by copying the
whole directory while no command is running. `verify` reads every payload and
checks its digest; `check` verifies structure and record references.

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
`--initial-scaffold` option checks the archival all-pending seed contract instead.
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
