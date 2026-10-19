# Release-acceptance gate (G19.1)

G19.1 accepts the integration of the acceptance sequence:

- [operation traces and the requirement crosswalk](testing.md#operation-traces-and-crosswalk-1901) (19.01);
- [end-to-end workflows](testing.md#end-to-end-workflow-checks-1902) and the
  executed [workflow guide](workflows.md) (19.02);
- the [Git mode matrix](testing.md#git-mode-matrix-checks-1903) (19.03);
- the [abrupt-death matrix](testing.md#abrupt-death-matrix-checks-1904) (19.04);
- the [documentation audit](testing.md#documentation-audit-1905) (19.05).

```sh
python3 -B tools/run_acceptance_gate_checks.py --output-dir /absolute/new/output
```

The runner shares the commit gate's `check()` (see the
[commit gate](commit-gate.md)). It runs the selected modules first against the
tested source copied outside the checkout. It then runs the same test bytes
against a wheel built from the extracted sdist and installed offline, with the
installed runtime identity verified. In the installed pass every command runs
the installed `ledgislate`. `report.json` keeps the exact Git version, every
command and log, the identities and the test inventories. The build needs
`setuptools>=77` in the interpreter that runs the tool.

## The acceptance sequence

`tests/test_acceptance_gate.py` tells one story in one repository and state
root, with real `ledgislate` processes and scripts that import only
`ledgislate.api.v1`:

1. **Qualification and invalidation.** Message, file and directory evidence
   make the case ready. An integration-only edit keeps unit (`impact`, then
   `refresh`). A reset's late result stays historical.
2. **Scripting.** One requalifying batch built through the Python API is
   previewed and applied through the JSON CLI, then replayed through the API
   with the same fingerprint.
3. **Git and lineage.** A wrapped commit is finalized once. With hooks
   installed, an amend prepared with `action prepare` is made by plain Git and
   finalized by `post-commit`. Lineage relates the commits, and the original
   receipt is unchanged.
4. **Evidence and maintenance.** `maintenance apply` deletes payloads of the
   finalized cases, history keeps every recorded fact, and `verify --payloads`
   passes. A backup restored to a new root verifies too.

The members' product modules run in the same source and installed passes:
`test_end_to_end_workflows`, `test_operation_traces`, `test_git_mode_matrix`,
`test_scripting_equivalence` and `test_cli_recording`. Three things run
outside these passes:

- `test_documentation_audit` and `test_requirement_crosswalk` read the source
  tree itself (documents, parsers, the requirement crosswalk) and run from
  source;
- the abrupt-death matrix (`test_fault_matrix`) keeps its own retained
  outcomes for the unchanged product code;
- `test_git_mode_matrix` also runs once per available Git executable through
  `LEDGISLATE_MATRIX_GIT`.

## Outstanding release-platform rows

These remain blockers for the release tasks (sequence 20), not passes:

- Only macOS (arm64) and Linux (Ubuntu aarch64) have been executed, with Git
  2.54.0, Apple Git 2.50.1 and Git 2.43.0. No other operating system, CPU
  architecture or Git version is claimed.
- Execution capture (`run`) is Linux-only. Elsewhere it reports
  `unsupported_capability`.
- The Node.js copied example ran on macOS only, because Node.js is absent on
  the Linux machines.
- Requirement R35, real end-to-end, platform and exact-artifact acceptance,
  is owned by the release tasks and claims no witness.
