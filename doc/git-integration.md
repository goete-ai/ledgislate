# Git integration contracts

This document describes integration contracts, including future members.
Task 12.01 implements [effective commit invocation capture](commit-invocations.md)
through explicit CLI arguments and the shared publication boundary. Task 12.02
adds the [wrapped commit](commit-wrapper.md): one real `git commit` per request,
prepared, observed and finalized through the action operations with no lock held
around Git. Task 12.03 verifies produced trees, parents and, where a gate binds
`message`, the final message after the commit exists
([actions](actions.md#produced-trees-parents-and-final-metadata-1203)).
Task 12.04 adds first (empty parent vector), detached and amended commits.
An amend binds HEAD's parents and the replaced commit, and exposes a verified
old/new mapping for the later rewrite subsystem. Author/signature
qualification and cross-object reuse (15.03) are not implied. Task 12.05
audits reset, drift and competing-commit races with real process barriers. It
publishes the capability matrix and coverage statement in `commit-modes`; see
[races and coverage](commit-wrapper.md#races-and-coverage-1205). Git behavior summaries are grounded
in the official references listed in [sources](sources.md); capability support must
still be tested against the actual executable used by each release.

## Discovery and read discipline

Use Git path-resolution interfaces to discover repository/common/worktree/index
state. Linked worktrees share some repository data and have worktree-specific data;
`.git` need not be a directory [S-GIT-WORKTREE]. Task 03.02 implements
[discovery and local identities](repositories.md). Keep local repository/worktree
identities separate from paths, remote URLs and branch labels. Do not use Git
notes, hidden refs or evidence commits as ledger storage.

Parse complete machine inventories with NUL-safe paths and full object identities.
Git raw diff provides machine fields and `-z` path termination; rename detection
is configurable [S-GIT-DIFF]. For correctness, compare exact inventories and treat
renames as deletion plus addition. Avoid textconv/external diff, replacement-object
ambiguity, implicit fetching and commands that silently mutate source/index during
inspection. Preserve actual filename bytes and object-format identity.

## Commit modes

Git normally commits indexed content, but `--all`, `--only`, `--include` and path
arguments alter content selection [S-GIT-COMMIT]. Implement and test the effective
candidate for each claimed mode. Reject unsupported invocations before execution
where possible; do not silently reinterpret them as ordinary staged commits.

The adapter binds expected parents, effective tree, selected input-sensitive gates
and relevant final metadata. An early pre-commit observation is not the final
commit message. A hook changing the candidate after qualification invalidates the
binding. Post-action verification checks the actual object and records mismatch
as observed-unqualified rather than manufacturing a matching qualification.

Amend preserves original receipts and adds rewrite lineage. Content-only gates may
remain applicable after message-only amendment, but message/action-sensitive gates
must be reevaluated. Unborn and detached commits have explicit parent/ref context.

## Merge modes

Task 13.01 implements branch and destination-bound integration cases with
label-independent identity and explicit source-evidence links
([details](integration-candidates.md#branch-and-integration-cases-1301)).
Task 13.03 adds the [wrapped merge](merge-wrapper.md): one action from merge
start through `--no-commit` or conflict handoff, resolution capture and
requalification to the verified merge commit.

Capture source, destination, merge base(s), strategy/options and proposed result.
A conflict has no complete final result until resolution is captured. An integration
case is distinct from source-branch qualification. Test result materialization in a
private location rather than altering the agent checkout simply to inspect it.

Fast-forward advances a ref to an existing commit; squash prepares content without
creating a merge commit itself [S-GIT-MERGE]. Model these separately. `--no-commit`
creates an intermediate handoff, not successful finalization. A conflict-resolved
later commit must match its resumed merge action; an unrelated later commit cannot
consume that preparation.

## Hook integration and races

Optional hooks forward action IDs and effective index context to shared services.
Use the explicit [hook matrix](hooks.md), preserve existing hooks and avoid invoking
Git or waiting on arbitrary code under ledger locks. Wrapper and hook observations
are idempotent. Uninstrumented paths and bypasses remain outside the cooperative
coverage claim.

Reverify exact result descriptors at finalization. Local action/reset ordering may
be unprovable after a crash; neither commit timestamps nor newest HEAD suffice.
Record actual Git success separately from ledger qualification. Refuse stale
consumption, do not automatically amend/revert/reset, and do not repeat Git during
ledger reconciliation.

## Required capability matrix

Track actual support for ordinary/partial staged commits, supported content-selection
flags, alternate indexes, message-sensitive checks, amend, unborn/detached HEAD,
merge result construction, conflicts, ff, squash, no-op merges, relevant hook phases,
SHA-256 object format, sparse indexes/worktrees, submodules/LFS/filters and missing
objects. Some complex modes may initially refuse; full release may claim only
those with their required implemented verification. Unsupported complex inputs
must never be approximated into a pass.

See [candidates](candidates.md), [actions](actions.md), [hooks](hooks.md) and
[lineage](lineage.md).
