# Staged retention sequence gate (G16.1)

G16.1 accepts the integration of the retention sequence:

- [policy classes, stages and clocks](retention.md#policy-classes-stages-and-clocks-1601) (16.01);
- [live references and holds](retention.md#live-references-and-holds-1602) (16.02);
- [lossless packing](retention.md#lossless-packing-1603) (16.03);
- [explicit lossy derivatives](retention.md#explicit-lossy-derivatives-1604) (16.04);
- [payload deletion and metadata purge](retention.md#payload-deletion-and-metadata-purge-1605) (16.05);
- [maintenance plan and apply](retention.md#maintenance-plan-and-apply-1606) (16.06).

```sh
python3 -B tools/run_retention_gate_checks.py --output-dir /absolute/new/output
```

The runner shares the commit gate's `check()` (see the
[commit gate](commit-gate.md)). It first runs the selected modules against the
tested source copied outside the checkout. It then runs the same test bytes
against a wheel built from the extracted sdist and installed offline, with the
installed runtime identity verified. `report.json` keeps the exact Git
version, every command and log, the identities and the test inventories. The
build needs `setuptools>=77` in the interpreter that runs the tool.

## Rows

`tests/test_retention_gate.py` runs the sequence in one repository with real
Git, a wrapped commit and real processes. The policy has three stages:
lossless pack at 7 days, declared lossy derivatives at 30 days and payload
deletion at 180 days. The clock is injected only through `maintenance plan
--at`.

The first case is finalized with four kinds of evidence:

- a JUnit report and a review message, both carrying a secret canary;
- an integration log that is explicitly pinned;
- older captures of a log whose bytes a younger open case records again.

1. **Before the first stage**, the plan is empty.
2. **Lossless stage:** an apply process is killed after pack locators are
   published. Every original still reads exactly. The exact retry recovers
   the pack, the objects are packed and still `owned_original`, and both
   cases stay ready.
3. **Lossy stage:** the due derivative is listed under `derive_explicitly`
   and is never made implicitly. It is then derived explicitly with
   `retention derive`, without the canary.
4. **Deletion stage:** an apply process is killed after its tombstones. The
   exact retry finishes the deletion and publishes the receipt, and a further
   retry replays it. The canary is absent from every file and every
   decompressed pack member.
5. **Distinct facts:**
   - *Availability:* the report is `derivative_only`, the message is
     `deleted_by_policy`, and the pinned log and the shared blob stay
     `owned_original`.
   - *Original evidence:* the derivative is reported as `derivative` and is
     refused as original evidence.
   - *Historical clearance:* the first case's state, results, evidence rows
     and actions are unchanged.
   - *Present reuse eligibility:* `check` reports only the pinned gate as
     clear, and the open case stays ready.
6. **Releasing the pin** lets the deletion stage reach the audit log, while
   the shared blob survives. The state root's reachability check is clean
   after every stage.

The members' focused modules run in the same passes: `test_domain_retention`,
`test_retention_reads`, `test_retention_holds`, `test_storage_representations`,
`test_retention_derivatives`, `test_retention_deletion` and
`test_retention_maintenance`. So do the affected regressions:

- `test_evidence_inspection`, `test_evidence_lifetimes`,
  `test_evidence_references` and `test_evidence_capture`: captures and holds
  now take the collection guard, and tombstones govern availability;
- `test_hooks_rewrite_checkout`: hooks never import retention or maintenance
  code.

`test_storage_snapshots` imports repository tooling (`tools.checks`), which the
copied test tree does not carry, so it is not a gate module. Tombstone-aware
reachability is asserted in the gate scenario itself and in
`test_retention_maintenance`, and `test_storage_snapshots` runs in the full
suite.

## Boundaries

Only the platforms and Git versions recorded in the report were executed.
Retention changes how evidence is stored, never what was historically
cleared. A derivative never counts as original evidence. Nothing in hooks,
`status` or `holds` applies a stage.
