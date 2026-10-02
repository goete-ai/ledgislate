# Verification strategy

## Separate kinds of evidence

The delivered scaffold checks native Queuetie consistency, plan graph/crosswalk,
local document links, example request shapes and a small independent invalidation
reference model. It does **not** test a production ledger, real reset implementation,
Git qualification hooks, durable runtime recovery or claimed platform support.
All those owners remain pending in TASKS.md.

Production tests must distinguish pure model fixtures, real filesystem/process
integration, actual Git operations, installed distributions and real platform rows.
Passing one kind never substitutes silently for another.

## Core witnesses

W01: integration-only edit keeps unit current and stales integration.
W02: source/shared harness/lockfile changes stale both.
W03: added/deleted/renamed/type/mode/symlink changes are fully accounted for.
W04: unknown or incomplete inputs cannot pass required gates.
W05: targeted/all/pending reset increments exact epochs and preserves history.
W06: a run/import finishing after reset cannot clear the new epoch.
W07: consumes edges stale dependent conclusions without resetting unrelated checks.
W08: reset plus old-result import in one batch cannot launder clearance.
W09: invalid last batch operation publishes no earlier logical completion.
W10: stale preview/changed target population conflicts; exact retry converges once.
W11: actual Git success plus ledger failure never repeats Git.
W12: reset/action overlap without a valid ordering witness remains unqualified.
W13: rebase/squash/split mappings preserve lineage but do not imply applicability.
W14: retention stages preserve provenance; new pins prevent stale deletion.
W15: inspection remains read-only, nonexecuting and correct without watcher events.
W16: full input/graph semantics survive scale; resource refusal never becomes pass.

## Harness design

Use injected clock and ID sources for deterministic model tests. Build an independent
full-enumeration oracle rather than deriving expected answers from production
helpers. Retain fixture IDs, random seeds and complete expected outputs. Include
negative controls that intentionally weaken the invariant and must fail.

Use real isolated repositories and temporary state roots for integration. Cover
partial staging, worktrees, alternate indexes, actual modes and byte-safe paths.
Use process barriers around named publication points, not arbitrary sleeps. Test
abrupt termination before/after every sync/replacement/root switch, competing
recoverers and concurrent reset/result/prepare/GC paths.

Run permission-denial checks under an identity where they are meaningful, or
report that coverage unavailable. Validate positive controls for network/import/
write sentinels so environment instrumentation cannot silently defeat the test.
Keep every failed/interrupted attempt with its tested input manifest; do not combine
old passing modules into a new unchanged-source claim without an explicit
compatible-input accounting model.

## Test accounting and release

Capture discovered and executed case IDs, actual outcomes, commands, runtime/OS/Git
versions and input hashes. Zero tests, missing cases, truncated runs and drift are
nonpassing for required complete-suite rows. Genuine unsupported prerequisites
remain explicit release gaps, not universal skips masking defects.

Use focused tests during individual tasks and integrated witnesses at sequence
gates. Reuse still-applicable expensive evidence instead of demanding a broad
retest after unrelated edits, but prove that reuse through the declared input
contract. Required full product/platform rows are separate release obligations.

Build the wheel from a real extracted sdist; run outside the source tree without
PYTHONPATH leakage. Verify the final ZIP by fresh extraction and an external
checksum. Separate tracker-only final closure changes from production/test input
identity, then recheck the final artifact structure and tracker.

See [requirements](requirements.md), [implementation strategy](implementation-strategy.md)
and [performance](performance.md).
