# Task catalogue

This file owns task definitions and completion checkboxes.
Use `queuetie add`, `queuetie edit`, `queuetie remove`, and `queuetie done` to maintain it.

## 00 — Tasks

<a id="todo-00-01"></a>

- [x] **00.01 — Establish the package, supported interfaces and import-safe entry points**

<!-- task: {"requires": [], "after": [], "priority": 10, "unit": null} -->

**Implementation scope:** Create src/ledgislate with a Python 3.11+ standard-library runtime, package metadata, module/console entry points and typed error foundation. Separate domain, services, filesystem/Git adapters, public API and CLI packages. Keep development Queuetie independent of runtime dependencies.

**Acceptance criteria:** Source and isolated installed entry points report the same version and capabilities. Import, help and version perform no workspace discovery, writes, code loading or network access. Unsupported commands do not masquerade as implemented features.

**Verification and completion evidence:** Build a wheel from an sdist, import outside the checkout, exercise missing-workspace help/version and guard filesystem/network access. Record the actual interpreter and package inputs.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [architecture](doc/architecture.md); [implementation-strategy](doc/implementation-strategy.md); [testing](doc/testing.md); [decisions](doc/decisions.md).

<a id="todo-00-02"></a>

- [x] **00.02 — Turn the design invariants into executable domain contracts**

<!-- task: {"requires": ["00.01"], "after": [], "priority": 10, "unit": null} -->

**Implementation scope:** Adopt the delivered fixture vocabulary and reference model as specification inputs, then add production-facing tests for candidate identity, result applicability, manual reset epochs, unknown inputs and action finalization. Keep independently authored expected outputs separate from production algorithms.

**Acceptance criteria:** Tests distinguish recorded success from current clearance and historical action qualification. At least one negative control intentionally breaks each foundational invariant and is detected. No reference-model result is advertised as a Git integration test.

**Verification and completion evidence:** Execute deterministic table tests, randomized replay with retained seeds and explicit failing negative controls. Verify fixture IDs remain stable.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [architecture](doc/architecture.md); [implementation-strategy](doc/implementation-strategy.md); [testing](doc/testing.md); [decisions](doc/decisions.md).

<a id="todo-00-03"></a>

- [x] **00.03 — Create test isolation, process barriers and exact-input reporting**

<!-- task: {"requires": ["00.02"], "after": [], "priority": 10, "unit": null} -->

**Implementation scope:** Implement reusable temporary repositories/workspaces, injected clocks, fault checkpoints, process barriers and structured test-outcome recording. Capture discovery IDs, executed IDs, outcome classes and source/test manifests without requiring the ledger being tested to certify itself.

**Acceptance criteria:** Zero-test, missing-case, source-drift, interrupted and unavailable-environment rows cannot pass. Tests do not modify the source-root Queuetie files or use arbitrary sleeps to prove concurrency.

**Verification and completion evidence:** Exercise reporter self-tests and real subprocess failures, kill paths and a missing prerequisite. Confirm test isolation with before/after source hashes.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [architecture](doc/architecture.md); [implementation-strategy](doc/implementation-strategy.md); [testing](doc/testing.md); [decisions](doc/decisions.md).

<a id="todo-00-04"></a>

- [x] **00.04 — Enforce architecture boundaries and maintain the requirement crosswalk**

<!-- task: {"requires": ["00.03"], "after": [], "priority": 10, "unit": null} -->

**Implementation scope:** Add import-boundary checks, document/example link checks and stable requirement-to-task/test ownership. Make reset, selective invalidation, bulk scripting and evidence lifecycle first-class required capabilities, not optional follow-ups.

**Acceptance criteria:** Every required capability has an implementation owner and verification obligation. Domain code imports neither CLI nor filesystem/Git adapters; API reports cannot expose mutable engine state. The product has no compulsory daemon or database.

**Verification and completion evidence:** Run import graph checks and deliberately introduce a forbidden edge, broken local link and missing requirement owner to verify failures.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [architecture](doc/architecture.md); [implementation-strategy](doc/implementation-strategy.md); [testing](doc/testing.md); [decisions](doc/decisions.md).

<a id="todo-g00-1"></a>

- [x] **G00.1 — Accept executable implementation foundations**

