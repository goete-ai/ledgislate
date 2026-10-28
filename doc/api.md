# Public API and protocol contract

## Namespaces and versions

`ledgislate.api.v1` currently exports `runtime_info()`, its frozen `RuntimeInfo`
value (`version: str`, `capabilities: tuple[str, ...]`), and `LedgislateError`,
`InvalidRequest`, and `UnsupportedCapability`. Errors expose a stable `code` and
human-readable `message`; the base code is `internal_error`. Internal domain errors also include
`conflict`, `pending_recovery` (a `Conflict` that needs explicit recovery),
`not_ready`, `integrity_failure`, `storage_failure` and `needs_recovery` (a
`StorageFailure` for a recognized state, with `state` and `repair`
attributes, such as an initialized root whose writer lock is missing, 32.01). Introspection uses
the same application service as the CLI and returns only implemented operations.

Task 09.01 adds the ledger scripting surface to `ledgislate.api.v1`.

- `Ledger.open(state_root)` admits an existing root through the composition
  root ([D07](decisions.md)).
- Reads:
  - `cases(context=, archived=)` lists cases.
  - `qualification(id)` returns a query handle with `snapshot()`, `history()`
    and `evidence()`; task 22.01 adds `weight(gate_id, environment_id=...)`, and
    task 22.02 adds `weight_limit()` for the complete required population.
    Task 31.03 adds `history_page(offset=, limit=, kinds=)`, which returns one
    page of `history()` and the number of events it pages through, reading only
    that page's rows from a case stored as history entries.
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

The ledger API exports detached domain values and service facades. Importing
any namespace performs no workspace discovery or user-code loading. On-disk schemas, wire
requests, API major versions, input-rule versions and adapter capabilities are
versioned separately. The library may evolve internal storage without making
scripts import parsers or manipulate files.

Implemented operations (09.01) are `Ledger.open`, `cases`, `qualification(...)`
with `snapshot`, `history`, `evidence`, `start_attempt`, `attempt`, `run`,
`import_report`, `evaluate_result`, `select_result`, `weight`, `weight_limit` and
`latest_executions`, plus `capture_message`, `capture_file`, `stage` and
`batch(...)` with `record`, `finish`, `reset`, `adopt`, `request`, `preview` and `apply`.
Task 23.02 adds `Batch.adopt(qualification=, predecessor=, gates=None)`, which
carries a predecessor's current selections into its successor; see
[carrying results forward](cases.md#carrying-results-forward-2302).
Task 23.01 adds `preview_withdrawal(capture, reason=)`, which returns a
`WithdrawalPreview` (`fingerprint`, `expected`, `not_ready` and one `CaseImpact`
per affected case), and `withdraw(capture, reason=, request_id=,
expected_preview=, expected=)`, which needs the fingerprint or the expected
revisions and returns a `WithdrawalReceipt`; see
[explicit withdrawal](evidence.md#explicit-withdrawal-2301). `history()` also
lists `evidence_withdrawal` events with their reason.
Task 27.06 adds `Qualification.close(reason=, request_id=, accept_failure=())`.
It closes a case without an action as `close` does, recording when, and returns a
`WorkflowReceipt`; see [run evidence](run-evidence.md#closing-a-run).
Readiness explanations (`check`, `impact`), action preparation, observation and
finalization, and maintenance are CLI commands only; there is no Python facade
for them.

## Snapshot

`Qualification.snapshot()` returns a `Snapshot` with `id`, `context`, `state`,
`revision`, `policy`, `ready`, `candidate` (a `CandidateHandle`: `id`,
`content`, `complete`, `unknown_inputs`), `gates`, `results`, `generation`,
`candidate_epoch`, `policy_epoch`, `population_revision` and `weight_limit`.

- Each `GateSnapshot` has `id`, `epoch`, `required`, `selected`, `outcome`,
  `applicability`, `satisfied_by`, `ready`, `reasons`, `revision`, `consumes`,
  `weight` and `runtime_present`.
- Each `ResultSnapshot` has `id`, `gate`, `epoch`, `outcome`, `candidate`,
  `provenance`, `evidence` and `current`.

A snapshot is one case as of one generation. Its values are detached: mutating
a returned collection cannot change later engine decisions. History is read
separately (`history()`), not hydrated for every snapshot. `snapshot.expected(
gates)` returns the granular `expected` object a batch can bind.

The [snapshot example](../examples/snapshot.json) is a declared subset of these
fields, used by the request producers. `tests/test_documentation_audit.py`
checks that its every field is a real snapshot field. Omitted fields are not
wildcards.

## Batch request, version 1

```json
{
  "schema": 1,
  "request_id": "reset-17",
  "expected": {"qual_11111111111111111111111111111111": 7},
  "operations": [
    {
      "op": "reset",
      "qualification": "qual_11111111111111111111111111111111",
      "gates": ["test/integration"],
      "expected_epochs": {"test/integration": 2},
      "reason": "Runner configuration was wrong"
    }
  ]
}
```

This is the complete version-1 protocol of [scripting](scripting.md#implemented-request-protocol):
`reset`, `record`, `finish` and `adopt` (23.02) operations, an integer or granular `expected`
entry per case, and no unknown fields at any level. The audit parses this
example with the real request parser. A `record` of an imported report keeps
the report's original candidate, ticket and epoch, and a client cannot claim
local-observation provenance for it.

The Python `Batch` builder writes this same request. Each operation it adds is
admitted once, through the same `parse_operation` the parser uses, after the
request ID and the `expected` entry of a case it touches first, so an invalid
operation is refused when it is added, with the error a request file of the
same operations would give. Earlier operations are never parsed again (30.04);
the complete request is parsed once more when it is previewed, applied or
written with `request()`.

## Errors and results

Every command and API call fails with one typed code: `invalid_request`,
`unsupported_capability`, `conflict`, `not_ready`, `pending_recovery`,
`integrity_failure`, `storage_failure`, `needs_recovery`, `output_failed`,
`interrupted` or `internal_error`. The [CLI exit categories](cli.md#machine-streams-and-exits)
follow the code. Structured reasons travel with results, for example a gate's
`reasons`, an action's `reasons` and an observation's `observed-unqualified`
state. Display text is never a classifier.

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
