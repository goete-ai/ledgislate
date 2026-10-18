# Temporary scripts using the installed package

These examples operate on explicitly named qualifications through the installed
`ledgislate.api.v1` API or the public JSON CLI. Copy the scripts to any temporary
directory and run them with an installed Ledgislate distribution. They do not
add the checkout to `sys.path`, import internal modules, edit private ledger
state, run reported checks or perform Git actions.

| Example | Public boundary | Purpose |
|---|---|---|
| [import_results.py](import_results.py) | Python API | Validate and import every result in an external report as one batch. |
| [make_reset_batch.py](make_reset_batch.py) | Python API | Resolve explicit gate IDs or the current population and preview/apply one reset. |
| [select_reports.py](select_reports.py) | Python API | Read current clearing results or historical results for exact cases and gates. |
| [make_reset_batch.mjs](make_reset_batch.mjs) | JSON CLI from Node.js | Produce and preview/apply an equivalent reset request without Python imports. |

Use Python 3.11+ with Ledgislate installed. The JavaScript producer additionally
requires Node.js and an installed `ledgislate` executable. Each mutation example
requires an absolute `--state-root`, an exact `--qualification` and an explicit
`--request-id`. The root and qualification must already exist; use the
[public CLI](../doc/cli.md#implemented-ledger-commands) to initialize/begin them.
Use `cases` and `status --json` to obtain actual identities. Example invocations
below use these placeholders, which must be replaced:

```sh
PYTHON=/absolute/venv/bin/python
LEDGISLATE=/absolute/venv/bin/ledgislate
EXAMPLES=/absolute/copied-examples
STATE=/absolute/private-ledger
QUALIFICATION=qual_REPLACE_WITH_AN_ACTUAL_QUALIFICATION_ID
REPORT=/absolute/reports/report.json
```

## Preview first, then apply the reviewed request

The import and reset producers default to one JSON object containing `schema: 1`,
the exact `request`, and `preview` with a fingerprint, ordered effects and
resulting readiness. A preview reads and hashes required evidence but creates no
ledger objects, reservations or results. The scripts require both `--apply` and
the previously saved `--expected-preview FINGERPRINT` to publish. Supplying a
fingerprint without `--apply` is also an error.

Save the default output before applying. The resulting readiness describes the
whole affected case; it is not an assertion that external checks were executed.
An apply response adds `receipt` and records the publication/replay information.
Invalid input, conflicts, not-ready requests and unsupported capabilities write
a JSON error to stderr and exit 2. Storage, integrity, pending-recovery and
internal failures exit 3; inspect `error.code`. The codes follow the
[CLI exit categories](../doc/cli.md#machine-streams-and-exits), while the scripts
use the smaller error envelope `{schema, error: {code, message}}`.

For example, first prepare a reset:

```sh
"$PYTHON" -B "$EXAMPLES/make_reset_batch.py" \
  --state-root "$STATE" --qualification "$QUALIFICATION" \
  --gate test/integration --reason "Requalify after runner repair" \
  --request-id reset-example-1 > reset-preview.json
```

Review the exact gate IDs, epoch changes, evidence digests if present, and
resulting readiness. Keep both the emitted request and fingerprint. This
standard-library helper extracts the request and prints the fingerprint:

```sh
"$PYTHON" -B - reset-preview.json reset-request.json <<'PY'
import json
from pathlib import Path
import sys

preview = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
Path(sys.argv[2]).write_text(
    json.dumps(preview["request"], ensure_ascii=True) + "\n", encoding="utf-8"
)
print(preview["preview"]["fingerprint"])
PY
```

With the printed value assigned to `FINGERPRINT`, apply while preserving the
same arguments and inputs:

```sh
"$PYTHON" -B "$EXAMPLES/make_reset_batch.py" \
  --state-root "$STATE" --qualification "$QUALIFICATION" \
  --gate test/integration --reason "Requalify after runner repair" \
  --request-id reset-example-1 --apply --expected-preview "$FINGERPRINT"
```

The same reviewed JSON may instead be applied directly through the CLI. If
publication succeeds but output is lost, retry the saved request with the same
request ID and fingerprint:

```sh
"$LEDGISLATE" apply --state-root "$STATE" --request reset-request.json \
  --expected-preview "$FINGERPRINT" --json
```

An exact retry returns the original receipt and does not repeat the reset.
Rebuilding the producer after publication reads a new snapshot and can produce
a different body with the same request ID, which conflicts. Do not recover from
an uncertain result by inventing a new request ID. Retain the emitted request
for import and JavaScript workflows in exactly the same way. Preview reserves
nothing: changed report bytes, file contents or relevant candidate, policy,
population and gate state require a new review before a new application.
An output failure after apply may occur after publication; absent stdout alone
does not establish that nothing was written.

## Import an external result report

```sh
"$PYTHON" -B "$EXAMPLES/import_results.py" \
  --state-root "$STATE" --qualification "$QUALIFICATION" \
  --report "$REPORT" --request-id import-example-1 > import-preview.json
```

After saving the request and fingerprint from that output, use the same arguments
with `--apply --expected-preview "$FINGERPRINT"`, or apply the exact saved
request through the CLI. All rows are validated before any batch operation is
applied. One invalid row prevents every row from publishing.

The external report format is deliberately small and closed:

| Location | Required fields |
|---|---|
| Report | `schema` equal to integer `1`, nonblank `run_id`, `qualification_id`, `candidate_id`, and nonempty `results`. Optional `fixture` is a boolean. |
| Result row | Nonblank exact `gate_id`, nonnegative integer `epoch`, nonblank original `ticket_id`, `outcome`, `summary`, and nonempty `evidence`. |
| Evidence entry | Exactly `kind: "file"` and a nonblank `path`. Relative paths resolve from the report's directory; absolute paths are also accepted. |

Outcomes are `passed`, `failed`, `interrupted` or `not_run`. Duplicate JSON keys,
unknown fields, malformed Unicode, nonfinite values, duplicate/unknown gates,
missing report identities, incomplete candidate inputs, another qualification,
another candidate and pre-reset epochs are refused. The script never fills in
unknown report identities from the latest snapshot. Inline directory attachments
are refused because the batch protocol has no such inline input; a workflow
requiring directories must explicitly use the public staging operation first.

The importer retains the exact report text as message evidence for every result,
including the original run, candidate, external ticket, epoch, summary and
attachment declarations. It binds the captured candidate/policy/population and
selected gate revisions with `Snapshot.expected`, and sends the original claims
through `Batch.record(imported_run=, imported_candidate=, imported_epoch=)`.
Attachment digests and the retained report text are covered by preview/apply.

The resulting provenance is always `imported_report`. The script does not claim
that it ran a test, authenticate an external ticket as a local ledger ticket, or
create an execution receipt. Even an imported report whose text says "passed"
must satisfy the gate's existing evidence policy. An execution-only policy
cannot be satisfied by promoting imported assertions to `captured_execution`.
A concurrent reset after preview makes the old request conflict; attaching an
old report after a reset is also refused by its original epoch.

[report.json](report.json), [snapshot.json](snapshot.json),
[reset-request.json](reset-request.json), [unit evidence](example-evidence/unit.json)
and [integration evidence](example-evidence/integration/report.json)
are static format illustrations with invented identities. They document no real
test execution and are not ready-made inputs for an arbitrary qualification.
The scripts read current public snapshots directly; they do not consume the
static `snapshot.json`. A real imported report must already identify the
candidate and epoch it claims to describe. Editing old claims to current values
does not establish a new run.

## Reset a subset or all current gates

Repeat `--gate` for an exact subset, or use `--all` for the current population:

```sh
"$PYTHON" -B "$EXAMPLES/make_reset_batch.py" \
  --state-root "$STATE" --qualification "$QUALIFICATION" \
  --gate test/unit --gate test/integration \
  --reason "Requalify repaired test runners" --request-id reset-subset-1

"$PYTHON" -B "$EXAMPLES/make_reset_batch.py" \
  --state-root "$STATE" --qualification "$QUALIFICATION" \
  --all --reason "Start fresh qualification epochs" --request-id reset-all-1
```

Unknown, duplicate, wildcard and empty targets are refused. The emitted request
contains concrete IDs, their original epochs and captured preconditions.
`--all` is resolved once and binds the population revision; it cannot silently
include newly added gates or omit removed obligations during application.
Reset preserves historical results and evidence while advancing only the
requested gate epochs. The domain service applies dependent staleness rules.

## Select reports without changing qualification state

```sh
"$PYTHON" -B "$EXAMPLES/select_reports.py" \
  --state-root "$STATE" --qualification "$QUALIFICATION" \
  --gate test/unit --gate test/integration > current-reports.json

"$PYTHON" -B "$EXAMPLES/select_reports.py" \
  --state-root "$STATE" --qualification "$QUALIFICATION" \
  --gate test/integration --history > report-history.json
```

Both `--qualification` and `--gate` may be repeated and are required. Every
requested gate must exist in each requested qualification. The default scope
contains only results whose public `current` flag says they presently clear a
selected gate. `--history` includes all matching outcomes and epochs, keeping
their provenance, availability and `current` flag visible. It does not reselect
an older pass, erase failures or produce a mutation request.

The JSON contains `schema`, `scope` and a `qualifications` list. Each case retains
its candidate/policy/revision/epoch bindings, whole-case `ready`, selected gate
and result rows, and counts for total/selected gates and total/current/selected
results. Filtering never turns partial readiness into whole-case readiness.
Multiple cases are snapshotted separately and do not claim one cross-case
transaction or atomic read.

## JavaScript request producer

```sh
node "$EXAMPLES/make_reset_batch.mjs" \
  --ledgislate "$LEDGISLATE" --state-root "$STATE" \
  --qualification "$QUALIFICATION" --gate test/integration \
  --reason "Requalify after runner repair" --request-id reset-node-1 \
  > node-preview.json
```

Use the same `--all`/repeated `--gate`, dry-run output, `--apply` and
`--expected-preview` workflow as the Python reset script. `--ledgislate` names an
executable; by default the producer uses `ledgislate` from `PATH`. It invokes the
CLI with argument arrays and consumes its versioned JSON envelopes, without a
shell command string or source-tree import.

The producer asks the public resolver for the exact current population using
granular preconditions, then narrows reset targets to the explicitly selected
IDs. It keeps the resolver's full gate binding as a conservative fence, so even
an unrelated gate change may require a new review. The public `apply --preview`
and `apply --expected-preview` commands perform the actual validation and
publication; JavaScript does not reimplement ledger transitions.

## Runtime policy and verification

[GATES.md](GATES.md) and [ledgislate.toml](ledgislate.toml) are example runtime
inputs, separate from the root Queuetie tracker. [MERGE-GATES.md](MERGE-GATES.md)
has the same gates under a `merge` profile whose action is `git.merge`, for the
[conflicted merge workflow](../doc/workflows.md#merging-and-resuming-a-conflicted-merge-1303). They describe unit/integration
input sets, shared inputs, global materialization settings, documentation
classification and evidence policies. Review them for the actual project before
creating a qualification.

Run the [task 09.05 installed checks](../tests/test_scripting_installed.py) from
the project root with Python 3.11+, Node.js on `PATH`, and a non-editable
Ledgislate installation whose environment contains the `ledgislate` executable:

```sh
LEDGISLATE_INSTALLED_PYTHON=/absolute/venv/bin/python \
  python3 -B -m unittest discover -s tests -p 'test_scripting_*.py' -v
```

The launcher copies these four exact scripts and its worker outside the
checkout, verifies the script copies, and runs Python in isolated mode against
the installed API. The worker creates fixtures through public commands and
executes valid, stale, mixed-invalid and reset-racing workflows through the
Python examples and installed JSON CLI. It also checks read-only previews,
scoped history and imported provenance. Set the optional
`LEDGISLATE_EXAMPLE_COMMAND_LOG` environment variable to an absolute JSONL file
path to retain the worker's child-command receipts.

The [example request schema](../spec/batch-request.schema.json) and its validator
describe only the reset/import example subset; they cannot replace the installed
engine's current-state, evidence and publication checks.
