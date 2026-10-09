# Bulk scripting sequence gate

G09.1 qualifies the integrated temporary-script interface from tasks
09.01–09.06. The gate runs against a non-editable installed distribution from a
working directory outside the checkout. Its client imports only
`ledgislate.api.v1` and the Python standard library; JSON requests use the
installed command. No test edits a ledger's private state to create a successful
workflow.

## Installed workflows

`tests/test_scripting_gate.py` copies the gate worker outside the checkout and
checks every installed runtime module against the source's size and SHA-256.
The worker runs the complete workflow through both public Python and JSON:

- Import reports for many gates across two explicit qualifications in one
  request. The preview covers every effect and evidence digest, and the receipt
  advances the published generation exactly once for the whole request.
- Bind the original candidate, candidate epoch, policy revision, policy epoch,
  population revision and each selected gate's epoch and revision. Retain
  imported provenance, report identities and captured evidence without claiming
  directly observed execution.
- Reset a selected subset after previewing it. Target epochs advance, consuming
  gates become stale, unrelated selections remain current, and prior passes stay
  visible as history.
- Refuse a mixed request with nine valid operations and an invalid final
  operation. The valid prefix has a successful preview; the complete request
  publishes no prefix, changes no case snapshot or history, and clears no gate.
- Refuse changed evidence bytes, stale revisions and a staged capture whose
  declared kind differs from its immutable capture metadata.
- Replay a successful request after subsequent changes using its original
  generation, effects, fingerprint and revision bindings.

The gate records request and report SHA-256 identities, public snapshots,
preview fingerprints, exact bindings, publication sequences and actual
subprocess outcomes. The complete state tree is also compared around read-only
operations and rejected requests. Efficiency is checked as one bulk submission
and one publication for the many-gate import, without a machine-specific timing
threshold. Broader history-scaling benchmarks remain separate work.

## Focused obligations

| Member | Maintained qualification coverage |
| --- | --- |
| 09.01 | `test_api_v1` and `test_batch_expectations`: detached nested values, mutation isolation, read-only queries, public scripts and typed receipts. |
| 09.02 | `test_batch_requests` and `test_scripting_examples`: strict schema, Unicode, duplicate/unknown fields, exact cross-case scope, stdin/file transport and resolved selectors. |
| 09.03 | `test_batch_validation` and `test_batch_evidence_kinds`: complete previews, final-operation failure, changed files, evidence admission and competing writers during input acquisition. |
| 09.04 | `test_batch_expectations`, `test_batch_concurrency` and `test_batch_legacy_receipts`: granular binding, disjoint and overlapping writers, epoch barriers, lost output, competing recovery and original receipts. |
| 09.05 | `test_batch_imports`, `test_batch_imports_empty` and the exact installed examples: report provenance, mismatched inputs, stale and mixed-invalid requests, report selection and Python/JavaScript request producers. |
| 09.06 | `test_scripting_equivalence`, `test_scripting_equivalence_faults` and their installed launcher: direct service, public Python and JSON replay with controlled IDs/clocks, fault injection and equivalent externally visible recovery outcomes. |

Run `test_scripting_installed.py` alongside the new gate. It copies the exact
examples and semantic-equivalence workers outside the checkout, runs the Python
and JavaScript producers, and verifies installed runtime identities. Source
regressions remain necessary; the installed workflow does not replace focused
concurrency, recovery, admission or mutation-isolation tests.

## Reproduction and evidence

Build a source distribution from the proposed source, extract it, build the
wheel from that extraction, and install the wheel without dependencies into a
fresh environment. The runtime uses Python 3.11+ and the standard library.
Setuptools is a build dependency; Node.js is needed for the shipped
JavaScript example. Use the available compatible backend without changing
dependency requirements.

With the installed interpreter's absolute path, run from the source root:

```sh
LEDGISLATE_INSTALLED_PYTHON=/absolute/venv/bin/python \
  python3 -B -m unittest discover -s tests -p test_scripting_gate.py -v
LEDGISLATE_INSTALLED_PYTHON=/absolute/venv/bin/python \
  python3 -B -m unittest discover -s tests -p test_scripting_installed.py -v
```

Missing prerequisites are failed qualification attempts with diagnostics, not
successful source-only substitutes. A run's evidence must record the exact
tested source and built artifacts, actual commands/outcomes, failures and
reruns, and any unavailable verification. This document describes the maintained
checks; it is not a claim that unexecuted interpreter, platform or release rows
passed. Tracker transitions belong to the task-management operator.
