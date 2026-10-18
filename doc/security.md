# Safety, trust and threat boundaries

## What the tool can establish

Ledgislate is cooperative correctness infrastructure. It can detect mismatched
inputs, stale epochs, corrupted payloads, incompatible policies and unsupported
action observations under its captured contract. It cannot force a hostile agent
with full access to code, hooks and ledger files to be truthful. A local hash is
not a signature, remote attestation or proof that tests ran.

Explicit runner scripts and adapter code execute with the user's privileges.
Process separation can contain crashes/noisy output; it is not a sandbox. There
is no hosted permissions service, identity provider, encryption guarantee or
compliance certification in this plan.

## Admission boundaries

Reject special configuration/state/lock files before blocking reads. Validate opened
descriptors and stable lock identities, and close descriptors on every error path.
Use safe temporary placement, nontraversing archive extraction and explicit symlink
semantics. Do not follow evidence links outside declared roots or execute captured
Markdown/log content. Unicode/byte paths and terminal controls must render safely.

Use strict JSON parsing with duplicate/unknown field checks and finite numeric
values. Large inputs must stream or fail explicitly. A resource guard cannot turn
partial evidence, partial diff or truncated gate population into success.

External argv is passed as argv, not shell-constructed text. Explicit shells and
editors are recorded/user-selected execution. Metadata discovery, help, completion,
status, check and impact never load project code or fetch dependencies.

## Secrets and retention

Capture only explicit nonsecret environment values. Evidence may still contain
secrets supplied by users or test output; keep private file permissions and clear
scope warnings. Redaction creates a derived representation with loss annotations.
Do not duplicate raw messages/logs in permanent structural journals, preview
receipts or batch bodies when retention is meant to delete them. Digests of secrets
can still leak information and are not encryption.

Ordinary deletion leaves documented minimal identity/action metadata. Explicit
full metadata purge has different consequences and must not silently remove
idempotency/recovery barriers. Backups may retain previously deleted data under
their separate policy; make that fact operationally clear.

## Hostile input audit (18.01)

`tests/test_hostile_inputs.py` runs the real `ledgislate` executable as a
process with a timeout for every probe. Each probe must end in a typed JSON
failure, never a traceback, an `internal_error` or a hang. The corpora:

- **JSON boundaries:**
  - batch requests and maintenance plans;
  - rule cases (from a file and from standard input);
  - rewrite mapping files and environment files;
  - `--commit-args`, `--config` and derivative documents;
  - archive and backup manifests.

  Each boundary receives empty, truncated, deeply nested (200,000 levels),
  duplicate-key, non-finite, BOM, invalid UTF-8, NUL, control-character,
  wrong-shape and oversized input.
- **Markdown catalogues:** invalid UTF-8, NUL, terminal escapes, half a
  million lines, deeply quoted text and unbalanced fences.
- **Special files and paths:** FIFOs, `/dev/zero`, a descriptor that never
  ends, unreadable files, symlink loops, missing paths, and names with
  terminal escapes and newlines. A `GATES.md` that is a FIFO is refused before
  any blocking read.
- **Damaged state files and argv oddities.**

The audit found one defect class: input nested deeper than the JSON decoder
allows raised `RecursionError` and surfaced as `internal_error` at eight
boundaries. Every JSON input site now reports it as a typed
`invalid_request`, and so do canonical state and manifest parsing and case
decoding during import. This bounds nesting; it is not a parser sandbox.

**Path boundaries.** Directory capture records internal links as links and
refuses any symbolic link that points outside the captured directory. It
never reads the target. Archive import refuses absolute and `..` member
paths, links and devices (17.03).

**Output.** Human output escapes terminal controls (ESC, OSC, BEL) and
bidirectional overrides in messages and file names.

**Secrets.** Message text, inline batch evidence and log bytes are stored
only as payload objects, which retention deletion removes from every file
(16.05). Transactions, projections, receipts and capture records hold only
digests and sizes. Ambient environment variables are never captured. Only
explicitly whitelisted, non-secret names may be captured, and the
secret-name filter refuses whitelisting for names such as:

- tokens, keys, secrets and passwords (including `*PWD`);
- JWTs and `*_AUTH_*` names;
- session and cookie values;
- DSNs and webhooks;
- `NETRC`;
- database, broker and cache URLs;
- SSH and Git credential helpers.

It is a conservative name filter, not a detector: it also refuses the
harmless `PWD`. It cannot see secrets inside other values or files.

Hashing is not encryption, worker separation is not a sandbox, and none of
these checks claims either.

## Races

Use exact revisions, identities and epochs at publication. Never hold ledger locks
around Git or arbitrary code. Detect observable noncooperating changes without
claiming immunity to hostile directory mutation. Before/after workspace hashes do
not rule out transient changes. Reset/action ordering that is unprovable remains
unqualified/unknown rather than guessed from timestamps.

Tests include positive-controlled network/import/write sentinels, FIFO and descriptor
races, path traversal, malformed protocols, terminal escapes, secret canaries,
concurrent reset/import and GC/pin races. See [testing](testing.md),
[storage/recovery](storage-and-recovery.md) and [evidence](evidence.md).
