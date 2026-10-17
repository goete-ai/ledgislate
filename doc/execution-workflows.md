# Captured execution and explicit result choice

Task 10.05 exposes the existing execution/report domain through the CLI and
`ledgislate.api.v1`. These are opt-in writes, not commands that inspection,
readiness checks or hooks invoke automatically. They use the same state-root
publisher, issued tickets, captured candidates and evidence storage as the other
qualification operations. They do not implement later consumers or close the
execution sequence gate.

## Author the acceptance rule first

An evidence attachment type does not define what a successful process means.
For a gate whose **entire acceptance condition** is a successfully captured exit
zero on its declared inputs, author:

```json
{"evidence":{"accept":["execution"],"execution":"exit_zero"}}
```

The rule also requires finished execution, complete output capture and matching
source/environment bindings. It makes no claim that all test cases ran, that
background descendants completed, or that external services were deterministic.
An explicit workspace observation can match but remains weaker than immutable
materialization; the receipt never upgrades it to isolation.

A completeness gate instead authors a structured-report policy, for example:

```json
{"evidence":{"accept":["file"],"report":{"no_skips":true,"complete_inventory":true,"required_rows":["linux-py313"]}}}
```

The two interpretation rules are mutually exclusive. `accept: ["execution"]`
alone, the gate title, its prose, a log saying “passed”, and an unqualified process
exit zero **do not authorize automatic clearance**. Existing gates without a
rule retain manual assertion/selection workflows. Rule edits change the evidence
contract. A ticket freezes its original acceptance policy; later policy edits
cannot retroactively authorize its execution. Older stored tickets without that
frozen rule remain observation-only for exit-code interpretation.

## Issue a ticket, then explicitly run

Use the installed `ledgislate` script or `python3 -m ledgislate`. Put the command
first. The following shell variables stand for an existing absolute state root,
a qualification ID, gate ID and ticket ID taken from the returned receipt.

```sh
ledgislate attempt start --state-root "$STATE" --qualification "$QUALIFICATION" \
  --gate "$GATE" --request-id start-42 --json

ledgislate run --state-root "$STATE" --qualification "$QUALIFICATION" \
  --ticket "$TICKET" --destination /absolute/new/private-tree \
  --request-id run-42 --json -- /absolute/python -B -m unittest discover -s tests
```

`--destination` materializes the retained candidate into an absent private
location. Alternatively, `--workspace /absolute/workspace --allow-workspace`
explicitly requests weaker workspace observation for a supported candidate
mode. Without `--allow-workspace`, immutable execution remains required.
`--cwd` is relative to the selected execution root. `--` is mandatory before the
program argv; spaces, metacharacters and even a program's `--json` argument remain
literal arguments. No shell is inserted. An explicitly named shell is itself
user-requested project code, with the user's process privileges.

Optional limits are `--timeout-ms`, `--max-output-bytes`,
`--terminate-grace-ms` and `--drain-timeout-ms`. `--env NAME=VALUE` supplies only
explicit values. `--environment-file` accepts strict UTF-8 JSON with optional
`toolchain`, `platform`, `runner_flags`, `services` and `data` string maps plus a
`redacted` name list, using the [environment binding](execution-environment.md)
contract. Secret-named environment values are redacted before durable requests
and launch. This is not a log scrubber: argv, program output and nonsecret-labeled
values must not contain credentials. Nothing fetches dependencies or acquires
credentials implicitly.

The default run records its process observation, policy evaluation and any
result separately. It does **not select a passing result**. Add `--auto-select`
only when requesting policy-authorized selection as another publication phase.
A failure, interruption, launch failure, incomplete capture or changed inputs
cannot become clearance. Existing domain rules make relevant nonpassing results
displace optimistic clearance even without `--auto-select`; the option is not a
way to hide a failure.

## Import the original structured report

Supply an independent expected inventory when starting the ticket:

```json
{
  "inventory_complete": true,
  "shards": [{"id":"unit","expected":[["linux-py313","suite.test_first"],["linux-py313","suite.test_second"]]}]
}
```

