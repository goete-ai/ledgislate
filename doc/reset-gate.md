# Reset sequence gate

G07.1 accepts the integration of tasks 07.01–07.05 through
`tests/test_reset_gate.py`. Every step runs as a real `python -m ledgislate`
process against a real repository.

**Some or all gates, with retained history.**

- A single-gate reset is previewed (0→1) and then applied against the
  preview's revision and policy. The old pass stays in history as
  `historical`, and the other gates keep their epochs.
- An all-gate reset is previewed with each gate's own epoch change and
  applied atomically.
- A ticket started before that reset can still finish, but its pass is
  recorded for its own epoch, never selected. The gate stays `missing`.

**Bulk.** One JSON request (`apply`) resets the diff review and records
fresh passes for all three gates with staged evidence. Its preview lists the
epoch change and the resulting readiness. It applies against the reviewed
fingerprint and replays on retry.

**Staleness is a different operation.** An integration-only edit is
explained by `impact` and recorded by `refresh`. Integration becomes
`stale`, unit stays current, no epoch changes, and no reset appears in
history.

**Competing action observation.** A reset published between a commit and
its observation makes the observation `observed-unqualified`, and it cannot
be finalized. The commit itself is untouched.

Focused evidence that still applies covers the remaining rows:

| Task | Covers |
|---|---|
| 07.01 | reset proposals and receipts |
| 07.02 | epochs and late-result barriers |
| 07.03 | propagation through dependencies |
| 07.04 | batch composition and anti-laundering |
| 07.05 | policy refresh, preparations and successor cases |
| 08.03 | CLI reset previews and retries |
