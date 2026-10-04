# Invalidation sequence gate

G06.1 accepts the integration of tasks 06.01–06.07 through
`tests/test_invalidation_gate.py`. Every one of the 40 cases in
`spec/invalidation-cases.json` is materialized as real files in a real Git
repository — contents, executable modes and symbolic links — and captured twice:
from the index (staged capture) and from the working tree (workspace capture).
Production code then computes the inventory diff, classifies coverage under the
case's policy, builds before and after projections for each gate, and evaluates
the resulting qualification with the shared evaluator. The fixture's
independently authored expected states are the oracle, for all 80 runs. For
the incomplete-inventory case the after state really is incomplete: a blob is
removed from the object store and the file made unreadable. On every captured
inventory the indexed projection is also compared with the reference
projection.

No watcher or hook is involved: each evaluation reads the captures it is given.

The gate found that coverage classification treated a path that is both
declared and classified irrelevant as an error. Case I39 states that an
irrelevant classification must not suppress a relevant match; classification
now keeps such a path as a declared input and reports the overlap.
