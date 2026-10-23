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

## Pure inspection (18.04)

`status`, `check`, `impact`, `history`, `evidence`, `cases`, `rules test`,
`verify`, `diagnose`, help, completion, `--version` and `capabilities` are
inspection. They are usable offline and read-only:

- They write nothing: not the state root (no lock file, temporary, cache,
  draft or first repository registration; an unregistered repository is
  resolved in memory only), not `.git`, and not the working tree. `impact`
  observes a candidate without retaining its payloads, for commit, file-set
  and workspace cases alike.
- They open no socket and resolve no name. Git children run with
  `GIT_NO_LAZY_FETCH=1`, `GIT_TERMINAL_PROMPT=0` and `GIT_OPTIONAL_LOCKS=0`, so
  the index is never refreshed. Git honours `GIT_NO_LAZY_FETCH` from 2.45. With
  an older Git, inspecting a partial clone can still fetch missing objects from
  its promisor remote ([platform matrix](platform-matrix.md#adapter-capabilities)).
- They execute no repository content. The only children are Git plumbing
  (`rev-parse`, `symbolic-ref`, `ls-files`, `cat-file`), which runs no
  filter, textconv, pager or external diff. Every Ledgislate Git child also
  overrides `core.fsmonitor=false` through environment configuration, which
  outranks the repository's own, so a configured monitor program never runs.
  Git before 2.36 reads that value as a hook named `false`, which fails, so it
  scans instead.
  Only `git config` reads that inspect the configured value itself (and run
  no program) use `exact_config=True` to see it unmasked.
  No project module, `conftest.py` or test file is imported.
- They load no provider or runner: the execution runner, process control,
  editors, materialization, derivatives and action adapters are imported
  only by the explicit commands that use them (`run`, `attempt`, `--edit`,
  `prepare`/`finalize`, `maintenance apply`). `commit-modes` loads the commit
  invocation module only for its static capability table.
- They neither compact nor collect. Retention, packing and payload deletion
  happen only through `maintenance apply`; hooks and status never run it.

Applicability needs no watcher. `check` evaluates the case's recorded
candidate against the ledger; `impact` observes the live repository and
explains each gate without recording; `refresh` records a new observation.
None reads the hook spool, checkout hints or lineage receipts, so a missed or
uninstalled hook cannot make a result stale, and deleting hook observations
changes nothing. Hooks only add convenience and accounting.

`tests/test_pure_reads.py` checks this with positive-controlled sentinels: an
audit hook in a fresh interpreter (writes, mutations, sockets, child processes,
loaded modules, repository imports), in-process socket and subprocess patches,
entry-by-entry comparisons of the state root, `.git` and the tree, and a
repository whose source, `conftest.py` and configured fsmonitor, filter,
textconv, pager and external diff record their own execution. Each sentinel is
first shown to fire on a deliberate control (a write command, a lookup and an
import, plain `git status`).

## Tracked catalogues (23.03)

A followed repository catalogue is read as a stored Git blob by its recorded
identity (`cat-file blob` with replacement objects disabled), or from bytes the
candidate already retained. No filter, textconv, hook or file-system monitor
runs, nothing is fetched, the size is checked before reading and the bytes are
hashed again. The repository supplies only the catalogue, never settings, so it
cannot raise a limit; narrowing obligations still needs a named scope decision.

Tracked input rules (26.01) are read the same way and have their own built-in
1 MiB ceiling. A tracked rules file that holds any machine-local setting is
refused whole. Narrowed rules need a named decision. This records how coverage
was loosened; it does not defend against a contributor who changes the rules
on purpose and then refreshes.

## Content normalizers (24.02)

Gate normalizers are reviewed product code (`services.normalizers`) that run
in-process on bytes already captured or read as stored Git objects. Python
comments are found with the standard `tokenize` module, which never imports or
executes the file. No project-supplied normalizer is loaded, and a file a
normalizer cannot handle with certainty keeps its raw identity.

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
