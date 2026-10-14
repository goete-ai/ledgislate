# Candidates and execution input domains

## Identity and context

A candidate contains a kind, stable identity, captured content inventory, inventory
completeness, materialization profile and relevant action context. An ordinary
Git commit candidate identifies the effective staged tree and expected parents;
a working-tree execution observation identifies what the runner actually saw.
These are different subjects even with the same HEAD. Git's commit invocation
supports content selection beyond the ordinary index; the adapter must capture
the effective invocation rather than assume one selection mode [S-GIT-COMMIT].

Keep source-content identity separate from action context. A source-only gate may
remain applicable when commit metadata changes; a message/parent/integration gate
must include those fields. A declared-input fingerprint excludes unrelated parts
of the whole candidate, while the result still retains the original complete
candidate reference for provenance.

## Inventory entries

Capture relative path, type, relevant mode and content/symlink/gitlink identity.
Record additions and absences in population comparison. File names preserve exact
bytes with explicit non-UTF8 transport where required. A missing object or failed
enumeration is unknown, not an empty tree. Hash algorithm tags avoid hard-coded
SHA-1 assumptions. Ignore mtime as a semantic equality proof.

For working-tree candidates, the input contract declares tracked/untracked/ignored
coverage and external named inputs. A commit tree does not include arbitrary
untracked fixtures merely because tests can read them. LFS payloads, submodules,
filters and generated artifacts must be materialized and verified or explicitly
unavailable. The adapter must not fetch missing data or run project filters/hooks
silently during inspection.

## Consistency levels

**Immutable source/materialization:** run in a private tree built from captured
objects under a recorded materialization profile. The materialized-byte manifest
must agree with the declared inputs. This protects source identity, not every
external service, nondeterministic tool or malicious process.

**Cooperative workspace observation:** inspect before/after manifests and detect
observed drift. A process can change a file and restore it between observations;
before/after equality is not proof of a continuous immutable snapshot. Label this
assurance level explicitly, and refuse gates that demand stronger source binding.

**Imported report:** preserve the report's original claimed candidate, epoch,
environment and run identity. Unknown provenance remains unknown. Attachment time
cannot replace execution identity.

## Refresh and comparison bases

A qualification selects successive immutable candidates. Each gate result compares
against its own captured baseline. Unit may retain a result from C1 while
integration has a newer result from C3. Comparing only C3 to C4 would lose unit's
true dependency history. Use captured input projections and semantic contract
identity rather than a heuristic accumulated path list.

A live check reports both stored current candidate and observed current inputs.
Without explicit refresh, it may report drift/nonready without publishing a new
candidate. Preparation must capture/verify the exact effective candidate itself.
An obsolete generated LEDGER.md cannot be consumed as authorization.

## Merge and generic subjects

A branch-level subject identifies a source tip. An integration candidate also
identifies destination tip, merge base(s), strategy/options and proposed result.
Source-level evidence may be reused for unchanged projections but cannot replace
integration-result tests. Conflict resolution creates new input content.
Fast-forward and squash outcomes require separate action descriptors
[S-GIT-MERGE].

The generic file-set/artifact adapter captures immutable manifests and expected
external result identity. The core ledger does not assume every action yields a
new Git object. A new candidate adapter must implement inventory completeness,
input identity and result verification contracts, with explicit capability errors.

Task 03.01 implements the [candidate values and adapter contract](candidate-adapters.md)
and task 03.03 implements [staged commit capture](staged-capture.md). Task 03.04
implements [workspace and file-set capture](workspace-capture.md); task 03.05
implements [raw materialization](materialization.md), and task 03.06
implements [candidate refresh within a case](cases.md#candidate-refresh). Task
03.07 implements [branch, integration and artifact candidates](integration-candidates.md).

See [Git integration](git-integration.md), [execution](execution.md),
[invalidation](invalidation.md) and [sources](sources.md).

## Effective Git commit invocation (12.01)

The [invocation adapter](commit-invocations.md) captures supported native staged,
all, path-only, only and include selection, including explicit alternate indexes.
It records exact argv and effective tree/parent context. Durable capture retains
new worktree blobs in the shared object store and verifies them on materialization;
source deletion cannot silently replace qualified inputs with live contents.
The legacy staged adapter remains the default unless invocation arguments are
explicitly supplied. Unsupported selection is refused, never approximated.
