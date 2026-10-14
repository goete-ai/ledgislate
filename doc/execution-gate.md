# Execution sequence acceptance (G10.1)

This gate qualifies the optional execution sequence, not the whole product or a
release-platform matrix. Its members remain the owners of explicit candidate
execution (10.01), process/output accounting (10.02), environment binding (10.03),
structured reports (10.04), and public run/import/selection workflows (10.05).
Tracker transitions belong to the external task manager, not the verification
runner. This document is a reproducible procedure, not a claim that an unexecuted
row passed.

## Public environment binding

The integrated boundary now accepts `--environment-file` and repeated
`--env NAME=VALUE` on **begin** and **refresh**, as well as on **run**. The JSON
uses the same strict declaration categories as run: `toolchain`, `platform`,
`runner_flags`, `services`, `data`, and `redacted`. These options on begin/refresh
capture declarations only; they do not launch commands, inspect ambient variables,
probe tools, or contact services. JSON cannot supply independently observed facts.

For example, a gate can declare the following input contract:

```json
{"mode":"declared","sets":["source"],"context":["environment:declared:variable:MODE","environment:declared:service:database"]}
```

Given a file containing `{"services":{"database":"test-database-v1"}}`:

```sh
ledgislate begin --state-root "$STATE" --repository "$REPO" --profile commit \
  --environment-file "$ENVIRONMENT" --env MODE=test --request-id begin-env --json
ledgislate refresh --state-root "$STATE" --qualification "$QUALIFICATION" \
  --repository "$REPO" --environment-file "$ENVIRONMENT" --env MODE=test \
  --request-id refresh-env --json
```

An opted-in receipt retains `environment_snapshot` and `environment_identity`.
The same redacted snapshot participates in the publication request identity, so
reusing a request ID with changed declarations conflicts. Omitting the options
preserves historical request encodings. Missing dimensions on a new refresh are
unknown; old declarations are **not** silently inherited. Source-only gates do
not acquire environment dependencies. A changed required variable, toolchain,
platform, runner flag, service, or data declaration invalidates its dependent
result even when source bytes are identical. The caller supplies the corresponding
explicit variables and declarations again when running the issued ticket.

Secret-named values are removed before persistence, hashing or launch. Names and
redaction limitations remain visible. This is not a general secret detector or a
scrubber for argv/output. Tests use synthetic sentinels, never credentials.
See [environment inputs](execution-environment.md) for exact dimension names and
[workflows](execution-workflows.md) for explicit run and result-selection semantics.

## Reproducible integrated check

Use Python 3.11+, Git, the unchanged setuptools build requirement (77 or newer),
stdlib venv and its pip. Run as an **unprivileged user** so the real permission-denial
and foreign-owner probes are meaningful. Bash, Fish and Zsh are needed for their
affected completion regressions; an absent shell remains a nonpassing required
row, never an inferred pass. The concrete process checks use the supported POSIX
supervisor. Supply a **new absolute output directory outside the checkout**:

```sh
python3 -B tools/run_execution_gate_checks.py --output-dir /absolute/new/g10-attempt
```

The source row uses the independent `tools/checks` harness. It retains complete
input trees, per-case discovery/start/outcome journals, actual subprocess facts,
protected tracker identities, and source-drift checks. Its declared module
population covers execution and the affected candidate, catalogue, environment,
policy, qualification/readiness, invalidation/reset, publication, evidence,
API/CLI, action, weight, and harness regressions. Every requested module must
contribute cases. The public workflow wrapper is not redundantly counted as a
source regression: its underlying worker has separate required source and
installed rows.

The public rows reuse `tools/run_execution_workflow_checks.py`. They inventory
`Workflows` test IDs from source syntax before running, retain per-case journals,
and require exact discovery and terminal coverage with no skips. Both use the
same copied, hashed worker and independent development reporter. The source row
uses a retained source snapshot. The installed row runs outside all source trees,
under `python -I`, using a wheel built from a **real extracted sdist** and installed
without dependencies or network access into a fresh virtual environment. Every
runtime Python file and the console-script target are compared with source;
worker/reporter identities must also match the sdist. The sdist includes the
process-capture helper needed by its shipped execution tests.

The controller retains exact command arrays, working directories, exit statuses,
logs, wheel/sdist hashes, and reports in the attempt directory. Six independent
accounting mutations require rejection of missing required cases, duplicate
IDs, required skips, missing terminal journals, nonzero exits and input drift.
Failures remain in their original attempt; use a new output directory for a rerun.

## Member witnesses and negative controls

| Member | Integrated evidence |
| --- | --- |
| 10.01 | Public partial-staging run sees staged bytes while checkout/index bytes remain unchanged; literal argv and private provenance; a staged ticket refuses workspace substitution. |
| 10.02 | Real flood, timeout, cancellation, signals, background descendants, closed pipes and injected output-storage failures in `test_execution_capture`/`test_execution_output`; public failures and truncation cannot select old success. The writer lock is available while a child runs. |
| 10.03 | Public begin/run/refresh binds all six declaration categories; mismatches and omissions fail despite exit zero; secrets stay redacted. Persistent workspace drift fails, while restored endpoint equality retains only observation consistency. |
| 10.04 | Independent reports cover zero/omitted/duplicate/failing/skipped instances, missing matrix rows and shards, wrong candidate/epoch, stale bindings, corrupt digests and truncated manifests; valid merged shards retain imported provenance. |
| 10.05 | Source and installed CLI/API witnesses separate execution, evaluation and selection; preserve failed/interrupted attempts; retry without rerunning; handle live/imported late results after reset; inspect without execution; retain unit clearance across independent integration-only edits. |

The process remains trusted code with the user's privileges. Private materialized
source is not an operating-system security sandbox. Before/after workspace
equality does not prove no transient edit occurred. A parent's exit does not
prove every descendant finished; receipts retain `parent_only`. Synthetic report
row names are coverage fixtures, not executed operating-system claims. External
service versions remain declarations, not attestations. Unavailable platform or
service verification must remain explicitly unverified in the enclosing task
report; no missing row is converted into a pass.
