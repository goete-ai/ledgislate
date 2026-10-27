# Generation publication

Task 02.03 implements `storage.publication`: one operation's complete batch
becomes visible by a single replacement of `root.json`. Retry receipts and
recovery of an interrupted publication are task 02.04; richer read-only
snapshots are 02.05.

## Layout

```text
<state root>/
    lock
    root.json                                   current head
    pending/<operation-id>.json                 intent of an in-progress publication
    transactions/<sequence>-<operation-id>.json canonical envelope
    generations/<generation-id>.json            manifest
    projections/<sha256>.json                   current per-qualification state
    policy/<sha256>.json                        policy snapshots
    objects/sha256/<sha256>                     evidence bytes
    history/<xx>/<sha256>.json                  case history files (format 2, 31.01)
```

`root.json` names the generation, sequence, operation, transaction digest and
manifest digest. A manifest names its transaction, the previous generation, the
digest of every current projection by qualification ID and the retained policy
digests. Every file other than `root.json` and a pending intent is immutable and
written with exclusive publication; content-addressed files are verified when
they already exist.

## Protocol

`stage_object(root, data)` stores evidence under its digest before the lock is
taken. `publish(root, batch)` then, under the writer lock:

1. refuses if a pending intent exists (it must be recovered first);
2. requires the envelope to bind exactly the current head's sequence,
   generation and transaction, otherwise conflicts;
3. requires every object the batch or its records reference to be staged;
4. writes the intent: operation, request digest, exact before and after root
   pointers, and the changed projection, policy and object digests (at
   storage format 2, also the new case history files, 31.01);
5. writes policy snapshots, new history files, changed projections, the
   transaction and the manifest;
6. atomically replaces `root.json` — the linearization point;
7. removes the intent.

A batch carries only changed projections, or `None` to drop a qualification
from the current generation. The new manifest shares every unchanged
projection; nothing historical is copied, and evidence stays in the object
store, referenced by digest.

## What readers see

`read_root` and `load` take no lock and create nothing. `load` follows the root
to its manifest, transaction, projections and policies and verifies each digest
and binding. Because everything a root references is durable before the root is
replaced, a reader observes the whole previous generation or the whole new one.
Missing or altered referenced content, an unknown schema or a malformed root is
an error, never an empty successful state. A root with no `root.json` is the
empty store.

A failure before step 6 leaves the old generation visible and a pending intent
on disk; a failure after it leaves the new generation visible with cleanup
outstanding. Either way `publish` raised, and further publication is blocked
until [recovery](recovery.md) resolves the intent.

Git commands, runners and editors are outside this guarantee: no ledger lock is
held across them and their effects are not atomic with a publication.
See [state files](state-files.md) and [storage and recovery](storage-and-recovery.md).