```sh
ledgislate attempt start --state-root "$STATE" --qualification "$QUALIFICATION" \
  --gate "$GATE" --report-plan /absolute/plan.json --request-id start-report-42 --json

ledgislate import-report --state-root "$STATE" --qualification "$QUALIFICATION" \
  --ticket "$TICKET" --file /absolute/report.json --actor external-ci \
  --request-id import-42 --json
```

The start receipt includes the exact `report_plan`, the effective
`acceptance_rule`, and `report_binding`. Omitted `run_id` defaults to the original
ticket ID, as required for locally captured runs; an external runner may declare
its own original run ID. The report must repeat that binding in its manifest and
each shard and cover the preissued inventory. See [structured test reports](execution-reports.md)
for the exact format and shard digests. A plan is not inferred from the report.

Import first owns the original bytes, then validates them, records an evaluation,
records the result, and only optionally selects it. Valid reports stay
`imported_report`, even when they refer to a local execution. Known local process
failure, interruption, incomplete output or drift disproves an otherwise passing
import. Empty, unsupported, malformed, zero-case, missing-case or required-skip
reports remain nonpassing retained observations. An over-limit report remains an
attachment but is not validated. Imported bytes are never executed.

## Inspect, interpret and choose are different operations

```sh
ledgislate attempt show --state-root "$STATE" --qualification "$QUALIFICATION" \
  --ticket "$TICKET" --json

ledgislate result evaluate --state-root "$STATE" --qualification "$QUALIFICATION" \
  --ticket "$TICKET" --source execution --source-id "$EXECUTION_REQUEST" \
  --request-id evaluate-42 --json

ledgislate result select --state-root "$STATE" --qualification "$QUALIFICATION" \
  --result "$RESULT" --expect-revision "$INSPECTED_REVISION" \
  --request-id choose-42 --json
```

For report interpretation use `--source report --source-id "$VALIDATION_ID"`.
`result evaluate` reuses one retained observation and checks current owned-evidence
availability; it does not run a command or reopen the external report path.
It may also receive `--auto-select`. `attempt show`, `status`, `history`,
`evidence` and `check` only inspect. History has separate execution,
report-validation, outcome-evaluation and explicit result-choice events.

A selection names the exact result and the inspected qualification revision.
There is no “find the last success” operation. A pass recorded before a relevant
failure cannot be chosen over it. Reimporting or re-evaluating an old source does
not create a new execution order: a known nonpass on the same or a later relevant
issued ticket also prevents selecting that older success. A genuinely new attempt
needs a new ticket. Unknown projections cannot prove failures unrelated.

A result finishing after reset keeps its old epoch. An evaluation may correctly
say that the old attempt passed while selection correctly says it cannot clear
the current gate. Refreshed contracts, consumed results, unavailable evidence and
source projections are rechecked at selection. Independent integration-only
changes can stale integration while leaving unit clearance current, without
running either suite again.

## Receipts, retry and partial publication

CLI output uses the existing schema-1 envelope and typed error/exit conventions.
Workflow results additionally carry `schema: 1`, `workflow`, the original
`request_id`, exact source/ticket IDs, the evaluation/result/selection facts and
`publication` (`state`, `generation`, `sequence`). `execution` includes recorded
argv, cwd, source consistency, environment, process outcome and separate
stdout/stderr capture references. These are observations, not universal test
completeness claims. `selection.selected` describes the explicit selection phase,
not whether recording a failure displaced an older gate result.

Exit 0 means the requested workflow completed, **not** that the whole profile is
ready. Without a rule, a successful observation has a null interpreted outcome
and null result. Exit 1 is a well-formed negative (`not_qualified`, or `not_ready`
for selection); this includes a requested automatic selection that could not
clear the current gate. Typed invocation/conflict errors use exit 2; storage or
integrity failures use exit 3. Output failure retains the existing exit-4 receipt
semantics. Inspect `evaluation`, `selection`, the envelope and `check`, rather
than treating exit status as a substitute for the receipt.

