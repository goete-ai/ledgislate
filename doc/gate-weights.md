# Gate weights (task 22.01)

A gate weight estimates the wall-clock cost of satisfying one gate instance.
Ledgislate reports its duration in integer milliseconds and labels its source
`measured`, `authored` or `unknown`. An unknown duration is `null`, never an
implicit zero. An explicitly authored zero or a genuinely measured submillisecond
duration rounded down to zero is a known estimate.

Weights are advisory policy data. They never select a result, satisfy a gate,
filter an obligation, change readiness, or reset an epoch. Task 22.02 adds
[maximum-weight policies](weight-limits.md): explicit per-required-instance
ceilings checked on resolution, authoring, capture, refresh and measured changes.
Cost support remains separate from readiness; no obligation is filtered.

## Captured durations

Every newly captured process with an observed parent exit retains
`ExecutionRun.duration_ms`, including unsuccessful or interrupted processes.
The runner samples a monotonic nanosecond clock immediately before `Popen` and
at its first observation of the parent's exit. It divides elapsed nanoseconds
by 1,000,000, rounding down. This is elapsed wall time, including launch and
observation overhead; it is not CPU time. It excludes materialization, the
ledger claim, later descendant/output cleanup and terminal publication.

The runner-issued receipt retains the exact duration and
`duration_method="monotonic_ns_v1"`. Admission checks their agreement. Calendar
start/end timestamps remain separate observations and never determine duration
or sample recency. Adjusting the wall clock therefore cannot change the estimate.
The internal `duration_clock` injection accepts a callable returning integer
nanoseconds and allows exact assertions while a real child executes. It does
not control timeout or cleanup deadlines and cannot be specified through an
import or catalogue. As with the existing runner, in-process adapters are
trusted code, not a security boundary.

A process that never launches, a running claim without a terminal observation,
or an invalid/backward timing observation has no fabricated duration. Historical
records without the field remain `null`; reads and exact retries never infer
timing from their timestamps or rerun their commands.

## Measurement rule

The explicit versioned rule is `median_last_5_successful_captures_v1`:

1. Inspect only the case's authoritative `executions`. Results, assertions,
   imported report claims, file contents and evidence labels are never timing
   inputs. Recording an imported or asserted pass cannot create a measurement.
2. Match the exact gate instance and its current semantic gate contract.
   Measurements are scoped to this case. They are not borrowed from another
   case, profile, state root or project. Old candidate and epoch values remain
   valid cost history under the same contract, without regaining clearance.
3. Partition by declared ticket environment, effective command environment,
   exact argv, relative cwd, executable identity, source mode, materialization
   profile and runner version. Every cohort has a canonical digest ID and
   reports all these facts. Matrix instance IDs are matched exactly. Nothing
   infers undeclared host or toolchain facts from the computer performing a read.
   An executable inside the captured source root is identified as
   `source:relative/path`; external executables retain their absolute paths.
   Traversing a captured symlink retains the original absolute executable path,
   because lexical `..` reduction after a link may identify a different physical
   target. This conservative rule uses the recorded inventory, without inspecting
   the current filesystem. Ordinary parent traversal without a symlink still
   normalizes within the source root.
   Fresh private destination names therefore do not split identical normalized
   source invocations. The original absolute executable remains in every run receipt.
4. Admit only `finished` captured runs with parent exit zero, complete retained
   stdout and stderr, complete drift-free source observations, a known duration
   and its runner-issued measurement receipt. This is a successful process
   observation, not a claim that the gate's semantic tests passed or that all
   descendants completed. Execution capture still reports `parent_only`.
5. Take the latest five eligible runs in each cohort using persisted execution
   **claim order**, then compute the median. Failed attempts do not displace
   successful samples. With two or four samples, round an exact half-millisecond
   median upward so the report remains integer-valued. One to four eligible
   samples are usable; five is a maximum, not a minimum.

Each estimate lists its exact samples: run/ticket ID, invocation request digest,
original candidate, epoch and duration. Together with the case ID in status,
these identify the complete retained execution records. Exact terminal retries
do not add samples. Delayed completion does not reorder a run's claim.

Excluded runs remain visible, with stable reasons:

| Reason | Treatment |
| --- | --- |
| `nonzero_exit` | A finished parent returned nonzero; exclude it. |
| `timeout`, `cancelled`, `signal` | Exclude the interrupted process, even if its TERM handler returned zero. |
| Other nonfinished state or controlling reason | A launch failure, running claim or incomplete process cannot contribute. |
| `capture_incomplete_or_absent` | Historical uncaptured runs and incomplete output cannot contribute. |
| `source_drift_or_unknown` | Changed or incompletely observed inputs cannot contribute. |
| `duration_unknown` | No monotonic measurement was retained; do not reconstruct one. |
| `measurement_receipt_absent` | No supported measurement receipt was retained. |
| `ambiguous_environment` | Conflicting duplicate ticket environment names cannot identify a cohort. |
| `contract_changed` | A former gate contract cannot estimate the current contract. |
| `outside_recent_window` | An otherwise eligible older sample is outside its cohort's latest five. |

Different invocations intentionally stay separate: a fast smoke command must
not dilute a longer command's estimate. Empty environment declarations identify
an unspecified declared environment, not a verified machine. The ticket's
environment verification contract remains separate execution work.

