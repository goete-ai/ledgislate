# Qualification cases

Task 05.01 adds `domain.cases`, a storable codec for qualification values in
`domain.codec`, and `storage.cases`.

## Cases and states

A `Case` wraps one frozen qualification (see [policy revisions](policy-revisions.md))
under a stable qualification ID, in one context: a repository worktree and
index (`ContextKey`), or an explicit non-Git context named `none:<name>`. Its
state is `open`, `closed_finalized` (a verified action consumed it),
`abandoned` (closed without an action) or `unresolved` (an action was attempted
and its outcome is unknown). Only an open case has an open qualification; once
closed, recording, reset and policy refresh all refuse it, and further work
happens in a successor case that names its origin.

## Operations

- `open_case(book, qualification, context, case_id=...)` adds an open case and
  selects it as the context's current case unless `select=False`. An existing
  ID conflicts; the qualification must be frozen, unrecorded and open. A new
  candidate never creates a case by itself.
- `select_case(book, context, case_id)` makes an open case of that context
  current. Each context selects at most one case, so two worktrees, or two
  indexes of one worktree, never share current state.
- `close_case(..., action_id=...)` records consumption by a finalized action;
  `close_case(..., reason=...)` records abandonment, which is never a successful
  qualification. Exactly one is required, with the expected revision.
- `mark_unresolved` and `resolve_case` handle actions whose outcome is unknown.
- `archive_case` hides a settled case from `history(context)`; `history(...,
  archived=True)` still shows it, and nothing is deleted.

## Storage

`save_cases(root, before, after, operation=..., generation=..., request=...)`
publishes the changed cases as per-case projections of one generation through
the idempotent publisher; a book computed from stale state is refused.
`load_cases(root)` returns the book of the current generation. Since 30.08 it is
a `LazyCaseBook` over that generation's manifest: `get` decodes the named case,
`current` finds a context's case through the case index and decodes only it,
`history` decodes only that context's cases, `summaries` lists every case from
the index alone, and `cases` decodes them all, so every whole-book use keeps
its meaning. All of it reads one generation, so a case loaded late is still
from the same snapshot. Domain changes go through `CaseBook.replaced` and
`with_case`, which on a lazy book record an overlay on the same generation, so
a write encodes and publishes only the cases it changed or whose selections
moved, and checks only the selections it changed. A damaged projection is
refused when its case is used; a damaged unrelated case no longer blocks
another case's work, while anything that needs every case still refuses.

The case index (`storage.case_index`, `case-indexes/<generation>.json`) lists
each case's projection digest, context, state, archived flag, profile and
selections. It is derived data outside the published format. The writer of a
generation stores it right after publishing, from the previous generation's
index plus the projections it changed; readers never write it and build any
missing index in memory. An entry is used only while its digest is the
manifest's, and a context's current case read from it is confirmed against
that case's own verified projection. The
codec encodes only allowlisted value types, never stores private capture fields,
and rebuilds every value through its constructor, so data read from disk passes
the same validation as values built in memory.

## Candidate refresh

Task 03.06 adds candidate history to cases. `refresh_candidate(book, case_id,
candidate, projections, expected_revision=...)` advances an open case to a newly
captured candidate: the case keeps every earlier captured candidate, results
keep their original candidate IDs, and each gate receives its input projection
for the new candidate. The shared evaluator compares each selected result with
the projection captured when it ran, so a unit result from the first candidate
and an integration result from the second are each judged against their own
inputs, and an exact revert restores applicability. A candidate with the same
content, action context and completeness is a no-op; a candidate ID already in
the history, another candidate kind, a stale revision or a closed case is
refused.

`services.refresh.refresh(..., recapture=...)` adds publication-time checks: the
candidate must come from the case's own worktree and index (or a non-Git
candidate for a non-Git context), and an immediate recapture must have
identical content and context, so a capture that went stale before publication
cannot qualify newly edited sources. Concurrent refreshes of one case conflict
when the second publication finds the case book changed. Computing gate
projections from declared inputs is sequence 06.

## Run tickets and attempts

Task 05.02 adds `domain.tickets`. `issue_ticket(book, case_id, gate, ticket_id=...,
request=..., environment=())` records what an attempt is started against: the
qualification, candidate, gate instance, its current epoch, contract and input
projection, the exact selected results its `consumes` edges point at, and
environment facts. Issuing a ticket never changes the qualification or clears a
gate. Reissuing the same ticket ID with the same request digest returns the
original ticket; a different request conflicts. A consumed prerequisite with no
selected result cannot be bound, and closed cases refuse new tickets.

