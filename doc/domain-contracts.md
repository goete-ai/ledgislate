# Executable domain contracts

Task 00.02 implements reusable pure operations in
`src/ledgislate/domain/contracts.py` and `src/ledgislate/domain/actions.py`.
They operate on immutable, explicitly supplied facts. They are production domain
code, separate from `spec/reference_model.py`; they do not expose a stored ledger
through the CLI or the stable `api.v1` surface yet.

## Values and decisions

`Candidate.id` identifies a capture; `content_id` describes its content identity.
Neither replaces a gate's input projection. `Projection` holds a complete tuple
of named input identities and an explicit completeness flag. Duplicate keys and
mutable nested values are rejected. Entry order is immaterial; every entry is
compared, including the last. Values are supplied strings, not paths to discover
or a new canonical object encoding. Capture, rule compilation and canonical
digests remain owned by sequences 02, 03 and 06.

`Result` freezes its identity, gate, original candidate, epoch, outcome, input
projection, contract, provenance and consumed selections. `Gate` carries the
current projection, epoch, selected result and declared dependencies.
`Qualification` contains admitted runtime gate rows and retained immutable
results. Task 01.02's [profile resolver](profile-resolution.md) binds a separate
complete frozen `population`; evaluation includes absent required and optional
runtime rows and reports disabled optional instances separately. A bound
qualification cannot replace its required flags or empty policy, remove the
binding, or substitute another population through ordinary value replacement.
Legacy unbound construction remains an explicit admitted-facts interface whose
caller supplies the whole population. An empty population is not ready unless
explicitly admitted with `allow_empty=True`; that permission never means checks
ran. Bound values take this permission from the authored profile.

`evaluate` returns separate outcome, applicability and readiness dimensions. A
recorded pass can be stale, unknown, unavailable, withdrawn or reset-required.
An applicable failed result is still not ready. The `state` property additionally
supports the delivered fixture vocabulary. Evaluation uses the selected result's
own baseline, so unrelated candidate changes can retain clearance and an exact
revert can restore that same selection. It never searches history for an older
passing result. Missing or incomplete inputs cannot establish equivalence;
unclassified changes block required gates. Evidence availability and withdrawal
are current facts, kept separate from immutable original provenance.

`consumes` binds exact result IDs and epochs and requires upstream readiness;
changing a consumed result stales the downstream conclusion without inventing a
failed execution or incrementing its epoch. `requires` blocks readiness without
changing otherwise current applicability. `after` has no applicability effect;
actual execution scheduling is not implemented here. Task 01.03 adds
[typed graph analysis and binding](dependency-graphs.md), with iterative
readiness and execution-order validation and exact edge-kind cycle witnesses.
A consumed current/passed result whose own readiness is blocked does not stale
the dependent evidence: readiness and validity blockers remain separate. Bound
graphs include missing runtime instances and persist through domain transitions.

## Transitions

`record` retains the exact supplied result and advances the logical revision.
Old-epoch results remain history and cannot select themselves into the new epoch;
future-epoch and duplicate-ID records are rejected. `select=False` can retain
history without selecting a pass, but cannot conceal a current nonpass. A nonpass
relevant to either current inputs or the selected result's baseline displaces
optimistic clearance. Incomplete projections cannot prove a failure unrelated.
This also prevents a later exact revert from reviving a pass superseded by a
failure. Ticket issuance, import chronology and provenance verification are later
admission services; an arbitrary caller cannot use this pure layer as proof that
an external execution occurred.

`reset` validates the entire target set and captured revision before returning a
replacement qualification. It increments every named epoch, including pending and
optional gates, clears exactly those selections, retains all results and appends
an immutable reason/epoch event. An empty target tuple is an explicit no-op.
Closed cases require a successor. Inputs are unchanged on rejection.

These values are proposals, not durable publications. Services must recheck the
captured revision and population at the shared publication boundary. Writer locks,
request-ID retry, multi-case batches, recovery, durable events and reset-all
population races remain owned by sequences 02, 07 and 09. `record` accepts an
optional expected revision for pure composition; `reset` requires an integer
revision. Neither provides storage concurrency by itself.

## Actions and historical qualification

`prepare_action` requires complete candidate capture and current clearance. It
freezes the exact qualification, policy, candidate, full population, result vector,
inputs and descriptor. `validate_preparation` conservatively rejects any change to
that snapshot before the external boundary.

`observe_action` calls an explicitly supplied trusted `OutcomeVerifier` once. A
caller outcome ID is only a claim. The verifier must supply inspected facts bound
to the exact action, descriptor and outcome. The domain checks those bindings and
an explicit `ObservationOrder` tied to the observed qualification revision. The
order is a logical service assertion; these pure operations cannot establish its
durability, inspect Git or infer ordering from clocks. Test verifiers are synthetic
ports, not production Git or artifact adapters.

External success with stale preparation or overlapping reset remains
`observed-unqualified`; unknown order or missing outcome facts remain unresolved.
The successful external action is preserved as a fact and is never rerun by these
operations. A verified ordered observation recorded before a later reset can
produce a `FinalizedAction` from its frozen facts. Later policy, candidate, reset
and evidence changes do not rewrite that historical receipt. Observations must
come through the verifier operation; ordinary construction or replacement of
verified fields is rejected. This is API discipline, not security against hostile
Python code. Durable pinning, expiry, case closure and stored finalization remain
in sequences 05 and 11; actual Git acceptance remains in 12–15.

## Foundational witnesses and limits

Each invariant has a deterministic production witness and an isolated source
mutation that must cause an assertion failure. These are the executable facets
of the foundation, not completion claims for entire system guarantees.

| Invariant | Facet checked here | Later integration obligation |
|---|---|---|
| INV-01 | Original projected inputs control reuse; exact revert and failure barriers | Actual complete capture and rule admission |
| INV-02 | Epoch mismatch and late results cannot undo reset | Tickets, import batches, concurrent publication |
| INV-03 | Result identity, original candidate and origin stay immutable | Evidence/import provenance admission |
| INV-04 | Unknown/incomplete inputs and missing required profile instances block readiness | Real input admission and stored case integration |
| INV-05 | Consumed IDs/epochs and readiness are distinct | Durable certification/artifact admission and lifecycle |
| INV-06 | Rejected reset proposal changes no input | Durable coherent generations and recovery |
| INV-07 | Finalization requires bound verified facts and ordering | Actual adapters, publication races, reconciliation |
| INV-08 | Historical receipt remains immutable across successor changes | Persisted history, retention and rewrite integration |
| INV-09 | Missing evidence stays unavailable; provenance is retained | Multi-stage evidence retention and pins |
| INV-10 | Evaluation is read-only | Real coherent storage inspection without repair |
| INV-11 | Last input/gate and deep finite graphs participate | Full resource-admission and scale qualification |
| INV-12 | Pure operations require neither files nor Git | Local state/evidence storage outside source history |

The independent fixture IDs I01–I40 and their authored expected outputs are
unchanged. A test-only adapter uses the delivered selector model to admit
synthetic projections; it never uses reference evaluation to generate expected
production answers. Separate literal cases, seeded scalar bookkeeping and action
port fixtures provide independent expectations. None is a Git integration result.
See [testing](testing.md#domain-contract-checks) for exact execution and evidence.
