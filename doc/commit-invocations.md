# Effective commit invocation capture (12.01)

`git.invocation` captures the content selected by an explicit, supported Git
commit invocation. It does not execute the user's commit, install hooks, amend
history, or qualify final commit metadata. Existing shared candidate, projection,
publication, materialization and action-verification operations remain the owners
of those operations. This is the invocation-capture member, not the commit
sequence's later wrapper, final-metadata, amendment or release gate.

## Public entry points

`ledgislate commit-modes --json` lists static capabilities without opening a
ledger, discovering Git, reading an index, or executing external code.

Use `begin` or `refresh` with `--commit-args JSON`. JSON is the exact argument
array **after `git commit`**, not a shell command; it is never shell-expanded.
The absolute `--repository` directory is the invocation's working directory,
including any subdirectory prefix used to interpret relative pathspecs. Configure
a `commit` profile as described in [CLI workspace setup](cli.md).

```sh
ledgislate begin --state-root /absolute/state \
  --repository '/absolute/repository with spaces' --profile commit \
  --commit-args '["--include","--","src/app.py"]' \
  --request-id capture-include-1 --json
```

An explicit empty array `[]` selects the verified invocation adapter's staged
mode. Omitting `--commit-args` when opening a case preserves the existing
[`git.staged` adapter](staged-capture.md), rather than silently changing its
contract. On an invocation case, omitted arguments on refresh, impact, action
preparation and preflight preserve the recorded array and effective index. An
explicit refresh can change the selection; request identity includes the exact
invocation context even when the two modes produce the same content tree.

Name the returned qualification when continuing a case with an alternate index:

```sh
ledgislate refresh --state-root /absolute/state \
  --qualification QUALIFICATION_ID --repository /absolute/repository \
  --request-id recapture-2 --json
```

`QUALIFICATION_ID` above stands for the actual identifier returned by `begin`.
The repository-only current-case selector is still scoped to its supplied
index, as before. It is not an implicit lookup of every alternate-index case.
An invocation case remembers its explicitly supplied `--index /absolute/path`
when recaptured by qualification. A different repository/worktree/index requires
a separate case; an omitted argument array cannot silently change its pathspec
working directory. Explicitly supply the array to change that directory.
Ambient Git location overrides are refused, except that an explicit `--index`
takes precedence over `GIT_INDEX_FILE`. Ambient pathspec overrides are refused;
encode their meaning with supported explicit pathspec magic instead.

The registry boundary also provides `CommitInvocationAdapter` with request
fields `path`, JSON `argv`, and optional absolute `index`. Its no-store capture
is read-only inspection, not a promise to retain newly observed blobs. The
composition-root `FileLedger.capture(..., commit_args=tuple)` performs repeat
capture and retains blobs for durable qualification. There is no separate domain
model or shadow action ledger for this adapter.

## Declared content-selection modes

| Mode | Example argument array | Native selection |
| --- | --- | --- |
| Staged | `[]` | Current effective index, including partial staging, not unstaged edits. |
| All | `["--all"]` or `["-am","message"]` | Native tracked-file updates/deletions plus applicable indexed additions. |
| Paths | `["--","a.txt"]` | Native path-only commit: selected working contents, other paths from HEAD. |
| Only | `["--only","--","a.txt"]` | Native explicit path-only selection. |
| Include | `["--include","--","a.txt"]` | Native selected working paths included with already staged contents. |

Each mode accepts an explicit alternate index. Filenames are byte-safe in the
inventory. Path arguments support native literal, top, glob, exclude and other
non-attribute pathspec magic; quotes, spaces, newlines and leading hyphens are
ordinary argv characters, not shell syntax. For example, use
`["--",":(literal)literal[1].txt"]` to select a literal bracketed name. Native Git
is the oracle for unmatched paths, intent-to-add, assume-unchanged, deletions,
symlinks and executable modes. `--include` is not replaced with `git add`:
Git may refuse an untracked path not known to its index, and capture retains that
refusal rather than making up a new commit mode.

