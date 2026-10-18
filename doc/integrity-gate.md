# Integrity and local maintenance gate (G17.1)

G17.1 accepts the integration of the maintenance sequence:

- [integrity checking](storage-and-recovery.md#integrity-checking-1701) (17.01);
- [diagnosis, recovery and rebuild](storage-and-recovery.md#diagnosis-recovery-and-rebuild-1702) (17.02);
- [portable export and import](storage-and-recovery.md#portable-export-and-import-1703) (17.03);
- [backups, restore and rebinding](storage-and-recovery.md#backups-restore-and-rebinding-1704)
  and [disaster recovery](operations.md#backups-and-disaster-recovery-1704) (17.04).

```sh
python3 -B tools/run_integrity_gate_checks.py --output-dir /absolute/new/output
```

The runner shares the commit gate's `check()` (see the
[commit gate](commit-gate.md)). It first runs the selected modules against the
tested source copied outside the checkout. It then runs the same test bytes
against a wheel built from the extracted sdist and installed offline, with the
installed runtime identity verified. In the installed pass, every gate command
runs the installed `ledgislate`. `report.json` keeps the exact Git version,
every command and log, the identities and the test inventories. The build
needs `setuptools>=77` in the interpreter that runs the tool.

## Rows

`tests/test_integrity_gate.py` runs every workflow as a separate `ledgislate`
process. It uses one repository and one state root with message, file and
directory evidence, a reset barrier and a prepared action.

1. **Inspection:** `verify --payloads` passes. `diagnose` lists only the
   unsettled action, and neither command changes a byte.
2. **Backup and restore:** a backup, a restore to a new path and an explicit
   `rebind`.
   - Path resolution is refused until the rebind.
   - Epochs and reset barriers are identical.
   - The stale preparation is cancelled.
   - The restored root verifies.
3. **Export and import:** full and metadata-only exports, each imported into
   a fresh state root. Both verify, and the metadata-only import reports its
   payloads as declared absent.
4. **Corrupted and incomplete controls:**
   - A damaged payload: `verify` and `diagnose --payloads` detect it, `backup`
     refuses and leaves no partial copy, and `rebuild` claims no repair.
   - A missing capture record is detected.
   - A truncated archive is refused, and the destination is unchanged.
   - A backup missing an object, and a live directory copy, are refused as
     restores.
   - An interrupted publication is diagnosed as recognized and rolled forward
     by `recover`, and the result verifies.
5. **No invented proof:** in every resulting state root, results and evidence
   are exactly the source's, no execution is recorded, and the source is
   untouched. No workflow ran a check.

The members' focused modules run in the same passes: `test_storage_integrity`,
`test_storage_repair`, `test_portable_records` and `test_storage_backups`. So
do the affected regressions:

- `test_evidence_lifetimes`, for the `reclaim` fix;
- `test_retention_maintenance` and `test_retention_deletion`, for import and
  tombstone handling;
- `test_cli_inspection` and `test_cli_recording`, for imported provenance and
  read-only case resolution.

`test_storage_recovery`, `test_storage_versions` and `test_self_hosting` import
repository tooling that the copied test tree does not carry. They run in the
full suite.

## Boundaries

Only the platforms and Git versions recorded in the report were executed.
Integrity checks, diagnosis and recovery never execute checks or create
results. Imported results stay imported, and restored preparations are not
permission.
