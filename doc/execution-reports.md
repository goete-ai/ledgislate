# Structured test reports and required instance coverage

Task 10.04 implements a generic report validator and durable import boundary.
It uses the same tickets, case transitions, immutable object store, publication
protocol and result evaluation as other evidence. It does not implement the later
run CLI or automatic report-adapter discovery. Execution, import validation,
recording a result and selecting that result are separate operations.

## Gate policy and the independent expected inventory

A gate opts into completeness validation through its authored evidence policy:

```json
{"evidence":{"accept":["file"],"report":{"no_skips":true,"complete_inventory":true,"required_rows":["linux-py311"]}}}
```

The `report` object is optional. Its three fields are optional with defaults
`true`, `true` and `[]`, respectively. Unknown fields and invalid types reject.
Omitting `report` preserves the prior gate contract; adding or changing report
policy changes the semantic contract, not just presentation. It does not change
which attachment kinds the gate accepts. Report validation itself requires an
owned file; it does not confer captured-execution provenance on that file.

Before an execution or import, issue the ticket with a `ReportPlan`. A test
instance is the exact pair `(matrix row, case ID)`; the same case in two rows is
two obligations. Neither component is case-folded or Unicode-normalized. A plan
contains the original run identity, an inventory-completeness flag and named
`ShardPlan` values with independently expected instances. It assigns each
instance to exactly one shard. Plan ordering is canonicalized for identity;
duplicate instance or shard IDs reject instead of being silently deduplicated.
The ticket freezes both the plan and the gate's report policy. An existing
ticket without a plan cannot gain a passing completeness report retroactively.

For the built-in runner, the plan's `run_id` must be `str(ticket_id)`; for an
external runner use its original run identity. Obtain the expected inventory
from the caller's separately established obligation, not by copying the report
being validated. This is an admission contract with a trusted caller, not proof
that the caller's chosen inventory was comprehensive. A new attempt, including
a retry intended to replace an earlier shard outcome, requires a new ticket.
An imported attempt cannot subsequently launch another local execution using
the same ticket. A locally observed run can receive further report validations
without relaunching the process.

## Generic JSON format, version 1

The top-level object has exactly four fields:

```text
{
  "format": "ledgislate.test-report",
  "schema_version": 1,
  "manifest": {"binding": BINDING, "complete": true,
               "shards": [{"id": SHARD_ID, "digest": SHARD_SHA256}, ...]},
  "shards": [SHARD_DOCUMENT, ...]
}
```

`BINDING` has exactly `ticket`, `run`, `qualification`, `candidate`, `gate`,
`epoch`, `contract`, `inputs` and `plan`. All except the nonnegative integer
`epoch` are nonblank strings. `inputs` and `plan` are `sha256:`-prefixed digests.
The expected binding is derived by `ticket_report_binding(ticket)` from the
original issued ticket, never from the current candidate at import time.
`inputs` covers the ticket's projection and completeness, environment facts and
dimensions, and consumed prerequisite identities/epochs; `plan` identifies the
entire preissued plan. Other identifiers retain the application's original
identity spelling. Each shard repeats its original binding in full.

A shard has exactly these fields:

```text
{
  "id": SHARD_ID,
  "binding": BINDING,
  "expected": [[ROW, CASE_ID], ...],
  "discovered": [[ROW, CASE_ID], ...],
  "executed": [[ROW, CASE_ID], ...],
  "outcomes": [{"instance": [ROW, CASE_ID], "outcome": OUTCOME, "reason": TEXT}, ...],
  "inventory_complete": true,
  "complete": true,
  "exit_status": 0
}
```

`OUTCOME` is `passed`, `failed`, `error`, `skipped`, `not_run` or `interrupted`.
`reason` is a string, possibly empty. A skipped case may have been discovered but
not started, or may have started before its runner decided to skip. A passed,
failed, errored or interrupted case must appear in `executed`. Every discovered
case needs exactly one outcome. An execution without a consistent terminal
outcome does not satisfy coverage.

`SHARD_SHA256` is `sha256:` plus the hex SHA-256 of that exact shard JSON *value*
encoded using the domain's canonical JSON (sorted object keys, UTF-8, no optional
whitespace, no floating/non-finite values). Array order is significant for that
digest. The manifest must enumerate exactly the supplied and preplanned shards;
no shard can certify a missing sibling. Merging retains every original binding,
inventory and outcome, checks digests, and refuses duplicate instances, including
identical duplicates, rather than choosing the latest or successful outcome.
The owned attachment separately retains the digest of its exact original bytes,
including whitespace, so canonical shard hashing never erases import identity.
`report_document` can serialize typed shards but does not repair or rebind them.

The input limit is 8 MiB; a report may have at most 1,024 shards and 100,000
instances per inventory/outcome collection across the merge. Identity text is
limited to 4,096 characters. Duplicate JSON keys, malformed/truncated JSON,
unknown fields, wrong types, non-finite numbers and invalid Unicode cannot
produce a valid assessment. Limits cause explicit refusal or invalid status,
never successful truncation. The import service leaves oversized objects
attachment-only instead of parsing or publishing a validation of partial bytes.

