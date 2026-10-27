# Input-rule language, version 1

## Goal and deliberate limits

Provide deterministic declarative path sets and named context inputs, not a new
programming language or a dependency-inference engine. No regular-expression
code, shell evaluation, arbitrary predicates or executable import occurs during
policy parsing or readiness checks. Complex project analysis may run in an
explicit trusted script and submit a versioned complete manifest; it must retain
its own provenance and limitations.

## Path values

Paths are repository-relative logical paths with `/` separators. Absolute paths,
empty segments and `.`/`..` segments are rejected. Exact Git filename identity is
byte-based; public JSON represents valid UTF-8 paths directly and other names by
an explicit base64 byte-path variant. Render unsafe bytes escaped. The production
matcher must not silently casefold, Unicode-normalize or reinterpret backslashes
as Windows separators.

A selector is either a string glob or an object with exactly one of `literal`,
`prefix` or `glob`. A literal matches exactly. A prefix ends in `/` and matches
all descendants, not a similarly named sibling. Globs match complete logical
paths: `*` matches zero or more non-slash bytes, `?` one non-slash byte, and a full
`**` segment zero or more path segments. Dotfiles are not special. `**/a.py`
therefore matches both `a.py` and `dir/a.py`. Embedded `**`, character classes,
braces and escape syntax are outside v1; use a literal selector for metacharacters.
A backslash is a literal path byte, not an escape.

Each set is the union of its includes minus its excludes. Overlapping includes do
not duplicate entries. Set order has no precedence. A gate includes the union of
its referenced sets and globals. A local exclusion cannot remove a global input.
Missing optional literals have explicit absence identity; globs bind their full
matching population, so newly added files change the projection.

Task 06.01 implements this grammar in `domain.selectors` over exact path bytes.
`parse_selector` admits a glob string or an object with exactly one of
`literal`, `prefix`, `glob` or `literal_base64` (for non-UTF-8 names). A trailing
`**` after a directory selects its descendants only, so `src/**` does not match
a file named `src`; a leading or middle `**` matches zero or more segments.
Globs reject `[`, `]`, `{`, `}` and `!` so those bytes never acquire host
meanings; use a literal selector to match them. `select(paths, sets,
global_sets=...)` unions a gate's sets, applies their exclusions and then adds
global sets, which exclusions cannot remove. `changed_paths(old, new)` treats a
rename as affecting both paths.

## Example policy

```toml
schema = 1
[inputs]
unknown_changes = "invalidate-required"
global_sets = ["git-materialization"]

[input_sets.source]
include = ["src/**"]
[input_sets.shared]
include = ["test/support/**", "scripts/verify*.py", "pyproject.toml", "uv.lock"]
[input_sets.unit]
include = ["test/unit/**"]
[input_sets.integration]
include = ["test/integration/**"]
[input_sets.git-materialization]
include = [".gitattributes", ".gitmodules"]

[[coverage.irrelevant]]
include = ["doc/**"]
reason = "These documents are not executable inputs to the test gates; diff review still covers them."
```

`test/unit` references source, shared and unit; `test/integration` references
source, shared and integration. A `review/diff` gate uses complete candidate/change
binding. It does not become a catch-all coverage classification for the tests.
A root `new-test-config.ini` matches no declared class and conservatively
invalidates required checks. Adding it to shared is a policy revision, not a
silent extension of old evidence.

This example intentionally permits message/file/directory evidence for general
gates. A project may require directly captured execution or a validated report
for tests; the file-rule mechanism does not determine evidence strength.

## Context and external manifests

Gate contracts may name explicit context keys such as `python-runtime`,
`compiler-id`, `runner-options` or `database-fixture-version`. The recorded values
must be available in both compared input projections. An omitted material value
is unknown, not a wildcard. Secrets should not be stored as context; use a
nonsecret version identity or mark the dependency unverifiable. Hashing a secret
is not a general secrecy guarantee.

