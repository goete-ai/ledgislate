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

## Branch and integration cases (13.01)

Since adapter version 2, ref names are provenance labels, not identity:

- **Branch identity.** A branch candidate's context is `source_tip` and `tree`.
  Since adapter version 4 (15.03) it also holds the tip's `parents` and
  `message` identity, so gates may declare them.
- **Integration identity.** An integration's context is `mode`,
  `strategy_options`, both tips, every merge base, `result_tree` and
  `result_parents`.
- **Strategy options.** The closed `-X` grammar accepts `ours`, `theirs`,
  `ignore-space-change`, `ignore-all-space`, `ignore-space-at-eol`,
  `ignore-cr-at-eol`, `no-renames`, `find-renames[=N]`, `rename-threshold=N`
  and `diff-algorithm=myers|minimal|patience|histogram`. These are passed to
  `merge-tree`. `renormalize`, `subtree` and unknown options are refused, and
  a fast-forward takes none.

Open cases with `begin --repository ABS --profile P` plus one of:

- `--branch REF` for a branch case;
- `--integrate SOURCE --into DESTINATION [--mode merge|squash|fast-forward]
  [--strategy-option X]...` for an integration case.

Such a case belongs to the repository's worktree/index context but never
becomes its selected commit case; name it with `--qualification`. `refresh`
finds the subject again through the recorded labels, mode and options unless
new ones are given.

- **Rename.** After a rename, refreshing with the new name records nothing,
  because the subject is unchanged.
- **Deleted label.** A deleted label must be named explicitly. The case, its
  results and its history are unaffected.
- **Tip movement.** A moved source or destination tip changes the candidate
  context, so gates whose inputs changed become stale.

An integration-bound gate names the context keys it certifies, for example
`"context":["destination_tip","merge_bases","mode","strategy_options"]`. A
branch case lacks those values, so a pass recorded there is never current.

Source evidence enters an integration case only through `link --qualification
INTEGRATION --from SOURCE --gate G`. The link records the source's currently
clearing pass as a new result in the target, with its original candidate,
projection, contract, evidence and provenance. It also stores a durable link
record (`history --kind link`). It is refused when:

- the source result does not clear the gate now;
- the contracts differ;
- the result consumed results of its own case;
- the target gate was reset (old evidence cannot clear a reset epoch);
- the result is not current for the target's own projection, for example a
  whole-candidate review of a branch tree that the destination changed.

A linked declared-input result therefore stays current exactly while the
integration result keeps its inputs, and goes stale when the destination
changes them. Merge actions and their wrappers are later members.

## Proposed merge results (13.02)

Since adapter version 3, `merge-tree` runs with system and global
configuration disabled and every result-affecting merge setting fixed:

- `diff.renames=true`
- `merge.renames=true`
- `merge.directoryRenames=conflict`
- `merge.renameLimit=7000`
- `merge.renormalize=false`
- `merge.conflictStyle=merge`

These are recorded in context as `merge_config`, so repository configuration
cannot change a proposed result.

The following fail explicitly, and nothing is fetched or guessed:

- a repository configuring custom `merge.*.driver` programs, which would run
  external code;
- several merge bases (criss-cross), unless one is chosen with
  `--merge-base COMMIT`, which must be one of them and is recorded as
  `merge_base` and reused by refresh;
- missing objects;
- an option this Git cannot apply.

A durable capture retains every blob of a complete branch or integration
result in the ledger object store (`owned_git_blobs`), after checking its Git
identity. Generation publication references those objects. Materialization and
private `run` rebuild exactly that tree without the source checkout, and the
receipt manifest is the tested tree. A conflicted merge stays incomplete:

- nothing is retained;
- materialization refuses it;
- gate projections are incomplete, so no result can be current;
- no conflict is resolved, applied or written into the checkout.

Capturing a conflict resolution belongs to the [merge workflow](merge-wrapper.md)
(13.03): `refresh --resolution` records the staged tree as a complete result
with context `resolution=index`.
`impact` and `action verify` capture without retaining anything.

## Requalifying merge-context changes (13.05)

Refreshing an integration case reuses exactly the gates whose projections are
unchanged. The two kinds of gate can diverge:

- **Content-only gates** (declared sets or the whole proposed tree) follow the
  result tree.
- **Action-context gates** follow the context keys they name:
  `destination_tip`, `merge_bases`, `mode`, `strategy_options` and so on.

For example, an empty destination commit gives a byte-identical result tree
with new parents. It keeps content-only clearance and stales every gate bound
to the destination tip.

Two things never preserve integration clearance:

- **A patch correspondence.** The same patch cherry-picked onto a new base is
  a new source tip, even when the result tree is identical.
- **A branch label.** A deleted label must be named again, and a reused name
  that points elsewhere is a different source.

Older candidates, their contexts and every result stay in `history`.

`impact` explains a moved destination, source or strategy per gate:
`retained`, `stale` or `unknown`, with changed inputs such as `path:…`,
`candidate` or `context:destination_tip`. Before this task `impact` omitted
context values, so every context-bound gate was reported `unknown`; it now
compares them.

A merge performed elsewhere, such as on a hosting service, is not a local
action. It can only be recorded as an explicit imported observation:

```sh
ledgislate action observe --qualification Q --repository /abs/repo --action A \
  --commit OID --ref refs/remotes/origin/main --imported-from host:pr-7
```

The commit is still verified locally against the prepared candidate (tree,
parents, metadata), on the named ref. The observation outcome is labelled
`imported(SOURCE)`, and action results show `observation: imported`. A
finalization records `observation: imported`, `imported_from` and
`local_enforcement: none`. `--ref` is refused without `--imported-from`, so a
local observation can never silently inspect another ref. A hosted merge of
other content is `observed-unqualified`.

## Artifact candidates

`capture_artifact(id, root, files, receipt=())` captures named files into owned
objects and returns an `artifact` candidate whose inventory is the immutable
manifest. A relation to a Git source exists only as an explicit receipt fact
(`built_from`, `builder`, `build_receipt`); nothing is inferred.
