# Authored and machine file formats

## Two independent catalogues

The top-level `TASKS.md` in this bundle is native Queuetie implementation planning.
Its named `sequence` comments and task metadata follow the supplied reference
format. Runtime Ledgislate uses a different local `GATES.md` catalogue with
`profile` and `gate` comments; Queuetie does not parse those as implementation tasks.

```markdown
# Qualification gates

## Profile commit — Qualify a staged patch

<!-- profile: {"id":"commit","action":"git.commit","gates":["test/unit","test/integration","review/diff"]} -->

- [ ] **test/unit — Run unit checks**

<!-- gate: {"id":"test/unit","required":true,"requires":[],"after":[],"consumes":[],"inputs":{"mode":"declared","sets":["source","shared","unit"]},"evidence":{"accept":["message","file","directory","execution"]}} -->

The complete unit obligation must be satisfied for the captured inputs.
```

Task 01.01 implements this version-1 parsing subset; the
[parser contract](catalogue-parser.md) specifies the delivered grammar, metadata
schema, byte spans and localized edits. Task 01.02 adds
[explicit profile populations](profile-resolution.md); policy activation remains
a later service. Task 01.03 maps and validates [dependency graphs](dependency-graphs.md)
without inferring edges from grouping or matrix axes. Task 01.04 derives
[semantic and presentation revisions](policy-revisions.md) from these definitions. Example template boxes have no runtime
completion authority. Runtime checkboxes appear only in a generated per-case
`LEDGER.md` with explicit case/candidate/generation headers and satisfaction labels.

## Authored grammar

Gate IDs are stable case-sensitive strings, not file paths. Allowed
characters are ASCII letters, digits, underscore, dash, dot and slash, with a
nonempty segment structure and no `.`/`..` segments. A title is display text;
acceptance prose is normative and contributes to the semantic gate revision.
Profile IDs are lowercase kebab-case. The implemented profile syntax declares
explicit gate IDs, an action name, optional requirement dispositions and an
explicit empty-profile policy. Gate definitions may declare nonempty matrix axes;
01.02 resolves every Cartesian instance without filtering by host or results.
Neither ordering nor a shared prefix implies dependence.

Parse Markdown with fence-aware source spans. A task-like line or metadata comment
inside a code fence is prose. Reject duplicate JSON keys, unknown fields, non-finite
values, malformed Unicode, conflicting IDs and unterminated reserved structure.
Authoring emits comment-safe JSON and preserves unaddressed text/line endings.
The production parser validates the full post-edit catalogue before the standalone
file adapter publishes it. This does not yet provide complete authoring proposals
or ledger-generation publication.

`inputs.mode` is `candidate`, `declared` or `artifact`. Declared mode names closed
input sets in `ledgislate.toml`; omitted input declarations default conservatively
to complete candidate binding. Additional context/artifact dimensions are explicit
in the contract. Global inputs cannot be excluded locally. A declared gate's
optional `inputs.exclude` lists `{include, reason}` rules for paths that cannot
affect it ([per-gate exclusions](rule-language.md#per-gate-exclusions-2401)), and
`inputs.normalize` lists `{include, normalizer}` rules for
[content normalizers](rule-language.md#content-normalizers-2402).
The complete grammar and examples are in [rule language](rule-language.md).

## Machine records

Each record has a schema version, typed identity and content digest where relevant.
Use algorithm-tagged Git IDs and evidence digests. Store absence as explicit null
only where permitted; missing information is not the same as an empty inventory.
Timestamps record observations and retention scheduling, never manufacture run
ordering that an epoch or durable event order should establish.

Candidate descriptors contain kind, origin, complete/unknown inventory marker,
content inventory identity, relevant action context and materialization profile.
Result records contain original candidate, ticket/epoch, outcome, input contract,
evidence references and provenance. Reset records contain exact targets, old/new
epochs, reason reference, request identity and captured generation. Action records
contain preparation/result references and external verification facts.

Large messages, command output and request attachments live in the object store.
Permanent structural receipts contain references and minimal non-secret facts,
not payload copies. A derivative or compressed representation has an independent
representation/derivation record; deleted original bytes remain explicitly absent.

## Authoritative publication

The storage root selects one coherent generation of immutable transaction records
and current projections. Markdown renderings and indexes are derived. Ordinary
edits to machine JSON are not supported mutations; diagnosis must report damage
rather than infer a new valid completion from handwritten values.

The API request schema, catalogue schema and storage schema have separate versions.
An unknown version fails explicitly. Upgrades are explicit, previewable and
recoverable; reads do not migrate.

See [storage/recovery](storage-and-recovery.md), [API](api.md) and
[configuration](configuration.md).