A Git commit invocation candidate supplies the context keys `tree`, `parents`,
`invocation`, `invocation_cwd` and `invocation_index`. It supplies `message`
(the final `-m` message identity) only when a message was given. A gate naming
`message` is therefore unknown for an editor-written message. The produced
commit's message is compared after the action
([12.03](actions.md#produced-trees-parents-and-final-metadata-1203)).

Generated dependency manifests declare whether they are complete for the gate,
the candidate/contract that produced them and the tool/config identity. Unioning
partial observed dependencies does not prove a closed input set. Dynamic discovery
may add conservative dependencies; narrowing requires a new explicit contract.

## Authoring and tests

Task 06.06 implements rule tests as `services.impact.rule_test`.

`rules test` accepts before/after inventories and independently expected per-gate
results. Explanations report selector matches, unknown coverage and global inputs.
Test additions/deletions, cross-directory renames, shared fixtures, absent literals,
changed test discovery, mode/type/symlink changes and case/byte-path behavior.
Unknown fields/patterns fail before policy publication. The delivered reference
model implements a documented UTF-8 fixture subset, not byte-path production
admission or complete Git semantics.

See [configuration](configuration.md), [invalidation](invalidation.md) and
[example policy](../examples/ledgislate.toml). These rules may also live in a
repository-tracked file that each case freezes and that changes only through
`policy refresh`
([tracked input rules](configuration.md#repository-tracked-input-rules-2601)).

## Per-gate exclusions (24.01)

A declared-input gate may state, in its own input declaration, path patterns
that cannot affect it, each rule with a written reason (at least 10
characters). The rules use this selector grammar: a glob string such as
`docs/**` or `**/*.md` (a pattern without a slash is not implicitly
recursive), or a `literal`, `prefix`, `glob` or `literal_base64` object.

```json
"inputs": {"mode": "declared", "sets": ["source", "shared", "unit"],
           "exclude": [{"include": ["docs/**"],
                        "reason": "Documentation never affects unit test outcomes."},
                       {"include": ["**/*.md"],
                        "reason": "Markdown prose is not read by the unit tests."}]}
```

- **What they exclude.** An exclusion classifies only paths that no input set
  and no `[[coverage.irrelevant]]` rule names. Such a path no longer triggers
  that gate's unknown-change fallback, while other gates (for example a
  whole-candidate diff review, or a gate without the rule) still treat it as
  usual.
- **What they never exclude.** They never remove one of the gate's own set
  inputs or a global input. Such an overlap is reported and the path stays
  an input. Every other unclassified path keeps the conservative fallback.
- **Contract.** The rules are part of the gate's frozen contract, so adding,
  removing or changing one is a policy revision that recertifies that gate's
  `inputs` aspect. A gate without rules keeps its earlier contract identity
  exactly. Exclusions are refused outside declared mode.
- **Explanations.** Each rule is named `GATE#exclude[N]` by its position.
  `impact` lists each gate's `excluded` paths with the rule and reason (also
  in its explanation text). `status` lists each gate's `exclusions` among the
  current candidate's unclassified paths. `rules test` fixture gates accept
  the same `exclude` rules, and its result lists every exclusion and overlap
  each case exercised.

## Content normalizers (24.02)

A declared-input gate may opt in, per path pattern, to a versioned normalizer.
The gate's projection then uses the file's normalized identity instead of its
raw content identity, so a change the gate cannot observe does not stale it.
Normalization is never global, and each path takes the first matching rule.

```json
"inputs": {"mode": "declared", "sets": ["source", "unit"],
           "normalize": [{"include": ["src/**"], "normalizer": "python-comments@1"},
                         {"include": ["test/unit/**"], "normalizer": "whitespace@1"}]}
```

- **`whitespace@1`** turns CRLF and CR line endings into LF and removes
  trailing spaces and tabs from every line. Any other byte, an added or
  removed line, or a binary file (one containing NUL) counts as changed.
- **`python-comments@1`** removes ordinary comments found by the standard
  `tokenize` module, with the whitespace before them, keeping every line.
  Line numbers therefore never move. Editing, adding or removing a trailing
  comment, or the text of a comment line, is ignored. Adding or removing a
  whole line is a change. Strings, including docstrings and doctests, are
  never touched. A shebang, an encoding declaration on line 1 or 2, pragmas
  (`type:`, `noqa`, `pragma`, `pylint:`, `fmt:`, `isort:`, `mypy:`,
  `pyright:`, `ruff:`, `nosec`, `pyre-`) and any comment containing `>>>` are
  kept as significant. The detected encoding and any byte-order mark are part
  of the identity.
- **Conservative.** A file that does not tokenize, does not decode, or
  exceeds 8 MiB keeps its raw identity, so any change counts. So does a file
  whose bytes cannot be read from the candidate (retained bytes or the
  repository's stored object).
- **Policy.** The rules, with their normalizer identities, are part of the
  gate's frozen contract. Adding, removing or upgrading one (a new
  `name@version`) is a policy revision that recertifies the gate's `inputs`
  aspect. Gates without rules keep their earlier contract identity, and an
  unknown normalizer is refused.
- **Raw identities stay recorded.** The candidate inventory keeps every raw
  identity; only the gate's projection entry uses the normalized one.
- **Explanations.** `impact` lists each gate's `ignored` paths with the
  normalizer, and its text says
  "PATH changed only in content ignored by NORMALIZER".

Normalizers are reviewed product code in `services.normalizers` (the domain
registers their names); no project-supplied normalizer is ever loaded.
Other languages need new, explicitly registered normalizers.

**Reading and reuse (30.11).** A request reads its candidate's blobs through
one reader (`FileLedger.blob_reader`): the case's repository is resolved once,
and every stored object comes from one `git --no-replace-objects cat-file
--batch` session, with the same guarantees as before: no replacement objects,
no fetching (`GIT_NO_LAZY_FETCH`), no filter, textconv or monitor, and each
object's type and size checked and its bytes hashed again (a blob over the
limit is read past and refused, keeping the session in step). Each blob is
read once, every normalizer that needs it runs, and its bytes are released.
Normalized identities are pure functions of the versioned normalizer and the
raw identity, so they are reused from a bounded in-memory cache within a
process; a blob whose bytes were unavailable is not remembered, and nothing
is written, so inspection stays read-only.
