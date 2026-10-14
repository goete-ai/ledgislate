# Optional execution capture

## Purpose

Execution capture records what was invoked and against which inputs. It is optional:
Ledgislate must also accept explicit assertions and imported files/directories.
Ordinary inspection, readiness checks and Git hooks do not run the test suite.

A run starts from an explicit ticket bound to gate epoch, original candidate,
input contract, environment dimensions and consumed prerequisites. Use argv and a
recorded working directory; no implicit shell interpolation. An explicitly selected
shell is simply a recorded executable with its own inputs.

## Source binding

Private candidate materialization is preferred for gates requiring exact staged
source. The materialization manifest records effective bytes and transformations.
Submodule/LFS/filter requirements are either deliberately available and verified
or unsupported/unknown; no automatic fetch is permitted.

Workspace mode records before/after observations and drift. Equality of those
observations does not prove that the runner saw no transient edit. Report its
weaker consistency level, and refuse it for policies demanding immutable input
execution. Neither private source nor hashes make external services deterministic.

## Environment and process facts

Capture declared nonsecret environment/toolchain/platform values, runner version,
command options and external data/service identities. Missing material dimensions
are unknown, not silently inherited from the present environment. Do not dump all
environment variables or credentials into permanent receipts.

Record start/end, exit code or signal, interruption, process/capture completeness
and separate stdout/stderr streams. Stream rather than retain all output in memory.
Output quota or disk failure must mark capture incomplete; a truncated log cannot
claim full evidence. Define supported descendant cleanup and avoid treating a
parent exit as proof that background descendants completed. Run no process while
holding a ledger lock.

## Interpreting outcomes

A directly captured exit code of zero can satisfy a gate explicitly defined by
that observation. It is not a universal claim that every required test ran.
Completeness gates use a structured report with expected/discovered/executed case
identities, outcomes, shard provenance and original ticket/candidate binding.
Zero cases, missing cases, duplicate contradictory results, required skips,
truncated shards and input drift prevent clearance.

Execution, report validation and result selection are separate records. A run that
finishes after reset keeps its original epoch and cannot clear the current gate.
An imported structured report stays imported even when its shape validates.

## Verification

Use real subprocess fixtures for failure, signals, hangs, flooding, background
children, closed pipes and disk errors. Exercise partial staging and altered shared
fixtures. Report actual OS cleanup behavior and unavailable environments rather
than inferring them. Runners are trusted code with the user's privileges; the
ledger is not a process security sandbox.

See [evidence](evidence.md), [candidates](candidates.md) and
[testing](testing.md).

## Implemented environment binding

Task 10.03 supplies typed, redacted environment declarations, scoped runner
observations, ticket-bound comparisons and shared gate projection invalidation.
See [environment and non-file inputs](execution-environment.md) for the internal
API, exact dimension names, privacy limits, retry compatibility and independent
workspace drift classification. Missing dimensions are never implicit matches.

## Implemented structured report validation

Task 10.04 adds preissued expected inventories, original-ticket-bound shard
manifests, no-skips/complete-inventory/required-row policy and explicit durable
report validation through the shared result path. See [structured test reports](execution-reports.md)
for the exact version-1 format, import boundary, coverage rules and trust limits.
A validation does not select a result or upgrade imported provenance to execution.

## Implemented public workflows

Task 10.05 adds explicit CLI and `api.v1` ticket start, run, report import,
recorded-attempt inspection, outcome evaluation and exact result choice. See
[captured execution workflows](execution-workflows.md) for acceptance rules,
receipt fields, retry boundaries, late results and source/installed verification.
No inspection or hook implicitly invokes these operations.

## Integrated sequence boundary

The [execution sequence gate](execution-gate.md) qualifies these members through
source and installed public workflows. Begin/refresh now accept the same explicit,
redacted environment declarations as run, so a ticket can bind non-file dimensions
before execution and a changed declaration can invalidate the dependent gate
without changing source. No declaration is promoted to an independent observation.
