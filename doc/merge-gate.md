# Branch and merge sequence gate (G13.1)

G13.1 accepts the integration of the branch and merge sequence:

- [branch and integration cases](integration-candidates.md#branch-and-integration-cases-1301) (13.01);
- [proposed merge results](integration-candidates.md#proposed-merge-results-1302) (13.02);
- the [wrapped merge with conflict resume](merge-wrapper.md) (13.03);
- [fast-forward, squash and no action](merge-wrapper.md#fast-forward-squash-and-no-action-1304) (13.04);
- [merge-context requalification](integration-candidates.md#requalifying-merge-context-changes-1305) (13.05).

```sh
python3 -B tools/run_merge_gate_checks.py --output-dir /absolute/new/output
```

The runner shares the commit gate's `check()` (see the
[commit gate](commit-gate.md)). It first runs the selected modules against the
tested source copied outside the checkout. It then runs the same test bytes
against a wheel built from the extracted sdist and installed offline, with the
installed runtime identity verified. `report.json` keeps the exact Git version,
every command and log, the identities and the test inventories.

## Rows

`tests/test_merge_gate.py` runs a real `ledgislate git merge` process per
outcome in a fresh repository. Each row checks the final objects and refs, the
separate accounting (action kind and state, handoffs, and no consumption by a
stopped merge or staged squash) and the evidence binding (the action uses
exactly the currently clearing results):

- **merge commit:** a `git.merge` with both parents and the qualified tree;
- **conflict resume:** handoff, resolution, requalification and `--continue`
  on one action, with the handoff `completed`;
- **fast-forward:** `git.fast_forward` with ref old/new and no new object;
- **squash:** non-consuming staging, then a single-parent `git.squash` commit;
- **no-op:** `no_action` with nothing prepared, recorded or moved.

A sequence row runs these steps in order:

1. a branch case;
2. an explicit `link` of a unit result;
3. integration-only gates qualified in the integration case;
4. destination drift, which stales only the context and candidate gates;
5. refusal until requalification;
6. the merge, which uses the linked evidence;
7. a check that the branch case is unchanged.

The members' focused modules run in the same passes: `test_integration_cases`,
`test_candidate_integration`, `test_integration_results`, `test_merge_wrapper`,
`test_ff_squash` and `test_merge_requalification`.

## Boundaries

Only the platforms and Git versions recorded in the report were executed. The
private-run row in `test_integration_results` needs Linux execution capture,
so a macOS report shows exactly that row failing. Hook installation
(sequence 14) and rewrite lineage (sequence 15) are not claimed.
