# Selective automatic invalidation

## The required witness

A qualification has cleared `test/unit` and `test/integration`. Both depend on
shared production source and test support. Each additionally depends on its own
test directory. A change only to `test/integration/test_sync.py` must leave unit
clearance current and make integration clearance stale. A change to a shared
fixture or source file must invalidate both. A new unclassified configuration
file must not silently preserve either.

This behavior follows a **declared closed input contract**, not the heuristic that
anything under a directory named integration can never affect unit tests. When
unit tests import integration fixtures, that dependency must appear in the unit
input set. The tool exposes the declaration and can test it, but does not prove
semantic independence from names alone.

Task 06.01 provides the [selector grammar](rule-language.md) and task 06.02
provides typed changes: `domain.changes.diff(before, after)` compares two
inventories by presence, type, mode and identity and reports `added`,
`deleted`, `modified`, `type_changed` and `mode_changed` paths. A rename is a
deletion plus an addition, so both paths count for invalidation; a byte-equal
rename is only annotated (`rename_of`) for explanations, and a copy is an
addition. If either inventory is incomplete, the diff is incomplete and names
the reasons instead of reporting no changes. Compare each result's own baseline
inventory with the current one.

Task 06.03 adds `domain.fingerprints.project`, which computes a gate's input
projection from a candidate inventory and its input contract: the contract
revision; for declared mode, every path selected by the gate's sets and the
global sets with its type, mode and identity, each set's member population (so
a file appearing under an empty glob changes the projection) and an explicit
absence entry for each missing declared literal; for whole-candidate mode, the
candidate content identity; each named context or artifact value; and each
consumed result with its epoch. Unselected paths are not inputs, so editing
them leaves a declared-input gate's projection unchanged even though the
candidate identity changes. Modification times are never inputs. A missing
context value or an incomplete inventory makes the projection incomplete.
`ProjectionCache` reuses a projection only for exactly identical inputs.

Task 06.04 adds `domain.coverage`. `parse_input_policy` admits the `[inputs]`,
`[input_sets.*]` and `[[coverage.irrelevant]]` sections of a parsed
`ledgislate.toml` strictly: unknown tables and keys, undefined global sets,
invalid selectors and irrelevant entries without a written reason are refused.
`classify(diff, policy, gates)` labels every changed path as known (with the
sets that declare it), irrelevant (with its reason) or unknown, and reports each
gate as `affected`, `unaffected` or `unknown`. Global sets affect every
declared-input gate regardless of local exclusions. Unknown paths, or an
incomplete diff, make every required gate unknown under the default
`invalidate-required` fallback, or every gate under `invalidate-all`; they are
never silently unaffected. A path both declared and classified irrelevant
remains a declared input (irrelevance never suppresses a relevant match) and
is reported in `overlapping`. `rule_identities()` gives each set a rule identity that also
covers the globals, fallback and irrelevant classifications, so passing them as
input-rule facts to [policy capture](policy-revisions.md) makes any change a
policy revision.

Task 06.05 adds `services.invalidation.refresh_with_policy`. It computes every
runtime gate's projection of the new candidate from its frozen input contract,
the input policy and its currently selected consumed results, classifies the
changes since the case's previous candidate, records unknown paths as unknown
inputs of the new candidate, and advances the case. Selected results are
carried unchanged with their original candidate IDs; each stays current exactly
when its own captured inputs still match. In the required witness an
integration-only edit stales integration and keeps unit current, a shared
source or fixture edit stales both, an unclassified root file makes the
required gates unknown, an irrelevant docs edit changes neither test gate, and
an exact revert restores applicability.

**Unclassified paths are inputs (19.01).** The default fallback,
`unknown_changes = "invalidate-required"`, makes every path the policy
classifies nowhere an input of every required declared-input gate.
`invalidate-all` extends this to every declared-input gate. Projections record
these paths as `unclassified:` entries, beside the gate's own sets.

- A result recorded without such a path, or with different bytes for it, is
  `unknown` while only those entries differ, and `stale` when its own inputs
  differ too.
- The candidate's `unknown_inputs`, from the last refresh's diff, still marks
  every required gate `unknown` at that refresh.

Previously, a second refresh that changed nothing cleared `unknown_inputs`. Results
recorded before the unclassified file then became current again, as did a
result from a ticket started on an earlier candidate. An operation trace found
this. Classifying the path, re-recording the results with the path as it is
(then refreshing), or exactly reverting it are the ways back to current.
`impact` reports the differing unclassified paths for each result's own inputs.

Task 06.06 adds `services.impact`. `explain(book, case_id, observed, policy)`
compares each selected result's own captured inputs with the gate's inputs for
an observed candidate and reports the decision (`retained`, `stale`, `unknown`
or `missing`), the changed input keys (paths decoded for display), the changed
paths matched by the gate's sets, unclassified paths and changed consumed
prerequisites, with a one-line `text()` such as "test/unit: retained; none of
its declared inputs changed". `preview` returns the decisions only. Neither
records a refresh or reset, so any command can evaluate the current disk state
with no watcher or hook; `refresh_with_policy` is the explicit durable
transition. `rule_test(policy, gates, cases)` runs before/after inventory
fixtures against independently written per-gate expectations and reports every
mismatch.

