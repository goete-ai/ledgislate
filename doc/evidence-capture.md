# Message, stream and file evidence capture

Task 04.01 adds `storage.evidence`: owned capture of message text, standard
input or another byte stream, and regular files. Directories are 04.02; handles,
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
- `limit` (default 1 GiB) bounds the size. Exceeding it, a read error, an
  interruption or a disk failure removes the temporary file and raises; nothing
  is captured and no truncated object exists.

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
