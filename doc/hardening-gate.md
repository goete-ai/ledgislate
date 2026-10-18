# Hardening gate (G18.1)

G18.1 accepts the integration of the hardening sequence:

- the [hostile input audit](security.md#hostile-input-audit-1801) (18.01);
- [measured storage, projection and query work](performance.md#measured-work-1802) (18.02);
- [locks, ordering and the wait policy](storage-and-recovery.md#locks-ordering-and-wait-policy-1803) (18.03);
- [pure inspection](security.md#pure-inspection-1804) (18.04).

```sh
python3 -B tools/run_hardening_gate_checks.py --output-dir /absolute/new/output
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

`tests/test_hardening_gate.py` runs every workflow as a separate `ledgislate`
process against one repository and state root with a recorded case.

1. **Optimized decisions equal reference oracles.** After a reset, file,
   directory and repeated message results, `check` (ready and every gate's
   outcome, applicability, satisfaction and reasons) equals a fresh full
   model that inspects every capture with no cache. Evidence pages (limited,
   offset and whole) equal the full evidence model. This holds again after a
   superseded capture is deleted (still ready) and after a clearing capture
   is deleted (no longer ready). `verify --payloads` passes.
2. **Concurrency.** Six `done` processes on three gates race `check`,
   `status`, `history` and `verify` under a 60-second writer wait.
   - Every writer publishes, and every retry of the same request replays it.
   - `verify` reports a live writer's intent as in flight, never as an
     interruption.
   - The final state verifies with payloads and equals the oracle.
3. **Hostile inputs.** These fail typed, with no traceback, before
   publication, and leave the state root unchanged entry by entry:
   - a 200,000-deep JSON rule-case file;
   - malformed rule-case shapes;
   - a 100,000-deep `--commit-args`;
   - a missing evidence file.

   Escape and bell characters in a recorded message never reach the human
   `evidence` or `history` output.
4. **Pure inspection.** `status`, `check`, `impact`, `history`, `evidence`,
   `cases`, `verify`, `diagnose`, `rules test`, help and completion run under
   the [18.04 sentinels](testing.md#pure-inspection-checks-1804).
   - Positive controls come first: a write is recorded, and plain
     `git status` runs the repository's configured fsmonitor.
   - Inspection then writes nothing, opens no socket, spawns only read-only
     Git plumbing (help and completion spawn nothing), loads no provider, and
     runs no repository program.
   - The state root, `.git` and the tree are unchanged.
5. **Unsupported environments stay visible.** `run` on a started ticket
   behaves differently by platform:
   - On Linux, the real process is recorded.
   - Elsewhere, it is refused as `unsupported_capability`, with the refusal
     retained. No execution or result is recorded, no destination is
     created, and `check` is unchanged.

   Neither outcome is reported as the other.

The members' focused modules run in the same passes: `test_hostile_inputs`,
`test_storage_performance`, `test_lock_ordering` and `test_pure_reads`. So do
the affected regressions:

- `test_storage_integrity` and `test_storage_repair`, for the in-flight
  classification below;
- `test_cli_inspection` and `test_cli_recording`, for read-only context
  resolution.

`test_candidate_invocation`, which covers the 18.04 `exact_config` change,
needs a repository checkout and runs in the full suite.

## Defect found by the gate

A `verify` racing an ordinary `done` reported the writer's pending intent as
a failed integrity check (`ok: false`, exit 1), and `diagnose` would have
offered `recover` for it. Both now probe the writer lock without waiting.
Intents held by a live writer are reported as `in_flight` and
`publication_in_flight`; only an intent with no live writer is an interrupted
publication. See
[storage and recovery](storage-and-recovery.md#locks-ordering-and-wait-policy-1803).

## Boundaries

Only the platforms and Git versions recorded in the report were executed.
Execution capture is supported on Linux only. Elsewhere it stays visibly
unsupported, and no other platform is claimed. The oracle comparisons are
exact equality on the tested shapes; they are not a proof for every history.
Inspection sentinels observe Python-level operations, and Git children
through allowlisted plumbing, file listings and execution sentinels.
