# Request identity, diagnosis and recovery

Task 02.04 implements `storage.recovery` on top of
[generation publication](publication.md).

## One request ID, one request

`submit(root, operation, request, build)` publishes a request exactly once.
`operation` is the request ID and `request` is its canonical body; the envelope
stores the ID and the body's digest, not the body. Under the writer lock:

- if this operation already has a published transaction with the same request
  digest, the original receipt is returned with `replayed=True`, `build` is not
  called and nothing is written;
- if the recorded digest differs, the submission conflicts and cannot publish;
- if this same request's own publication is pending, it is resumed first;
- if any other operation's publication is pending, the submission conflicts and
  that intent is left untouched — an unrelated write never recovers another
  action;
- otherwise `build(head)` supplies the batch for the current head, which must
  bind the submitted ID and body digest.

A process that dies after the root was replaced but before it reported success
therefore gets its original receipt on retry.

## Diagnosis

`diagnose(root)` is read-only and takes no lock. It reports one state, the
operation concerned, a detail and the safe next action:

| State | Meaning | Recovery |
| --- | --- | --- |
| `clean` | no pending intent | nothing to do |
| `roll_forward` | root is the intent's `before` and every staged file verifies | publish the staged generation |
| `cleanup` | root is the intent's `after` | remove the intent |
| `abandon` | root is the intent's `before` and staging is incomplete | discard the attempt; the request can be resubmitted |
| `damaged` | the intent or a file it names is malformed or altered, or a published generation is missing content | refused |
| `contradictory` | root is neither the intent's `before` nor its `after` | refused |
| `ambiguous` | more than one pending intent | refused |

A root whose writer lock is missing (32.01) is a separate recognized state.
`ledgislate diagnose` reports it as `missing_lock` with `repair: ledgislate
recover`, and `verify` reports it as a `missing` problem with subject `lock`.
Writers refuse with `needs_recovery` until it is repaired. `recover` needs
the lock too, so until 32.02 lets it recreate one it refuses the same way.

## Recovery

`recover(root)` takes the writer lock and acts only on `roll_forward`,
`cleanup` and `abandon`. Rolling forward replaces `root.json` with the intent's
exact `after` pointer after verifying the transaction, manifest, projections,
policies, objects and case history files (31.01) against the intent's digests. Abandoning removes the
attempt's own transaction and manifest files and the intent; shared
content-addressed files are kept. The other states raise and change nothing:
recovery never guesses, overwrites a contradictory root or discards altered
content. Competing recovery workers are serialized by the writer lock; the
loser conflicts and later finds the root clean.

A writer killed mid-write leaves temporary files. Since 30.09 a publication
makes its temporaries in `writer-staging/` and links each file into place, so
publication sweeps only the root's own files, `pending/` and `writer-staging/`,
none of which grows with history. Explicit recovery (and rebuild) still remove
temporaries anywhere under the root except `objects/` while holding the writer
lock, including any an earlier version or another locked writer left beside
the history. A temporary file in `pending/` is never treated as an intent.
Staging temporaries in `objects/` are left for retention.

## Request index (30.09)

Finding whether a request was published used to list the `transactions`
directory and walk the chain back from the head to the request, under the
writer lock. `storage.request_index` keeps, outside the published format, one
file per published operation (`request-index/<operation>.json`: sequence,
generation, transaction digest, request digest), a `through.json` naming the
head it is complete through, and `claims/<operation>`, written by
`publish_locked` before any other file of a publication.

- Entries are written only by a writer holding the lock, after the root names
  the generation. Published history only grows from the head, so an entry is
  a proof of membership; it is still checked against the transaction's bytes,
  its sequence, generation and bound request digest before a replay.
- With the index complete through the current head, a missing entry and no
  claim prove the request unpublished, with no listing. A claim without an
  entry marks a publication that may exist outside the chain (an unpublished
  branch), and the lookup falls back to the full scan, which refuses it as
  before.
- A writer that died between publishing and indexing leaves the index behind
  the head; lookups then use the full scan, and the next write indexes only
  the missing tail. A root without an index (written before 30.09) is indexed
  by its next write, which also claims every existing transaction with one
  listing. Reads never write the index.

A new write therefore lists about ten entries, and a retry of any request reads
its own transaction and manifest, whatever the history length.

## Limits

Recovery covers ledger state only: it never reruns
Git or any external command. Verified on one local filesystem; other platforms
are release-matrix rows.

A root whose lock file was removed is reported as not initialized, and
`recover` cannot run on it; 32.01 and 32.02 make this a recognized,
recoverable state.
