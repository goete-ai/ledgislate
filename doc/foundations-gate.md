# Executable foundations sequence gate

G00.1 checks the integration of tasks 00.01–00.04. Their individual completion
evidence establishes focused behavior; this gate additionally exercises the
delivered public boundary, shared verification harness and architecture checks
from source and an actual installed distribution. A source-only report or a
passing independent reference model does not satisfy this gate.

## Invocation and prerequisites

Run from the Ledgislate checkout, with a separate development interpreter that
already contains `build` and `setuptools>=77`:

```sh
python3 -B tools/run_foundations_checks.py \
  --output-dir verification/G00.1/attempt-001 \
  --build-python /tmp/ledgislate-00.01-build-env/bin/python
```

`--root` defaults to the current directory. `--timeout` defaults to 600 seconds.
Use a new `--output-dir` for every attempt so a failed or interrupted attempt
cannot be overwritten. The displayed build interpreter is the existing local
development environment; another prepared interpreter can be supplied explicitly.
It is neither bundled in Ledgislate nor a runtime dependency.

Actual build-tool, interpreter, operating-system and Git identities belong in the
attempt evidence. Git and POSIX process groups/signals are required by these
foundation witnesses. A missing build interpreter, build package, executable or
process facility is unavailable verification, not a passing skip. This command
does not install development prerequisites or invoke Queuetie to change task state.

## Independent inventories and frozen inputs

`tools/foundations/inventory.py` reads authored test definitions without importing
or executing them. The source row inventories eighteen explicit modules:

- Bootstrap and the four domain modules for transitions, fixture expectations,
  seeded replay and action qualification.
- Four shared-harness modules for isolation, processes, reporting and the runner.
- Five architecture modules for imports, links, requirement owners, reports and
  the public checker command.
- Four gate modules for build inputs/artifacts, integrated behavior, independent
  inventory and gate orchestration.

The installed row inventories six modules: bootstrap, the four domain modules and
the integrated gate scenarios. The independent inventory also requires the forty
generated fixture tests to retain their original I01–I40 identities. Unsupported
discovery definitions, empty inventories and duplicate identities are rejected.
The controller saves the expected IDs before worker discovery; the shared journal
must independently account for those exact discovered, started and completed cases.

Runtime, tests, fixtures, development tools and relevant metadata/document inputs
are retained before testing. The harness records actual commands, working
directories, output bytes and process outcomes. Comparisons protect the original
and materialized inputs, executed runtime payload and source-root tracker bytes.
Native progress/completion changes happen outside those execution comparisons.
No ledger under test is used to certify its own evidence.
The runtime selection is the entire `src/ledgislate` package. Generated sibling
`src/*.egg-info` build metadata is excluded; the real build creates fresh metadata
from captured `pyproject.toml`, `MANIFEST.in` and package inputs. Interpreter
caches are not materialized, and each worker rejects caches in its admitted
runtime before import.

Zero-test, missing-case, skipped, interrupted, unavailable or drifted required
rows remain nonpassing. Twelve isolated source mutations additionally exercise
the foundational invariant controls from task 00.02. Each must run its intended
baseline-passing witness and produce an assertion failure; syntax/import errors,
missing cases and skips do not count as detection. Their failed variants and
diagnostics remain evidence of rejection, not successful product behavior.

## Build and installed boundary

The build starts from frozen inputs, creates a real source distribution and builds
the wheel from a fresh extraction of that archive. Checks bind the runtime bytes,
distribution identity, entry point and dependency metadata to the captured
package. The wheel is installed offline without dependency resolution into a
fresh virtual environment; archives and their identities remain in the attempt.
Setuptools may regenerate the sdist's own `src/ledgislate.egg-info/SOURCES.txt`
while building the wheel. The helper retains metadata bytes before and after,
permits only that generated inventory to change, and requires it still to cover
the authored runtime and development inputs. An authored file at that path is
not eligible for the allowance; other captured files and metadata stay protected.

Installed test inputs omit `src` entirely. The installed worker explicitly admits
the fresh installation, records loaded `ledgislate` module origins and verifies
package bytes before and after execution. Source build trees cannot silently
replace installed imports. Bootstrap subprocesses run outside the checkout and
exercise both `python -m ledgislate` and the installed console script.

Integrated checks compare actual API and executable capability/version results,
typed error envelopes, immutable detached public reports and import safety. The
architecture checker inspects an exact copy of the installed package in its
expected source-layout inspection directory; its payload is checked against the
actual installation. Public report probes execute the admitted runtime itself.
Document and requirement ownership checks still concern captured project metadata,
which is not represented as an installed runtime capability.

## Integrated witnesses and limits

The internal-domain scenario records a passing result, prepares an action, resets
the relevant epoch and records a late result that cannot restore clearance. A
test verifier inspects an actual disposable artifact and distinguishes external
failure, success after reset and qualification bound to the original snapshot.
Named IPC barriers order these real subprocess transitions. A separate process is
killed at an acknowledged checkpoint, and the retained outcome must remain
interrupted with no later transition. No arbitrary sleep establishes ordering.

These are real source/installed production-domain calls and public bootstrap
checks. The admitted projections and artifact verifier are test inputs; they do
not implement production candidate capture, durable publication, external action
recovery, Git qualification or a public ledger API. Architecture constraints and
cooperative process cleanup are not hostile-code sandboxes.

The currently available acceptance environment is macOS. Its actual interpreter
and platform must be recorded; no result is inferred for another environment.
Python 3.11+ remains the runtime target, with the complete release platform matrix
owned by task 20.01. G00.1 does not close subsequent sequences or qualify a release
artifact for publication.

This document specifies verification, not its outcome. Inspect the retained
attempt reports and confirm all four implementation members through native
Queuetie before completion. Failed attempts remain retained. Record truthful gate
completion with `../queuetie/queuetie --root . done G00.1 --message-file`
and an actual UTF-8 evidence file, then validate using
`../queuetie/queuetie --root . check --strict-evidence --generated`.

See [testing](testing.md), [implementation strategy](implementation-strategy.md),
[verification harness](verification-harness.md) and
[architecture checks](architecture-checks.md).
