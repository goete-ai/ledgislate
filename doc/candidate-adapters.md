# Candidate values and the adapter contract

Task 03.01 defines what a captured candidate is and the versioned contract a
trusted adapter implements. No adapter is shipped by this task; Git and file-set
capture follow in 03.02–03.07.

## Candidate values

`domain.candidates.CapturedCandidate` has a candidate ID, one kind
(`git.commit`, `git.workspace`, `git.branch`, `git.integration`, `fileset`,
`artifact`), an `Inventory`, capture `Provenance`, action context facts and a
materialization profile. The kind is part of the value and is never converted.

An `InventoryEntry` records exact relative path bytes (not necessarily UTF-8),
a type (`file`, `symlink`, `gitlink`, or `absent` for a named path that does not
exist), a six-digit mode and an algorithm-tagged identity such as `sha1:…` or
`sha256:…`. An `Inventory` is sorted by path bytes, rejects duplicate and nested
paths, and carries a mandatory marker: `complete` with no unknown inputs, or
incomplete with at least one stated reason. The marker is part of
`content_id`, so an empty complete inventory and a failed enumeration differ.
`Provenance` names the adapter, its version, the consistency level
(`immutable`, `observation`, `imported`) and capture facts.

`admitted()` yields the `Candidate` the shared evaluator uses; an incomplete
inventory makes results `unknown` rather than current.

## Adapter contract, version 1

`ports.candidates.CandidateAdapter` declares plain attributes `contract`,
`name`, `version`, `kinds` and `capabilities`, and up to four methods:
`capture`, `enumerate_inputs`, `describe_action` and `verify_result`.

`services.adapters.AdapterRegistry` holds adapter objects the caller supplies.
It does not locate, import or load anything: names, paths and classes are
rejected. Registration reads declarations without calling adapter methods and
refuses declarations implemented as properties, unknown kinds or capabilities,
an unsupported contract version, a declared capability with no method, and two
adapters claiming one kind. A kind with no adapter, or a capability the adapter
did not declare, raises `UnsupportedCapability`; no other adapter is tried.

Calls go through checked functions. `capture_candidate` requires the returned
candidate to have the requested ID and kind and the adapter's own name and
version as provenance. `enumerate_inputs` may only return entries that were
captured and cannot report completeness the capture lacked. `describe_action`
must describe the requested action for that candidate. `verify_result` must
verify the prepared action and claimed outcome it was given. Typed adapter
refusals pass through; any other adapter exception is an integrity failure,
never a successful capture.

Adapters are trusted native code and are not sandboxed. This contract bounds
what the ledger accepts from them; it does not constrain what they do.