Task 06.07 adds `domain.impact_index`. `SetIndex.build` matches every inventory
path against every input set once, so projecting many gates costs one index
plus per-gate assembly, and `project_indexed` shares identical projections
through a cache keyed by all of their inputs; it equals `fingerprints.project`,
which stays the reference. `affected(graph, changed)` walks only the consumes
edges downstream of changed gates. No count limit is used as a correctness
shortcut. A `Budget` may bound work: an exhausted index yields incomplete
projections and an exhausted traversal reports `exhausted` with every gate
affected, never a smaller set.

Since 30.02 the production service, `services.invalidation.gate_projections`,
projects every gate through one `SetIndex` built per call from the candidate's
inventory and the admitted input policy, and computes the candidate's digest
once (`Inventory.content_id` is kept on the immutable value). Normalized
identities (24.02) and per-gate exclusions are applied by the indexed path
too; gates with identical inputs share their exclusion filtering. No index or
projection is cached across calls. The same change corrected `project_indexed`
for global sets: a global set adds every path it includes, its own
exclusions notwithstanding, as `selectors.select` always did.

## Input sets and coverage

A profile declares named sets such as source, shared harness/configuration, unit
tests and integration tests. A declared-input gate includes every set it depends
on plus profile-global inputs. Named non-file values cover platform, toolchain,
runner flags, artifact digests and relevant external versions. Action-sensitive
gates add parents, source/destination tips, strategy or message identity.

Every changed path is classified against named declared sets or an explicit
irrelevant class with a reason. A whole-candidate review gate matches everything
for its own applicability, but **does not classify every path as understood for
other gates**. Otherwise its broad match would defeat unknown-change safeguards.
Unclassified changes trigger `unknown_changes = "invalidate-required"` by default.
They may leave optional gates visibly unknown; they never establish readiness for
a required gate.

An irrelevant classification controls coverage only. It does not override a gate
whose own input selector matches the path, and cannot suppress global inputs.
A gate's own [exclusions](rule-language.md#per-gate-exclusions-2401) (24.01)
classify otherwise unclassified paths for that gate alone, with the same limits.
A gate's opt-in [content normalizers](rule-language.md#content-normalizers-2402)
(24.02) replace an input's raw identity in its projection with a normalized
one, so whitespace- or comment-only edits do not stale it.
Overlapping classifications combine conservatively: any relevant/global match
wins. No last-rule-wins precedence can erase a material dependency.

## Comparison algorithm

For each currently selected result R and new candidate C:

1. Verify R's original candidate/contract, current epoch, evidence eligibility and
   any failure/withdrawal/policy barrier. A failed check at this step cannot be
   repaired by matching file hashes.
2. Obtain complete inventory and context for R's baseline and C. Incomplete or
   unavailable data yields unknown. A hook event or path hint alone is not a
   complete inventory.
3. Compute changes including addition, deletion, path, type, executable mode,
   symlink target and content identity. For validity, a rename is deletion plus
   addition; similarity heuristics are explanatory only.
4. Classify changes for the coverage fallback. Reevaluate newly added path
   membership, not just files present in the original run.
5. Build the gate's input projection: semantic contract revision, all matching
   current entries including absence/population information, global inputs,
   named context and consumed artifact/result bindings. Compare to R's captured
   projection, not to HEAD or only the immediately preceding candidate.
6. Derive current/stale/unknown and propagate exact consumed-result consequences
   through the validity graph. Preserve the old result and return reasons.

Projection equality can hold while whole-candidate IDs differ. Do not put the
whole candidate digest into every declared-input fingerprint: that would silently
reduce selective invalidation to global reruns. The result still records its full
original candidate for provenance.

## Selection, reverts and resets

Candidate refresh retains the selected result identity, even when it becomes
stale. An exact input revert can make that same selection applicable again if all
other barriers still hold. It does not choose another older success. A manual
reset clears the selection and advances its epoch, so a subsequent revert never
restores old clearance. A newer relevant failure similarly cannot be hidden by
falling back to a pre-failure pass.

Input invalidation is evaluated whenever readiness matters: explicit refresh,
impact/check, action preparation and final verification. `status` can display live
computed consequences without persisting them. Explicit refresh publishes the new
candidate and durable applicability decisions. No background watcher is required;
a future watcher can only supply hints that are revalidated at the same boundary.

## Failure and performance boundaries

Missing objects, ambiguous materialization, inaccessible files, unreadable context
or unsupported encodings are explicit unknown/failure reasons. They are never an
empty successful diff. Resource limits may stop work only with an explicit
nonready/incomplete outcome; no path or gate count cap may silently prune work.

Cache only immutable, exact-input computations. Index path sets and consumed-result
edges; compare optimized decisions to an independent full-enumeration oracle.
History and output pagination do not bound correctness evaluation.

See [rules](rule-language.md), [reset](reset.md), [candidates](candidates.md),
[reference cases](../spec/invalidation-cases.json) and [testing](testing.md).
