# Candidate sequence gate

G03.1 accepts the integration of tasks 03.01–03.07 through
`tests/test_candidate_gate.py`, run against a real repository with a linked
worktree, partially staged edits and untracked files. It registers one
repository with two worktrees, captures all six candidate kinds through their
adapters (the staged commit through the adapter registry), checks that each is
distinct by kind, content and context and that staged and on-disk bytes
differ, materializes the staged and snapshot workspace candidates with exactly
their captured bytes, and confirms that the repository listing never changes.
Unsupported cases stay visible: an observed file set cannot be materialized and
a kind with no registered adapter is refused.

A branch and a fast-forwardable merge can have identical trees; they remain
different candidates because kind and integration context are part of what a
gate binds (see [integration candidates](integration-candidates.md)).
