# Requirements and implementation ownership

This crosswalk describes the full required product. All R01–R36 capabilities are
mandatory implementation obligations. Reset (R10–R11), selective invalidation
(R12–R14), public and bulk scripting (R18–R19), and evidence capture, provenance
and retention (R07–R08, R27–R28, R36) are first-class requirements. Optional use of
an adapter or workflow does not make its promised implementation optional.

Every row assigns concrete implementation tasks and explicit verification owners.
Verification owners refer to the maintained task definitions and their required
checks, including sequence gates and real integration/platform rows. These are
planned obligations, not assertions that those tasks or checks are complete.
Queuetie alone owns live task status, prerequisites, deferrals and sequence history.

Delivered test references identify existing source definitions and their limited
scope. They are statically resolved without importing tests, and are not execution
evidence. “None yet” means the future owners must supply their required checks;
it never waives verification. Every full-product requirement retains production
status `pending`, even where a parser, pure domain or bootstrap facet is implemented.
Actual retained runs belong under `verification/` and do not change this crosswalk
into a second completion tracker.

| ID | Required capability | Implementation owners | Planned verification | Verification owners | Delivered test references (limited scope) |
|---|---|---|---|---|---|
| R01 | Readable catalogue and native implementation tracker | 01.01, 01.02, 01.05 | Lossless parser and native tracker checks | 01.01, 01.02, 01.05, G01.1 | tests/test_catalogue_parser.py::CatalogueParser.test_repository_example — Authored Markdown parser subset; complete authoring proposals remain planned; tests/test_profile_resolution.py::ProfileQualification.test_runtime_row_omission_does_not_remove_required_matrix_obligation — Frozen authored profile population and missing required runtime rows; stored/public lifecycle remains planned; tests/test_catalogue_authoring.py::Proposals.test_references_cannot_dangle — Whole-proposal validation, explicit inert import and file publication; CLI and stored proposals remain planned |
| R02 | Local workspace state and evidence outside Git | 02.02, 03.02 | No evidence Git commits/refs and external root checks | 02.02, 03.02, G02.1, G03.1 | None yet |
| R03 | Stable qualification cases and candidate revisions | 05.01, 03.06 | Multiple immutable candidate histories | 05.01, 03.06, G05.1, G03.1 | tests/test_domain_contracts.py::DomainContracts.test_candidate_identity_is_not_projection_equality — Pure candidate identity; persistent case histories remain planned |
| R04 | Exact effective staged/commit inputs | 03.03, 12.01 | Partial staging and actual commit mode matrix | 03.03, 12.01, G03.1, G12.1, 19.03 | None yet |
| R05 | Branch and destination-bound merge qualification | 13.01, 13.02 | Source/destination movement and integration tree tests | 13.01, 13.02, G13.1, 19.03 | None yet |
| R06 | Generic non-Git action flow | 11.05 | Local artifact publication verifier | 11.05, G11.1 | tests/test_action_conformance.py::ArtifactConformance.test_digest_identity_is_the_qualified_content — Local artifact publication through the shared adapter protocol and conformance harness; hosted release integrations are not included |
| R07 | Message, file and directory evidence | 04.01, 04.02 | Owned byte capture and full directory manifests | 04.01, 04.02, G04.1 | None yet |
| R08 | Imported versus observed provenance | 04.05, 10.05 | Forged provenance and stale report negative controls | 04.05, 10.05, G04.1, G10.1 | None yet |
| R09 | Immutable attempts/results and explicit current selections | 05.02, 05.03 | Out-of-order results and no historical-pass laundering | 05.02, 05.03, G05.1 | tests/test_domain_contracts.py::DomainContracts.test_outcome_does_not_imply_clearance — Pure distinction between recorded success and clearance; tests/test_domain_contracts.py::DomainContracts.test_new_failure_never_falls_back_or_hides_behind_select_false — Pure explicit selection without historical fallback |
| R10 | Targeted, subset and all-instance reset | 07.01, 07.02, 08.03 | Some/all/pending reset and exact retries | 07.01, 07.02, 08.03, G07.1, G08.1, 19.02 | tests/test_domain_contracts.py::DomainContracts.test_reset_exact_pending_optional_population_and_history — Pure reset proposals; durable CLI publication remains planned |
| R11 | Pre-reset late runs/imports cannot clear new epochs | 07.02, 07.04 | Barrier-controlled run/reset/finish and batch laundering | 07.02, 07.04, G07.1, 19.04 | tests/test_domain_contracts.py::DomainContracts.test_late_result_cannot_clear_reset_epoch — Pure late-result barrier; process and batch integration remain planned |
| R12 | Integration-only edit preserves independent unit clearance | 06.03, 06.05 | I02 real Git and workspace counterparts | 06.03, 06.05, G06.1, 19.02, 19.03 | tests/test_domain_fixtures.py::FixtureVocabulary.test_current_clearance_keeps_original_candidate_provenance — Admitted equal projections only; real capture and Git independence remain planned; tests/test_invalidation_refresh.py::SelectiveInvalidation.test_integration_only_edit_keeps_unit_current — Real staged captures with declared inputs and computed projections; integration-only edits keep unit current |
| R13 | Shared files, new paths and non-content changes invalidate | 06.02, 06.04 | Add/delete/rename/mode/type/symlink/lockfile matrix | 06.02, 06.04, G06.1, 19.01 | None yet |
| R14 | Unknown coverage and incomplete inputs fail conservatively | 06.04 | Unknown new config and incomplete inventory | 06.04, G06.1 | tests/test_domain_contracts.py::DomainContracts.test_unknown_required_input_cannot_qualify — Pure unknown-input refusal; coverage compiler remains planned; tests/test_invalidation_refresh.py::SelectiveInvalidation.test_unclassified_root_file_leaves_neither_silently_current — Unclassified root file classified unknown and applied to required gates through the shared evaluator |
| R15 | Separate readiness/order/result dependencies | 01.03, 05.05, 07.03 | Mixed-edge diamonds and independent resets | 01.03, 05.05, 07.03, G01.1, G05.1, G07.1 | tests/test_domain_contracts.py::DomainContracts.test_requires_blocks_readiness_without_staling_and_after_does_neither — Pure readiness and ordering distinction; tests/test_graph_contracts.py::GraphContracts.test_consumed_readiness_blocker_does_not_become_fictional_staleness — Authored graph binding and independent readiness versus certification validity; durable lifecycle remains planned; tests/test_qualification_readiness.py::Graphs.test_diamond_with_mixed_edges_and_unrelated_checks — Case-level readiness over stored results, decisions, current evidence and transitive consumes staleness |
| R16 | Policy revisions and explicit changed obligations | 01.04, 07.05 | No silent scope narrowing or stale policy reuse | 01.04, 07.05, G01.1, G07.1 | tests/test_policy_revisions.py::PolicyRefreshes.test_removing_a_required_gate_needs_the_exact_scope_decision — Pure frozen revisions, stale old-contract results and exact scope decisions; stored receipts and reset composition remain planned |
| R17 | Waivers and not-applicable distinct from passes | 05.04 | Epoch/expiry/predicate disposition matrix | 05.04, G05.1 | None yet |
| R18 | Public temporary-script Python API | 09.01, 09.05 | Installed scripts without private imports | 09.01, 09.05, G09.1, 09.06, 19.02 | tests/test_bootstrap.py::Bootstrap.test_public_api_values_and_typed_errors — Bootstrap introspection only; scripting ledger services remain planned; tests/test_api_v1.py::PublicApi.test_script_outside_the_checkout — Installed-script use of api.v1 (open, snapshot, evidence staging, batch preview/apply/replay); the JSON protocol and full scripting gate remain planned |
| R19 | Language-neutral whole-request bulk protocol | 09.02, 09.03, 09.04 | Invalid final operation and concurrent exact retries | 09.02, 09.03, 09.04, G09.1, 09.06, 19.02, 19.04 | None yet |
| R20 | Read-only explanations, previews and live invalidation | 06.06, 08.04, 18.04 | No watcher/hook required and no-write sentinels | 06.06, 08.04, 18.04, G06.1, G08.1, G18.1 | tests/test_domain_contracts.py::DomainContracts.test_inspection_is_read_only — Pure supplied-fact inspection; filesystem sentinels remain planned; tests/test_cli_inspection.py::Inspection.test_pagination_counts_and_independence_from_readiness — CLI status, history and evidence views over a real state root; paging never changes readiness; hook-free live invalidation and no-write sentinels remain planned |
| R21 | Optional captured executions and complete test reports | 10.01, 10.04 | Real processes plus missing/zero/skipped case refusal | 10.01, 10.04, G10.1 | tests/test_check_runner.py::IsolatedRunnerChecks.test_independent_inventory_detects_missing_and_duplicate_cases — Development harness only; product execution/report adapters remain planned |
| R22 | Prepare, observe and finalize an action once | 11.02, 11.03, 12.02 | Verified outcome vectors and duplicate observations | 11.02, 11.03, 12.02, G11.1, G12.1 | tests/test_domain_actions.py::ActionContracts.test_pass_current_and_finalized_are_distinct_facts — Pure explicit verifier facts; real external-action observation remains planned; tests/test_action_preparation.py::Preparations.test_prepare_freezes_facts_pins_evidence_and_changes_nothing_else — Stored, pinned, expiring preparations over real repositories; verify/cancel through the CLI; tests/test_action_observation.py::Observation.test_correct_commit_is_observed_and_finalized — Verified git.commit observation and finalization once with exact action-use links; other action kinds remain planned |
| R23 | Recover Git success with pending ledger accounting | 11.04, 12.05 | Crash-after-commit and reset-order ambiguity | 11.04, 12.05, G11.1, G12.1, 19.04 | tests/test_action_reconcile.py::Reconcile.test_external_success_with_missing_ledger_write — Read-only diagnosis and explicit reconciliation of git.commit after real process deaths; reset-order ambiguity in 12.05 remains planned |
| R24 | Optional pre/post/ref hook integration | 14.01, 14.02, 14.03, 14.04, 14.05 | Owned installation and actual hook coverage | 14.01, 14.02, 14.03, 14.04, 14.05, G14.1, 19.03 | None yet |
| R25 | Amend, ff, squash and conflict-specific outcomes | 12.04, 13.03, 13.04 | Real mode-specific action receipts | 12.04, 13.03, 13.04, G12.1, G13.1, 19.03 | None yet |
| R26 | Follow explicit rebase and rewrite lineage | 15.01, 15.02, 15.03, 15.04 | Native maps plus split/drop and missing objects | 15.01, 15.02, 15.03, 15.04, G15.1, 19.03 | None yet |
| R27 | Multiple configurable evidence compaction stages | 16.01, 16.03, 16.04 | Clock-driven lossless then lossy transitions | 16.01, 16.03, 16.04, G16.1, 19.04 | None yet |
| R28 | Deletion, pins and shared-reference safety | 16.02, 16.05, 16.06 | GC/new-pin/action races and payload canary scan | 16.02, 16.05, 16.06, G16.1, 19.04 | None yet |
| R29 | Durable logical publication and exact idempotency | 02.03, 02.04 | Every root/object publication failpoint | 02.03, 02.04, G02.1, 19.04 | None yet |
| R30 | Coherent reads and explicit migrations/rebuild | 02.05, 02.06, 17.02 | Reader/writer barriers and upgrade kills | 02.05, 02.06, 17.02, G02.1, G17.1, 19.04 | tests/test_storage_snapshots.py::PausedWriter.test_readers_around_a_paused_root_publication_see_whole_generations — Barrier-paused real writer, detached snapshots, explicit rebuild and format admission; stored qualification state remains planned |
| R31 | Backup, export, import and integrity | 17.01, 17.03, 17.04 | Reachable-generation round trips and corruption | 17.01, 17.03, 17.04, G17.1, 19.04 | None yet |
| R32 | No hidden code execution, network or privilege claims | 18.01, 18.04 | Positive-controlled import/network/write sentinels | 18.01, 18.04, G18.1, 19.02 | tests/test_bootstrap.py::Bootstrap.test_all_module_imports_are_silent_and_guarded — Bootstrap imports only; full product audit remains planned |
| R33 | Correctness-preserving scale, no silent semantic caps | 06.07, 18.02 | Full-oracle parity and structural work counts | 06.07, 18.02, G06.1, G18.1, 19.01 | None yet |
| R34 | Machine errors, safe text and shell conveniences | 08.05, 08.06 | All command envelope/pipe/editor tests | 08.05, 08.06, G08.1 | tests/test_cli_envelopes.py::Envelopes.test_every_public_command_envelope — Frozen schema-1 envelopes, typed codes and exits, signals and failed output for every current command; shell conveniences and editors remain planned (08.06); tests/test_cli_input.py::StandardInput.test_competing_consumers_are_refused_before_reading — Single stdin consumer, explicit editors with retained drafts and offline bash/zsh/fish completion for the current commands |
| R35 | Real end-to-end, platform and exact-artifact acceptance | 19.01, 19.02, 19.03, 19.04, 19.05, 20.01, 20.02, 20.03, 20.04 | Complete discovery, installed modes and final extraction | 19.01, 19.02, 19.03, 19.04, 19.05, 20.01, 20.02, 20.03, 20.04, G19.1, G20.1 | None yet |
| R36 | History survives reset, policy edits, rewrite and retention | 05.06, 15.04, 16.05 | Original immutable receipts with later annotations | 05.06, 15.04, 16.05, G05.1, G15.1, G16.1, 19.02 | tests/test_domain_actions.py::ActionContracts.test_frozen_receipt_preserves_original_result_and_qualification — Pure immutable receipt; rewrite and retention persistence remain planned |

The machine-readable source is [requirements.json](../spec/requirements.json).
Task 00.04's read-only architecture checker requires the stable R01–R36 identity
set, mandatory capability flags, nonempty known implementation/verification owners,
nonblank verification obligations, existing design documents and resolvable delivered
test definitions. It compares every table cell with the JSON source. A future test
must be represented by its owning task until that test actually exists; do not
invent a file path and present it as delivered coverage.

Detailed acceptance criteria and real dependency/sequence edges are in
[TASKS.md](../TASKS.md). See [testing](testing.md) and
[implementation strategy](implementation-strategy.md) for acceptance boundaries.