<!-- task: {"requires": [], "after": [], "priority": 19, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Package entry points, isolated harness, typed failures and architecture checks run against real source and an installed build. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run source/installed bootstrap scenarios and all foundational contract tests. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [architecture](doc/architecture.md); [implementation-strategy](doc/implementation-strategy.md); [testing](doc/testing.md); [decisions](doc/decisions.md).

## 01 — Tasks

<a id="todo-01-01"></a>

- [x] **01.01 — Parse lossless gate and profile Markdown with strict metadata**

<!-- task: {"requires": ["00.02"], "after": [], "priority": 20, "unit": null} -->

**Implementation scope:** Implement fence-aware parsing of gate/profile HTML-comment JSON, source spans, stable IDs and descriptions. Validate duplicate keys, unknown fields, Unicode and comment delimiters; preserve unrelated bytes, modes and line endings on localized edits.

**Acceptance criteria:** Examples inside fences cannot become definitions. Invalid metadata cannot be defaulted into a permissive gate. Template checkboxes are not authoritative runtime completion.

**Verification and completion evidence:** Test CRLF, Unicode, delimiter-like content, duplicate identities, malformed JSON and fenced fake headings. Assert write-nothing rejection and unrelated byte preservation.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [format](doc/format.md); [domain-model](doc/domain-model.md); [configuration](doc/configuration.md); [requirements](doc/requirements.md).

<a id="todo-01-02"></a>

- [x] **01.02 — Resolve action profiles and explicit gate instance populations**

<!-- task: {"requires": ["01.01"], "after": [], "priority": 20, "unit": null} -->

**Implementation scope:** Resolve named profiles to exact gate IDs, requirement dispositions and optional environment-matrix instances. Freeze profile membership and distinguish disabled optional gates from missing required gates.

**Acceptance criteria:** A profile cannot silently become ready by dropping required instances. Missing runtime rows remain obligations; no-instance profiles require explicit empty-profile policy and visible reporting.

**Verification and completion evidence:** Test independent profiles, shared definitions, matrix expansion, empty and missing members, stable instance IDs and deterministic ordering.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [format](doc/format.md); [domain-model](doc/domain-model.md); [configuration](doc/configuration.md); [requirements](doc/requirements.md).

<a id="todo-01-03"></a>

- [x] **01.03 — Validate dependency and certification relationships independently**

<!-- task: {"requires": ["01.02"], "after": [], "priority": 20, "unit": null} -->

**Implementation scope:** Represent requires as readiness prerequisites, after as execution order, and consumes as result/artifact validity dependencies. Build iterative cycle-safe graph analysis with typed explanatory edges; reject ambiguous dependencies and readiness cycles.

**Acceptance criteria:** Independent unit and integration checks have no inferred dependency from names or order. Only declared result-sensitive relations invalidate downstream evidence; unmet readiness remains visible separately.

**Verification and completion evidence:** Test diamonds, mixed edges, deep finite chains, cycles, independent gates and prerequisite replacement.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [format](doc/format.md); [domain-model](doc/domain-model.md); [configuration](doc/configuration.md); [requirements](doc/requirements.md).

<a id="todo-01-04"></a>

- [x] **01.04 — Freeze policy revisions and reconcile catalogue changes explicitly**

<!-- task: {"requires": ["01.03"], "after": [], "priority": 20, "unit": null} -->

**Implementation scope:** Capture effective profile/gate/input-rule revisions at qualification creation. Add explicit policy refresh with exact old/new obligations, retained unaffected results and changed gate requirements. Store original action policy snapshots permanently with receipts.

**Acceptance criteria:** Changed acceptance text, runner definitions or input rules cannot retroactively bless old reports. Removing a required gate needs an auditable scope decision; policy refresh never edits historical action meaning.

**Verification and completion evidence:** Test prose-only display edits versus normative descriptions, added/removed gates, scope narrowing, concurrent edits and completed qualifications.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [format](doc/format.md); [domain-model](doc/domain-model.md); [configuration](doc/configuration.md); [requirements](doc/requirements.md).

<a id="todo-01-05"></a>

- [x] **01.05 — Expose authored catalogue changes through validated proposals**

<!-- task: {"requires": ["01.04", "02.04"], "after": [], "priority": 20, "unit": null} -->

**Implementation scope:** Implement add/edit/retire/profile authoring services, preview and consistent config precedence. Preserve stable identity and keep retired definitions inspectable through captured policy revisions; import catalogue files only on explicit request.

**Acceptance criteria:** Whole proposals validate before publication; references cannot dangle. Reading a repository-provided file cannot automatically execute runners or activate new policy.

**Verification and completion evidence:** Test batch graph changes, unknown IDs, stale revision and imported definitions with executable-looking descriptions.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [format](doc/format.md); [domain-model](doc/domain-model.md); [configuration](doc/configuration.md); [requirements](doc/requirements.md).

<a id="todo-01-06"></a>

- [ ] **01.06 — Create runtime state for gates added by policy refresh**

<!-- task: {"requires": ["01.04"], "after": [], "priority": 25, "unit": null, "disposition": "unplanned", "labels": ["bug", "qualification"]} -->

Reproduction during queuetie-tui G07.1 on 2026-10-29: begin a file-set case with two candidate-input gates, then add two required gates to its profile/catalogue. Native policy refresh preview and apply succeed (no narrowings), but status lists both added gates with runtime_present=false and epoch/revision=null; record rejects either with "unknown gate in this case". An explicit file-set refresh with all original includes and identical content also leaves the added gates unavailable. Existing gate results remain recordable. Full public command/response receipts are retained under /tmp/queuetie-tui/verification/G07.1-ssh-current-yyd2zjbl/ (policy-preview, policy-applied, status-after-policy, candidate-refreshed, recovery-record, recovery-record-after-refresh); original case qual_c83fd9599b2920e8f5ecc55f6dd299ba. A new case opened with all four gates from the outset records correctly: qual_aff52c39b3fce6f08ff229191fb32ff9, same candidate content sha256:87cb61fe2543465fbf5bd29809991ec18d179f0e705284a7a7c002f36f5dc10d. Neither case nor old results were removed or edited directly.

Investigate policy refresh reconciliation of added gate runtime/projections for explicit file-set cases. Acceptance: newly added required gates can receive real results through record/attempt without reopening the case or altering source bytes; status/check agree with runtime availability. Preserve existing result applicability where its inputs/contract are unchanged, exact policy/revision preconditions, no implicit acceptance or weakening, and historical receipts. Include an end-to-end CLI reproduction with an added required gate, both immediate record and same-content refresh, plus concurrent/retry behavior. Priority 25. This is a software defect; it is not an external blocker for TUI verification because opening a complete-profile case retains the actual results through supported operations.

<a id="todo-g01-1"></a>

- [x] **G01.1 — Accept readable catalogue and frozen policy semantics**

<!-- task: {"requires": ["02.05"], "after": [], "priority": 29, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Authored definitions, profile instances, distinct dependency kinds and explicit revision refresh agree through the public service boundary. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run one multi-profile lifecycle and a changed-policy refusal scenario. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [format](doc/format.md); [domain-model](doc/domain-model.md); [configuration](doc/configuration.md); [requirements](doc/requirements.md).

## 02 — Tasks

<a id="todo-02-01"></a>

- [x] **02.01 — Implement typed identities, canonical digests and record envelopes**

<!-- task: {"requires": ["00.02"], "after": [], "priority": 30, "unit": null} -->

**Implementation scope:** Separate random operation/result/candidate IDs from content digests. Define algorithm-tagged object IDs, canonical serialization and versioned transaction envelopes with previous-generation binding and typed record references.

**Acceptance criteria:** Identical result messages after different reset cycles have distinct identities. Same-operation retry does not create another event. Unknown algorithms/schema versions fail explicitly.

**Verification and completion evidence:** Test canonicalization, Unicode, prohibited non-finite values, identity collisions, hash mismatch and deterministic fixtures.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [storage-and-recovery](doc/storage-and-recovery.md); [architecture](doc/architecture.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-02-02"></a>

- [x] **02.02 — Admit state paths and implement filesystem durability primitives**

<!-- task: {"requires": ["02.01"], "after": [], "priority": 30, "unit": null} -->

**Implementation scope:** Create user-owned local workspace roots, safe regular-file reads, durable temporary writes, replacement and directory sync abstractions. Keep stable lock identities, reject FIFO/device/symlink substitutions and distinguish supported filesystem guarantees.

**Acceptance criteria:** Read-only inspection creates no lock or cache file. Source-tree state roots are refused by default; explicit overrides require exclusion from candidates and a visible warning. Disk/permission failures cannot report success.

**Verification and completion evidence:** Use real permission-denial probes, special files, exchanged descriptors, absent locks and low-space/failure injection. Verify descriptor cleanup.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [storage-and-recovery](doc/storage-and-recovery.md); [architecture](doc/architecture.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-02-03"></a>

- [x] **02.03 — Publish complete logical batches at one generation boundary**

<!-- task: {"requires": ["02.02"], "after": [], "priority": 30, "unit": null} -->

**Implementation scope:** Stage immutable evidence objects and transaction records, then atomically advance a root generation pointer under the local writer lock. Maintain only current per-qualification projections in copy-on-write generations; avoid copying historical evidence into state.

**Acceptance criteria:** Readers see an old or new coherent generation, never half a batch. Pending intent names exact before/after roots, policy and staged references. External commands are outside this guarantee.

**Verification and completion evidence:** Inject failure before/after each file sync, object publication, transaction placement, root replacement and cleanup. Compare full visible states.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [storage-and-recovery](doc/storage-and-recovery.md); [architecture](doc/architecture.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-02-04"></a>

- [x] **02.04 — Recover pending publications and make exact requests idempotent**

<!-- task: {"requires": ["02.03"], "after": [], "priority": 30, "unit": null} -->

**Implementation scope:** Implement durable request IDs and request-body bindings with explicit recovery/diagnosis. Roll forward only recognized generations; reject mismatched retries, ambiguous intent, edited policy and conflicting noncooperating changes.

**Acceptance criteria:** Crash after success before output returns the original receipt on retry. A different body with the same request ID cannot publish. Unrelated writes do not implicitly recover another action.

**Verification and completion evidence:** Use abrupt process termination, competing recovery workers, altered intents and duplicate submissions at every publication boundary.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [storage-and-recovery](doc/storage-and-recovery.md); [architecture](doc/architecture.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-02-05"></a>

- [x] **02.05 — Provide coherent read-only snapshots and projection verification**

<!-- task: {"requires": ["02.04"], "after": [], "priority": 30, "unit": null} -->

**Implementation scope:** Capture root generation, referenced per-qualification state, policy and structural receipts consistently. Validate projection bindings and return detached reports. Missing/corrupt derived indexes are diagnosed; explicit rebuild uses the same publisher.

**Acceptance criteria:** An inspection reads one logical generation and does not repair it. A stale rendered LEDGER.md is not authoritative. Permissions permitting reads but not writes still support ordinary inspection.

**Verification and completion evidence:** Pause writers with barriers and run readers before/after root publication. Test missing/corrupted projections, unreadable payloads and immutable returned data.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [storage-and-recovery](doc/storage-and-recovery.md); [architecture](doc/architecture.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-02-06"></a>

- [x] **02.06 — Define version admission, upgrades and backup-compatible generations**

<!-- task: {"requires": ["02.05"], "after": [], "priority": 30, "unit": null} -->

**Implementation scope:** Version storage separately from API and policy schemas. Provide explicit upgrade previews and durable migrations with retained rollback source; never auto-upgrade during reads. Make backup/export capture a complete reachable generation.

**Acceptance criteria:** New unsupported versions refuse safely. Migration cannot invent execution provenance, reset epochs or completion claims. Recovery recognizes the exact original and migrated states.

**Verification and completion evidence:** Use oldest supported fixtures, mid-migration kills, repeated requests and backups with missing reachable objects.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [storage-and-recovery](doc/storage-and-recovery.md); [architecture](doc/architecture.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-g02-1"></a>

- [x] **G02.1 — Accept local publication, retry and coherent-read guarantees**

<!-- task: {"requires": [], "after": [], "priority": 39, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** All logical writes are generation-bound, exact retries converge, and corruption or partial publication cannot produce a successful qualification. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run multi-process crash/recovery and read-only inspection against actual filesystem operations. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [storage-and-recovery](doc/storage-and-recovery.md); [architecture](doc/architecture.md); [security](doc/security.md); [format](doc/format.md).

## 03 — Tasks

<a id="todo-03-01"></a>

- [x] **03.01 — Define versioned candidate and action adapter contracts**

<!-- task: {"requires": ["00.04", "02.01"], "after": [], "priority": 40, "unit": null} -->

**Implementation scope:** Add typed candidate kinds and adapter methods for capture, input enumeration, proposed-action description and result verification. Keep generic ledger logic independent of Git and allow explicitly supplied trusted adapters without discovery-time execution.

**Acceptance criteria:** Every candidate carries a complete/unknown input inventory marker and capture provenance. An unsupported kind is not coerced into a commit candidate.

**Verification and completion evidence:** Test a fake adapter, malformed inventories, unsupported capabilities and explicit loading boundaries.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [candidates](doc/candidates.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

<a id="todo-03-02"></a>

- [x] **03.02 — Discover repositories and worktrees with explicit local identity**

<!-- task: {"requires": ["03.01"], "after": [], "priority": 40, "unit": null} -->

**Implementation scope:** Resolve Git paths via Git interfaces, preserving common-repository versus worktree identity, alternate indexes, detached and unborn HEADs, object formats and branch labels. Register local repository/worktree IDs without writing evidence into Git.

**Acceptance criteria:** Worktrees share repository identity but cannot accidentally share current qualification or index context. Path relocation, copied directories and identical remote URLs do not silently merge ledger identities.

**Verification and completion evidence:** Create real linked worktrees, detached/unborn repositories, paths with spaces, alternate indexes and SHA-256 repositories when supported; label unsupported test rows.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [candidates](doc/candidates.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

<a id="todo-03-03"></a>

- [x] **03.03 — Capture complete staged commit candidates without modifying the real index**

<!-- task: {"requires": ["03.02", "02.05"], "after": [], "priority": 40, "unit": null} -->

**Implementation scope:** Capture the effective index tree, parent expectations and full path/type/mode/object inventory. Respect alternate-index context. Reject unmerged entries and unsupported index modes or capture them by a verified explicit path.

**Acceptance criteria:** Partial staging remains exact. Capture never stages files, repairs conflicts or fetches missing objects implicitly. Original index bytes and source paths remain unchanged.

**Verification and completion evidence:** Use staged-versus-unstaged divergence, deletions, mode/type changes, intent-to-add, sparse/skip-worktree cases and unavailable objects.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [candidates](doc/candidates.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

<a id="todo-03-04"></a>

- [x] **03.04 — Capture workspace and non-Git file-set candidates with honest consistency**

<!-- task: {"requires": ["03.03"], "after": [], "priority": 40, "unit": null} -->

**Implementation scope:** Inventory declared tracked/untracked inputs, metadata, symlinks and external named inputs. Detect observed drift and distinguish cooperative snapshot capture from before/after workspace observation. Do not claim an atomic filesystem snapshot without one.

**Acceptance criteria:** Excluded untracked or ignored inputs cannot be silently treated as tested candidate content. Unknown or unstable inventory marks affected checks unknown, not unchanged.

**Verification and completion evidence:** Test changing directories/files, untracked additions, ignored fixtures, symlinks, invalid filename encodings and ABA changes; document undetectable transient changes.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [candidates](doc/candidates.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

<a id="todo-03-05"></a>

- [x] **03.05 — Materialize captured candidates in isolated execution directories**

<!-- task: {"requires": ["03.04", "04.03"], "after": [], "priority": 40, "unit": null} -->

**Implementation scope:** Create private execution trees from captured candidate content without modifying the agent checkout. Specify materialization profile, attributes/filters, executable modes, symlinks, submodules and LFS content availability; no automatic downloads or project hook execution.

**Acceptance criteria:** The materialization receipt identifies effective bytes used by checks. Unsupported filters, unavailable submodule/LFS content or path collisions produce explicit inability to qualify, not approximate execution.

**Verification and completion evidence:** Compare manifests of materialized versus captured inputs; run real mode/symlink/filter and missing-dependency cases.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [candidates](doc/candidates.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

<a id="todo-03-06"></a>

- [x] **03.06 — Publish candidate refresh with immutable history and exact comparison bases**

<!-- task: {"requires": ["03.04", "05.01"], "after": [], "priority": 40, "unit": null} -->

**Implementation scope:** Advance a qualification to a new candidate while retaining old candidates and result origins. Compare each retained result to its actual input baseline, not always HEAD or merely the preceding candidate. Revalidate publication against captured index/worktree context.

**Acceptance criteria:** Refresh never rewrites an old result candidate ID. Stale observations cannot qualify newly edited sources. Independent concurrent worktree contexts remain isolated.

**Verification and completion evidence:** Test multiple refreshes, different gate baselines, unchanged candidate no-ops, ref movement and concurrent capture/publication.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [candidates](doc/candidates.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

<a id="todo-03-07"></a>

- [x] **03.07 — Represent branch, integration and artifact candidates explicitly**

<!-- task: {"requires": ["03.06"], "after": [], "priority": 40, "unit": null} -->

**Implementation scope:** Capture source tip, destination tip, merge base, operation mode and proposed result for integrations; represent branch-level checks separately. Add generic immutable artifact manifest candidates for non-Git actions.

**Acceptance criteria:** Source-only branch evidence cannot silently qualify a changed target integration. Artifact and Git source identities remain related only through explicit receipts.

**Verification and completion evidence:** Test target advancement, source movement, multiple merge bases/unknown resolution, file artifacts and missing descriptors.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [candidates](doc/candidates.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

<a id="todo-g03-1"></a>

- [x] **G03.1 — Accept immutable candidate and input-domain capture**

<!-- task: {"requires": [], "after": [], "priority": 49, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Staged, workspace, integration and artifact identities are distinct and retained; isolation guarantees and unsupported cases are visible. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run capture/materialization scenarios in real repositories and ordinary directories. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [candidates](doc/candidates.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

## 04 — Tasks

<a id="todo-04-01"></a>

- [x] **04.01 — Stream message and regular-file evidence into owned objects**

<!-- task: {"requires": ["02.03"], "after": [], "priority": 50, "unit": null} -->

**Implementation scope:** Ingest message text, stdin and files into private staging with streaming digests, size accounting and content-addressed identity. Read each input once and avoid long writer locks. Store sensitive message bodies as deletable payloads rather than permanent event copies.

**Acceptance criteria:** An attachment refers to captured bytes rather than a mutable pathname. Empty/binary/Unicode behavior is explicit. Resource limits reject incomplete ingestion instead of silently truncating successful evidence.

**Verification and completion evidence:** Test overwritten sources, interrupted stdin, large files, identical bytes, empty input policies and staging cleanup.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [evidence](doc/evidence.md); [retention](doc/retention.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-04-02"></a>

- [x] **04.02 — Capture directories with complete manifests and safe entry semantics**

<!-- task: {"requires": ["04.01"], "after": [], "priority": 50, "unit": null} -->

**Implementation scope:** Recursively capture every admitted relative path, type, relevant mode and digest. Treat symlinks explicitly without following outside the root; reject special files, path traversal, duplicate/colliding entries and unstable directory populations.

**Acceptance criteria:** Directory evidence has a full manifest including empty directories where declared relevant. Deleted/changed files during ingestion cannot become a purported complete report set.

**Verification and completion evidence:** Test deep trees, zero-byte files, empty directories, invalid names, symlink escapes, hard links, case collisions and real concurrent changes.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [evidence](doc/evidence.md); [retention](doc/retention.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-04-03"></a>

- [x] **04.03 — Bind capture handles, manifests and staged-object lifetimes**

<!-- task: {"requires": ["04.02"], "after": [], "priority": 50, "unit": null} -->

**Implementation scope:** Return immutable captured handles with integrity and provenance metadata. Pin staged content for validated requests, publish only referenced content and define abandoned staging reclamation. Separate attachment identity from deduplicated blob identity.

**Acceptance criteria:** Preview/application checks can bind exact content without reserving completion. Shared content survives until every live reference and staging hold permits reclamation.

**Verification and completion evidence:** Test concurrent captures, deduplication, expired staging tokens, changed sources after preview and missing staged objects.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [evidence](doc/evidence.md); [retention](doc/retention.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-04-04"></a>

- [x] **04.04 — Support external references without pretending to own their bytes**

<!-- task: {"requires": ["04.03"], "after": [], "priority": 50, "unit": null} -->

**Implementation scope:** Provide explicit reference-only evidence with origin locator, captured digest when available and current availability. Reject unmet gate retention/integrity requirements rather than treating a missing external file as an owned report.

**Acceptance criteria:** Owned and external evidence are distinguishable in human/API results. Reference resolution never fetches network content implicitly or executes attachments.

**Verification and completion evidence:** Test moved/deleted/exchanged files, permission loss, absent digests and gates requiring retained evidence.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [evidence](doc/evidence.md); [retention](doc/retention.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-04-05"></a>

- [x] **04.05 — Record assertion, import and execution provenance independently**

<!-- task: {"requires": ["04.03"], "after": [], "priority": 50, "unit": null} -->

**Implementation scope:** Define origin classes, actor assertions, claimed run identity, source candidate and optional trusted receipt verification. Preserve imported report identity; reject caller attempts to label an import as directly observed execution.

**Acceptance criteria:** A hash proves byte identity only. Manual success statements remain allowed where policy permits, but cannot satisfy execution-only gates by choosing a provenance field.

**Verification and completion evidence:** Test forged execution tags, old reports attached today, missing candidate IDs, contradictory manifests and manual-message policies.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [evidence](doc/evidence.md); [retention](doc/retention.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-04-06"></a>

- [x] **04.06 — Expose integrity inspection, withdrawal and derivation relations**

<!-- task: {"requires": ["04.04", "04.05"], "after": [], "priority": 50, "unit": null} -->

**Implementation scope:** Implement evidence lookup, explicit verification, availability status and withdrawal with reasons. Add immutable original-to-derivative relations used later by retention. Withdrawal invalidates current consumers and annotates historical use without rewriting action receipts.

**Acceptance criteria:** Corruption, deletion-by-policy, missing external data and withdrawal are distinct. A summary is never presented as the original evidence.

**Verification and completion evidence:** Test altered blobs/manifests, shared consumers across qualifications, historical action inspection and read-only verification.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [evidence](doc/evidence.md); [retention](doc/retention.md); [security](doc/security.md); [format](doc/format.md).

<a id="todo-g04-1"></a>

- [x] **G04.1 — Accept owned evidence and provenance boundaries**

<!-- task: {"requires": [], "after": [], "priority": 59, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Messages, files, directories and explicit references work with exact identities, safe capture and honest availability/provenance. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Execute real ingestion/inspection and withdrawal scenarios including concurrent and interrupted capture. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [evidence](doc/evidence.md); [retention](doc/retention.md); [security](doc/security.md); [format](doc/format.md).

## 05 — Tasks

<a id="todo-05-01"></a>

- [x] **05.01 — Create, select, close and archive stable qualification cases**

<!-- task: {"requires": ["01.02", "02.05", "03.03"], "after": [], "priority": 60, "unit": null} -->

**Implementation scope:** Instantiate exact gate populations for a profile and candidate, with stable local case IDs and worktree-scoped current selection. Distinguish open, closed-finalized, abandoned and unresolved cases. Archive is not evidence deletion.

**Acceptance criteria:** A new candidate does not create a new case automatically. Closing without an action records abandonment, not successful qualification consumption. Closed historical cases cannot be reset in place.

**Verification and completion evidence:** Test multiple cases/worktrees, repeated creation, explicit no-Git cases, empty profile policy and historical lookup.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [domain-model](doc/domain-model.md); [lifecycle](doc/lifecycle.md); [evidence](doc/evidence.md); [reset](doc/reset.md).

<a id="todo-05-02"></a>

- [x] **05.02 — Issue run tickets bound to gate epochs and exact inputs**

<!-- task: {"requires": ["05.01", "04.05"], "after": [], "priority": 60, "unit": null} -->

**Implementation scope:** Create attempt IDs and tickets capturing qualification, candidate, gate/instance ID, gate epoch, policy/input-contract revision, environment and consumed prerequisite receipts. Record start/interruption information independently of result completion.

**Acceptance criteria:** A ticket does not clear a gate. Late results from a previous manual-reset epoch cannot clear the current gate even when all source bytes match.

**Verification and completion evidence:** Test multiple concurrent attempts, reset between start/finish, result arrival order, reused request IDs and unknown epoch.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [domain-model](doc/domain-model.md); [lifecycle](doc/lifecycle.md); [evidence](doc/evidence.md); [reset](doc/reset.md).

<a id="todo-05-03"></a>

- [x] **05.03 — Record immutable results and explicit qualifying selections**

<!-- task: {"requires": ["05.02"], "after": [], "priority": 60, "unit": null} -->

**Implementation scope:** Accept passed/failed/interrupted/not-run outcomes with captured evidence. Select admissible results under an explicit policy; do not treat the latest timestamp or any historical pass as authoritative. Preserve failed attempts and resolve supersession deliberately.

**Acceptance criteria:** A newer relevant failure prevents silent fallback to an older pass. A result for another candidate can be retained historically and reused only through verified applicability, retaining its original identity.

**Verification and completion evidence:** Test retry success, out-of-order completion, old-pass laundering, incompatible evidence, duplicate requests and missing reports.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [domain-model](doc/domain-model.md); [lifecycle](doc/lifecycle.md); [evidence](doc/evidence.md); [reset](doc/reset.md).

<a id="todo-05-04"></a>

- [x] **05.04 — Implement waivers and not-applicable decisions as distinct satisfaction types**

<!-- task: {"requires": ["05.03"], "after": [], "priority": 60, "unit": null} -->

**Implementation scope:** Record explicit scoped waiver/not-applicable decisions with reasons, actor, policy revision, expiry and epoch. Support deterministic applicability predicates as separately evaluated policy facts, not fake test outcomes.

**Acceptance criteria:** Waived and not-applicable do not render as passed. Manual resets clear satisfaction choices by default; a still-false deterministic applicability predicate may report not applicable under a fresh evaluation, not retained old clearance.

**Verification and completion evidence:** Test expiry, revoked waiver, reset, changed predicate input, forbidden waiver policy and all-required profiles.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [domain-model](doc/domain-model.md); [lifecycle](doc/lifecycle.md); [evidence](doc/evidence.md); [reset](doc/reset.md).

<a id="todo-05-05"></a>

- [x] **05.05 — Evaluate readiness, result dependencies and aggregate gates**

<!-- task: {"requires": ["05.04", "01.03"], "after": [], "priority": 60, "unit": null} -->

**Implementation scope:** Compute current satisfaction from selected outcomes, epoch, input compatibility, evidence requirements and consumed-result vectors. Distinguish blocking prerequisites from staleness. Aggregate gates recompute over exact member instances instead of retaining a stale green bit.

**Acceptance criteria:** Reset or replacement of a consumed result invalidates dependent conclusions transitively; unrelated checks retain their own applicability. A missing prerequisite never becomes satisfied by omitting it from output.

**Verification and completion evidence:** Test deep/diamond graphs, changed consumed artifacts, unchanged readiness-only prerequisites, aggregate membership and complete typed reasons.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [domain-model](doc/domain-model.md); [lifecycle](doc/lifecycle.md); [evidence](doc/evidence.md); [reset](doc/reset.md).

<a id="todo-05-06"></a>

- [x] **05.06 — Expose case and result history with immutable action-use links**

<!-- task: {"requires": ["05.05"], "after": [], "priority": 60, "unit": null} -->

**Implementation scope:** Provide ordered event/history queries for candidates, attempts, clearances, resets, waivers, withdrawals and action uses. Keep query pagination independent from correctness computation and preserve recorded-versus-inferred labels.

**Acceptance criteria:** Historical successes remain inspectable after resets and compaction. History does not rewrite missing timestamps or invent an observed run from a supplied message.

**Verification and completion evidence:** Test identical messages across cycles, missing legacy provenance, current/history disagreement detection and detached snapshots.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [domain-model](doc/domain-model.md); [lifecycle](doc/lifecycle.md); [evidence](doc/evidence.md); [reset](doc/reset.md).

<a id="todo-g05-1"></a>

- [x] **G05.1 — Accept qualification lifecycle and honest gate readiness**

<!-- task: {"requires": [], "after": [], "priority": 69, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Open cases, attempts, results and explicit dispositions interact without stale-pass reuse or erased history. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run one complete multi-attempt qualification including failure, waiver, invalid prerequisite and historical inspection. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [domain-model](doc/domain-model.md); [lifecycle](doc/lifecycle.md); [evidence](doc/evidence.md); [reset](doc/reset.md).

## 06 — Tasks

<a id="todo-06-01"></a>

- [x] **06.01 — Implement a deterministic path-selector grammar**

<!-- task: {"requires": ["01.01", "03.03"], "after": [], "priority": 70, "unit": null} -->

**Implementation scope:** Implement repository-relative literal paths, directory prefixes and segment globs with ** matching zero or more segments. Define union/exclusion rules, old/new path treatment and byte-safe filename matching. Do not borrow host glob semantics implicitly.

**Acceptance criteria:** Patterns have stable cross-platform meaning, include dotfiles, and never execute shell expansion. Invalid patterns fail policy validation. Exclusions cannot remove explicitly global inputs.

**Verification and completion evidence:** Run grammar fixtures for root/nested matches, zero-segment **, literal metacharacters, Unicode/non-UTF8 names, directory/file boundaries and rejected syntax.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [invalidation](doc/invalidation.md); [rule-language](doc/rule-language.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-06-02"></a>

- [x] **06.02 — Compute complete typed changes from captured inventories**

<!-- task: {"requires": ["06.01", "03.04"], "after": [], "priority": 70, "unit": null} -->

**Implementation scope:** Compare content, presence, type, mode and symlink target for full input inventories. Represent renames conservatively as deletion plus addition for validity; rename heuristics may only improve explanations. Compare from each result baseline.

**Acceptance criteria:** Added, deleted, renamed, copied and type/mode-only inputs cannot escape invalidation. A partial/unavailable inventory yields unknown rather than an empty diff.

**Verification and completion evidence:** Test byte-equal renames, rename across unit/integration boundaries, new files matching formerly empty globs, deletions, binaries and shallow/missing Git objects.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [invalidation](doc/invalidation.md); [rule-language](doc/rule-language.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-06-03"></a>

- [x] **06.03 — Fingerprint complete gate input projections**

<!-- task: {"requires": ["06.02", "05.02"], "after": [], "priority": 70, "unit": null} -->

**Implementation scope:** Hash each gate input-contract revision, complete matching path population with content/type/mode, named environment/toolchain/config inputs and consumed artifact identities. Cache immutable projections by exact input identity only.

**Acceptance criteria:** A whole-tree candidate ID change does not by itself invalidate a declared-input gate. Absence and empty glob membership are represented so additions change the fingerprint. mtime-only equality is not sufficient.

**Verification and completion evidence:** Compare projection hashes against an independent enumerating oracle across deterministic mutations and unchanged excluded files.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [invalidation](doc/invalidation.md); [rule-language](doc/rule-language.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-06-04"></a>

- [x] **06.04 — Enforce global inputs, explicit coverage and unknown-change fallback**

<!-- task: {"requires": ["06.03"], "after": [], "priority": 70, "unit": null} -->

**Implementation scope:** Classify every candidate change through the union of declared input sets and explicit irrelevant classifications. Unclassified changes trigger the profile unknown-change policy, conservative for required gates. Global inputs affect all gates regardless of local exclusions.

**Acceptance criteria:** test/integration changes are known integration inputs and do not hit the unknown fallback for unit. New unclassified root configuration is not silently ignored. Declared irrelevance requires a retained rationale and policy revision.

**Verification and completion evidence:** Test shared source, runner scripts, lockfiles, .gitattributes, unknown paths, explicit irrelevant paths and contradictory coverage declarations.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [invalidation](doc/invalidation.md); [rule-language](doc/rule-language.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-06-05"></a>

- [x] **06.05 — Carry applicable selections across candidate refresh without relabeling evidence**

<!-- task: {"requires": ["06.04", "03.06", "05.05"], "after": [], "priority": 70, "unit": null} -->

**Implementation scope:** Use input projection equality, epoch, policy and evidence availability to carry a selected result to the new candidate with a recorded applicability relation. Distinguish reversible content staleness from a deliberate epoch reset and from known later failures.

**Acceptance criteria:** Independent integration edits preserve unit clearance. A content revert may make the still-selected result applicable again only when no epoch/failure/policy barrier intervened; no arbitrary search for an older pass is performed.

**Verification and completion evidence:** Test unit/integration witnesses, A-to-B-to-A, manual reset at B, later relevant failure, multiple result baselines and changed environment.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [invalidation](doc/invalidation.md); [rule-language](doc/rule-language.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-06-06"></a>

- [x] **06.06 — Explain, preview and test impact rules through public services**

<!-- task: {"requires": ["06.05"], "after": [], "priority": 70, "unit": null} -->

**Implementation scope:** Expose per-gate retained/stale/unknown decisions, matched selectors, changed inputs and dependency paths. Provide rule-test requests with independent expected outcomes. Read-only status evaluates current candidate observations without writing refresh/reset events.

**Acceptance criteria:** Machine and human reports explain why unit remained current and integration did not. Automatic invalidation is evaluated on relevant commands even without a watcher or hook; explicit refresh records durable transitions.

**Verification and completion evidence:** Run rule-test fixtures, stale disk observations, no-daemon workflows and read-only byte/mtime guards.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [invalidation](doc/invalidation.md); [rule-language](doc/rule-language.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-06-07"></a>

- [x] **06.07 — Optimize impact computation without pruning valid work**

<!-- task: {"requires": ["06.06"], "after": [], "priority": 70, "unit": null} -->

**Implementation scope:** Build immutable input-set indexes, reuse identical projections and traverse only affected validity edges while preserving complete population accounting. Keep a simple test-only oracle and invalidate caches on all semantic inputs.

**Acceptance criteria:** No maximum gate/path/dependency count is used as a correctness shortcut. Memory/time policy exhaustion returns an explicit incomplete/unknown result; pagination cannot make omitted gates pass.

**Verification and completion evidence:** Run oracle differentials and structural work-count tests on large/deep graphs, many unchanged paths and broad patterns; retain measurements with exact workloads.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [invalidation](doc/invalidation.md); [rule-language](doc/rule-language.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-g06-1"></a>

- [x] **G06.1 — Accept selective invalidation and conservative unknown handling**

<!-- task: {"requires": [], "after": [], "priority": 79, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** The integration-only edit witness preserves unit clearance; shared, newly added and unknown inputs invalidate exactly as the declared policy requires. No watcher is necessary for correctness. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run real Git index and workspace variants of every core fixture plus projection-oracle parity. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [invalidation](doc/invalidation.md); [rule-language](doc/rule-language.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

## 08 — Tasks

<a id="todo-08-01"></a>

- [x] **08.01 — Implement explicit initialization and scoped context discovery**

<!-- task: {"requires": ["02.05", "05.01"], "after": [], "priority": 90, "unit": null} -->

**Implementation scope:** Add init, begin, explicit qualification selection and state-root configuration with deterministic precedence. Refuse ambiguous repository/worktree/current-case context instead of guessing. Keep init separate from inspection.

**Acceptance criteria:** A temporary script can operate from outside the checkout with explicit IDs. No command creates a Git commit, fetches data or writes evidence into the source tree merely to initialize.

**Verification and completion evidence:** Test ordinary directories, multiple worktrees/cases, relocated roots, environment overrides, read-only paths and uninitialized help.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [cli](doc/cli.md); [workflows](doc/workflows.md); [configuration](doc/configuration.md); [security](doc/security.md).

<a id="todo-08-02"></a>

- [x] **08.02 — Expose recording, gate checking and candidate refresh**

<!-- task: {"requires": ["08.01", "05.05", "06.06"], "after": [], "priority": 90, "unit": null} -->

**Implementation scope:** Add record/done, attempt start/finish, check and refresh commands with message/file/directory evidence and explicit candidate binding. Keep done as a passed-result convenience, not a separate validation path.

**Acceptance criteria:** Readiness failures are distinct from malformed input. Missing required checks, stale results and unknown input domains cannot return a ready status. Refresh does not rerun tests.

**Verification and completion evidence:** Exercise complete minimal workflows with all three evidence types, failure reports, incompatible candidates and policy dispositions.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [cli](doc/cli.md); [workflows](doc/workflows.md); [configuration](doc/configuration.md); [security](doc/security.md).

<a id="todo-08-03"></a>

- [x] **08.03 — Expose reset, impact and rule-test with coherent previews**

<!-- task: {"requires": ["08.02", "07.03"], "after": [], "priority": 90, "unit": null} -->

**Implementation scope:** Add some/all reset commands, impact comparisons and policy rule tests. Show exact targeted gates, implicit derived staleness, retained unaffected results and expected revisions before consequential mutations.

**Acceptance criteria:** A stale --all preview cannot silently include or omit a new gate. Human explanations distinguish reset-required from changed-input staleness. CLI and API reset semantics agree.

**Verification and completion evidence:** Run the unit/integration example plus all-gate reset, pending gate reset and stale-preview conflicts.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [cli](doc/cli.md); [workflows](doc/workflows.md); [configuration](doc/configuration.md); [security](doc/security.md).

<a id="todo-08-04"></a>

- [x] **08.04 — Provide focused status, history and evidence inspection**

<!-- task: {"requires": ["08.03", "05.06", "04.06"], "after": [], "priority": 90, "unit": null} -->

**Implementation scope:** Implement why-not-ready output, exact action-use lookup and paginated history/evidence views with escaped paths and text. Report total/matched/displayed counts and explicit unavailable/deleted/withdrawn evidence states.

**Acceptance criteria:** Pagination never affects readiness evaluation. An old pass is visible historically without being shown as current clearance. Terminal controls cannot affect rendering.

**Verification and completion evidence:** Test filters, empty/large views, invalid encodings, corrupt records, history after reset and escaped control content.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [cli](doc/cli.md); [workflows](doc/workflows.md); [configuration](doc/configuration.md); [security](doc/security.md).

<a id="todo-08-05"></a>

- [x] **08.05 — Stabilize JSON envelopes, errors and process exit behavior**

<!-- task: {"requires": ["08.04"], "after": [], "priority": 90, "unit": null} -->

**Implementation scope:** Define versioned command identifiers, success/results, typed error codes and publication-status fields. Keep machine output separate from runner chatter. Preserve committed-operation receipts when output fails.

**Acceptance criteria:** Scripts never classify failures by English text. Not-ready, conflict, pending recovery, unsupported and already-applied results are distinguishable. Broken output pipes never cause an operation replay.

**Verification and completion evidence:** Test every public command envelope, usage before discovery, signals, buffered flush failures and mutation followed by closed stdout.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [cli](doc/cli.md); [workflows](doc/workflows.md); [configuration](doc/configuration.md); [security](doc/security.md).

<a id="todo-08-06"></a>

- [x] **08.06 — Support safe stdin, explicit editors and offline completion**

<!-- task: {"requires": ["08.05"], "after": [], "priority": 90, "unit": null} -->

**Implementation scope:** Acquire text/request input outside locks; define single stdin-consumer policy, literal filenames and explicit editor invocation. Provide metadata-only shell completion and help with no runner/adapter import side effects.

**Acceptance criteria:** Omitted arguments do not trigger prompts in agent scripts. Editor conflicts retain useful drafts. Uninitialized or corrupt state cannot make completion initialize or repair the ledger.

**Verification and completion evidence:** Use fake editors, real stdin/pipe failures, quoted paths and available shell completion tests; document unexecuted shells.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [cli](doc/cli.md); [workflows](doc/workflows.md); [configuration](doc/configuration.md); [security](doc/security.md).

<a id="todo-g08-1"></a>

- [x] **G08.1 — Accept ordinary CLI workflows and machine contracts**

<!-- task: {"requires": [], "after": [], "priority": 99, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Human and JSON workflows expose the same correct candidate, evidence, applicability and reset semantics without hidden execution. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run source/module/installed CLI scenarios and every typed failure family. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [cli](doc/cli.md); [workflows](doc/workflows.md); [configuration](doc/configuration.md); [security](doc/security.md).

## 11 — Tasks

<a id="todo-11-01"></a>

- [x] **11.01 — Define action descriptors and a versioned state machine**

<!-- task: {"requires": ["05.05", "03.07", "02.04"], "after": [], "priority": 120, "unit": null} -->

**Implementation scope:** Represent operation kind, repository/worktree scope, candidate, expected external state, policy, selected result vector and action ID. Define prepared, observed, finalized, aborted, unresolved and observed-unqualified states with allowed transitions.

**Acceptance criteria:** Readiness and action preparation are distinct. A new commit, fast-forward ref update and artifact publication have different result descriptors. No ambiguous state maps to successful finalization.

**Verification and completion evidence:** Test every permitted/forbidden transition and duplicate observation using an independent model.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [actions](doc/actions.md); [lifecycle](doc/lifecycle.md); [storage-and-recovery](doc/storage-and-recovery.md); [reset](doc/reset.md).

<a id="todo-11-02"></a>

- [x] **11.02 — Prepare exact actions and pin required evidence**

<!-- task: {"requires": ["11.01"], "after": [], "priority": 120, "unit": null} -->

**Implementation scope:** Refresh applicable inputs, check every gate/instance, capture epoch/revision/result vectors and pin necessary evidence before returning a short-lived preparation receipt. Define expiry and cancellation without holding locks during external work.

**Acceptance criteria:** Stale input, reset or relevant policy changes invalidate unconsumed preparation. Preparation neither executes the action nor closes the case.

**Verification and completion evidence:** Test preparation with stale gates, missing evidence, expiration, duplicate request, ref drift and concurrent reset.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [actions](doc/actions.md); [lifecycle](doc/lifecycle.md); [storage-and-recovery](doc/storage-and-recovery.md); [reset](doc/reset.md).

<a id="todo-11-03"></a>

- [x] **11.03 — Observe and finalize verified external outcomes**

<!-- task: {"requires": ["11.02"], "after": [], "priority": 120, "unit": null} -->

**Implementation scope:** Record externally observed facts under a typed verifier, compare result descriptor with preparation and current validity barriers, then finalize immutable action-use links. Inconclusive ordering or reset overlap produces unresolved/observed-unqualified data.

**Acceptance criteria:** A supplied result ID is verified, not trusted. Finalization cannot bless a different tree/parents/ref transition or a preparation invalidated before observation. Already finalized retries return original receipts.

**Verification and completion evidence:** Test correct and mismatched result descriptors, observation-after-reset, late post hooks, repeated observations and output loss.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [actions](doc/actions.md); [lifecycle](doc/lifecycle.md); [storage-and-recovery](doc/storage-and-recovery.md); [reset](doc/reset.md).

<a id="todo-11-04"></a>

- [x] **11.04 — Reconcile crashes and distinguish external success from ledger failure**

<!-- task: {"requires": ["11.03"], "after": [], "priority": 120, "unit": null} -->

**Implementation scope:** Implement action diagnosis and explicit reconciliation using durable intent, captured external observations and adapter verification. Recognize abort/no-op/partial outcomes and retain unresolved ambiguity without rerunning the external command.

**Acceptance criteria:** Git success with missing final ledger write never returns advice to commit again. Missing proof cannot be reconstructed from newest HEAD alone. Recovery has no implicit network or history-rewrite side effect.

**Verification and completion evidence:** Kill before invocation, after external success, during observation and after finalization-before-output; test competing reconciliation.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [actions](doc/actions.md); [lifecycle](doc/lifecycle.md); [storage-and-recovery](doc/storage-and-recovery.md); [reset](doc/reset.md).

<a id="todo-11-05"></a>

- [x] **11.05 — Provide one non-Git action adapter and conformance harness**

<!-- task: {"requires": ["11.04"], "after": [], "priority": 120, "unit": null} -->

**Implementation scope:** Implement a local artifact-publication descriptor/verification adapter and a public trusted adapter protocol. Verify expected digest and observed destination state while retaining caller-owned external execution; no hosted release integration required.

**Acceptance criteria:** Generic actions use the same readiness, reset, evidence-pin and recovery contracts as Git. Adapter imports/execution occur only after explicit selection, outside ledger locks.

**Verification and completion evidence:** Run artifact digest mismatch, publication failure, changed destination and adapter crash conformance cases.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [actions](doc/actions.md); [lifecycle](doc/lifecycle.md); [storage-and-recovery](doc/storage-and-recovery.md); [reset](doc/reset.md).

<a id="todo-g11-1"></a>

- [x] **G11.1 — Accept recoverable action finalization**

<!-- task: {"requires": ["07.05"], "after": [], "priority": 129, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** External actions consume exact qualification results once, and every interrupted/ambiguous outcome remains truthfully classified. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run real local artifact action and modeled Git observation cases with fault injection. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [actions](doc/actions.md); [lifecycle](doc/lifecycle.md); [storage-and-recovery](doc/storage-and-recovery.md); [reset](doc/reset.md).

## 07 — Tasks

<a id="todo-07-01"></a>

- [x] **07.01 — Implement exact targeted and all-gate reset proposals**

<!-- task: {"requires": ["05.05", "06.06", "02.04"], "after": [], "priority": 80, "unit": null} -->

**Implementation scope:** Resolve --gate/explicit lists and --all to captured instance IDs. Require a nonblank reason, expected case/policy generation and request identity; preview targets and satisfaction/dependency effects. All targets include current optional, waived and pending instances unless deliberately filtered before capture.

**Acceptance criteria:** A reset changes no candidate content and deletes no evidence. Resetting an already-pending gate still creates a new epoch when a new request is submitted. Unknown/duplicate targets refuse the whole request.

**Verification and completion evidence:** Test named/subset/all/reset-pending, empty scopes, changed profile populations and frozen selection sets.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [reset](doc/reset.md); [lifecycle](doc/lifecycle.md); [scripting](doc/scripting.md); [actions](doc/actions.md).

<a id="todo-07-02"></a>

- [x] **07.02 — Advance gate epochs and reject pre-reset completions**

<!-- task: {"requires": ["07.01"], "after": [], "priority": 80, "unit": null} -->

**Implementation scope:** Publish reset events and per-gate monotonic epochs, clear result/waiver selections and bind all later results to new tickets. Preserve old results as history. Guard stale APIs and scripts that submit a completion after reset.

**Acceptance criteria:** A run begun before reset never clears the current gate just because it finishes afterward. Reattaching identical old bytes cannot bypass the epoch. An exact retry increments once.

**Verification and completion evidence:** Use barriers for run-start/reset/run-finish, result-import after reset, duplicate reset requests and same message across new genuine cycles.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [reset](doc/reset.md); [lifecycle](doc/lifecycle.md); [scripting](doc/scripting.md); [actions](doc/actions.md).

<a id="todo-07-03"></a>

- [x] **07.03 — Derive downstream staleness without inventing unrelated resets**

<!-- task: {"requires": ["07.02"], "after": [], "priority": 80, "unit": null} -->

**Implementation scope:** Propagate validity impact through consumes edges and aggregates, not numeric order or organizational membership. Leave downstream epochs unchanged unless explicitly targeted, while making dependent conclusions unusable with explanatory dependency paths.

**Acceptance criteria:** Resetting integration cannot reset independent unit. A package certification consuming integration becomes stale even when its files are unchanged. Readiness-only dependencies block use without fabricating a failed run.

**Verification and completion evidence:** Test diamonds, mixed edge types, stale aggregates and selective explicit downstream resets.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [reset](doc/reset.md); [lifecycle](doc/lifecycle.md); [scripting](doc/scripting.md); [actions](doc/actions.md).

<a id="todo-07-04"></a>

- [x] **07.04 — Compose resets with batches and enforce anti-laundering semantics**

<!-- task: {"requires": ["07.03", "09.03"], "after": [], "priority": 80, "unit": null} -->

**Implementation scope:** Allow reset operations in the shared batch protocol. Specify operation order, bind newly created epochs to later operations, and refuse same-batch old-ticket clearance or stale reuse. Fresh post-reset ticket issuance is separate from importing pre-reset execution.

**Acceptance criteria:** A batch cannot reset then restore the same historical clearance under a new label. All named effects publish together or remain recoverably pending; previews enumerate every epoch change.

**Verification and completion evidence:** Test valid multi-gate reset, mixed invalid batch, reset/result conflicts, cancellation and request recovery.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [reset](doc/reset.md); [lifecycle](doc/lifecycle.md); [scripting](doc/scripting.md); [actions](doc/actions.md).

<a id="todo-07-05"></a>

- [x] **07.05 — Integrate reset with policy revisions and action preparation**

<!-- task: {"requires": ["07.04", "11.03"], "after": [], "priority": 80, "unit": null} -->

**Implementation scope:** Advance or invalidate relevant clearance bindings when acceptance/input contracts change. A reset invalidates unconsumed prepared action permissions; races with an external Git action are recorded as unresolved or observed-unqualified, never retroactively certified.

**Acceptance criteria:** No local reset claims to roll back a Git commit. A finalized historical qualification requires a new successor case or explicit challenge event rather than in-place reset.

**Verification and completion evidence:** Test reset before/after prepare, reset overlapping action observation, policy narrowing, closed-case refusal and exact finalization retry.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [reset](doc/reset.md); [lifecycle](doc/lifecycle.md); [scripting](doc/scripting.md); [actions](doc/actions.md).

<a id="todo-g07-1"></a>

- [x] **G07.1 — Accept manual reset and stale-result barriers**

<!-- task: {"requires": [], "after": [], "priority": 89, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Some/all checks reset atomically with retained history, distinct epochs and safe in-flight/action behavior. Automatic input staleness remains a different operation. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run direct CLI and bulk-API reset scenarios, including late results and competing action observations. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [reset](doc/reset.md); [lifecycle](doc/lifecycle.md); [scripting](doc/scripting.md); [actions](doc/actions.md).

## 09 — Tasks

<a id="todo-09-01"></a>

- [x] **09.01 — Publish detached versioned Python API types and services**

<!-- task: {"requires": ["05.05", "06.06", "02.05"], "after": [], "priority": 100, "unit": null} -->

**Implementation scope:** Expose Ledger.open, snapshots, exact queries, candidate handles, evidence handles, batch builders and typed receipts in ledgislate.api.v1. Keep all returned structures immutable or detached and accept ordinary user-written scripts.

**Acceptance criteria:** The supported API requires no private imports or live mutable engine handles. Listing/querying does not execute project code, run tests or mutate current selection.

**Verification and completion evidence:** Run scripts outside the checkout against installed packages and mutation-isolation tests for every nested returned value.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [scripting](doc/scripting.md); [api](doc/api.md); [cli](doc/cli.md); [storage-and-recovery](doc/storage-and-recovery.md).

<a id="todo-09-02"></a>

- [x] **09.02 — Define strict declarative batch requests and result receipts**

<!-- task: {"requires": ["09.01"], "after": [], "priority": 100, "unit": null} -->

**Implementation scope:** Implement versioned JSON schema with request ID, target qualification(s), exact instance IDs, captured revisions and ordered operations. Reject unknown fields, duplicate/conflicting targets and ambiguous implicit scope; support stdin/file transport.

**Acceptance criteria:** A request names every affected qualification for cross-case bulk operations in one state root. Cross-root transactions are explicitly unsupported. Query selectors resolve before application, not during publication.

**Verification and completion evidence:** Validate positive/negative request fixtures, Unicode/duplicates, explicit empty operations, schema versions and repeatability.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [scripting](doc/scripting.md); [api](doc/api.md); [cli](doc/cli.md); [storage-and-recovery](doc/storage-and-recovery.md).

<a id="todo-09-03"></a>

- [x] **09.03 — Validate complete proposals and stage evidence without long locks**

<!-- task: {"requires": ["09.02", "02.04", "04.03"], "after": [], "priority": 100, "unit": null} -->

**Implementation scope:** Apply all operations to one captured proposed generation, validate graph/epoch/policy effects and bind captured evidence handles. Preview reads/hashes inputs without managed writes; explicit stage may create pinned objects. Acquire the publication lock only for final validation/publication.

**Acceptance criteria:** The tenth invalid operation cannot leave the first nine cleared. Preview is not a reservation; changed file bytes or relevant revisions conflict. External commands executed by the script are not rolled back.

**Verification and completion evidence:** Test long-running input acquisition with competing writers, changed file sources, whole-request failure and complete effect previews.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [scripting](doc/scripting.md); [api](doc/api.md); [cli](doc/cli.md); [storage-and-recovery](doc/storage-and-recovery.md).

<a id="todo-09-04"></a>

- [x] **09.04 — Implement granular revision checks and retry receipts for bulk changes**

<!-- task: {"requires": ["09.03"], "after": [], "priority": 100, "unit": null} -->

**Implementation scope:** Bind per-gate/qualification policy/candidate epochs and exact selected target population. Permit independently safe updates under explicit expected-field semantics while detecting conflicting results/reset/all-population changes. Preserve one durable receipt per request.

**Acceptance criteria:** Same request/body returns the original applied receipt; different body conflicts. Concurrent disjoint gate results can succeed without lost updates, but reset and result on one epoch cannot both clear it.

**Verification and completion evidence:** Use barriers for overlapping/disjoint batches, reset conflicts, request-output loss and multiple recovery processes.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [scripting](doc/scripting.md); [api](doc/api.md); [cli](doc/cli.md); [storage-and-recovery](doc/storage-and-recovery.md).

<a id="todo-09-05"></a>

- [x] **09.05 — Ship temporary Python and language-neutral bulk workflow examples**

<!-- task: {"requires": ["09.04", "07.04"], "after": [], "priority": 100, "unit": null} -->

**Implementation scope:** Provide an import-results script, a batch reset script, a scoped report-selection script and a second-language request producer. Bind imported report candidate/epoch provenance and supply dry-run output before applying.

**Acceptance criteria:** Examples use only public APIs/protocols, require no source-tree imports and cannot promote imported assertions to directly observed execution. Unknown or mismatched reports are refused.

**Verification and completion evidence:** Execute the exact examples against installed code with valid, stale, mixed-invalid and reset-racing inputs.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [scripting](doc/scripting.md); [api](doc/api.md); [cli](doc/cli.md); [storage-and-recovery](doc/storage-and-recovery.md).

<a id="todo-09-06"></a>

- [x] **09.06 — Qualify API and CLI semantic equivalence**

<!-- task: {"requires": ["09.05", "08.05"], "after": [], "priority": 100, "unit": null} -->

**Implementation scope:** Run identical operation streams through direct services, public Python API and JSON batch CLI; compare resulting identities, epochs, readiness, evidence provenance and recovery effects with controlled ID/clock sources.

**Acceptance criteria:** Adapters cannot bypass checks or alter reset propagation. Error categories and externally visible publication states agree even when process output fails.

**Verification and completion evidence:** Use reference-operation replay, fault injection and source/installed execution. Record all three actual paths.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [scripting](doc/scripting.md); [api](doc/api.md); [cli](doc/cli.md); [storage-and-recovery](doc/storage-and-recovery.md).

<a id="todo-g09-1"></a>

- [x] **G09.1 — Accept the first-class bulk scripting interface**

<!-- task: {"requires": [], "after": [], "priority": 109, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Temporary scripts perform efficient whole-request actions with exact input/revision binding and the same integrity guarantees as ordinary commands. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run a many-gate import, a selective reset and a failed mixed batch through installed Python and JSON interfaces. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [scripting](doc/scripting.md); [api](doc/api.md); [cli](doc/cli.md); [storage-and-recovery](doc/storage-and-recovery.md).

## 15 — Tasks

<a id="todo-15-01"></a>

- [x] **15.01 — Define validated rewrite mapping and event schemas**

<!-- task: {"requires": ["11.03", "03.02"], "after": [], "priority": 160, "unit": null} -->

**Implementation scope:** Represent one-to-one, many-to-one, one-to-many, dropped and unknown rewrite relations with repository identity, operation kind, original/new IDs and source provenance. Reject conflicting mappings, cycles and ambiguous object formats.

**Acceptance criteria:** Split/squash mappings preserve every original identity and cannot blindly clone gate clearance. Missing objects may preserve lineage claims but make verification unknown.

**Verification and completion evidence:** Test amend/rebase/squash/split/drop fixtures, duplicate exact mappings and conflicting relations.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [lineage](doc/lineage.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

<a id="todo-15-02"></a>

- [x] **15.02 — Import explicit mappings and native post-rewrite input**

<!-- task: {"requires": ["15.01", "12.04"], "after": [], "priority": 160, "unit": null} -->

**Implementation scope:** Parse actual post-rewrite stdin and separately support a versioned explicit mapping file for tools that do not call the hook. Capture bytes once, preserve invocation identity and publish mapping imports idempotently.

**Acceptance criteria:** No branch-name or newest-commit heuristic invents a rewrite map. Unknown trailing/native fields follow a deliberate version policy rather than silent truncation.

**Verification and completion evidence:** Run actual amend/rebase/squash callbacks and explicit split/drop imports with bad input and interrupted publication.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [lineage](doc/lineage.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

<a id="todo-15-03"></a>

- [x] **15.03 — Reevaluate result applicability across related objects**

<!-- task: {"requires": ["15.02", "06.05", "07.02"], "after": [], "priority": 160, "unit": null} -->

**Implementation scope:** Use exact content/input projections, reset barriers, action-context requirements and evidence provenance to determine candidate reuse. Patch-id may generate a candidate correspondence suggestion only; never a qualifying equality decision.

**Acceptance criteria:** Metadata-only rewrites may retain source checks but invalidate metadata gates. Changed rebase bases invalidate integration-sensitive results. Manual resets survive every rewrite mapping.

**Verification and completion evidence:** Test byte-equal trees with changed parents, changed bases, whitespace-only patch-id collisions, split/squash and reset epochs.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [lineage](doc/lineage.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

<a id="todo-15-04"></a>

- [x] **15.04 — Reconcile missing observations and maintain inspectable lineage**

<!-- task: {"requires": ["15.03"], "after": [], "priority": 160, "unit": null} -->

**Implementation scope:** Use retained mapping records and external object verification to reconcile missed hooks. Treat reflogs as optional recovery hints with explicit availability, not permanent authority. Provide forward/backward lineage views and orphaned-ref labels.

**Acceptance criteria:** Garbage-collected objects or expired reflogs never cause fabricated continuity. Original qualified action receipts remain unchanged; current aliases cannot rebind historical identity.

**Verification and completion evidence:** Test object loss, reflog expiry, branch deletion/rename, multiple possible mappings and conflicting concurrent imports.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [lineage](doc/lineage.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

<a id="todo-g15-1"></a>

- [x] **G15.1 — Accept rewrite lineage without false requalification**

<!-- task: {"requires": [], "after": [], "priority": 169, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Provided mappings preserve accounting through amend, rebase and broader rewrites while every reused clearance passes its actual applicability contract. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run real rewrite scenarios plus explicit split/drop mappings and retained-history inspection. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [lineage](doc/lineage.md); [git-integration](doc/git-integration.md); [invalidation](doc/invalidation.md); [domain-model](doc/domain-model.md).

## 16 — Tasks

<a id="todo-16-01"></a>

- [x] **16.01 — Implement retention policy classes, stages and injectable clocks**

<!-- task: {"requires": ["04.06", "11.04"], "after": [], "priority": 170, "unit": null} -->

**Implementation scope:** Define ordered age thresholds relative to last applicable case closure/use with explicit policy snapshots. Support different passing/failing/release classes, multiple compaction stages and manual pins. Distinguish expiry of validity from storage age.

**Acceptance criteria:** Changing retention policy does not silently delete evidence on read. Clock rollback/skew and open cases are conservative. Stage definitions cannot confuse compression with lossy summarization.

**Verification and completion evidence:** Test threshold boundaries, UTC timestamps, clock shifts, reopened/successor cases, policy revisions and class conflicts.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [retention](doc/retention.md); [evidence](doc/evidence.md); [storage-and-recovery](doc/storage-and-recovery.md); [configuration](doc/configuration.md).

<a id="todo-16-02"></a>

- [x] **16.02 — Compute live references and retention holds across cases/actions**

<!-- task: {"requires": ["16.01"], "after": [], "priority": 170, "unit": null} -->

**Implementation scope:** Find all active result selections, open cases, prepared/unresolved actions, staged imports, explicit pins and shared blob references. Build a reachability-based deletion proposal tied to one generation.

**Acceptance criteria:** An object is not collectible merely because one attachment aged out. Deletion cannot break action recovery or active qualification requirements. Finite graphs are fully traversed.

**Verification and completion evidence:** Test shared evidence, multiple closed/open cases, pinned derivatives, staging leases and deep reference graphs.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [retention](doc/retention.md); [evidence](doc/evidence.md); [storage-and-recovery](doc/storage-and-recovery.md); [configuration](doc/configuration.md).

<a id="todo-16-03"></a>

- [x] **16.03 — Implement reversible lossless compression and packing**

<!-- task: {"requires": ["16.02"], "after": [], "priority": 170, "unit": null} -->

**Implementation scope:** Add representation objects that preserve original digest, size and exact decompressed bytes. Verify new representations before changing locators, keep recovery intent and handle partial packs safely.

**Acceptance criteria:** Compression does not change evidence identity or provenance. A corrupt compressed representation cannot be reported as available original evidence.

**Verification and completion evidence:** Test round trips for text/binary/directories, corrupted packs, failures before/after locator publication and duplicate content.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [retention](doc/retention.md); [evidence](doc/evidence.md); [storage-and-recovery](doc/storage-and-recovery.md); [configuration](doc/configuration.md).

<a id="todo-16-04"></a>

- [x] **16.04 — Create explicit lossy derivatives without laundering their authority**

<!-- task: {"requires": ["16.03"], "after": [], "priority": 170, "unit": null} -->

**Implementation scope:** Support declared report extraction/summaries as new evidence objects with source references, transformation identity/config and completeness/loss annotations. Execute optional transformations explicitly outside locks; no implicit model call.

**Acceptance criteria:** A derivative cannot claim facts missing from its source or substitute for original-byte requirements. Removing originals reduces future reuse where policy requires them, while retaining historical accounting.

**Verification and completion evidence:** Test failed/partial transforms, missing source reports, hallucinated completeness fields, pinned originals and multiple reduction stages.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [retention](doc/retention.md); [evidence](doc/evidence.md); [storage-and-recovery](doc/storage-and-recovery.md); [configuration](doc/configuration.md).

<a id="todo-16-05"></a>

- [x] **16.05 — Delete eligible payloads with tombstones and retained minimal receipts**

<!-- task: {"requires": ["16.04"], "after": [], "priority": 170, "unit": null} -->

**Implementation scope:** Publish availability transitions before reclaiming now-unreferenced bytes. Retain evidence identities, action-use links and deletion-policy receipts without duplicating messages/logs in journals. Define explicit all-metadata purge separately from ordinary retention.

**Acceptance criteria:** A deleted payload is reported deleted-by-policy, not corrupt or passed anew. Ordinary retention cannot erase reset epochs, request identities needed for recovery or action history.

**Verification and completion evidence:** Inspect every on-disk representation for retained message bodies after deletion; test shared blobs, derivation references and missing-byte recovery.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [retention](doc/retention.md); [evidence](doc/evidence.md); [storage-and-recovery](doc/storage-and-recovery.md); [configuration](doc/configuration.md).

<a id="todo-16-06"></a>

- [x] **16.06 — Make reclamation race-safe, resumable and policy-visible**

<!-- task: {"requires": ["16.05", "09.04"], "after": [], "priority": 170, "unit": null} -->

**Implementation scope:** Revalidate generation and live holds before destructive unlink, coordinate new references/staging with collection, and recover compaction/deletion crashes. Provide maintenance plan/apply and retained receipts; no automatic work in hooks/status.

**Acceptance criteria:** A concurrent new pin/import/action cannot lose required bytes to an old deletion preview. Unrelated retained objects remain intact after interrupted maintenance.

**Verification and completion evidence:** Use barrier races for GC versus capture/pin/prepare, disk failures, process kills and exact retry; verify root reachability.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [retention](doc/retention.md); [evidence](doc/evidence.md); [storage-and-recovery](doc/storage-and-recovery.md); [configuration](doc/configuration.md).

<a id="todo-g16-1"></a>

- [x] **G16.1 — Accept staged retention and safe evidence reclamation**

<!-- task: {"requires": [], "after": [], "priority": 179, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Configured multiple stages reduce/delete evidence without confusing derivative availability, historical clearance and present reuse eligibility. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Advance an injected clock through every stage with active holds, shared blobs and crash recovery. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [retention](doc/retention.md); [evidence](doc/evidence.md); [storage-and-recovery](doc/storage-and-recovery.md); [configuration](doc/configuration.md).

## 10 — Tasks

<a id="todo-10-01"></a>

- [x] **10.01 — Run explicit argv commands against captured candidates**

<!-- task: {"requires": ["03.05", "05.02", "08.05"], "after": [], "priority": 110, "unit": null} -->

**Implementation scope:** Connect run tickets to private materializations, argv/cwd invocation and declared environment overlays. Use no implicit shell; an explicit shell is a recorded executable. Never run catalogue prose or execute during status/check.

**Acceptance criteria:** Execution receipts identify the materialized candidate and command. A check requiring staged inputs cannot be qualified by unrelated working-tree execution.

**Verification and completion evidence:** Run commands against partial staging, private snapshots and explicit workspace mode; verify original checkout/index unchanged.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [execution](doc/execution.md); [evidence](doc/evidence.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-10-02"></a>

- [x] **10.02 — Capture processes, output, cancellation and incomplete runs honestly**

<!-- task: {"requires": ["10.01"], "after": [], "priority": 110, "unit": null} -->

**Implementation scope:** Stream stdout/stderr to separate evidence objects with start/end/exit/signal records. Handle cancellation and supported process-group cleanup, background descendants and output exhaustion. Mark truncated or interrupted output explicitly.

**Acceptance criteria:** No hanging child or broken output pipe leaves a passed gate. A process exit is not a claim that every descendant finished. The ledger lock is never held while a command runs.

**Verification and completion evidence:** Use flood, hang, signal, descendant, closed pipe and disk-full subprocesses with positive controls.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [execution](doc/execution.md); [evidence](doc/evidence.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-10-03"></a>

- [x] **10.03 — Bind execution environment and non-file inputs**

<!-- task: {"requires": ["10.02", "06.03"], "after": [], "priority": 110, "unit": null} -->

**Implementation scope:** Capture declared toolchain, platform, runner flags, environment whitelist and external service/data versions. Keep secrets out by default and distinguish hashed declarations from independently observed values. Uncaptured material inputs remain unknown.

**Acceptance criteria:** Environment-sensitive gates invalidate when their declared dimensions change. Exact source equality does not imply equal external services or tool versions.

**Verification and completion evidence:** Test variable/toolchain changes, missing environment dimensions, secret redaction and workspace drift classification.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [execution](doc/execution.md); [evidence](doc/evidence.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-10-04"></a>

- [x] **10.04 — Validate structured reports and required test-instance coverage**

<!-- task: {"requires": ["10.03"], "after": [], "priority": 110, "unit": null} -->

**Implementation scope:** Add a generic report contract with expected/discovered/executed case identities and outcomes, import provenance and original run ticket/candidate binding. Let gate policy specify no-skips, complete inventory and required matrix rows.

**Acceptance criteria:** Exit zero with missing cases, wrong candidate, skipped required cases or truncated reports cannot clear a completeness gate. Unsupported report formats remain attachable evidence, not automatically validated passes.

**Verification and completion evidence:** Test zero cases, duplicate IDs, missing/failing/skipped cases, merged shards, stale reports and corrupted manifests.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [execution](doc/execution.md); [evidence](doc/evidence.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-10-05"></a>

- [x] **10.05 — Expose captured execution workflows and explicit result selection**

<!-- task: {"requires": ["10.04", "07.02"], "after": [], "priority": 110, "unit": null} -->

**Implementation scope:** Provide run and import-report adapters with stable machine receipts. Allow automatic clearance only for a gate whose acceptance rule explicitly interprets the recorded outcome/report. Preserve interrupted/failed attempts without selecting old successes.

**Acceptance criteria:** Recorded execution, policy evaluation and clearance selection remain separate records. Tests are not rerun merely because evidence is inspected or a hook runs.

**Verification and completion evidence:** Execute source/installed run/import workflows including a late result after reset and independent integration-only source changes.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [execution](doc/execution.md); [evidence](doc/evidence.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

<a id="todo-g10-1"></a>

- [x] **G10.1 — Accept explicit execution capture and complete-check policies**

<!-- task: {"requires": [], "after": [], "priority": 119, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Observed runs retain exact candidate/environment provenance and report completeness without overstating workspace isolation. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run real process scenarios and structured report-negative controls. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [execution](doc/execution.md); [evidence](doc/evidence.md); [candidates](doc/candidates.md); [testing](doc/testing.md).

## 17 — Tasks

<a id="todo-17-01"></a>

- [x] **17.01 — Implement full structural and payload integrity checking**

<!-- task: {"requires": ["16.05", "02.06"], "after": [], "priority": 180, "unit": null} -->

**Implementation scope:** Verify generation chains, record references, policy revisions, result bindings, epoch monotonicity, manifests and optionally every retained payload representation. Distinguish missing retained objects from legitimately deleted evidence.

**Acceptance criteria:** A successful structural check is not test execution evidence. Partial verification explicitly reports its scope and cannot stand in for full evidence integrity.

**Verification and completion evidence:** Mutate one field/blob/reference at a time and prove detection; test deep graphs, unknown schemas and deleted-byte tombstones.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [operations](doc/operations.md); [storage-and-recovery](doc/storage-and-recovery.md); [evidence](doc/evidence.md); [security](doc/security.md).

<a id="todo-17-02"></a>

- [x] **17.02 — Expose diagnosis, explicit recovery and projection rebuild**

<!-- task: {"requires": ["17.01"], "after": [], "priority": 180, "unit": null} -->

**Implementation scope:** Add read-only diagnosis of interrupted publication/actions, corrupt projections and orphan staging. Explicit commands recover recognized operations or rebuild derived data from authoritative records without rewriting history.

**Acceptance criteria:** Diagnosis never mutates state. Unrecognized corruption requires a visible repair decision rather than guessed reconstruction. Rebuilt views reflect the same immutable receipts.

**Verification and completion evidence:** Test interrupted transactions, altered policy, missing projection, ambiguous Git action and rejected unsafe repair.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [operations](doc/operations.md); [storage-and-recovery](doc/storage-and-recovery.md); [evidence](doc/evidence.md); [security](doc/security.md).

<a id="todo-17-03"></a>

- [x] **17.03 — Export and import portable qualification records explicitly**

<!-- task: {"requires": ["17.02", "09.04"], "after": [], "priority": 180, "unit": null} -->

**Implementation scope:** Package selected cases/policies/manifests/evidence with declared scope and integrity inventory. Import into local state with source identities and provenance retained, avoiding automatic repository matching or trust upgrades.

**Acceptance criteria:** Metadata-only exports state missing payloads. Imported results remain imported; local repository/worktree attachment is explicit. Reset barriers and historical action bindings survive round trips.

**Verification and completion evidence:** Round-trip full/metadata-only exports, duplicate IDs, conflicting histories, hostile archive paths and imported action claims.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [operations](doc/operations.md); [storage-and-recovery](doc/storage-and-recovery.md); [evidence](doc/evidence.md); [security](doc/security.md).

<a id="todo-17-04"></a>

- [x] **17.04 — Create and restore consistent backups with operational guidance**

<!-- task: {"requires": ["17.03"], "after": [], "priority": 180, "unit": null} -->

**Implementation scope:** Back up a reachable generation and relevant evidence/pending operations, verify after restore and require explicit workspace rebinding. Document local-state loss, retention behavior, unsupported filesystems and disaster recovery.

**Acceptance criteria:** Backup restore cannot silently reset epochs or treat stale external action observations as current permission. Live partial file copies are not called coherent backups.

**Verification and completion evidence:** Run backups while writers/GC operate, restore to a new path and verify missing/inconsistent object detection.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [operations](doc/operations.md); [storage-and-recovery](doc/storage-and-recovery.md); [evidence](doc/evidence.md); [security](doc/security.md).

<a id="todo-g17-1"></a>

- [x] **G17.1 — Accept integrity and local maintenance workflows**

<!-- task: {"requires": [], "after": [], "priority": 189, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Operators can inspect, preserve and recover local accounting without inventing proof or accidentally executing checks. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run backup/export/import/recovery workflows from an installed build with corrupted and incomplete controls. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [operations](doc/operations.md); [storage-and-recovery](doc/storage-and-recovery.md); [evidence](doc/evidence.md); [security](doc/security.md).

## 12 — Tasks

<a id="todo-12-01"></a>

- [x] **12.01 — Capture the effective commit invocation and supported modes**

<!-- task: {"requires": ["11.03", "03.03", "10.05"], "after": [], "priority": 130, "unit": null} -->

**Implementation scope:** Resolve ordinary staged commits, --all, explicit path selection, --only, --include and alternate index behavior using a verified invocation adapter. Do not silently translate unsupported options into plain staged commits; report capabilities precisely.

**Acceptance criteria:** The qualified candidate equals what the invocation intends to commit. Source and real index are not altered merely to inspect. Hooks that modify effective inputs require renewed qualification or mismatch refusal.

**Verification and completion evidence:** Create real repositories for each declared mode, partial staging, pathspec magic/quoting, executable modes and conflicting options.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [git-integration](doc/git-integration.md); [actions](doc/actions.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md).

<a id="todo-12-02"></a>

- [x] **12.02 — Wrap Git commit with durable prepare and observation**

<!-- task: {"requires": ["12.01"], "after": [], "priority": 130, "unit": null} -->

**Implementation scope:** Add ledgislate git commit --qualification ... -- <git args> using operation identity handoff to cooperating hooks. Release all ledger locks around Git execution; preserve real Git output separately from machine receipts.

**Acceptance criteria:** One wrapper invocation corresponds to one action receipt. Native Git failure is not a finalized action; native Git success plus ledger failure is visibly recoverable without rerunning commit.

**Verification and completion evidence:** Exercise commit success, cancellation, signing failure, editor failure, hook rejection, nested hook callbacks and crash-after-commit.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [git-integration](doc/git-integration.md); [actions](doc/actions.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md).

<a id="todo-12-03"></a>

- [x] **12.03 — Verify produced trees, parents and final commit metadata**

<!-- task: {"requires": ["12.02"], "after": [], "priority": 130, "unit": null} -->

**Implementation scope:** Inspect the actual resulting object, algorithm-tagged ID, expected parent vector and configured metadata obligations. Compare final message at the appropriate boundary when a message gate exists, not at an early pre-commit assumption.

**Acceptance criteria:** A correct tree with wrong parents or wrong metadata does not satisfy an action-sensitive gate. Post-commit mismatch remains observed-unqualified; no automatic reset/amend is used to hide it.

**Verification and completion evidence:** Test parent movement, altered messages, changed index by another hook, empty commits and commit object mismatch.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [git-integration](doc/git-integration.md); [actions](doc/actions.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md).

<a id="todo-12-04"></a>

- [x] **12.04 — Handle amend, detached and unborn commits without losing lineage**

<!-- task: {"requires": ["12.03"], "after": [], "priority": 130, "unit": null} -->

**Implementation scope:** Represent amend as a rewrite-related action with new candidate/metadata/parent bindings; support ordinary first and detached commits. Retain original action receipts and capture mappings for the later rewrite subsystem.

**Acceptance criteria:** Message-only amend may reuse content-scoped results but not invalidated message checks. Initial commits have explicit empty parent vectors, not fabricated HEADs.

**Verification and completion evidence:** Run first commit, detached commit, message-only and content-changing amend; inspect original/current receipt distinctions.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [git-integration](doc/git-integration.md); [actions](doc/actions.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md).

<a id="todo-12-05"></a>

- [x] **12.05 — Qualify reset races and unsupported commit invocation paths**

<!-- task: {"requires": ["12.04", "07.05"], "after": [], "priority": 130, "unit": null} -->

**Implementation scope:** Audit the wrapper/ref/hook ordering boundary with concurrent reset, source/index drift and competing commits. Refuse unverifiable action modes before invoking Git when possible; after Git success retain truthful nonqualifying outcomes.

**Acceptance criteria:** No check reset can be undone by late commit finalization. No blanket claim covers Git invocations outside the configured adapter or cooperative hooks.

**Verification and completion evidence:** Use actual process barriers around Git and ledger publication; retain capability matrix and negative controls.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [git-integration](doc/git-integration.md); [actions](doc/actions.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md).

<a id="todo-g12-1"></a>

- [x] **G12.1 — Accept qualified commit and amend workflows**

<!-- task: {"requires": [], "after": [], "priority": 139, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Every claimed commit mode produces verified object/action receipts or a precise refusal/uncertainty, without stale clearance consumption. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run source and installed commit scenarios with exact Git versions and reset/failure races. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [git-integration](doc/git-integration.md); [actions](doc/actions.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md).

## 13 — Tasks

<a id="todo-13-01"></a>

- [x] **13.01 — Create branch and destination-bound integration cases**

<!-- task: {"requires": ["12.03", "03.07"], "after": [], "priority": 140, "unit": null} -->

**Implementation scope:** Capture branch source identity independently of labels and instantiate integration cases bound to exact source/destination tips, merge bases and strategy options. Link usable source-scoped evidence explicitly into the integration case.

**Acceptance criteria:** Source branch checks do not alone qualify integration against a new destination. Branch rename does not change identity; tip movement changes candidate context.

**Verification and completion evidence:** Test branch rename/delete, target advancement, source-only evidence reuse and distinct worktrees.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [git-integration](doc/git-integration.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md); [actions](doc/actions.md).

<a id="todo-13-02"></a>

- [x] **13.02 — Capture and test proposed merge results without mutating the checkout**

<!-- task: {"requires": ["13.01", "03.05"], "after": [], "priority": 140, "unit": null} -->

**Implementation scope:** Use a supported Git merge-result construction path or isolated worktree with explicit strategy/config inputs. Model conflicts as incomplete candidates until a resolution is captured; no guessed result is qualified.

**Acceptance criteria:** The candidate tested is the actual proposed integration tree. Missing objects, multiple-base ambiguity or unsupported strategy capabilities fail explicitly without fetching or resolving conflicts automatically.

**Verification and completion evidence:** Run clean/conflicted merges, changed strategies and target drift with manifest verification.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [git-integration](doc/git-integration.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md); [actions](doc/actions.md).

<a id="todo-13-03"></a>

- [x] **13.03 — Wrap merge commits and resumed conflict-resolution commits**

<!-- task: {"requires": ["13.02"], "after": [], "priority": 140, "unit": null} -->

**Implementation scope:** Carry one action identity through merge preparation, conflict resolution, requalification and final commit observation. Handle --no-commit as an intermediate state rather than completed merge qualification consumption.

**Acceptance criteria:** A conflict-resolution edit invalidates affected checks. A later git commit can finalize only the matching prepared/resumed merge action after exact result verification.

**Verification and completion evidence:** Test clean merge, conflicts/resolution, abort, --no-commit, interrupted handoff and an unrelated subsequent commit.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [git-integration](doc/git-integration.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md); [actions](doc/actions.md).

<a id="todo-13-04"></a>

- [x] **13.04 — Handle fast-forward and squash as different action outcomes**

<!-- task: {"requires": ["13.03"], "after": [], "priority": 140, "unit": null} -->

**Implementation scope:** Verify old/new destination refs for fast-forward without expecting a newly created commit. Represent squash preparation separately from its later single-parent commit and retain source/destination context.

**Acceptance criteria:** A squash operation that only stages content does not prematurely close the eventual commit qualification. A no-op up-to-date merge is recorded as no action where appropriate.

**Verification and completion evidence:** Run fast-forward, ff-only failure, no-op merge, squash then edit/commit, and destination movement races.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [git-integration](doc/git-integration.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md); [actions](doc/actions.md).

<a id="todo-13-05"></a>

- [x] **13.05 — Explain and requalify merge-context changes**

<!-- task: {"requires": ["13.04", "06.05"], "after": [], "priority": 140, "unit": null} -->

**Implementation scope:** Reuse only gates whose declared inputs remain equivalent when source/destination/strategy change. Keep original integration receipts and reasons; unsupported remote-host merge events require explicit imported observations and cannot claim local enforcement.

**Acceptance criteria:** Content-only gates and action-context gates can diverge in applicability. No source branch label or patch correspondence alone preserves integration clearance.

**Verification and completion evidence:** Run target-only changes, identical resulting trees with changed parents, imported merge receipts and deleted refs.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [git-integration](doc/git-integration.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md); [actions](doc/actions.md).

<a id="todo-g13-1"></a>

- [x] **G13.1 — Accept branch and merge qualification modes**

<!-- task: {"requires": [], "after": [], "priority": 149, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Merge commits, conflict resumes, fast-forwards, squash preparation/commit and no-op outcomes have correct separate accounting. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run the real Git action matrix with final object/ref checks and current evidence bindings. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [git-integration](doc/git-integration.md); [candidates](doc/candidates.md); [workflows](doc/workflows.md); [actions](doc/actions.md).

## 14 — Tasks

<a id="todo-14-01"></a>

- [x] **14.01 — Install and remove owned hook components without clobbering others**

<!-- task: {"requires": ["12.05", "13.05"], "after": [], "priority": 150, "unit": null} -->

**Implementation scope:** Discover effective hook paths and supported Git capabilities. Install explicit forwarding integration with ownership manifests, backups or composition instructions. Refuse ambiguous existing-hook composition instead of overwriting user files.

**Acceptance criteria:** Uninstall removes only unchanged owned components and preserves unrelated hooks/config. Worktree/common hook scope is explicit; paths/argv are safely quoted.

**Verification and completion evidence:** Test core.hooksPath, existing hooks, edited owned hooks, partial installation, worktrees and paths with spaces.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [hooks](doc/hooks.md); [git-integration](doc/git-integration.md); [actions](doc/actions.md); [security](doc/security.md).

<a id="todo-14-02"></a>

- [x] **14.02 — Check effective commit candidates in pre-commit integration**

<!-- task: {"requires": ["14.01"], "after": [], "priority": 150, "unit": null} -->

**Implementation scope:** Honor hook-provided index context and action IDs. Perform short readiness checks using exact current candidate and recorded evidence; never run the whole suite under the hook or assume early message availability.

**Acceptance criteria:** A pre-commit pass is not action finalization. --no-verify and uninstrumented paths remain documented bypasses; the feature is cooperative accounting.

**Verification and completion evidence:** Run plain/wrapped commits, alternate indexes, bypassed hooks and modified candidate rejection.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [hooks](doc/hooks.md); [git-integration](doc/git-integration.md); [actions](doc/actions.md); [security](doc/security.md).

<a id="todo-14-03"></a>

- [x] **14.03 — Observe post-commit outcomes and persist recovery spools**

<!-- task: {"requires": ["14.02"], "after": [], "priority": 150, "unit": null} -->

**Implementation scope:** Make post-commit callbacks idempotent, verify matching action descriptors and durably spool observations when immediate finalization cannot finish. Mark unmatched observations as such rather than selecting the newest open qualification.

**Acceptance criteria:** A post-hook failure cannot undo Git and must not report an external failure as if no commit exists. Duplicate wrapper/hook observations converge.

**Verification and completion evidence:** Test duplicate callbacks, state-root write failure, post-hook interruption and multiple open cases.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [hooks](doc/hooks.md); [git-integration](doc/git-integration.md); [actions](doc/actions.md); [security](doc/security.md).

<a id="todo-14-04"></a>

- [x] **14.04 — Integrate pre-merge-commit and post-merge with mode-specific semantics**

<!-- task: {"requires": ["14.03"], "after": [], "priority": 150, "unit": null} -->

**Implementation scope:** Bind clean automatic merges to exact result candidates; route separately resolved conflict commits through commit integration. Interpret post-merge squash flags and fast-forward outcomes without pretending a universal pre-merge hook exists.

**Acceptance criteria:** No documented coverage extends beyond actual installed hooks and verified modes. Squash preparation does not masquerade as commit consumption.

**Verification and completion evidence:** Exercise automatic/conflicted/ff/squash merges with real hooks and receipt comparisons.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [hooks](doc/hooks.md); [git-integration](doc/git-integration.md); [actions](doc/actions.md); [security](doc/security.md).

<a id="todo-14-05"></a>

- [x] **14.05 — Add narrowly scoped reference-transaction verification**

<!-- task: {"requires": ["14.04"], "after": [], "priority": 150, "unit": null} -->

**Implementation scope:** Optionally inspect proposed old/new reference updates at prepared/committed/aborted phases using a known action token and supported Git version. Keep checks short and avoid blocking unrelated fetch/reset/rebase intermediate refs.

**Acceptance criteria:** Only owned, matching action scopes enforce qualification. Lock ordering cannot deadlock Git callbacks and the ledger; absent token behavior is explicit policy, not guessing.

**Verification and completion evidence:** Use multi-ref transactions, aborts, nested callbacks, unrelated refs and competing writers with process barriers.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [hooks](doc/hooks.md); [git-integration](doc/git-integration.md); [actions](doc/actions.md); [security](doc/security.md).

<a id="todo-14-06"></a>

- [x] **14.06 — Capture checkout and rewrite observations without unsafe inference**

<!-- task: {"requires": ["14.05", "15.02"], "after": [], "priority": 150, "unit": null} -->

**Implementation scope:** Optionally record label/tip movement and post-rewrite mapping spools. Resolve them through the lineage service; do not automatically clear checks, reset all history or follow arbitrary reflog guesses.

**Acceptance criteria:** Hooks remain small, idempotent and nonexecuting with respect to checks. Compaction never runs in Git callbacks.

**Verification and completion evidence:** Run checkout/amend/rebase and lost callback recovery tests; verify unchanged evidence and no recursive hook activity.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [hooks](doc/hooks.md); [git-integration](doc/git-integration.md); [actions](doc/actions.md); [security](doc/security.md).

<a id="todo-g14-1"></a>

- [x] **G14.1 — Accept optional hooks and honest enforcement coverage**

<!-- task: {"requires": [], "after": [], "priority": 159, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Installed integrations preserve user hooks, avoid deadlocks and report actual supported action coverage and recovery behavior. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run install/use/uninstall plus pre/post/ref callback fault cases against actual Git. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [hooks](doc/hooks.md); [git-integration](doc/git-integration.md); [actions](doc/actions.md); [security](doc/security.md).

## 18 — Tasks

<a id="todo-18-01"></a>

- [x] **18.01 — Audit hostile inputs, path boundaries and secret retention**

<!-- task: {"requires": ["17.04", "10.05", "14.06"], "after": [], "priority": 190, "unit": null} -->

**Implementation scope:** Audit JSON/Markdown/path/argv boundaries, symlinks/special files, terminal escapes, external commands and archive import. Ensure logs/messages can actually be deleted and capture whitelist defaults avoid credentials.

**Acceptance criteria:** Malformed input causes typed failures before publication, not tracebacks/hangs. No claimed sandbox or encryption guarantee is implied by hashing or worker separation.

**Verification and completion evidence:** Run hostile corpora, real FIFO/descriptor/permission probes, path traversal, control-character output and secret canary scans.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [performance](doc/performance.md); [security](doc/security.md); [testing](doc/testing.md); [architecture](doc/architecture.md).

<a id="todo-18-02"></a>

- [x] **18.02 — Measure and optimize storage, projection and query work**

<!-- task: {"requires": ["18.01", "06.07"], "after": [], "priority": 190, "unit": null} -->

**Implementation scope:** Measure many cases/gates/results and large evidence inventories. Keep per-gate historical scans and whole-history rewrites out of ordinary operations; optimize indexes and structural sharing only against semantic oracles.

**Acceptance criteria:** No arbitrary maximum number of checks, files, dependencies or directory depth silently changes readiness. Budgets produce explicit failure/unknown and retain retryable state.

**Verification and completion evidence:** Use structural operation counts, peak memory and identical-input timings with environment details; compare complete outputs against simple models.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [performance](doc/performance.md); [security](doc/security.md); [testing](doc/testing.md); [architecture](doc/architecture.md).

<a id="todo-18-03"></a>

- [x] **18.03 — Audit lock ordering and concurrent external-action paths**

<!-- task: {"requires": ["18.02"], "after": [], "priority": 190, "unit": null} -->

**Implementation scope:** Review every writer, capture, script, run, hook, maintenance and recovery interaction. Add deterministic barriers and deadlock-negative tests; prohibit executing arbitrary code or waiting on Git under ledger locks.

**Acceptance criteria:** Independent cases can make progress, conflicting same-epoch operations serialize safely, and hooks cannot recursively deadlock finalization. Lock wait policy is explicit.

**Verification and completion evidence:** Execute concurrent reset/result/prepare/GC/recovery permutations with real processes and retained traces.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [performance](doc/performance.md); [security](doc/security.md); [testing](doc/testing.md); [architecture](doc/architecture.md).

<a id="todo-18-04"></a>

- [x] **18.04 — Verify pure reads and optional execution boundaries**

<!-- task: {"requires": ["18.03"], "after": [], "priority": 190, "unit": null} -->

**Implementation scope:** Instrument status, check, impact, history, rule-test, help and completion for hidden writes, source execution, automatic downloads or compaction. Separate explicit provider/runner loading from metadata reads.

**Acceptance criteria:** Ordinary inspection is usable offline and read-only. Current applicability is computed without persistent watcher state and cannot be stale solely because a callback was missed.

**Verification and completion evidence:** Use positive-controlled filesystem/network/import sentinels and remove hook/watcher observations before live checking.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [performance](doc/performance.md); [security](doc/security.md); [testing](doc/testing.md); [architecture](doc/architecture.md).

<a id="todo-g18-1"></a>

- [x] **G18.1 — Accept measured hardening without semantic caps**

<!-- task: {"requires": [], "after": [], "priority": 199, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** Measured improvements preserve full results, concurrency safety and all truthfulness boundaries; unsupported environments remain visible. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Run the complete hardening corpus and compare all optimized decisions to retained reference oracles. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [performance](doc/performance.md); [security](doc/security.md); [testing](doc/testing.md); [architecture](doc/architecture.md).

## 19 — Tasks

<a id="todo-19-01"></a>

- [x] **19.01 — Complete model-based and mutation-based invariant coverage**

<!-- task: {"requires": ["G07.1", "G09.1", "G16.1", "G18.1"], "after": [], "priority": 200, "unit": null} -->

**Implementation scope:** Map every requirement to focused production tests and integrated witnesses. Generate deterministic operation traces for results, resets, refreshes, policy changes, preparation, observations, retention and recovery.

**Acceptance criteria:** The crosswalk includes manual some/all reset, selective unit/integration invalidation, unknown inputs, epoch barriers and every originally requested capability. Broken reference/production behavior triggers independent expectations.

**Verification and completion evidence:** Run exhaustive small states plus seeded large traces and mutation negative controls; retain seeds/case IDs.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [testing](doc/testing.md); [requirements](doc/requirements.md); [workflows](doc/workflows.md); [implementation-strategy](doc/implementation-strategy.md).

<a id="todo-19-02"></a>

- [x] **19.02 — Run complete agent workflows through CLI and temporary scripts**

<!-- task: {"requires": ["19.01", "G08.1", "G10.1"], "after": [], "priority": 200, "unit": null} -->

**Implementation scope:** Execute begin/capture/checks/import/reset/refresh/prepare/finalize/inspect workflows in source and installed modes, using messages/files/directories and multiple worktrees. Exercise the exact supplied examples after replacing design placeholders.

**Acceptance criteria:** No workflow directly edits ledger state or private imports. Script and CLI receipts agree; independent checks are retained only with matching declared input contracts.

**Verification and completion evidence:** Run example programs, full batch failures, reset races and history-after-compaction scenarios.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [testing](doc/testing.md); [requirements](doc/requirements.md); [workflows](doc/workflows.md); [implementation-strategy](doc/implementation-strategy.md).

<a id="todo-19-03"></a>

- [x] **19.03 — Run the real Git action and rewrite acceptance matrix**

<!-- task: {"requires": ["19.02", "G12.1", "G13.1", "G14.1", "G15.1"], "after": [], "priority": 200, "unit": null} -->

**Implementation scope:** Cover every claimed staged/path/amend/merge/ff/squash/conflict/rebase mode with actual Git versions and configured hooks. Verify resulting trees/parents/ref movements and preserved original action receipts.

**Acceptance criteria:** Missing hook coverage or unsupported Git capability remains a distinct limitation. Remote-host merge operations are not claimed locally enforced.

**Verification and completion evidence:** Execute wrapper-only, hooks-only and combined modes, bypass probes, reset overlap and explicit mapping recovery.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [testing](doc/testing.md); [requirements](doc/requirements.md); [workflows](doc/workflows.md); [implementation-strategy](doc/implementation-strategy.md).

<a id="todo-19-04"></a>

- [x] **19.04 — Run comprehensive crash and concurrent-publication qualification**

<!-- task: {"requires": ["19.03", "G17.1"], "after": [], "priority": 200, "unit": null} -->

**Implementation scope:** Apply abrupt-death injection at every publication, action handoff and retention boundary. Cover exact retries and conflicting external edits with multiple independent processes rather than mock-only exceptions.

**Acceptance criteria:** No fault yields a false pass, silent evidence loss or instruction to repeat an already successful Git action. Recovery outcomes are deterministic for the same recorded generation.

**Verification and completion evidence:** Run the maintained failpoint matrix, coherent-reader checks and GC/pin/result/reset/action races; retain all outcomes.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [testing](doc/testing.md); [requirements](doc/requirements.md); [workflows](doc/workflows.md); [implementation-strategy](doc/implementation-strategy.md).

<a id="todo-19-05"></a>

- [x] **19.05 — Reconcile documentation, public schemas and executable examples**

<!-- task: {"requires": ["19.04", "G01.1", "G02.1", "G03.1", "G04.1", "G05.1", "G06.1", "G11.1"], "after": [], "priority": 200, "unit": null} -->

**Implementation scope:** Replace speculative syntax with implemented commands only where delivered, retain clear planned/unsupported labels elsewhere, and validate local links plus example/schema drift. Verify every documented invariant has a maintained owner.

**Acceptance criteria:** Documentation cannot advertise unimplemented behavior or universal platform guarantees. Rule grammar, reset semantics and API batch fields agree across files.

**Verification and completion evidence:** Run documentation/example tests and a requirement-to-test audit with missing-owner negative controls.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [testing](doc/testing.md); [requirements](doc/requirements.md); [workflows](doc/workflows.md); [implementation-strategy](doc/implementation-strategy.md).

<a id="todo-g19-1"></a>

- [x] **G19.1 — Accept the integrated Ledgislate feature set**

<!-- task: {"requires": [], "after": [], "priority": 209, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** All promised local qualification, reset/invalidation, scripting, Git/lineage, evidence and maintenance behavior is actually implemented and tested. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Review source/installed integration results and exact requirement ownership; preserve outstanding release-platform rows separately. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [testing](doc/testing.md); [requirements](doc/requirements.md); [workflows](doc/workflows.md); [implementation-strategy](doc/implementation-strategy.md).

## 20 — Tasks

<a id="todo-20-01"></a>

- [x] **20.01 — Execute the declared runtime and platform matrix**

<!-- task: {"requires": ["G19.1"], "after": [], "priority": 210, "unit": null} -->

**Implementation scope:** Run the minimum supported Python and a selected newer supported interpreter on actual Linux and macOS local filesystems, with real Git/process/permission behavior. State exact Git/shell capabilities required by each adapter.

**Acceptance criteria:** Claim only platform/runtime rows with actual unchanged-input execution. Missing hosts remain open requirements for a release claiming those hosts; configuration or emulation of labels is not evidence.

**Verification and completion evidence:** Run full test discovery and installed workflows per available row; preserve exact host/interpreter/Git identities and unexecuted rows.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [implementation-strategy](doc/implementation-strategy.md); [testing](doc/testing.md); [operations](doc/operations.md); [sources](doc/sources.md).

<a id="todo-20-02"></a>

- [x] **20.02 — Build complete source distributions and isolated installations**

<!-- task: {"requires": ["20.01"], "after": [], "priority": 210, "unit": null} -->

**Implementation scope:** Build ZIP/sdist/wheel from the frozen maintained inputs, include source/tests/fixtures/docs/schemas/examples and top-level Queuetie records, and exclude caches/locks/private runtime evidence. Keep Queuetie dev tooling outside the runtime wheel.

**Acceptance criteria:** An extracted sdist builds a wheel that works outside the source checkout offline once declared build dependencies are provisioned. No invented license or network installation is included.

**Verification and completion evidence:** Compare member hashes/modes, run source and isolated-wheel smoke/complete required tests, and inspect dependency declarations.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [implementation-strategy](doc/implementation-strategy.md); [testing](doc/testing.md); [operations](doc/operations.md); [sources](doc/sources.md).

<a id="todo-20-03"></a>

- [x] **20.03 — Verify the exact delivered archive and retained qualification evidence**

<!-- task: {"requires": ["20.02"], "after": [], "priority": 210, "unit": null} -->

**Implementation scope:** Produce an external checksum and verification record for the final archive, freshly extract it and run artifact-sensitive acceptance. Keep the archive checksum outside the archive to avoid self-reference; preserve tested-input manifests.

**Acceptance criteria:** The delivered payload matches the tested source/test bytes. A later tracker-only closure update is distinguished from production inputs and followed by final structural artifact checks.

**Verification and completion evidence:** Verify ZIP member safety/hashes/modes, fresh-extraction tests, Queuetie strict generated checks and explicit source-versus-tracker difference reports.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [implementation-strategy](doc/implementation-strategy.md); [testing](doc/testing.md); [operations](doc/operations.md); [sources](doc/sources.md).

<a id="todo-20-04"></a>

- [x] **20.04 — Close evidence-backed tasks and publish the operational handoff**

<!-- task: {"requires": ["20.03"], "after": [], "priority": 210, "unit": null} -->

**Implementation scope:** Record actual implementation notes, checks, limitations and artifact identities using native Queuetie completion. Regenerate remaining-work views and document installation, state backup, hook recovery, reset and rule maintenance.

**Acceptance criteria:** Every closed item has the evidence demanded by its acceptance contract. No required unavailable row is waived merely to finish. Historical completion records and unresolved action warnings remain intact.

**Verification and completion evidence:** Run strict Queuetie checks, inspect every sequence and gate, validate final handoff links and compare deliverable manifests.

**Dependencies and boundaries:** Use the shared domain operations and publication protocol. Do not claim later consumers are implemented or weaken an acceptance condition to close this item.

**Design references:** [implementation-strategy](doc/implementation-strategy.md); [testing](doc/testing.md); [operations](doc/operations.md); [sources](doc/sources.md).

<a id="todo-g20-1"></a>

- [x] **G20.1 — Accept the complete verified Ledgislate release**

<!-- task: {"requires": ["G19.1"], "after": [], "priority": 219, "unit": null} -->

**Implementation scope:** Qualify the integrated sequence through its public boundary, retain exact input identities and actual outcomes, and check every member's acceptance obligations.

**Acceptance criteria:** All required feature and release items are evidenced, the exact artifact is usable on every claimed platform, and no planned capability is reported as implemented. Every implementation member of this group must be complete. A documented interface or passing reference model alone is not product implementation.

**Verification and completion evidence:** Review exact archive verification, runtime rows, native tracker state and consumer workflows. Reuse still-applicable focused evidence; execute the sequence integration and affected regressions. Preserve failed attempts and identify unexecuted required rows as blockers, not passes.

**Dependencies and boundaries:** Complete only this gate using Queuetie with a truthful completion message. Do not complete subsequent sequences, infer platform results, or rewrite prior completion evidence.

**Design references:** [implementation-strategy](doc/implementation-strategy.md); [testing](doc/testing.md); [operations](doc/operations.md); [sources](doc/sources.md).

## Sequence foundations — Executable contracts and implementation foundations

<!-- sequence: {"items": ["00.01", "00.02", "00.03", "00.04", "G00.1"]} -->

Establish the implementation package and executable specification harness. This delivered planning bundle does not count as production implementation. Keep every initial implementation item pending.

## Sequence catalogue — Readable gates, profiles and policy revisions

<!-- sequence: {"items": ["01.01", "01.02", "01.03", "01.04", "01.05", "G01.1"]} -->

Implement authored gate definitions and action profiles before qualifications consume them. Ledgislate GATES.md is not the top-level Queuetie TASKS.md used to implement this project.

## Sequence storage — Recoverable local storage and coherent readers

<!-- sequence: {"items": ["02.01", "02.02", "02.03", "02.04", "02.05", "02.06", "G02.1"]} -->

Build the local state engine outside Git. One durable generation publication governs logical changes; evidence is staged before referenced records become visible. No distributed transaction or hostile-user security claim.

## Sequence candidates — Repository identity and immutable candidate capture

<!-- sequence: {"items": ["03.01", "03.02", "03.03", "03.04", "03.05", "03.06", "03.07", "G03.1"]} -->

Capture the exact proposed change and execution input domain. Branch labels and HEAD alone are insufficient; staged, working-tree, artifact and merge-result candidates remain distinct.

## Sequence evidence — Owned evidence and truthful provenance

<!-- sequence: {"items": ["04.01", "04.02", "04.03", "04.04", "04.05", "04.06", "G04.1"]} -->

Capture messages, files and directories as evidence objects, separate from claims that consume them. Original bytes remain identifiable through compression, derivation and deletion.

## Sequence qualifications — Qualification cases, attempts and clearance selection

<!-- sequence: {"items": ["05.01", "05.02", "05.03", "05.04", "05.05", "05.06", "G05.1"]} -->

Implement the stateful qualification lifecycle. Recorded results are immutable facts; current gate satisfaction is a derived decision over selected results, policy, input bindings and reset epochs.

## Sequence invalidation — Declared inputs and selective automatic invalidation

<!-- sequence: {"items": ["06.01", "06.02", "06.03", "06.04", "06.05", "06.06", "06.07", "G06.1"]} -->

Preserve independent checks when their exact declared inputs are unchanged. The required witness changes test/integration while retaining test/unit; shared source/config changes invalidate both. Unknown input relationships never mean unaffected.

## Sequence reset — Explicit resets, epoch barriers and in-flight safety

<!-- sequence: {"items": ["07.01", "07.02", "07.03", "07.04", "07.05", "G07.1"]} -->

Provide reset of named checks, explicit sets, a profile or all current instances. Preserve history, advance affected gate epochs and prevent old or in-flight results from undoing the reset.

## Sequence cli — Small agent-friendly CLI and explanations

<!-- sequence: {"items": ["08.01", "08.02", "08.03", "08.04", "08.05", "08.06", "G08.1"]} -->

Expose ordinary use through thin adapters over the same domain services used by scripts. Normal reads do not execute checks or repair state.

## Sequence scripting — Public temporary-script API and atomic bulk requests

<!-- sequence: {"items": ["09.01", "09.02", "09.03", "09.04", "09.05", "09.06", "G09.1"]} -->

Make agents productive without parsing Markdown or editing private state. Provide a supported Python API and a language-neutral request protocol over the same mutation services; do not embed a new scripting language.

## Sequence execution — Optional execution capture and structured test accounting

<!-- sequence: {"items": ["10.01", "10.02", "10.03", "10.04", "10.05", "G10.1"]} -->

Capture executions only when explicitly requested. Isolated candidate execution and workspace observation have different assurance levels; exit zero is not universal proof of complete required checks.

## Sequence actions — Recoverable action handoff and ledger finalization

<!-- sequence: {"items": ["11.01", "11.02", "11.03", "11.04", "11.05", "G11.1"]} -->

Prepare, observe and finalize external actions without claiming an atomic transaction with Git. A successful Git action followed by ledger failure is pending reconciliation, never permission to repeat Git.

## Sequence git-commit — Commit and amend qualification

<!-- sequence: {"items": ["12.01", "12.02", "12.03", "12.04", "12.05", "G12.1"]} -->

Integrate actual Git commit invocations rather than assuming HEAD identifies tested contents. Verification checks the produced object and action context; local ledger state never becomes part of the qualified patch.

## Sequence git-merge — Branch and merge-result qualification

<!-- sequence: {"items": ["13.01", "13.02", "13.03", "13.04", "13.05", "G13.1"]} -->

Treat a branch tip and a proposed integration result as different subjects. Preserve merge, fast-forward and squash distinctions and recheck target movement.

## Sequence hooks — Optional cooperative Git hook integration

<!-- sequence: {"items": ["14.01", "14.02", "14.03", "14.04", "14.05", "14.06", "G14.1"]} -->

Provide optional checks and finalization hooks as adapters over the shared protocol, not the foundation of the data model or a security boundary. Preserve existing hook integrations.

## Sequence lineage — Rebase and history-rewrite lineage

<!-- sequence: {"items": ["15.01", "15.02", "15.03", "15.04", "G15.1"]} -->

Keep immutable action receipts and append explicit old/new relations. Lineage is not proof of unchanged check inputs; applicability is reevaluated by the same rule engine.

## Sequence retention — Staged evidence compaction, retention and deletion

<!-- sequence: {"items": ["16.01", "16.02", "16.03", "16.04", "16.05", "16.06", "G16.1"]} -->

Separate evidence storage reduction from result validity. Keep original identities and minimal accounting while configurable policy progresses through lossless, lossy and deletion stages.

## Sequence maintenance — Integrity, export and local recovery administration

<!-- sequence: {"items": ["17.01", "17.02", "17.03", "17.04", "G17.1"]} -->

Make local state maintainable without a server: verify, diagnose, export/import and back up coherent generations while preserving truth about imported evidence.

## Sequence hardening — Correctness-preserving scalability and adversarial boundaries

<!-- sequence: {"items": ["18.01", "18.02", "18.03", "18.04", "G18.1"]} -->

Harden the implemented product rather than restricting model size to mask cost. Security claims remain cooperative correctness and trusted-code fault containment, not control over a hostile workspace owner.

## Sequence qualification — Integrated product qualification and contract ownership

<!-- sequence: {"items": ["19.01", "19.02", "19.03", "19.04", "19.05", "G19.1"]} -->

Exercise the complete promised workflows through actual APIs, scripts, Git operations and installed artifacts. Test plans and mock-only fixtures do not replace execution evidence.

## Sequence release — Installable release and exact-artifact acceptance

<!-- sequence: {"items": ["20.01", "20.02", "20.03", "20.04", "G20.1"]} -->

Qualify claimed platforms and distributions from frozen inputs. Release acceptance is not implied by configuration, focused tests or a planning bundle.

## 21 — Tasks

<a id="todo-21-01"></a>

- [x] **21.01 — Track Ledgislate's own qualification evidence in Ledgislate**

<!-- task: {"requires": ["08.02", "04.02"], "after": [], "priority": 5, "unit": null, "labels": ["dogfood"]} -->

**Implementation scope:** As soon as the public CLI can record owned evidence and check gates (08.02 over the evidence store), initialize a Ledgislate workspace for this project and make it the system of record for the project's own qualification evidence. Import the existing in-tree `verification/` attempts, logs, reports and closure records as owned evidence with honest import provenance, and switch the contributor workflow so new task and gate evidence is recorded through Ledgislate rather than committed under `verification/`. Queuetie remains the task tracker; only evidence storage moves.

**Acceptance criteria:** Every retained in-tree evidence payload is present in the Ledgislate store with matching digests, and each completed Queuetie task or gate can be traced to its imported evidence. Imported records are labelled as imports, not as executions Ledgislate observed. New work no longer adds evidence files to the tree, and the documented workflow says where evidence lives and how to inspect it. Evidence state lives outside Git and has a documented backup location.

**Verification and completion evidence:** Compare a complete manifest of tracked `verification/` files against the imported objects (count, paths, digests), run integrity inspection on the store, and record one fresh qualification end to end through the CLI. Record the comparison results and any payload that could not be imported as a blocker, not a pass.

**Dependencies and boundaries:** Do not delete or rewrite in-tree evidence in this task; removal from the tree and from history is 21.02. Do not weaken later tasks' evidence obligations, and do not treat self-hosting as product acceptance of any sequence.

**Design references:** [workflows](doc/workflows.md); [cli](doc/cli.md); [testing](doc/testing.md).

<a id="todo-21-02"></a>

- [x] **21.02 — Rewrite Git history to remove in-tree Ledgislate evidence**

<!-- task: {"requires": ["21.01"], "after": [], "priority": 5, "unit": null, "labels": ["dogfood"]} -->

**Implementation scope:** Once Ledgislate holds the project's evidence (21.01), remove the evidence from the working tree and rewrite Git history so no commit contains Ledgislate's own evidence (the `verification/` tree, about 18,000 files and 199 MB at the time this task was written). Update ignore rules, manifests, documentation links and any tests or tools that read in-tree evidence paths so every rewritten commit's successor state is coherent.

**Acceptance criteria:** No reachable commit on any retained branch or tag contains evidence paths, the rewritten tip differs from the pre-rewrite tip only by the removed evidence and the reference updates, and the test suite and Queuetie check pass at the new tip. An old-to-new commit mapping is retained, and Queuetie history that cites commits or evidence paths remains resolvable through it or through Ledgislate.

**Verification and completion evidence:** Before rewriting, take a full backup (mirror clone or bundle) and verify the 21.01 import against it. After rewriting, scan all objects reachable from every ref for evidence paths, compare tip trees, run the full suite, and record the commit mapping and repository size before and after in Ledgislate.

**Dependencies and boundaries:** History rewriting is destructive and changes every commit ID: obtain explicit confirmation from the repository owner immediately before running it, and again before any force-push to a remote. Do not rewrite until the 21.01 import is verified, and do not discard the backup until the owner accepts the result.

**Design references:** [workflows](doc/workflows.md); [testing](doc/testing.md); [decisions](doc/decisions.md).

## Sequence self-hosting — Self-hosted evidence and history without in-tree evidence

<!-- sequence: {"items": ["21.01", "21.02"]} -->

Move Ledgislate's own qualification evidence into Ledgislate as soon as the CLI can record it, then remove the evidence from the tree and from Git history. Queuetie remains the task tracker.

## 22 — Tasks

<a id="todo-22-01"></a>

- [x] **22.01 — Record gate weights, preferably measured from Ledgislate-run executions**

<!-- task: {"requires": ["10.02", "01.04"], "after": [], "priority": 100, "unit": null, "labels": ["weights"]} -->

**Implementation scope:** Let a gate carry a weight: the expected cost of satisfying it, expressed as wall-clock duration. The preferred source is measurement: when Ledgislate itself runs the gate's work through execution capture (sequence execution), record the measured duration of each captured run and derive the gate's weight from those measurements under an explicit, documented rule (for example a recent-run statistic per gate instance and environment). An authored weight in GATES.md metadata is supported as a fallback or override and is labelled as authored, never presented as measured. Weight is gate policy data visible through status and explanations.

**Acceptance criteria:** Measured weights come only from executions Ledgislate captured, never from imported or asserted results, and each weight can be traced to the exact runs it was derived from. Interrupted, timed-out and failed runs are handled by a stated rule rather than silently averaged in. A gate with neither measurements nor an authored weight reports its weight as unknown, not zero. Weight never changes applicability, readiness or reset semantics on its own.

**Verification and completion evidence:** Run real captured executions of known duration (using an injected clock where exact values are asserted), test authored versus measured precedence, unknown weights, matrix instances with different environments, and excluded nonpassing runs.

**Dependencies and boundaries:** Uses execution capture timing (10.02) and the catalogue/policy revision model (01.04). Decide explicitly whether a weight change is a semantic policy revision; do not let it invalidate results by accident.

**Design references:** [execution](doc/execution.md); [format](doc/format.md); [policy-revisions](doc/policy-revisions.md).

<a id="todo-22-02"></a>

- [x] **22.02 — Support policies with a maximum gate weight**

<!-- task: {"requires": ["22.01", "05.05"], "after": [], "priority": 100, "unit": null, "labels": ["weights"]} -->

**Implementation scope:** Let a profile (or other policy) declare a maximum weight it supports, for example a fast pre-commit profile limited to cheap gates. Define precisely whether the limit applies to each member gate, to the total of the profile's required population, or both, and how unknown weights count. Check the limit when a profile is resolved, when a policy is captured or refreshed, and when weights change.

**Acceptance criteria:** A profile whose required gates exceed its maximum weight is reported explicitly: authoring and refresh refuse it or require an auditable scope decision; required gates are never silently dropped to fit the limit, and unknown weights cannot pass as within the limit. Any selection of gates by weight is an explicit, previewable authoring change, not an implicit runtime filter.

**Verification and completion evidence:** Test profiles at, below and above the limit, unknown weights, weights that grow past the limit after new measurements, matrix instances, and refresh with and without scope decisions.

**Dependencies and boundaries:** Builds on gate weights (22.01) and frozen policy revisions with scope decisions (01.04); readiness evaluation (05.05) must not change meaning.

**Design references:** [profile-resolution](doc/profile-resolution.md); [policy-revisions](doc/policy-revisions.md); [configuration](doc/configuration.md).

<a id="todo-22-03"></a>

- [x] **22.03 — Surface gate-cost overruns in successful command responses**

<!-- task: {"requires": ["22.02", "10.05", "08.05"], "after": [], "priority": 100, "unit": null, "labels": ["cli", "weights"]} -->

**Implementation scope:** Surface exceeded maximum gate weights directly in relevant qualification command responses, at least `run`, `status` and `check`, so implementors do not need a follow-up status query after execution. In human mode, emit one concise aggregated stderr warning when the derived weight exceeds the ceiling, including on otherwise successful commands. In `--json` mode, include the structured weight-limit diagnostic in the same command result and keep successful stderr empty. Document the affected command surface and update the CLI/execution/weight-limit contracts.

**Acceptance criteria:** Warnings escape terminal-control characters and identify the qualification, affected gate instances, derived cost estimates and ceiling in explicit units; they distinguish an estimate (including its measured or authored source) from the latest execution duration. Machine results expose status, ceiling, exceeded IDs and the existing per-gate cost details without parsing prose. Preserve the single-envelope JSON contract and public API consistency. An advisory cost overrun does not alter exit 0 for an otherwise successful command, qualification readiness, result selection, applicability or reset epochs. Required gates are never dropped. Boundary-equal/below-limit and unlimited cases do not warn; unknown cost is not mislabeled as exceeded. Execution timeout remains a distinct interrupted/nonpassing outcome with its existing exit semantics. Use already available policy and execution facts: emitting diagnostics must not run additional verification, materialize candidates or create extra evidence. Preserve exact retry/publication semantics and the distinction between an original receipt and current status.

**Verification and completion evidence:** Use focused public CLI/API regressions for a successful captured run whose derived weight crosses the ceiling, advisory text on stderr with unchanged stdout/exit/readiness, structured JSON in the immediate run response with empty stderr, and status/check consistency. Cover multiple exceeded gates, equal/below/unlimited/unknown costs, matrix instances, authored versus measured estimates (including a slow individual run that does not push the derived estimate over the ceiling), filtering that must not hide required overages, unchanged timeout handling and exact retries. Exercise warning-output failure without re-executing published work. Reuse existing fixtures and captured results where applicable; retain additional output only when useful or explicitly required, without unrelated release-wide runs or report generation for bookkeeping.

**Dependencies and boundaries:** Extends maximum gate weights (22.02), captured execution workflows (10.05) and frozen CLI envelopes/exits (08.05). Keep cost support separate from qualification readiness. This task adds visibility, not an overall agent/session budget, automatic retries, implicit limit increases or acceptance waivers. Preserve completed task history.

**Design references:** [weight-limits](doc/weight-limits.md); [gate-weights](doc/gate-weights.md); [execution-workflows](doc/execution-workflows.md); [execution-capture](doc/execution-capture.md); [cli](doc/cli.md); [testing](doc/testing.md).

## Sequence weights — Gate weights and weight-limited policies

<!-- sequence: {"items": ["22.01", "22.02", "22.03"]} -->

Give gates a weight, measured where possible from executions Ledgislate runs, and let policies declare the maximum weight they support without silently dropping obligations.

## 23 — Tasks

<a id="todo-23-01"></a>

- [x] **23.01 — Withdraw evidence explicitly through the CLI and API**

<!-- task: {"requires": ["04.06", "05.05", "08.05"], "after": [], "priority": 100, "unit": null, "labels": ["continuity"]} -->

**Implementation scope:** Expose evidence withdrawal through the CLI (`evidence withdraw --capture ID --reason TEXT`) and the Python API, so a person or agent can state that recorded evidence must no longer count. Withdrawal uses the existing append-only storage records; it previews which results and current selections lose support and which cases become not ready, and applies only with that exact preview (or expected revisions) as an ordinary idempotent request.

**Acceptance criteria:** Withdrawal never deletes bytes and is never undone in place; withdrawn evidence stays visible in history and evidence views with its reason. Every result that relied only on withdrawn evidence stops satisfying its gate, through the existing readiness evaluation rather than a new rule. A withdrawn capture cannot be attached to new results or batch requests. Withdrawing evidence behind a finalized action leaves the action's receipts and uses intact and reports the affected historical qualification instead of rewriting it.

**Verification and completion evidence:** Test previews and application through the CLI and API, exact retries and conflicting reuse of a request ID, shared captures used by several results, refusal to attach withdrawn evidence, a finalized-case withdrawal, and escaped reason text.

**Dependencies and boundaries:** Uses evidence inspection and withdrawal storage (04.06), readiness (05.05) and the frozen CLI envelope (08.05). This is the explicit "old evidence is invalid" statement; gate-level invalidation remains `reset`.

**Design references:** [evidence](doc/evidence.md); [provenance](doc/provenance.md); [cli](doc/cli.md); [api](doc/api.md).

<a id="todo-23-02"></a>

- [x] **23.02 — Carry current results forward into successor cases**

<!-- task: {"requires": ["06.05", "07.05", "11.03"], "after": [], "priority": 100, "unit": null, "labels": ["continuity"]} -->

**Implementation scope:** Let qualification continue across a finalized action instead of starting from nothing. When a case closes for an action (for example a commit), a successor case for the next change can adopt the predecessor's selected results whose captured inputs still match the successor's candidate under the same frozen policy, so only gates affected by later edits need new work. Adoption is explicit and visible: `begin --successor-of` (or an equivalent option) adopts by default, reports each gate as adopted, stale or missing with the reason, and links each adopted selection to the original result, candidate and case without copying or relabeling it.

**Acceptance criteria:** An adopted result keeps its original provenance, epoch history and evidence references, and stays current only while its own captured inputs match, exactly as within one case. Nothing is adopted across a policy revision unless that revision is reconciled with the existing explicit refresh and scope-decision rules. Results that were reset, withdrawn, unavailable, superseded or observed-unqualified are never adopted. The predecessor case, its receipts and its action uses are unchanged, and a successor never makes the predecessor's action count twice. Evidence behind adopted selections is held by the successor for retention.

**Verification and completion evidence:** Test a commit followed by an integration-only edit (unit adopted, integration missing), an exact revert, an unchanged follow-up, a policy revision between cases, reset and withdrawn predecessor results, adoption through the Python API and batch protocol, and history/explanations showing the origin of every adopted selection.

**Dependencies and boundaries:** Builds on selective invalidation (06.05), successor cases (07.05) and action finalization (11.03). Evidence is good until it is shown not to be: adoption must never extend validity beyond matching inputs, and it is not a historical-pass search.

**Design references:** [lifecycle](doc/lifecycle.md); [invalidation](doc/invalidation.md); [cases](doc/cases.md); [reset](doc/reset.md).

<a id="todo-23-03"></a>

- [x] **23.03 — Follow a repository-tracked catalogue through explicit policy refresh**

<!-- task: {"requires": ["01.04", "01.05", "07.05"], "after": [], "priority": 100, "unit": null, "labels": ["continuity"]} -->

**Implementation scope:** Support the common layout where gate definitions and rules (`GATES.md`, `ledgislate.toml`) are tracked in the repository while evidence stays in the external state root. A state root may name a repository-relative catalogue to follow; `status` and `check` report when the tracked catalogue differs from a case's frozen policy and show the exact changed obligations, and the existing `policy refresh` applies them. Results are never reset merely because a commit happened or because unrelated catalogue text changed.

**Acceptance criteria:** Reading a tracked catalogue executes no project code and never changes a case's frozen policy implicitly. A branch that narrows obligations (removes or weakens gates) cannot take effect without the existing explicit, named scope decision, and repository-provided settings cannot raise user security or resource ceilings. Presentation-only changes do not invalidate results; semantic changes stale exactly the affected contracts. Which catalogue revision each case uses stays recorded and visible.

**Verification and completion evidence:** Test a tracked catalogue edited on a branch (semantic, narrowing and presentation-only), status reporting of pending policy changes, refresh with and without scope decisions, a catalogue missing at the checked-out revision, and confirmation that no result is reset by a commit alone.

**Dependencies and boundaries:** Builds on policy revisions (01.04), settings precedence (01.05) and CLI policy refresh (07.05). Keeps policy and evidence separate; it does not move evidence into the repository.

**Design references:** [configuration](doc/configuration.md); [policy-revisions](doc/policy-revisions.md); [catalogue-authoring](doc/catalogue-authoring.md); [security](doc/security.md).

## 24 — Tasks

<a id="todo-24-01"></a>

- [x] **24.01 — Declare per-gate path exclusions with reasons**

<!-- task: {"requires": ["06.01", "06.04", "06.06"], "after": [], "priority": 100, "unit": null, "labels": ["gate-inputs"]} -->

**Implementation scope:** Let each gate state, in its own input declaration, path patterns that do not affect it: whole directories and gitignore-like patterns, with a written reason, in addition to the named input sets and the global `coverage.irrelevant` list. For example a unit-test gate can declare that `docs/**` and `*.md` never affect it while the diff-review gate still covers them.

**Acceptance criteria:** Per-gate exclusions use the existing deterministic selector grammar, are part of the gate's frozen contract (so changing them is a policy revision), and never remove a global input or a path another rule declares as an input of that gate. `impact`, `rules test` and status explanations name the exact per-gate rule and reason that excluded a path. Unclassified paths keep the conservative unknown-change fallback.

**Verification and completion evidence:** Test directory and pattern exclusions, interaction with global inputs and shared sets, overlapping include/exclude, rule fixtures through `rules test`, explanations, and a policy refresh that adds or removes an exclusion.

**Dependencies and boundaries:** Builds on the selector grammar (06.01), coverage and global inputs (06.04) and impact explanations (06.06).

**Design references:** [rule-language](doc/rule-language.md); [invalidation](doc/invalidation.md); [configuration](doc/configuration.md).

<a id="todo-24-02"></a>

- [x] **24.02 — Ignore whitespace- or comment-only changes per gate through versioned normalizers**

<!-- task: {"requires": ["24.01", "06.03", "06.04"], "after": [], "priority": 100, "unit": null, "labels": ["gate-inputs"]} -->

**Implementation scope:** Let a gate opt in, per path pattern, to content normalizers so that changes which cannot affect it do not stale it, for example trailing whitespace and line endings, or comments only. A normalizer computes a normalized identity of a file that the gate's input projection uses in place of the raw content identity. Start with line-ending/trailing-whitespace normalization and Python comment removal through the standard tokenizer; leave other languages to later, explicitly registered normalizers.

**Acceptance criteria:** Normalization is opt-in per gate and per pattern, never global. Each normalizer has a versioned identity that is part of the gate's frozen contract, so adding, removing or upgrading one is a policy revision. Normalizers are conservative: a file that fails to parse, changes encoding, or changes anything the normalizer does not provably ignore counts as changed. Semantically significant comment-like content (docstrings, pragmas such as `# type: ignore` and `# noqa`, encoding declarations, shebangs, doctests) is not treated as a comment. Raw identities stay recorded, and `impact` explains "changed only in ignored content" with the normalizer named.

**Verification and completion evidence:** Test whitespace-only and comment-only edits, docstring, pragma, shebang and encoding-line edits (all changed), parse failures, mixed edits, binary files, an exact revert, normalizer upgrades as policy revisions, and explanations.

**Dependencies and boundaries:** Builds on input projections (06.03), coverage (06.04) and impact explanations (06.06); per-gate exclusions (24.01) are the simpler mechanism and come first. Normalizers run in-process as reviewed product code; no project-supplied normalizer code is loaded.

**Design references:** [rule-language](doc/rule-language.md); [invalidation](doc/invalidation.md); [security](doc/security.md).

## 25 — Tasks

<a id="todo-25-01"></a>

- [x] **25.01 — Keep stored evidence within an aggregate size budget**

<!-- task: {"requires": ["16.01", "16.02", "16.03", "16.04", "16.05", "16.06"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-budget"]} -->

**Implementation scope:** Add an aggregate evidence size budget (for example `max_bytes`) to retention configuration. `maintenance plan` proposes stages to bring stored evidence within the budget: lossless packing first, then configured lossy derivatives, then payload deletion, oldest eligible evidence first, within the existing classes, stages, holds and clocks.

**Acceptance criteria:** The budget never deletes or degrades held evidence: open cases, current required selections, staged requests, prepared or unresolved actions, adopted selections and explicit pins. When the budget cannot be met without doing so, the plan reports the shortfall and what holds it rather than deleting live evidence. Budget-driven stages produce the same tombstones, derivation records and receipts as age-driven ones, and a budget change is a captured retention policy revision.

**Verification and completion evidence:** Test stores below, at and above budget, eviction order, a budget unreachable because of holds, shared objects referenced by several captures, interaction with age-based stages, and plan/apply revalidation when evidence or holds change in between.

**Dependencies and boundaries:** Builds on retention classes and clocks (16.01), live references and holds (16.02), packing (16.03), derivatives (16.04), deletion (16.05) and race-safe maintenance (16.06).

**Design references:** [retention](doc/retention.md); [configuration](doc/configuration.md); [operations](doc/operations.md).

<a id="todo-25-02"></a>

- [x] **25.02 — Cull old evidence automatically as new evidence arrives (opt-in)**

<!-- task: {"requires": ["25.01", "16.06"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-budget"]} -->

**Implementation scope:** Let configuration opt in to automatic maintenance when new evidence arrives: after a capture or a published request takes the store over its budget, Ledgislate plans and applies the due budget stages as a separate request, so old recorded evidence is culled as new evidence flows in without a resident scheduler.

**Acceptance criteria:** Automatic maintenance is off unless configured, never runs during reads, hooks' read paths or previews, never holds the writer lock across capture or packing work, and never delays or fails the operation that triggered it; a failed or interrupted run leaves recoverable state and is reported, not hidden. Each automatic run publishes the same receipts as an explicit `maintenance apply` and is visible in status and history.

**Verification and completion evidence:** Test captures that cross the budget with and without the option, concurrent writers during automatic maintenance, process death mid-run followed by recovery, a budget unreachable because of holds, and output that reports what was culled.

**Dependencies and boundaries:** Builds on the budget planner (25.01) and race-safe maintenance (16.06).

**Design references:** [retention](doc/retention.md); [operations](doc/operations.md); [configuration](doc/configuration.md).

## Sequence continuity — Qualification continuity across commits and repository-tracked policy

<!-- sequence: {"items": ["23.01", "23.02", "23.03"]} -->

Let qualification survive a commit: evidence stays good until it is shown not to be. People and agents can withdraw evidence explicitly, a successor case adopts results whose inputs still match, and a catalogue tracked in the repository is followed only through explicit, auditable policy refresh.

## Sequence gate-inputs — Per-gate exclusions and content normalizers

<!-- sequence: {"items": ["24.01", "24.02"]} -->

Let each gate say what cannot affect it: per-gate path exclusions with reasons first, then opt-in, versioned normalizers that ignore whitespace- or comment-only changes conservatively.

## Sequence evidence-budget — Bounded evidence storage

<!-- sequence: {"items": ["25.01", "25.02"]} -->

Bound the space evidence uses: a configured aggregate budget drives the existing retention stages without touching held evidence, optionally applied automatically as new evidence arrives.

## 26 — Tasks

<a id="todo-26-01"></a>

- [x] **26.01 — Follow repository-tracked input rules through explicit policy refresh**

<!-- task: {"requires": ["06.04", "06.05", "24.01", "23.03"], "after": [], "priority": 100, "unit": null, "labels": ["tracked-policy"]} -->

**Implementation scope:** Let the input rules that decide invalidation (`[inputs]`, `[input_sets.*]`, `[[coverage.irrelevant]]` and the unknown-change fallback) be tracked in the repository beside the catalogue, so the team reviews and versions them with the code they classify. The state root's `ledgislate.toml` may name a repository-relative rules file to follow, read like the tracked catalogue (23.03): from each case's captured candidate by recorded blob identity, frozen into the case's policy, reported by `status` and `check` when it differs, and applied only through `policy refresh`. Machine-local settings stay in the state root: retention and evidence budgets, size and resource ceilings, execution environment whitelists and presentation preferences. A tracked rules file that contains any of them is refused, not partly read.

**Acceptance criteria:** Tracked rules take effect the way a tracked catalogue does: each case keeps the rules frozen into it, so every comparison between its candidates is classified under one rule set, and a rules change in the repository applies at an explicit `policy refresh` that records it. A rules change that removes inputs, adds irrelevant paths or relaxes the unknown-change fallback is a narrowing and needs the existing named scope decision; broadening rules stale exactly the affected gates. This keeps narrowing visible in history, including rules arriving through a merge or rebase; it is a record for good-faith actors, not an enforcement boundary. Rules in the state root and in the repository are not silently merged: configuration names one source, and which source and blob each case uses stays recorded and visible. Reading the file executes no project code, and a repository still cannot raise any limit.

**Verification and completion evidence:** Test a rules change committed on a branch (reported as pending until refresh, then recorded with its source blob), a rules change arriving through a merge, broadening and narrowing rule edits with and without scope decisions, a rules file missing or invalid at the checked-out revision, a tracked file containing a machine-local setting (refused), a commit alone resetting nothing, successor adoption under unchanged rules, and status output naming the rules source.

**Dependencies and boundaries:** Builds on coverage and global inputs (06.04), selective invalidation (06.05), per-gate exclusions (24.01) and the tracked catalogue (23.03), whose reading, freezing and refresh path it reuses. Completes the 23.03 scope, which named tracked rules but delivered only the catalogue. Applying rule changes automatically at `refresh`, for rules and catalogue alike, is a possible later option and outside this task. Update the configuration and security documents, which currently say a repository `ledgislate.toml` is never read.

**Design references:** [configuration](doc/configuration.md); [rule-language](doc/rule-language.md); [invalidation](doc/invalidation.md); [policy-revisions](doc/policy-revisions.md); [security](doc/security.md).

## Sequence tracked-policy — Repository-tracked qualification policy

<!-- sequence: {"items": ["26.01"]} -->

Track the policy that judges a change beside the code, without letting a change judge itself: repository input rules are frozen per case and applied only through explicit policy refresh, while machine-local limits stay in the state root.

## 27 — Tasks

<a id="todo-27-01"></a>

- [x] **27.01 — Expose configurable capture size limits through the CLI**

<!-- task: {"requires": ["04.01", "04.02", "04.03"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-scale"]} -->

**Implementation scope:** Let operators raise or lower the size limit for ordinary file, directory and standard-input capture through the CLI and configuration. Capture currently applies a fixed 1 GiB limit (`storage.evidence.DEFAULT_LIMIT`), also as the aggregate directory limit, and the CLI forwards no override even though the storage API accepts one. Add an explicit per-command option (for example `--max-bytes`) and a state-root setting, resolved under a built-in user ceiling that no repository or lower layer can exceed, and report the limit in force.

**Acceptance criteria:** Large captures stay streamed and complete: the bytes are hashed while written, never buffered whole. Exceeding the limit in force refuses the capture with a clear message naming the limit and its source, removes temporary storage, and publishes no record; truncated material never becomes complete evidence. An interrupted capture leaves nothing that counts as evidence and is cleaned up or reported by recovery. A permitted capture larger than 1 GiB works through the ordinary CLI.

**Verification and completion evidence:** Test the option and setting with small configured limits (at, just below and just above), the aggregate directory limit, a ceiling refusal, temporary storage removed after refusal, process death mid-capture followed by recovery, and one real capture larger than 1 GiB run where disk space allows (recorded as a limitation where it does not).

**Dependencies and boundaries:** Builds on streamed file evidence (04.01), directory manifests (04.02) and staged-object lifetimes (04.03). Changes no retention policy.

**Design references:** [evidence-capture](doc/evidence-capture.md); [configuration](doc/configuration.md); [security](doc/security.md).

<a id="todo-27-02"></a>

- [x] **27.02 — Check the evidence budget without reading or compressing payloads**

<!-- task: {"requires": ["25.01", "25.02", "16.03"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-scale"]} -->

**Implementation scope:** Separate size accounting from compression planning. Today `storage.representations.storage_facts()` reads every loose object and compresses it at zlib level 9 to estimate packed size, and automatic maintenance builds that full plan after every publication, even when the store is far below budget. Decide whether the store is over its budget from representation sizes and metadata alone (loose object sizes from file metadata, packed sizes from locators), optionally kept in an index maintained at publication, and build a reclamation plan only when the store is over budget.

**Acceptance criteria:** A below-budget check, explicit or automatic, performs no payload read and no compression. The accounted total equals the bytes the existing planner counts, including deduplicated objects shared by several captures counted once. An index, if used, is derived data: it is verified or rebuilt from the objects themselves, and a missing or stale index never makes the store look smaller than it is. Ordinary evidence writes never re-read or recompress the existing collection.

**Verification and completion evidence:** Test below, at and above budget with read and compression sentinels proving no payload access below budget, shared objects, packed and loose mixtures, a damaged or missing index, and automatic maintenance after many small writes.

**Dependencies and boundaries:** Builds on the aggregate budget (25.01), automatic maintenance (25.02) and packing (16.03). Planning when over budget is 27.03; streaming is 27.04.

**Design references:** [retention](doc/retention.md); [storage-and-recovery](doc/storage-and-recovery.md); [operations](doc/operations.md).

<a id="todo-27-03"></a>

- [x] **27.03 — Plan budget reclamation incrementally, stopping once the shortfall is covered**

<!-- task: {"requires": ["27.02", "16.02", "16.06"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-scale"]} -->

**Implementation scope:** When the store is over budget, evaluate eligible reclamation candidates incrementally, oldest eligible first within the existing classes, stages, holds and clocks, and stop as soon as the planned steps cover the shortfall. Estimate packing savings per candidate only as candidates are considered, rather than compressing the whole collection up front.

**Acceptance criteria:** The plan reaches the budget with the same eligibility, order and holds as the full planner, and never degrades held evidence: open cases, current required selections, staged requests, prepared or unresolved actions, adopted selections and pins. When the budget cannot be met, the plan reports the shortfall and what holds it. Apply still revalidates under the writer lock, refuses a plan made under another budget, and an interrupted apply resumes without duplicate receipts or lost qualifying evidence.

**Verification and completion evidence:** Test a large store with a small shortfall (only the needed candidates are examined, shown by counting reads), an unreachable budget because of holds, shared objects referenced by several captures, concurrent writers between plan and apply, and process death mid-apply followed by recovery.

**Dependencies and boundaries:** Builds on cheap size accounting (27.02), the budget planner (25.01), holds (16.02) and race-safe maintenance (16.06).

**Design references:** [retention](doc/retention.md); [operations](doc/operations.md).

<a id="todo-27-04"></a>

- [x] **27.04 — Pack and verify large objects with bounded memory**

<!-- task: {"requires": ["16.03", "16.06", "17.01"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-scale"]} -->

**Implementation scope:** Make compression, packing, unpacking and verification stream with bounded working memory. Object reads currently return whole payloads, so packing or verifying a multi-gigabyte report needs that much memory. Add streaming read, hash, compress and verify paths, and use them in packing, integrity checks, export and maintenance.

**Acceptance criteria:** Working memory for planning, packing and verifying an object is bounded by a fixed buffer size, independent of the object's size. Packed members keep their existing format and identities, so earlier packs stay readable. Verified publication is unchanged: a pack member is complete and its bytes rehashed before its locator is published, and a failure leaves the loose object intact.

**Verification and completion evidence:** Measure peak memory (for example through `resource` in a subprocess) while packing and verifying objects much larger than the buffer, compare it against a small fixed bound, round-trip earlier packs, inject failures mid-pack and mid-verify, and run the existing packing, integrity and maintenance regressions.

**Dependencies and boundaries:** Builds on packing (16.03), integrity checking (17.01) and race-safe maintenance (16.06). Independent of 27.02 and 27.03.

**Design references:** [retention](doc/retention.md); [storage-and-recovery](doc/storage-and-recovery.md); [archive-verification](doc/archive-verification.md).

<a id="todo-27-05"></a>

- [x] **27.05 — Design a retention-aware workflow for development evidence and imports**

<!-- task: {"requires": ["04.05", "05.01", "10.04", "10.05", "16.01", "16.02", "17.03"], "after": [], "priority": 100, "unit": null, "test_guidance": {"run_tests": "not_needed", "new_tests": "not_needed", "rationale": "Design document and worked example; implementation and tests are 27.06."}, "labels": ["evidence-scale"]} -->

**Implementation scope:** Design a supported, retention-aware workflow for development evidence and historical imports, built on existing cases rather than a parallel record system, and record the decisions. The current `tools/evidence_store.py` helper publishes records outside any case, so they are never reclaimed; a budgeted store cannot use that workflow. Work out how a run's evidence is held by a case in an explicit non-Git context, how a build or source identity becomes its candidate, how evidence is attached without an acceptance claim (for example an evidence-only profile whose gates are slots), and how imports keep `imported_report` provenance. Identify the gaps that need product changes, such as assigning a retention class per capture so compact summaries and bulky disposable captures age separately.

**Acceptance criteria:** A design document names, for each need, the existing mechanism or the exact gap: task/run identity, source/build identity, commands, outcomes and original provenance; explicit active and closed lifetimes, protecting unresolved failures and required baselines; honest historical imports that invent no execution or qualification; separate retention for summaries and bulky captures; stable references and clear availability after compression or deletion; retryable imports without duplicate records. It requires no Git commit wrapper and no invented acceptance claim, and states which storage counts against the budget and which does not (source copies, metadata, backups, temporary storage).

**Verification and completion evidence:** Documentation review; a worked example of the proposed commands against a real state root, recording what works today and what fails.

**Dependencies and boundaries:** Builds on provenance classes (04.05), cases (05.01), structured report import (10.04, 10.05), retention classes and holds (16.01, 16.02) and portable import (17.03). Implementation is 27.06.

**Design references:** [retention](doc/retention.md); [evidence](doc/evidence.md); [execution-reports](doc/execution-reports.md); [cases](doc/cases.md); [evidence-history](doc/evidence-history.md).

<a id="todo-27-06"></a>

- [x] **27.06 — Record development evidence and imports in reclaimable cases**

<!-- task: {"requires": ["27.05", "27.02", "27.03", "21.01"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-scale"]} -->

**Implementation scope:** Implement the workflow designed in 27.05: close its product gaps (per-gate retention classes for summaries and bulky captures; a `close --reason` command with a recorded closure time that retention ages from, holding unresolved failures; request lookup before capture so a retried `record`, `done` or `stage` stores no second capture; a documented single-file identity candidate for historical imports), document the CLI and API steps, and provide a reusable helper built on those mechanisms. Move Ledgislate's own `tools/evidence_store.py` onto it so the project's development evidence becomes reclaimable, and reclassify existing helper records explicitly rather than rewriting them.

**Acceptance criteria:** Every need in 27.05 is met by documented commands. Imported evidence keeps `imported_report` provenance and never becomes a fresh execution or qualification. Closed imported evidence is reclaimable under the configured classes and budget, while active cases, pinned baselines, unresolved failures and evidence shared with live cases stay protected. References stay stable, and status reports availability after compression or policy deletion. An import interrupted at any point resumes without duplicate records.

**Verification and completion evidence:** Test a development run recorded and closed, a historical import, separate aging of summaries and bulky captures, reclamation of closed imports with active, pinned and shared evidence protected, budget shortfall reporting when protected evidence prevents reclamation, process death during an import followed by retry, and the migrated self-hosted store.

**Dependencies and boundaries:** Builds on the design (27.05), cheap accounting and incremental planning (27.02, 27.03) and self-hosted evidence (21.01).

**Design references:** [run-evidence](doc/run-evidence.md); [retention](doc/retention.md); [evidence-history](doc/evidence-history.md); [cases](doc/cases.md); [tools/README](tools/README.md).

## Sequence evidence-scale — Evidence at budget scale

<!-- sequence: {"items": ["27.01", "27.02", "27.03", "27.04", "27.05", "27.06"]} -->

Make a budgeted store practical for large evidence: configurable capture limits, budget checks that read no payloads, incremental reclamation planning, bounded-memory packing, and a retention-aware workflow for development evidence and historical imports built on cases.

## 28 — Tasks

<a id="todo-28-01"></a>

- [x] **28.01 — Never sweep a live pack as an orphan**

<!-- task: {"requires": ["27.04", "16.03", "16.05", "16.06"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-scale-fixes"]} -->

**Implementation scope:** Correct 27.04's packing so orphan cleanup can never delete a live pack. `sweep_orphan_packs()` reads locators and intents before taking the writer lock, and since 27.04 a pack is written before its intent, so a concurrent sweep can mistake an in-progress pack for an orphan and delete it after its locators were published and its loose originals removed (reproduced in review: packing succeeded, originals gone, cleanup deleted the pack, verification reported missing evidence). Record ownership before the pack's first byte (an intent in a `writing` phase), and have the sweeper re-read locators and intents under the writer lock immediately before each unlink.

**Acceptance criteria:** A pack named by an intent in any phase, or by any current locator, is never swept. The sweeper's decision is made from state read under the writer lock. Recovery rolls back a `writing` intent while every loose original is present and keeps its existing finish/rollback rules for later phases. Compression and verification still stream outside the writer lock with bounded memory, and the pack format is unchanged.

**Verification and completion evidence:** Test the reviewed interleaving with real storage operations (a sweep that snapshots before a concurrent pack publishes, then acquires the lock): no evidence is lost and verification stays clean. Test process death in the `writing` phase followed by recovery, an orphan pack (no intent, no locator) still swept, and rerun the packing, deletion and maintenance fault-matrix cases.

**Dependencies and boundaries:** Corrects 27.04; builds on packing (16.03), deletion (16.05) and race-safe maintenance (16.06).

**Design references:** [retention](doc/retention.md); [storage-and-recovery](doc/storage-and-recovery.md).

<a id="todo-28-02"></a>

- [x] **28.02 — Resolve unresolved failures by recorded closure order**

<!-- task: {"requires": ["27.06", "05.01", "16.02"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-scale-fixes"]} -->

**Implementation scope:** Correct 27.06 so an earlier passing run can never release a later failure's hold. `_unresolved()` accepts another same-context case whose closure timestamp is greater than or equal to the failed case's, and closure times have whole-second precision, so a pass closed earlier within the same second releases the hold (reproduced in review through the CLI: the failure stayed recorded as unresolved but its captures became deletable). Record a strict closure order for `close` (for example a close sequence assigned inside the publishing transaction under the writer lock) and resolve a failure only by a case closed after it in that order.

**Acceptance criteria:** Resolution depends on recorded ordering, not timestamps: a pass closed earlier never resolves a later failure, and a pass closed later resolves it even within the same second. Cases closed by action finalization follow a documented, conservative rule. Existing closures without the new ordering stay readable and are treated conservatively.

**Verification and completion evidence:** Test a pass then a failure closed in the same second (the hold remains), a failure then a pass in the same second (the hold is released), different seconds in both orders, a finalized case, and the reviewed CLI probe.

**Dependencies and boundaries:** Corrects 27.06; builds on cases (05.01) and live references and holds (16.02).

**Design references:** [run-evidence](doc/run-evidence.md); [retention](doc/retention.md).

<a id="todo-28-03"></a>

- [x] **28.03 — Keep every retention class a capture carries**

<!-- task: {"requires": ["27.06", "16.01", "16.02"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-scale-fixes"]} -->

**Implementation scope:** Correct 27.06 so combining retention classes never discards stronger protection. `_case_captures()` collapses different classes on one capture within one case to `default` or `failing`, so a capture referenced by both a non-deleting `summary` gate and a deleting `bulky` gate can become deletable. Keep every applicable class as its own reference and let the existing least-lossy rule decide across all of them.

**Acceptance criteria:** Every class that applies to a capture, from every result citing it in every case, is evaluated; the least lossy due stage wins and the conflict is reported as before. No class is assumed to be the strongest protection.

**Verification and completion evidence:** Test one capture shared between differently classified gates within one case, including a non-deleting `summary` and a deleting `default`; the same across two cases; a failing and a passing citation; and a maintenance plan and apply that keep the protected capture.

**Dependencies and boundaries:** Corrects 27.06; builds on retention classes (16.01) and live references (16.02).

**Design references:** [retention](doc/retention.md); [run-evidence](doc/run-evidence.md).

<a id="todo-28-04"></a>

- [x] **28.04 — Report budget plans as true upper bounds, including compression expansion**

<!-- task: {"requires": ["27.03", "27.02", "16.03"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-scale-fixes"]} -->

**Implementation scope:** Correct 27.03 so incremental budget planning never reports "met" when applying the plan would exceed the budget. The planner stops estimating age-due packs once its running total reaches the budget and counts the rest at their stored size, but compression can expand incompressible objects (reproduced in review: two 100-byte objects compressing to 12 and 108 bytes, a 112-byte budget, the plan reporting 112/met and the applied packing storing 120 bytes). Count unestimated transformations at a conservative bound (zlib's worst-case expansion) and never choose a budget pack that does not save space.

**Acceptance criteria:** Every reported post-plan figure is a true upper bound of what applying the plan stores, and `met` is reported only when that bound is within the budget; otherwise the shortfall is explicit. Planning stays incremental and bounded in memory, with no whole-store recompression. The apply receipt also reports the bytes actually stored afterwards.

**Verification and completion evidence:** Test the reviewed expansion example, incompressible and compressible mixtures, a budget met only after estimating more age-due packs, equivalence of steps with a planner knowing every saving where packing saves space, and an apply whose receipt reports actual usage.

**Dependencies and boundaries:** Corrects 27.03; builds on cheap accounting (27.02) and packing (16.03).

**Design references:** [retention](doc/retention.md).

<a id="todo-28-05"></a>

- [x] **28.05 — Resume an interrupted legacy adoption with its original request**

<!-- task: {"requires": ["27.06", "09.02", "09.04", "21.01"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-scale-fixes"]} -->

**Implementation scope:** Correct 27.06's legacy adoption in `tools/evidence_store.py` so an interrupted adoption retries with the exact original request. Adoption rebuilds the batch's `expected` revision from current state, so when the batch has published but the process stops before `close`, the retry sends a different body under the same request ID and conflicts. Recognize an adoption that already published (or rebuild its exact original request), replay it, and continue to closure.

**Acceptance criteria:** An adoption interrupted at any point (after begin, after the batch publishes, after close) resumes to one closed case per record with no duplicate results, captures or cases, and repeating a completed adoption replays.

**Verification and completion evidence:** Test an interruption specifically between successful batch publication and closure, plus interruptions after begin and after close, each followed by a retry.

**Dependencies and boundaries:** Corrects 27.06; builds on batch requests and retry receipts (09.02, 09.04) and self-hosted evidence (21.01).

**Design references:** [run-evidence](doc/run-evidence.md); [tools/README](tools/README.md).

## Sequence evidence-scale-fixes — Evidence at budget scale: review corrections

<!-- sequence: {"items": ["28.01", "28.02", "28.03", "28.04", "28.05"]} -->

Correct defects a pre-adoption review found in the evidence-scale work before real evidence is migrated or automatic retention is enabled: a pack-sweep race that can lose evidence, failure holds released by an earlier pass, retention classes collapsed to weaker protection, budget plans that ignore compression expansion, and a legacy adoption that cannot resume after publishing.

## 29 — Tasks

<a id="todo-29-01"></a>

- [x] **29.01 — Retry an interrupted capture without a leftover temporary blocking it**

<!-- task: {"requires": ["27.06", "27.01", "04.01", "10.02"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-retry-fixes"]} -->

**Implementation scope:** Correct 27.06's deterministic capture IDs so an interrupted capture never blocks its exact retry. `_store` in `storage/evidence.py` streams into `objects/sha256/.tmp-<capture>` with `O_EXCL`, and since capture IDs derive from request IDs, a retry reuses that name: a process killed mid-stream leaves the file, and the retry fails with "cannot create staging file: File exists" until `reclaim` removes it after its one-hour grace. `storage/execution.py` uses the same pattern (`.tmp-execution-<capture>-<stream>` and its metadata file). A killed `run` is never repeated (its claim is published before the process starts, so a retry is refused by design), so there the leftover blocks nothing, but the stale-temporary sweep in `storage/lifetimes.py` matches only `.tmp-cap_`, so an abandoned execution temporary is never removed. Give each attempt its own temporary name (the capture ID plus a per-attempt nonce): the capture record stays the commit point, identical bytes still link to the shared object, and different bytes under the same request ID still conflict at the record. Extend the sweep to every capture temporary prefix, keeping its grace period, and never remove a temporary a live attempt still holds, however long its input stays silent.

**Acceptance criteria:** A file, directory, message or standard-input capture killed mid-stream can be retried immediately with the same request ID and succeeds with exactly one capture record and the original result; a retry with different bytes still conflicts; abandoned capture and execution-output temporaries are swept after the grace period and a live one never is.

**Verification and completion evidence:** Kill a real CLI capture (`done` with a message, file, directory and standard input) in a subprocess while its temporary exists, retry at once, and assert one record, no conflict and a replayed result; show the retry fails on the previous code. Test the sweep for both prefixes, inside and beyond the grace period, including live silent attempts.

**Dependencies and boundaries:** Corrects 27.06 (deterministic capture IDs) and 27.01 (stale-temporary sweep); builds on streamed capture (04.01) and execution output capture (10.02). No store format change.

**Design references:** [run-evidence](doc/run-evidence.md#retries-and-interruptions); [retention](doc/retention.md).

<a id="todo-29-02"></a>

- [x] **29.02 — Never replay a self-hosted run recorded with a different outcome**

<!-- task: {"requires": ["27.06", "21.01"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-retry-fixes"]} -->

**Implementation scope:** Correct 27.06's self-hosting helper so `tools/evidence_store.py record` never silently reuses an earlier outcome. `record_run` derives the run (and so its case and request IDs) from the task, origin, source and content digest only; recording identical content again with a different `--outcome` or note finds the earlier closed case and returns it as a replay, dropping the new assertion. Derive the run from everything it asserts (outcome and note included) so a different assertion is a different run, and accept an explicit `--run ID` for callers that manage their own run identities. A case found under the pre-change derivation replays only when its recorded summary asserts exactly the request (outcome and note included); otherwise it is left alone and the request records a new run, so it is never returned for a different assertion.

**Acceptance criteria:** Recording identical content with a changed outcome or note records a new run whose result carries the new outcome; repeating an identical record replays, including one recorded before this change; an explicit `--run` reuses or conflicts by that identity alone; no path reports a replay whose outcome differs from the request.

**Verification and completion evidence:** Reproduce the reviewed defect (passed, then failed, same file) and show it fails on the previous code; test replay of an identical record, a pre-change record, explicit `--run` reuse and conflict, and interruption before close with a changed outcome.

**Dependencies and boundaries:** Corrects 27.06; builds on self-hosted evidence (21.01). Helper only; `tools/README.md` and run-evidence document the identity rule, and recommend explicit run identities to other adopters rather than content-derived ones.

**Design references:** [run-evidence](doc/run-evidence.md#the-self-hosting-helper); [tools/README](tools/README.md).

<a id="todo-29-03"></a>

- [x] **29.03 — Report an over-budget store after writes and in status**

<!-- task: {"requires": ["25.01", "25.02", "27.02"], "after": [], "priority": 100, "unit": null, "labels": ["evidence-retry-fixes"]} -->

**Implementation scope:** Tell the client when the store is over its `[retention] max_bytes` budget. Today a write that crosses the budget reports nothing unless automatic maintenance (25.02) is on, and even then human mode reports only when maintenance deleted or packed something, and `--json` reports nothing on success; `status` shows no budget at all. A store that is over budget, or that held evidence keeps permanently short, goes unnoticed until someone runs `maintenance plan`. After any write that published or staged evidence, compare the stored total against the budget using the metadata-only accounting of 27.02 (no payload reads, no compression estimates) and report when it is over: a one-line stderr warning in human mode naming the stored bytes, the budget and the command to inspect it, and an additive `budget` member in the `--json` envelope. With automatic maintenance, report its outcome instead, including a remaining shortfall and its holds even when nothing could be reclaimed. Add a `budget` field to `status` (stored bytes, limit, below/at/over, and the latest automatic run's status when configured). Reporting never changes a command's outcome or exit status, and the budget stays a retention target, never a write refusal.

**Acceptance criteria:** A write that leaves the store over budget reports it in human and JSON modes with or without automatic maintenance; a write within budget reports nothing new; an automatic run that leaves a shortfall reports it, with what holds the rest, even when it reclaimed nothing; `status` shows the budget whenever `max_bytes` is configured; the check reads and compresses no payloads; outcomes and exit codes are unchanged.

**Verification and completion evidence:** CLI tests across below/at/over, with and without automatic maintenance, in human and `--json` modes, including a pinned store that can never meet its budget; payload-read and compression sentinels (as in test_budget_accounting) show the check is metadata-only; existing output tests still pass apart from the additive fields.

**Dependencies and boundaries:** Builds on the aggregate budget (25.01), automatic maintenance (25.02) and metadata-only accounting (27.02). Disk exhaustion remains a separate storage failure; no new refusal is added.

**Design references:** [retention](doc/retention.md); [run-evidence](doc/run-evidence.md#budget-scope).

## Sequence evidence-retry-fixes — Evidence retries and budget feedback: review corrections

<!-- sequence: {"items": ["29.01", "29.02", "29.03"]} -->

Correct retry defects a Plymux adoption review found after the evidence-scale fixes, an interrupted capture whose leftover temporary blocks its exact retry and a self-hosting helper that replays an earlier outcome for identical content recorded with a different one, and report an over-budget store to the client, which currently learns of it only from maintenance plan.

## 30 — Tasks

<a id="todo-30-01"></a>

- [x] **30.01 — Build retention proposals and budget checks in linear time**

<!-- task: {"requires": ["29.03", "16.02", "27.02"], "after": [], "priority": 100, "unit": null, "labels": ["performance-quick-fixes"]} -->

**Implementation scope:** `domain.holds.propose` lists each object's derivatives by scanning every attachment once per object (`derivatives` in its row loop), so a proposal over N objects does N² comparisons even with no derivatives: the 2026-10-26 audit measured 593 ms at 5,000 objects, 90% in that generator. Since 29.03 every write and `status` with `max_bytes` set pays this through `budget_check`, even far below budget. Build an original→derivatives map once per proposal. Make the below-budget check cheaper still: it needs only the stored total of referenced objects, so compute it without building holds, classes and due stages for every object, or keep that total in a generation-bound accounting summary that capture, pack and delete maintain and `maintenance plan` reconciles.

**Acceptance criteria:** A proposal's work is linear in objects plus attachments; a below-budget write or `status` no longer builds a full proposal (or reads only a bounded summary); every proposal, budget figure and plan is identical to the current implementation's, including shared objects, derivatives, holds, leases and missing payloads.

**Verification and completion evidence:** Deterministic comparison counts (or a counting oracle) at 100/1,000/5,000 objects showing linear growth; equality with the current `propose` over randomized stores including derivatives; the 29.03 budget-reporting tests and payload/compression sentinels unchanged; a negative control showing the quadratic count on the previous code.

**Dependencies and boundaries:** Corrects 29.03's cost; builds on live references and holds (16.02) and metadata-only accounting (27.02). No change to what is held, reclaimed or reported.

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [retention](doc/retention.md).

<a id="todo-30-02"></a>

- [x] **30.02 — Project all gates from one shared candidate context**

<!-- task: {"requires": ["06.03", "18.02", "24.02"], "after": [], "priority": 100, "unit": null, "labels": ["performance-quick-fixes"]} -->

**Implementation scope:** `services.invalidation.gate_projections` calls `fingerprints.project` per gate and reads `candidate.content_id` on each iteration; `Inventory.content_id` canonicalizes and hashes the whole inventory every time, so G gates over P paths cost G full inventory digests (audit: 100 gates × 5,000 paths, candidate mode, 1.018 s versus 19.4 ms with the digest computed once). Declared-mode sets and unknown paths are also recomputed per gate (201,000 `Selector.matches` calls at 100 gates × 1,000 paths). The tested `SetIndex`/`project_indexed`/`ProjectionCache` helpers have no production caller. Compute an immutable projection context once per admitted candidate and policy (exact digest, path map, named-set membership, unknown paths, normalized identities) and project every gate from it, extending the existing indexed helpers rather than adding a second implementation. Retain the inventory digest on the immutable value (computed once). Any cache must be keyed by the exact admitted policy, set definitions and index completeness, never a mutable path.

**Acceptance criteria:** Projection output is identical to the reference `project` for every gate, mode, exclusion, unknown path, global input and normalizer; inventory digest work is once per candidate, and set membership once per candidate and policy, independent of gate count; the production service, not only the helpers, has work-count tests.

**Verification and completion evidence:** End-to-end service work-count tests (digest and selector-match counts) across gate and path counts with the full reference oracle; randomized equality with the current service; a negative control on the previous code.

**Dependencies and boundaries:** Builds on input fingerprints (06.03), measured projection work (18.02) and normalizers (24.02). No change to projection semantics or identities.

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [invalidation](doc/invalidation.md).

<a id="todo-30-03"></a>

- [x] **30.03 — Materialize a candidate without quadratic path lookups**

<!-- task: {"requires": ["03.05"], "after": [], "priority": 100, "unit": null, "labels": ["performance-quick-fixes"]} -->

**Implementation scope:** `adapters.files.materialize` finds each path's inventory entry with a linear `next(...)` over all entries (audit: 12,000 files in 2.2 s, 52% in that search). Index entries by path once. (Bounded-memory streaming is 30.10.)

**Acceptance criteria:** Lookup work is linear in the number of paths; materialized trees, refusals (LFS pointers, identity mismatches, collisions) and receipts are unchanged.

**Verification and completion evidence:** A work-count test over 1,000/4,000/12,000 paths; existing materialization tests; a negative control on the previous code.

**Dependencies and boundaries:** Builds on materialization (03.05).

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [materialization](doc/materialization.md).

<a id="todo-30-04"></a>

- [x] **30.04 — Validate each Python batch operation once**

<!-- task: {"requires": ["09.01", "09.02"], "after": [], "priority": 100, "unit": null, "labels": ["performance-quick-fixes"]} -->

**Implementation scope:** `api.v1.ledger.Batch._add` re-encodes and re-parses the whole growing request on every `record`/`reset`/`finish`/`adopt`, so B operations parse B(B+1)/2 rows (audit: 900 operations in 3.5 s versus 7 ms parsed once). Factor the protocol parser's single-operation admission into a shared helper, admit each new row once, maintain touched cases incrementally, and validate whole-request invariants once when the request is previewed or applied.

**Acceptance criteria:** Building B operations admits each row once; every invalid row is still refused at insertion with the same error, the request identity and canonical bytes are unchanged, and no weaker validation path exists.

**Verification and completion evidence:** Admission-count test at 100/300/900 operations; equality of requests and refusals with the current builder over valid and invalid operations; a negative control on the previous code.

**Dependencies and boundaries:** Builds on the Python API (09.01) and batch requests (09.02).

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [api](doc/api.md).

<a id="todo-30-05"></a>

- [x] **30.05 — Verify each inspected capture once and index derivations**

<!-- task: {"requires": ["04.06", "08.04"], "after": [], "priority": 100, "unit": null, "labels": ["performance-quick-fixes"]} -->

**Implementation scope:** `storage.inspection` calls `status` (which verifies the capture's object through `read_capture`) and then `read_capture` again, hashing an owned payload twice per inspection, and distinct captures of identical bytes are each verified again within one operation. `_derivatives` reads every derivation record for every inspected capture, O(P·D) for P captures and D derivations. Carry one verification through an inspection, verify an identical immutable object once per coherent operation, and build an original→derivative map once per operation.

**Acceptance criteria:** Each object is read and hashed at most once per inspection operation, and derivation records once; availability, corruption, tombstone, withdrawal and derivative results are unchanged; no integrity check is downgraded to an existence check.

**Verification and completion evidence:** Payload-read and hash counts for repeated and identical captures and for many derivations; existing inspection and integrity tests, including corrupted and replaced objects; a negative control on the previous code.

**Dependencies and boundaries:** Builds on integrity inspection and derivations (04.06) and focused inspection (08.04).

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [evidence](doc/evidence.md).

<a id="todo-30-06"></a>

- [x] **30.06 — Assess readiness from one evaluation and indexed edges**

<!-- task: {"requires": ["05.05"], "after": [], "priority": 100, "unit": null, "labels": ["performance-quick-fixes"]} -->

**Implementation scope:** `domain.readiness` evaluates the qualification, rebuilds a case and `satisfaction` evaluates it again (3,200 chain gates: 2 evaluations, 3 qualification, 4 policy and 11 graph validations, 22,400 contract digests, 742 ms). Each gate scans every graph edge for its prerequisites (O(G·E)) and every frozen revision for its report policy. Build one per-assessment context (gate, result and revision maps, incoming and reverse adjacency) and one evaluation that satisfaction reuses, validating policy and graph once at the trust boundary. Keep waiver expiry, withdrawals, tombstones and evidence availability fresh; do not cache a final readiness answer by generation.

**Acceptance criteria:** Readiness work is linear in gates plus edges for independent and chain populations; every readiness, satisfaction and reason output is identical, including requires/consumes/after, waivers and complete required populations.

**Verification and completion evidence:** Work counts (evaluations, validations, edge visits) at 200/800/3,200 gates; equality with the current implementation and the independent reference model over randomized graphs; a negative control on the previous code.

**Dependencies and boundaries:** Builds on readiness (05.05) and dependency graphs.

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [dependency graphs](doc/dependency-graphs.md).

<a id="todo-30-07"></a>

- [x] **30.07 — Capture an ordinary staged commit without rebuilding Git objects twice**

<!-- task: {"requires": ["12.01", "12.05", "14.01"], "after": [], "priority": 100, "unit": null, "labels": ["performance-architecture"]} -->

**Implementation scope:** With commit arguments, `FileLedger.capture` runs `capture_invocation` twice; each collects HEAD's tree and the index, reads every blob, builds a private repository, recompresses and writes every object, commits and reads every blob back, even with `retain=False`. The pre-commit hook passes an empty argument tuple through this path (audit: 0.28 s and 96 Git processes on 300 tiny files versus 0.03 s staged; 4.3 s and 270 MiB with a 64 MiB tracked binary, 68% in zlib). Give the empty-argv staged case a dedicated path built on the staged inventory and tree computation, keeping invocation metadata, the index snapshot, parent and ref revalidation and the two-observation race check. Modes that need Git's native oracle keep it, but should reuse a verified object basis and copy only new data; `retain=False` must not hydrate blobs only to discard them.

**Acceptance criteria:** A pre-commit hook capture of an ordinary staged commit costs about one staged capture, independent of unchanged tracked payload size; its content identity and context equal the current path's on every supported fixture; races between the observations are still detected; other invocation modes are unchanged.

**Verification and completion evidence:** Git process and byte counts for the hook path with 0/16/64 MiB tracked binaries; equality with the current capture across staged, amend and pathspec fixtures; the existing race and unsupported-mode tests (12.05); a negative control on the previous code.

**Dependencies and boundaries:** Builds on effective commit invocations (12.01, 12.05) and hooks (14.01). No change to which invocations are supported.

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [commit invocations](doc/commit-invocations.md).

<a id="todo-30-08"></a>

- [x] **30.08 — Load only the cases an operation needs**

<!-- task: {"requires": ["02.05", "05.01", "18.02"], "after": [], "priority": 100, "unit": null, "labels": ["performance-architecture"]} -->

**Implementation scope:** `storage.cases` decodes every projection in the manifest before `CaseBook.get` selects one, so a `--qualification ID` operation pays for every unrelated, closed and archived case (audit: 120 cases, 130 ms in process versus 7 ms for one), and a malformed unrelated projection blocks it. The manifest already maps case IDs to projection digests. Load a scoped case set from one captured generation: the named case, the current case of a context through a context index, and an explicit dependency closure for adoption, successors, batches and provenance. Listings use a compact case-summary index. Never replace a missing case with empty state.

**Acceptance criteria:** A one-case read or write decodes only that case and its declared dependencies, independent of how many cases the root holds; results are identical to full loading, and snapshot coherence is kept; a damaged unrelated projection no longer blocks it, while the case's own damage is still refused.

**Verification and completion evidence:** Projection-open counts for one case among 1/120/1,000 cases, through the CLI and the Python API; equality with full loading across adoption, successor, batch and history fixtures; a damaged-unrelated-projection test; a negative control on the previous code.

**Dependencies and boundaries:** Builds on read-only snapshots (02.05), cases (05.01) and measured storage work (18.02). Precedes 30.12, which it should not presuppose.

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [snapshots](doc/snapshots.md).

<a id="todo-30-09"></a>

- [x] **30.09 — Find retry receipts and leftover temporaries without scanning history**

<!-- task: {"requires": ["09.04", "02.03", "17.02"], "after": [], "priority": 100, "unit": null, "labels": ["performance-architecture"]} -->

**Implementation scope:** Every write lists and sorts all transaction names to look up its request ID under the writer lock, and every publication scans the root, transactions, generations, projections, policy and pending directories for abandoned temporaries, so the lock's critical section grows with root lifetime (audit: 2,029 entries listed per write at 500 results). Retrying an old request walks every later transaction and manifest to prove membership. Publish a request-ID→receipt index atomically with the root, with verifiable membership (for example checkpoints) instead of trusting filenames, and confine writer temporaries to a bounded staging namespace swept by explicit recovery. Keep idempotent body binding and recovery classification.

**Acceptance criteria:** Directory entries listed and files opened by a write, and by a retry of any earlier request, are independent of history length; replays, conflicts and recovery outcomes are identical, including after a crash at every publication point.

**Verification and completion evidence:** Entry and open counts at 10/100/500 transactions for new writes, latest and oldest retries; the existing publication, recovery and crash-injection tests; a negative control on the previous code.

**Dependencies and boundaries:** Builds on retry receipts (09.04), publication (02.03) and recovery (17.02). Implemented without a format change: the index is derived data outside the published format (like 30.08's case index), and roots written before it are indexed by their next write.

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [recovery](doc/recovery.md); [publication](doc/publication.md).

<a id="todo-30-10"></a>

- [x] **30.10 — Stream candidate observation and materialization with bounded memory**

<!-- task: {"requires": ["03.04", "03.05", "27.04", "30.03"], "after": [], "priority": 100, "unit": null, "labels": ["performance-architecture"]} -->

**Implementation scope:** Workspace observation reads each file whole, joins it, stages it and hashes it again, in both observations (audit: 64 MiB file, 256 MiB peak with a store, staged twice). Materialization hydrates every file of a candidate into one dictionary, buffers whole `cat-file` responses, and reads identical blobs once per path (128 MiB peak for 128 MiB of logical files from one 4 MiB blob). Hash while spooling into a candidate-object writer, confirm the second observation without restaging identical content, and materialize one object at a time into a private staging directory exposed only after every check passes, reusing the storage streaming primitives.

**Acceptance criteria:** Peak memory for observation and materialization is bounded by a constant buffer, independent of file and candidate size; identities, drift detection, refusals, symlink and attribute handling and receipts are unchanged; a failed materialization publishes no destination.

**Verification and completion evidence:** tracemalloc peaks at 8/32/64 MiB files and 16/64/128 MiB candidates; existing workspace, materialization and drift tests; failure injection mid-materialization; a negative control on the previous code.

**Dependencies and boundaries:** Builds on workspace candidates (03.04), materialization (03.05, 30.03) and streamed storage (27.04).

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [candidates](doc/candidates.md).

<a id="todo-30-11"></a>

- [x] **30.11 — Read Git blobs in one session and reuse normalized identities**

<!-- task: {"requires": ["24.02"], "after": [], "priority": 100, "unit": null, "labels": ["performance-architecture"]} -->

**Implementation scope:** `adapters.git.blobs` runs three Git processes (`cat-file -t`, `-s`, `blob`) per blob (audit: 300 normalized files, 900 processes, 1.6 s, 97% in reading), and normalized identities are recomputed on every call. Serve a request's blobs through one bounded `cat-file --batch` session that keeps the no-replacement, no-lazy-fetch and identity and size validation guarantees, and cache pure normalized identities in memory by (normalizer version, raw blob identity), releasing bytes once every requested normalizer has run. Any persistent cache is written only by an explicit mutation path, never by inspection.

**Acceptance criteria:** Git processes per request are constant in the number of blobs; normalized identities are identical; inspection stays read-only.

**Verification and completion evidence:** Process counts at 30/300 blobs; equality with current normalized identities; the existing blob-safety tests (replacements, lazy fetch, filters); a negative control on the previous code.

**Dependencies and boundaries:** Builds on normalizers (24.02).

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [git integration](doc/git-integration.md).

<a id="todo-30-12"></a>

- [x] **30.12 — Design case storage whose current state is independent of history length**

<!-- task: {"requires": ["18.02", "17.02", "30.08"], "after": [], "priority": 100, "unit": null, "labels": ["performance-architecture"]} -->

**Implementation scope:** Design (not implement) a case storage layout in which publishing a change writes data proportional to the change. Today each changed case is re-encoded whole, every candidate, ticket, attempt, evidence row, execution, evaluation and result included, and a new digest-named projection is retained per change (audit: after 500 tiny manual results the current projection is 926 KB and the retained projections 223 MiB, for 4.9 KB of messages; 95% of a `check` is case loading). Retention never reclaims this metadata, and the evidence budget does not count it. Specify immutable, individually addressed history records (results, tickets, executions, candidates, policies shared by identity) written once; a compact current-case record (selected result per gate, current candidate, policy and epochs, references into history); paged history reads; the process decode cache bounded by bytes; and streamed metadata in backups. Cover format versioning and migration of existing roots, exactly-once receipts, deterministic replay, recovery, snapshot coherence, independent oracles, and whether and how superseded metadata becomes reclaimable and accounted. Plan the implementation as tracker items.

**Acceptance criteria:** A reviewed design in the docs, with a worked size and work model at 10/100/500 results, that removes the O(H) current record and O(H²) retained bytes without weakening any listed guarantee, and implementation tasks added to the tracker.

**Verification and completion evidence:** The design checked against the audit's storage fixture (sizes and work counts derived from the proposed layout) and against every storage guarantee in the architecture and recovery docs; no production change is required.

**Dependencies and boundaries:** Builds on measured storage work (18.02), recovery (17.02) and scoped loading (30.08). Design only.

**Design references: [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [architecture](doc/architecture.md); [publication](doc/publication.md).

## Sequence performance-quick-fixes — Performance: contained fixes from the 2026-10-26 audit

<!-- sequence: {"items": ["30.01", "30.02", "30.03", "30.04", "30.05", "30.06"]} -->

Remove avoidable repeated work the 2026-10-26 performance audit measured on hot paths, each a contained change with an independent oracle: a quadratic derivative join in retention proposals (paid by every budget check since 29.03), whole-inventory digests recomputed per gate, linear path lookups in materialization, a batch builder that re-parses every prefix, double verification in inspection, and repeated readiness evaluation.

## Sequence performance-architecture — Performance: structural work from the 2026-10-26 audit

<!-- sequence: {"items": ["30.07", "30.08", "30.09", "30.10", "30.11", "30.12"]} -->

Address the 2026-10-26 performance audit's structural findings: a pre-commit hook capture that rebuilds Git objects twice, one-case operations that load every case, writes and retries that scan history under the writer lock, whole-file buffering in candidate capture and materialization, per-blob Git processes, and a design for case storage whose current state does not grow with history.

## 31 — Tasks

<a id="todo-31-01"></a>

- [x] **31.01 — Store case history as immutable entries with a compact current-case record**

<!-- task: {"requires": ["30.12", "30.08", "30.09"], "after": [], "priority": 100, "unit": null, "labels": ["case-storage"]} -->

**Implementation scope:** Implement the storage layout of the 30.12 design. Every row of every case collection, and of the qualification's own lists (results, reset and policy events, withdrawn and unavailable results), becomes a history entry (`collection`, `epoch`, `position`, `row`, `previous`). A row replaced in place gets a new entry at its position naming its predecessor's exact location; a removal or reordering rewrites that collection under a new epoch. The entries one write appends to one case form one immutable batch under `history/` (fanned out by digest prefix); candidates and frozen policies are shared values stored once by digest. A case's batches are listed in an append-only 64-ary log, and a persistent radix row map from `collection:identity` names each identity's newest entry for lookups by ID. The schema-2 current record holds the header, the qualification without its lists, the policy digest, each collection's epoch and count, and the log and map roots. Write path through `writer-staging/`, with the new files listed in the pending intent; read path rebuilding exactly the schema-1 value; the `qualification` transaction record naming the current record; pending-intent recovery of the new files; a replay returning a lazy book instead of decoding every case of its generation. Schema 2 is written only at storage format `ENTRIES`, which admission refuses until 31.02 ships its migration. Per-gate readiness locations, derived keys and history-free reads of current state are 31.08.

**Acceptance criteria:** The current record is constant in the case's history length and bytes written by one result grow at most logarithmically, matching the design's model at 10/100/500 results; lookups by ID read one map path and one batch; the full `Case` rebuilt from the layout equals the schema-1 decode for every case of every fixture, including replaced rows and rewritten collections; replays, conflicts, recovery outcomes after a crash at every publication point, pure reads, snapshot coherence and damage isolation are unchanged; schema-1 projections stay readable and format-1 roots are byte-for-byte unchanged.

**Verification and completion evidence:** Size and write counts at 10/100/500 results against the design's model; a full-decode oracle over the existing suites run at format ENTRIES; focused tests for lookups, version chains, recovery at every publication point, damage, pure reads and format admission; the storage recovery suites; a negative control on the previous code.

**Dependencies and boundaries:** Implements 30.12; builds on 30.08 (scoped loading) and 30.09 (request index). History-free current-state reads are 31.08; integrity, rebuild, export, import, backups, the snapshot API and whole-root readers are 31.07; migration of existing roots is 31.02.

**Design references:** [case storage design](doc/case-storage-design.md); [publication](doc/publication.md); [recovery](doc/recovery.md).

<a id="todo-31-02"></a>

- [x] **31.02 — Migrate existing roots to entry-based case storage**

<!-- task: {"requires": ["31.01", "31.07"], "after": [], "priority": 100, "unit": null, "labels": ["case-storage"]} -->

**Implementation scope:** Raise the storage format version through `upgrade` (changing no transaction or projection byte) and add `migrate-cases`: one idempotent, resumable publication that re-encodes every current case as history entries, segments and a schema-2 current record, comparing each rebuilt `Case` with its schema-1 decode before publishing and refusing on any difference. The receipt records each case's schema-1 digest and the comparison. Earlier generations keep their schema-1 projections; older binaries refuse the new format by version.

**Acceptance criteria:** Migration of every fixture root and of a copy of the self-hosted store publishes once, replays on retry, resumes after a crash at every point, and leaves every case equal to its pre-migration decode; a backup taken before migration restores as schema 1.

**Verification and completion evidence:** Migration of fixture roots and a copy of the real self-hosted store with the oracle comparison; crash injection at every publication point; retry and replay; format refusal by an older reader.

**Dependencies and boundaries:** Requires 31.01 and 31.07, so that every storage operation handles schema 2 before a root is migrated.

**Design references:** [case storage design](doc/case-storage-design.md); [format](doc/format.md).

<a id="todo-31-03"></a>

- [x] **31.03 — Page case history and evidence from entries**

<!-- task: {"requires": ["31.01"], "after": [], "priority": 100, "unit": null, "labels": ["case-storage"]} -->

**Implementation scope:** `history`, `evidence` and the Python API page through the case log and the batches it names, with exact counts, instead of decoding the whole case and slicing; filters that need every row stay exact and say so.

**Acceptance criteria:** A page reads the log nodes and batches it shows, independent of history length; pages and counts equal the full-decode listing for every filter.

**Verification and completion evidence:** Entry reads per page at 10/100/500 results; equality with the full listing; a negative control on the previous code.

**Dependencies and boundaries:** Requires 31.01.

**Design references:** [case storage design](doc/case-storage-design.md); [evidence history](doc/evidence-history.md).

<a id="todo-31-04"></a>

- [x] **31.04 — Bound the decoded-projection cache by bytes**

<!-- task: {"requires": ["30.08"], "after": [], "priority": 100, "unit": null, "labels": ["case-storage"]} -->

**Implementation scope:** Replace the 4,096-entry decoded-projection cache, which clears wholesale and retains superseded versions, with a byte-bounded cache that evicts least recently used entries one at a time and drops superseded versions of a case.

**Acceptance criteria:** Retained cache bytes stay under the bound in a long-lived process over many versions and cases; hits still revalidate file identity; results are unchanged.

**Verification and completion evidence:** Traced memory over many versions with and without the change; existing cache-invalidation tests.

**Dependencies and boundaries:** Independent of the record layout; benefits both schemas.

**Design references: [case storage design](doc/case-storage-design.md); [performance](doc/performance.md).

<a id="todo-31-05"></a>

- [x] **31.05 — Stream metadata into backups and restores**

<!-- task: {"requires": ["30.08"], "after": [], "priority": 100, "unit": null, "labels": ["case-storage"]} -->

**Implementation scope:** `create_backup` and restore copy metadata files (transactions, manifests, projections, history files, policies) streaming and verifying each against its digest, keeping only names, digests and sizes for the inventory instead of every file's bytes.

**Acceptance criteria:** Backup and restore memory is bounded independently of metadata history; inventories and verification are unchanged.

**Verification and completion evidence:** Traced memory for backups of roots with 10/100/500 results; the existing backup and restore suites.

**Dependencies and boundaries:** Independent; applies to both schemas.

**Design references:** [case storage design](doc/case-storage-design.md); [operations](doc/operations.md).

<a id="todo-31-06"></a>

- [x] **31.06 — Account for case metadata beside the evidence budget**

<!-- task: {"requires": ["31.01", "31.02", "25.01", "29.03"], "after": [], "priority": 100, "unit": null, "labels": ["case-storage"]} -->

**Implementation scope:** Report metadata bytes and file counts (history files, current records, projections, transactions, manifests) in `status` and `maintenance plan` beside the evidence budget, measure storing a write's new log and row-map nodes in one file against separate files (fewer files, larger lookup reads), and decide, with measurements, whether retained metadata needs compaction. Superseded current records and log and row-map nodes cannot be rebuilt from transactions, so any compaction must keep everything a retained generation needs to be verified.

**Acceptance criteria:** Metadata growth is visible and matches a direct count; the compaction decision is recorded with its measurements, and nothing a retained generation needs to be verified is ever removed.

**Verification and completion evidence:** Reported figures equal to a direct count across fixture roots; the decision's measurements in the docs.

**Dependencies and boundaries:** Requires 31.01 and 31.02; relates to the budget work (25.01, 29.03).

**Design references:** [case storage design](doc/case-storage-design.md); [retention](doc/retention.md).

<a id="todo-31-07"></a>

- [x] **31.07 — Verify, rebuild, export and back up entry-based cases**

<!-- task: {"requires": ["31.01"], "after": [], "priority": 100, "unit": null, "labels": ["case-storage"]} -->

**Implementation scope:** Make every storage operation that reads projections directly handle schema-2 cases before any root writes them, as the design's "Checked against the existing storage contract" table requires: `verify` checks every batch and node any generation's current record reaches (digest, schema, version chains, log order and counts, the row map naming each row's newest version) and rebuilds the full `Case` for its domain checks; `diagnose` reports their problems; `rebuild` republishes current records, steps around a lost current record or right-edge node with `--restore-earlier`, and reports a lost shared batch or node as partial history that needs a backup or an acknowledged loss naming the files; `export` writes each schema-2 case as the schema-1 value it stands for, so archives keep their format and are the same whatever the source's storage format (decided in implementation: no new archive format is needed), while `import` compares decoded facts and publishes in the root's format; both backups (`backups.create_backup` and `versions.backup`) copy and `restore` verifies every reachable history file; `snapshot`'s `Projection` values and views rebuild the full `Case` where they need history; whole-root readers (reclamation's `case_references`, retention holds and classes, metadata purge and `diagnose`'s orphan staging; `verify` itself reads everything by definition) use a derived per-generation index of the captures and holds cases name, written only by the writer like the case index and built in memory when missing, so they do not walk history; holds depend on the clock and on other cases of a context, so the index stores raw facts (captures, classes, closure times and sequences, unsettled actions) and holds are still decided when read; the explicit recover and rebuild sweep skips `history/`; the upgrade's authoritative digest covers `history/`.

**Acceptance criteria:** Each operation gives the same outcome on a schema-2 root as on the equivalent schema-1 root; damage to any current record, batch or node is found by `verify` and `diagnose` and refused or acknowledged by `rebuild`; export/import and both backups with restore round-trip schema-2 roots and older archives; whole-root readers read the capture index instead of any history file, with results equal to the full walk, measured at 10/100/500 results.

**Verification and completion evidence:** The integrity, repair, portable, backup, snapshot and retention suites run over schema-2 roots; damage injection into each new file kind; round trips between schemas; work counts for whole-root readers; a negative control on the previous code.

**Dependencies and boundaries:** Requires 31.01; required by 31.02.

**Design references:** [case storage design](doc/case-storage-design.md); [storage and recovery](doc/storage-and-recovery.md).

<a id="todo-31-08"></a>

- [x] **31.08 — Read check's current case state without decoding history**

<!-- task: {"requires": ["31.01"], "after": [], "priority": 100, "unit": null, "labels": ["case-storage"]} -->

**Implementation scope:** Read a schema-2 case's current state without its history, as the 30.12 design's per-gate locations require. `domain.current.current_rows` names, from the whole case at each write, the rows current state reads:
- each gate's selected result and the evidence rows of it and the results it consumes;
- the decisions of each gate's current epoch and their revocations;
- the newest predicate fresh for each gate's inputs;
- the latest candidate and rules;
- under a weight limit, the executions its report samples, with their tickets, candidates and referenced reports.
The schema-2 record keeps those rows' locations (from the write itself, the previous record, the row map, or, for an older unkeyed row, one log walk). `StoredCases.view` and `CaseBook.view` decode a partial case of exactly those rows, and `check` reads it through them. Case resolution by context returns the ID without decoding the case. The writer still decodes the whole case, so located rows are recomputed on every write; the derived `attempts:`/`predicate:` row-map keys of the design are needed only once writes stop decoding history, and are not part of this task. `status` is 31.09.

**Acceptance criteria:**
- Bytes and files `check` reads are constant in the case's history length at 10/100/500 results, matching the design's model.
- Over the located rows, every one of these equals the whole case's, for every case of every fixture, including withdrawals, unavailability, decisions, revocations, predicates, weight limits and candidate refreshes:
  - readiness under different clocks and evidence states;
  - satisfaction;
  - clearing captures;
  - the weight limit report with its latest executions;
  - the latest candidate and rules.
- `check` output is unchanged.

**Verification and completion evidence:**
- Work counts for `check` at 10/100/500 results.
- The partial-versus-whole oracle over the existing suites at format ENTRIES.
- Focused tests.
- A negative control on the previous code.

**Dependencies and boundaries:** Requires 31.01. Does not change schema-1 roots.

**Design references:** [case storage design](doc/case-storage-design.md); [performance](doc/performance.md).

<a id="todo-31-09"></a>

- [x] **31.09 — Read status without decoding history and bound its weight detail**

<!-- task: {"requires": ["31.08"], "after": [], "priority": 100, "unit": null, "labels": ["case-storage"]} -->

**Implementation scope:** Make `status` read a schema-2 case's current state without decoding its history, as `check` does since 31.08. Today `status` derives, besides readiness, each gate's weight (`gate_weight`, whose report lists every excluded execution, so the output itself grows with the case's runs), gate revisions from reset and policy events, exclusions, adoptions, clearing and expectation fields from the whole case. Decide and implement an output contract that keeps the full information reachable but bounded: for example, report each gate's chosen samples and environment summaries with counts, and page excluded runs through `evidence`/`history`-style options with exact totals. Then extend the located rows (`domain.current`) with whatever the remaining fields read, and read `status` through `book.view`.

**Acceptance criteria:** Bytes read by `status` are constant in the case's history length at 10/100/500 results; every `status` field over the located rows equals the full-case output under the new contract, for every case of every fixture; excluded runs remain fully reachable with exact counts; documentation and scripting examples state the contract change.

**Verification and completion evidence:** Work counts for `status` at 10/100/500 results; a full-case oracle over the existing suites at format ENTRIES; CLI and API envelope tests for the changed fields; a negative control on the previous code.

**Dependencies and boundaries:** Requires 31.08. Schema-1 roots keep today's output unless the contract change applies to both.

**Design references:** [case storage design](doc/case-storage-design.md); [performance](doc/performance.md).

## Sequence case-storage — Case storage independent of history length

<!-- sequence: {"items": ["31.01", "31.08", "31.09", "31.07", "31.02", "31.03", "31.04", "31.05", "31.06"]} -->

Implement the 30.12 design: immutable history records with a compact current-case record, migration of existing roots, paged history, a byte-bounded decode cache, streamed metadata backups, and metadata accounting beside the evidence budget.

## Sequence lock-resilience — State-root locks that survive lock-file loss

<!-- sequence: {"items": ["32.01", "32.02", "32.03", "32.06", "32.08"]} -->

Make a lost lock file a recognized, recoverable storage state instead of a report of an uninitialized root, let recovery recreate it safely, and move the locks to something that cannot be deleted on their own. Planned after the 2026-10-27 incident in which both lock files vanished from a consumer's 1,003-generation root and its runner stopped on a usage error.

## 32 — Tasks

<a id="todo-32-01"></a>

- [x] **32.01 — Report a missing lock on an initialized root as a recoverable storage state**

<!-- task: {"requires": ["02.02", "08.05", "17.02", "18.03"], "after": [], "priority": 100, "unit": null, "labels": ["lock-resilience"]} -->

**Implementation scope:** On 2026-10-27 the writer lock `lock` and the collection guard `collect.lock` disappeared from a consumer's state root holding 1,003 published generations (between 08:19Z and 08:56Z; nothing in Ledgislate unlinks either file, backups skip them on purpose, and the deleter was not found). `storage.files.acquire_writer_lock` then raised `InvalidRequest` ("has no lock; it is not initialized"), which the CLI reports as `invalid_request` with the usage exit code, so the consumer's runner treated an infrastructure fault as a caller error and stopped. `writer_active` answers `False` for a missing lock, so `verify` and `diagnose` would judge any pending intent interrupted; `diagnose` has no finding for the state; and `recover` cannot run because it needs the very lock that is missing. Define initialization by `root.json` (with `ledgislate.toml` and `format.json` where present), not by the lock file's presence. On an initialized root without its lock, raise a typed storage error (`storage_failure`, or a new `needs_recovery` code) whose envelope names the recognized state and the exact repair command, under the failure exit code; keep `invalid_request` for a path that is not a state root. Make `writer_active` report the missing lock explicitly instead of `False`. Make `verify` report the state as a problem of kind `missing` with subject `lock`, and `diagnose` report it `recognized` with `repair: recover` (the repair itself is 32.02). Decide whether `collection_guard` keeps silently recreating `collect.lock`, and document the decision.

**Acceptance criteria:** A root with `root.json` and no `lock` is never reported as uninitialized. Every writer entry point (`begin`, `done`, saves of registrations, pins and the hook manifest, `recover`, `rebuild`, maintenance) returns the same typed error, with the repair command in the JSON envelope and the failure exit code, and leaves the root unchanged. `verify` and `diagnose` name the state without taking any lock. A path that is not a state root still yields `invalid_request`. The 18.03 and 19.04 lock tests pass unchanged.

**Verification and completion evidence:** CLI and API envelope tests for each entry point on a root whose lock (and guard) was removed after a publication; `verify` and `diagnose` tests on such a root with and without a pending intent; the documented exit codes in `doc/cli.md`; a negative control showing today's `invalid_request` on the previous code.

**Dependencies and boundaries:** Builds on filesystem primitives (02.02), envelopes and exit behaviour (08.05), diagnosis (17.02) and the lock audit (18.03). Changes reporting only; nothing creates a lock here.

**Design references:** [state files](doc/state-files.md#writer-lock); [storage and recovery](doc/storage-and-recovery.md#locks-ordering-and-wait-policy-1803); [recovery](doc/recovery.md).

<a id="todo-32-02"></a>

- [x] **32.02 — Recreate a lost lock in recovery and refuse to publish through a replaced one**

<!-- task: {"requires": ["32.01", "02.03", "02.04", "19.04"], "after": [], "priority": 100, "unit": null, "labels": ["lock-resilience"]} -->

**Implementation scope:** Let `recover` recreate a missing `lock` (and `collect.lock`) exactly as `create_root` does: `O_CREAT|O_EXCL|O_NOFOLLOW`, mode 0600, file and directory fsync, then continue with ordinary diagnosis under the new lock. Recreation is safe only if a writer that took the old inode can no longer publish. `acquire_writer_lock` already refuses a name that no longer matches the locked inode at acquisition, but nothing re-checks afterwards. Re-check `(st_dev, st_ino)` of the lock name against the held descriptor immediately before every durable write made under the writer lock, including the `root.json` replace that is the linearization point and the saves of registrations, pins and the hook manifest; on a mismatch raise a typed `conflict`, write nothing further and leave the pending intent for `recover`. Record the recreation in the recovery receipt so `verify` can list it. Do not add automatic recreation to `acquire_writer_lock`: a missing lock stays an explicit operator decision (32.01).

**Acceptance criteria:** After `recover` on a root whose lock files were removed, `begin`, `done` and the Git wrapper work again and the generation chain is unchanged. A writer holding the removed inode, racing a recovered writer, cannot advance `root.json`: the stale holder loses, never the recovered one. The check adds at most one `lstat` per durable write. Crash injection at the new check point leaves a state `recover` recognizes. The 18.03 lock-ordering tracer still finds no process spawned and no guard requested under the writer lock.

**Verification and completion evidence:** A two-process test that removes the lock under a live writer, recovers, and shows the stale writer's publish refused with `conflict` and the recovered writer's publish accepted; crash points at the re-check; the storage and crash-point suites; a negative control on the previous code where both writers publish.

**Dependencies and boundaries:** Requires 32.01; builds on publication (02.03), recovery (02.04, 17.02) and exact retries (19.04). Never recreates a lock outside `recover`.

**Design references:** [state files](doc/state-files.md#writer-lock); [storage and recovery](doc/storage-and-recovery.md#diagnosis-recovery-and-rebuild-1702); [recovery](doc/recovery.md).

<a id="todo-32-03"></a>

- [x] **32.03 — Lock the state root through something that cannot be deleted on its own**

<!-- task: {"requires": ["32.02", "02.02", "18.03"], "after": [], "priority": 100, "unit": null, "labels": ["lock-resilience"]} -->

**Implementation scope:** Even with 32.01 and 32.02, an empty regular file named `lock` invites removal by "stale lock" cleanups and temporary-file hygiene; on 2026-10-27 both lock files disappeared together and nothing else in the root did. Evaluate taking the writer lock and the collection guard as `flock` on a descriptor of the root directory itself, or of a fixed subdirectory such as `transactions/`, instead of on a separate file: a directory cannot be unlinked while the root exists, its inode is stable, and the existing post-lock inode check still applies. Confirm directory `flock` semantics on the release matrix (macOS and Linux, naming any platform where it is unavailable), that the readers' `writer_active` shared probe works on the same descriptor, and that the two-lock ordering of 18.03 holds with separate descriptors. If the evaluation rejects directory locking, instead make the lock files part of the published format: `verify` reports their absence, restore recreates them, and `recover` recreates them (32.02). Either way, update `doc/state-files.md` and the locks section of `doc/storage-and-recovery.md`, and keep roots created by earlier versions working without a migration step.

**Acceptance criteria:** Deleting every regular file at the root's top level except `root.json` leaves the root lockable, and no publication in flight is lost. Existing roots work with no upgrade step. Lock ordering, wait policy, in-flight detection and crash recovery behave as documented. Platform limits are stated by `guarantees()`.

**Verification and completion evidence:** The 18.03 tracer and lock tests on the new primitive; a test deleting the lock files during a live publication and during a capture; release-matrix rows for both platforms; the documentation diff.

**Dependencies and boundaries:** Requires 32.02; builds on filesystem primitives (02.02) and the lock audit (18.03). The format version does not change unless the second option is taken.

**Design references:** [state files](doc/state-files.md#writer-lock); [storage and recovery](doc/storage-and-recovery.md#locks-ordering-and-wait-policy-1803); [platform matrix](doc/platform-matrix.md).

<a id="todo-32-04"></a>

- [x] **32.04 — Verify and diagnose large roots with bounded memory and reported progress**

<!-- task: {"requires": ["17.01", "17.02", "27.04", "30.08"], "after": ["31.06"], "priority": 100, "unit": null, "labels": ["integrity-cost"]} -->

**Implementation scope:** `storage.integrity.verify` without `--payloads` still reads, hashes, parses with `parse_canonical` (a `json.loads` with an object-pairs hook followed by a full canonical re-encode) and decodes every projection that any generation ever named, and `_projections` keeps every parsed value in memory for the later case checks. On a consumer's root with 1,003 generations and 779 projection files totalling 21 GB (the largest 90 MB), a presence-only `verify` ran for over 70 minutes with its memory still growing before it was stopped, and `diagnose` ran for 26 minutes before it was interrupted; neither printed anything. Make the structural checks stream: check each projection's digest and schema, feed the cross-generation monotonicity checks from a bounded per-case summary (revision, gate epochs, selection revisions, referenced captures), and release the parsed value before reading the next one. Skip the canonical re-encode when the digest already matches the stored bytes. Offer `--progress` JSON lines on stderr (phase, generation, bytes) and a documented scope option that checks the head state plus a bounded number of recent generations; the full history stays the default for `--payloads`. Give `diagnose` the same bounds, so it never costs more than `verify`. Record the expected cost in `doc/performance.md`.

**Acceptance criteria:** Peak memory of presence-only `verify` and of `diagnose` is bounded by the largest single projection plus a per-case summary, independent of the generation count. Every problem the current implementation reports is still reported, with the same kinds and subjects. On the 1,003-generation root above, presence-only `verify` completes in minutes. Progress output is optional and leaves stdout unchanged.

**Verification and completion evidence:** Work and memory counts at 10/100/1,000 generations with 1 MB and 50 MB projections (tracemalloc peak or RSS); equality of reports with the current implementation over the existing fixtures and injected corruption; a timed run on a real large root in the completion record; a negative control showing retention on the previous code.

**Dependencies and boundaries:** Builds on integrity checking (17.01), diagnosis (17.02), bounded-memory objects (27.04) and loading only the cases an operation needs (30.08). Ordered after the case-storage sequence (31.06), which changes how projections are read. No change to what counts as a problem.

**Design references:** [performance](doc/performance.md#known-gaps-from-the-2026-10-26-audit); [storage and recovery](doc/storage-and-recovery.md#integrity-checking-1701).

<a id="todo-32-05"></a>

- [x] **32.05 — Let consumers pin a released Ledgislate and check root compatibility at startup**

<!-- task: {"requires": ["02.06", "20.02", "32.04"], "after": [], "priority": 100, "unit": null, "labels": ["release"]} -->

**Implementation scope:** The consumer whose root lost its lock runs Ledgislate from this checkout's live working tree (`PYTHONPATH=.../ledgislate/src`) while the tree is being edited: three storage commits landed the evening before the loss and the tree carried uncommitted changes when the failure occurred. No causal link was shown, but any mid-edit state is immediately live for every consumer. Publish tagged versions (annotated Git tags that agree with `ledgislate --version`), keep a stable branch that only ever points at a tagged commit, and document in `doc/handoff.md` how a consumer installs from a tag (the 20.02 frozen or source distribution) rather than running the checkout. At startup, refuse a root whose `format.json` names a newer format than the code supports, naming both versions, before any write.

**Acceptance criteria:** Each release is reachable by tag and `--version` agrees with it. The stable branch points at a tagged commit. A consumer following the handoff runs no code from a working tree. A newer-format root is refused with a typed error before any write.

**Verification and completion evidence:** A release build run from a tag; a test for the startup format check; the documentation diff; the consumer workflow document updated to point at the install (outside this repository; name the path in the completion record).

**Dependencies and boundaries:** Builds on version admission (02.06) and the release build (20.02). No code change beyond the startup check.

**Design references:** [release build](doc/release-build.md); [handoff](doc/handoff.md); [storage versions](doc/storage-versions.md).

<a id="todo-32-06"></a>

- [x] **32.06 — Refuse a collection guard whose lock file was replaced while held**

<!-- task: {"requires": ["32.02"], "after": [], "priority": 100, "unit": null, "labels": ["lock-resilience"]} -->

**Implementation scope:** `collection_guard` creates `collect.lock` on first use and takes `flock` on whatever inode the name holds. It never re-checks that the name still holds the inode it locked. If `collect.lock` alone is removed while `maintenance apply` holds it exclusively, the next capture creates a new guard file and takes it shared. That capture can then store or deduplicate an object while maintenance revalidates and deletes, which the guard exists to prevent (16.06). 32.02 re-checks only the writer lock. Make the collection guard refuse a name that no longer holds its inode, both after locking (as `acquire_writer_lock` does) and immediately before each destructive unlink maintenance makes under the exclusive guard. A capture or pin that finds the name replaced refuses with a typed `conflict`. Decide whether a lost guard on a root that still has its writer lock should still be recreated lazily, or only by `recover`, and document the decision.

**Acceptance criteria:**
- A capture racing maintenance across a replaced guard is either refused or happens after maintenance; an object it deduplicated against is never deleted.
- Maintenance stops with a typed `conflict` and leaves its intent for `maintenance apply` to resume.
- The 16.06 maintenance and 18.03 lock-ordering tests pass.

**Verification and completion evidence:**
- A two-process test that removes `collect.lock` under an exclusive maintenance apply and races a capture.
- Crash points at the new checks.
- A negative control on the previous code.

**Dependencies and boundaries:** Builds on 32.02 (writer-lock re-checks), maintenance (16.06) and the lock audit (18.03). Found during 32.02.

**Design references:** [storage and recovery](doc/storage-and-recovery.md#locks-ordering-and-wait-policy-1803); [retention](doc/retention.md#maintenance-plan-and-apply-1606).

<a id="todo-32-07"></a>

- [x] **32.07 — Acknowledge unrecoverable losses so a damaged root verifies clean**

<!-- task: {"requires": ["32.04"], "after": [], "priority": 100, "unit": null, "labels": ["integrity-cost"]} -->

**Implementation scope:** A state root can lose files that nothing in Ledgislate can rebuild. On 2026-10-27 to 10-29, macOS `tmp_cleaner` deleted files untouched for three days from a consumer's root in `/tmp` (see 32.01, 32.04):
- transactions 1-18 and the manifests of generations 19-585;
- every version of 41 finished (`closed_finalized`) cases, including the current one;
- 109 evidence payloads needed by those cases' records, capture records and directory manifests.

`verify` and `diagnose` then report 1,339 problems on every run, with no way to accept them. Today only two losses can be acknowledged:
- a lost projection that `rebuild --restore-earlier CASE --accept-loss` steps back from to an intact earlier version (17.02, `acknowledged_losses`);
- payloads an import declared absent (17.03, `declared_absent`).

Add one explicit, recorded operation, for example `ledgislate accept-loss --confirm-history-loss [--request-id ID]` with `--dry-run`, that publishes a single receipt acknowledging exactly what is missing at that moment. It reuses the existing integrity check to find the losses, and covers:
- **a lost history prefix:** the oldest generation whose transaction and manifest are intact becomes the recorded start of verifiable history; the receipt names it and the generations lost before it;
- **cases with no surviving version:** they are removed from the projection map of the published generation, and the receipt keeps each case's ID, context, last known state and lost projection digests; their case-index and capture-index facts follow;
- **missing payloads:** each missing object, recorded with what needed it, so it is reported like an import's declared-absent payload. This includes payloads referenced by current open cases; their disappearance can be explicitly acknowledged without restoring or fabricating the bytes.

`verify` and `diagnose` then report the root `ok`, list the acknowledged losses in their own fields, and still report as problems anything missing that the receipt does not name, or anything lost later. Corrupt (altered) files and missing current open-case projections/state are never acknowledged this way, and a dry run lists those as refusals. Missing evidence payloads may be acknowledged even when an open case references them. The receipt names their exact dependencies; case state, selections and surviving evidence remain unchanged. Acknowledged absence never makes the payload available, qualifies a result or clears a gate. Backups, export and restore carry the receipt. Nothing is deleted or rewritten: the operation only publishes.

**Acceptance criteria:**
- On a copy of a root with each kind of loss, one `accept-loss` makes `verify` and `diagnose` report `ok` with every acknowledged loss listed, while a further deletion afterwards is again a problem.
- An exact retry replays the receipt; a changed set of losses since a dry run conflicts.
- Open case state, selections and surviving evidence are unchanged and still verify. Missing payloads used by open cases can be acknowledged, remain unavailable to evidence/readiness checks, and do not create a passing result or gate clearance.
- Altered files and missing current open-case projections/state are refused; missing evidence payloads referenced by open cases are accepted only in the exact recorded loss set.
- On a clone of the consumer root at `~/.local/state/ledgislate/swift-outlining`, the operation acknowledges the losses found there and `verify` then reports `ok`.

**Verification and completion evidence:**
- Focused tests for each kind of loss, the dry run, refusals, retry and conflict, including open-case payload acknowledgement with unchanged case/selection and unavailable evidence.
- `verify`/`diagnose` before and after on fixture roots.
- Backup and restore of an acknowledged root.
- The run on a clone of the consumer root, with its before and after counts, in the completion record.
- A negative control showing the previous code still reports the problems.

**Dependencies and boundaries:** Builds on integrity checking (17.01), repair and acknowledged losses (17.02), import declarations (17.03), backups (17.04) and the bounded checks of 32.04. Moving roots out of temporary directories and warning about them is separate work.

**Design references:** [storage and recovery](doc/storage-and-recovery.md#diagnosis-recovery-and-rebuild-1702); [recovery](doc/recovery.md).

<a id="todo-32-08"></a>

- [x] **32.08 — Warn when a state root is inside an automatically cleaned temporary directory**

<!-- task: {"requires": ["32.03"], "after": [], "priority": 100, "unit": null, "labels": ["lock-resilience"]} -->

**Implementation scope:** A consumer kept its state root in `/tmp/swift-outlining-evidence`. macOS `/usr/libexec/tmp_cleaner` (`com.apple.tmp_cleaner`, daily at midnight) deletes files under `/tmp` whose access, modification and change times are all older than three days. Over 2026-10-27 to 10-29 it deleted:
- both lock files (32.01);
- transactions 1-18 and manifests 19-585;
- every version of 41 finished cases;
- 109 evidence payloads (32.04, 32.07).

Lock files and old history are never read, so they age out first. Nothing in Ledgislate said the location was unsafe.

Detect a state root inside a directory the operating system cleans automatically and warn about it, without refusing to work there. The directories are:
- `/tmp`, `/private/tmp`, `/var/tmp` and `/private/var/tmp`;
- the per-user temporary directory (`$TMPDIR`, `/var/folders/.../T` on macOS);
- the platform's own temporary directory (`tempfile.gettempdir()`).

Resolve symbolic links first, so `/tmp` and `/private/tmp` are the same place. The warning names the path, the cleaning that applies (macOS `tmp_cleaner` after three days; systemd-tmpfiles or distribution defaults on Linux), and a suggested location outside it, such as `~/.local/state/ledgislate/<name>`. Report it:
- once from `init`;
- from `status`, `verify` and `diagnose` as a reported field;
- in human mode on stderr.

It never changes a command's outcome or exit status, and it never moves or deletes anything. Tests and tools that create roots in temporary directories must keep their exact outputs. An explicit opt-out (for example `LEDGISLATE_ALLOW_TEMPORARY_ROOT=1`, recorded in the reported field) or a field outside the frozen envelope keeps them unchanged; decide which and document it.

**Acceptance criteria:**
- A root under each kind of temporary directory is reported, including through a symbolic-link alias; a root elsewhere is not.
- The warning appears from `init`, `status`, `verify` and `diagnose` with the path and suggested location, and outcomes and exit statuses are unchanged.
- The opt-out is honoured and visible.
- Existing tests pass without changes to their expected envelopes, other than through the documented opt-out.

**Verification and completion evidence:**
- Focused tests on macOS paths (`/tmp`, `/private/tmp`, `$TMPDIR`) and Linux paths (`/tmp`, `/var/tmp`) through real roots, with negative cases.
- A CLI envelope test.
- The documentation diff in `doc/operations.md` and `doc/state-files.md`.

**Dependencies and boundaries:** Follows the lock-resilience work (32.01-32.03); 32.07 acknowledges losses already suffered. Reporting only: no refusal and no automatic move.

**Design references:** [state files](doc/state-files.md#state-roots); [operations](doc/operations.md).

## Sequence integrity-cost — Integrity checking at large-root scale

<!-- sequence: {"items": ["32.04", "32.07"]} -->

Keep verify and diagnose bounded in memory and time on large consumer roots, with progress reported, after the 2026-10-27 report of a 21 GB, 1,003-generation root whose presence-only verify ran for over 70 minutes.

## Sequence release-pinning — Consumers on released Ledgislate versions

<!-- sequence: {"items": ["32.05"]} -->

Let consumers run a pinned, released Ledgislate instead of this checkout's live working tree, and check a state root's compatibility with the running version at startup.