`record_ticket_result(book, case_id, ticket_id, result_id=..., outcome=...)`
records a result exactly as its ticket bound it. A ticket from before a manual
reset still records its result for history, but the shared recorder never
selects it, so the reset gate stays uncleared however identical the inputs. An
unknown ticket is refused because its epoch is unknown. Results may arrive in
any order; a relevant failure on the same inputs is never hidden behind an
earlier pass.

Ticket issue records a `started` attempt event; `attempt_event` records
`interrupted` or `cancelled` with detail, independently of any result.
Tickets and attempt events are stored with the case.

## Results and selection

Task 05.03 adds `domain.results`. `record_result(book, case_id, ticket_id,
result_id=..., outcome=..., evidence=..., origin=...)` records a ticket's
outcome with the evidence it rests on (`EvidenceRef`: capture, kind and the
availability observed at recording, from `storage.inspection.evidence_ref`) and
its [provenance](provenance.md). A pass is refused unless some attached
evidence is available and admissible under the gate's evidence policy for the
ticket's candidate and epoch: a manual message cannot pass an execution-only
gate, an import from another candidate or epoch cannot pass at all, and a gate
that names accepted evidence kinds needs a report. Failures, interruptions and
not-run outcomes are always recorded with whatever evidence exists. Recording
the identical result again is a no-op; reusing its ID otherwise conflicts.

`select_result(book, case_id, gate, result_id, expected_revision=...)` chooses
explicitly which result represents a gate. The result must belong to the gate's
current epoch, and a pass recorded before a later failure on the same contract
and inputs cannot be chosen: recovery takes a new passing result. Timestamps
are never consulted. A result recorded for an earlier candidate keeps its
candidate ID and stays current after a refresh only when its inputs still match.
Execution receipts stored with results are re-issued when the ledger is read.

## Waivers and not-applicable decisions

Task 05.04 adds `domain.satisfaction` and an optional gate metadata field,
`"satisfaction": ["waiver", "not_applicable"]`, which lists the non-result
satisfaction a gate's policy permits (none by default). It is part of the
frozen [policy revision](policy-revisions.md); widening it is a
`satisfaction_widened` scope narrowing that needs an explicit decision.

`decide(book, case_id, Decision(...))` records a waiver or not-applicable
decision with an ID, gate, reason, asserted actor, optional expiry, the gate's
current epoch and the current policy revision. It is refused where policy does
not permit that kind or when the epoch or revision is not current. `revoke`
withdraws a decision with a reason. A decision stops counting when it expires,
is revoked, or the gate's epoch or policy revision changes, so a manual reset
clears it by default.

`record_predicate(book, case_id, PredicateFact(...))` records one evaluation of
a deterministic applicability predicate: the gate, predicate name, epoch, the
input projection evaluated and the boolean result. Only an evaluation at the
gate's current epoch with exactly its current, complete inputs counts; after a
reset or an input change the old evaluation is ignored, and a fresh evaluation
that still finds the gate inapplicable reports not applicable again.

`satisfaction(book, case_id, now=...)` reports every gate as `passed`,
`waived`, `not_applicable` or `unsatisfied`, with what satisfies it; waived and
not-applicable gates are never reported as passed. `ready(...)` is true when
every required gate is satisfied in one of those ways.

## Readiness assessment

Task 05.05 adds `domain.readiness.assess(book, case_id, now=..., evidence=...)`,
the single readiness view of a case. For each gate it reports the selected
outcome, its applicability, what satisfies it (`passed`, `waived`,
`not_applicable` or `unsatisfied`), readiness, typed readiness and validity
blocker edges, and reasons.

- A gate's own satisfaction is a current, passing, validly certified selected
  result, or a valid waiver or not-applicable decision.
- `evidence` maps capture IDs to their current availability. A selected result
  whose evidence is now withdrawn reports `withdrawn`, and one whose evidence is
  otherwise unusable reports `unavailable`; neither satisfies its gate.
- Readiness propagates through the frozen graph: a `requires` prerequisite may
  be satisfied in any way, but a `consumes` prerequisite must have an actual
  current result, because a decision certifies nothing a dependent could
  consume. Reset or replacement of a consumed result stales dependents
  transitively, while readiness-only dependents keep their own applicability and
  unrelated gates are unaffected.
