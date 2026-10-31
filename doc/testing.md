# Verification strategy

## Temporary state root checks (32.08)

Run `test_temporary_roots`. It creates real roots under `/tmp`,
`/private/tmp`, `/var/tmp` and the per-user `$TMPDIR`, an alias through a
symbolic link, and roots elsewhere that are not reported. The macOS and Linux
cleaning descriptions are selected explicitly, so both are checked on either
host; the macOS-only paths are skipped elsewhere. Real `init`, `verify` and
`diagnose` processes and an in-process `status` compare outcomes, exit
statuses, envelopes and files with and without
`LEDGISLATE_ALLOW_TEMPORARY_ROOT=1`, including a failing `verify`. Rerun
`test_cli_envelopes` and the other CLI modules: their expected envelopes must
pass unchanged.

## Loss acknowledgement checks (32.07)

Run `test_loss_acknowledgement` with real Git and a Python 3.11+ interpreter.
The public CLI fixtures remove a history prefix, every projection of a finished
case, and historical payloads, separately and together. They compare read-only
previews, before/after verify and diagnose outcomes, retained bytes, open-case
state/selections, exact retry and changed-plan conflicts, refused alteration
and missing open-case projections, acknowledged open-case payloads that stay
unavailable, and backup/restore/portable receipt preservation. Run affected
integrity, repair, backup, portable, bootstrap and CLI metadata regressions.

The task additionally requires a coherent separate clone of
`~/.local/state/ledgislate/swift-outlining`: retain its actual before count,
accept-loss outcome and after verification count, plus a predecessor negative
control. Never acknowledge or delete files in the live consumer root for this
check. A raw clone of a damaged root is not a verified backup. Do not replace
this consumer check with fixture results or reuse counts from another head.

## Separate kinds of evidence

The delivered scaffold checks native Queuetie consistency, plan graph/crosswalk,
local document links, example request shapes and a small independent invalidation
reference model. It does **not** test a production ledger, real reset implementation,
Git qualification hooks, durable runtime recovery or claimed platform support.
All those owners remain pending in TASKS.md.

Task 00.02 now checks real pure domain transitions and action qualification over
supplied immutable facts. Its reset proposals are executable production behavior;
durable reset publication, actual candidate capture and external action inspection
remain separate owners. See [domain contracts](domain-contracts.md).

Production tests must distinguish pure model fixtures, real filesystem/process
integration, actual Git operations, installed distributions and real platform rows.
Passing one kind never substitutes silently for another.

## Core witnesses

W01: integration-only edit keeps unit current and stales integration.
W02: source/shared harness/lockfile changes stale both.
W03: added/deleted/renamed/type/mode/symlink changes are fully accounted for.
W04: unknown or incomplete inputs cannot pass required gates.
W05: targeted/all/pending reset increments exact epochs and preserves history.
W06: a run/import finishing after reset cannot clear the new epoch.
W07: consumes edges stale dependent conclusions without resetting unrelated checks.
W08: reset plus old-result import in one batch cannot launder clearance.
W09: invalid last batch operation publishes no earlier logical completion.
W10: stale preview/changed target population conflicts; exact retry converges once.
W11: actual Git success plus ledger failure never repeats Git.
W12: reset/action overlap without a valid ordering witness remains unqualified.
W13: rebase/squash/split mappings preserve lineage but do not imply applicability.
W14: retention stages preserve provenance; new pins prevent stale deletion.
W15: inspection remains read-only, nonexecuting and correct without watcher events.
W16: full input/graph semantics survive scale; resource refusal never becomes pass.

## Harness design

Use injected clock and ID sources for deterministic model tests. Build an independent
full-enumeration oracle rather than deriving expected answers from production
helpers. Retain fixture IDs, random seeds and complete expected outputs. Include
negative controls that intentionally weaken the invariant and must fail.

Use real isolated repositories and temporary state roots for integration. Cover
partial staging, worktrees, alternate indexes, actual modes and byte-safe paths.
Use process barriers around named publication points, not arbitrary sleeps. Test
abrupt termination before/after every sync/replacement/root switch, competing
recoverers and concurrent reset/result/prepare/GC paths.

Run permission-denial checks under an identity where they are meaningful, or
report that coverage unavailable. Validate positive controls for network/import/
write sentinels so environment instrumentation cannot silently defeat the test.
Keep every failed/interrupted attempt with its tested input manifest; do not combine
old passing modules into a new unchanged-source claim without an explicit
compatible-input accounting model.

## Test accounting and release

Capture discovered and executed case IDs, actual outcomes, commands, runtime/OS/Git
versions and input hashes. Zero tests, missing cases, truncated runs and drift are
nonpassing for required complete-suite rows. Genuine unsupported prerequisites
remain explicit release gaps, not universal skips masking defects.

Use focused tests during individual tasks and integrated witnesses at sequence
gates. Reuse still-applicable expensive evidence instead of demanding a broad
retest after unrelated edits, but prove that reuse through the declared input
contract. Required full product/platform rows are separate release obligations.

Build the wheel from a real extracted sdist; run outside the source tree without
PYTHONPATH leakage. Verify the final ZIP by fresh extraction and an external
checksum. Separate tracker-only final closure changes from production/test input
identity, then recheck the final artifact structure and tracker.

## Package bootstrap checks

Task 00.01 has a focused suite in `tests/test_bootstrap.py` and a real distribution
check in `tools/run_bootstrap_checks.py`. Prepare a separate build environment and
run from the repository root:

```sh
python3 -m venv /tmp/ledgislate-build-env
/tmp/ledgislate-build-env/bin/python -m pip install build 'setuptools>=77'
/tmp/ledgislate-build-env/bin/python tools/run_bootstrap_checks.py \
  --output-dir verification/00.01/attempt-001
```

Each attempt requires a new output directory. The report retains commands,
interpreter/build-tool identities, input manifests, discovered/executed test IDs,
outcomes and artifact hashes, including failures. It snapshots build inputs, makes
an sdist, builds the wheel from its extracted contents, and installs that wheel
offline into a fresh virtual environment. Installed probes run outside the source
tree with source-path injection disabled. No external Queuetie code is packaged.

Fresh-process guards cover application writes, workspace reads/discovery, network,
subprocesses and project-code imports, with explicit controls proving the guards
catch those operations. Python's own package/stdlib imports are allowed and `-B`
disables interpreter bytecode writes. These checks do not claim to sandbox hostile
code. The reusable task 00.03 harness is a separate development facility below.

## Domain contract checks

Run the focused task 00.02 acceptance from the repository root:

```sh
python3 -B tools/run_domain_checks.py --output-dir verification/00.02/attempt-001
```

Use a new output directory each time. The runner snapshots the actual runtime,
test, fixture and design inputs before testing in a temporary checkout. It retains
those bytes, hashes, commands, discovered/executed IDs and outcomes, including any
failure. It checks the source bootstrap suite because new domain imports affect
the package's import-safety boundary. Source drift, missing rows, skips, errors or
an undetected negative control fail the attempt. This focused runner is separate
from task 00.03's shared isolation/reporting facility.

The domain suite includes all I01–I40 authored fixture expectations; independent
deterministic transitions and action observations; and 200 transitions for each
retained random seed `7`, `41`, `20261003`. Replay compares immutable history,
selection, epochs, revisions, outcomes, applicability and readiness to independent
scalar bookkeeping. It includes failures recorded on an earlier selected baseline
while current inputs differ, followed by an exact revert.

Twelve negative controls each replace one exact source fragment in an isolated
copy, then run a baseline-passing witness. Each must execute its intended test and
fail an assertion; a syntax/import error, skip or zero-test run does not count.
The report retains every mutation and resulting traceback. INV-06/09/12 controls
cover the pure facets listed in [domain contracts](domain-contracts.md), while
durability, retention lifecycle and actual external storage remain pending.

For quick iteration, use `python3 -B -m unittest discover -s tests -p
'test_domain_*.py' -v`. Record meaningful failures before fixing them; the retained
attempt runner is the acceptance command. These tests make no installed-wheel,
Git, concurrency or unexecuted platform claim. G00.1 and the relevant later
sequence/release gates still require their integrated public-boundary checks.

## Shared harness checks

Task 00.03 implements `tools/checks` and `tools/run_checks.py`. Follow the exact
[harness invocation and input contract](verification-harness.md) for retained
execution. Its focused suites are `test_check_isolation`, `test_check_process`,
`test_check_reporting` and `test_check_runner`. They exercise real isolated Git
repositories, subprocess failures, signal kills, helper cleanup, named IPC,
injected faults and independent negative accounting controls. A production-domain
scenario also runs through the new harness; this does not replace G00.1.

Expected failure scenarios retain their own nonpassing reports and input bytes.
The outer suite passes only when it observes the specified rejection. Both worker
and controller refuse required rows with zero/missing cases, source drift,
interruption, skips or unavailable prerequisites. Source-root tracker identities
are compared before/after separately from native progress/completion updates.
POSIX is required for process-group/signal witnesses; do not translate an
unavailable platform into a passing row. No runtime ledger or release platform
claim follows from harness self-tests.

See [requirements](requirements.md), [implementation strategy](implementation-strategy.md)
and [performance](performance.md).

## Architecture and ownership checks

Task 00.04's focused tests run the actual development validators and delivered
public API report factory. They deliberately inject forbidden runtime imports,
broken document/example links and missing requirement owners into disposable
copies, retaining the rejected input and diagnostic. Report mutations include a
service-owned cached object, a mutable nested capabilities collection and additional
fields/attributes exposing mutable service state. The
public architecture command is also exercised as a subprocess with both valid
and invalid input. Source bootstrap import/API sentinels remain separate real
process checks, including their positive controls.

