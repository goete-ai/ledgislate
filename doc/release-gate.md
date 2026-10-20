# Release gate (G20.1)

The release gate accepts the complete verified release only after every member
of the release sequence is complete and the exact delivered artifact works on
every claimed platform. It adds no runtime behaviour. It runs the members'
tools as one procedure and keeps their actual outcomes.

## Members

- [Runtime and platform matrix](platform-matrix.md) (20.01): the claimed rows
  and every unexecuted row.
- [Release build](release-build.md) (20.02): source ZIP, sdist and wheel from
  frozen inputs, with an offline installation and complete suites.
- [Delivered-archive verification](archive-verification.md) (20.03): the
  external checksum, member safety, the source-versus-tracker difference report
  and fresh-extraction checks.
- [Operational handoff](handoff.md) (20.04): operator commands and the closure
  audit.

## Procedure

1. **Production inputs are final.** No runtime, test, documentation, tool or
   configuration change follows this step.
2. **Tested build.** `tools/build_release.py` (complete) on the minimum
   supported interpreter. Its report must pass. Its `inputs.json` and frozen
   bytes are the tested-input manifest.
3. **Tracker-only closure.** Queuetie notes only; no production input changes.
4. **Delivered archive.** `tools/build_release.py --archive-only` from the
   checkout. Its SHA-256 is recorded outside the archive.
5. **Every claimed row.** `tools/verify_archive.py --complete` with that ZIP
   and the tested `inputs.json`, run on each row the
   [platform matrix](platform-matrix.md) claims, with that row's interpreter.
   Each run checks the checksum, member safety and the difference report (no
   production difference; tracker records only). It then extracts the archive
   afresh and runs Queuetie's strict generated check, the architecture check
   and the artifact-sensitive modules. It builds a wheel from the extraction,
   installs it offline, smoke-tests it, and runs the whole suite from the
   extraction against that installation. On macOS, the only allowed
   nonpassing cases are skips of capabilities the host itself refuses, which
   the matrix declares (execution capture and non-UTF-8 names).
6. **Closure audit.** `tools/audit_closure.py` with the strict check, every
   sequence and gate, and every completion record. The comparison of the
   delivered and tested manifests must list only tracker records.

A failed attempt is kept and rerun on the same inputs or explained; it is
never replaced by an inferred result. An unexecuted row stays a blocker for
any release that claims it. Every row outside the platform matrix's executed
rows stays unclaimed.

## Reuse

The runtime package is unchanged since the platform rows of 20.01. Those
rows' full-suite results for each interpreter and Git version still apply to
the runtime. The gate itself re-executes the complete suite from the exact
delivered archive on each claimed row.

## Results

Each run's raw report, logs and journals are kept in Ledgislate's external
evidence store under `G20.1`. The summary is in the gate's Queuetie
completion record. Neither is written back into this document: a written
result would change the production inputs the gate verified.
