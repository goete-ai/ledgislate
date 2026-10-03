# Completed work

<a id="todo-00-01"></a>
## 00.01 — Establish the package, supported interfaces and import-safe entry points

### Completion recorded 2026-10-03T21:27:15+00:00

Canonical task: [00.01](TASKS.md#todo-00-01). Recorded at HEAD `bb4d728e737d743ff4d2fdfad7ab72b33c5343db`.

<!-- task-completion: 00.01 cycle=9816ff1f80794fa2928c73ee723ebd35 b7dbb1fc4611c7bc095526852c6f28e1f4d2f450f69d307538e7ea73528f77e0 -->
Implemented task 00.01: installable Python 3.11+ standard-library package under
src/ledgislate, with separate domain, application services, storage, filesystem/Git
adapter, execution, public API and CLI namespaces. Static package metadata,
module/console entry points and API introspection share version 0.1.0. Only help,
version and capabilities are advertised; unimplemented ledger/Git commands fail
with exit 2 and typed unsupported_capability errors. The API exposes frozen
RuntimeInfo values and typed LedgislateError/InvalidRequest/UnsupportedCapability
exceptions. No Queuetie code or runtime dependency is packaged.

Focused evidence: verification/00.01/attempt-002/result.json and adjacent logs,
source-tests.json and installed-tests.json. Command:
$TMPDIR/ledgislate-00.01-build-env/bin/python -B tools/run_bootstrap_checks.py
--output-dir verification/00.01/attempt-002

Actual environment: CPython 3.14.5, macos-host-a; build 1.6.1,
setuptools 84.0.0, pip 26.1.1. All 12 source and all 12 installed test methods
passed, with matching discovery/execution and zero failures, errors or skips.
Installed probes used both python -m ledgislate and the console script outside
the checkout, after hiding both build source directories. Installation used
--no-index --no-deps --no-compile into a fresh virtual environment.

Built the wheel from the actual extracted sdist and verified every package byte
against the recorded source inputs. Metadata requires Python >=3.11 with no
Requires-Dist entries. Version/capabilities agree across source, library,
distribution metadata and installed module/console entry points. Exact source,
test, metadata, runner and documentation hashes are in the report; original,
snapshot and extracted inputs remained unchanged.

sdist ledgislate-0.1.0.tar.gz SHA-256:
f837b253339a83f830acaef568c8110d3fad6f910c870911bcda30840ee41838
wheel ledgislate-0.1.0-py3-none-any.whl SHA-256:
3db0d372718b3714717aa7af5f41d65ebd1d6b06624bef227411aeeed76a1d05

Guarded fresh-process tests cover imports, help, version and capabilities without
workspace discovery, project/configuration reads, application writes, user-code
loading, network or subprocess execution. Eleven independent positive controls
prove the sentinels detect forbidden actions. Python's necessary package/stdlib
imports are allowed; -B disables interpreter-owned bytecode caches. A real focused
regression exposed argparse's implicit locale lookup; replacing it with the small
exact bootstrap parser resolved it. Failed attempts and their input identities
are retained under verification/00.01/development-*.

Updated README, CLI/API/architecture/decisions/testing/implementation docs. The
structural validator now uses maintained TASKS definitions and actual completion
counts; --initial-scaffold retains the archival seed checks. Command
python3 -B -m unittest discover -s tests -p test_bundle.py -v passed 15 tests.
python3 tools/validate_bundle.py and git diff --check passed. The scaffold test
runner keeps runtime bootstrap tests in their separate evidence category.

Limits: this is bootstrap acceptance only. No ledger services, real Git actions,
storage/publication implementation, sequence acceptance gates, supported-platform
release claims or license decision are included. Python 3.11 and other release
matrix environments were not executed here; those remain task 20.01 obligations.
Temporary build artifacts were used for verification and removed, not published.
<!-- /task-completion: 00.01 cycle=9816ff1f80794fa2928c73ee723ebd35 b7dbb1fc4611c7bc095526852c6f28e1f4d2f450f69d307538e7ea73528f77e0 -->

