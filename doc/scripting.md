# Temporary scripts and bulk actions

## Supported surfaces

The production plan provides `ledgislate.api.v1` for ordinary Python scripts and
versioned JSON requests for any language. Both call the same proposal, validation
and publication services as the CLI. There is no embedded scripting language,
arbitrary expression evaluator or special agent-only bypass.

Scripts may inspect detached snapshots, perform external work, capture evidence,
construct a proposal, preview it and apply it. They cannot hold a live transaction
or ledger lock across their arbitrary execution. External commands already run by
a script are not rolled back by a failed batch.

## Python use

```python
# Implemented in ledgislate.api.v1 (task 09.01); the JSON protocol is 09.02.
from ledgislate.api.v1 import Ledger

ledger = Ledger.open(state_root)
snapshot = ledger.qualification(qualification_id).snapshot()
selected = [g.id for g in snapshot.gates if g.id in requested_gate_ids]
batch = ledger.batch(
    request_id=request_id,
    expected={snapshot.id: snapshot.revision},
)
batch.reset(
    qualification=snapshot.id,
    gates=selected,
    reason="Requalify after repairing the runner",
    expected_epochs={g.id: g.epoch for g in snapshot.gates if g.id in selected},
)
preview = batch.preview()
receipt = batch.apply(expected_preview=preview.fingerprint)
```

Do not infer consent from an arbitrary filter. The script resolves that filter
against the snapshot and places exact IDs into the proposal. An `all` operation
also binds the exact population revision. Concurrent additions or policy changes
cannot make the original request silently include or omit obligations.

The JSON equivalent uses `schema`, `request_id`, `expected`, and `operations` with
explicit qualification, target IDs, epochs and operation fields. Apply uses a
single state root. A batch may name several cases within that root, but there is
no atomic transaction across independent roots.

## Implemented request protocol

Task 09.02 implements the JSON form in `ledgislate.services.batches`. It is
shared by `ledgislate apply --request FILE|-` (`--preview`,
`--expected-preview FINGERPRINT`) and by the Python `Batch`, whose
`request()` returns the same JSON. A request has exactly the fields
`schema` (1), `request_id`, `expected` and an ordered, nonempty `operations`
list. `expected` maps each affected qualification to either its inspected
revision (an integer, the conservative whole-case mode) or an object of granular
preconditions. That object has exactly `candidate_id`, `candidate_epoch`,
`policy_revision`, `policy_epoch`, `population_revision` and `gates` (each gate
mapped to exactly `epoch` and `revision`), plus an optional `revision`. The
Python `Snapshot.expected(gates)` returns that object.

- `reset` takes `qualification`, `gates` and `reason`, plus optional
  `expected_epochs`.
- `record` takes `qualification`, `gate` and `outcome`, plus optional
  `evidence` (captures with their kind) and `actor`. Task 07.04 adds an
  optional `import` (`run`, `epoch` and optional `candidate`).