The closed option grammar accepts `-a/-o/-i` and their long forms, `-m/--message`
(including attached values and common short clusters such as `-am`),
`-q/-v/-n`, `--quiet`, `--verbose`, `--no-verify`, `--no-gpg-sign`, `--allow-empty`
and `--allow-empty-message`. Messages and presentation options are retained as
invocation facts, **not** certified final metadata. The private capture commit
always uses a synthetic message and permits an empty change: a captured tree is
not a promise that the user's eventual Git command will succeed or create an
object. Option abbreviations and unknown options are not guessed.

## Nonmutating selection and durable inputs

Capture discovers the actual Git/common/worktree/index paths and HEAD, reads the
index bytes, and checks supported index framing before Git loads it. Split-index
queries can otherwise freshen shared-index timestamps. Index-loading inspection
uses a disposable copy; the original index is never refreshed or repaired.
Supported framing includes index versions 2–4 and SHA-1/SHA-256 object formats.
Sparse/split indexes and skip-worktree entries are refused before expansion.

Only necessary local HEAD, tree and indexed objects are read and independently
checked against their Git identities. A temporary repository receives these
objects and a copied index. The actual Git executable prepares a private commit
using the parsed native selection options and the original worktree as read-only
input. It receives a fresh environment, empty hooks/template/config locations,
no signing or editor, no fetching, no automatic maintenance and no source
object-store alternates. Content-sensitive supported `core` settings, such as
`core.filemode`, are copied explicitly. Source hooks and configured conversion
programs never run during inspection. The disposable commit is discarded; it
is neither a user action nor an evidence commit in the source repository.

The resulting inventory and tree use native Git object IDs and exact modes.
Facts retain the executable path/version, argv, mode, invocation directory,
repository/index and HEAD/ref observation. Context binds the tree, expected
parents, exact argv, directory and index. Mutable context/index/configuration is
checked again; the composition root compares two independently captured trees
and contexts before publication. A detected intervening change refuses with a
conflict. This is observation of mutable inputs, not a filesystem lock or a
promise that another process cannot edit after capture.

New worktree blobs may never have existed in the source object database. Durable
capture therefore stages their exact bytes into the existing local object store,
binds Git blob IDs to owned SHA-256 objects in candidate provenance, and includes
those objects in the existing atomic publication's references. Materialization
verifies both identities and works after deletion of the original checkout.
Missing or corrupt retained bytes refuse execution; they never fall back to
new live working bytes. Captured inventory including the admitted ledger's own
state directory is refused before blob staging or publication. Local ledger
state must stay outside the proposed commit.

### The ordinary staged commit (30.07)

With no pathspec, no `-a`/`-o`/`-i` and no `--amend` (messages and the other
accepted flags change neither the tree nor the parents), `git commit` records
exactly the frozen index's entries on top of HEAD. That case, which includes
the pre-commit hook's empty argv, skips the private repository: every guard
above still runs and the index snapshot is still frozen and framed, but the
tree is hashed from the snapshot's entries (intent-to-add excluded) exactly as
the [staged adapter](candidates.md) hashes it, the objects those entries name
are checked present with `cat-file --batch-check` without reading their bytes,
and the parent is the observed HEAD. A missing object refuses with the same
error the native path gives. Bytes are read only when the capture retains
them. The capture observes the repository, the index snapshot and the
configuration twice, and since the selection comes from that snapshot alone,
the composition root does not capture it a second time. Every other mode,
`--amend` included, still uses the private native commit and two captures.
The result is identical to the native path's: content identity, context,
provenance and retained blob mapping (`test_hook_capture.py`). A hook capture
runs a fixed 15 Git processes whatever the unchanged tracked payload (96, and
up to 269 MB of Git output with a 64 MiB tracked binary, before).

