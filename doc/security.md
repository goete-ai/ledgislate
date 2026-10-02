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
