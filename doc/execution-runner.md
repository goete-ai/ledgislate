# Explicit candidate runner (tasks 10.01–10.03)

Implementation companion to [execution](execution.md) and [materialization](materialization.md).


The internal production boundary is `FileLedger.run_candidate`. It executes an
already issued, persisted ticket against that ticket's original captured
candidate. The composition root supplies the raw materializer and workspace
observer to the runner; imports, catalogue parsing, status, check and previews
never call it. Public CLI/API run and import-report workflows remain task 10.05.

```python
from ledgislate.domain.executions import Command
from ledgislate.wiring import FileLedger

ledger = FileLedger()
root = ledger.admit_root("/absolute/state-root")
# case_id and ticket_id are existing typed qualification/ticket identities.
run = ledger.run_candidate(
    root, case_id, ticket_id,
    Command(("/usr/bin/python3", "-B", "check.py"), cwd="tests",
            base_environment=(("LANG", "C.UTF-8"),),
            environment=(("TEST_MODE", "local"),)),
    destination="/absolute/new-private-execution",
)
```

`Command` requires an immutable argv tuple, a clean relative `cwd` (`.` by
default), and explicit environment name/value pairs. `environment` overlays
`base_environment`; neither inherits the caller's environment. An omitted PATH
uses the operating system's default executable search path, recorded in the
receipt. Relative PATH entries are resolved against the execution cwd. An
explicit shell, such as `Command(("/bin/sh", "-c", "..."))`, is recorded as those
exact arguments. No shell parses other commands or catalogue text. Secret-named values are now removed before storage and child launch; explicit
redaction is also supported. Other declarations must contain only nonsecret data.
Ticket facts remain separately identified declarations, not verified toolchain
or external-service identities. Task 10.03 binds typed environment manifests to
gate projections and run receipts; see [environment inputs](execution-environment.md).

Private mode requires retained immutable source and a new directory outside
both the source and the state root. The raw materialization's effective path,
type, mode and SHA-256 inventory is stored alongside the original candidate
content ID and complete ticket. Missing objects, filters, LFS pointers, gitlinks,
unsafe source links, reserved metadata and unsupported materialization refuse
before process execution. The caller's checkout and index are never used as the
execution directory. Captured source paths remain exact bytes; a resolved cwd
that cannot be represented in the command's UTF-8 receipt is explicitly refused.

Explicit workspace mode uses `workspace="/absolute/original-source"` and
`require_immutable=False` instead of `destination`. Only a matching fileset or
Git workspace candidate is accepted. A staged Git commit ticket always refuses
workspace mode, even if its bytes happen to agree. The observer re-enumerates
the original declared coverage, including newly added untracked/ignored files
when selected. Before/after inventories and drift are recorded as `observation`
consistency. Source equality is checked again before launching, and cwd
containment is rechecked after the claim publication. These checks do not prove
the absence of a transient edit or prevent trusted commands from accessing
external paths. Private source binding is also not an operating-system sandbox.

The runner publishes an `ExecutionRun(state="running")` through the existing
case transaction before spawning and publishes its terminal observation through
the same protocol afterward. No ledger lock spans materialization, observation
or subprocess execution. The record preserves argv, cwd, effective environment,
resolved executable, millisecond wall-clock start/end observations, parent return
code (including Python's negative signal convention), original ticket epoch and
candidate, and source inventories. Post-run unreadable or special files leave
the after inventory incomplete. Non-UTF8 path diagnostics are escaped so an
unknown input does not discard an otherwise observed process outcome.

Task 22.01 adds `duration_ms`, measured independently of wall-clock timestamps
from immediately before process launch to first observed parent completion.
The monotonic nanosecond difference is rounded down to whole milliseconds and
repeated in the receipt with `duration_method="monotonic_ns_v1"`. It excludes
source preparation, output publication and ledger publication. Failed,
interrupted, timed-out and incomplete captured processes retain any measured
duration, while no launch or unobserved completion remains unknown. Historical
records never acquire a duration from their timestamp difference. The optional
trusted `duration_clock` callable allows exact observations in tests while real
timeout supervision remains independent; it is not a command or report field.
See [gate weights](gate-weights.md) for which runs contribute to an estimate.

One ticket can start one process. An identical terminal retry returns its original
stored observation even after the private tree is removed or the qualification
is reset/refreshed. A conflicting invocation for that ticket is refused. A
durable start without a terminal receipt remains unresolved and is not executed
again; a new invocation requires a new ticket. A launch error is retained with
no fabricated exit code. The private tree remains available to the caller after
a successful materialization/run; this member does not provide retention cleanup.

**Observation is separate from clearance.** No `Result` is created or selected.
The process has null stdin; task 10.02 stores separate bounded stdout/stderr
captures with explicit completeness. Every record still states
`process_completeness="parent_only"`. Historical task-10.01 records remain
readable with `output_capture="not_captured"`; reading them does not add capture
facts. See [process capture](execution-capture.md) for the supported cleanup
profile, limits, cancellation and partial evidence. The separate
[environment binding](execution-environment.md) retains matched/changed/unknown
dimensions without implying process completeness. Structured report completeness
(10.04) and result interpretation/selection (10.05) remain separate work. A parent exit of zero
does not imply those checks were performed or that a gate passed.

### Focused verification

`tests/test_execution_runner.py` invokes real processes against partial staging,
retained snapshots and explicit workspace observations, checks literal argv and
declared environment overlays, verifies checkout/index preservation, and tests
publication, retry and source-binding refusals. The affected candidate,
qualification, provenance, bootstrap and architecture suites cover the shared
dependencies. Run from the project root:

```sh
python3 -B -m unittest discover -s tests -p 'test_execution*.py' -v
python3 -B -m unittest discover -s tests -p 'test_candidate*.py' -v
python3 -B -m unittest discover -s tests -p 'test_qualification*.py' -v
python3 -B tools/check_architecture.py
```

## Composition boundary


Task 10.01 extends the composition layer's allowed dependencies to include the
`execution` package. `FileLedger.run_candidate` supplies a concrete candidate
source adapter to the explicit process runner. Materialization and workspace
observation remain adapter operations; process invocation remains in `execution`.
Neither services nor command handlers import these concrete implementations.
Imports remain inert, and the runner is reached only through an explicit call.

This narrow addition follows D06/D07's shared composition ownership. It does not
permit domain or services code to acquire storage, Git or process dependencies,
and it adds no execution to status, checks, previews or catalogue parsing.

## Captured Git attributes

For Git candidates, transformation attributes are evaluated from the captured
regular `.gitattributes` files after their blob identities have been verified.
The adapter places only those files at their exact paths in a temporary Git
repository beside the requested destination and uses native `git check-attr`
semantics, including macros and nested overrides. Initialization uses an empty
template, the helper has a clean environment and disables global/system
configuration and attribute files, and the original checkout and index remain
read-only. Later edits or staging of `.gitattributes` cannot alter this check.
The profile evaluates the candidate's declared attribute files; it makes no
claim to reproduce external attribute configuration or a filtered checkout.