- `finish` (07.04) takes `qualification`, `ticket` and `outcome`, plus optional
  `evidence` and `actor`, and finishes an existing ticket at its original
  epoch; see [reset](reset.md#resets-in-batches).
- `adopt` (23.02) takes `qualification` (an open successor case) and `from`
  (exactly its predecessor), plus optional `gates`. Its effect lists `from`
  and each gate as `adopted:RESULT`, `stale:REASON`, `missing:REASON` or
  `kept:successor_selected`; see
  [carrying results forward](cases.md#carrying-results-forward-2302).

Parsing rejects:
- duplicate keys, unknown fields at any level, and missing fields;
- other schema versions, invalid UTF-8 and lone surrogates;
- an empty or missing `operations` list;
- wildcard or `all` gate names, and the same gate or capture twice in one
  operation;
- a touched case missing from `expected`, and an `expected` entry no
  operation touches.

Unicode is kept exactly as written. A request applies to the one state root
it is submitted to; it has no field naming another root, so a cross-root
transaction cannot be expressed. Selectors are resolved first, read-only, by
`ledgislate request resolve --select all|not-ready|failed|missing|stale`,
which prints an exact request with gates, epochs and revision to apply
separately. The request is its own canonical body, so the same request
through the CLI or the API is one operation and replays with its original
receipt.

## Preview and evidence

Task 09.03 implements the behaviour below.

- **Inline evidence.** A `record` may name inline inputs, `{"file": ABS}` or
  `{"message": TEXT}` (in Python, `files=` and `messages=`), besides staged
  captures.
- **Preview** reads and hashes those inputs without creating ledger objects.
  It applies every operation to one in-memory proposed generation and reports
  the effects, each record's evidence digests, and every named case's
  resulting readiness. The fingerprint covers the effects and digests.
- **Apply** first validates the whole request against the current generation,
  exactly as preview does, so a request that is already invalid (an unknown
  gate, say, in its last operation) captures nothing (19.02). Its error
  envelope reports no publication, because no write began. It then captures
  the inputs before taking the publication lock. Under the
  lock it only revalidates and publishes: other writers can publish while a
  request is still acquiring input. Changed bytes, revisions or epochs then
  conflict with a reviewed fingerprint, and preview reserves nothing.
- **Referenced captures** must exist and be usable. One that is withdrawn,
  missing or corrupt rejects the whole request.
- **Failure.** If any operation fails, nothing is published. Captures made
  for that request stay unreferenced and reclaimable, and external commands
  the script already ran are not undone.
- **Staging.** `ledgislate stage --file/--directory/--message [--ttl]` (in
  Python, `Ledger.stage`) is the explicit staging write: it captures and pins
  evidence for later requests.


Preview and apply share one validator. A dry-run reads/hashes necessary file inputs
without creating ledger objects, receipts or reservations. It cannot promise that
a mutable source file will remain unchanged. Actual apply must capture and verify
matching bytes, or reject a changed preview. Alternatively, scripts can explicitly
stage evidence first and use immutable captured handles; staging is a separate
visible write with a retention hold, not a hidden side effect of preview.

Whole-request validation includes target existence, current candidate, policy,
epochs, dependencies, selected-result rules, evidence availability and resulting
readiness. A tenth invalid operation does not leave the preceding nine cleared.
The logical publication boundary is the root generation update, with durable
recovery for partial filesystem work.

## Reset/result composition

Operation order is explicit. A reset increments targeted epochs and invalidates
old-ticket completions, including later operations in the same batch. A script
cannot reset then relabel a prior run's report as a fresh observed execution. A
fresh ticket and genuinely new result are needed. Explicit policy-permitted manual
assertions/waivers remain distinct satisfaction types and cannot claim observation
provenance they lack.

Concurrent disjoint gate submissions may be admitted using granular expected
revisions; whole-case expected revisions are also supported as a conservative
mode. Overlapping reset/result operations must conflict or resolve under the
captured epoch rules. An implementation must not “merge” them into stale clearance.

## Idempotence and reporting

An identical `request_id` and canonical body returns the original receipt or resumes
recognized recovery. Another body with the same ID conflicts. Receipt identity is
not the body digest. On output failure, the caller retries the same request; it
must not create a second result/action by changing the ID blindly.

Return every operation effect, gate epochs, candidate/revision bindings and
publication state. Do not expose mutable storage handles or English-only failure
classification. Large results may be paginated for inspection, but the receipt must
still describe full effect counts and expose complete retrieval.

The [request producers](../examples/README.md) emit version-1 request JSON through
the installed `ledgislate.api.v1` API or the public JSON CLI.
Their schemas and snapshots are specification fixtures. Applying them to a real
ledger remains implementation work.

See [API](api.md), [CLI](cli.md), [reset](reset.md) and
[storage/recovery](storage-and-recovery.md).
