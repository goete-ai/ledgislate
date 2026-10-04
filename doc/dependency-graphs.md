# Dependency and certification graphs

Task 01.03 connects authored relationships to frozen profile instances and the
shared domain evaluator. These internal operations consume supplied immutable
facts. They do not execute checks, capture artifacts or publish ledger state.

## Three explicit relations

`requires` names a readiness prerequisite. Its unmet readiness blocks the
dependent gate's readiness without changing that gate's evidence applicability.
`after` names execution ordering only: the prerequisite precedes the dependent
in the execution order, regardless of either result's outcome or applicability.
`consumes` names an exact upstream certification. A result records a `Selection`
with that upstream instance ID, selected result ID and epoch. The vector must
match every declared consumed instance, with no extra entry. The consumed result
must remain current and passed. Replacement, reset, unavailable evidence or
changed inputs can therefore stale a dependent conclusion without inventing a
failed execution or resetting its epoch.

Every `consumes` edge also requires upstream readiness. If an upstream result is
current and passed but its own readiness prerequisite is unmet, the dependent's
evidence remains current while its readiness is blocked. Validity propagates
only through declared `consumes` edges. Names, shared prefixes, Markdown order,
matrix dimensions and profile co-membership never create edges.

## Authored mapping

The existing `requires`, `after` and `consumes` arrays name exact gate definition
IDs. Profile resolution maps each active source instance to the target's sole
active instance. A singleton matrix target works just like an ordinary target;
all instances of a matrix source receive the explicitly declared relationship.
An unknown target, a target outside the selected profile, or a disabled target
rejects resolution. Resolution never silently expands profile membership.

A target with multiple instances is ambiguous and rejects. There is no implicit
same-axis selection or all-to-all expansion. This metadata version does not offer
matrix target selectors; use individually named definitions for explicitly
distinct target obligations. Disabled source instances keep their population
disposition but contribute no active edges. Their syntax is still validated.
Declaring two different relation kinds for the same pair is allowed: both retain
their independent meanings. Duplicate targets within a kind reject at parsing.

`ResolvedProfile.graph` retains the complete active instance graph, including
instances with no runtime row. `bind_profile` installs the mapped relationships
in supplied runtime rows, fills empty edge arrays, and rejects conflicting
nonempty arrays or a conflicting existing graph. `Qualification.graph` and the
captured population persist through ordinary replacements, `record` and `reset`.
Changing or dropping a captured graph rejects; only [explicit policy refresh](policy-revisions.md) replaces it.
Missing runtime rows retain their graph edges during evaluation and cannot make
an obligation disappear. Trusted low-level unbound construction remains available
for explicitly admitted facts; these guards do not sandbox arbitrary Python.

## Analysis and explanations

`domain.graphs.Edge(dependent, prerequisite, kind)` is an immutable typed edge.
`Graph(nodes, edges)` validates exact references and canonicalizes order.
`analyze_graph` analyzes the `requires` plus `consumes` readiness graph and the
`after` execution graph independently. Both orders place prerequisites first.
Execution order describes only authored `after` constraints; unrelated nodes are
ordered deterministically without acquiring a relationship. It is not a runner
schedule and does not infer execution constraints from readiness.

Cycles in either graph raise `GraphCycle`, a typed `InvalidRequest` with
`graph_kind` and a closed `cycle` tuple of actual `Edge` values. The witness names
every participating relation kind. A path mixing readiness and `after` edges is
not itself a cycle in either independent graph. Iterative traversal handles
finite chains beyond Python's recursion depth; it processes every node and edge,
including disconnected components. Admission sorts the input; traversal then
uses linear time and space in nodes plus edges. Resource failures do not return
a partial successful analysis.

`Evaluation.analysis` exposes this same analysis. Each `GateEvaluation` retains
separate outcome, applicability and readiness, string reasons, and typed
`readiness_blockers` and `validity_blockers`. A blocker identifies the exact
dependent, prerequisite and kind; following the parent decision explains deeper
causes. Historical `Result` facts are never rewritten by evaluation.

## Focused verification and limits

`test_graph_analysis`, `test_graph_profiles` and `test_graph_contracts` exercise
production analysis, authored resolution/binding and shared evaluation/transitions.
Independent cases cover mixed diamonds, cycles with typed witnesses, deep finite
chains, independent unit/integration checks and replacement/reset propagation.
Run these with affected profile/catalogue/domain and architecture/import checks
through the [retained harness](verification-harness.md). Item evidence is retained
under `verification/01.03`.

Artifact bytes and provenance admission remain the evidence services' work; this
item binds certifications through their owning result identities and epochs.
The optional runner, durable publication, public catalogue authoring, aggregate
gate lifecycle and G01.1's integrated acceptance remain their native owners.
These source checks make no installed, Git workflow or release-platform claim.