The CLI result also carries `weight_limit` and `latest_executions`. These
current cost diagnostics sit beside the receipt and are not part of it. An
exceeded per-instance ceiling adds one advisory stderr line in human mode
without changing the exit status. See
[maximum-weight policies](weight-limits.md#overruns-in-command-responses-task-2203).

Use a unique request ID for each intended operation. Exact retries return their
original receipt, with publication state `replayed`, even after reset or loss of
the original external path. This is a historical acknowledgement, not a fresh
readiness claim. Reusing an ID for different argv, source mode, limits, actor or
selection intent conflicts before launching or reopening the path. Mutable
files do not redefine an already captured import. Concurrent exact imports use
one published capture/validation; a caller encountering the publisher’s
nonblocking writer lock retries the exact request. Abandoned prepublication
holds expire.

Each phase has a distinct publication identity: request reservation, report byte
capture, source capture/validation, outcome evaluation, result recording, optional
selection, and final receipt. A lost reply can be retried to finish missing phases
without rerunning an already terminal process. A still-running/unresolved claim
is never automatically relaunched; inspect it and retain the original attempt.
A crash before a process observation becomes terminal does not prove success.
No child process or report parser runs while holding the ledger writer lock.

## Python API

```python
from ledgislate.api.v1 import Command, Ledger

ledger = Ledger.open("/absolute/state")
qualification = ledger.qualification(qualification_id)
started = qualification.start_attempt("test/unit", request_id="start-python-42")
ticket = started.document()["ticket"]
receipt = qualification.run(
    ticket,
    Command(("/absolute/python", "-B", "-m", "unittest", "discover", "-s", "tests")),
    request_id="run-python-42",
    destination="/absolute/new/private-tree",
)
result = receipt.document()["result"]
if result is not None:
    snapshot = qualification.snapshot()
    qualification.select_result(
        result, request_id="choose-python-42", expected_revision=snapshot.revision
    )
```

`Qualification` also provides `attempt(ticket)`,
`import_report(ticket, path, request_id=..., actor=..., auto_select=False)` and
`evaluate_result(ticket, source=..., source_id=..., request_id=..., auto_select=False)`.
`start_attempt` accepts `report_plan` and explicit legacy nonsecret `environment`
pairs. `run` accepts exported immutable `Command`, `CapturePolicy` and
`EnvironmentDeclarations` values and the same destination/workspace options.
`WorkflowReceipt` is frozen and slotted; its `json` string is immutable and each
`document()` call returns a detached mutable JSON copy. Editing that copy cannot
change ledger state or another receipt. These opt-in multi-phase operations are
not batched process executions inside `Batch.apply`.

## Focused verification

`python3 -B -m unittest discover -s tests -p 'test_execution_*.py' -v` exercises
the lower capture/report contracts and the public workflow scenarios. The
standalone `tests/execution_workflows_worker.py` uses real temporary Git
repositories and child processes, independent report serialization, a barrier
around late results, source-change controls and read-only sentinels. It can run
from outside the checkout using either an explicit source directory or `-` for
installed imports. Run the same worker against a wheel built from the extracted
sdist with `python3 -B tools/run_execution_workflow_checks.py --output-dir
/absolute/new/output`. Test-source and installed-runtime identities are retained
with the actual test result. See [testing](testing.md) for affected shared regressions.

## Bind declared environment inputs before issuing a ticket

`begin` and `refresh` also accept `--environment-file` and repeated
`--env NAME=VALUE`. They bind the declaration snapshot into the frozen input
projections without running a command. Their opted-in receipts expose the
redacted `environment_snapshot` and its `environment_identity`; a changed
snapshot cannot replay a request ID that named different inputs. Missing fields
remain unknown, including when a refresh omits previously supplied declarations.
Supply the corresponding values explicitly on `run`; neither stage inherits the
process environment. User JSON cannot invent observed tool/service values.
See [the integrated gate](execution-gate.md) for an example and source/installed
verification of this path.
