# Lossless authored catalogue parsing

Task 01.01 implements parsing and localized edits of supplied `GATES.md` bytes;
01.02 extends metadata for [frozen profile resolution](profile-resolution.md).
The parser admits authored definitions; it does not resolve profiles, validate
dependency graphs, create qualifications or interpret checked templates as results.
Those operations retain their own implementation and acceptance owners.

## Delivered boundaries

`ledgislate.domain.catalogue.parse_catalogue(source)` accepts UTF-8 `bytes` and
returns a frozen `Catalogue` containing the original bytes and tuples of frozen
gate/profile values. It performs no filesystem access, configuration discovery,
runner loading or execution. `CatalogueError` extends the typed `InvalidRequest`
failure and includes a byte offset and human-readable line/column location.

Each definition has its stable `id`, display `title`, acceptance `description`
and half-open byte spans for the definition, heading, title, metadata comment and
description. A span slices the original `Catalogue.source` directly. Offsets are
byte positions, not Unicode character positions. The parser preserves UTF-8
spelling, an initial byte-order mark and LF, CRLF or CR line endings without
normalization. Descriptions retain their interior bytes; surrounding blank lines
are excluded from the description span and remain untouched layout. Only ASCII
space/tab lines are blank: Unicode spacing characters remain authored content
and cannot separate a definition heading from its metadata as a blank line.

`ledgislate.services.catalogue.propose_edit(source, kind, identity, ...)` returns
a frozen `CatalogueEdit` with parsed `before` and `after` catalogues retaining
their exact source bytes. It delegates to
`replace_definition(document, kind, identity, *, title=None, description=None,
metadata=None)`, which replaces only addressed spans and reparses the entire
result. These are internal implementation interfaces. The delivered public API
and CLI still expose their existing bootstrap operations.

## Authored grammar

The [repository example](../examples/GATES.md) is an executable parser fixture:

```markdown
## Profile commit — Qualify a patch

<!-- profile: {"id":"commit","action":"git.commit","gates":["test/unit"]} -->

- [ ] **test/unit — Run unit checks**

<!-- gate: {"id":"test/unit"} -->

Satisfy the full obligation for the captured inputs.
```

Definitions use these heading forms with zero to three leading spaces. A gate
checkbox may contain a space, `x` or `X`; its `template_checked` flag is display
information with no completion or readiness authority. The matching reserved
comment follows the heading with only blank lines between them. A comment may
span multiple lines, but must occupy its own lines. Metadata `id` must match the
heading exactly. Malformed reserved headings, orphan or misplaced reserved
comments and unterminated reserved comments reject the catalogue. Top-level
checkbox-list syntax is reserved for definitions; put illustrative checklists
inside a code fence.

An acceptance description follows the metadata and ends at the next definition
or ordinary ATX heading outside opaque content. Profile descriptions have the
same boundary rule. A title is display text, while acceptance prose is normative
input for the later policy-revision service; parsing alone computes no revision.

Backtick and tilde code fences use at least three matching characters, with up to
three leading spaces. A closing fence has the same character and at least the
opening length. Apparent headings and metadata inside fences are prose, including
malformed examples. An unclosed fence continues to end of file. Four-column
indented code lines and ordinary HTML comments are also opaque. Fenced text
inside a real description remains part of that description. Unicode line
separators such as U+2028 and U+0085 do not introduce Markdown lines.

Comment markers inside inline backtick code are literal text. A code span closes
with a backtick run of exactly the opening length; other runs and backslashes
inside it are content. Backslash escapes of ASCII punctuation outside code also
keep comment markers literal, so an odd number of backslashes before `<` escapes
an opener and an even number leaves it active. Unmatched backticks are prose.
Code spans can continue across physical lines within a prose paragraph. Blank
lines, headings/definitions, lists, quotes, thematic/setext boundaries, indented
or fenced code and standalone HTML comments bound this lookahead; a backtick in
a later block cannot hide an intervening definition. Once a real HTML comment
opens, its contents remain opaque until its closing delimiter, regardless of
backticks or backslashes. Orphan reserved comment prefixes reject even when the
`gate` or `profile` label follows the opener on a later physical line.
List and quote paragraphs can contain their own multiline code spans; starting
those blocks bounds the preceding paragraph without truncating their own prose.

