# Rewrite lineage sequence gate (G15.1)

G15.1 accepts the integration of the rewrite lineage sequence:

- [rewrite relations and events](lineage.md#rewrite-relations-and-events-1501) (15.01);
- [importing native and explicit mappings](lineage.md#importing-native-and-explicit-mappings-1502) (15.02);
- [reevaluating results across rewritten objects](lineage.md#reevaluating-results-across-rewritten-objects-1503) (15.03);
- [reconciliation and lineage views](lineage.md#reconciliation-and-lineage-views-1504) (15.04).

```sh
python3 -B tools/run_lineage_gate_checks.py --output-dir /absolute/new/output
```

The runner shares the commit gate's `check()` (see the
[commit gate](commit-gate.md)). It first runs the selected modules against the
tested source copied outside the checkout. It then runs the same test bytes
against a wheel built from the extracted sdist and installed offline, with the
installed runtime identity verified. `report.json` keeps the exact Git
version, every command and log, the identities and the test inventories. The
build needs `setuptools>=77` in the interpreter that runs the tool.

## Rows

`tests/test_lineage_gate.py` runs the sequence in one repository with real Git,
real processes and the owned `post-rewrite` and `post-checkout` forwarders.
After every reuse, `check` confirms two things. The gates reported as reused
are exactly the gates now ready. Every other gate is listed for
requalification.

1. A branch case is qualified across four gates: content, whole tree,
   `parents` and `message`.
2. **Amend:** the hook records Git's `amend` mapping. Reuse into the amended
   commit's case keeps the content, tree and parent passes. The message gate
   is requalified, and then the case is ready.
3. **Rebase onto a changed base:** the hook records Git's `rebase` mapping.
   Reuse from the amended case keeps only the content and message passes. A
   reuse from the original case resolves through the transitive lineage.
4. **Split and drop:** explicit files supply them. The split is verified,
   and the drop of a missing object stays `unknown`. Reuse into one split part
   requires explicit coverage and stays honest.
5. **Retained history:** after a branch rename, the lineage view shows the
   whole chain from the original commit, labels moved, the original commit
   orphaned, and its case still attached. `rewrite reconcile` verifies every
   relation except the dropped claim. The original case's receipts are
   unchanged.

The members' focused modules run in the same passes: `test_domain_lineage`,
`test_rewrite_import`, `test_rewrite_reuse` and `test_rewrite_reconcile`. So do
the affected regressions: `test_hooks_rewrite_checkout` (the owned forwarder),
and `test_integration_cases`, `test_candidate_integration` and
`test_merge_gate` (branch candidates gained `parents` and `message` context).

## Boundaries

Only the platforms and Git versions recorded in the report were executed.
Lineage records relations; it never clears a check by itself. Reflog hints are
recorded only on explicit `--apply`, as claimed relations.
