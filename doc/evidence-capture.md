# Message, stream and file evidence capture

Task 04.01 adds `storage.evidence`: owned capture of message text, standard
input or another byte stream, regular files and (task 04.02) directories; handles,
pins and reclamation are 04.03.

## Capture

`capture_message`, `capture_stream` and `capture_file` take a state root and a
capture ID. Each input is read once in chunks of at most 1 MiB into a private
temporary file in the object store while its SHA-256 and size are computed; the
finished file is linked into `objects/sha256/<digest>`. No writer lock is held.
A capture record in `staging/<capture>.json` names the capture ID, kind, object
digest, size and facts. It never contains the payload, so the content is
deletable with its object.

Identical bytes share one object; each capture keeps its own identity, kind and
facts. Reusing a capture ID conflicts.

## Content rules

- Message text is stored as UTF-8 exactly as given, with no normalization: a
  composed and a decomposed accent are different evidence, and a byte-order mark
  is kept. Invalid UTF-8 and lone surrogates are refused. A stream marked
  `text=True` is checked the same way across chunk boundaries.
- Streams and files are stored as bytes with no interpretation.
- Empty evidence is refused unless `allow_empty=True` is passed.
- `limit` (default 1 GiB) bounds the size; for a directory it bounds the total
  of its files. Exceeding it, a read error, an interruption or a disk failure
  removes the temporary file and raises; nothing is captured and no truncated
  object exists.

## Configurable limits (27.01)

The CLI and the Python API resolve the limit in force for each message,
standard-input, file, directory and imported-report capture:

1. `--max-bytes N` on `record`, `done`, `attempt finish`, `stage` and
   `import-report`, or `max_bytes=` on the API's `capture_message`,
   `capture_file`, `stage` and `import_report`;
2. otherwise the state root's `[evidence] max_capture_bytes`;
3. otherwise the built-in 1 GiB.

Each stays at or below the operator's `[evidence] capture_ceiling`, which itself
stays at or below the built-in 1 TiB; exceeding a ceiling is refused before
anything is read. `status` reports `capture_limit` (`bytes` and `source`) when
`[evidence]` is configured. A refusal names the limit and where it came from:

```text
file evidence exceeds the 1073741824-byte limit; nothing was captured (limit
1073741824 bytes from the built-in default; pass --max-bytes or set [evidence]
max_capture_bytes, up to [evidence] capture_ceiling)
```

Captures stream: `--message -` reads standard input in chunks as UTF-8 text
(recorded with kind `stdin`) rather than buffering it whole, so it is no
longer held to the 64 MiB standard-input buffer. Execution output keeps its own
`--max-output-bytes`.

A refused or interrupted capture publishes no capture record. A directory
refused part-way may leave the objects of files it had already stored; nothing
references them, and reclamation removes them after its grace period. A capture
killed mid-stream leaves `objects/sha256/.tmp-cap_<id>-<suffix>`, and a killed
run's output leaves `.tmp-execution-<id>-<stream>-<suffix>`; neither counts as
evidence. Each attempt has its own suffix, so the leftover never blocks an
exact retry: a request retried at once with the same request ID captures again
and records one capture (29.01). `recover --reclaim-staging` removes a leftover
once it has been untouched for the grace period and is no longer locked, and
reports it under `stale_temporaries`. A live attempt holds an exclusive lock on
its temporary until its bytes are published, so a capture or process whose
input stays silent longer than the grace period is never swept.

## Files

The path must be absolute and name a regular file; symbolic links, FIFOs,
devices and directories are refused before opening. The opened file must be the
inspected inode and must keep its size, modification time and change time while
it is read, otherwise the capture is discarded and a conflict raised. The
source path, device, inode and modification time are recorded as provenance.
Later changes to that path do not affect the captured bytes.

`read_capture` loads a record and verifies its object; a missing or altered
object is an integrity failure. `discard` removes a record from staging; shared
objects are reclaimed by the lifetime rules of 04.03.

## Directories

Task 04.02 adds `capture_directory(root, capture, path, empty_directories=True)`.
Every regular file below the directory is stored as an object, and a canonical
manifest listing each relative path (exact bytes), type, mode, identity and
size is itself stored as an object; the capture record names the manifest, and
its size is the total of the file bytes. Empty directories are listed unless
`empty_directories=False`. Hard-linked paths are recorded as groups.

