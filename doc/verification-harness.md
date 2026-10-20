# Reusable verification harness

Task 00.03 implements development tools in `tools/checks`. They observe actual
tests, filesystems, Git fixtures and processes without requiring the ledger being
tested to certify itself. They use the standard library, remain outside the
runtime wheel and import neither Ledgislate nor external Queuetie.

## Run a required row

From the repository root, use a new evidence directory:

```sh
python3 -B tools/run_checks.py --root . \
  --output-dir verification/00.03/attempt-new \
  --input src --input tests --input tools/checks --input tools/run_checks.py \
  --input spec --input doc --input README.md --input MANIFEST.in --input pyproject.toml \
  --module test_check_isolation --module test_check_process \
  --module test_check_reporting --module test_check_runner \
  --require-command git --timeout 120
```

`--input` names a relative file or complete directory tree. Select every project
input used by the tests; this tool cannot infer transitive data dependencies.
It separately retains its own implementation. Directory populations, empty
directories, file bytes, modes and relative symbolic-link targets are recorded.
Bytecode caches are explicitly excluded and never copied. Missing inputs,
special files and escaping links are refused. Needed link targets must also be
selected. Output cannot be placed inside a selected input tree.

`--module` selects unittest modules or individual cases. `--expected-ids` binds an
independently maintained JSON array of required case IDs; the exact array becomes
part of the request. This detects cases missing from discovery itself.
`--require-command` records missing prerequisites as unavailable. Neither skips
nor expected failures satisfy a required complete-suite row.

The Python boundary is `tools.checks.runner.run_suite(source_root, input_paths,
modules, output_dir, expected_ids=None, timeout=120, prerequisites=())`; optional
arguments are keyword-only. It returns the retained structured report. The CLI
exits zero only for a passed row, 130 for interruption and nonzero for other
failures. Existing evidence directories are refused without replacement.

## Inputs and accounting

Before execution, manifests and verbatim content-addressed objects are retained
under `inputs/` and `harness-inputs/`. The worker runs reconstructed copies in a
temporary directory outside the source root. Its interpreter uses `-I -S -B`,
explicit captured test/runtime paths and isolated home/temp/Git configuration.
Discovery checks the source origins of test classes and their executing test and
fixture callables instead of accepting ambient installed tests. This is not a
transitive import-dependency auditor; callers still own their complete input scope.

`events.jsonl` is exclusively created and flushed after every header, discovery,
start, subtest, terminal outcome, fixture error and finished event. A killed worker
leaves its actual discovery and started cases. Command arguments, directories,
interpreter/OS/Git versions, exit codes, signals, timeouts and binary stdout/stderr
are retained. Missing, truncated, duplicated, out-of-order or malformed event rows
cannot qualify a run. Fixture and subtest failures cannot hide behind passing
methods.

Every discovered case must have exactly one start and one passing terminal
outcome. The expected inventory must match when supplied. A valid finished record,
successful process exit and unchanged captured inputs are separate obligations.
The attempt begins nonpassing and becomes passed only after all checks finish.
A controller killed before closure leaves an incomplete nonpassing report.

The controller compares before/after manifests of the original selected inputs,
the materialized checkout and the frozen harness. It separately protects the
source-root tracker files by byte identity without interpreting their contents.
These comparisons establish tested bytes and boundary identities, not continuous
filesystem surveillance. Capture also refuses changes detected during reads and
copying. Tests execute the retained snapshot, not a mutable original checkout.

Tests can retain nested evidence in `LEDGISLATE_CHECK_ARTIFACTS`. The harness's own
regressions keep actual failed, skipped, killed, timed-out, missing-prerequisite
and drift rows there. Their parent assertion can pass by detecting the expected
failure; the child row remains explicitly nonpassing.

## Fixtures and synchronization

`TemporaryWorkspace(source_root)` creates separate workspace, state, home and temp
directories outside that root. `init_git` and `run_git` operate real repositories
with explicit identity/timestamps and isolated config/hooks. Their command history
retains actual outcomes and raw output. Fixture writes reject Git metadata paths
and unsafe links. These helpers do not implement Ledgislate Git qualification.

`FakeClock.now()` changes only through `advance(seconds)`. `SequenceIDs(prefix)`
returns explicit sequential IDs. Inject these callables into code under test;
expected-output models need not depend on wall-clock time or random identities.

`ProcessBarrier` creates a child/controller channel. The child calls
`CheckpointClient.from_environment().checkpoint(name)`; the controller calls
`wait_until(name)` to witness arrival and `release(name)` to permit progress.
Incorrect names, peer closure and timeout fail explicitly. `FaultPlan` raises
`InjectedFault` at configured points such as `before:root-switch` or
`after:root-switch`. These are injection hooks for future publication tests, not
evidence that publication is already implemented.

`ManagedProcess` starts each command once, retains output and termination facts,
and reaps its direct child. Use its context manager or `run_process` for a bounded
run. Termination checks use named IPC witnesses when ordering matters; timeouts
only bound liveness. No arbitrary sleep proves an operation happened. Cooperative
nested process groups register ownership so the external controller can clean up
helpers if a worker is killed. Group signals go through `signal_group`: macOS
reports a group of only unreaped zombies as `EPERM` rather than missing, so it
retries there briefly, and a lasting `EPERM` is raised.

## Limits and task ownership

Process groups, inherited descriptors and signal checks require POSIX. Other
environments are explicit unavailable rows. Reports identify only the actual
executed interpreter/platform; release rows are kept in the
[platform matrix](platform-matrix.md).
Cleanup covers cooperative registered groups, not hostile code escaping ownership.
Only direct children are reaped by the harness; the operating system handles
reparented descendants. This is not a hostile-code sandbox, runtime execution
service or durable ledger recovery protocol.

Existing task-specific bootstrap/domain runners and historical reports retain
their own scope. This harness supports subsequent focused checks; its acceptance
does not close G00.1 or later gates. Installed distributions, actual Git actions,
durable publication/recovery and final artifacts retain their integrated checks.