## Coverage rules

A passing validation always requires nonzero expected cases, executed cases and
at least one actually executed `passed` outcome. All planned cases must be
discovered; all planned shard allocations must match. Failed, errored,
interrupted and not-run cases are nonpassing. A null/nonzero exit status,
unfinished final manifest or unfinished shard is nonpassing even when the
remaining cases passed. A zero exit status is necessary in this format but never
sufficient.

`complete_inventory=true` additionally requires a complete preissued inventory,
complete discovery in every shard, and equality between expected and discovered
instances. Setting it false permits additional discovery, not omission of known
expected cases. `no_skips=true` refuses every skip. With it false, skips are
permitted only outside `required_rows`; every required row must contain expected
and executed cases, and none of its cases may skip. An all-skipped suite can
never pass by listing its skipped cases as started. Matrix rows are caller-defined
identities, not a claim that the validator observed the corresponding platform.

Unsupported formats or versions return `unsupported`, never `valid`. Malformed
known reports return `invalid`. Both remain attachable evidence and can accompany
failed/interrupted/not-run results, but cannot supply the proof required for a
passing completeness result. Existing gates without a report requirement may
still accept ordinary explicit assertions under their original policies; an
attachment is not automatically interpreted as a validated pass.

## Shared import and publication operations

The concrete internal boundary is:

```python
validation = ledger.validate_report(
    root, case_id, ticket.id, capture_id,
    operation=operation_id, origin=Origin("imported_report", actor="CI"),
)
```

Capture the input first with `FileLedger.capture_evidence(root, "file", path)`.
`capture_id` identifies that owned attachment. Import verifies the captured
metadata, exact object digest, size and owned availability; it never reopens the
external original path. Unsupported/corrupt *report contents* produce retained
nonpassing validations. Corrupt/missing *owned storage bytes or metadata* refuse
publication because the purported input identity cannot be verified.

Hashing and parsing happen outside the writer lock. Publication fences the
original issued ticket and the observed execution snapshot. A run that appears
or changes during validation requires recomputation. A concurrent identical
operation returns the winning publication's original assessment, not a losing
prepublication success. The transaction references both captured metadata and
original object bytes, so an unselected validation's evidence remains reachable.
An exact operation replay returns its immutable assessment even after payload
loss; a new validation requires the actual bytes. Changed reuse of an operation
ID conflicts. Payload loss remains an availability observation, not a claim that
the old assessment was freshly rerun.

`ReportValidation` retains the raw object digest, capture ID, policy, expected
binding, parsed original binding, shard observations, status and reasons. Import
provenance preserves the original run/candidate/epoch claims. Contradictory caller
claims are refused instead of relabelled. If a local execution exists, its
finished state, zero exit, complete output, matching source, matching or
undeclared environment, and original run identity are also required. Its failure,
source drift, unknown environment or incomplete output cannot be hidden by a
passing imported report. Equal before/after workspace observations remain the
runner's weaker consistency level, not proof of immutable execution.

To record a passing result, call shared `record_result` in the ordinary case
transaction with the validation's `id` as `report_validation`, the original file
`EvidenceRef`, and exactly `validation.origin`. The result embeds a typed proof
bound to that validation, its report/policy digests and the original ticket.
Validation alone neither records nor selects a result. `select=False` preserves
explicit later selection through `select_result`. Direct ticket result recording
and lower-level gate evaluation also refuse clearance without a matching proof;
readiness consumers cannot bypass this by considering only exit status.
Late imports/results retain their original epoch and candidate. Reset, changed
inputs, policy changes and prerequisite invalidation keep their existing effects;
validation cannot make a stale result current or select it into a new epoch.

## Trust and verification

Digest consistency is not reporter authentication, nor proof that a reported test
actually ran. An imported valid report stays imported and does not create an
execution receipt. The ledger assumes its in-process domain callers and state
owner are trusted; it is not a hostile-code sandbox. The report contract supplies
structural and obligation-accounting checks within those explicit trust limits.

`tests/test_execution_reports.py` uses independent literal inventories and
hand-built JSON/digests, plus real captured objects, shared publication, result
selection, stale/reset controls, corruption controls, merge negatives and actual
subprocess runs. Synthetic matrix labels exercise accounting only; actual
process behavior is qualified only on the environment executing the tests.
See [execution](execution.md), [evidence](evidence.md),
[publication](publication.md) and [verification strategy](testing.md).

## Public adapters

Use [captured execution workflows](execution-workflows.md) to issue a plan through
`attempt start --report-plan`, import owned bytes with `import-report`, and
explicitly evaluate or select a result through the CLI or `api.v1`. These
adapters retain imported provenance and the frozen ticket binding; they do not
relax this format's coverage rules.