Symbolic links are recorded by target and never followed; an absolute target or
one that leaves the directory is refused. FIFOs, sockets and devices are
refused. Paths that differ only by case or Unicode normalization are refused,
because they could not be restored faithfully on an insensitive filesystem.
The population is listed (paths, types, inodes, sizes and timestamps) before
and after the capture, and each file must be unchanged while it is read; any
difference, including a file deleted or edited mid-capture, discards the
capture rather than producing a manifest of mixed state.

`directory_manifest(root, record)` returns the manifest after verifying it and
every file object it names.

## Handles, bindings and lifetimes

Task 04.03 adds `storage.lifetimes`. `handle(root, capture)` returns an
immutable, verified `Handle`: the capture record, its attachment identity (the
capture ID), its blob identity (the stored object) and every object it needs,
including all file objects of a directory. Two captures of identical bytes
share a blob but remain distinct attachments.

`bind(handles)` produces a `Binding` of exact attachments and objects with a
digest. A preview can compute it and an application can `verify_binding` it
later: the check passes only if the same captures still name the same verified
objects. Binding reserves and completes nothing; changes to the original source
files after capture do not matter, because the bytes are owned.

`hold(root, token, binding, expires=...)` keeps a binding's records and objects
alive until the expiry time; `release` ends it early. A hold on missing content
is refused.

`reclaim(root, now=..., grace=3600, dry_run=False)` runs under the writer lock
and refuses while a publication is pending. Live content is everything
referenced by any published transaction (including the files of a referenced
directory manifest), by an unexpired hold, or by a capture record younger than
`grace`; a capture record whose content a published transaction references
is history and is never reclaimed. Any object file written within `grace` is also kept, which protects a
capture that has stored its bytes but not yet written its record. Everything
else is deleted: expired holds, abandoned capture records and unreferenced
objects. `dry_run` reports what would be removed. Retention classes and
payload-level policy are sequence 16.

## Reference-only evidence

Task 04.04 adds `storage.references`. `add_reference(root, id, locator,
digest=True)` records external evidence in `references/<id>.json`: the locator,
and when `digest` is set for a local file (an absolute path or `file://` URL),
the SHA-256, size and file identity read once at that moment. No bytes are
copied. A locator with any other scheme can only be recorded with
`digest=False` and is never fetched; nothing is executed.

`status(root, id)` reports ownership (`owned` or `external`) and availability:
`owned_original`, `corrupt` or `missing` for captures; `external_available`,
`external_missing`, `external_changed`, `external_unreadable` or
`external_unverified` (no digest, or a non-local locator) for references. A
moved file is missing at its locator; identical bytes at a replaced file are
available with that difference noted; permission loss is unreadable, not
missing.

`require(root, id, retained=..., verified=...)` applies a gate's needs: a
reference never satisfies `retained`, and anything other than verified original
or verified external content fails either requirement with its status.

## Inspection, withdrawal and derivation

Task 04.06 adds `storage.inspection` and `domain.withdrawal`.
`inspect(root, id)` looks up and verifies one piece of evidence read-only and
reports ownership, one availability and its relations. Availabilities are kept
distinct: `owned_original`, `corrupt` (bytes or a directory member differ from
their digest), `missing`, `deleted_by_policy` (a retention tombstone exists),
`derivative_only` (deleted, but a recorded derivative remains), `withdrawn`,
and the external states of references.

`withdraw(root, id, reason)` records a permanent withdrawal with its reason.
`withdraw_results(qualification, result_ids, expected_revision=...)` proposes
the successor qualification in which those results are withdrawn, so the shared
evaluator reports them `withdrawn` and the case is not ready; it can be applied
to every qualification sharing the evidence and never edits results.
`annotate(finalized_action, withdrawn)` reports withdrawals affecting a
historical action beside its unchanged receipt.

`record_derivation(root, derivative, original, transformation=..., lossy=...)`
records an immutable relation. Inspection lists an original's derivatives and a
derivative's original; a summary is reported as derived from the original and
is never returned in its place. `record_policy_deletion` leaves the tombstone
that retention (sequence 16) will write when it deletes a payload.

Since 30.05 an `Inspector` holds one coherent inspection of any number of
captures: `inspect(root, id, inspector=...)` shares it, and the ledger's
`inspect_evidence` (used by `evidence`, readiness and status) makes one per
call. Each object is read and hashed at most once per inspection, including a
directory's manifest (read once, then parsed) and an object several captures
share; a failure is remembered as a failure. The derivation records are read
once into an original-to-derivatives index rather than once per capture.
Nothing is downgraded to an existence check, and an inspector is never kept
beyond its operation, so a later inspection sees damage done since.
