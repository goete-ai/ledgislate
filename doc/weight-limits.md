# Policies with a maximum gate weight (task 22.02)

A profile can declare an inclusive ceiling for **each effective required gate
instance**, in milliseconds. This is not a total-duration budget and never a
runtime selector. Every selected gate remains in the policy population.

```markdown
## Profile commit — Fast commit checks
<!-- profile: {"id":"commit","action":"git.commit","gates":["test/unit","review/docs"],"max_gate_weight_ms":2500} -->

- [ ] **test/unit — Unit tests**
<!-- gate: {"id":"test/unit","weight":{"duration_ms":2000}} -->

- [ ] **review/docs — Optional documentation review**
<!-- gate: {"id":"review/docs","required":false} -->
```

`max_gate_weight_ms` is an optional nonnegative integer in profile metadata in
`GATES.md`, not a runner timeout or TOML setting. Omission means no ceiling.
Explicit `null`, booleans, negative values, fractional numbers and unknown fields
reject. A ceiling of zero is valid and requires known zero-cost estimates.
Unknown duration is not zero.

## Population and comparisons

The limit applies after profile membership, requirement overrides and full
matrix expansion. Equality passes. Two required instances estimated at 2000 ms
each satisfy a 2500 ms ceiling even though their sum is 4000 ms. Each required
matrix cell is checked independently; a missing runtime row still counts.
Optional and disabled members do not count against the ceiling but remain
visible with their original dispositions. Promoting an optional member to
required brings it within the check. An empty required population is within the
cost limit; the separate `allow_empty` and readiness rules still apply.

Profile resolution returns the entire frozen population together with an
explicit `weight_limit` report. Even an excessive or unknown population can be
inspected; it cannot silently turn into a smaller supported population. Binding,
new policy capture and authoring validation refuse an unsupported ceiling.
Batch authoring validates the complete final proposal, so related edits can be
made atomically. A structurally valid over-budget catalogue can still be opened
for an explicit corrective edit with a before/after preview.

## Weight sources and changes

The existing [gate-weight rule](gate-weights.md) supplies estimates. Before a
new case has executions, only authored estimates can establish support. A
case-aware refresh uses the target contract and the case's own captured
execution history: an explicit authored override wins; otherwise a single
eligible measured cohort wins over a fallback. With no eligible measurement,
a fallback is usable. Several measured cohorts without an explicit policy-wide
basis remain unknown, even if one is cheap or there is an authored fallback.
The limit does not select a convenient cohort. An explicit authored override
can supply a policy estimate but never relabels it as measured.

Unknown weights fail to establish support. Reports identify every unknown and
every excessive required instance, with the scalar duration, source, derivation
rule, explanation and contributing run IDs where measured. Measurements from
other cases, another matrix instance, a changed contract, asserted results,
imports or unsuccessful/incomplete captures cannot make an unknown cost known.

Every admitted `Case` recomputes its weight-limit diagnostic from its frozen
policy and current executions. A newly captured successful measurement may
move a previously supported case over the ceiling. The execution is retained,
the full obligation population remains, and the overrun is reported. Neither
that change nor its report invalidates results, resets epochs, or changes the
meaning of `ready`. Cost support and qualification readiness are separate.
Status and API reads recompute detached reports without executing commands or
writing state. Editing catalogue estimates affects an existing case only after
explicit refresh.

## Capture, refresh and auditable scope

A ceiling is part of semantic policy identity, not a gate's certification
contract. Tightening or adding it does not invalidate existing gate results;
it must be supportable. Changing only authored gate estimates remains a
presentation refresh under task 22.01, but the target ceiling is still checked.

`preview_refresh` returns the full policy change and target weight-limit report,
including unsupported targets. Applying refresh checks the actual target costs
before even an otherwise identical no-op. The durable CLI supplies the current
case inside its publication transaction, so a capture finishing between
preview and apply cannot bypass the ceiling. Pure Qualification-only helpers
have no execution history and therefore use authored estimates only; internal
case-aware callers must pass the exact current `case=` to preview/apply.

To keep a ceiling while making a profile cheaper, explicitly edit its `gates`
membership or estimates and preview that authoring change. The implementation
introduces no weight-based selector, automatic exclusion or runtime filter.
Removing required instances still needs the existing exact `gate_removed`
scope decisions, one per instance, with a reason. Raising or removing a ceiling
needs the additional exact `weight_limit_relaxed:<profile-id>` scope decision.
An approval cannot turn an unchanged over-budget or unknown target into a
supported target: change the explicit population, estimate or ceiling instead.

Refresh receipts retain the former policy, complete diff, scope decision and,
for a bounded target, the checked durations, derivation rules and exact sample
run IDs. Subsequent measurements do not rewrite that historical check. Removed
gates, results and captured executions retain their existing history semantics.
See [policy revisions](policy-revisions.md).

## Inspecting support

`ledgislate status --state-root /absolute/state --qualification ID --json`
includes a top-level `weight_limit` object with `scope`, `max_gate_weight_ms`,
`status`, all checked `gates`, `exceeded` and `unknown`. Status is `unlimited`,
`within_limit`, `exceeded` or `unknown`; when both excessive and unknown entries
exist, `exceeded` takes precedence and both lists remain visible. Unlimited
reports have no checked entries. These diagnostics also appear in human output.

