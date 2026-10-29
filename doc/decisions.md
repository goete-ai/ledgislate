# Starting architectural decisions

These decisions are the starting implementation contract, not immutable product
law. Revise them explicitly with rationale, affected tasks and acceptance changes;
do not silently weaken a guarantee during implementation.

| Decision | Choice and rationale |
|---|---|
| D01 — Runtime language | Python 3.11+ standard-library runtime, to keep local scripting and installation small. User did not mandate a language. Preserve language-neutral batches regardless. |
| D02 — State | External local file-based state with coherent generation publication; no mandatory database or daemon. |
| D03 — Catalogue | Readable GATES.md plus strict HTML-comment metadata, inspired by supplied Queuetie files but separate from implementation TASKS.md. |
| D04 — Result identity | Immutable per-attempt/result identity separate from content digests and current clearance. |
| D05 — Manual reset | Advance per-gate epochs and clear targeted satisfaction choices; history remains. Reset-pending is meaningful. |
| D06 — Automatic invalidation | Derive applicability from complete declared input projections and conservative unknown coverage, not a global whole-tree fingerprint for every gate. |
| D07 — Reverts | The still-selected result can regain applicability on exact input equality absent barriers; never automatically search for another historical pass. |
| D08 — Dependencies | Requires, after and consumes are distinct; only real result-sensitive edges propagate evidence staleness. |
| D09 — Scripts | Public Python API plus versioned JSON requests; no embedded DSL or private-state edits. |
| D10 — Publication | One logical root-generation boundary and durable exact retries; no promise of rollback for external commands. |
| D11 — Actions | Prepare, observe and finalize separately; unprovable reset/action ordering remains unresolved or observed-unqualified. |
| D12 — Hooks | Optional cooperative adapters, preserving existing hooks and honest coverage. Never a hostile-user security boundary. |
| D13 — Rewrite | Append explicit lineage mappings, retain old action receipts and recheck applicability separately. |
| D14 — Evidence | Owned capture by default; imported/manual/direct-execution provenance stays distinct. |
| D15 — Retention | Multiple explicit lossless/lossy/deletion stages, reachable holds, derivatives labeled and historical accounting retained. |
| D16 — Reads | No execution, implicit repair, auto-init, network fetch or compaction on ordinary inspection. |
| D17 — Scale | Full finite input/gate semantics; budgets fail explicitly rather than silently pruning work. |
| D18 — Delivery | All production implementation tasks initially pending. Scaffold tests do not imply a working ledger. |

Task 00.01 implements D01's package foundation with setuptools used only at build
time. Version 0.1.0 currently advertises only help, version and capability queries.
The empty adapter/storage namespaces establish ownership without claiming those
features work. Platform targets remain unqualified until their own acceptance rows
pass; this bootstrap task does not select a license or certify a release.

## Deliberate changes from the initial brainstorm

A gate completion is not globally attached to a branch name or HEAD. It is attached
to original candidate inputs, with explicit action context. “Commit the ledger” is
called finalization to avoid confusing it with another source Git commit.

Some/all reset has a stronger meaning than content becoming stale: epochs prevent
old in-flight runs and identical reattached evidence from undoing the operation.
Implicit downstream evidence staleness is reported separately from directly reset
epochs. The independence example is a required acceptance witness.

A broad review gate must not accidentally classify every path as a known irrelevant
test input. Coverage classification and each gate's own matching scope are distinct.
Global inputs and unknown-change policy prevent permissive exclusions from creating
false confidence. Declared independence is still a project assertion, not semantic
proof.

## D06 — A composition layer wires the CLI to storage and adapters

Command handlers in `cli` depend only on domain values, services and the
`ports.ledger.Ledger` protocol. The `wiring` layer is the only runtime layer
allowed to import `storage`, `adapters` and `cli` together: it builds the real
`Ledger` implementation and is what the console script and `python -m
ledgislate` call. `cli.main` without a ledger still serves only the bootstrap
commands, so importing the CLI performs no storage or Git work. Decided on
2026-10-04 when the CLI sequence began.

## D07 — The public API opens ledgers through the same composition root

`ledgislate.api.v1.Ledger.open` needs the real, file-backed ledger that D06's
`wiring` layer builds for the CLI. Rather than duplicate that construction or
let the API import storage and adapters directly, the `api` layer may import
`wiring` — lazily, inside `Ledger.open` — so importing the API still performs
no storage, Git or file work and both surfaces share one implementation.
Decided while implementing task 09.01 (2026-10-04) as a direct extension of
D06; the repository owner may revisit it.

## D02 — Disposable indexes for bounded inspection (32.04)

State remains published as immutable files and one coherent root pointer.
To check arbitrarily long histories without retaining their identities in
memory or repeatedly rescanning them, large `verify` and `diagnose` passes
may spill metadata into a private temporary SQLite file outside the state
root. The Python standard library supplies SQLite; no database service,
persistent database backend, migration or database trust is introduced.
The fixed memory budget, cleanup and explicit temporary-space failure are
part of 32.04's acceptance. Only `storage.inspection_index` may import
`sqlite3`; every other runtime database import remains forbidden by the
architecture checker. The state root is never written by an inspection.

## Deferred expansions

No remote enforcement service, hosted UI, CI replacement, notification scheduler,
semantic dependency oracle, model-generated automatic certification, native Windows
port or distributed transaction is silently added. Additional adapters can be
specified after the generic/Git interfaces demonstrate a concrete need.

See [vision](vision.md), [requirements](requirements.md) and
[implementation strategy](implementation-strategy.md).
