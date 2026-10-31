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

A root whose lock files are missing stays lockable (32.03): the writer lock
and the collection guard are `flock`s on the root directory and `objects/`.
Writers work, and `verify` and `diagnose` report nothing about the files.

Earlier versions lock only the files, and refuse a root without `lock`.
`ledgislate recover` recreates them for those versions (32.02) when `lock` is
missing, while holding the writer lock. It makes them exactly as
`create_root` does: exclusive creation without following links, mode 0600,
the file and then the directory synced. It records the recreation in
`recoveries/` (files, time, head generation), and `verify` lists it under
`lock_recreations`. Nothing is published, so the generation chain is
unchanged. Only `recover` recreates `lock`: writers never do.

A writer holding a legacy file that was then recreated cannot publish
through it. Every durable write under the writer lock first re-checks, with
one `lstat`, that the `lock` name still names the inode it holds. This covers
the files of a publication, the `root.json` replace that is its
linearization point, and the saves of registrations, pins and the hook
manifest. If a different file has replaced it, the writer raises `conflict`
and writes nothing further, leaving any pending intent for `recover`. A
removed file is no conflict, because the writer still holds the root
directory. Its checkpoint, `before:lock-check`, is one of the crash points
the recovery suites kill at. The check runs immediately before the file is
linked or renamed into place, so the only window left is between that
`lstat` and the rename.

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

For files that cannot be restored, use
[`accept-loss`](storage-and-recovery.md#explicit-acknowledgement-of-unrecoverable-losses-3207).
Inspect its read-only `--dry-run`, then apply with `--confirm-history-loss`
and the returned `--plan-digest`. It publishes an exact acknowledgement of a
lost history prefix, wholly lost finished cases and missing historical
payloads, including missing evidence used by open cases. Altered files,
missing open-case projections and unknown case state refuse the operation.
Acknowledged payloads stay unavailable. This accepts an audit loss; it neither reconstructs evidence nor
qualifies an action. Backups and portable exports retain the receipt.

Recovery covers ledger state only: it never reruns
Git or any external command. Verified on one local filesystem; other platforms
are release-matrix rows.

A root whose lock files were removed stays lockable (32.03), and `recover`
recreates the files for earlier versions (32.02).
