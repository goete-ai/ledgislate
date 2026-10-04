# Branch, integration and artifact candidates

Task 03.07 adds `adapters.git.integration`.

## Branch candidates

`capture_branch(id, path, ref)` captures the full tree of one source tip as a
`git.branch` candidate, with the ref, tip and tree in its context. Branch-level
checks bind to this subject, not to any integration of it.

## Integration candidates

`capture_integration(id, path, source, destination, mode)` captures a proposed
integration as a `git.integration` candidate. Its context records the source and
destination refs and tips, every merge base (`git merge-base --all`), the mode,
the proposed result tree and the parents the result would have. The modes are
different action outcomes:

- `merge`: the `git merge-tree --write-tree` result with two parents;
- `squash`: the same result tree with only the destination as parent;
- `fast-forward`: the source tree, allowed only when the destination is an
  ancestor of the source, otherwise a conflict.

`merge-tree` writes tree objects (refreshing the timestamps of ones that already
exist) but never touches refs, the index or the working tree. A conflicted merge leaves the inventory incomplete and names the
conflicted paths, so the result is unknown rather than guessed. Unrelated
histories are unsupported.

`integration_projection(candidate)` gives the inputs of an integration-bound
gate: result tree, mode, destination tip and merge bases. Evidence about the
source alone, or about an older destination, therefore goes stale when the
destination advances or the source moves.

## Artifact candidates

`capture_artifact(id, root, files, receipt=())` captures named files into owned
objects and returns an `artifact` candidate whose inventory is the immutable
manifest. A relation to a Git source exists only as an explicit receipt fact
(`built_from`, `builder`, `build_receipt`); nothing is inferred.
