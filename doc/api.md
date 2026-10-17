# Public API and protocol contract

## Namespaces and versions

`ledgislate.api.v1` currently exports `runtime_info()`, its frozen `RuntimeInfo`
value (`version: str`, `capabilities: tuple[str, ...]`), and `LedgislateError`,
`InvalidRequest`, and `UnsupportedCapability`. Errors expose a stable `code` and
human-readable `message`; the base code is `internal_error`. Internal domain errors also include
`conflict`, `pending_recovery` (a `Conflict` that needs explicit recovery),
`not_ready`, `integrity_failure` and `storage_failure`. Introspection uses
the same application service as the CLI and returns only implemented operations.

Task 09.01 adds the ledger scripting surface to `ledgislate.api.v1`.

- `Ledger.open(state_root)` admits an existing root through the composition
  root ([D07](decisions.md)).
- Reads:
  - `cases(context=, archived=)` lists cases.
  - `qualification(id)` returns a query handle with `snapshot()`, `history()`
    and `evidence()`; task 22.01 adds `weight(gate_id, environment_id=...)`, and
    task 22.02 adds `weight_limit()` for the complete required population.
- Writes:
  - `capture_message` and `capture_file` stage evidence; this is a visible
    write that returns an `EvidenceHandle`.
  - `batch(request_id=, expected={id: revision})` builds exact `reset(...)`
    and `record(...)` operations.
  - `preview()` validates the whole request without writing and returns a
    `Preview` whose fingerprint covers the effects.
  - `apply(expected_preview=)` publishes everything in one transaction or
    nothing, and returns a typed `Receipt`. An identical retry returns the
    original receipt, rebuilt from what was recorded, with state `replayed`.

Task 10.05 adds explicit `Qualification.start_attempt`, `run`, `import_report`,
`evaluate_result` and `select_result` writes, plus the read-only `attempt` query.
These use the shared publication protocol as separate recoverable phases, not
process execution inside a batch lock. `Command`, `CapturePolicy`,
`EnvironmentDeclarations` and `WorkflowReceipt` are also exported. See
[captured execution workflows](execution-workflows.md) for exact signatures,
policy-authorized clearance, and receipt/retry semantics. A workflow receipt's
`document()` returns a detached JSON copy, not a live engine value.

Every returned value is a frozen, slotted dataclass made only of immutable
values, so nothing refers to live engine state. The handles refuse
assignment. Reads never run project code or tests, never change the current
selection, and never write.

Each `GateSnapshot.weight` is a detached `GateWeight` report with explicitly
measured, authored or unknown duration, the rule and explanation, contributing
run identities and separate environment cohorts. `Qualification.weight` selects
an exact cohort when several environments have measurements. See
[gate weights](gate-weights.md) for precedence, units and excluded runs.
`Snapshot.weight_limit` and `Qualification.weight_limit()` return a detached
`WeightLimitReport` containing immutable `WeightLimitEntry` values. This check
uses every required instance and no selected environment filter; it cannot hide
unknown or excessive costs. Both report types are exported from `api.v1`.
Task 22.03 adds `Qualification.latest_executions()`, a tuple of exported
`LatestExecution` values with the newest timed capture of each checked gate.
These are observations, kept separate from the estimates. CLI responses
include the same rows as `latest_executions`.
See [maximum-weight policies](weight-limits.md) for the exact ceiling semantics.
`ledgislate.__version__` matches the distribution and CLI version.

The [architecture checks](architecture-checks.md) exercise this delivered factory
in a fresh process: fields and nested payloads are immutable, separate calls
return distinct reports, and even a client bypassing frozen field assignment
cannot alter a subsequent report. This checks current introspection, not future
ledger snapshots. Each new report factory needs equivalent concrete mutation
witnesses when its implementation is added.

Future API additions will export detached domain values and ledger service
facades. Importing any current namespace performs no workspace discovery or
user-code loading. On-disk schemas, wire
requests, API major versions, input-rule versions and adapter capabilities are
versioned separately. The library may evolve internal storage without making
scripts import parsers or manipulate files.

Proposed operations are `Ledger.open`, `qualification(...).snapshot`, snapshot
queries, `capture_evidence`, `batch`, `preview`, `apply`, `check`, `impact`,
`prepare_action`, `observe_action`, `finalize_action` and explicit maintenance
services. Concrete signatures become tested in Sequence 09. Naming sketches are
not claims that these methods are delivered.

## Snapshot

A snapshot includes `schema`, `qualification_id`, `revision`, `candidate_id`,
`policy_revision`, `population_revision`, gate instances with `id`/`epoch` and
selected-result/disposition references, plus observation/completeness metadata.
Snapshot identity is stable for the captured read. Mutating a returned nested
collection cannot change future engine decisions. Large history is explicitly
queried rather than hydrated for every status call.

The scaffold's [snapshot example](../examples/snapshot.json) is a small declared
fixture subset used by request producers. Production snapshots will include the
complete domain fields; unknown or omitted fields cannot be treated as wildcards.

## Batch request, version 1 starting subset

```json
{
  "schema": 1,
  "request_id": "reset-17",
  "expected": {
    "Q42": {
      "revision": 7,
      "candidate_id": "C3",
      "policy_revision": "policy-example-1",
      "population_revision": 1
    }
  },
  "operations": [
    {
      "op": "reset",
      "qualification_id": "Q42",
      "gate_ids": ["test/integration"],
      "expected_epochs": {"test/integration": 2},
      "reason": "Runner configuration was wrong"
    }
  ]
}
```

The delivered JSON schema covers reset and imported result examples. It is a
starting request subset, not the final complete protocol or storage schema.
Additional public operations are implemented explicitly with fixtures rather than
silently allowing arbitrary fields. A record-result operation preserves original
candidate/ticket/epoch and report evidence; clients cannot choose local-observation
provenance for imported reports.

## Errors and results

Use one versioned JSON envelope and typed library exceptions. Codes include
`invalid_request`, `unknown_identity`, `not_ready`, `stale_revision`,
`epoch_mismatch`, `candidate_mismatch`, `unknown_inputs`, `evidence_unavailable`,
`unsupported_capability`, `request_conflict`, `pending_recovery`,
`external_succeeded_ledger_pending` and `observed_unqualified`. Preserve full
structured reason arrays; display text is not a classifier.

A successful mutation receipt includes request/operation identity, prior and new
generation, exact effects, no-op/already-applied classification and any pending
view refresh. Read results include captured generation and external observation
scope. An action response separately reports external and ledger outcomes.

## Ports and extensions

The candidate port captures a descriptor and complete/unknown inventory. The action
port describes and verifies observed external outcomes. Clock/identity providers
make deterministic tests possible. Evidence capture takes byte streams or admitted
paths and returns immutable owned handles. No port receives the ledger writer or
mutable case internals.

Explicit trusted adapter code is ordinary native code, not sandboxed. Imports and
callbacks happen only for the requested adapter outside publication locks.
Inspection of names/capabilities must not trigger project code. No network service
or auto-discovered plugin framework is necessary to support temporary scripts.

See [scripting](scripting.md), [architecture](architecture.md) and
[CLI envelopes](cli.md).