The report always uses the full required population, independently of `--gate`,
`--not-ready` or `--weight-environment` display filters. Selecting one cheap gate
or environment cannot hide an unsupported policy. `policy refresh --dry-run`
includes `weight_limit_change` and the bounded target's `weight_limit` report;
actual refresh refuses an unsupported target with exact gate IDs in its error.

```python
from ledgislate.api.v1 import Ledger

qualification = Ledger.open("/absolute/state").qualification(qualification_id)
limit = qualification.weight_limit()
assert limit.scope == "each_required_instance"
print(limit.status, limit.exceeded, limit.unknown)
# The same detached report is available as qualification.snapshot().weight_limit.
```

`WeightLimitReport` and `WeightLimitEntry` are public frozen, slotted immutable
values. Reports are checks, not reusable authorization tokens. Admission
revalidates their derived status rather than trusting a serialized pass flag.

## Overruns in command responses (task 22.03)

Implementors learn about an overrun from the command they just ran, without a
follow-up status query. `run`, `import-report`, `result evaluate`,
`result select`, `check` and `status` each add the same two top-level fields to
their result:

- `weight_limit`: the report described above, for the full required population,
  independent of display filters. It equals `Qualification.weight_limit()`.
- `latest_executions`: one row per checked gate instance with `gate_id`,
  `run_id`, `duration_ms` and `state` of its newest timed capture, in report
  order (empty when unlimited; null fields when nothing was timed). It equals
  `Qualification.latest_executions()`. A latest execution is an observation,
  not an estimate. It may be failed, timed out or outside the measured cohort
  and never sets the derived weight.

Both are derived at response time from already recorded policy and execution
facts. Producing them runs no command, materializes no candidate and writes no
evidence. They are not stored in a receipt. An exact retry returns its original
receipt (`publication.state: replayed`) beside the *current* report. If later
captures moved the median, the replayed run shows that current overrun; its
original execution facts do not change.

With `--json`, the diagnostic is only in the result object of the single
envelope, and successful stderr stays empty. In human mode, when the status is
`exceeded`, stdout carries the normal `key: value` rendering, and stderr carries
exactly one escaped advisory line after it:

```text
ledgislate: warning: weight_limit_exceeded: qualification qual_... profile commit: 1 required gate instance exceeds the maximum gate weight of 10 ms per instance: check estimate 30 ms (measured median of 1 captured run, rule median_last_5_successful_captures_v1; latest execution 30 ms, tkt_... (finished)). Advisory only: readiness, results and exit status are unchanged; see weight_limit in --json output.
```

The line names the qualification and profile, each exceeded gate instance, its
derived estimate, the estimate's source (measured median with rule and sample
count, or authored override/fallback), the latest timed execution and the
ceiling in milliseconds. When an exceeded report also has unknown entries, the
line lists them separately as unknown, never as exceeded. `within_limit`
(including exact equality), `unlimited` and `unknown` reports produce no
advisory.

The advisory never changes the exit status, readiness, result selection,
applicability or reset epochs. An otherwise successful command still exits 0;
`check` still exits 1 only when not ready. A timed-out run remains an
`interrupted`, nonpassing exit-1 outcome and is excluded from measurement. No
required gate is dropped. Writing the advisory is best effort, after the result
reaches stdout. If stderr fails, the exit status is unchanged and nothing is
retried. Repeating the exact request replays the receipt without running the
command again.

## Verification

From the source root:

```sh
python3 -B -m unittest discover -s tests -p 'test_weight_limits.py' -v
python3 -B -m unittest discover -s tests -p 'test_weight_limit_integration.py' -v
python3 -B -m unittest discover -s tests -p 'test_weight_limit_responses.py' -v
python3 -B -m unittest discover -s tests -p 'test_profile*.py' -v
python3 -B -m unittest discover -s tests -p 'test_policy_revisions.py' -v
python3 -B -m unittest discover -s tests -p 'test_*weights.py' -v
python3 -B -m unittest discover -s tests -p 'test_weight_inspection.py' -v
python3 -B -m unittest discover -s tests -p 'test_catalogue*.py' -v
python3 -B -m unittest discover -s tests -p 'test_qualification*.py' -v
python3 -B -m unittest discover -s tests -p 'test_api_v1.py' -v
python3 -B tools/check_architecture.py
```

The new unit tests check below/equal/above, unknowns, zero, matrix expansion,
missing runtime rows, optional/empty populations, identity/codec compatibility,
explicit authoring changes and exact scope decisions. Integration tests capture
real child processes with injected monotonic durations for exact boundary and
median-growth checks. They exercise durable CLI refresh with and without scope
decisions, completion between preview and publication, immutable receipts,
read-only status/API reports, cohort/contract/case isolation and unchanged
readiness. Broader affected execution, storage, profile and API regressions are
also required; this task does not claim later release or platform gates.

`test_weight_limit_responses.py` (task 22.03) drives the public CLI with real
child processes and the injected duration seam. It covers the immediate human
and JSON `run` responses and status/check/API consistency. It also checks exact
retries that do not execute again, failing stderr, timeouts, equal, below,
unlimited and unknown estimates, multiple exceeded gates, matrix cells,
authored overrides beside slow observed runs, display filters and escaping.
Execution capture needs Linux; these tests cannot pass on another host.