Gate IDs are case-sensitive ASCII strings of slash-separated, nonempty segments
containing letters, digits, underscore, dash or dot. A segment cannot be `.` or
`..`. These identities are not filesystem paths. Profile IDs match
`[a-z0-9]+(?:-[a-z0-9]+)*`. Gate and profile namespaces are separate; duplicate
identities within either namespace reject. No case folding or Unicode
normalization changes identity or descriptive text.

## Strict metadata schema

Unknown fields, duplicate JSON keys at any depth, malformed JSON, non-finite
numbers, invalid UTF-8 and unpaired Unicode surrogates reject the entire input.
Disallowed control characters reject rather than becoming invisible syntax.
Wrong types and explicit `null` never invoke defaults.

| Object | Required fields | Optional fields and meaning |
|---|---|---|
| Gate | `id` matching its heading | `required`: boolean, defaults to `true`; `requires`, `after`, `consumes`: arrays of distinct gate IDs, default empty; `inputs`; `evidence`; `matrix`; `satisfaction`; `weight`; `retention` |
| Profile | `id`, nonblank whitespace-free `action`, `gates` array of distinct gate IDs | `requirements`: gate-ID to `required`/`optional`/`disabled` mapping; `allow_empty`: boolean, defaults to `false` |
| Inputs | `mode`: `candidate`, `declared` or `artifact` | `sets`, `context`, `artifacts`: arrays of distinct nonblank whitespace-free strings, subject to the mode rules below |
| Evidence | `accept`: array of distinct attachment kinds | `report`: completeness policy; kinds are `message`, `file`, `directory`, `execution` |
| Report policy | None | `no_skips`: boolean, default `true`; `complete_inventory`: boolean, default `true`; `required_rows`: distinct nonblank row strings, default empty |
| Weight | `duration_ms`: nonnegative integer milliseconds | `mode`: `fallback` (default) or `override`; always an authored estimate |

Omitted `inputs` means complete candidate binding. An explicit object must name
its mode. `declared` requires nonempty `sets`; `artifact` requires nonempty
`artifacts`. `sets` is allowed only in declared mode. Candidate mode forbids
`artifacts`; declared mode may explicitly include them. Context names may occur
in every mode. The parser retains absent optional arrays separately from explicit
empty arrays and does not resolve any of these names against configuration.