Use the [retained architecture invocation](architecture-checks.md#verification)
for acceptance. A static import pass is not a proof against hostile metaprogramming
or evidence of future service behavior. Requirements remain required even when
their implementation and integrated verification owners are pending. No check
here substitutes for G00.1's installed sequence scenarios or release platform rows.

## Foundations sequence acceptance

G00.1 runs the delivered foundation members together from captured source and an
actual installed build. Follow the [gate contract](foundations-gate.md), using an
existing development interpreter with `build` and `setuptools>=77`:

```sh
python3 -B tools/run_foundations_checks.py \
  --output-dir verification/G00.1/attempt-001 \
  --build-python /tmp/ledgislate-00.01-build-env/bin/python
```

Each attempt needs a new output directory. The source row covers eighteen modules:
bootstrap, four domain suites, four shared-harness suites, five architecture
suites and four gate suites. The installed row covers bootstrap, the four domain
suites and the integrated gate scenarios. Static authored case inventories are
retained before execution; discovery, started IDs, terminal outcomes and runtime
payload identities must agree independently. Stable I01–I40 expectations and
retained replay seeds remain part of the domain suite. Twelve deliberate domain
mutations must each produce the intended assertion failure, with no import error,
skip or zero-test substitute.

The build passes through a real extracted sdist, an exact wheel and a fresh offline
installation. Installed tests have no `src` package in their test root and retain
actual loaded-module origins. Integrated public checks compare API, module and
installed console results, exercise typed failures and detached reports, and
inspect the installed package's architecture. Named IPC checkpoints order real
domain transitions and a controlled kill; synthetic admitted domain facts and the
test artifact verifier do not become production storage or Git implementations.

No invocation or planned row is an execution result. Read the actual retained
reports and native member status before declaring G00.1 complete. A required
build/process prerequisite that cannot run is a blocker. The currently available
macOS environment supplied one real platform row for G00.1. Runtime and
platform rows are kept in the [platform matrix](platform-matrix.md) (20.01).

## Authored catalogue checks

Task 01.01 exercises the production bytes parser, localized editing service and
explicit filesystem adapter. Its [focused invocation](catalogue-parser.md#focused-verification)
uses the shared harness with an independently enumerated expected case inventory.
Fixtures cover CRLF and Unicode byte spans, fence and ordinary-comment opacity,
inline backtick code, escaped comment markers and paragraph/block boundaries,
duplicate identities/keys, malformed metadata, escaped comment delimiters and
template checkboxes without completion authority. Edit witnesses compare exact
unaddressed bytes and reject malformed post-edit catalogues before any output
file is created. Real temporary files check ordinary modes and stale-file refusal.

Keep parser/schema tests separate from later profile resolution, dependency graphs,
policy refresh and durable publication acceptance. Run affected runtime import,
document-link, requirement and bootstrap guards with the item evidence. A source
parser pass does not qualify the later installed catalogue sequence or release
platform matrix.

## Profile population checks

Task 01.02's `test_profile_schema`, `test_profile_resolution` and
`test_profile_contracts` check the production schema, exact Cartesian populations,
stable IDs and shared qualification/action enforcement. Independent expectations
cover separate/shared profiles, missing definitions, disabled optional members,
missing required runtime rows, explicit empty policy and immutable snapshots.
Run affected catalogue/domain regressions and current architecture/import guards
with these rows through the [retained harness](verification-harness.md).
These focused rows do not replace G01.1, installed workflows or release platforms.

## Dependency graph checks

Task 01.03 adds `test_graph_analysis`, `test_graph_profiles` and
`test_graph_contracts`. They check typed cycle witnesses, deep iterative analysis,
explicit instance mapping, frozen binding, mixed-edge diamonds, prerequisite
replacement and readiness blocking without false evidence invalidation. See
[dependency graphs](dependency-graphs.md). Use the retained harness with affected
profile/catalogue regressions and architecture checks, plus the domain runner
for transition, action, bootstrap and invariant mutation checks. G01.1 remains
the integrated catalogue gate; this item does not require unrelated release rows.

## Policy revision checks

Task 01.04 adds `test_policy_revisions`. Literal expectations cover capture and
forged snapshots, display-only versus normative edits, rule/runner/input/evidence
changes, added, removed, weakened and restored gates, exact scope decisions,
relationship changes, concurrent refreshes, closed qualifications, prepared
actions and receipt immutability. See [policy revisions](policy-revisions.md).
Run it through the retained harness with the affected catalogue, profile and
graph regressions, plus the domain runner for transition, action and invariant
mutation checks. Stored receipts and G01.1 integration remain separate work.

## Catalogue authoring checks

Task 01.05 adds `test_catalogue_authoring`: byte-exact add and remove fixtures,
batch graph changes, dangling references, cycles, unknown IDs, stale revisions,
per-profile previews, retired definitions in captured revisions, explicit
import of executable-looking text with process and code-execution entry points
patched to fail, file publication of stale and tampered proposals, and settings
precedence. See [catalogue authoring](catalogue-authoring.md).

## Candidate contract checks

Task 03.01 adds `test_candidate_contracts`, which uses a recording fake adapter:
literal inventory ordering and identity, mandatory completeness markers,
malformed entries, registration that runs no adapter code, refused names and
classes, unsupported kinds and capabilities, and validation of everything an
adapter returns. See [candidate adapters](candidate-adapters.md).

## Discovery checks

Task 03.02 adds `test_candidate_discovery`, which creates real repositories
with the installed `git` in a directory whose path contains spaces: linked
worktrees, detached and unborn HEADs, SHA-256 repositories (an explicit failure,
not a skip, if unsupported), alternate indexes, separate Git directories, bare
repositories, clones with identical remotes, copies, moved and replaced
directories. See [repositories](repositories.md).

Task 03.03 adds `test_candidate_staged`. Each capture is checked against real
`git write-tree` run on a copy of the index, and the real index bytes, its
timestamp and the full repository listing must be unchanged afterwards. Rows
cover partial staging, deletions, mode and type changes, intent-to-add,
sparse checkout with and without a sparse index, unmerged and merging indexes,
unborn repositories, alternate indexes, missing objects, newline and non-UTF-8
paths, gitlinks and SHA-256. Git fixtures disable automatic maintenance, which
otherwise repacks objects in the background while listings are compared.
See [staged capture](staged-capture.md).

Task 03.04 adds `test_candidate_workspace`: declared files, directories,
symlinks and external inputs; snapshot retention; edits and additions between
the two passes; a same-bytes ABA rewrite; a concurrent writer thread; FIFOs and
unreadable files; drift after a check; and Git working trees with untracked and
ignored fixtures included only when declared. See [workspace capture](workspace-capture.md).

Task 03.05 adds `test_candidate_materialize`: staged bytes, modes and links
materialized with an unchanged checkout and a receipt matching the inventory;
snapshot file sets restored from the store; and refusals for observed or
incomplete candidates, filter, `eol` and `text` attributes, LFS pointers,
submodules, collisions, forged content and invalid destinations.

## Qualification case checks

Task 05.01 adds `test_qualification_cases`: per-context selection across two
worktrees, repeated creation, abandonment versus finalized closure, closed cases
refusing reset, recording and refresh, successors, unresolved and archived
cases, explicit non-Git contexts, empty-profile policies, case books stored and
reloaded across generations (including refreshed and reset qualifications),
stale books, retries and codec refusals. See [cases](cases.md).

Task 05.02 adds `test_qualification_tickets`: tickets that do not clear gates,
a reset between start and finish, concurrent attempts finishing out of order,
consumed prerequisites bound at issue, reused and unknown ticket IDs,
interruptions without results, and persistence.

Task 05.03 adds `test_qualification_results`: passes refused without admissible
available evidence, manual statements where policy permits, imports for other
candidates or epochs, failures kept with damaged evidence, duplicate requests,
retry success, refused old-pass laundering, out-of-order completion, reuse for a
refreshed candidate only by matching inputs, and stored execution origins.

Task 05.04 adds `test_qualification_satisfaction`: waived and not-applicable
gates reported distinctly, forbidden policies and all-required profiles,
expiry, revocation, reset clearing decisions, predicate facts invalidated by
input changes and resets and re-established by fresh evaluation, stale policy
revisions, widening as a scope narrowing, and persistence.

Task 05.05 adds `test_qualification_readiness`: a 30-gate consumes chain staled
transitively from a replaced middle result, a mixed-edge diamond after a reset
with typed blockers and an unaffected unrelated gate, an unchanged readiness
prerequisite, a waived prerequisite satisfying `requires` but not `consumes`,
withdrawn and unavailable evidence, matrix aggregates, and missing rows.

Task 05.06 adds `test_qualification_history`: results across a reset with
identical evidence, decisions, revocations and interruptions in history,
missing legacy provenance labelled unknown, permanent action-use links, paging
that reassembles the full history, audits of inconsistent state, and detached
stored history.

Task 03.06 adds `test_candidate_refresh` with real staged captures: results
from different candidates judged against their own baselines over several
refreshes and an exact revert, a shared-input change, a same-content no-op, a
capture made stale before publication, HEAD movement, captures from another
worktree or index, concurrent publications and invalid refreshes.

Task 03.07 adds `test_candidate_integration`: branch trees, merge and squash
results with refs, index and files unchanged, fast-forward ancestry, conflicts
left unknown, criss-cross histories with two merge bases, source-only and
older-destination evidence going stale, source movement, unrelated histories,
and artifact manifests with explicit receipts.

## Reset checks

Task 07.01 adds `test_reset_proposals`: definition names resolving to matrix
instances, subset previews with cleared waivers and consumes paths, `all`
including optional and pending gates, refused unknown, duplicate and
overlapping targets, application keeping results and candidates, exact
retries and reused IDs, resetting an already pending gate, stale previews,
empty scopes and persistence.

Task 07.02 adds `test_reset_epochs` and the child `tests/case_worker.py`: a
real process issues a ticket, is held at a barrier while the parent resets,
then finishes and stays missing; runs finishing before a reset; reattached old
reports refused and new assertions accepted; duplicate reset operations; and
an independent gate untouched.

Task 07.03 adds `test_reset_propagation`: integration reset leaving unit
current while package, sign, publish and both e2e instances go stale and smoke
is only blocked; a diamond branch reset; an explicit downstream reset; stepwise
requalification; and `after` edges carrying no validity.

## CLI checks

Task 08.01 adds `test_cli_workspace`: source-tree roots refused and nothing
written into Git, `begin` with exact retries and conflicting retries, two
worktrees and multiple cases with independent selection, explicit non-Git
contexts, state-root precedence and the environment override, relocated state
roots and repositories, read-only and missing roots, and a script running from
outside any checkout. Bootstrap tests now expect the entry points to list the
ledger commands.

Task 08.02 adds `test_cli_recording`: a complete workflow with file, directory
and message evidence through `done`, `attempt start/finish` and `check`;
failures reported as not ready (exit 1) distinctly from malformed input (exit
2); refresh staling or making unknown without new results; incompatible
imports refused; waivers reported as waived; and exact retries.

Task 08.03 adds `test_cli_analysis`: the unit/integration example through
`impact`, reset-required versus changed-input staleness, dry-run and all-gate
resets with expected revisions and an exact retry, a stale `--all` preview
refused, a pending-gate reset and invalid requests, agreement with the domain
reset, and rule-test fixtures.

Task 08.04 adds `test_cli_inspection`: why-not-ready reasons and filters; an
old pass shown as historical after a reset in history and evidence views; 60
results paged with counts, empty filters and offsets past the end, invalid
paging, and readiness unaffected by paging; withdrawn, corrupt, deleted and
damaged-record evidence states; directory entries with control characters in
names and undecodable bytes; hostile control and bidirectional content kept
off the terminal in output and errors; exact action-use lookup; and damaged
case records reported as integrity failures.

Task 08.05 adds `test_cli_envelopes`: the envelope of every public command
identifier with publication facts for mutations; published, replayed,
conflicting, not-ready, invalid and mismatch outcomes told apart by fields;
`pending_recovery` after a publication interrupted at a real checkpoint; usage
errors before any state root or Git access; flush failures (ENOSPC, EPIPE)
after a mutation in JSON and human modes; defects and interrupts as typed
envelopes; delivered SIGINT and SIGTERM in a real process; and a real closed
stdout after a mutation, followed by a replayed retry and no extra result.

Task 08.06 adds `test_cli_input`, using real processes: exact message capture
from a pipe; competing `-` consumers refused while the pipe stays open;
invalid UTF-8, a closed descriptor 0 and a pseudo-terminal refused; an omitted
argument failing at once on a terminal; rule cases from stdin; a file named
`-` in a folder whose name has quotes and spaces. Fake editors cover a
recorded message with its draft removed, environment editors used only with
`--edit`, failed and empty edits keeping and reusing drafts, and a conflict
after editing keeping the draft. Completion is exercised in bash 5.3, zsh 5.9
(through bashcompinit) and fish, checked against every parser, shown to leave
missing and damaged state roots untouched without using the ledger, and
shown to import no storage, adapter or runner module.

G08.1 adds `test_cli_gate` ([CLI sequence gate](cli-gate.md)): the complete
human and JSON workflow and every reachable typed failure family through the
source tree and, with `LEDGISLATE_INSTALLED_PYTHON` set, the installed module
and console script.

Task 11.01 adds `test_action_states`: every (state, event) pair checked
against an independent hand-written transition model; no three-observation
path finalizing without an observed success; duplicate and contradictory
observations; result descriptors required for success and distinct for
commit, fast-forward and artifact publication; frozen intents distinct from
readiness; and version checks.

Task 11.02 adds `test_action_preparation`, using real repositories and state
roots:
- a preparation freezing selections, epochs, HEAD and ref, and pinning
  exactly the selected evidence, without closing the case or touching HEAD;
- not-ready and stale-input refusals that leave no pin;
- staged edits invalidating a preparation;
- missing evidence refusing to pin;
- expiry;
- exact and conflicting duplicate requests;
- ref drift from a new commit;
- a reset after preparation, and a reset landing between pinning and
  recording;
- cancellation that releases pins and is replay-safe;
- a real policy revision.

Task 11.03 adds `test_action_observation`, against real commits:
- a correct commit observed and finalized, linking the prepared results,
  consuming the preparation and releasing pins;
- claimed IDs verified rather than trusted: missing, the prepared HEAD, and
  a real commit off the ref are unresolved, then resolved by an abbreviation
  of the real commit;
- a different tree and different parents left unqualified and unfinalizable;
- observation after a reset left unqualified;
- a reset after observation not changing the linked results;
- repeated and late post-hook observations;
- a conflicting later commit;
- output loss on finalize, replaying the original receipt.

Task 11.04 adds `test_action_reconcile`. Real processes are killed with
`os._exit` before the commit, after an external success with no ledger write,
before and after the observation transaction, and after finalization but
before output. It also covers:
- the ref moving past the action, kept unresolved until the commit is named
  and proven reachable;
- a partial commit recognized as unqualified;
- three concurrent reconciliations finalizing exactly once;
- the repository's refs, reflog and HEAD left untouched.

Task 11.05 adds `test_action_conformance`, which runs the shared harness
`tests/action_conformance.py` for `artifact.publish` and `git.commit`:
- a correct outcome finalizing once;
- a mismatched outcome refused;
- a failed publication staying unresolved until a later success;
- a disturbed destination never counting as proof;
- reset and pin contracts;
- an adapter that raises and an adapter whose process dies, recording
  nothing;
- adapters loading only once selected.

Artifact-specific cases cover the qualified digest identity, a destination
written early, a directory at the destination, and refused artifacts outside
the captured content.

Task 09.01 adds `test_api_v1`:
- an ordinary script outside the checkout that opens, queries, stages
  evidence, previews and applies a reset-and-record batch, then replays it;
  it runs from the source tree and, with `LEDGISLATE_INSTALLED_PYTHON`, from
  an installed wheel;
- recursive mutation witnesses over every nested returned value, including a
  frozen-assignment bypass;
- byte-for-byte unchanged state after reads and previews;
- current versus historical results after a reset;
- atomic, revision-checked, epoch-checked and fingerprint-checked batches;
- typed errors.

Task 09.02 adds `test_batch_requests`:
- positive fixtures, including Unicode kept unnormalized;
- 22 negative fixtures: duplicate keys, invalid JSON or UTF-8, lone
  surrogates, schema 2 or missing, unknown fields including a state root,
  empty or missing operations, wildcard, `all` and duplicate gates, epochs
  for other gates, unnamed or unused cases, bad revisions, outcomes and
  operations, duplicate captures, and a blank ID;
- a two-case request previewed without writing, applied against its
  fingerprint and replayed from the CLI and the API;
- an atomic failure and a stale revision;
- selector resolution before application;
- standard-input transport.

Task 09.03 adds `test_batch_validation`:
- complete effect previews with evidence digests and resulting readiness,
  writing no objects;
- file bytes changed after review conflicting, then applied and replayed with
  their new digest;
- a ten-operation request whose tenth operation is stale leaving nothing
  cleared;
- competing writers publishing while a request acquires input, so the
  request succeeds when they touch another case and conflicts on the same
  case;
- withdrawn staged evidence rejecting the whole request;
- explicit pinned staging used by a JSON request;
- a preview that is no reservation.

Task 07.04 adds `test_reset_batches`:
- a valid multi-gate reset with fresh results and a fully enumerated preview;
- relabelling of pre-reset evidence and stale imported epochs refused;
- pre-reset tickets refused, whether the reset was in the same request or
  concurrent, while fresh tickets succeed;
- a mixed invalid batch publishing nothing;
- cancellation before publication;
- a crash after the intent was durable, resumed exactly once by retrying the
  identical request.

Task 07.05 adds `test_reset_actions`:
- resets before and after preparation;
- a reset published while the adapter verifies, leaving the observation
  unqualified;
- a reset after observation keeping the ordered finalization and its exact
  retries;
- a policy narrowing needing its exact acceptance and invalidating the
  preparation;
- an acceptance change staling results;
- closed cases refusing in-place reset and refresh through the CLI and
  batches, with a successor case taking the challenge.

G11.1 adds `test_actions_gate` ([actions gate](actions-gate.md)): real
processes, killed or with a closed stdout, around a local artifact
publication and a Git commit, with exactly-once consumption. Gate tests share
`tests/gate_processes.py`.

G07.1 adds `test_reset_gate` ([reset gate](reset-gate.md)): CLI and bulk
resets with a late result, staleness kept distinct from reset, and a competing
action observation, all as real processes.

## Where evidence lives

Since task 21.01, focused harness runs are written outside the checkout and
recorded with `tools/evidence_store.py record TASK DIR` in the self-hosted store
described in [development tooling](../tools/README.md#self-hosted-evidence);
completion text goes into the Queuetie `done` message. Earlier retained
evidence was imported from `verification/` with its digests checked. Task
21.01 adds `test_self_hosting`, which runs the tool against small real
repositories: import, replayed import, verification, changed and added tracked
files, recording, lookup, structure checks, backup and refusal of a store
inside the checkout.

## Selector checks

Task 06.01 adds `test_invalidation_selectors`: literal, prefix and glob fixtures
at the root and nested, zero-segment `**`, dotfiles, literal metacharacters and
backslashes, Unicode without normalization or case folding, non-UTF-8 names,
directory/file boundaries, rejected syntax, inert shell-like text, a
pathological pattern, set unions and exclusions with globals, and renames.

Task 06.02 adds `test_invalidation_changes`: every change kind, a byte-equal
rename across the unit/integration boundary seen by both sets, copies and new
files under a formerly empty glob, incomplete inventories, binary changes, a
missing Git object and a shallow clone compared by tree identity.

Task 06.03 adds `test_invalidation_projections`: 200 seeded random mutations
compared with an independent regular-expression oracle for two gates, unchanged
projections for unselected edits, empty-glob additions and absent literals,
mode changes, context, consumed results, contract and completeness, the
candidate and artifact modes, and exact-identity caching.

Task 06.04 adds `test_invalidation_coverage` against `examples/ledgislate.toml`:
integration-only changes, shared source, runner scripts and lockfiles, global
`.gitattributes`, unknown root configuration under both fallbacks, explicit
irrelevant docs, incomplete inventories, overlapping coverage, eight invalid
policies and irrelevance changes altering every rule identity.

Task 06.05 adds `test_invalidation_refresh`, the required witness on real
staged captures with the example policy: integration-only, shared source,
shared fixture, unclassified root file, irrelevant docs and exact-revert
refreshes.

Task 06.06 adds `test_invalidation_impact`: explanations of why unit was
retained and integration went stale, unknown changes, a preview that writes
nothing and leaves the case unrefreshed with index bytes and timestamp
unchanged, successive disk observations without a refresh, and rule-test
fixtures including a deliberately wrong expectation.

Task 06.07 adds `test_invalidation_performance`: 30 seeded random inventories
where indexed projections equal the reference for six contracts with and
without globals, index work counted as paths × selectors regardless of 500
gates, a 10,000-node graph where traversal visits only the nine downstream
consumes edges, exhausted budgets reported as incomplete or fully affected, and
a timed 20,001-path comparison printed with its workload.

## Evidence capture checks

Task 04.01 adds `test_evidence_capture`: exact UTF-8 storage without
normalization, invalid text, split multibyte chunks, empty-input policy,
shared objects for identical bytes, interrupted and failing streams, size
limits, a 64 MiB file read in bounded chunks, a file appended to while read,
overwritten and deleted sources, refused special files and tampered objects.
See [evidence capture](evidence-capture.md).

Task 04.02 adds `test_evidence_directories`: a literal manifest with nested,
zero-byte, executable, symlinked and newline-named entries and an empty
directory; a 60-level tree; escaping links and FIFOs refused; hard-link groups;
case and normalization collisions; population changes, edits and deletions
during capture; and a real concurrent writer.

Task 04.03 adds `test_evidence_lifetimes`: attachment versus blob identity,
directory handles, bindings unaffected by source edits but detecting missing
objects, recent versus abandoned staging, shared content kept while any
published reference remains, holds expiring and released, recently written
unrecorded objects, lock and pending-publication refusals, and eight concurrent
captures of identical bytes. Time is injected through `now` and file ages.

Task 04.04 adds `test_evidence_references`: moved, deleted, changed, exchanged
and replaced-by-directory files, permission loss on a file and its directory,
absent digests, remote and `file://` locators with sockets patched to fail, an
executable attachment that is never run, gates requiring retained or verified
evidence, and owned evidence reported corrupt versus missing.

Task 04.05 adds `test_evidence_provenance`: forged execution tags and receipts,
requests asking for execution, preserved and contradictory import claims, an
old report attached today, missing candidate IDs, verification that does not
change the origin, and manual-message policies. See [provenance](provenance.md).

Task 04.06 adds `test_evidence_inspection`: corrupt, missing, deleted-by-policy,
external-missing, withdrawn and intact evidence side by side; altered directory
members and manifests; read-only inspection of a read-only store; a lossy
summary never standing in for its deleted original; permanent withdrawal; the
same withdrawal applied to two qualifications; and a finalized action annotated
rather than rewritten.

## Identity and envelope checks

Task 02.01 adds `test_storage_identity`. Literal byte and digest fixtures cover
typed identity parsing, known SHA-256 vectors, unknown algorithms, hash mismatch,
canonical JSON ordering, Unicode, refused non-finite and fractional numbers,
record immutability, envelope round trips, unknown schema versions, retries,
reused operation IDs, identity collisions and reference resolution. See
[identities and records](identities-and-records.md). These pure rows do not
exercise files, locks or recovery, which belong to 02.02–02.04 and G02.1.

## State file checks

Task 02.02 adds `test_storage_files`, which runs against a real temporary
filesystem: actual permission denials, FIFOs, devices, symbolic links, exchanged
files, absent and substituted locks, and `flock` contention. Disk-full and I/O
errors are real `OSError`s injected at the `FileOps` call seam. Every test also
compares the process's open descriptors before and after. See
[state files](state-files.md). Publication and crash recovery remain 02.03–02.04.

## Publication checks

Task 02.03 adds `test_storage_publication`. It raises a fault at every named
checkpoint of a publication (intent, policy, projection, transaction, manifest,
root replacement and cleanup) and a real `OSError` from every individual sync,
link, replace and unlink call, then compares the complete loaded generation with
literal old and new states. A reader invoked at every checkpoint must see
exactly one of them. See [publication](publication.md). Abrupt process
termination and recovery are 02.04; paused concurrent readers are 02.05.

## Recovery checks

Task 02.04 adds `test_storage_recovery` and the child `tests/storage_worker.py`.
A real child process is sent SIGKILL at every publication checkpoint; the parent
then diagnoses, retries the same request and requires exactly one published
event and the original receipt. Other rows cover duplicate and mismatched
submissions, altered and ambiguous intents, edited staged files, a contradictory
root, and recovery workers competing for the lock through a process barrier.
See [recovery](recovery.md).

## Snapshot checks

Task 02.05 adds `test_storage_snapshots`. A real writer process is stopped by a
process barrier at five publication points while the test takes snapshots, which
must be the whole old or whole new generation. Other rows cover detached
immutable results, read-only directory trees, missing, corrupt and unreadable
projections, policies, history and evidence payloads, explicit rebuild through
the publisher, and edited or stale `LEDGER.md` views. See [snapshots](snapshots.md).

## Storage version checks

Task 02.06 adds `test_storage_versions`. Format 1 roots without a marker are the
oldest supported fixture. Because no migration is shipped, the upgrade engine is
exercised with two test-only steps from `tests/storage_worker.py`; a child
process is sent SIGKILL at every upgrade checkpoint and the upgrade is resumed.
Other rows cover newer-format refusal on every entry point, steps that try to
alter history, and backups with missing, altered and unreadable reachable
files. See [storage versions](storage-versions.md).

## Execution environment binding checks

Task 10.03 adds `tests/test_execution_environment.py`. It uses literal dimension
and gate-state expectations, independent SHA-256 expectations, real nonsecret
child processes and shared case publication. Variable/toolchain/platform/runner
flag/service/data changes invalidate only gates declaring those inputs, even
with identical source bytes. Missing inputs stay unknown; redacted values never
enter launch environments or durable receipts. Retry and workspace drift checks
keep source consistency, environment binding and process success separate.
See [environment inputs](execution-environment.md) for commands and scope.
Affected execution, invalidation, qualification, storage, bootstrap and
architecture regressions remain applicable. Later run/report consumers and
release platform matrices are not implied by these focused results.

## Structured report coverage checks (10.04)

Run `python3 -B -m unittest discover -s tests -p 'test_execution_reports.py' -v`
for the [structured report](execution-reports.md) contract and actual owned-import
publication boundary. The suite constructs independent expected/discovered/
executed fixtures, including zero cases, duplicate identities, omitted and failed
cases, required skips, merged shards, stale tickets/candidates, corrupt manifests
and truncated reports. Positive controls demonstrate a valid merged report can
qualify only after explicit result recording and selection. Real subprocesses
show that exit zero with missing cases cannot clear the gate, and that failed or
source-drifting execution cannot be hidden by an imported passing report.

Run the `test_execution_*.py` family and affected catalogue, policy, qualification,
readiness, storage, retention and codec regressions when these shared contracts
change. Validate import-layer dependencies and document links with
`python3 -B tools/check_architecture.py --root .`. Report tests use synthetic
matrix names to exercise coverage logic; those names do not stand in for actual
platform runs. The later public execution workflow and sequence gate retain
their own implementation and integration obligations.


## Captured execution workflow checks (10.05)

Run `python3 -B -m unittest discover -s tests -p 'test_execution_*.py' -v` and
`python3 -B tools/check_architecture.py --root .`. The public workflow worker
(`tests/execution_workflows_worker.py`) exercises the source CLI and `api.v1`
from outside the checkout: independent report serialization, policy-only
automatic clearance, explicit result choice, no-rule and report-required exit
zero, failed/interrupted attempts, original-ticket ordering across reimports,
late live results and late reports after reset, exact retry after source/report
path deletion, read-only inspection sentinels and independent integration-only
source edits. Its matrix names describe synthetic report rows, not inferred
platform runs. The standalone worker accepts an explicit absolute source path,
or `-` to use the installed package. Repeat it under an isolated environment
installed from a wheel built from the actual extracted source distribution.

Affected catalogue, policy, qualification/readiness, invalidation/reset,
storage/evidence retention, API, CLI and architecture regression tests also
apply. Document the exact build/install commands, source and installed identities,
worker outputs and failed attempts. Execution, evaluation and selection are
separate evidence; none is proof of unrelated later gates or release matrices.
See [workflow usage and receipts](execution-workflows.md).

The maintained installed check is
`python3 -B tools/run_execution_workflow_checks.py --output-dir /absolute/new/output`.
It builds an sdist, extracts it, builds a wheel from that extraction, installs
without a network into a fresh virtual environment, verifies every installed
runtime file against source, and runs the standalone worker through the installed
console script and Python API. Its `report.json` retains exact inner commands,
working directories, exit statuses and identities; logs remain beside it.
`test_execution_workflow_domain.py` additionally injects lost replies at each
publication phase, races exact report imports using the nonblocking writer-lock
contract, and verifies legacy-ticket and unlaunchable-process behavior.

## Execution sequence gate checks (G10.1)

Run `python3 -B tools/run_execution_gate_checks.py --output-dir /absolute/new/output`.
The [execution gate](execution-gate.md) combines retained source regressions with
independently inventoried source and installed public rows. It exercises the
begin/run/refresh environment bridge, partial staging, weaker workspace
observations, actual process failures, structured report-negative controls,
late results, result selection and nonexecuting inspection. Public journals
require exact expected/discovered/executed IDs and reject required skips, missing
footers and changed inputs. An installed wheel is built from an extracted sdist,
not directly from the checkout. The gate's report and nested reports retain actual
commands, inputs, outcomes and limitations; the command alone is not acceptance
evidence. Later release/platform obligations remain separate.

## Weight-limit response checks (22.03)

Run `test_weight_limit_responses.py`, `test_weight_limit*.py`,
`test_gate_weights.py` and the affected CLI, execution workflow, API and
architecture regressions. These include `test_cli_*.py`,
`test_execution_*.py`, `test_api_v1.py`, `test_scripting_*.py` and
`tools/check_architecture.py`. The response tests use real children through the
public CLI dispatcher with an injected monotonic duration. They check that an
advisory comes from recorded facts only. Execution capture requires Linux, so a
macOS run of these modules is not a pass. Record the Linux environment used.
See [maximum-weight policies](weight-limits.md#overruns-in-command-responses-task-2203).

## Evidence withdrawal checks (23.01)

Run `test_evidence_withdrawal.py` with `test_evidence_inspection.py`,
`test_cli_inspection.py`, `test_cli_input.py`, `test_batch_validation.py` and
`test_api_v1.py`. On a real state root through the public CLI dispatcher and
`api.v1`, it covers:

- a preview that writes nothing, then application with the exact fingerprint,
  with readiness, `status`, `evidence` and `history` afterwards and the bytes
  still stored;
- exact retries replayed, and a request ID reused with another reason, a
  second withdrawal and stale revisions refused as conflicts;
- stale previews and revisions refused without writing anything;
- a capture shared by two results of one case and a result of another case;
- refusal to attach a withdrawn capture through Python and `ledgislate apply`;
- a finalized case that stays byte-identical, with its action uses reported;
- hostile reason text stored exactly and escaped on output;
- an interrupted publication completed only by the same request ID;
- malformed input.

## Successor adoption checks (23.02)

Run `test_successor_adoption.py` with `test_cli_input.py`, `test_api_v1.py`,
`test_batch_validation.py` and `test_storage_versions.py`. With real Git
commits through the wrapped `git commit`, it covers:

- an integration-only edit after a commit (unit adopted; integration and the
  candidate-bound review stale);
- the adopted result's original candidate, provenance and evidence, with the
  predecessor and its action uses unchanged;
- `status` and `history` naming the origin, and retention holds from the open
  successor;
- exact retries, and staleness after a later edit;
- an unchanged follow-up and an exact revert, then a second commit that uses
  only its own results;
- open, observed-unqualified and withdrawn predecessors, `--no-adopt`, and a
  pass rerun after a reset carried with its epoch;
- a policy revision between cases, reconciled through `--predecessor-policy`
  and an explicit refresh;
- adoption through the Python `Batch`, `ledgislate apply` JSON and the
  refusal to adopt from anything but the case's own predecessor.

## Tracked catalogue checks (23.03)

Run `test_tracked_catalogue.py` with `test_cli_recording.py`,
`test_policy_revisions.py`, `test_successor_adoption.py` and `test_cli_input.py`.
With a real repository whose staged `GATES.md` is followed, it covers:

- `begin` recording the tracked blob;
- presentation-only, semantic and narrowing edits (the latter on a branch),
  reported by `status`/`check` before any refresh and applied with and
  without the named scope decision;
- a catalogue missing at the candidate;
- a commit that resets nothing and lets the successor adopt;
- configured filters and textconv that never run, a repository
  `ledgislate.toml` that is ignored, the state root's limit and the built-in
  ceiling;
- strict configuration.

## Per-gate exclusion checks (24.01)

Run `test_gate_exclusions.py` with `test_invalidation_coverage.py`,
`test_invalidation_impact.py`, `test_cli_analysis.py`, `test_policy_revisions.py`
and `test_catalogue_parser.py`. It covers:

- directory and pattern exclusions, with the rule and reason named;
- shared, declared and global inputs that are never excluded (overlaps
  reported);
- unclassified and globally irrelevant paths;
- contract identity, and malformed rules;
- with a real repository, `impact`, `check` and `status` naming the rule;
- a policy refresh that removes, then adds, an exclusion;
- `rules test` fixtures with exclusions and overlaps.

## Content normalizer checks (24.02)

Run `test_gate_normalizers.py` with `test_gate_exclusions.py`,
`test_invalidation_*.py`, `test_policy_revisions.py`, `test_tracked_catalogue.py`
and the architecture checks. It covers:

- whitespace-only and comment-only edits;
- docstring, doctest, pragma, shebang, encoding-line and byte-order-mark edits
  (all changed);
- parse and decode failures, mixed edits, binary and oversized files;
- contract identity and refused normalizers;
- with a real repository, `impact` naming the normalizer, gates staying
  current or going stale, raw identities still recorded, and exact reverts;
- a normalizer upgrade (`whitespace@1` to a test-registered `whitespace@2`) as
  a policy revision.

## Evidence budget checks (25.01)

Run `test_evidence_budget.py` with the retention modules
(`test_retention_*.py`, `test_domain_retention.py`,
`test_execution_retention.py`). The planner tests cover:

- stores below, at and above budget;
- packing before deletion, oldest first, stopping once met;
- operations limited to configured classes;
- held, pinned, unknown-age and clock-uncertain evidence;
- shared objects freed only with their last capture;
- age-driven steps counted first;
- the budget as part of the policy snapshot.

On a real store through `maintenance plan|apply` they also cover:

- applied deletions with the ordinary tombstones and receipt;
- an open case holding evidence and named in the shortfall;
- a pin taken after planning that drops its step;
- a changed budget refused at apply.

## Automatic maintenance checks (25.02)

Run `test_automatic_maintenance.py` with `test_evidence_budget.py`, the
retention modules and `test_cli_input.py`. On a real store it covers:

- the option off;
- a write over budget culling old evidence, reported on stderr and in
  `status`/`maintenance runs`;
- reads and previews never running it;
- an injected failure that leaves the trigger at exit 0 and is resumed by
  the next write;
- process death mid-run (`os._exit` at payload deletion) and recovery;
- a budget unreachable because of pins and an open case;
- a concurrent writer started during the run that completes after it.

## Blob session checks (30.11)

Run `test_blob_session.py` with `test_gate_normalizers.py`,
`test_tracked_catalogue.py`, `test_tracked_rules.py` and
`test_projection_service.py`. It covers:

- one `cat-file` process for normalized identities over 30 and 300 distinct
  blobs (three per blob before 30.11);
- every normalized identity equal to normalizing the bytes `git cat-file blob`
  returns;
- a repeat call answered from memory with no reads, and unavailable bytes
  never remembered;
- the session refusing a non-blob, refusing an oversized blob and staying in
  step, returning None for a missing object, refusing a malformed identity,
  and never serving a replacement object;
- the CLI's normalizing `impact` reading every blob through one session.

## Streaming candidate checks (30.10)

Run `test_streaming_candidates.py` with `test_candidate_materialize.py`,
`test_candidate_workspace.py`, `test_cli_workspace.py`,
`test_check_isolation.py` and `test_candidate_gate.py`. It covers:

- traced peak memory under 6 MiB while observing 8, 32 and 64 MiB files, with
  and without a store, and the retained object equal to the observed file;
- the same bound while materializing 16, 64 and 128 MiB store-backed
  candidates made of one repeated 4 MiB blob, read from the store once;
- a Git candidate with a 32 MiB blob named twice, streamed from one
  `cat-file --batch` session;
- a write failure partway through leaving no destination and no staging
  directory, and a later attempt succeeding;
- an existing destination still refused, untouched.

`test_candidate_materialize.py` forges blob bytes through the streaming
session now. Private execution, which materializes inside Linux process
capture, is skipped on macOS.

## Request index checks (30.09)

Run `test_request_index.py` with `test_storage_recovery.py`,
`test_storage_publication.py`, `test_storage_snapshots.py`,
`test_storage_repair.py` and `test_fault_matrix.py`. It covers:

- directory entries listed and history files opened by a new write, a retry
  of the latest request and a retry of the first, at 10, 100 and 500
  transactions: the same at every size;
- replays, body conflicts and unknown requests answered identically with and
  without the index, a retry through `submit`, and the next write rebuilding it;
- an index lagging the head (a writer that died before indexing): the scan
  still replays, and the next write indexes the tail;
- a root without an index: its next write claims every transaction and
  indexes them;
- a dead writer's temporary swept from `writer-staging/`, an older one beside
  the history left to explicit recovery, which removes it.

`test_storage_recovery.py`'s orphan-branch cases refuse through the claim
fallback, `test_storage_publication.py` counts the claim's link and sync, and
`test_lock_ordering.py` now expects a dead writer's temporaries beside the
history to survive publication and be removed by explicit recovery, while
live temporaries of other processes are never touched by either.

## Case scoping checks (30.08)

Run `test_case_scoping.py` with `test_storage_performance.py`,
`test_qualification_cases.py`, `test_successor_adoption.py`, `test_api_v1.py`,
the `test_batch_*.py` modules and `test_pure_reads.py`. It covers:

- projection opens for one case among 1, 120 and 1,000 cases through the CLI
  (`status` by repository and by ID, `check`, `evidence`, `done`) and the
  Python API (a snapshot and a batch): the same at every size, and none for
  the `cases` listing;
- after every step of a workflow (recording, a case opened unselected,
  selection and reselection, closing, a successor with adoption, a batch over
  two cases, a reset), the lazy book, every context's current case and
  history, and the listing equal a full decode, and the writer's index is
  stored;
- a damaged unrelated projection leaving the named case, the repository's
  current case, recording and the listing working while a full decode still
  refuses, and the case's own damage refused;
- reads leaving the state root unchanged, with the index answered in memory.

`test_storage_performance.py` now asks for every case explicitly when it
expects a damaged projection to be refused.

## Hook capture checks (30.07)

Run `test_hook_capture.py` with `test_candidate_invocation.py`,
`test_candidate_discovery.py`, `test_hooks_pre_commit.py`,
`test_git_commit_races.py`, `test_git_mode_matrix.py` and
`test_git_commit_wrapper.py`. It covers:

- the staged-only capture equal to the native private-repository capture
  (content identity, inventory, context, provenance and materialization) for
  partial staging, deletions, intent-to-add, symlinks, executables, untracked
  files, unborn and detached HEADs, an alternate index, an empty change and
  `-m`/flag argv, with and without retention;
- the hook's capture with 0, 16 and 64 MiB tracked binaries running the same
  number of Git processes, fewer than 40, and reading no object bytes;
- selection modes and `--amend` still running native Git;
- a missing object refused with the native path's error;
- discovery in one batched `rev-parse` plus the top level and HEAD, and its
  per-query fallback for a repository path containing a newline.

## Readiness scaling checks (30.06)

Run `test_readiness_scaling.py` with `test_qualification_readiness.py`,
`test_qualification_satisfaction.py`, `test_reset_propagation.py` and the
`test_domain_*`, `test_graph_*` and `test_qualification_*` modules. It covers:

- every assessment equal to the algorithm before 30.06 (satisfaction over a
  rebuilt case book, edges scanned per gate) over 40 randomized populations of
  up to 40 gates with requires and consumes edges and chains, passes and
  failures, waivers and not-applicable decisions with and without expiry,
  replaced consumed results, and withdrawn or missing evidence;
- per-gate readiness equal to the independent reference model
  (`spec/reference_model.py`) over 60 randomized decision-free populations
  (the model has no waivers or not-applicable decisions), with and without
  unusable evidence;
- one evaluation, one qualification validation and a fixed number of passes
  over the graph's edges at 200, 800 and 3,200 independent and chained gates
  (two, three and one pass per gate before 30.06).

## Inspection verification checks (30.05)

Run `test_inspection_checks.py` with `test_evidence_inspection.py`,
`test_cli_inspection.py`, `test_evidence_gate.py` and
`test_storage_integrity.py`. Counting reads of object files and derivation
records, it covers:

- one message inspected: its object read once (twice before 30.05);
- a directory: its manifest read once (three times before) and each distinct
  file object once;
- twenty captures of identical bytes inspected together: one object read;
- a packed object: its pack read once;
- derivation records read once per operation, not once per capture;
- a shared inspection reporting exactly what separate inspections report for
  owned, shared, corrupt (also when shared), missing, deleted, withdrawn,
  derivative and damaged-directory captures and an unknown ID;
- a new inspection seeing damage done after an earlier one.

## Batch builder checks (30.04)

Run `test_batch_builder.py` with `test_api_v1.py`, the `test_batch_*.py`
modules and `test_scripting_*.py` (the installed rows with
`LEDGISLATE_INSTALLED_PYTHON`). It covers:

- every refusal and every built request equal to the builder before 30.04,
  which parsed the whole request on each operation, over 60 randomized call
  sequences with invalid cases, outcomes, gates, epochs, files, actors,
  imports, predecessors, request IDs and `expected` entries, and replayed
  with `expected` naming exactly the touched cases so complete requests are
  compared byte for byte;
- the built request identical to parsing its own JSON;
- one admission per operation while building and one parse of the final
  request, at 100, 300 and 900 operations.

## Materialization lookup checks (30.03)

`test_candidate_materialize.py` materializes store-backed file sets of 1,000,
4,000 and 12,000 files with the inventory's entries wrapped to count passes:
the count is the same at every size (one pass per path before 30.03), and every
file is written. Run it with `test_candidate_gate.py`, `test_check_isolation.py`
and `test_execution_runner.py`.

## Projection service checks (30.02)

Run `test_projection_service.py` with `test_invalidation_performance.py`,
`test_invalidation_refresh.py`, `test_gate_normalizers.py`,
`test_gate_exclusions.py`, `test_execution_environment.py` and
`test_operation_traces.py`. It covers:

- the production `gate_projections` equal to the plain per-gate `project`
  over randomized catalogues (declared, normalized, excluding, candidate and
  artifact gates, required and optional, consumed selections, missing context)
  and inventories with unclassified paths, with and without content for
  normalizers;
- `project_indexed` equal to `project` when a global set has exclusions or
  is also a gate's own set (it differed before 30.02);
- one inventory digest per call, and set matching that does not grow with
  the gate count, at 10 and 100 gates over 200 and 1,000 paths.

`test_operation_traces.py`'s `sets-ignored` mutation now breaks the shared set
index, which is what production selects through.

## Proposal scaling checks (30.01)

Run `test_proposal_scaling.py` with `test_retention_holds.py`,
`test_budget_reporting.py`, `test_budget_accounting.py` and
`test_retention_maintenance.py`. It covers:

- a counting oracle: `propose` walks the attachments a constant number of
  times at 100, 1,000 and 5,000 objects (once per object before 30.01);
- each row's derivatives equal a brute-force join over randomized stores with
  shared objects, chains of derivatives, unknown originals, a lease and a pin,
  and the rows are exactly `proposal_objects`;
- the budget check's stored total equal to the plan's before and after
  packing and payload deletion, with case loading and proposal building
  patched to fail.

## Budget reporting checks (29.03)

Run `test_budget_reporting.py` with `test_automatic_maintenance.py`,
`test_cli_envelopes.py`, `test_budget_accounting.py`,
`test_evidence_budget.py`, `test_retention_maintenance.py` and
`test_retention_holds.py`. It covers:

- no report and no `status` budget without `max_bytes`;
- `status` below, at and over the budget, with the plan's stored total;
- a write within budget reporting nothing new in either mode;
- a write over budget without automatic maintenance: the `--json` envelope's
  `budget` member with an unchanged outcome and empty stderr, the human
  stderr warning, and no report from reads, `maintenance plan` or a replay;
- a pinned store that can never meet its budget with automatic maintenance:
  the shortfall and its holds after a run that packed something and after
  one that reclaimed nothing, the envelope member, and `last_automatic` in
  `status`;
- payload-read and compression sentinels showing the check and `status`
  read and compress nothing.

## Capture retry checks (29.01)

Run `test_capture_retry.py` with `test_capture_limits.py`,
`test_evidence_capture.py`, `test_evidence_lifetimes.py` and the execution
output tests. It covers:

- message, file and directory captures killed (`os._exit` in a CLI
  subprocess) after streaming but before publishing, and a standard-input
  capture killed with SIGKILL mid-stream, each retried at once with the same
  request ID: one capture record, a replay on the next retry, and only the
  dead attempt's temporary left for reclamation (all fail on the previous
  code with "cannot create staging file: File exists");
- different bytes under an already captured request still conflicting;
- reclamation sweeping unlocked capture and execution-output leftovers past
  the grace period, keeping young ones, and never sweeping a live capture or
  process output that has been silent longer than the grace period;
- a concurrent attempt of the same request that records the capture first,
  compared like any other retry.

Execution output is exercised through `ExecutionOutput` directly, since
process capture runs only on Linux.

## Budget expansion checks (28.04)

Run `test_budget_expansion.py` with `test_budget_incremental.py`,
`test_budget_accounting.py`, `test_evidence_budget.py` and
`test_retention_maintenance.py`. It covers:

- the reviewed example (two 100-byte objects packing to 12 and 108 bytes
  against 112), reported as 120 bytes and a shortfall rather than as met;
- an incompressible object never chosen as a budget pack;
- bounds replaced by estimates oldest first, only as far as the budget needs,
  and none for a generous budget;
- equivalence with a planner knowing every saving when some objects grow,
  with the lazy figure never below the exact one;
- a real store with compressible and incompressible reports whose apply
  receipt reports `stored_bytes_after`, within the plan's bound.

`test_budget_accounting.py` now expects an at-budget plan with packing due by
age to estimate, and one with nothing due to read and compress nothing.

## Retention class checks (28.03)

Run `test_retention_classes.py` with `test_run_evidence.py`,
`test_retention_holds.py` and `test_evidence_budget.py`. Through the batch
protocol, one staged capture is cited by several results. It covers:

- a capture cited by a non-deleting `summary` gate and a deleting `default`
  gate in one case, kept through plan and apply (the same capture cited by
  the deleting gate alone is deleted);
- the same across two cases;
- a failing and a passing citation, where the `failing` schedule outlasts
  `bulky`;
- a budget that cannot delete a capture its least lossy class keeps.

## Failure order checks (28.02)

Run `test_failure_order.py` with `test_run_evidence.py`. With a fixed clock,
so that every command runs in the same whole second, it covers:

- the reviewed probe, a pass closed and then a failure closed at the same
  time, which keeps the failure held and its captures out of a plan;
- a failure and then a pass in the same second, which releases the hold;
- different seconds in both orders;
- strictly increasing close sequences within one second;
- the conservative rule for finalized and pre-28.02 closes, without a
  sequence.

## Pack ownership checks (28.01)

Run `test_pack_ownership.py` with `test_streaming_representations.py`,
`test_storage_representations.py`, `test_retention_deletion.py` and the
`Representations` and `Retention` classes of `test_fault_matrix.py`. It covers:

- the reviewed race, where a whole pack publishes and removes its loose
  originals between the sweeper's start and its lock, and the pack is kept;
- a concurrent sweep at every phase of a live pack, which keeps it, or is
  refused while the writer lock is held;
- death after the `writing` intent and after the pack is written, rolled back
  by recovery with every original intact;
- a failed write publishing nothing and releasing its intent;
- an orphan pack still swept;
- an interrupted rewrite dropped before its locators move and finished after.

## Run evidence checks (27.06)

Run `test_run_evidence.py` and `test_self_hosting.py` with
`test_evidence_budget.py`, `test_retention_maintenance.py`, `test_cli_input.py`
and `test_api_v1.py`. `test_run_evidence.py` covers:

- a development run recorded and closed, aging by gate class (bulky captures
  deleted at 60 days while the summary is only packed);
- a historical import that keeps `imported_report` provenance, is classed
  `failing` and is reclaimed after 365 days;
- closed import evidence reclaimed while active, pinned and shared evidence
  stays protected, with the budget shortfall naming them;
- unresolved failures held until a passing successor, or accepted by name;
- retried `record` and `stage` reusing their captures, and conflicting on
  different evidence;
- a record killed before publication, retried with no second capture;
- a retention class change that is presentation-only;
- `Qualification.close` through the Python API.

`test_self_hosting.py` runs `tools/evidence_store.py` against small real
repositories: imports, runs, replays, `show`, `check`, backup and restore. It
also adopts a record published before 27.06, which then ages out under the
self-hosting retention policy while `verify --payloads` stays clean. It
stops the helper before the batch applies, after the batch publishes but
before closing (28.05), and after closing. Each retry ends with one closed
case holding one result per gate, no extra capture once the batch has
published, and a replay on the next run. For run identity (29.02) it records
identical content passed and then failed (a silent replay of the pass on the
previous code), with a changed note, and repeated identical assertions that
each replay their own run; a run recorded by the helper as of 591c0e2, which
replays only for the same assertion; `--run` reuse and refusal of a changed
outcome or content; and a record stopped before closing and retried with
another outcome.

## Bounded-memory streaming checks (27.04)

Run `test_streaming_memory.py` and `test_streaming_representations.py` with
`test_storage_representations.py`, `test_retention_maintenance.py`,
`test_storage_backups.py`, `test_storage_versions.py`,
`test_portable_records.py` and `test_storage_integrity.py`.
`test_streaming_memory.py` captures a 160 MiB incompressible report through the
CLI. Then, each in a fresh interpreter, it estimates, verifies, packs, verifies
the packed member, reads the capture, runs `verify --payloads`, exports and
backs up, asserting that peak resident memory stays within 48 MiB of an idle
interpreter. Set `LEDGISLATE_SHOW_MEMORY=1` to print each figure. It is skipped
without free space for several copies. `test_streaming_representations.py`
covers:

- streamed compression equal to one-shot `zlib.compress`, so packs keep their
  bytes;
- multi-chunk round trips and a pack in the earlier format;
- estimates equal to stored members;
- a write failure mid-pack and an altered original aborting the pack, leaving
  loose originals;
- a member corrupted when verified, rolled back by `recover_packs`;
- a truncated pack never treated as original evidence.

## Incremental budget planning checks (27.03)

Run `test_budget_incremental.py` with `test_budget_accounting.py`,
`test_evidence_budget.py`, `test_retention_maintenance.py` and
`test_automatic_maintenance.py`. It covers:

- the same pack, delete and derive steps, status and shortfall as a planner
  knowing every saving, over 40 random stores of 300 objects with shared
  objects, holds, classes, unknown ages and age-driven steps, each at seven
  budgets; no estimate below or at the budget and none made twice;
- a 5,000-object store 2,500 bytes over budget estimating three objects,
  whether packing is due by age or by the budget;
- an unreachable budget estimating only packable objects and naming the holds;
- shared objects counted once and freed with their last capture;
- with a real store of 20 old captures, a small shortfall compressing one
  object, then applied and met;
- a pin and a new write between plan and apply, the pinned capture dropped;
- an apply killed after its tombstones, resumed with one receipt, then
  replayed.

## Budget accounting checks (27.02)

Run `test_budget_accounting.py` with `test_evidence_budget.py`,
`test_automatic_maintenance.py`, `test_retention_maintenance.py` and
`test_retention_gate.py`. With sentinels on loose-object and pack reads and on
`zlib.compress`, it covers:

- below- and at-budget plans reading no payload (only a directory manifest)
  and compressing nothing, also once packing is due by age, and estimates
  starting one byte over;
- the accounted total equal to reading and verifying every unique object,
  with a duplicated capture counted once and loose and packed objects mixed;
- over-budget planning still estimating packing;
- automatic maintenance after many small writes reading no pre-existing
  payload and compressing nothing;
- a damaged directory manifest and a missing object.

## Capture limit checks (27.01)

Run `test_capture_limits.py` with `test_evidence_capture.py`,
`test_cli_input.py`, `test_storage_performance.py` and `test_api_v1.py`. It
covers limit precedence and the operator and built-in ceilings; file, directory
(aggregate) and streamed standard-input limits at and above the limit, each
refusal leaving no capture record or temporary file; the same limit through the
API; a capture killed mid-stream that never becomes evidence and whose
temporary file `reclaim` removes after the grace period; and, where 4 GiB are
free, a sparse file larger than 1 GiB refused by default and captured with
`--max-bytes`.

## Tracked rules checks (26.01)

Run `test_tracked_rules.py` with `test_tracked_catalogue.py`,
`test_cli_analysis.py`, `test_invalidation_coverage.py` and
`test_successor_adoption.py`. It covers:

- every rules narrowing kind, broadening without narrowings, and strict
  revision records;
- `begin` freezing the candidate's rules and `status`/`check`/`history` naming
  their source and blob;
- a broadening edit reported as pending and changing nothing until refresh,
  then staling only the affected gate;
- a narrowing edit on a branch refused without, with part of, and with extra
  named decisions, then applied and recorded;
- rules arriving through a real `git merge`;
- rules missing, unparsable, not classifying themselves, or leaving a gate's
  input set undefined at the candidate;
- each machine-local table refused in the tracked file, and state root rules
  refused while following;
- a commit that resets nothing, successor adoption under unchanged rules and
  `--predecessor-policy`;
- configured filters and textconv that never run, the state root's limit and
  the built-in ceiling;
- `rules test --rules FILE`, and a case that keeps its rules after the state
  root stops following them.

## Hook installation checks (14.01)

Run `test_hooks_install.py` with real Git. Repository and state paths contain
spaces. It covers:

- common-scope install, real commits through the quoted forwarders, status and
  uninstall, with an unrelated hook and Git config preserved;
- scope mismatch and unknown names refused;
- existing hooks refusing the whole request with instructions;
- edited owned hooks left in place;
- an interrupted (partial) installation recorded and removed;
- `core.hooksPath` with spaces, including the created directory being removed;
- linked worktrees sharing the common scope unless one configures its own.

## Pre-commit candidate checks (14.02)

Run `test_hooks_pre_commit.py` with real Git and the installed forwarder. It
covers:

- a wrapped commit passing the hook check and being finalized only by the wrapper;
- a manually composed hook that modifies the index being refused, with the
  wrapped commit aborted;
- wrapped and plain commits with alternate indexes;
- `-a` selection as the effective candidate;
- plain commits with a named case: passing without any record, a modified
  candidate refused, and stale evidence reported as not ready;
- `--no-verify` and context-free commits bypassing or skipping the check;
- an action without its case, and a hand-off for another state root.

## Post-commit observation checks (14.03)

Run `test_hooks_post_commit.py` with real Git and the installed forwarder. It
covers:

- a prepared plain commit finalized by the hook, with duplicate callbacks
  changing nothing;
- wrapper and hook observations converging on one record;
- a mismatched commit recorded `observed-unqualified`;
- a state-root write failure (injected publication failure) leaving a pending
  spool entry that `hooks replay` finishes;
- an interrupted post-hook (an interrupt at finalization) leaving a replayable
  entry that a later duplicate callback finishes;
- an unwritable state root reported as an existing commit with exact
  reconciliation advice, recovered afterwards;
- multiple open, prepared cases never receiving an unmatched commit;
- unmatched entries discarded explicitly, while pending ones cannot be.

## Merge hook checks (14.04)

Run `test_hooks_merge.py` with real Git and all four commit and merge hooks
installed. It covers:

- wrapped and plain automatic merges checked by `pre-merge-commit` and
  finalized by `post-merge`, with the record compared to the wrapper receipt
  and to the expected commit, parents, ref and tree;
- a merge of a moved source tip refused before the merge commit;
- an unnamed plain merge recorded as unmatched;
- a conflicted merge whose concluding commit goes through
  `pre-commit`/`post-commit`, including a refusal before the resolution is
  captured;
- wrapped and plain fast-forwards observed afterwards;
- a staged squash never consumed, and its commit finalized;
- `hooks status` coverage limited to owned, unchanged hooks.

## Rewrite relation checks (15.01)

Run `test_domain_lineage.py`. Its fixtures come from real Git: amend, rebase
and an interactive fixup squash, with mappings as Git's own post-rewrite input
reported them, plus explicit split and drop mappings. It covers:

- shapes and operation limits;
- verified amend actions;
- duplicate exact mappings;
- conflicting relations within and across events, and their resolution;
- cycles and object formats;
- missing objects making verification unknown;
- transitive reuse basis, strict encoding, and the module's isolation from
  cases and gate selections.

## Rewrite import checks (15.02)

Run `test_rewrite_import.py` with real Git. A plain post-rewrite hook passes
Git's actual input to the importer and keeps a copy of the bytes. It covers:

- amend, rebase and interactive fixup-squash callbacks;
- a dropped rebase commit getting no invented relation;
- explicit split and drop imports with a missing object, replay and a
  conflicting mapping;
- exact recording without branch or HEAD heuristics;
- native input refusals, including the extra-field version policy;
- mapping-file version and shape refusals;
- an interrupted publication that is recovered and finished once.

## Reconciliation and lineage view checks (15.04)

Run `test_rewrite_reconcile.py` with real Git. It covers:

- forward and backward views, with labels through a branch rename and
  deletion, and receipts unchanged;
- object loss after `gc --prune=now`;
- a missed amend recovered only from an applied, unambiguous reflog hint, then
  reused;
- expired reflogs producing nothing;
- ambiguous multiple mappings staying unresolved;
- retained spool records reconciled;
- conflicting concurrent imports recording exactly one relation.

## Rewrite reuse checks (15.03)

Run `test_rewrite_reuse.py` with real Git. Its catalogue has four gates:
content-only, whole-tree, `parents`-sensitive and `message`-sensitive. It
covers:

- a message-only amend, including provenance and an exact replay;
- a byte-equal tree with changed parents, and a rebase onto a changed base;
- a whitespace-only patch-id collision, which is suggested but refused
  without a relation and not reused even with a claimed one;
- squash and split reuse limited to exact per-gate inputs;
- source and target reset epochs surviving the mapping.

## Checkout and rewrite hook checks (14.06)

Run `test_hooks_rewrite_checkout.py` with real Git and the owned forwarders. It
covers:

- branch checkouts recording label and tip hints, while file checkouts record
  nothing and identical observations collapse;
- amend and rebase mappings imported as lineage only;
- a lost callback (storage failure) spooled, then converging with a manual
  import and `hooks replay`;
- refused input kept until discarded;
- a nested hook doing nothing;
- the forwarders' isolation from execution and compaction code.

Every row checks that evidence, selections, executions, preparations and
actions are unchanged.

## Reference-transaction checks (14.05)

Run `test_hooks_reference_transaction.py` with real Git and the installed
forwarder. Process barriers come from the 12.05 race fixture. It covers:

- a wrapped commit's ref update checked and then finalized;
- a multi-ref `update-ref --stdin` transaction with a wrong outcome refused
  as a whole;
- the prepared outcome passing, and an aborted transaction only reported;
- unrelated refs and token-less updates never blocked, with the explicit
  policy shown in `hooks status`;
- a stale token not matching after the transition;
- a reset during the wrapped Git refused at the ref update, giving a
  verified abort;
- a token-less competing writer not blocked, and a competing writer that
  inherits the token refused;
- a held ledger writer lock never blocking the callback (post-commit spools,
  then replays);
- nested callbacks inside a wrapped commit.

## Release-acceptance gate checks (G19.1)

Run `python3 -B tools/run_acceptance_gate_checks.py --output-dir /absolute/new/output`
with an interpreter that has `setuptools>=77`. The
[acceptance gate](acceptance-gate.md) runs `test_acceptance_gate.py`. That is
one story through the public boundary: qualification, invalidation and reset;
script and CLI agreement; a wrapped commit and a hook-accounted amend with
lineage; and maintenance deletion with verified history, backup and restore.
It runs with the 19.0x product modules, from source and from an installed
wheel. The documentation and requirement audits run from source. The
abrupt-death matrix keeps its own outcomes. Outstanding release-platform rows
are listed in the gate document.

## Runtime and platform rows (20.01)

Run `tools/run_platform_row.py` once per host, interpreter and Git, with that
row's interpreter. Pass `--build-python` (the same version with
`setuptools>=77`) and optionally `--git`. The
[platform matrix](platform-matrix.md) gives the exact command, the retained
identities and the executed and unexecuted rows. Each row builds and installs
the wheel from a snapshot outside the checkout, then runs every test module
through the shared journal. The installed-distribution tests use that exact
wheel. A skip passes nothing. The one exception is a skip with a reason
declared in `tests/platform_support.py`: execution capture off Linux, or
non-UTF-8 names where the filesystem refuses them. If the row's own
interpreter confirms the host really refuses that capability, the row is
reported as `qualified_except_unsupported`, never as a plain pass.
`test_platform_matrix.py` checks the tool's accounting in a small real
checkout.

## Release build (20.02)

Task 32.05 adds `test_release_pinning`: real CLI processes and public API opens
refuse a newer format with both versions named, while entry names, inode/mode,
timestamps and file bytes remain unchanged. It checks read and write commands,
no backup destination or evidence side effects, and read-only admission of
unmarked, format-1 and format-2 roots. Set `LEDGISLATE_INSTALLED_PYTHON` to repeat
these witnesses with the actual tagged wheel outside the source import path.
The release-builder tests also freeze a separate Git checkout, proving that
`--source-root` chooses its inputs and that a partial archive build never passes.
Tagged release acceptance still requires the complete build and installed
acceptance, not these focused cases alone.

Run `tools/build_release.py --output-dir <new absolute> --build-python <python
with build and setuptools>=77>`. The [release build](release-build.md) checks
three things against one frozen copy of the tracked inputs. The source ZIP and
the sdist must equal it in bytes and modes, and the wheel must hold exactly
the runtime package. The wheel is installed offline and smoke-tested. The
complete suite then runs from the extracted sdist, with the installed tests
using that exact wheel, and the acceptance modules run against the
installation. `test_release_build.py` checks the input selection and the
verifiers with real archives.

## Delivered-archive verification (20.03)

Run `tools/verify_archive.py --archive <zip> --tested-inputs <tested
inputs.json> --output-dir <new absolute> --build-python <python>`.
[Archive verification](archive-verification.md) records the checksum
outside the archive and checks member safety. Its difference report
separates production differences, which fail, from tracker-only closure
updates. The archive is then extracted afresh, and Queuetie's strict generated
check, the architecture check, the artifact-sensitive modules and an
offline-installed wheel built from the extraction all run on it.
`test_archive_verify.py` covers member safety, the difference report and
extraction with real ZIP files.

## Closure audit and operational handoff (20.04)

`test_handoff.py` runs each workflow in the [operational handoff](handoff.md)
through the real executable, and requires every executed command shape to
appear in that document. The workflows are initialization, backup, restore,
verification and rebinding, hook installation, spool recovery and removal, a
reviewed reset, and rule testing with a reviewed policy refresh.
`test_closure_audit.py` checks `tools/audit_closure.py` against a stand-in
launcher. It flags weak completions, gate and prerequisite violations and
failing strict checks, lists pending work, and splits deliverable manifest
differences into production and tracker-only changes.

## Release gate (G20.1)

The [release gate](release-gate.md) runs the release members' tools as one
procedure. First a tested build on the minimum interpreter, then a
tracker-only closure and the delivered archive. Then `verify_archive.py
--complete` runs on every claimed platform row, and the closure audit
finishes. Failed attempts are kept. Unexecuted rows remain blockers for any
release that claims them.

## Documentation audit (19.05)

Run `test_documentation_audit.py`. It keeps the documentation truthful about
what is delivered:

- every `ledgislate` command, subcommand and option shown in the docs, README
  and example guides exists in the CLI, including commands continued over
  several lines and the command table in [cli](cli.md);
- no stale proposal or planned-work label remains on delivered behaviour. Reserved configuration tables are labelled reserved,
  and no document claims a universal platform guarantee;
- the rule grammar (selector forms, `unknown_changes` values), retention
  operations, reset options and batch request fields agree with their parsers
  and across files. Example and documented batch requests parse with the real
  request parser. Every field of the snapshot example is a real snapshot field.
  The documented error codes are exactly the codes the product defines.
  Documented Python parses and imports only real names. Local links resolve;
- every task cited in the docs is catalogued, every test module is named by
  some document, and every module a document names exists;
- the requirement-to-test audit rejects missing owners: negative controls
  remove a row's integrated witness, reference a nonexistent test, drift a
  requirement row from its JSON source, cite an uncatalogued task and add an
  undocumented test module, and each is caught.

### Other maintained modules

Modules owned by earlier tasks that no section above names:

- `test_bundle`: maintained plan integrity and archival controls (00.x
  tooling); not runtime qualification;
- `test_seed_plan`: the frozen seeder leaves no partial tracker when an
  external tool fails;
- `test_specification`: the independent specification subset;
- `test_domain_replay`: seeded domain transitions against independent scalar
  bookkeeping (01.x);
- `test_foundations_build`, `test_foundations_integration`,
  `test_foundations_inventory` and `test_foundations_runner`: the foundations
  gate's artifact integrity, integrated executables, independent case
  accounting and subprocess journals;
- `test_execution_values` (10.02), `test_execution_retention` and
  `test_execution_gate_harness` (G10.1): stored capture values, output
  references across case updates, and gate accounting controls.

## Abrupt-death matrix checks (19.04)

Run `test_fault_matrix.py`; its classes can run in parallel. The module writes
a `sitecustomize` audit hook that, in a real `ledgislate` process, counts each
mutating file operation under the state root or the repository and each launch
of the external Git action. The hook sends the process SIGKILL just before
boundary K. An uninterrupted baseline gives the number of boundaries N and the
expected outcome. For every K below N:

- the exact start state is restored (the repository keeps its `.git` so its
  registration holds), and the command is killed at K;
- `recover` on a private copy and on the real state produce the same output
  and the same files: the same recorded generation recovers the same way;
- the exact request is retried. Readiness, every gate's satisfaction, the
  results, evidence availability, history, commits, the HEAD tree and the
  pin file then equal the baseline, and `verify --payloads` passes.

Scenarios:

- publication: message, file and whole-batch results, and a reset;
- action handoff: a wrapped commit, including death just before Git runs; a
  wrapped automatic merge; a fast-forward; a squash, both its staging and
  the commit that concludes it; and the `--continue` that concludes a
  conflicted merge after its resolution was captured and requalified. A death after the
  launch intent but before Git ran retries as `pending` and never reruns Git;
  diagnosis says it did not happen, and a new request performs it once;
- retention: payload deletion, a pin, `maintenance apply`, lossless packing
  and a lossy derivative. Conflicting
edits by independent processes: evidence bytes changed before the retry,
the index changed before the retry (the edit is never committed under the
old qualification), and two `recover` processes racing two retries. Every
outcome is retained as JSON lines in `LEDGISLATE_TRACE_DIR`.

The maintained failpoint matrix (`test_storage_publication`,
`test_storage_recovery`), the coherent readers (`test_storage_snapshots`)
and the GC, pin, result, reset and action races (`test_lock_ordering`,
`test_retention_maintenance`, `test_git_commit_races`,
`test_action_reconcile`, `test_reset_epochs`) run beside it.

## Git mode matrix checks (19.03)

Run `test_git_mode_matrix.py` once per Git executable. Set
`LEDGISLATE_MATRIX_GIT` to an absolute Git, which is placed first on PATH for
the product and the test. Set `LEDGISLATE_TRACE_DIR` to retain the version
each test used. Every row runs real `ledgislate` and Git processes:

- nine commit modes in three styles: staged, `-a`, pathspec, `--only`,
  `--include`, `--amend`, detached HEAD, the first commit on an unborn branch
  and an explicit alternate index; wrapper only (no hooks), hooks
  only (`action prepare`, then plain Git with the case and action named),
  and combined. In each, the tree and parents equal what plain Git produces
  from the same state in a private copy with hooks disabled. The ref moves
  once, one record is finalized, earlier receipts are unchanged, and an
  amend is recorded as lineage;
- four merge modes in three styles: automatic merge, fast-forward, squash
  and a conflicted merge. A conflicted merge started by plain Git is the
  reported limitation (resolution not captured, concluding commit refused);
- bypass probes: an unnamed plain commit is unmatched; with hooks disabled a
  named commit is unseen until `action reconcile`;
- reset overlap: refused by the wrapper, by `pre-commit`, and, despite
  `--no-verify`, by the reference transaction. With hooks disabled the
  commit stands and is observed `observed-unqualified`;
- rebase lineage from the post-rewrite hook, and with hooks disabled only
  after `rewrite import --post-rewrite rebase`;
- distinct limitations: `--patch` is refused before Git; `hooks status`
  lists what is not covered; `commit-modes` states hook and hosted coverage;
  and a hosted merge is observed as imported.

Executed with Git 2.54.0 and Apple Git 2.50.1 on macOS, and Git 2.43.0 on
Linux.

## End-to-end workflow checks (19.02)

Run `python3 -B tools/run_workflow_checks.py --output-dir /absolute/new/output`
with an interpreter that has `setuptools>=77`. It runs
`test_end_to_end_workflows.py` with script/CLI equivalence, batch resets and
CLI recording. They run from source,
then from a wheel built from the extracted sdist and installed offline. Every
workflow is a real `ledgislate` process, or a script that imports only
`ledgislate.api.v1`. The module covers:

- the [executed blocks of the workflow guide](workflows.md), run unchanged
  under `sh -eu` with only their documented placeholders supplied: minimal
  patch qualification ending in the wrapped commit; an integration-only edit
  that retains unit, then a shared fixture edit that stales both; an explicit
  reset whose late result stays historical, then `reset --all`; branch evidence
  linked into an integration case, kept when the target moves while integration
  and review go stale; and a conflicted merge whose resolution is refreshed,
  requalified, continued and finalized once;
- message, file and directory evidence in one worktree, and an independent
  case in a second worktree of the same repository;
- a whole batch whose last operation is invalid. It publishes nothing, writes
  no capture, and reports no publication. Then the public Python API and the
  JSON CLI produce the same preview fingerprint, a published receipt and its
  exact replay, and the same readiness;
- four rounds of a racing result and reset, each consistent with the epochs
  history records;
- history and evidence after `maintenance apply` deletes the payloads of a
  finalized case: recorded facts unchanged, results historical, evidence
  `deleted_by_policy`, and `verify --payloads` passing.

Two other runners cover the rest. `tools/run_execution_workflow_checks.py`
runs checks and report import from source and installed; this needs Linux.
`test_scripting_installed.py`, with `LEDGISLATE_INSTALLED_PYTHON` set to an
installed interpreter and Node.js available, runs the exact copied examples and
the script/CLI fault equivalence. `test_batch_requests.py` and
`test_scripting_equivalence_faults.py` start the checkout's own source tree, so
they run in the full suite rather than in this runner.

## Operation traces and crosswalk (19.01)

Run `test_operation_traces.py` and `test_requirement_crosswalk.py`. The traces
drive the production CLI in process against a real repository and state root,
restored exactly between traces. They cover:

- passed and failed results, and manual resets of one gate and of all gates;
- refreshes after source, unit, integration, documentation and unclassified
  edits, exact reverts and empty refreshes;
- a recertifying policy revision and its revert;
- late results across a reset barrier, and tickets started on an earlier
  candidate;
- `action prepare`, `action verify`, `action observe` of the real commit and
  `action finalize`, after which every write is refused, and retention deletion
  of clearing evidence;
- publications interrupted at three storage checkpoints, then `recover` and an
  exact retry.

After every step, each gate's satisfaction and applicability and the exit
status equal `Model`, plain bookkeeping that imports nothing from the product.
The corpus is every trace of up to two operations over the full alphabet (24
operations, after all gates pass), every three-operation trace over a core
alphabet, seeded 60-step traces (seeds 11, 1901 and 20261018, plus any in
`LEDGISLATE_TRACE_SEEDS`), and eighteen named witnesses.

The negative controls break production four ways: unclassified paths ignored,
declared sets ignored, resets ignored and projections never recomputed. They
break the model three ways: resets keep results, unknown counts as irrelevant,
and integration feeds unit. Every one must be caught. Seeds, operations, the
qualification ID and the caught mismatch are retained as JSON in
`LEDGISLATE_TRACE_DIR`, or the test's temporary directory.

## Hardening gate checks (G18.1)

Run `python3 -B tools/run_hardening_gate_checks.py --output-dir /absolute/new/output`
with an interpreter that has `setuptools>=77`. The
[hardening gate](hardening-gate.md) runs `test_hardening_gate.py`. Every
workflow runs as a real `ledgislate` process:

- optimized `check`, `status` and evidence pages compared with a fresh
  full-capture reference oracle, before and after deleting superseded and
  then clearing evidence;
- concurrent writers, readers and `verify`, with every request published
  once and the final state verified against the oracle;
- hostile inputs refused typed before publication, and recorded terminal
  controls displayed escaped;
- inspection under positive-controlled sentinels;
- `run` visible as `unsupported_capability` off Linux and recorded on Linux.

It also runs every 18.01–18.04 focused module and the affected integrity,
diagnosis and CLI regressions, from source and from an installed wheel built
from the extracted sdist.

## Pure inspection checks (18.04)

Run `test_pure_reads.py`. Each sentinel is first shown to fire on a
deliberate control, so a silent sentinel cannot pass by being broken. The
module covers:

- an audit hook, loaded through `sitecustomize` into a fresh interpreter for
  every command. It records files opened for writing, mutating file
  operations, socket connections and name lookups, child processes, loaded
  `ledgislate` modules, and modules imported from the repository. Its
  controls are a `done` (writes, Git children) and a lookup plus an import
  of repository source;
- `status`, `check`, `impact`, `history`, `evidence`, `cases`, `rules test`,
  `verify` and `diagnose` writing nothing on these small fixtures, spawning
  only `git rev-parse`,
  `symbolic-ref`, `ls-files` and `cat-file`, and loading no runner, process,
  editor, materialization, derivative or action module;
- help, `--version`, `capabilities`, completion and `commit-modes` spawning
  nothing at all;
- a repository whose source and `conftest.py` record their own execution,
  and whose configured fsmonitor, clean/smudge filter, textconv, pager,
  external diff, ssh and askpass programs do too (control: plain
  `git status`). Each configured path is shell-quoted, because Git runs
  them through the shell and the fixture path has a space;
- the state root, `.git` and the working tree compared entry by entry
  (type, size, modification time) around all of the above;
- the same commands in process, with sockets refused and `Popen` recorded;
- an unregistered repository inspected without registering it (control:
  `begin` registers it), and file-set `impact` retaining no payloads;
- malformed `rules test` documents failing with typed `invalid_request`;
- applicability identical with the hook spool deleted and the spool, hint and
  lineage readers made to fail, and a change staged with no hook installed
  seen by `impact` at once and recorded by `refresh`.

Task 32.04 additionally forces large-inspection indexes to spill, checks their
cleanup and temporary-space refusal, and compares the state root entry by
entry before and after successful and interrupted inspections. Those indexes
may write private temporary files outside the state root, as documented in
[integrity checking](storage-and-recovery.md#integrity-checking-1701).

## Lock ordering checks (18.03)

Task 32.06 adds `test_collection_guard.py` and its process worker. Run it with
`test_retention_maintenance` and `test_lock_ordering`. It checks a guard name
removed or replaced after `flock`, failure cleanup of both descriptors,
capture/staging-pin refusal before durable publication, and safe lazy creation.
Two-process barriers remove and replace `collect.lock` while maintenance holds
it exclusively, after revalidation and before unlink. Current captures wait on
the directory lock; a file-only compatibility client deduplicates and stages
before the collector resumes. The collector must conflict, leave its intent,
and preserve that new capture's bytes through an exact retry. The file-only
client uses production CLI capture with only the directory-lock call disabled,
representing the pre-32.03 protocol; it is not a new platform claim.
SIGKILL before/after acquisition, publication and unlink checks proves retry/replay, and a
packing conflict proves recovery retains both maintenance and pack intents.
The prior committed runtime is the negative control for the same race tests.

Run `test_lock_ordering.py`. Racers are real `ledgislate` processes, started
while the test holds the writer lock as a barrier, then released. Each race
round retains a JSON trace of every racer's exit status, error code, published
sequence and elapsed time. The traces go to `LEDGISLATE_TRACE_DIR` when it is
set, and otherwise to the test's temporary directory. The module covers:

- eight independent cases all making progress, serialized into consecutive
  generations;
- a reset racing a result for the same gate, with an outcome consistent
  with the serialized order, and two guarded resets of which exactly one
  wins with a typed conflict;
- a preparation racing a reset, never valid for a stale epoch;
- recovery racing a writer;
- captures waiting for exclusive collection and then succeeding;
- a real `maintenance apply` process racing a capture of the same bytes and
  a pin of its target. The bytes are never lost, the pin is either honoured
  or refused visibly, and `verify --payloads` passes;
- the explicit writer wait: immediate, bounded, invalid, and then a
  successful retry;
- a publication never sweeping another process's live temporaries;
- a wrapped commit whose installed hook re-enters the ledger, finishing
  while independent writers race it;
- an in-process lock tracer around a wrapped commit, recovery, backup and
  diagnosis, asserting that nothing is spawned and no guard is taken under
  the writer lock, with Git spawns observed as a positive control.

## Storage work checks (18.02)

Run `test_storage_performance.py`. It uses deterministic work counts and no
time thresholds. It covers:

- transaction, manifest, projection, capture and object opens for `check`,
  `status`, `history`, `evidence`, `cases` and `done`, which do not grow with
  history;
- a current snapshot and a replay reading only what they need;
- a publication rewriting only the changed case;
- readiness from clearing evidence equal to inspecting every capture, after
  deleting superseded and clearing evidence;
- evidence pages and `--availability` counts equal to a full model;
- the projection cache never serving a changed file;
- a 302-gate catalogue (a 150-deep `requires` chain and a 150-wide diamond)
  in which every gate is reported, and failures match a transitive-closure
  model;
- a 120-level, 2,500-file directory captured completely;
- the 64 MiB standard-input budget refusing typed with unchanged state, then a
  successful retry.

`python3 -B tools/measure_storage.py` reports the same counts with peak memory,
timings and environment details.

## Hostile input checks (18.01)

Run `test_hostile_inputs.py`. Each probe is a real `ledgislate` process with
a timeout. It covers:

- JSON corpora at every JSON boundary, including standard input and archive
  and backup manifests;
- hostile Markdown catalogues;
- damaged state files;
- FIFOs, devices, an endless descriptor, unreadable files, symlink loops and
  hostile file names;
- directory captures whose links escape the tree;
- argv oddities;
- terminal controls in human output;
- secret canaries in messages, batch text and the ambient environment, before
  and after policy deletion, and the secret-name whitelist filter.

Every probe must fail typed, never with a traceback, an `internal_error` or a
hang.

## Integrity and maintenance gate checks (G17.1)

Run `python3 -B tools/run_integrity_gate_checks.py --output-dir /absolute/new/output`
with an interpreter that has `setuptools>=77`. The
[integrity gate](integrity-gate.md) runs `test_integrity_gate.py`. Every
workflow runs as a real `ledgislate` process: inspection, backup and restore
with rebinding, full and metadata-only export and import, corrupted and
incomplete controls, and recovery of an interrupted publication. The gate
then checks that no workflow invented a result or ran a check. It also runs
every 17.01–17.04 focused module and the affected regressions. Each runs from
source and from an installed wheel built from the extracted sdist.

## Backup checks (17.04)

Run `test_storage_backups.py`. It covers:

- backup and restore to a new path, with epochs, reset barriers, results,
  evidence and transactions byte-identical, the restore recorded and the
  stale preparation cancelled;
- explicit rebinding, including strangers, new repositories and relocation;
- a pending publication that is recorded, not copied;
- writers publishing during a paused backup, which keeps its generation;
- collection waiting for a running backup;
- an object removed mid-copy, which fails the backup with no partial copy;
- refused restores: a live directory copy, a tampered, extended or
  incomplete backup, a consistently re-inventoried backup missing an object
  (detected by integrity checking), and an existing destination.

## Portable record checks (17.03)

Run `test_portable_records.py`. It covers:

- full and metadata-only round trips of a finalized commit case (file,
  directory and message evidence, a reset barrier, a wrapped commit's action
  history) and an open case into a fresh state root, with identical case
  facts, verification and replay;
- imported cases that refuse local changes, preparation, observation and
  laundering through `link`, while staying readable;
- explicit `--attach`, which is the only way an imported case can be
  selected for a local worktree;
- duplicate and conflicting histories, including a capture ID that carries
  other facts;
- `check` showing an imported case's provenance;
- hostile archives: parent and absolute paths, symlinks, hard links,
  devices, unexpected, duplicate, undeclared and tampered members, a missing
  manifest, an unknown format and compression, all refused before any
  write;
- incomplete archives.

## Diagnosis, recovery and rebuild checks (17.02)

Run `test_storage_repair.py`. It covers:

- diagnosis of a clean store and of a store with an interrupted
  publication, an interrupted pack and orphan staging, leaving every byte
  unchanged;
- interrupted transactions that are rolled forward or abandoned, and an
  ambiguous two-intent state that is refused untouched;
- explicit recovery of packs and of orphan staging, never of recorded
  evidence;
- a stale projection map rebuilt from the records, with earlier receipts
  byte-identical and an exact replay;
- a lost projection, refused until an explicit `--restore-earlier
  --accept-loss` decision, which `verify` then acknowledges;
- an altered policy revision that refuses every rebuild;
- an ambiguous Git action that recovery leaves for `action diagnose`.

## Integrity checks (17.01)

`test_integrity_scale.py` compares reports with the predecessor on clean and
damaged format-1 roots and on every format-2 history-node kind, with inspection
indexes forced to spill. Missing reachable position nodes now return unreadable
projection findings from both `verify` and `diagnose`, with either history-cache
budget, instead of escaping the reporting boundary as a storage exception.
The generation-count memory witness uses distinct, equal-size projections and
warms bounded interpreter freelists before tracing, then clears application
caches. It checks both commands against the same growth bound; adding results
would also grow the largest projection and would not isolate historical retention.

Run `test_storage_integrity.py`. It covers:

- a real state root (messages, a file, a directory, a reset, a pack and a
  policy deletion) that verifies clean, read-only, with its scope reported;
- a check without payloads that states it is partial;
- a clean check that leaves an unqualified case unready;
- one damage at a time, each in a fresh copy:
  - transactions: corrupt or missing;
  - historical manifests: edited or truncated;
  - historical projections: corrupt or missing;
  - policy revisions;
  - capture sizes;
  - missing capture records;
  - loose and packed payloads;
  - directory members and manifests;
- hash-consistent but wrong generations published through the ordinary
  publisher:
  - an unknown selection, a stale or future-epoch result, a policy mismatch
    and an unbound evidence row;
  - decreasing epochs;
  - a dangling reference and a qualification record that names another
    projection;
  - an unknown schema;
- malformed or unknown-schema tombstones, which delete nothing, so their
  bytes are reported missing;
- unknown capture-record and manifest schemas;
- derivation records without their original;
- refresh receipts that break continuity or disappear across generations;
- `reclaim` keeping every capture a case names (a regression found by these
  checks);
- 80-generation histories with reference chains, a wrong digest deep in the
  chain, and a gap that makes the history partial.

## Staged retention sequence gate checks (G16.1)

Run `python3 -B tools/run_retention_gate_checks.py --output-dir /absolute/new/output`
with an interpreter that has `setuptools>=77`. The
[retention gate](retention-gate.md) runs `test_retention_gate.py`. It drives one
finalized case and one younger open case through every stage of a three-stage
policy with an injected clock, with a pin, a shared blob, and maintenance
killed during packing and during deletion. It also runs every 16.01–16.06
focused module and the affected evidence and hook regressions. Each runs
from source and from an installed wheel built from the extracted sdist.

## Maintenance checks (16.06)

Run `test_retention_maintenance.py`. It covers:

- plan, status and holds leaving the state root unchanged;
- pack-then-delete applies with a clean reachability snapshot afterwards;
- altered plans and changed policies refused;
- a pin or lease taken after planning dropping its step;
- barrier races between GC and a pin, and between GC and a capture of the
  same bytes, in both orders each;
- a GC race against a new case that records the same bytes and then
  prepares an action;
- a reference published inside apply's window, between the first
  revalidation and the tombstones, that the writer-lock recheck still drops,
  with a concurrent preparation waiting behind maintenance and then
  succeeding;
- injected disk failures during packing and deletion;
- a process killed after the tombstones, resumed by an exact retry while an
  open case's unrelated evidence stays intact;
- `test_hooks_rewrite_checkout.py`, which keeps retention and maintenance
  modules out of hook forwarders.

## Payload deletion checks (16.05)

Run `test_retention_deletion.py`. It covers:

- a deleted message reported `deleted_by_policy` and its canary text absent
  from every file and every decompressed pack member;
- packed member deletion that rewrites the pack;
- shared blobs kept until every attachment is deleted;
- derivation references, reset epochs, results, actions and request replays
  retained;
- missing bytes and a half-finished deletion recovered;
- explicit metadata purge refused for captures that history names.

## Lossy derivative checks (16.04)

Run `test_retention_derivatives.py`. It covers:

- JUnit summaries with known and unknown totals, and an idempotent replay;
- log excerpts annotated as truncated;
- failed and partial transformations that record nothing;
- a missing source report;
- hallucinated facts, completeness and source in supplied documents, and an
  honest annotation;
- derivatives refused as original evidence;
- a pinned original across multiple reduction stages: pack, derive, then
  payload deletion with history kept and the derivative retained.

## Lossless packing checks (16.03)

Run `test_storage_representations.py`. It covers:

- text, binary and directory round trips with unchanged capture records;
- duplicate content packed once, and repacking skipped;
- a corrupt member and a truncated pack never reported available;
- failures before locator publication (rolled back) and after it (finished);
- a pack corrupted during recovery keeping the originals;
- a public-boundary row: packing recorded evidence keeps the case ready and
  the evidence `owned_original`.

## Retention hold checks (16.02)

Run `test_retention_holds.py` with real cases, captures and the commit
wrapper. It covers:

- shared evidence held by a younger open case, while unshared aged evidence
  is collectible;
- the proposal's generation and policy identity, and that it is read-only;
- staging leases before and after expiry;
- explicit pins and unpinning;
- prepared actions;
- an abandoned case without a closure time;
- a pinned derivative that does not hold its original;
- a directory member shared with an open case;
- a 500-capture derivation cycle with a shared object, traversed to a fixed
  point.

## Retention policy checks (16.01)

Run `test_domain_retention.py` and `test_retention_reads.py`. They cover:

- exact threshold boundaries in UTC seconds;
- age from the latest closure or use, including a successor case;
- open and reopened cases, pins and holds;
- clock rollback and declared skew;
- class conflicts and undefined classes;
- policy revisions that never restore;
- strict configuration, including ordering and fixed stage kinds;
- an aggressive policy leaving every state-root byte unchanged across
  `check`, `status` and `evidence`.

## Rewrite lineage sequence gate checks (G15.1)

Run `python3 -B tools/run_lineage_gate_checks.py --output-dir /absolute/new/output`
with an interpreter that has `setuptools>=77`. The
[lineage gate](lineage-gate.md) runs `test_lineage_gate.py` in one repository:
amend, rebase, split, drop and retained-history inspection, with honest
reuse checked after every step. It also runs every 15.01–15.04 focused module
and the affected hook and branch-candidate regressions. Each runs from source
and from an installed wheel built from the extracted sdist.

## Optional hooks sequence gate checks (G14.1)

Run `python3 -B tools/run_hooks_gate_checks.py --output-dir /absolute/new/output`
with an interpreter that has `setuptools>=77`. The [hooks gate](hooks-gate.md)
runs `test_hooks_gate.py` (install, use, faults, coverage and uninstall in one
repository, plus a merge row), every 14.01–14.06 focused module, and the
affected wrapper and rewrite regressions. Each runs from source and from an
installed wheel built from the extracted sdist.

## Branch and merge sequence gate checks (G13.1)

Run `python3 -B tools/run_merge_gate_checks.py --output-dir /absolute/new/output`.
The [merge gate](merge-gate.md) runs `test_merge_gate.py` (a real Git action
matrix with final object/ref checks and evidence bindings, plus a sequence row)
and every member's focused modules, from source and from an installed wheel
built from the extracted sdist. The private-run row needs Linux.

## Merge-context requalification checks (13.05)

Run `test_merge_requalification.py` with real Git. It covers:

- a target-only change (explained by `impact`, with only changed inputs
  requalified);
- an identical result tree with changed parents (content-only and
  action-context gates diverge);
- a cherry-picked patch correspondence that does not preserve integration
  clearance;
- deleted and reused labels;
- hosted merges recorded as imported observations (finalized without claiming
  local enforcement, or observed-unqualified when the content differs).

Affected impact, integration, merge and action regressions also apply.

## Fast-forward and squash checks (13.04)

Run `test_ff_squash.py` with real Git. It covers:

- a fast-forward verified by old/new refs, with no commit;
- an impossible fast-forward refused before Git;
- an `--ff-only` failure under a destination race (in-process interleave after
  the last check), recorded `unresolved` with nothing attributed;
- no action for up-to-date merges;
- a squash that stages without consuming, then edit, requalify and a
  single-parent commit;
- a destination move blocking a staged squash;
- recording an abandoned squash.

## Wrapped merge checks (13.03)

Run `test_merge_wrapper.py` (real Git, separate wrapper processes). It covers:

- a clean merge;
- a `--no-commit` handoff followed by `--continue` on the same action;
- a resolution edit that stales checks;
- conflicts, resolution, requalification and commit;
- `--abort`;
- an unrelated subsequent commit that never finalizes the action;
- interrupted start and continue;
- refusals before Git.

Affected integration, action, wrapper, storage/codec, CLI and completion
regressions also apply.

## Proposed merge result checks (13.02)

Run `test_integration_results.py` with real Git. A native `git merge` in a
separate clone is the oracle for each proposed tree and its bytes. It covers:

- a clean merge materialized from owned blobs after the source is removed;
- the source checkout left untouched;
- target drift changing exactly the drifted manifest entry, while history
  stays materializable;
- conflicts staying incomplete, never materialized or qualified;
- `-X ours` and `-X theirs` changing the result and its identity;
- ambient merge configuration having no effect, and custom drivers refused;
- missing objects failing explicitly with nothing published;
- criss-cross bases requiring `--merge-base`.

The private `run` row requires Linux execution capture.

## Branch and integration case checks (13.01)

Run `test_integration_cases.py` and `test_candidate_integration.py` with real
Git. They cover:

- branch rename and delete (identity and results unchanged; labels named
  explicitly);
- tip movement (context change and staleness);
- integration binding of tips, merge bases, mode and strategy options,
  including refused options;
- explicit links only where inputs match: unit reused, whole-candidate review
  and integration-bound gates refused;
- destination advancement (bound and changed inputs stale, unchanged linked
  inputs current);
- refusing links into a reset gate;
- distinct worktrees sharing subject identity, untouched by capture.

Affected storage/codec, CLI, completion, envelope and bootstrap regressions
also apply.

## Commit sequence gate checks (G12.1)

Run `python3 -B tools/run_commit_gate_checks.py --output-dir /absolute/new/output`.
The [commit gate](commit-gate.md) runs `test_commit_gate.py` and every
member's focused commit modules from the tested source and from an installed
wheel built from the extracted sdist, with real Git. Each claimed mode is
compared with a native `git commit` oracle; the sequence row chains refusal,
stale-clearance refusal, a crash-and-reset race, an amend and receipt replay.
The report retains the exact Git version, commands, logs, identities and
inventories; a passing report on one platform proves only that platform.

## Commit race checks (12.05)

Run `test_git_commit_races.py`. Real hook barriers pause the wrapper's Git
while another process acts. The rows are:

- a reset while Git runs;
- a reset after a crash before observation;
- a reset after a verified observation (finalized; the reset stands);
- index drift before launch (refused before Git);
- a competing commit that makes Git fail (unresolved, not attributed);
- the same request run concurrently (Git once);
- competing requests (one finalizes, the other is unresolved).

Negative controls cover a native commit outside the wrapper (nothing recorded)
and refusals before Git: a non-`git.commit` profile, an active merge and an
ambient `GIT_DIR`. A final row checks the published capability matrix.

## First, detached and amended commit checks (12.04)

Run `test_git_commit_amend.py` with real Git through the wrapper. It covers:

- the first commit on an unborn branch (empty parent vector; amend refused);
- a detached commit (`ref` is `HEAD`, the branch unchanged);
- a message-only amend refresh (content results reused unchanged, the message
  gate stale);
- a content-changing amend (content gates stale);
- `--no-edit` and editor amends;
- an identical-object amend reported as pending;
- amending a commit finalized by an earlier action: that action's case,
  records and replayed receipt stay unchanged, and the new receipt exposes the
  old/new mapping.

## Produced commit metadata checks (12.03)

Run `test_git_commit_metadata.py` with real Git and real hooks. It covers:

- a matching final message (checked against Git's own cleanup);
- a `commit-msg` hook altering the message, with and without a message-bound
  gate;
- a different `-m` message and an editor message, both refused before Git;
- parent movement with a correct tree;
- a commit with the correct tree and parents but a different message, through
  diagnose and reconcile;
- the index changed by another hook;
- qualified and refused empty commits;
- commit-object claim mismatches: a tree ID, a wrong object-format tag and a
  revision expression.

Affected action, invocation-capture, wrapper and CLI regressions also apply.
Author/committer/signature qualification is not claimed.

## Wrapped commit checks (12.02)

Run `test_git_commit_wrapper.py`. Each wrapper invocation is a real process
around the actual Git, with real hooks, editors and a failing signing program.
The tests cover:

- success and exact replay;
- cancellation (an emptied message and an interrupt), signing failure, editor
  failure and hook rejection;
- nested hook callbacks re-entering the ledger;
- crash-after-commit, by killing the wrapper from `post-commit`;
- a ledger failure after Git success, recovered by an exact retry without a
  second commit.

Affected `test_action_*.py`, `test_cli_*.py` (including completion metadata),
`test_candidate_invocation.py`, bootstrap and architecture checks also apply.
Record the Git version used. These focused rows do not close G12.1 or later
commit members. See the [wrapped commit contract](commit-wrapper.md).

## Effective commit invocation checks (12.01)

Run `test_candidate_invocation.py` and `test_action_invocation.py` via unittest
discovery. The [invocation contract](commit-invocations.md) lists native Git
oracles, partial staging, path/mode/index coverage, read-only sentinels, race
refusals and actual hook mismatch checks. Repeat with
`python3 -B tools/run_commit_invocation_checks.py --output-dir /absolute/new/output`
for isolated source and installed checks built from the real sdist. Test IDs,
exact commands, failures, skips and runtime identities are retained in its report.
Affected candidate, action, CLI, execution/materialization, storage/publication,
invalidation, domain, API, bootstrap and architecture checks remain applicable.
Run permission-denial regressions as a non-root user with accessible tool paths;
root privileges are not proof that unreadable-input handling works. This selected
member does not close the later commit sequence or infer platform results.