Read-only `impact` and action preflight use the same invocation without retaining
new objects. Publication and candidate execution continue through shared domain
operations. Capture or external Git is never run while holding a ledger writer
lock. Failed/raced captures may leave unreferenced staged objects under the
normal storage/retention protocol, but publish no candidate or qualification.

## Refusals and hook changes

Unsupported content/context includes conflicting content flags, `--all` with
paths, path-required `--only/--include` without paths, amend, interactive/patch
selection, pathspec/message files, author/signing options, sparse/split indexes,
skip-worktree, fsmonitor, replacement refs/grafts, and active merge, rebase,
cherry-pick or revert operations. Worktree selection with submodules, conversion
attributes (`filter`, `text`, `eol`, `working-tree-encoding`, `ident`), non-false
`core.autocrlf`, or attribute-based pathspec magic is refused. Conservative
attribute checks cover indexed and worktree attribute sources across the
repository, including paths outside the requested selection. Staged gitlinks
retain their object IDs; submodule contents are not fetched or materialized by
this capability. Unmerged entries conflict; missing local objects cannot qualify.
Unknown mandatory index extensions or malformed input receive explicit errors.

A real hook may change the effective temporary index used by Git's path-only
commit even when the real index looked unchanged earlier. Capture never treats
its pre-hook result as final evidence. Before action preparation, invocation
recapture refreshes applicable projections; changed qualified inputs cannot
silently retain readiness. Preflight reports changed inputs without writing.
After an actual external Git commit, the existing action adapter verifies the
produced object's tree and parents against the prepared candidate. A hook-edited
object is observed-unqualified; finalization refuses and does not consume the
case's clearance. Renew qualification and prepare an appropriate action rather
than relabeling the mismatched object. Final message/author/signature-sensitive
qualification is checked after the commit exists (12.03): see
[produced trees, parents and final metadata](actions.md#produced-trees-parents-and-final-metadata-1203).
Capture adds the context value `message` (the digest of Git's default
whitespace cleanup of the `-m` paragraphs) only when `-m`/`--message` is given.
Task 12.04 accepts `--amend` (with `-m`, `--no-edit` or an editor) and
records `amends`; see
[first, detached and amended commits](actions.md#first-detached-and-amended-commits-1204).
The [wrapped commit](commit-wrapper.md)
(12.02) runs Git for exactly the captured invocation and hands its action
identity to hooks.

## Verification

`tests/test_candidate_invocation.py` creates real repositories for every declared
mode and alternate-index combination. Independent native commits supply expected
trees and inventories. It covers partial staging, unborn/detached HEAD, SHA-256,
linked worktrees, v4 indexes, pathspec magic/quoting, intent-to-add,
assume-unchanged, executable modes, symlinks/deletions, unsupported/conflicting
requests, source/index timestamp sentinels and no-execution positive controls
for hooks/filters/fsmonitor. Owned blobs are materialized after source removal.

`tests/test_action_invocation.py` covers the public CLI, atomic references,
refresh/impact, mode-sensitive retries, double-capture races, alternate-index
case identity, read-only preflight, a real mutating pre-commit hook and existing
matching-object finalization. The installed check repeats exactly these test
IDs outside the checkout, validates source/sdist/wheel/runtime identities and
runs the installed console capability command:

```sh
python3 -B -m unittest discover -s tests -p 'test_candidate_invocation.py'
python3 -B -m unittest discover -s tests -p 'test_action_invocation.py'
python3 -B tools/run_commit_invocation_checks.py --output-dir /absolute/new/output
```

The installed script preserves exact commands, logs, interpreters, Git version,
test inventories, failures and skips. It builds with the unchanged available
setuptools requirement and installs with `--no-index --no-deps`. It is the
selected 12.01 check, not an assertion that later sequence or platform gates
passed. Native semantics references: [Git commit](https://git-scm.com/docs/git-commit)
and [Git index format](https://git-scm.com/docs/index-format).
