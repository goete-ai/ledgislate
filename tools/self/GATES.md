# Ledgislate self-qualification gates

Used with the evidence store at ~/.local/state/ledgislate/self (task 21.01).

## Profile task — Qualify one Queuetie task's change

<!-- profile: {"id":"task","action":"queuetie.done","gates":["tests/focused","review/completion"]} -->

- [ ] **tests/focused — Run the task's focused harness rows**

<!-- gate: {"id":"tests/focused","required":true,"inputs":{"mode":"candidate"},"evidence":{"accept":["directory"]}} -->

The retained harness report for the staged change, with every expected test passing.

- [ ] **review/completion — Write the completion record**

<!-- gate: {"id":"review/completion","required":true,"inputs":{"mode":"candidate"},"evidence":{"accept":["message","file"]}} -->

A completion message that states what was run, its outcomes and its limits.
