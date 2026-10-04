# Catalogue authoring proposals

Task 01.05 adds whole-catalogue authoring over supplied bytes. Nothing here
discovers a file, runs a command, loads code or changes the policy of an
existing qualification.

## Changes

`domain.catalogue.add_definition` appends one new gate or profile using the
document's line endings and leaves every existing byte in place.
`remove_definition` removes one definition's heading, metadata, acceptance prose
and the blank lines after it. `replace_definition` (01.01) edits title,
description or metadata in place. Each reparses the whole result and requires
every other definition to keep exactly its meaning; text that would parse as an
extra definition, or that lands inside an unclosed fence, is rejected. Stable
IDs are never renamed: an add must use an unused ID and an edit keeps its ID.

## Proposals

`services.authoring.propose_changes(source, changes, expected=None)` applies an
ordered tuple of `Change("add" | "edit" | "retire", kind, id, ...)` and returns
a `Proposal` only if the complete result is valid. Intermediate states may be
invalid — a batch can add a gate and reference it, or drop a reference and
retire its target — but the final catalogue must satisfy `validate_catalogue`:

- every `requires`, `after` and `consumes` target is an existing gate, whether
  or not any profile uses the gate;
- every profile names existing gates and resolves completely, including
  dispositions, instance mapping and acyclic graphs.

`expected` is the digest of the catalogue the caller inspected; a different
current catalogue is a stale-revision conflict. The proposal records the base
and result digests and a preview per profile: `added`, `removed`, `unchanged`
or `changed` with the exact [policy change](policy-revisions.md) — added and
removed obligations, changed aspects and scope narrowings.

Retiring removes a definition from the authored catalogue only. Revisions
already captured by qualifications are self-contained and keep describing the
retired gate, and a later refresh keeps the prior snapshot in its receipt.

## Import

`propose_import(source, imported, select)` adds exactly the `(kind, id)` pairs
named in `select` from other catalogue bytes; nothing is imported implicitly.
An ID that already exists is a conflict, never a replacement. Imported titles,
descriptions and metadata are copied as authored data: a description that looks
like a shell command, a YAML tag or a script is still only a description, and
no runner identity is created by importing.

## Publication

`adapters.files.catalogue.write_proposal(snapshot, proposal)` publishes to an
explicitly captured file. The proposal must be based on exactly the captured
bytes and its result is validated again before any temporary file is created;
a stale, tampered or dangling proposal writes nothing. Publishing the authored
file does not refresh any qualification: activation is the separate explicit
[policy refresh](policy-revisions.md).

## Settings precedence

`services.settings.resolve_settings` applies one rule to ordinary settings:
explicit input, then workspace configuration, then built-in default, per key.
A present key wins even when empty or false; only an absent key falls through.
Unknown keys and wrongly typed values reject in every layer, and an integer
setting cannot exceed a user ceiling from any layer. Each result names the layer
that supplied it. `authoring_settings` uses it for the catalogue file name and
preview limit. Settings are not policy and do not affect revisions.

Parsing configuration files, CLI commands and storing proposals in the ledger
remain with the CLI and storage consumers (08.x, 09.x).