Omitted `evidence` remains unspecified, represented by `accept=None`; it does not
authorize every evidence kind. Explicit empty acceptance arrays remain empty.
Optional evidence `report` opts into [structured test completeness](execution-reports.md).
Absent report policy preserves ordinary evidence semantics; its presence and all
three field values are semantic gate-contract inputs.
Profile gate arrays may be empty syntactically, but only an explicit
`allow_empty=true` permits an empty resolved active population to be ready.
The profile resolver enforces membership and requirement dispositions; syntax
parsing alone does not resolve references or activate policy. Gate `matrix`
objects must have at least one axis named with `[a-z][a-z0-9_-]*`, each containing
a nonempty array of distinct nonblank Unicode values without whitespace or
controls. Axes and values are represented as sorted immutable tuples while
original source bytes remain unchanged. Missing matrix means one singleton.
The [resolution contract](profile-resolution.md) specifies expansion and IDs.
Gates may list `satisfaction` kinds (`waiver`, `not_applicable`) their policy
permits; see [cases](cases.md#waivers-and-not-applicable-decisions).
An omitted `weight` means no authored estimate. Explicit zero is allowed, while
null, booleans, strings and fractional durations reject. An authored weight
cannot claim measured provenance or attach run IDs; see the exact precedence
and provenance rules in [gate weights](gate-weights.md). Weight is excluded from
the semantic gate contract and captured in the presentation policy revision.
A gate's `retention` (27.06) names the retention class for evidence its passed
results record, a lowercase name such as `"summary"` or `"bulky"`. A result that
did not pass keeps the `failing` class. Like weight, it is excluded from the
gate contract and captured in the presentation revision, so changing it never
stales a result; see
[run evidence](run-evidence.md#retention-classes-for-summaries-and-captures).
Action names and dependency references remain inert during parsing; task 01.03
performs [graph mapping and validation](dependency-graphs.md) during profile
resolution. Unsupported fields still reject.

Raw `<!--` or `--` inside metadata is unsafe comment content and rejects.
Represent delimiter-like values with JSON Unicode escapes, such as `\u003c` and
`\u002d\u002d`. The editor emits ASCII JSON and escapes `<`, `>`, `&` and double
hyphens so delimiters inside values cannot terminate or nest the HTML comment.
Escaped values decode to their original strings without being executed.

## Localized edits and explicit files

The editor accepts `kind="gate"` or `kind="profile"` and an existing stable ID.
`None` leaves an addressed field unchanged; an empty description removes its
body. Replacement metadata is a complete object and must keep the same ID.
Editing never renames, adds or removes a definition. It also rejects text that
changes another definition or parses differently from the requested title or
description. Even caller-modified frozen values are checked against the original
source before their spans are used. Unaddressed bytes, including mixed line
endings and template checkboxes, remain identical.

`ledgislate.adapters.files.catalogue.read_catalogue(path)` reads an explicitly
supplied file into a `CatalogueFile`. `write_catalogue(snapshot, edit)` validates
the complete proposed bytes and checks captured file identity, bytes and mode
before replacing that file. Invalid input is rejected before a temporary output
file is created. A successful standalone replacement preserves ordinary
permission bits and does not rewrite unrelated paths. Stale snapshots and
unsupported file types reject rather than overwriting a different file.

The localized byte-preservation and stable-identity guarantees come from
`propose_edit` and `replace_definition`. The file adapter accepts complete
validated before/after documents, including a caller-constructed `CatalogueEdit`;
it revalidates their bytes but does not enforce identity preservation between
arbitrary replacement documents. Use `propose_edit` when requesting a localized
edit. Neither path establishes graph validity or activates policy.

This adapter is a local authored-file operation. It does not publish a ledger
generation, activate policy or provide cross-process compare-and-swap against an
uncooperative editor. Its ordinary mode guarantee does not claim preservation of
arbitrary ACLs or extended attributes. Symlinks, multiply linked files, special
permission bits and detected extended attributes are refused. Replacement checks
ownership preservation and refuses when it cannot preserve the captured owner
and group. ACLs that the platform does not expose as extended attributes are
outside this adapter's supported file contract. Adding, retiring and importing
definitions and whole-proposal validation are described in
[catalogue authoring](catalogue-authoring.md).

## Focused verification

Use the shared [retained harness](verification-harness.md) for item acceptance.
The item suites are `test_catalogue_parser`, `test_catalogue_editing`,
`test_catalogue_files` and `test_catalogue_literals`; include the affected architecture and bootstrap guards in
the acceptance inventory.
For example, with the retained independently enumerated case IDs:

```sh
python3 -B tools/run_checks.py --root . \
  --output-dir verification/01.01/attempt-new \
  --input src --input tests --input tools --input spec --input doc --input examples \
  --input README.md --input MANIFEST.in --input pyproject.toml \
  --input TASKS.md --input TODO.md --input DONE.md --input verification/README.md \
  --input verification/01.01/expected-correction.json \
  --expected-ids verification/01.01/expected-correction.json \
  --module test_catalogue_parser --module test_catalogue_editing \
  --module test_catalogue_files --module test_catalogue_literals \
  --module test_architecture_cli.ArchitectureCommand.test_all_checks_run_through_public_command \
  --module test_bootstrap.Bootstrap.test_all_module_imports_are_silent_and_guarded \
  --module test_bootstrap.Bootstrap.test_sentinels_have_independent_positive_controls \
  --timeout 120
```

Each attempt requires a new output directory and an expected inventory matching
its selected rows. Retain commands, input bytes, discovered/executed IDs, actual
outcomes and failed attempts. Parser expectations use independently authored
values and byte slices; filesystem witnesses use real disposable files. These
checks do not qualify installed sequence workflows, policy activation, durable
ledger storage or unexecuted release-platform rows.

The correction invocation uses the actual architecture command to check current
imports, links, requirement references and public reports. Its unchanged checker
negative controls retain their earlier evidence. Catalogue, file and import
coverage is rerun when the production parser changes; the earlier installed
foundation artifact remains evidence for its captured bytes, not the new parser.
