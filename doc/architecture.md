# Architecture

## Layers and direction

```text
CLI / public Python API / declarative request adapters
                    │
          application services and proposals
                    │
         pure domain transitions and decisions
                    │ uses explicit ports
       filesystem store / candidate adapters / clocks
                    │
     Git adapter / explicit runner / artifact verifier
```

Domain code depends only on domain values and narrow port definitions. Adapters
implement the ports and call services; they do not supply unchecked mutable state.
CLI and API are peers. Neither reimplements applicability, reset or action logic.
The core uses Python 3.11+ with a standard-library runtime. That is an
implementation decision, not a previously specified user constraint. Any change
must preserve the public batch contract and be justified in [decisions](decisions.md).

Proposed production packages are `domain` (types, policy, projection, transitions),
`services` (capture, record, reset, refresh, batch, prepare, finalize, maintenance),
`storage` (safe I/O, generations, recovery, object representations), `adapters.git`,
`adapters.files`, `execution`, `api.v1`, and `cli`. Queuetie remains development
infrastructure and is not imported by the runtime.

Task 00.01 establishes these package boundaries under `src/ledgislate`. The first
shared service is static `runtime_info`; CLI and API use the same immutable domain
value and typed errors. Storage, candidate capture and execution have no
operational implementations yet. Their namespaces are not a capability claim.

Task 00.02 adds immutable qualification values and pure evaluation, result-recording,
reset and action-qualification operations in `domain.contracts` and `domain.actions`.
They are an internal reusable surface for future services. Input projections are
explicitly admitted values: these modules do not capture files or compile policy
selectors. Action observation calls an explicit trusted verifier port and checks
its binding to frozen intent and the supplied logical ordering witness. Durable
ordering, evidence pinning and real external-outcome inspection remain obligations
of later services and adapters. No new CLI or public API capability follows from
these domain operations; see [their contract and checks](domain-contracts.md).

Task 01.01 adds pure authored catalogue parsing and lossless editing in
`domain.catalogue`, immutable edit proposals in `services.catalogue`, and explicit
single-file reads and replacements in `adapters.files.catalogue`. They validate
complete proposed bytes and captured file preconditions without activating policy
or publishing ledger generations. The [catalogue contract](catalogue-parser.md)
defines their grammar, mode guarantees and concurrency limits. Full authoring
operations will use the shared durable publication path when storage is available.

Task 01.02 adds immutable population values in `domain.population`, complete
profile expansion in `domain.profiles`, and explicit resolution/binding proposals
in `services.profiles`. Shared qualification evaluation and action preparation
enforce the captured population, including missing runtime rows. See
[profile resolution](profile-resolution.md) for schema, identity and empty-profile
rules. Task 01.03 adds `domain.graphs` and maps exact authored relationships
into the captured qualification graph. Shared evaluation exposes typed blocking
edges and uses separate readiness and execution orders. See
[dependency graphs](dependency-graphs.md). Task 01.04 adds `domain.policy`
snapshots and comparisons, `domain.refresh` transitions and `services.policy`
proposals; see [policy revisions](policy-revisions.md). Task 03.01 adds the
`ports` package with the [candidate adapter contract](candidate-adapters.md),
`domain.candidates` values and the explicit `services.adapters` registry. Binding and refresh are
pure; they do not activate or durably publish policy.

Task 00.03's `tools/checks` package is development infrastructure outside the runtime
layers. Its isolation, process and reporting helpers observe real files/processes
and unittest events without importing ledger state or Queuetie. The runner freezes
both selected test inputs and its own worker before execution. Future storage
tests can inject its named checkpoints around publication boundaries; the harness
does not implement those publications. See [verification tools](verification-harness.md).

Task 00.04 enforces these directions with a read-only AST import graph checker.
It also checks maintained document/example links and concrete requirement/test
ownership, and probes the delivered public reports in an isolated interpreter.
See [architecture checks](architecture-checks.md) for allowed edges, explicit
static-analysis limits and negative controls. Future public report factories must
add their own detached-value witnesses before the check will accept their exports.

## Read path

Capture one ledger root and its referenced per-case projections, gate policies and
selected result records. For a live readiness check, separately capture or verify
the relevant current external candidate observation. Evaluate from those captured
inputs. Return the ledger generation, candidate identity, observation scope and
all readiness reasons. A read does not write reset events, repair projections,
register a repository, execute a runner or compact evidence. Ports that would
write on first use take an explicit choice (`context(..., persist=False)`, a
non-retaining `capture`); [security](security.md#pure-inspection-1804) lists
what inspection may spawn and load.

A generated Markdown LEDGER is a human projection, not the authority. A cached
applicability answer cannot outlive its candidate/contract/epoch/environment
bindings. Missing watcher or hook events do not turn old cache data into truth.
Read-only capture of mutable external state has explicit consistency limits;
[the candidate contract](candidates.md) describes these.

## Write path

Acquire user input and expensive evidence outside the publication lock. Build a
complete proposed operation set from a captured snapshot. Validate IDs, target
population, candidate, epoch, policy, graph and evidence handles. At publication,
recheck the relevant captured inputs, record durable intent and immutable records,
then advance one root generation under the local writer lock. All public writes
use this path, including resets and batches.

A reset clears selected satisfaction for exact targets and increments their gate
epochs. Downstream consumed-result conclusions become stale by derivation rather
than a hidden reset cascade. Candidate refresh uses the same projection engine
for retained/stale/unknown results. Action preparation captures that same answer
and pins its evidence.

## External actions

No ledger lock spans a test process, editor, Git invocation, adapter callback or
lossy compaction worker. Action prepare, external execution, observation and
finalization are separate phases with durable identities. Git callbacks may
re-enter services, so wrapper/hook lock ordering is a tested contract.

The finalizer verifies actual outcome identity rather than trusting a supplied
commit ID. Uncertain reset/action ordering remains unresolved or observed-unqualified.
A Git action cannot be rolled back by undoing a local ledger generation.

## Data ownership

Authored local `GATES.md` and `ledgislate.toml` provide future policy. Exact frozen
policy snapshots govern existing cases and action receipts. Immutable transaction
records plus a published generation root govern machine state. Per-case projections
are reproducible and integrity-bound; evidence payloads are separate reachable
objects. Large messages and request bodies must not be copied verbatim into a
permanent journal where retention could no longer remove them.

Use one writer domain per state root. Different state roots are independent;
there is no cross-root transaction. A batch may target multiple named cases within
one root with explicit revision vectors. Per-case current state is kept small:
history lives in immutable records, not repeated giant JSON arrays.

## Extension boundary

The public API and language-neutral batch protocol are the primary extension
surface. Explicitly chosen trusted candidate/action adapters and report importers
may use a narrow versioned contract. There is no ambient recursive plugin scan or
embedded scripting DSL in the first release. Ordinary scripts run as the user's
code; no sandbox or privilege-separation claim follows from the API.

See [storage/recovery](storage-and-recovery.md), [domain model](domain-model.md),
[scripting](scripting.md) and [security](security.md).
