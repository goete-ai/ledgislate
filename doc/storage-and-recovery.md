# Storage, publication and recovery

## Local layout

A runtime root belongs outside the source repository by default:

```text
agent-workspace/ledgislate/
    ledgislate.toml
    GATES.md
    root.json
    lock
    policy/<digest>.json
    transactions/<sequence>-<operation-id>.json
    generations/<generation-id>/manifest.json
    projections/<digest>.json
    objects/<algorithm>/<digest>/...
    objects/packed/<digest>.json        (16.03: lossless pack locators)
    packs/<pack>.pack, <pack>.intent.json
    pending/<operation-id>.json
    staging/<capture-id>/...
    views/<qualification-id>/LEDGER.md
```

Task 16.03 realizes representations as verified lossless pack locators and
packs ([lossless packing](retention.md#lossless-packing-1603)). Names are a proposed storage contract, not a demand to maintain several redundant
authorities. `root.json` names the currently published generation and transaction
head. Immutable transaction records preserve structural decisions. Generation
manifests reference current per-case projections, policy snapshots and object
references. Projections are reproducible, digest-bound caches of current state;
full histories stay in immutable records. Views are generated and nonauthoritative.

The initial implementation may rewrite a small root manifest but must not copy all
history into every mutation. Sequence 18 measures scaling and can introduce
compatible sharded indexes; no storage optimization may alter readiness semantics.

Task 02.01 implements the [typed identities, digests, canonical serialization
and transaction envelopes](identities-and-records.md) these files will contain.
No file layout, lock or root pointer is implemented by that task. Task 02.02
adds [state-root admission and durable file primitives](state-files.md), and
task 02.03 implements [generation publication](publication.md) with the layout
it actually uses. Task 02.04 adds [request identity, diagnosis and recovery](recovery.md) and
task 02.05 adds [read-only snapshots, verification and rebuild](snapshots.md).
Task 02.06 adds [format admission, upgrades and backups](storage-versions.md).
[G02.1](storage-gate.md) accepts their integration.

## Logical publication protocol

Acquire input and stage evidence before the short publication lock. A dry-run
may read/hash inputs without creating managed objects; an explicit capture/stage
operation creates owned staging handles and holds. Under the writer lock,
revalidate relevant case/gate/epoch/policy/candidate identities and all proposed
operations. Persist an intent naming request ID, canonical body digest, old root,
new root, affected records and necessary staged object references.

Write and sync immutable evidence representations before publishing records that
reference them. Write/sync the complete transaction and new projections/manifest.
Atomically replace and sync the root pointer, then record cleanup progress and
refresh optional views. Root publication is the logical linearization point.
A failure refreshing a view does not undo the published transaction.

This protocol promises coherent publication to cooperating readers on tested local
filesystems. It does not promise arbitrary filesystem rollback, durability on every
network mount, or atomicity with Git. Validate the actual OS/filesystem primitives
in supported platform rows.

## Readers

Readers load a root and referenced immutable records, validate consistency and
return one generation. They may use shared locking or validated root rereads;
that choice must not create a missing lock on a read-only path. A stable initialized
lock inode is never deleted as normal unlock behavior. Reject special-file or
changed-inode admission rather than blocking on a FIFO or locking the wrong object.

Noncooperating edits can be detected through captured identities where observable;
there is no hostile-directory security guarantee. Invalid/missing projections are
diagnosed, not silently treated as empty successful state. Explicit rebuild may
reconstruct derived records from verified authority.

## Request identity and recovery

A request ID belongs to exactly one canonical request. Same ID and body returns the
original receipt or resumes recognized publication. Same ID and different body
conflicts. Result-cycle IDs remain distinct from payload digests. Store references
and necessary digests in durable request records, not copies of secrets/messages
that ordinary retention is supposed to delete.

Recovery admits only exact recognized old/new states. Before root advancement,
complete staging and publication from a verified intent; after root advancement,
finish only recognized cleanup. Contradictory edits are conflicts, never an excuse
to overwrite the user's current files. Unrelated writes do not implicitly finish
another request. Read-only diagnosis identifies safe next actions.

## Evidence and collection

No published result references unavailable uncommitted evidence. Staging handles,
open cases, unresolved actions and explicit pins prevent premature collection.
Retention publishes representation/availability changes before unlinking eligible
unreferenced bytes. New references and GC coordinate through generation validation
and the writer protocol. A stale deletion preview cannot remove a newly pinned
object.

Messages, logs, original requests and source filenames can be sensitive. Separate
minimal accounting facts from deletable payloads and define what metadata ordinary
retention intentionally leaves. Explicit full metadata purge is a different
operation with stronger scope warnings.

## External action boundary

Preparation and observation have durable IDs. Do not hold ledger locks over Git,
editors, runners or transformation code. A crash after external success but before
ledger finalization is pending bookkeeping. Reconciliation inspects exact recorded
facts; it never reruns Git automatically. Reset/observation ordering that cannot be
proven does not get a qualified receipt.

See [actions](actions.md), [retention](retention.md), [operations](operations.md)
and [security](security.md).
