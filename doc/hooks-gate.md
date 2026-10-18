# Optional hooks sequence gate (G14.1)

G14.1 accepts the integration of the optional hooks sequence:

- [installing and removing owned hooks](hooks.md#installing-and-removing-owned-hooks-1401) (14.01);
- [pre-commit candidate checks](hooks.md#pre-commit-candidate-checks-1402) (14.02);
- [post-commit observation and recovery spools](hooks.md#post-commit-observation-and-recovery-spools-1403) (14.03);
- [merge hooks with mode-specific semantics](hooks.md#merge-hooks-with-mode-specific-semantics-1404) (14.04);
- [reference-transaction verification](hooks.md#reference-transaction-verification-1405) (14.05);
- [checkout and rewrite observations](hooks.md#checkout-and-rewrite-observations-1406) (14.06).

```sh
python3 -B tools/run_hooks_gate_checks.py --output-dir /absolute/new/output
```

The runner shares the commit gate's `check()` (see the
[commit gate](commit-gate.md)). It first runs the selected modules against the
tested source copied outside the checkout. It then runs the same test bytes
against a wheel built from the extracted sdist and installed offline, with the
installed runtime identity verified. In the installed pass the forwarders run
the installed interpreter and runtime. `report.json` keeps the exact Git
version, every command and log, the identities and the test inventories. The
build needs `setuptools>=77` in the interpreter that runs the tool.

## Rows

`tests/test_hooks_gate.py` runs the sequence in one repository with real Git
and real processes:

- **install:** beside a person's own `pre-push` and `commit-msg`. A request
  that names the existing `commit-msg` is refused whole, with composition
  instructions. Then all seven forwarders are installed.
- **pre fault:** an index change after qualification is refused before the
  commit (`candidate_changed`).
- **use:** a wrapped commit is checked by `pre-commit`, then at the ref update
  by `reference-transaction`, then finalized by `post-commit`. The record
  equals the wrapper receipt.
- **ref fault:** a rogue `update-ref` that inherits a prepared action's token
  is refused, and the branch stays put.
- **post fault and lock ordering:** a plain commit of a prepared action, made
  while another process holds the ledger writer lock, completes. Post-commit
  accounting spools, and `hooks replay` finalizes it.
- **lineage and hints:** an amend is recorded as lineage and a checkout as a
  hint, with evidence unchanged.
- **coverage:** `hooks status` claims only owned, unchanged hooks (an edited
  one is not claimed). It lists the uncovered paths and the spool counts.
- **uninstall:** only unchanged owned files are removed. The edited hook, the
  user's hooks and the local Git configuration remain, and later commits are
  no longer accounted for.

A merge row runs a wrapped automatic merge with all forwarders installed. It
is checked by `pre-merge-commit` and at the ref update, and finalized by
`post-merge`.

The members' focused modules run in the same passes:

- `test_hooks_install`;
- `test_hooks_pre_commit`;
- `test_hooks_post_commit`;
- `test_hooks_merge`;
- `test_hooks_reference_transaction`;
- `test_hooks_rewrite_checkout`.

So do the affected regressions: `test_git_commit_wrapper`,
`test_git_commit_races`, `test_merge_wrapper` and `test_rewrite_import`.

## Boundaries

Only the platforms and Git versions recorded in the report were executed.
Coverage is cooperative. `--no-verify`, hooks disabled by configuration, other
tools and other clones are outside it, and `hooks status` says so. Reusing
results across rewrites (15.03) and lineage reconciliation and views (15.04)
are not claimed.