- Aggregates list every active member instance of each definition and are
  satisfied only when all are ready, recomputed on every assessment.
- Gates with no runtime row are reported as missing and listed in
  `missing_runtime`; omitting a prerequisite never satisfies it.

Since 30.06 an assessment evaluates the qualification once: satisfaction
(`satisfaction.satisfied`) reuses that evaluation and the evidence-adjusted
qualification instead of evaluating a rebuilt case book again, and a
qualification whose evidence changes nothing is not copied and revalidated.
Each gate's incoming `requires`/`consumes` edges, its decisions and
predicates, and the structured-report policy `evaluate` looks up are indexed
once, so work grows with gates plus edges rather than gates times edges.
Waiver expiry, withdrawals and evidence availability are still read on every
assessment; no readiness answer is cached.

## History

Task 05.06 adds `domain.history` and permanent action-use links: closing a case
for a finalized action records the exact selected result IDs the action relied
on. `history(case)` lists every recorded event — the case, captured candidates,
tickets, attempt events, results with gate, candidate, epoch, outcome,
provenance and evidence, resets, policy refreshes, decisions, revocations,
withdrawals, action uses and closure — each kind in its recorded order, with the
qualification revision where one was recorded. The CLI and API views add one
`evidence_withdrawal` event per result citing a withdrawn capture, with its
reason, from the append-only withdrawal records (23.01). Current selections are listed
last and labelled `derived`; everything else is `recorded`.

History never invents a timestamp, labels a result without recorded provenance
`unknown`, and never turns a supplied message into an observed run. Results
superseded by a reset stay in the history, and two results with identical
evidence bytes remain two events. `results_of(case, gate)` lists one gate's
results; `page(events, offset, limit)` slices for display without affecting the
full history; `audit(case)` reports disagreements between current state and
history (unrecorded selections, evidence or attempts for unknown results or
tickets, results naming candidates outside the case's history, actions using
unrecorded results). Events are frozen values, and history read from storage is
independent of later changes.

History does not yet interleave different kinds into one global order; each
kind is ordered and revisions are shown where recorded.

## Carrying results forward (23.02)

`begin --successor-of PREDECESSOR` opens the case for the next change and, by
default, adopts the predecessor's current selections (`domain.adoption`).
`--no-adopt` opens it without adopting. The response's `adoption` lists every
gate as `adopted`, `stale` or `missing` with a reason, plus the source
result, candidate and epoch. An exact retry reports the original decisions
from the request's receipt.

A gate is adopted only when all of these hold:

- the predecessor is `closed_finalized` and was not imported. An open case,
  including one whose action was observed-unqualified, is reported as
  `predecessor_open`; abandoned and unresolved cases are reported the same way;
- both cases are under the same policy revision; otherwise every gate is
  `stale` with `policy_revision`;
- the predecessor's *selected* result passed and clears its gate there now.
  Reset (no selection), withdrawn, unavailable, stale or failed results are
  `missing` with that reason, and superseded results are never considered;
- the result consumed no other results, its contract is unchanged, and its
  exact input projection equals the successor gate's. Otherwise the gate is
  `stale` with `inputs_changed` (with the `changed_inputs` paths),
  `contract_changed` or `inputs_unknown`.

An adopted selection is recorded under a derived ID with the original
candidate, projection, contract, provenance, report proof and evidence
references unchanged, and an `Adoption` record links it to the original
result, candidate, case and epoch. It stays current only while its own inputs
match, exactly as within one case: a later edit and `refresh` make it stale.
The predecessor, its receipts and its action uses are never changed. The
successor's later action records only its own uses, so the predecessor's
action never counts twice. While the successor is open, its evidence rows
hold the adopted evidence for retention.

To carry results across a catalogue revision, begin with
`--predecessor-policy`, which freezes the predecessor's own revision (it takes
no `--catalogue`). Then reconcile with the ordinary
`policy refresh --dry-run` and apply, whose scope-decision rules judge adopted
results like any other. `history` lists an `adoption` event for each adopted
selection, and `status` gives each gate's `adopted_from` (case, result,
candidate and epoch) or `null`. The batch protocol's `adopt` operation and
the Python `Batch.adopt(qualification=, predecessor=, gates=None)` apply the
same rules to an open successor. They need the successor's own predecessor:
adoption is never a search of historical passes. A gate the successor already
selected for itself is reported as `kept`.
