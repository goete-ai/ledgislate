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

## Recovery

`recover(root)` takes the writer lock and acts only on `roll_forward`,
`cleanup` and `abandon`. Rolling forward replaces `root.json` with the intent's
exact `after` pointer after verifying the transaction, manifest, projections,
policies and objects against the intent's digests. Abandoning removes the
attempt's own transaction and manifest files and the intent; shared
content-addressed files are kept. The other states raise and change nothing:
recovery never guesses, overwrites a contradictory root or discards altered
content. Competing recovery workers are serialized by the writer lock; the
loser conflicts and later finds the root clean.

A writer killed mid-write leaves temporary files. Publication and recovery
remove them anywhere under the root except `objects/` while holding the writer
lock, since every temporary file outside `objects/` is created under that lock. A temporary file in `pending/` is never
treated as an intent. Staging temporaries in `objects/` are left for retention.

## Limits

Lookup of an operation's transaction lists the `transactions` directory;
indexes are sequence 18 work. Recovery covers ledger state only: it never reruns
Git or any external command. Verified on one local filesystem; other platforms
are release-matrix rows.