## Authored estimates and precedence

Gate metadata in `GATES.md` can declare:

```markdown
<!-- gate: {"id":"test/unit","weight":{"duration_ms":2500,"mode":"fallback"}} -->
```

`duration_ms` must be a nonnegative integer. Booleans, fractional numbers,
negative values, `null`, unknown fields and invented measurement provenance
are refused. `mode` is `fallback` by default or an explicit `override`.

| Available information | Effective report |
| --- | --- |
| Authored override | Use its duration with source `authored`; retain separate captured estimates. |
| One measured cohort, or an explicitly selected measured cohort | Use the measured median; an authored fallback remains visible. |
| No eligible measurement in the selected scope, authored fallback | Use its duration with source `authored`. |
| Neither measurement nor authored estimate | `source="unknown"`, `duration_ms=null`. |
| Several measured cohorts without an explicit selection | Report all cohorts and an unknown scalar; require selection instead of averaging different environments. An authored override still takes precedence. |

All matrix instances inherit their definition's authored estimate. Their
captured histories and environment estimates remain separate. Authored values
are part of the frozen policy snapshot; editing `GATES.md` does not change an
existing case until explicit policy refresh.

## Status and explanations

`ledgislate status` includes a `weight` object for every displayed gate. It
contains the source, optional duration, rule, reason and explanation, authored
setting, contributing samples and per-environment estimates. Excluded runs are
counted: `excluded_count` and `excluded_reasons` (each reason's count). Since
31.09 they are not listed by default, because the list grows with every run
of the gate and `status` reads only a case's current state.
`status --excluded-runs` lists every excluded run (`excluded`, with its run,
request and reason) for the displayed gates, reading the case's whole history.
Both human and JSON output include this information. Reads do not run a
process, mutate a case or inspect the ambient environment.

When several environments exist, copy the desired cohort's ID from status:

```sh
ledgislate status --state-root /absolute/state --qualification QUALIFICATION_ID \
  --gate 'test/unit' --weight-environment 'sha256:ENVIRONMENT_DIGEST' --json
```

`--weight-environment` requires exactly one `--gate`. Unknown environment IDs
are rejected rather than silently selecting another environment. Inspection
filters do not change the case or its obligations.

An active policy gate without a runtime row is still shown, including its
authored or unknown weight. Its runtime epoch and revision are `null`, and
`runtime_present=false`; inspection does not invent a runnable gate or an epoch.
The API refuses to build mutation preconditions for such a row.

The Python API exposes the same detached frozen report:

```python
from ledgislate.api.v1 import Ledger

qualification = Ledger.open("/absolute/state").qualification(qualification_id)
weight = qualification.snapshot().gate("test/unit").weight
if weight.reason == "multiple_environments_require_selection":
    # Choose the environment whose reported declarations match your intent.
    weight = qualification.weight("test/unit", environment_id=environment_id)
```

`AuthoredWeight`, `GateWeight`, `EnvironmentWeight`, `WeightSample` and
`ExcludedRun` are exported frozen report values. A client cannot mutate ledger
facts through one of these reports, even by bypassing frozen assignment.

## Revision and reset semantics

Weight changes are explicitly **nonsemantic** for task 22.01. Authored estimates
participate in the policy's presentation identity, preserving historical IDs
when weight metadata is absent. An authored edit appears as a `weight` aspect
of a presentation refresh and is receipted. Gate contracts and the semantic
policy ID do not change; selected results, gate epochs, dependency edges and
readiness remain intact. Like a title refresh, an explicit weight refresh still
advances the existing refresh/concurrency receipts and can invalidate an old
prepared action's revision precondition.

Measured estimates are a projection of immutable executions and require no
policy refresh. A new measurement changes neither policy identity nor result
tokens. An explicit reset still removes current clearance in the normal way;
it does not erase execution history or reinterpret an old run as a current
result. A semantic gate contract change excludes old measurements until
matching executions are captured. See [policy revisions](policy-revisions.md).

## Verification

From the project root:

```sh
python3 -B -m unittest discover -s tests -p 'test_authored_weights.py' -v
python3 -B -m unittest discover -s tests -p 'test_gate_weights.py' -v
python3 -B -m unittest discover -s tests -p 'test_weight_inspection.py' -v
python3 -B -m unittest discover -s tests -p 'test_weight_paths.py' -v
python3 -B -m unittest discover -s tests -p 'test_execution*.py' -v
python3 -B -m unittest discover -s tests -p 'test_policy_revisions.py' -v
python3 -B -m unittest discover -s tests -p 'test_catalogue*.py' -v
python3 -B -m unittest discover -s tests -p 'test_cli_inspection.py' -v
python3 -B -m unittest discover -s tests -p 'test_api_v1.py' -v
python3 -B tools/check_architecture.py
```

The focused weight and timing fixtures execute real processes with injected
clocks for exact durations and independent real timeout clocks. They check
provenance, median/windows, precedence, unknowns, matrix/environment isolation,
nonpassing exclusions, historical records, retries and unchanged qualification
semantics. The broader capture suites retain Linux process/output failure
coverage. These checks do not claim later sequence gates or other platform
execution support.
