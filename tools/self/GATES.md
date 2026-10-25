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

## Profile run — Retain one development run's evidence (27.06)

<!-- profile: {"id":"run","action":"evidence.retain","gates":["run/summary","run/captures"]} -->

- [ ] **run/summary — Summarize the run**

<!-- gate: {"id":"run/summary","required":true,"inputs":{"mode":"candidate"},"evidence":{"accept":["message","file"]},"retention":"summary"} -->

What ran, against which source, and its outcome. Kept longer than the captures.

- [ ] **run/captures — Keep the run's bulky output**

<!-- gate: {"id":"run/captures","required":false,"inputs":{"mode":"candidate"},"evidence":{"accept":["file","directory"]},"retention":"bulky"} -->

Reports, traces and harness directories, disposable once the run has aged.
