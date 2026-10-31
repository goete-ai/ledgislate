# Completed work

<a id="todo-00-01"></a>
## 00.01 — Establish the package, supported interfaces and import-safe entry points

### Completion recorded 2026-10-03T21:27:15+00:00

Canonical task: [00.01](TASKS.md#todo-00-01). Recorded at HEAD `bb4d728e737d743ff4d2fdfad7ab72b33c5343db`.

<!-- task-completion: 00.01 cycle=9816ff1f80794fa2928c73ee723ebd35 b7dbb1fc4611c7bc095526852c6f28e1f4d2f450f69d307538e7ea73528f77e0 -->
Implemented task 00.01: installable Python 3.11+ standard-library package under
src/ledgislate, with separate domain, application services, storage, filesystem/Git
adapter, execution, public API and CLI namespaces. Static package metadata,
module/console entry points and API introspection share version 0.1.0. Only help,
version and capabilities are advertised; unimplemented ledger/Git commands fail
with exit 2 and typed unsupported_capability errors. The API exposes frozen
RuntimeInfo values and typed LedgislateError/InvalidRequest/UnsupportedCapability
exceptions. No Queuetie code or runtime dependency is packaged.

Focused evidence: verification/00.01/attempt-002/result.json and adjacent logs,
source-tests.json and installed-tests.json. Command:
$TMPDIR/ledgislate-00.01-build-env/bin/python -B tools/run_bootstrap_checks.py
--output-dir verification/00.01/attempt-002

Actual environment: CPython 3.14.5, macos-host-a; build 1.6.1,
setuptools 84.0.0, pip 26.1.1. All 12 source and all 12 installed test methods
passed, with matching discovery/execution and zero failures, errors or skips.
Installed probes used both python -m ledgislate and the console script outside
the checkout, after hiding both build source directories. Installation used
--no-index --no-deps --no-compile into a fresh virtual environment.

Built the wheel from the actual extracted sdist and verified every package byte
against the recorded source inputs. Metadata requires Python >=3.11 with no
Requires-Dist entries. Version/capabilities agree across source, library,
distribution metadata and installed module/console entry points. Exact source,
test, metadata, runner and documentation hashes are in the report; original,
snapshot and extracted inputs remained unchanged.

sdist ledgislate-0.1.0.tar.gz SHA-256:
f837b253339a83f830acaef568c8110d3fad6f910c870911bcda30840ee41838
wheel ledgislate-0.1.0-py3-none-any.whl SHA-256:
3db0d372718b3714717aa7af5f41d65ebd1d6b06624bef227411aeeed76a1d05

Guarded fresh-process tests cover imports, help, version and capabilities without
workspace discovery, project/configuration reads, application writes, user-code
loading, network or subprocess execution. Eleven independent positive controls
prove the sentinels detect forbidden actions. Python's necessary package/stdlib
imports are allowed; -B disables interpreter-owned bytecode caches. A real focused
regression exposed argparse's implicit locale lookup; replacing it with the small
exact bootstrap parser resolved it. Failed attempts and their input identities
are retained under verification/00.01/development-*.

Updated README, CLI/API/architecture/decisions/testing/implementation docs. The
structural validator now uses maintained TASKS definitions and actual completion
counts; --initial-scaffold retains the archival seed checks. Command
python3 -B -m unittest discover -s tests -p test_bundle.py -v passed 15 tests.
python3 tools/validate_bundle.py and git diff --check passed. The scaffold test
runner keeps runtime bootstrap tests in their separate evidence category.

Limits: this is bootstrap acceptance only. No ledger services, real Git actions,
storage/publication implementation, sequence acceptance gates, supported-platform
release claims or license decision are included. Python 3.11 and other release
matrix environments were not executed here; those remain task 20.01 obligations.
Temporary build artifacts were used for verification and removed, not published.
<!-- /task-completion: 00.01 cycle=9816ff1f80794fa2928c73ee723ebd35 b7dbb1fc4611c7bc095526852c6f28e1f4d2f450f69d307538e7ea73528f77e0 -->

<a id="todo-00-02"></a>
## 00.02 — Turn the design invariants into executable domain contracts

### Completion recorded 2026-10-03T21:43:33+00:00

Canonical task: [00.02](TASKS.md#todo-00-02). Recorded at HEAD `80baee1491e9e0a3738b0381fe2e8c1c93fb50f5`.

<!-- task-completion: 00.02 cycle=0710bc657ee7439f92c0477ef9e94a93 ffc57d3cd7fd71ae77f76e70a70d3c29b29f56e66ed67fa3327f927f2fb8a81d -->
Implemented task 00.02's executable production domain contracts in
src/ledgislate/domain/contracts.py and src/ledgislate/domain/actions.py, with
typed Conflict/NotReady failures. Immutable values preserve result identity,
original candidate, origin, epoch, projected inputs and consumed selections.
Evaluation separates recorded outcome, current applicability and profile
readiness, accounts for every supplied obligation/input and traverses finite
readiness graphs iteratively. Result recording preserves history and prevents
old-epoch completion, hidden current failure or failure-baseline revert from
restoring obsolete clearance. Reset proposals validate captured revisions and
the whole target set, advance exact epochs including pending/optional targets,
clear selections and retain history without partial input mutation.

Action preparation freezes the complete policy/candidate/population/result/input
snapshot. Observation uses an explicit trusted outcome-verifier port and logical
ordering witness bound to that snapshot. Caller IDs alone cannot qualify actions;
unknown/overlapping ordering remains unresolved or unqualified while preserving
actual external success. Finalization consumes frozen verified facts, so a valid
observation before a later reset remains finalizable and historical receipts are
immutable. No external action is executed or retried by these domain operations.

Added independent production regressions, all 40 delivered fixture cases,
deterministic action/reset/dependency witnesses, retained randomized replay and
isolated source-mutation controls. Updated README, architecture, implementation
strategy, testing, development tooling and the new doc/domain-contracts.md with
the exact delivered boundary. MANIFEST.in includes domain checks and their
independent fixture inputs in source distributions; runtime imports remain
standard-library-only and do not import Queuetie or specification code.

Final verification commands and outcomes, run from the repository root:

- `python3 -B tools/run_domain_checks.py --output-dir verification/00.02/attempt-002`
  exited 0. 87/87 domain methods passed: 21 direct domain regressions, 44 fixture
  adapter/stable-ID/expectation tests covering I01–I40, 3 seeded replay methods
  (seeds 7, 41, 20261003; 200 transitions each), and 19 action-contract methods.
  The affected source bootstrap suite passed 12/12 methods. There were no skipped,
  missing or errored cases. Twelve isolated negative controls, one for each
  foundational invariant's documented domain facet, each executed its specified
  baseline-passing test and exited 1 with an assertion failure, no errors/skips.
  Deliberately broken variants were detected; their behavior is not called passing.
- Exact commands, discovered/executed case IDs, outcomes, mutation source and
  failing tracebacks are in verification/00.02/attempt-002/report.json and its
  domain, bootstrap and negative-controls directories. The report SHA-256 is
  15359ec09759586d59a3e2dc554aa603c74cac3037e658ee1e7dabaa0a6838d2.
  Its 64-entry manifest binds runtime, tests, original fixtures, runner, build
  metadata and design documents to verbatim `inputs/<original-path>.input` bytes.
  The runner checked unchanged source and copied inputs; a separate read-only
  review checked all current and retained hashes again with zero mismatch.
- `python3 -B tools/validate_bundle.py` exited 0, checking maintained task/design
  structure, 132 items, 21 sequences, 36 requirements, document links and 40 cases.
  Its structural pass is separate from production acceptance.
- `git diff --exit-code -- spec/invalidation-cases.json spec/reference_model.py`
  exited 0. Original fixture IDs, expectations and reference algorithms were not
  rewritten to match production behavior. Production tests use the delivered
  selector model only in test input admission, never to calculate expected results.
- `git diff --check -- . ':!DONE.md' ':(glob,exclude)verification/**/*.log'`
  exited 0 for tracked authored changes. Generated journal whitespace and raw
  historical logs are not rewritten to satisfy formatting checks.
- `../queuetie/queuetie --root . check --strict-evidence --generated`
  exited 0 before closure with no warnings. Completion is recorded using this
  UTF-8 file through native done; the post-completion strict/generated validation
  and maintained-view checks are retained separately in verification/00.02/closure.json.

Actual executed environment: CPython 3.14.5 (Clang 21.0.0), macos-host-a.
No other Python/platform row is inferred. This item has no unavailable required
environment. Python 3.11+ remains the runtime target; actual release platform and
version qualification remains task 20.01 and relevant sequence/release gates.

Retained failures and fixes: verification/00.02/development-revert-001 contains
the exact pre-fix source/test bytes and failing old-baseline failure/revert
regression, now also exercised by replay. Review additionally fixed select=False
concealing a current failure, None bypassing reset revision validation, incomplete
empty-profile action admission and ordinary substitution of verified observation
facts. The first action suite had three test-call TypeErrors; its actual output
and missing pre-run input-manifest limitation are retained in
development-actions-001. That exploratory run is not exact-source acceptance;
the fresh final run covers all corrected inputs. attempt-001's full focused pass
and the subsequent document-validator failure are preserved; verbatim Markdown
snapshots were being interpreted as live pages. Their bytes were losslessly
renamed, the runner now stores .input evidence directly, and attempt-002 repeated
acceptance with the final reporter. No old passing row was silently combined
with changed production inputs.

Scope limitations: these are actual pure production operations over admitted
synthetic projections and a verifier test port, not a reference-model-only
implementation. They do not verify real Git/candidate capture, compile production
selectors, establish durable publication/order or request deduplication, pin or
retain stored evidence, close a stored case, or expose ledger commands. INV-06
checks atomic rejected proposals, INV-09 checks conservative missing-evidence
and provenance behavior, and INV-12 checks independence from files/Git; their
full integrated guarantees remain pending later owners. No installed-wheel,
concurrency, Git integration, retention lifecycle or unexecuted platform result
is claimed. Task 00.03, task 00.04, G00.1 and all later required tasks/gates remain
pending. Development Queuetie remains external at ../queuetie.
<!-- /task-completion: 00.02 cycle=0710bc657ee7439f92c0477ef9e94a93 ffc57d3cd7fd71ae77f76e70a70d3c29b29f56e66ed67fa3327f927f2fb8a81d -->

<a id="todo-00-03"></a>
## 00.03 — Create test isolation, process barriers and exact-input reporting

### Completion recorded 2026-10-03T22:04:56+00:00

Canonical task: [00.03](TASKS.md#todo-00-03). Recorded at HEAD `5e549ee34a9c62adc9e60a1ee7083cb47451036e`.

<!-- task-completion: 00.03 cycle=5e66e115173f40e9b9df742044524f17 f4e83e7d4a35c2236f98a1ec4249c31e963c374b7d1c95e4fe5fbc8a7fef0e5e -->
Implemented task 00.03's reusable development verification harness in tools/checks
and tools/run_checks.py. It supplies temporary workspaces and real Git repositories
outside the source root; isolated home, temporary and Git configuration; explicit
clocks and sequential IDs; named IPC barriers and fault checkpoints; bounded
process groups, signal/timeout outcomes and cooperative nested-helper cleanup.
Git commands retain actual commands and output. Unsafe fixture paths and links
are refused. Concurrency assertions use IPC witnesses, not arbitrary sleeps.

The runner retains complete selected source/test trees and its own implementation
before execution, including content-addressed bytes, modes, directory populations
and link targets. Fresh isolated interpreters execute materialized copies. Strict
flushed journals account for discovered, started and executed IDs, source origins,
terminal outcomes, fixtures and subtests. An optional independent expected-ID
inventory detects cases absent from discovery. Empty, missing, malformed,
interrupted, skipped, unavailable or drifted required rows cannot pass. Original,
materialized and harness inputs receive before/after comparisons; root Queuetie
files receive independent byte-identity guards without interpreting tracker state.
Interrupted controllers leave a nonpassing report. No ledger under test certifies
these checks. Runtime src/ledgislate remains independent of the development
harness and the external Queuetie checkout.

Updated README, architecture, implementation strategy, testing and tooling
documentation, added doc/verification-harness.md, and included the development
runner/modules/regressions in MANIFEST.in. No later consumer is claimed delivered.

Verification commands, run from the repository root:

- `python3 -B tools/run_checks.py --root . --output-dir verification/00.03/attempt-002 --input src --input tests --input tools/checks --input tools/run_checks.py --input spec --input doc --input README.md --input MANIFEST.in --input pyproject.toml --module test_check_isolation --module test_check_process --module test_check_reporting --module test_check_runner --require-command git --timeout 120`
  exited 0: 100/100 discovered, started and executed methods passed (25 isolation,
  24 process, 36 reporting, 15 runner), no missing/skipped/errored cases or protocol
  errors. Actual production domain record/reset/late-result behavior was exercised
  through a fresh worker, alongside real subprocess failures, SIGTERM/SIGKILL,
  timeouts, fault checkpoints and missing executable prerequisites.
- Final verification/00.03/attempt-002/report.json binds the 101-entry selected
  input manifest and 8-entry harness manifest (including directories) to 85 input
  objects and 7 harness objects. Original source, copied inputs, original/frozen
  harness and source-root tracker hashes were unchanged. Report SHA-256:
  04baaef71b2f677ea46cce0eb0c18c5093990f0bbf3be3b3d4707bb392a4769d.
  events.jsonl retains all case IDs/outcomes; inputs, harness-inputs, worker and
  artifacts retain exact bytes, command arguments, working directories, raw logs,
  exit codes, signals and timeouts. Seventeen actual nested runner rows include
  zero discovery, missing/duplicate expected IDs, failures/skips, source and copy
  drift, fixture tracker mutation, missing prerequisites, killed/timed-out workers
  and a leaked helper. Required negative rows remain explicitly nonpassing.
- `python3 -B verification/00.03/audit.py > verification/00.03/audit.json`
  exited 0: current manifests match retained inputs, all retained object bytes
  verify, an independently extracted authored inventory matches all 100 reported
  IDs, and all 77 registered process groups are inactive. Independent read-only
  implementation/evidence reviews found no remaining item acceptance gap.
- `python3 -B tools/validate_bundle.py` exited 0 for task/design structure,
  132 tasks, 21 sequences, 36 requirements, document links and 40 fixture cases.
  Structural validation is separate from the executable acceptance above.
- `git diff --check -- . ':!DONE.md' ':(glob,exclude)verification/**'` exited 0
  for tracked authored changes. Generated journal whitespace and verbatim
  historical evidence are preserved.
- `../queuetie/queuetie --root . check --strict-evidence --generated`
  exited 0 before completion. Native done consumes this actual UTF-8 file; the
  post-completion strict/generated check and maintained-view validation are
  retained separately in verification/00.03/closure.json.

Retained failed attempt: the same run_checks.py command using output directory
verification/00.03/attempt-001 exited 1 (88 discovered/started, 87 passed, one
failed). The regression exposed a successful worker exit for a skipped required
case, even though the parent report already rejected the row. Fixed worker
completion and exit accounting. Review additionally fixed inherited-pipe Git
timeouts, Git fixture leaf symlinks, ambient inherited/decorated callable origins
and cleanup of registered helpers when workers die. The complete final run uses
all revised inputs; no prior passing row substitutes for changed-code evidence.

Actual environment: CPython 3.14.5 (Clang 21.0.0), macos-host-a, Git 2.54.0
at /opt/homebrew/bin/git. No unavailable required item environment remains. The
Python 3.11+ runtime target is unchanged; other release Python/platform rows were
not executed and remain task 20.01 obligations. Process checks require POSIX.
Cleanup signals owned cooperative groups and reaps direct children; it is not a
hostile-code sandbox or PID-reuse defense. Controlled worker-kill checks occur
after process registration. The spawn-before-registration interval and an
uncontrolled root-controller hard kill do not have an automatic cleanup guarantee;
an incomplete report still cannot pass. Input guards establish retained execution
bytes and boundary identities, not continuous surveillance or a transitive import
dependency audit. Installed wheels, production Git actions, durable publication,
storage recovery, G00.1 and later integration/release gates remain pending. All
tracking uses ../queuetie/queuetie --root .; Queuetie is not vendored.
<!-- /task-completion: 00.03 cycle=5e66e115173f40e9b9df742044524f17 f4e83e7d4a35c2236f98a1ec4249c31e963c374b7d1c95e4fe5fbc8a7fef0e5e -->

<a id="todo-00-04"></a>
## 00.04 — Enforce architecture boundaries and maintain the requirement crosswalk

### Completion recorded 2026-10-03T22:15:51+00:00

Canonical task: [00.04](TASKS.md#todo-00-04). Recorded at HEAD `8fd32763f5c0f00f0b5443c22708225b6381a171`.

<!-- task-completion: 00.04 cycle=fec87dcf71924c6a94a248a66a7149b7 c81faf143d6225b5229307946b10a30a3e79f65ee28d1165f2506b7efcfa6a48 -->
Implemented task 00.04 in tools/architecture and tools/check_architecture.py with
focused regressions, retained mutation controls and documentation. These are
executable development validators; src/ledgislate runtime behavior is unchanged.

The read-only AST checker inventories actual runtime modules and import edges,
including relative imports, reexports and package initializers. It enforces pure
domain/port dependencies, CLI/API peer separation, runtime/development separation,
explicit standard-library dependency metadata and the current file-based-state
database exclusion. Unknown layers, unresolved imports and uninspectable dynamic
loading fail with exact source diagnostics. Maintained README/doc/spec/example/tool
Markdown checks now cover local file targets, fragments, references, images and
HTML links while excluding code examples and historical raw snapshots.

The schema-2 requirement crosswalk preserves all original R01–R36 identities,
meanings, implementation owners, design references and planned verification
descriptions. Every capability is explicitly required and has concrete verification
owners. Fourteen references resolve to delivered tests with limited scopes; they
are not execution claims. Reset, selective invalidation, bulk scripting and evidence
lifecycle remain first-class requirements. Full-product production status remains
pending. JSON and Markdown crosswalks must agree; no tracker logic is recreated.

A fresh-process probe exercises the actual public runtime_info factory. Complete
export/field/slot/public-attribute inventories, immutable nested payloads, frozen
assignment and detached values prevent ordinary client edits or a frozen-field
bypass from altering other or future reports. Deliberate cached reports, mutable
capabilities and extra service-owned fields/attributes are rejected. Source API,
import and independently positive-controlled bootstrap sentinels verify that the
delivered surface needs no daemon/database, network, discovery or application
writes. Future ledger snapshots and services remain their own implementations.

Updated README, architecture, API, implementation strategy, requirements, testing,
tooling and the new doc/architecture-checks.md. MANIFEST.in includes the development
checker, helpers, focused regressions and requirement crosswalk in source payloads;
no installed-artifact claim is made here. Runtime and development remain independent
of external Queuetie and require no added third-party runtime dependencies.

Exact verification, run from the repository root:

- `python3 -B tools/run_checks.py --root . --output-dir verification/00.04/attempt-002 --input src --input tests --input tools --input spec --input doc --input examples --input README.md --input MANIFEST.in --input pyproject.toml --input TASKS.md --input TODO.md --input DONE.md --input verification/README.md --input verification/00.04/expected-ids.json --expected-ids verification/00.04/expected-ids.json --module test_architecture_imports --module test_architecture_links --module test_architecture_requirements --module test_architecture_reports --module test_architecture_cli --module test_bootstrap.Bootstrap.test_public_api_values_and_typed_errors --module test_bootstrap.Bootstrap.test_all_module_imports_are_silent_and_guarded --module test_bootstrap.Bootstrap.test_sentinels_have_independent_positive_controls --timeout 120`
  exited 0. All 85 expected/discovered/started/executed methods passed: 31 imports,
  19 links, 24 requirements, 5 public reports, 3 architecture command and 3 bootstrap
  methods. No missing, unexpected, skipped, errored or protocol-invalid rows. The
  actual command checked 18 modules/43 recorded edges, 41 maintained documents,
  198 local links/5 fragments, 36 capabilities and 14 delivered test references.
- verification/00.04/attempt-002/report.json SHA-256 is
  b9c5e28b52bb78703c72f13dedb7e0289a763a622195802d1d2687de96a39eb6.
  Its 140-entry input manifest and 8-entry harness manifest retain 118 and 7 exact
  content-addressed objects respectively. events.jsonl and artifacts retain actual
  IDs, commands, argv, working directories, mutation bytes, checker diagnostics,
  process logs/exit facts and original/copied input hashes. Input populations,
  modes, original/frozen harness and root tracker identities remained unchanged
  during testing. Every declared negative variant remained a nonpassing checker
  row. No registered helper required cleanup after the final suite.
- `python3 -B verification/00.04/audit.py > verification/00.04/audit.json` exited 0:
  exact retained objects, the independent authored 85-case inventory and current
  nontracker input identities match. Read-only peer reviews verified the concrete
  forbidden-edge, broken-link and missing-owner rejections, original requirement
  preservation and the corrected public-report controls.
- `python3 -B tools/validate_bundle.py` exited 0: 132 task definitions, 21 sequences,
  36 requirements, maintained document links and 40 fixture cases. This is separate
  structural evidence, not a production or sequence acceptance result.
- `git diff --check -- . ':!DONE.md' ':(glob,exclude)verification/**'` exited 0 for
  tracked authored changes; historical raw evidence and native journal formatting
  are preserved.
- `../queuetie/queuetie --root . check --strict-evidence --generated`
  exited 0 before completion. Native done consumes this actual UTF-8 message.
  Post-completion validation and native pending/journal views are retained in
  verification/00.04/closure.json. Native closure updates the captured tracker
  files after testing; that is distinct from source/test input drift.

Failed checks and fixes: attempt-001 retains the original 83-method pass. Review
then found that known-field checks could miss a new mutable report field. Ran
`python3 -B tools/run_checks.py --root . --output-dir verification/00.04/development-report-shape-001 --input src --input tests --input tools --input spec --input doc --input examples --input README.md --input MANIFEST.in --input pyproject.toml --input TASKS.md --input TODO.md --input DONE.md --input verification/README.md --module test_architecture_reports.PublicReportContracts.test_additional_service_owned_mutable_payload_is_rejected --timeout 120`
which exited 1, one method failed with "ValueError not raised". The exact pre-fix
checker, modified production copy and wrongly successful child probe are preserved.
Fixed complete field/slot/public-attribute inventory validation and added both
extra-field and public-attribute regressions. The final 85-case run uses all revised
inputs; the old pass is not substituted for final acceptance.

Actual environment: CPython 3.14.5 (Clang 21.0.0), macos-host-a, Git 2.54.0.
No required 00.04 environment is unavailable. Other interpreters/platforms were not
executed; Python 3.11+ remains the runtime target and release matrix task 20.01 stays
pending. Static import checks are architectural constraints, not arbitrary effect
tracing or a hostile-code sandbox. Link checking uses the documented maintained
Markdown forms and does not fetch remote links or implement every renderer
extension. Test references establish ownership only. Installed distributions,
future mutable ledger snapshots, actual storage/Git operations, full G00.1
integration and later acceptance gates retain their required verification.
<!-- /task-completion: 00.04 cycle=fec87dcf71924c6a94a248a66a7149b7 c81faf143d6225b5229307946b10a30a3e79f65ee28d1165f2506b7efcfa6a48 -->

### Completion recorded 2026-10-03T22:51:28+00:00

Canonical task: [00.04](TASKS.md#todo-00-04). Recorded at HEAD `63612e2276995de4baa395fb68549bb14e40da9b`.

<!-- task-completion: 00.04 cycle=c23c482772a94f2caed119b3a8eea9cd bb4299ac3d5a7379df9c5e579850fc890da5bfe2e8308d102b7f46604eb98f07 -->
Correct the completed 00.04 document-link checker after task 01.01 exposed a real lexer defect. Native reopening also reopened affected foundation gate G00.1; original completion cycles and evidence remain retained.

The comment masker now recognizes inline backtick spans before interpreting HTML comment openers, while still allowing real comments containing backticks to end at their closing delimiter. This preserves heading slugs and subsequent link checks. Two production-checker regressions exercise both valid documents and deliberately broken links/comment-hidden headings. The import graph, immutable public report surface, required R01–R36 ownership and negative controls remain intact; the R01 crosswalk adds only a limited parser witness, not a whole-product completion claim.

Exact verification command from the repository root:

`python3 -B tools/run_checks.py --root . --output-dir verification/01.01/attempt-002 --input src --input tests --input tools --input spec --input doc --input examples --input README.md --input MANIFEST.in --input pyproject.toml --input TASKS.md --input TODO.md --input DONE.md --input verification/README.md --input verification/01.01/expected-ids.json --expected-ids verification/01.01/expected-ids.json --module test_catalogue_parser --module test_catalogue_editing --module test_catalogue_files --module test_architecture_imports --module test_architecture_links --module test_architecture_requirements --module test_architecture_reports --module test_architecture_cli --module test_bootstrap.Bootstrap.test_all_module_imports_are_silent_and_guarded --module test_bootstrap.Bootstrap.test_sentinels_have_independent_positive_controls --timeout 120`

Exit 0: all 161 expected/discovered/started methods passed, comprising 75 catalogue, 84 architecture and two guarded bootstrap methods. Architecture checks include the real command, forbidden import, missing requirement owner and broken-link negative controls. No skips, missing, unexpected, errored or protocol-invalid rows. Original source and tracker bytes stayed unchanged during the run. Exact inputs and harness bytes are in attempt-002/inputs and harness-inputs; events.jsonl, report.json, process and artifacts retain every outcome and subprocess detail. Report SHA-256: c5295942f4d1b01bf19c31c3d3db9c9a81a22f2e69e87102277d82a08e9453b2.

The initial failed attempt-001 remains untouched: 153 passed, two errors and one failure out of 156, all three failures caused by the link lexer defect. Original 00.04 evidence under verification/00.04 remains valid historical evidence, not rewritten to imply this fix was tested then.

Environment: macos-host-a, Python 3.14.5. No other platform or installed row is claimed by this focused run. G00.1 remains reopened until its actual source/installed gate runs and every native implementation prerequisite is complete. Runtime Python 3.11+ has no added third-party dependency; developer Queuetie stays external.
<!-- /task-completion: 00.04 cycle=c23c482772a94f2caed119b3a8eea9cd bb4299ac3d5a7379df9c5e579850fc890da5bfe2e8308d102b7f46604eb98f07 -->

<a id="todo-g00-1"></a>
## G00.1 — Accept executable implementation foundations

### Completion recorded 2026-10-03T22:36:03+00:00

Canonical task: [G00.1](TASKS.md#todo-g00-1). Recorded at HEAD `f70f9f56e7d5f4b0ddf11ba603682369f6782533`.

<!-- task-completion: G00.1 cycle=b0774c3e289d44488200f05de536e9aa 0d7c7662b75e25523f54ed9130c27ba252f3a9928091ab1e6be327648c03bdb5 -->
Complete only G00.1: Accept executable implementation foundations.

Implemented the sequence gate in tools/run_foundations_checks.py and
tools/foundations/{build,inventory,runner}.py, with tests/foundations_worker.py
and four focused test_foundations_* modules. The gate freezes exact runtime,
test, fixture, tool and document inputs; independently inventories required
cases; uses the shared isolated/process/journal harness; builds a real sdist,
builds its wheel from the extracted sdist and installs offline in a fresh venv.
Installed test inputs contain no src, all temporary source/build package paths
are hidden, and actual runtime module origins and payload hashes bind installed
execution to the verified wheel. MANIFEST includes the required development
inputs. README, tools documentation, document index, testing/implementation
strategy and doc/foundations-gate.md describe the executable gate and its limits.
No runtime dependency or new public ledger capability was added.

Integrated source and installed scenarios exercise public API and module/console
entry points, immutable detached reports and typed unsupported/invalid-request
failures. Production-domain scenarios combine recording, reset epochs, late
completion and observed action failure/success with independent authored facts.
Named IPC orders actual subprocess transitions; a separate kill at an acknowledged
checkpoint retains interruption with no later transition. Architecture checks
inspect exact runtime bytes and captured requirement/link metadata. These checks
exercise delivered production code; reference-model results do not substitute.

Exact successful command, from the repository root:

    python3 -B tools/run_foundations_checks.py --output-dir verification/G00.1/attempt-005 --build-python $TMPDIR/ledgislate-00.01-build-env/bin/python

Exit 0. All 327 source tests passed: 12 bootstrap, 87 domain, 100 harness,
82 architecture and 46 gate regressions. All 107 installed tests passed:
12 bootstrap, 87 domain and eight integrated checks. Both rows have exact
expected/discovered/started/terminal accounting, no skips, missing cases, errors
or protocol failures. I01–I40 and replay seeds 7, 41, 20261003 with 200 transitions
each execute against real domain code. Each INV-01 through INV-12 control retains
an isolated exact mutation and a baseline-passing witness; each executes exactly
one intended assertion failure with exit 1 and no error, skip or missing outcome.

All six build/probe commands exited 0; their full argv, working directories,
stdout/stderr and outcomes are retained in attempt-005/build/build-report.json
and sibling command directories. Actual build flags include --no-isolation;
fresh installation uses --no-index --no-deps --no-compile. Wheel runtime contents
are exactly the eighteen captured package files, with correct distribution and
console metadata, Python >=3.11, no runtime dependencies and complete SHA-256
RECORD. Installed identity confirms Queuetie absent. All root/frozen/runtime input,
tracker-byte and final artifact checks pass. All 145 registered process groups
are inactive; final cleanup has no leaked groups.

Primary evidence: verification/G00.1/attempt-005/report.json,
inputs/manifest.json and objects/, source/ and installed/ event journals,
row reports, runtime identities and raw integration artifacts, build/ retained
sdist/wheel and generated-metadata-before/after objects, and INV-01 through INV-12
row reports/journals/exact mutated bytes. The root manifest contains 150 entries
and 128 distinct objects. Exact identities:

- Report SHA-256: caaea21f4896bcd6d32825b2c69d496da8487dbb544bdd28c16cba577eb9f464
- Root manifest SHA-256: 4925a594e4114b65908cd6ed6d4888ef3800e53e85ca32f0da04c969e1712ded
- Sdist (205326 bytes): 83e3194387bc2340e9b26a31df22b7dbf85a5f1a20a74570d6264aabd3eb11b1
- Wheel (18611 bytes): f6064387863c7b7736fc44e3cad18fef9975c2206ce18ff68037725f87b721ab

Actual environment: macos-host-a, CPython 3.14.5 and Git 2.54.0. The external
build interpreter reports build 1.6.1, setuptools 84.0.0, pip 26.1.1, packaging
26.3 and pyproject_hooks 1.3.3. Development tooling remains independent of the
Ledgislate Python 3.11+ standard-library runtime and external Queuetie checkout.

Retained failures use the same gate command with output attempt-001 through
attempt-004. Attempt 001 exited 1 before test execution (runner syntax), retained
unchanged inputs then reproduced the identical import failure. Attempt 002 had
322 passing source cases but rejected a Homebrew executable alias. Attempt 003
had 323 passing source cases; attempt 004 had 324. Their sdist and wheel commands
exited 0, then post-wheel metadata comparison rejected generated SOURCES.txt.
No installed or mutation row was claimed for those attempts. Progress-004
corrects the earlier working-tree metadata diagnosis without rewriting history.
Fixes preserve the venv command path while comparing actual executable identity,
and narrowly account for the sdist-generated inventory rewrite. The final run
retains both inventories: only setup.cfg was added. Focused regressions reject
authored source, worker, tool, build-file and other metadata changes, omitted
required inventory entries and altered metadata population. Failed attempts and
prior member completion evidence remain retained and unmodified.

Independent retained-evidence audits executed, with no application test rerun:

    python3 -B verification/G00.1/review_evidence.py > verification/G00.1/review-evidence.json
    python3 -B verification/G00.1/installed-review.py > verification/G00.1/installed-review.json

Both final audits exit 0 and pass. They verify retained input object hashes,
independent journals/inventories, exact archives/runtime bytes, actual installed
origins/public/IPC outcomes, all twelve controls and process cleanup. Their own
initial audit-code mistakes and corrected diagnoses are retained separately;
no product result or captured input was changed to make an audit pass.

Native prerequisites were read via:

    ../queuetie/queuetie --root . status foundations --sequence --json
    ../queuetie/queuetie --root . status G00.1 --context

Exit 0, retained in verification/G00.1/prerequisites.json and
status-before-completion.txt. Members 00.01, 00.02, 00.03 and 00.04 are complete,
with no outstanding G00.1 prerequisite. The sequence/member acceptance crosswalk
is retained in member-review.md. Pre-completion validation commands:

    ../queuetie/queuetie --root . check --strict-evidence --generated
    python3 -B tools/validate_bundle.py
    git diff --check

All exit 0. Receipts: tracker-pre-completion.txt, bundle-before-completion.json
and diff-check.txt under verification/G00.1/. Structural validation reports
132 tasks, 21 sequences, 36 requirements, 37 documents, 918 checked links and
40 cases; it is a separate maintained-structure check, not product acceptance.
HEAD before this task is f70f9f56e7d5f4b0ddf11ba603682369f6782533.
Native done records only this gate; post-completion strict/generated validation
and current status receipts will be retained separately after that operation.

Limitations: only the recorded interpreter/OS executes; no other platform or
release qualification is inferred. Public ledger/storage/Git operations remain
pending. The internal action scenario uses supplied immutable ordering facts and
a test artifact verifier, not a durable publication or recovery adapter. Static
installed architecture checks use a byte-identical inspection copy, while public
report probes execute the actual installation. Cooperative tests/process tracking
are not hostile-code containment. No required G00.1 environment or row is missing,
deferred, skipped or waived, and no subsequent sequence is completed.
<!-- /task-completion: G00.1 cycle=b0774c3e289d44488200f05de536e9aa 0d7c7662b75e25523f54ed9130c27ba252f3a9928091ab1e6be327648c03bdb5 -->

### Completion recorded 2026-10-03T22:53:21+00:00

Canonical task: [G00.1](TASKS.md#todo-g00-1). Recorded at HEAD `63612e2276995de4baa395fb68549bb14e40da9b`.

<!-- task-completion: G00.1 cycle=10838da468f7437395d5be4d4d65f4f5 1d485baf86a241c6a9f3a05e460a8c7b48ce723e62864cd3535191d349249009 -->
Recomplete G00.1 after the native reopening required by the 00.04 document lexer correction discovered during 01.01. This retains the original completion and all its historical evidence; no subsequent sequence is completed here.

The new actual integrated command from the repository root:

`python3 -B tools/run_foundations_checks.py --output-dir verification/01.01/foundations-correction-001 --build-python $TMPDIR/ledgislate-00.01-build-env/bin/python`

Exit 0. All 329 source methods passed (the previous 327 plus two architecture-link regressions); all 107 installed methods passed. Every row has exact expected/discovered/started/terminal accounting, no skipped, missing, unexpected, errored or protocol-invalid result. All twelve INV-01 through INV-12 controls produced the intended single assertion failure, not a harness error. Integrated public API and module/console entry points, typed invalid/unsupported failures, immutable reports, production domain transitions, named subprocess barriers, interruption and source/installed architecture checks executed again. The current catalogue's 75 dedicated methods passed separately in attempt-002; this foundation gate does not substitute for future catalogue sequence acceptance.

A real sdist was built, a wheel built from its extraction, and the wheel installed offline with --no-index --no-deps --no-compile into a fresh venv. Six build/probe commands passed; exact argv, cwd and stdout/stderr are retained in build/build-report.json and command subdirectories. All 21 current runtime files match the frozen sources, wheel RECORD and installed payload. Temporary source/build package paths were hidden during installed execution. Input, tracker-byte, runtime-origin, process cleanup and final-artifact checks passed. Queuetie is absent from the installed runtime, which has no third-party dependency.

Evidence root: verification/01.01/foundations-correction-001. report.json SHA-256: 11120e72fdf6300b251d9d9bc5815219feeae46e79a2966dc1b6197778cf9b0f. Source/installed reports and journals, exact input objects, per-mutant inputs/outcomes, build metadata/artifacts and process registrations are retained beneath it. Sdist SHA-256: a62189a6739d7f2055564263b9a05a0a8a510d54b1f79adf06f2d8f1b90e3885. Wheel SHA-256: 74fe2a06d705ea7b03acbe3d42ccb24f985367ad03c05841b103dbc23c242044.

`../queuetie/queuetie --root . status G00.1 --context` exited 0 after 00.04's corrected completion; its actual output is retained in verification/01.01/foundations-prerequisites.txt. All members 00.01 through 00.04 are complete; no prerequisite remains outstanding.

Environment: macos-host-a, Python 3.14.5, Git 2.54.0; build 1.6.1, setuptools 84.0.0, pip 26.1.1, packaging 26.3 and pyproject_hooks 1.3.3. Only that interpreter/platform ran. Installed rows exercise delivered foundation interfaces, not future public ledger/policy/Git operations. Static installed architecture inspection uses byte-identical package bytes; runtime probes execute the installation. Cooperative process/evidence checks are not hostile-code containment. No required G00.1 row or environment is unavailable, deferred or waived; release-platform qualification remains a separate task.
<!-- /task-completion: G00.1 cycle=10838da468f7437395d5be4d4d65f4f5 1d485baf86a241c6a9f3a05e460a8c7b48ce723e62864cd3535191d349249009 -->

<a id="todo-01-01"></a>
## 01.01 — Parse lossless gate and profile Markdown with strict metadata

### Completion recorded 2026-10-03T22:54:53+00:00

Canonical task: [01.01](TASKS.md#todo-01-01). Recorded at HEAD `63612e2276995de4baa395fb68549bb14e40da9b`.

<!-- task-completion: 01.01 cycle=852a288f686b4a888e0be9517c2f8120 7ae860129cb3774c273b72613cc6db40410974d4884576e8650f06a2f95017b3 -->
Complete 01.01: Parse lossless gate and profile Markdown with strict metadata.

Production implementation lives in src/ledgislate/domain/catalogue.py, services/catalogue.py and adapters/files/catalogue.py. The pure parser returns immutable original bytes, gate/profile definitions, descriptions and half-open UTF-8 byte spans. It recognizes backtick/tilde fences, ordinary comments and indented examples without treating their fake headings as definitions. Template checkbox state is retained only as display information and creates no completion, readiness or result authority.

Metadata admission rejects malformed JSON, recursive duplicate/unknown keys, nonfinite values, wrong/null types, malformed UTF-8 or surrogates, unsafe comment delimiters, duplicate/conflicting/invalid identities and malformed reserved structures. Required gates default conservatively to required=true and candidate binding; omitted evidence acceptance stays unspecified rather than permissive. Missing and explicit-empty optional declarations remain distinct. Stable IDs are separate from Unicode titles and prose; no case folding or Unicode normalization rewrites content.

The application proposal shares the domain parser/editor. Localized changes preserve every unaddressed byte, line ending and checkbox, retain IDs/population, and reject injected or hidden definitions or forged spans. The whole source and replacement are validated before publication. The explicit file adapter checks captured bytes, inode/identity and ordinary mode, refuses stale or unsupported files, prepares a same-directory replacement with preserved owner/group/mode, checks inherited attributes, and atomically replaces the file with failure cleanup. Invalid proposals write nothing; no-op edits preserve inode and modification time. As a lower-level publication primitive it accepts explicitly supplied complete valid replacements; the localized edit service owns stable-ID and unrelated-byte guarantees. This is authored-file editing, not activation or a ledger-generation transaction.

Updated README, format/architecture/implementation/testing guidance, examples status, the new doc/catalogue-parser.md, document index, MANIFEST and R01's narrow delivered test reference. Broader requirement status stays pending. Runtime additions use Python 3.11-compatible standard-library code; external Queuetie is not vendored or imported.

Exact successful focused verification, from the repository root:

`python3 -B tools/run_checks.py --root . --output-dir verification/01.01/attempt-002 --input src --input tests --input tools --input spec --input doc --input examples --input README.md --input MANIFEST.in --input pyproject.toml --input TASKS.md --input TODO.md --input DONE.md --input verification/README.md --input verification/01.01/expected-ids.json --expected-ids verification/01.01/expected-ids.json --module test_catalogue_parser --module test_catalogue_editing --module test_catalogue_files --module test_architecture_imports --module test_architecture_links --module test_architecture_requirements --module test_architecture_reports --module test_architecture_cli --module test_bootstrap.Bootstrap.test_all_module_imports_are_silent_and_guarded --module test_bootstrap.Bootstrap.test_sentinels_have_independent_positive_controls --timeout 120`

Exit 0: all 161 independently inventoried/discovered/started/executed methods passed: 33 parser, 15 localized edit, 27 real-filesystem adapter, 84 architecture and two guarded bootstrap checks. Inputs include the real examples/GATES.md, authored UTF-8/CRLF/BOM/mixed-ending fixtures, malformed/duplicate/comment-delimiter cases, fake fenced headings, immutable and conservative-policy witnesses, and disposable real files at modes 0640/0750. File tests cover stale bytes/mode/inode, symlink/hardlink/special-mode refusal, extended attributes, injected partial-write/flush/open/replace failures and complete cleanup. No missing, unexpected, skipped, errored, unavailable, timed-out or protocol-invalid required row occurred. Source, frozen workspace, harness and tracker bytes remained unchanged during execution.

Evidence is retained in verification/01.01/attempt-002/report.json, events.jsonl, inputs/manifest.json and objects, harness-inputs, process and artifacts. Report SHA-256: c5295942f4d1b01bf19c31c3d3db9c9a81a22f2e69e87102277d82a08e9453b2. The first run (same command with attempt-001) exited 1: 153 passed, two errors and one failure of 156 methods. All 72 initial catalogue methods passed; the three failures exposed an existing Markdown-link checker lexer defect. Both attempts and their exact original inputs remain retained.

Fixed the exposed lexer defect in tools/architecture/links.py with two positive/negative regressions. Native Queuetie reopened 00.04 and required affected gate G00.1 to reopen too, preserving IDs/sequence/history. 00.04 was recompleted using architecture-correction.md after all 84 architecture checks passed. The actual foundation gate was rerun:

`python3 -B tools/run_foundations_checks.py --output-dir verification/01.01/foundations-correction-001 --build-python $TMPDIR/ledgislate-00.01-build-env/bin/python`

Exit 0: 329 source and 107 installed checks passed; all twelve INV mutation controls were detected by the intended assertion failure. A real sdist, wheel-from-sdist and fresh offline installation passed all six build/probe commands and exact 21-file runtime payload checks. Integrated public bootstrap boundaries, typed errors, immutable reports, production domain scenarios, ordered IPC/interruption and architecture checks executed. Report SHA-256: 11120e72fdf6300b251d9d9bc5815219feeae46e79a2966dc1b6197778cf9b0f. Full commands, source/artifact identities, raw outcomes and cleanup receipts are under foundations-correction-001; its completion is recorded natively with foundations-correction.md after live member prerequisites were confirmed. Original G00.1 evidence remains unchanged.

Additional actual commands:

- `python3 -B verification/01.01/review_evidence.py > verification/01.01/review-evidence.json` exited 0: independently verified 95 retained stores, 2,159 object references, 134 unchanged current nontracker inputs, exact case inventories, twelve controls and all 21 current/wheel/installed runtime payloads. This is an evidence integrity audit, not another application or platform test run.
- `python3 -B tools/validate_bundle.py > verification/01.01/bundle-validation.json` exited 0; structural validation only.
- `git diff --check > verification/01.01/diff-check.txt` exited 0.
- `../queuetie/queuetie --root . check --strict-evidence --generated > verification/01.01/tracker-before-completion.txt` exited 0.
- Live `status 01.01 --context` confirms required 00.02 complete and no outstanding prerequisite. Initial selection and progress observations were recorded with native select/note using progress-001.md and progress-002.md. Post-completion status/strict-check receipts are retained separately after native done.

Executed environment: macos-host-a, Python 3.14.5, Git 2.54.0. No other interpreter/platform is claimed; 01.01 has no additional required platform row. The file adapter supports ordinary regular files for cooperating authors: it refuses symlinks, hardlinks, special permission bits and detected extended attributes; ACLs not exposed by the platform remain outside its supported contract. It makes no hostile-concurrency CAS or crash-durable ledger publication claim. Supplied description interiors are verbatim and framing uses the local newline convention; ordinary ATX sections bound acceptance bodies. Profile/matrix resolution, graph validation, policy revisions/activation, full public authoring and catalogue sequence acceptance remain assigned to their later tasks. No missing required 01.01 check is deferred, waived or counted as passed.
<!-- /task-completion: 01.01 cycle=852a288f686b4a888e0be9517c2f8120 7ae860129cb3774c273b72613cc6db40410974d4884576e8650f06a2f95017b3 -->

### Completion recorded 2026-10-03T23:06:54+00:00

Canonical task: [01.01](TASKS.md#todo-01-01). Recorded at HEAD `63612e2276995de4baa395fb68549bb14e40da9b`.

<!-- task-completion: 01.01 cycle=42c9a34e4fcb4faabfdf55cb64287485 81833ad7853631c33c8d542150d2b6cf4142e1a1bf8e20e0b7ae70aaf36729f9 -->
Recomplete 01.01 after implementing every remaining item-level correction identified by the completion audit and focused review. This completion supersedes the incomplete first cycle while preserving that cycle, its successful/failed runs and the audit that reopened it.

Remaining work completed:

1. Fixed production comment recognition in src/ledgislate/domain/catalogue.py. Inline backtick code and backslash-escaped comment markers no longer hide later real gates/profiles or corrupt acceptance descriptions. Matching runs have exact lengths; escapes apply outside code; real comments retain precedence over their own backticks/backslashes. Multiline spans are bounded by actual paragraph/block boundaries. List and quote paragraphs retain their own continuations. Initial BOM handling is consistent, mixed equals/dash text is not mistaken for a setext boundary, and only ASCII space/tab lines are blank. Unicode-only normative prose remains content and cannot masquerade as heading/metadata spacing. Reserved comment labels on later physical lines reject as orphans.
2. Added 35 independent tests in tests/test_catalogue_literals.py, including both exact audit fixtures, LF/CRLF, Unicode spans, malformed examples in literals, escape parity, unmatched/mixed backticks, later definitions, multiline continuation rescans, BOM/Unicode/block boundaries, localized insertion and later editing, actual ordinary-mode preservation, and rejection of malformed later metadata before any temporary output or replacement. Review corrected an initially weak list witness so malformed reserved text appears directly in the claimed span. Existing parser/edit/file suites remain in the final required inventory.
3. Updated doc/catalogue-parser.md and doc/testing.md with the delivered lexical rules and focused verification command. Recorded native selection/progress throughout, retained every attempt, and audited the final evidence against current bytes and modes. No independent new task or later-sequence capability was needed; the related defects were all within existing 01.01 parsing/description obligations.

The full item remains production implementation: strict recursive metadata admission and conservative defaults; immutable gate/profile definitions and exact byte spans; stable IDs and template checkboxes with no completion authority; complete-source/post-edit validation; unrelated-byte/line-ending preservation; and explicit file publication with captured identity/mode checks, ordinary permission/ownership preservation and cleanup. The service owns localized edits; the lower-level file primitive accepts complete validated replacements and does not activate policy. All these surfaces execute in the final tests, not only a reference model.

Exact commands from the repository root:

Pre-fix witness run:
`python3 -B tools/run_checks.py --root . --output-dir verification/01.01/attempt-003 --input src/ledgislate --input tests/test_catalogue_literals.py --input verification/01.01/expected-literals.json --expected-ids verification/01.01/expected-literals.json --module test_catalogue_literals --timeout 120`
Exit 1: 26 discovered/started methods, 12 passed, seven failed and seven errored. These expose the audited lexer bug, including lost definitions and failure to reject malformed later metadata. The parser and tests were frozen before the correction.

First correction run:
`python3 -B tools/run_checks.py --root . --output-dir verification/01.01/attempt-004 --input src --input tests --input tools --input spec --input doc --input examples --input README.md --input MANIFEST.in --input pyproject.toml --input TASKS.md --input TODO.md --input DONE.md --input verification/README.md --input verification/01.01/expected-correction.json --expected-ids verification/01.01/expected-correction.json --module test_catalogue_parser --module test_catalogue_editing --module test_catalogue_files --module test_catalogue_literals --module test_architecture_cli.ArchitectureCommand.test_all_checks_run_through_public_command --module test_bootstrap.Bootstrap.test_all_module_imports_are_silent_and_guarded --module test_bootstrap.Bootstrap.test_sentinels_have_independent_positive_controls --timeout 120`
Exit 0: 107 methods passed. This is historical evidence for that captured intermediate source, not the final boundary corrections.

Further boundary witnesses before their correction:
`python3 -B tools/run_checks.py --root . --output-dir verification/01.01/attempt-005 --input src/ledgislate --input tests/test_catalogue_literals.py --input verification/01.01/expected-boundaries.json --expected-ids verification/01.01/expected-boundaries.json --module test_catalogue_literals --timeout 120`
Exit 1: 35 methods, 31 passed, two errors and two failures. These exposed BOM heading lookahead, mixed setext tokens, Unicode-only paragraph lines and dropped Unicode-only descriptions/metadata-spacing admission. Inputs and full tracebacks remain retained.

Final focused acceptance:
`python3 -B tools/run_checks.py --root . --output-dir verification/01.01/attempt-006 --input src --input tests --input tools --input spec --input doc --input examples --input README.md --input MANIFEST.in --input pyproject.toml --input TASKS.md --input TODO.md --input DONE.md --input verification/README.md --input verification/01.01/expected-correction.json --expected-ids verification/01.01/expected-correction.json --module test_catalogue_parser --module test_catalogue_editing --module test_catalogue_files --module test_catalogue_literals --module test_architecture_cli.ArchitectureCommand.test_all_checks_run_through_public_command --module test_bootstrap.Bootstrap.test_all_module_imports_are_silent_and_guarded --module test_bootstrap.Bootstrap.test_sentinels_have_independent_positive_controls --timeout 120`
Exit 0: all 113 independently enumerated, discovered, started and executed methods passed: 33 original parser, 15 localized edit, 27 filesystem, 35 literal/boundary methods, the actual all-checks architecture command and two independently controlled bootstrap guards. No missing, unexpected, skipped, errored, unavailable, timed-out or protocol-invalid required row. Source/workspace/harness/tracker inputs remained unchanged during execution. Real files exercise modes 0640/0750, stale/conflicting inputs, exact bytes and failure cleanup. The public architecture command inspects current runtime imports, document links, requirement/test ownership and immutable public reports.

Each attempt retains report.json, events.jsonl, input/harness manifests and content-addressed bytes, process output and subprocess artifacts. Exact input paths, full argv/cwd, interpreter/OS and outcomes are recorded in the reports. Final report SHA-256: 9c2293804ecbedf4baa3b865e5d194e25e72f4a9f68c395e3576156004a94081. Final parser SHA-256: 46762b26f63e4022bf8bdf52f5661dea741eaf2e632967b3a44d84db6fcd43dd. The original audit-inline-comment-001 inputs and attempts001/002 remain unchanged.

Additional verification:
- `python3 -B verification/01.01/review_correction.py > verification/01.01/review-correction.json` exited 0. It rehashed 350 retained object references for attempts003–006, checked exact outcomes/inventories, and confirmed 135 current nontracker files and modes match final retained inputs. This is an integrity audit, not another application or platform run.
- `git diff --check > verification/01.01/correction-diff-check.txt` exited 0.
- `../queuetie/queuetie --root . check --strict-evidence --generated > verification/01.01/correction-tracker-before.txt` exited 0. Live status confirms required 00.02 complete with no outstanding prerequisite. Post-completion strict/generated status receipts will be retained separately after native done.

Evidence reuse and limitations: all catalogue behavior and affected current guards were rerun. Unchanged architecture-checker implementation and its historical negative-control evidence remain preserved; no claim is made that old frozen runtime inputs equal the corrected parser. The previous foundation sdist/wheel and installed run are evidence only for their captured earlier bytes. This ordinary item explicitly requires focused parser/edit/file regressions, not a new installed, Git, integrated-sequence or release-platform row; those unrelated rows were not rerun or counted as passes. No required 01.01 environment is missing or waived.

Executed platform: macos-host-a, CPython 3.14.5, Git 2.54.0. Runtime syntax and APIs remain Python 3.11+ standard library; no new dependency or Queuetie embedding. Only the recorded platform/interpreter was executed. The file adapter remains a cooperating-author atomic single-file operation, with ordinary-mode guarantees and explicit refusal of symlinks, hardlinks, special bits and detected extended attributes; unexposed ACLs, hostile concurrency and durable ledger publication are outside its supported contract. Profile/matrix resolution, graph/policy semantics, public authoring and G01.1 remain pending with their native owners. No release or later sequence is completed by this note.
<!-- /task-completion: 01.01 cycle=42c9a34e4fcb4faabfdf55cb64287485 81833ad7853631c33c8d542150d2b6cf4142e1a1bf8e20e0b7ae70aaf36729f9 -->

<a id="todo-01-02"></a>
## 01.02 — Resolve action profiles and explicit gate instance populations

### Completion recorded 2026-10-03T23:22:18+00:00

Canonical task: [01.02](TASKS.md#todo-01-02). Recorded at HEAD `8f99c80ee17b984c69793f038e156aee53f44b35`.

<!-- task-completion: 01.02 cycle=122971fd94524d7489b98e3edbf41878 6787cf2cb6e099f4bf7418b4f7e27659267e5d2aeca8806d5e6df2a543e58a63 -->
Complete 01.02: Resolve action profiles and explicit gate instance populations.

Implementation

Extended the production lossless catalogue parser with strict optional gate matrix metadata, profile requirement dispositions and explicit allow_empty policy. New schema values are deeply immutable and canonically ordered; missing fields retain conservative defaults. Empty matrix objects/axes, duplicate keys/values, malformed Unicode, wrong types and unknown fields reject. Localized edits preserve the new semantic fields and unrelated original bytes.

Added domain.population and domain.profiles. Resolution reparses the captured catalogue to reject forged values, selects only the exact named profile and definitions, refuses unknown members/overrides, and expands every Cartesian matrix cell independently of host availability or observed results. Required definitions cannot be downgraded or disabled. Optional definitions can be strengthened or explicitly disabled; disabled membership and instances remain visible. Stable IDs preserve bare singleton IDs and encode canonical dimension pairs with collision-free UTF-8 percent encoding, without Unicode normalization. Gate/axis/value order and unrelated profile additions do not change identities. Resolved snapshots retain complete original definitions, descriptions and dependency declarations.

Added services.profiles.resolve_profile and bind_profile as internal pure proposal services. The complete population is bound into Qualification rather than inferred from runtime rows. Shared evaluate includes every active captured instance, reports missing runtime rows and disabled instances, and blocks readiness for absent required rows. Empty/all-disabled populations require explicit authored permission and report empty_profile_allowed or empty_profile_forbidden. Ordinary dataclass transitions cannot remove/substitute captured population, weaken requirement flags or override the empty policy. Existing record/reset preserve the binding. Existing action preparation invokes the same full evaluation and verifies the authored action kind. Template checkboxes never supply results. These are executed production functions, not reference-model-only behavior.

Updated README, format/configuration/domain/architecture/testing guidance, the new doc/profile-resolution.md, documentation index, source distribution manifest and R01 ownership/test references. Existing domain negative-control anchors INV-10/11/12 were adapted to the evaluator's new admitted/full-population dictionaries without weakening their intended assertions. Runtime additions use only Python 3.11-compatible standard-library syntax/APIs and do not import or embed development Queuetie.

Focused acceptance, run from the repository root

`python3 -B tools/run_checks.py --root . --output-dir verification/01.02/attempt-001 --input src --input tests --input tools --input spec --input doc --input examples --input README.md --input MANIFEST.in --input pyproject.toml --input TASKS.md --input TODO.md --input DONE.md --input verification/README.md --input verification/01.02/expected-ids.json --expected-ids verification/01.02/expected-ids.json --module test_catalogue_parser --module test_catalogue_editing --module test_catalogue_files --module test_catalogue_literals --module test_profile_schema --module test_profile_resolution --module test_profile_contracts --module test_architecture_cli.ArchitectureCommand.test_all_checks_run_through_public_command --timeout 120`

Exit 0. All 183 independently inventoried, discovered, started and executed methods passed: 110 existing catalogue methods, 16 profile schema methods, 37 profile resolution/service methods, 19 population/shared-domain methods and the actual public architecture-check command. No required missing, unexpected, skipped, unavailable, errored, timed-out or protocol-invalid row. Source/workspace/harness inputs and protected tracker bytes remained unchanged during execution. The source-scanned static expected inventory is independent of unittest discovery and does not compute production expected values; assertions use authored exact populations, IDs, outcomes and byte-preservation expectations.

Inputs include complete runtime/test/tool/spec/document/example trees and the individually listed project/tracker files. Tests run against retained reconstructed copies. Actual argv/cwd, interpreter/OS/Git identities, raw events and process outputs are in verification/01.02/attempt-001/report.json, events.jsonl, inputs, harness-inputs, process and artifacts. The architecture command checks current runtime imports, local links, requirement/test ownership and public report contracts. Report SHA-256: 820c09f3b85c2fc0528dbbfe45ae1a59be42c937835715256b480750f1700ed3.

Affected domain/bootstrap regressions and negative controls

`python3 -B tools/run_domain_checks.py --output-dir verification/01.02/domain-regression-001`

Exit 0. All 87 production domain methods and 12 source bootstrap methods passed with no failures, errors or skips. Bootstrap checks include independently controlled import and no-side-effect guards for the current module population. I01–I40 fixture meanings are preserved; replay uses retained seeds 7, 41 and 20261003 with 200 transitions per seed. All 12 deliberate invariant mutations executed their independently authored baseline-passing witness and each produced exactly one assertion failure, with no import error, skip or zero-test substitute. Negative-control nonpassing logs remain retained rather than relabeled as ordinary successful test executions.

The runner retained 75 exact source/test/spec/design/build-metadata inputs and reports unchanged input bytes. Its manifest and report identify every path/hash. Evidence is in verification/01.02/domain-regression-001/report.json, inputs, domain, bootstrap and negative-controls (including actual mutated source and tracebacks). Report SHA-256: 32177d4dbc2c8c36667abfece1817473c1343a6d2a0e3090c279102b2ca2a69e. This is a focused source/domain regression run, not an installed distribution or real Git qualification run.

Evidence integrity and final checks

`python3 -B verification/01.02/review_evidence.py > verification/01.02/review-evidence.json 2> verification/01.02/review-evidence-attempt-001.log`

This first audit exited 1 because its display/consistency logic assumed process/result.json exactly equaled the report's process subobject. The retained result correctly also contains outcome=passed. The failed audit script bytes and traceback are retained in review-evidence-attempt-001.py.input and review-evidence-attempt-001.log. No runtime result or input was changed.

`python3 -B verification/01.02/review_evidence.py > verification/01.02/review-evidence.json 2> verification/01.02/review-evidence-attempt-002.log`

After correcting the audit to validate the report fields plus the additional outcome, exit 0. It independently checked 183 focused methods and 780 raw events; 152 retained object references; 142 current nontracker file bytes/modes and 22 directories with complete selected-tree inventories; all 75 retained domain inputs against current bytes and the focused snapshot; 87 domain and 12 bootstrap method inventories/outcomes; and all 12 exact mutation inputs, baseline witnesses and actual assertion-failure logs. Native lifecycle files are excluded only from the later current-input comparison; they were protected and unchanged during the test run. Audit report SHA-256: fdb2c7cf1730c44d0bf7815baa83414d06435ca3e1b2f98ee73cb72e27534480. This is an integrity audit, not another application/platform execution.

An earlier ad-hoc report-display command failed with KeyError because it sliced a dictionary of controls; a corrected read-only display succeeded. This inspection-only mistake is recorded in progress-003.md and did not change or invalidate either retained application run. Every application acceptance attempt for this item passed on its first run; the actual negative-control failures and audit failure are preserved separately.

`git diff --check > verification/01.02/diff-check.txt` exited 0.

`../queuetie/queuetie --root . check --strict-evidence --generated > verification/01.02/tracker-before-completion.txt` exited 0 with no warnings.

`../queuetie/queuetie --root . status 01.02 --context > verification/01.02/status-before-completion.txt` exited 0: required 01.01 complete; no outstanding prerequisite. Selection and meaningful implementation/verification progress were recorded with native select/note and actual UTF-8 progress-001.md through progress-003.md. Post-completion status and strict/generated receipts will be retained after native done. Task definitions, stable IDs and sequence membership have not been manually changed.

Scope and limitations

Executed environment: macos-host-a, CPython 3.14.5 and Git 2.54.0. No other platform/interpreter was executed or claimed. Matrix values are authored environment identities, not evidence those platforms ran tests. Required 01.02 checks have no missing environment prerequisite. All 282 ordinary source test methods passed; 12 separately counted deliberate mutation failures were detected.

This item resolves complete populations and guards pure admitted qualification facts. Source parsing alone does not activate policy. The service retains graph metadata but explicitly refuses binding unmapped authored dependencies until 01.03; it also rejects invented runtime edges for a dependency-free profile. Semantic policy revisions/refresh, actual case storage, runtime capture/admission, full public API/CLI authoring and G01.1's integrated catalogue acceptance remain their native owners. Low-level unbound Qualification construction remains an explicitly admitted-facts interface; these Python value guards are not a hostile-code sandbox. Missing runtime rows are read-only obligations, not invented persistent epochs or writable input captures.

No installed artifact, real Git workflow, later sequence gate or unexecuted release-platform row is counted as passed here. Earlier foundation artifacts retain their historical input identity; no claim is made that they contain this new implementation. Independent acceptance review and current-input evidence audit found no remaining item-level acceptance obligation or blocker. No criterion was deferred or weakened to close 01.02. Changes remain uncommitted pending a separate commit request.
<!-- /task-completion: 01.02 cycle=122971fd94524d7489b98e3edbf41878 6787cf2cb6e099f4bf7418b4f7e27659267e5d2aeca8806d5e6df2a543e58a63 -->

<a id="todo-01-03"></a>
## 01.03 — Validate dependency and certification relationships independently

### Completion recorded 2026-10-03T23:32:59+00:00

Canonical task: [01.03](TASKS.md#todo-01-03). Recorded at HEAD `abb0f4ae402d0c163cce2de577494ffb7b730ebb`.

<!-- task-completion: 01.03 cycle=596f502fae8a4a3ba619348695985b00 9bcd525f41f4975cfa24ce447c849e21a05bf15634b4ff6c489b93ab943046a6 -->
Implemented 01.03 — Validate dependency and certification relationships independently.

Implementation

Added pure immutable Edge, Graph and GraphAnalysis values in domain/graphs.py.
Admission validates every node and typed edge, canonicalizes order and rejects
unknown endpoints and duplicate declarations. Iterative traversal independently
analyzes requires+consumes readiness and after execution ordering. GraphCycle is
a typed InvalidRequest carrying graph_kind and the exact closed edge-kind witness.
No recursion-depth cap or population truncation is used. Independent names,
prefixes, membership, Markdown order and matrix dimensions create no edges.

Profile resolution now maps authored definition-ID relationships to exact active
instances and validates the graph. Singleton targets, including single-cell
matrices, resolve explicitly; multi-instance targets reject as ambiguous instead
of guessing same-axis or all-to-all relationships. Unknown, outside-profile and
disabled targets reject. Disabled sources retain their population disposition
without activating outgoing relations. Different edge kinds on one pair retain
their distinct meanings. No dependency silently expands profile membership.

Profile binding installs authored edges, rejects conflicting supplied/runtime
graphs, and captures Qualification.graph alongside the complete population.
Ordinary replacements, record and reset cannot drop or substitute that graph.
Sparse runtime rows retain all frozen graph obligations during shared evaluation.
The same evaluator guards action preparation. Readiness and validity explanations
include exact typed blocking edges, and evaluation exposes both analyzed orders.

Corrected a production bug in the prior consumed-result check: an upstream
current/passed result with an unmet requires prerequisite used to spuriously stale
its consumer. Consumed result IDs, epochs and current passed applicability now
control validity; upstream readiness separately blocks use. Replacement, reset,
withdrawal, unavailable evidence and changed projected inputs still propagate
through declared consumes edges. Requires and after do not invalidate evidence,
and no evaluation invents a failed outcome or rewrites immutable result history.

Added 61 graph-focused regressions across analysis, authored profile binding and
shared contracts; updated the existing profile boundary tests. Cases include
mixed-edge diamonds, independent unit/integration gates, exact prerequisite
replacement, cycles and typed witnesses, 5,000-node analysis, a 3,000-edge cycle,
2,201-node consumes evaluation and a 2,101-node alternating readiness chain.
Updated README and relevant format/configuration/domain/profile/architecture/
testing/implementation guidance, doc/dependency-graphs.md, the R15 crosswalk and
source distribution test inclusion. Updated only the indentation-sensitive INV-05
mutation anchor to preserve the existing exact-result-ID negative control.
Runtime remains Python 3.11+ standard-library code, independent of external
development Queuetie.

Focused acceptance commands and outcomes

All commands were run from the repository root.

`python3 -B tools/run_checks.py --root . --output-dir verification/01.03/attempt-001 --input src --input tests --input tools --input spec --input doc --input examples --input README.md --input MANIFEST.in --input pyproject.toml --input TASKS.md --input TODO.md --input DONE.md --input verification/README.md --input verification/01.03/expected-ids.json --expected-ids verification/01.03/expected-ids.json --module test_catalogue_parser --module test_catalogue_editing --module test_catalogue_files --module test_catalogue_literals --module test_profile_schema --module test_profile_resolution --module test_profile_contracts --module test_graph_analysis --module test_graph_profiles --module test_graph_contracts --module test_architecture_cli.ArchitectureCommand.test_all_checks_run_through_public_command --timeout 120`

Exit 0. All 244 independently enumerated, discovered, started and executed test
methods passed: 110 catalogue, 72 profile, 61 graph and one actual public
architecture-check command. No missing/unexpected/skipped/unavailable/error/
timeout/protocol-invalid row. Expected IDs were enumerated from authored test
methods independently of unittest discovery; assertions use independent literal
edge/population/outcome expectations. Source/workspace/harness and protected
tracker inputs were unchanged. report.json retains exact controller/worker argv,
cwd, environment, complete input manifests and results; events.jsonl and process
retain actual raw outcomes/output. Input objects retain the exact tested bytes.
Report SHA-256: de6bf269f816c289ab211999f70ec19e201d50a89f1c78b09ace5d14196a6df0.

`python3 -B tools/run_domain_checks.py --output-dir verification/01.03/domain-regression-001`

Exit 0. All 87 domain and 12 source bootstrap methods passed without errors or
skips. The I01–I40 fixtures and 200 replay steps for each seed 7, 41 and 20261003
retain their independently authored expectations. All 12 deliberately weakened
invariant copies produced the required assertion failure in their baseline-passing
witness; no import/error/skip/zero-test substitute counted as detection. Retained
report.json, inputs, domain, bootstrap and negative-controls contain exact 77
input identities/bytes, commands, mutated sources and tracebacks. Input bytes
remained unchanged. Report SHA-256:
6cf94366bccb6d787f9d99be26f27485fe1ce10c3dbe443454556fba39b0e5a6.

`python3 -B verification/01.03/consumed-readiness-control/run_control.py`

Exit 0 means control detected, not that the deliberately broken product passed.
The isolated source mutation replaces the current/passed applicability condition
with upstream.ready, reproducing the inspected bug. The sole requested test,
GraphContracts.test_consumed_readiness_blocker_does_not_become_fictional_staleness,
actually failed exactly one assertion: ('passed', 'stale', False) differed from
('passed', 'current', False). Zero loader errors or skipped substitutes. The
controller compares baseline shared inputs, retains original/mutated bytes,
raw events/process logs and full manifests, and confirms all 47 selected input
entries unchanged in the real workspace. control-report.json SHA-256:
dce6e91692f12151b6137158aac5f6523766574f3c8759985817113c56810b13.

Evidence audit and failure history

`python3 -B verification/01.03/review_evidence.py > verification/01.03/review-evidence.json 2> verification/01.03/review-evidence-attempt-001.log`

Exit 0. Independently checked 244 focused outcomes and 1,000 raw events, 157
retained object references, 147 unchanged current nontracker files/modes and 22
directories with complete selected-tree inventories, all 77 domain inputs, 87
domain and 12 bootstrap inventories/outcomes, and all 12 exact invariant mutant
inputs and assertion failures. Only subsequent native lifecycle files are excluded
from current-byte comparison; those files were protected during execution.
Audit SHA-256: d9a6904fe2db85afe6f9f53a6e00393d5ae7e3c33e830d33746c3df3ca46d4cb.
This audit is evidence integrity verification, not another product/platform run.

Development-contracts-001 failed before executing product tests because its
explicit frozen input list omitted src/ledgislate/_version.py. The failed report,
input objects, raw loader error and exact invocation remain retained. Adding that
transitive input produced development-contracts-002, all 23 graph contract methods
passing. Both controller commands and original input inventories remain in their
reports; the main acceptance uses complete trees and does not reuse the failed
row. Earlier developer analysis/profile passes and their retention limitations
are recorded under development-analysis-001 and development-profiles-001. No
unretained developer output substitutes for accepted frozen-source evidence.
The twelve invariant mutant failures and new targeted mutant failure remain
explicit failed test rows. There were no failing product rows on the final source.

`git diff --check > verification/01.03/diff-check.txt` exited 0.
`../queuetie/queuetie --root . check --strict-evidence --generated > verification/01.03/tracker-before-completion.txt`
exited 0 with no warnings. Live status confirmed 01.02 complete and no outstanding
01.03 prerequisite; retained in status-before-completion.txt. Native select and
notes from actual UTF-8 progress-001.md and progress-002.md recorded active work,
findings, progress and verification. Native done uses this actual UTF-8 file;
post-completion strict/generated and live status receipts are retained separately.
Stable IDs, catalogue sequence membership and history were preserved; no tracker
file was manually edited or seeded.

Scope and limitations

Executed environment: macos-host-a, CPython 3.14.5, Git 2.54.0. The final
ordinary source rows total 343 passed methods, with 13 separately counted deliberate
mutations detected. No other interpreter/platform, installed artifact or real Git
qualification workflow was executed or claimed. None is required for this ordinary
item's supplied-facts acceptance; release requirements remain pending with their
owners. Graph traversal is actual production code, not a reference-model stub.

The current metadata grammar offers definition-ID targets; ambiguous multi-instance
targets explicitly reject. Execution order models after constraints but does not
execute a runner or infer readiness-as-start constraints. Certification binds the
owning result identity and epoch; artifact capture/provenance admission remains
the evidence services' work. Typed validity blockers supplement the selected
applicability decision rather than enumerating all simultaneous potential causes.
Semantic refresh, aggregate lifecycle, durable publication, full public authoring,
G01.1 integration and release checks remain their native tasks. Trusted Python
value guards are not a hostile-code sandbox.

Read-only integration review and retained-input audit found no remaining required
01.03 obligation or unavailable prerequisite. No criterion was deferred or
weakened. Changes remain uncommitted pending a separate commit request.
<!-- /task-completion: 01.03 cycle=596f502fae8a4a3ba619348695985b00 9bcd525f41f4975cfa24ce447c849e21a05bf15634b4ff6c489b93ab943046a6 -->

<a id="todo-01-04"></a>
## 01.04 — Freeze policy revisions and reconcile catalogue changes explicitly

### Completion recorded 2026-10-04T00:40:38+00:00

Canonical task: [01.04](TASKS.md#todo-01-04). Recorded at HEAD `3fc7a612897341c1f5f16359e8cb815521c81569`.

<!-- task-completion: 01.04 cycle=e20a0f5a5de94f48a0e7b943ea727b38 ca76b1287a041708b91b641829a9b3e7c7ea94a3172da730412d556eac76e992 -->
Implemented 01.04 — Freeze policy revisions and reconcile catalogue changes explicitly.

Implementation

Added `domain/policy.py`: self-contained `PolicySnapshot` and `GateRevision`
values with SHA-256 semantic, presentation and per-gate contract identities that
are rechecked on admission; `compare_policies` reporting exact added/removed
instances and edges, per-gate changed aspects and scope narrowings; and the
`ScopeDecision` and `PolicyRefresh` receipt values. Added `domain/refresh.py`
with `freeze_policy` (creation only) and `refresh_policy`, and
`services/policy.py` with capture, creation, preview and refresh proposals over
supplied catalogue bytes. `Qualification` now carries `policy` and
`policy_events`; ordinary replacement, record and reset cannot swap, drop or
reorder them, and each runtime gate's contract must equal its frozen revision.

A changed acceptance description, input contract, evidence policy, input-rule
identity or runner identity changes the gate contract, so the shared evaluator
reports the old selection as stale; an old-contract report recorded after refresh
stays stale. Title-only edits are presentation changes that retain every result.
Removing or weakening a required gate, dropping a requires/consumes edge of a
surviving gate, or newly allowing an empty profile needs a scope decision naming
exactly the computed narrowings. Receipts keep the full previous snapshot, the
change, retained and to-recertify selections and retired gate epochs; a restored
gate resumes beyond its retired epoch. Closed qualifications refuse refresh and
prepared actions keep their original snapshot. Documented in
doc/policy-revisions.md with related updates and the R16 crosswalk reference.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.

`python3 -B tools/run_checks.py --root . --output-dir verification/01.04/attempt-001 --input src --input tests --input tools --input spec --input doc --input examples --input README.md --input MANIFEST.in --input pyproject.toml --input TASKS.md --input TODO.md --input DONE.md --input verification/README.md --input verification/01.04/expected-ids.json --expected-ids verification/01.04/expected-ids.json --module test_catalogue_parser --module test_catalogue_editing --module test_catalogue_files --module test_catalogue_literals --module test_profile_schema --module test_profile_resolution --module test_profile_contracts --module test_graph_analysis --module test_graph_profiles --module test_graph_contracts --module test_policy_revisions --module test_architecture_cli.ArchitectureCommand.test_all_checks_run_through_public_command --timeout 300`

Exit 0. All 272 expected, discovered, started and executed methods passed (28
new policy methods plus the 244 catalogue/profile/graph/architecture rows), with
no missing, unexpected, skipped or protocol-invalid row; inputs and protected
tracker files unchanged. Expected IDs were enumerated from the test sources by
AST, independently of unittest discovery. Report SHA-256:
9a6f28835a5f213f2cddcee969be48181191c8756b0813a12da6a9c702769ce1.

`python3 -B tools/run_domain_checks.py --output-dir verification/01.04/domain-regression-001`

Exit 0. Domain and source bootstrap rows passed and all 12 deliberate invariant
mutations (INV-01 to INV-12) were detected against the edited contracts.py.
Report SHA-256: 93570e8eabdfe1b9338137f3ff6992a446ea6474a9c0a233e87c87392ca132af.

`python3 -B tools/check_architecture.py`, `python3 -B tools/validate_bundle.py`,
`git diff --check` and `queuetie check --strict-evidence --generated` exited 0.

Known unrelated failures

`python3 -B -m unittest discover -s tests` ran 723 tests with 2 failures and 7
errors. Eight reproduce on the prior commit without this change: six test_bundle
errors from a link in verification/G00.1/README.md to a build artifact that
.gitignore excludes from the checkout, the stale R01 row expected by
test_architecture_requirements.test_markdown_owner_drift_is_rejected, and a
path-prefix assertion in test_foundations_runner. The ninth,
test_check_process.test_kill_cleans_up_descendant_in_owned_process_group, failed
only while other check runs executed concurrently and passed when rerun alone.
None is in this task's acceptance set; they were not fixed here.

Scope and limitations

Only this interpreter and platform were executed. Input-rule and runner
identities are supplied facts; rule compilation, runner definitions, durable
storage of snapshots and receipts, reset composition (07.05), public authoring
proposals (01.05), G01.1 integration and release rows remain with their tasks.
No acceptance criterion was deferred or weakened.
<!-- /task-completion: 01.04 cycle=e20a0f5a5de94f48a0e7b943ea727b38 ca76b1287a041708b91b641829a9b3e7c7ea94a3172da730412d556eac76e992 -->

<a id="todo-02-01"></a>
## 02.01 — Implement typed identities, canonical digests and record envelopes

### Completion recorded 2026-10-04T00:45:14+00:00

Canonical task: [02.01](TASKS.md#todo-02-01). Recorded at HEAD `735b0c441d972220fbe0eb2bfbb7122c461644db`.

<!-- task-completion: 02.01 cycle=ecf86327e43147618a82e7a15f3536cd 2272c25f1137d4ff855b686a69439b488c4425260866d261c636eafa1b30c0cb -->
Implemented 02.01 — Implement typed identities, canonical digests and record envelopes.

Implementation

Added `domain/identity.py`: kind-prefixed 128-bit `TypedID` values formed from
caller-supplied entropy, algorithm-tagged `ObjectID` digests (SHA-256) with an
explicit `UnknownAlgorithm` error, `verify_bytes` raising the new
`IntegrityFailure` (`integrity_failure`), and strict canonical JSON with
`parse_canonical` admitting only canonical bytes. Floats (including non-finite),
lone surrogates, out-of-range integers, duplicate keys and non-string keys are
refused; text is not normalized. `storage/ids.py` supplies OS randomness.

Added `domain/records.py`: `Record` (body held as canonical bytes) and typed
`RecordRef`, the versioned `Envelope` with operation ID, request digest,
generation and previous-generation/previous-transaction binding, canonical
encode/decode with `UnknownSchema` checked before other fields, and `Chain` /
`extend` admission. A repeated operation with the same request digest returns
the unchanged chain and original receipt; a different request, a stale head, a
reused record or generation identity conflicts; dangling references reject and
digest disagreements are integrity failures. Documented in
doc/identities-and-records.md with index, storage, testing, API and README notes.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/02.01/attempt-001.command.txt.

`tools/run_checks.py` over test_storage_identity, test_policy_revisions,
test_graph_contracts, test_profile_contracts, test_domain_contracts,
test_domain_actions and the public architecture command: exit 0; all 144
expected, discovered and executed methods passed (33 new), none missing or
unexpected, inputs and tracker files unchanged. Expected IDs were enumerated
from test sources by AST. Report SHA-256:
fd39a220db6fff810850170d1c0d8858d2842bb218da3b586dce52204daf6d98.

`python3 -B tools/run_domain_checks.py --output-dir verification/02.01/domain-regression-001`:
exit 0; domain and bootstrap rows passed and all 12 invariant mutations were
detected. Report SHA-256:
34bc22aeaf15f8ce542266c3489dcd2d3b8f37a0e28db9dd22a23d29ac7a68f3.

`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check`
exited 0. Fixtures use literal canonical bytes and hashlib vectors written
independently of the production serializer.

Scope and limitations

Only this interpreter and platform were executed. This item supplies pure
values and admission logic; files, locks, root publication, recovery and
durable retry receipts remain 02.02–02.04 and G02.1. The full-suite failures
that predate this work (recorded under 01.04) are unchanged and unrelated.
No acceptance criterion was deferred or weakened.
<!-- /task-completion: 02.01 cycle=ecf86327e43147618a82e7a15f3536cd 2272c25f1137d4ff855b686a69439b488c4425260866d261c636eafa1b30c0cb -->

<a id="todo-02-02"></a>
## 02.02 — Admit state paths and implement filesystem durability primitives

### Completion recorded 2026-10-04T00:50:53+00:00

Canonical task: [02.02](TASKS.md#todo-02-02). Recorded at HEAD `177e5740013e8991ec7308d7820df684e684565a`.

<!-- task-completion: 02.02 cycle=644d577152534e4fb55151c015d4663b 40b2885106ac2cac19b53d1553018fd93789f1cc45916e7e19855ddbd5848745 -->
Implemented 02.02 — Admit state paths and implement filesystem durability primitives.

Implementation

Added `storage/files.py`. `create_root` makes a private 0700 state directory and
its stable empty lock file and never adopts an existing path; `admit_root`
inspects an existing root without modifying it and requires an ordinary,
user-owned directory not writable by others. A root inside a supplied source
root is refused by default; the explicit override also requires the relative
path in the candidate exclusions and returns a visible warning. `read_regular`
rejects symbolic links, FIFOs, devices and directories before opening, opens
without blocking, proves the descriptor is the inspected inode and detects a
change during the read; it creates no file. `write_durable` writes a synced
private temporary file, publishes by exclusive hard link or atomic replacement
and syncs the directory; every failed open, write, sync, link, rename or
directory sync raises `StorageFailure` and removes the temporary file.
`acquire_writer_lock` takes a non-waiting exclusive flock on the existing lock
file, never creates or unlinks it, and refuses a substituted or replaced inode.
`guarantees()` names the primitives used (F_FULLFSYNC where available) and the
environments left unverified. Added `StorageFailure` (`storage_failure`).
Documented in doc/state-files.md with index, storage, testing, API and README notes.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS temporary
directory), CPython 3.14.5, as an unprivileged user. The exact harness command
is retained in verification/02.02/attempt-001.command.txt.

`tools/run_checks.py` over test_storage_files, test_storage_identity and the
public architecture command: exit 0; all 64 expected, discovered and executed
methods passed (30 new), none missing or unexpected, inputs and tracker files
unchanged. Report SHA-256:
ad72e78a22007e07589af5b8c8cd75d18c10997cfc9c41a2a1f76069ef6a7250.

The 30 new methods use real chmod permission denials for root creation, reads
and writes; real FIFOs, /dev/null, symbolic links and directories; files
exchanged between inspection and open; absent, FIFO, symlinked and replaced
lock files; real flock contention; and read-only inspection of a read-only root
and of a root without a lock, comparing complete directory listings before and
after. ENOSPC, EDQUOT, EIO, EACCES and ENOLCK are real OSErrors injected at the
FileOps call seam for open, write, file sync, link, replace, directory sync,
mkdir and flock. Every test compares /dev/fd before and after, and injected
cases also compare opened against closed descriptors.

`python3 -B tools/run_domain_checks.py --output-dir verification/02.02/domain-regression-001`:
exit 0 with all 12 invariant mutations detected (errors.py changed). Report SHA-256:
5dc1b04f5144c62a174d3e3a590358acd7001207701d64c007396461b583c6e2.

`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Low-space behaviour was exercised by injected ENOSPC/EDQUOT errors, not by
filling a real volume. Only APFS on macos-host-a was executed; Linux, other
filesystems and network mounts remain release-matrix rows (20.01). Whether the
storage device honours a sync cannot be observed by a test. Generation
publication, pending intents and recovery remain 02.03–02.04 and G02.1.
No acceptance criterion was deferred or weakened.
<!-- /task-completion: 02.02 cycle=644d577152534e4fb55151c015d4663b 40b2885106ac2cac19b53d1553018fd93789f1cc45916e7e19855ddbd5848745 -->

<a id="todo-02-03"></a>
## 02.03 — Publish complete logical batches at one generation boundary

### Completion recorded 2026-10-04T00:54:22+00:00

Canonical task: [02.03](TASKS.md#todo-02-03). Recorded at HEAD `62ff6cb985f3266f66376feb12be4b1c87d97f06`.

<!-- task-completion: 02.03 cycle=3541c23bf8ae4f0b8b9a311787339aa7 0519111f889d02e65fe1226c4bedb4d5416d25487f5e0400103e6d0e6402ce21 -->
Implemented 02.03 — Publish complete logical batches at one generation boundary.

Implementation

Added `storage/publication.py`. `stage_object` stores evidence bytes under their
digest before the lock is taken. `publish` runs under the writer lock: it
refuses while a pending intent exists, requires the envelope to bind exactly the
current head, requires every referenced object to be staged, writes an intent
naming the operation, request digest, exact before and after root pointers and
the changed projection, policy and object digests, writes policies, changed
projections, the transaction and the generation manifest as immutable files,
atomically replaces `root.json` and removes the intent. Manifests share
unchanged projections copy-on-write; evidence is referenced by digest and never
copied into state. `read_root` and `load` take no lock, create nothing and verify
every digest and binding; missing or altered content is an error. Documented in
doc/publication.md with index, storage, testing and README notes.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/02.03/attempt-001.command.txt.

`tools/run_checks.py` over test_storage_publication, test_storage_files,
test_storage_identity and the public architecture command: exit 0; all 82
expected, discovered and executed methods passed (18 new), none missing or
unexpected, inputs and tracker files unchanged. Report SHA-256:
b24b54f8345e88831e38c1a17dc5ca4eb4410afb9642b5ac7fd463d94b579841.

The new methods raise a fault at each of the 44 named checkpoints of a
two-projection, one-policy, one-evidence publication (before/after file sync,
publish and directory sync for the intent, policy, each projection, transaction,
manifest and root, plus before/after cleanup) and a real OSError from each of
the individual file-sync, directory-sync, link, replace and unlink calls. After
each, the complete loaded generation equals the literal old state or the literal
new state; the new state appears only from the root replacement onward. A reader
called at every checkpoint of a successful publication sees the same split. The
intent captured mid-publication equals a literal expected document.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Faults are in-process exceptions and injected OSErrors; abrupt process
termination, retry receipts and recovery of the pending intent are 02.04, and
barrier-paused concurrent readers are 02.05. A publication interrupted after its
intent is written blocks further publication until that recovery exists. Only
APFS on macos-host-a was executed. Git and other external commands are
outside the guarantee. No acceptance criterion was deferred or weakened.
<!-- /task-completion: 02.03 cycle=3541c23bf8ae4f0b8b9a311787339aa7 0519111f889d02e65fe1226c4bedb4d5416d25487f5e0400103e6d0e6402ce21 -->

<a id="todo-02-04"></a>
## 02.04 — Recover pending publications and make exact requests idempotent

### Completion recorded 2026-10-04T01:00:02+00:00

Canonical task: [02.04](TASKS.md#todo-02-04). Recorded at HEAD `52c09d788486934bd7f27630138b656e8475dad0`.

<!-- task-completion: 02.04 cycle=9901d4fae8654780beb88754b5db4015 d49662524729a735189c02d3a83ab248e799731ff3cb0bb6a013fde8e439c201 -->
Implemented 02.04 — Recover pending publications and make exact requests idempotent.

Implementation

Added `storage/recovery.py`. `submit` publishes a request exactly once under the
writer lock: an operation ID with a published transaction and the same request
digest returns the original receipt (`replayed=True`) without rebuilding or
writing; a different body for the same ID conflicts; the request's own pending
intent is resumed; any other operation's pending intent is left untouched and
the submission conflicts. `diagnose` is read-only and classifies pending state
as clean, roll_forward, cleanup, abandon, damaged, contradictory or ambiguous
with a next action. `recover` acts only on roll_forward (root is the intent's
exact before and every staged file verifies against the intent digests),
cleanup (root is the exact after) and abandon (staging incomplete); every other
state raises and changes nothing. Publication and recovery now remove temporary
files left by a terminated writer while holding the lock, `pending_intents`
ignores temporary names, and transaction/manifest placement accepts identical
existing content. `publish` was split into a lock-held `publish_locked`.
Documented in doc/recovery.md with index, storage, publication, testing and
README notes.

Defect found by this item's verification

The first SIGKILL run showed that a writer killed mid-write left its temporary
file, and recovery or retry then conflicted on that name, so a crashed
publication could not be recovered. The temporary sweep under the writer lock
fixes it; the kill rows below pass with the fix and assert no temporary remains.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/02.04/attempt-001.command.txt.

`tools/run_checks.py` over test_storage_recovery, test_storage_publication,
test_storage_files, test_storage_identity and the public architecture command:
exit 0; all 102 expected, discovered and executed methods passed (20 new), none
missing or unexpected, inputs and tracker files unchanged. Report SHA-256:
1ff13a5e1b23c79a247b23bee7a010a77bdb59b861413289d84ee13b33f4ff9f.

The new methods start a real child process (tests/storage_worker.py) and send
it SIGKILL at each of the 38 checkpoints of a publication; after each, the
parent checks the diagnosed state, resubmits the same request, and requires the
literal expected generation, exactly two transactions, no pending intent, no
temporary file, the pre-crash root as the receipt when the root had already
advanced, and a further child retry reporting `replayed` with no checkpoint
reached. Other rows: duplicate and older-request retries, same ID with a
different body (published and pending), altered intent digests, schema, fields,
name and sequence, non-canonical intent bytes, edited policy, projection,
manifest and transaction files, a contradictory root, two pending intents, a
published generation with a missing manifest, an orphan transaction, and
recovery workers competing through a process barrier while one holds the lock,
including one killed while holding it.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

SIGKILL terminates the process, not the machine: power loss and whether the
device honours syncs are not observable here. Operation lookup lists the
transactions directory. Temporaries from unlocked evidence staging are not
swept. Only APFS on macos-host-a was executed. Coherent snapshot reports and
projection rebuild are 02.05. No acceptance criterion was deferred or weakened.
<!-- /task-completion: 02.04 cycle=9901d4fae8654780beb88754b5db4015 d49662524729a735189c02d3a83ab248e799731ff3cb0bb6a013fde8e439c201 -->

<a id="todo-01-05"></a>
## 01.05 — Expose authored catalogue changes through validated proposals

### Completion recorded 2026-10-04T01:04:48+00:00

Canonical task: [01.05](TASKS.md#todo-01-05). Recorded at HEAD `2eae89e6b0944d06f628c9b5d76107cd184bf48f`.

<!-- task-completion: 01.05 cycle=6eaa2cdb79714dbaa606bf73842d5b21 9aa1804003e1d5597b75bd926941251aa4f7918120fef701e1a08ca1cce396e8 -->
Implemented 01.05 — Expose authored catalogue changes through validated proposals.

Implementation

Added `add_definition` and `remove_definition` to `domain/catalogue.py` beside
the existing localized edit; each reparses the whole result and requires every
other definition to keep its meaning. Added `services/authoring.py`:
`Change` (add, edit, retire), `propose_changes` applying an ordered batch and
validating the complete final catalogue, `validate_catalogue` rejecting any
gate relationship or profile member that names a missing definition and
requiring every profile to resolve, a per-profile preview built from captured
policy revisions, stale-revision conflicts through an expected source digest,
and `propose_import`, which adds only explicitly selected definitions from
other catalogue bytes and never replaces an existing ID. Added
`write_proposal` to the catalogue file adapter, which revalidates the whole
proposal against the captured bytes before creating any file, and
`services/settings.py` with one explicit > workspace > default precedence,
strict keys and types, presence-not-truthiness overrides and user ceilings.
Retired definitions stay inspectable through already captured policy snapshots
and refresh receipts. Documented in doc/catalogue-authoring.md with related
updates and an R01 crosswalk reference.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/01.05/attempt-001.command.txt.

`tools/run_checks.py` over test_catalogue_authoring with the catalogue, profile,
graph and policy regressions and the public architecture command: exit 0; all
299 expected, discovered and executed methods passed (27 new), none missing or
unexpected, inputs and tracker files unchanged. Report SHA-256:
c1c20a0f295c08e7c8c2fe7eb330ddfee8a31efce8d0783a8268071093fdb3ff.

The new methods cover byte-exact add and remove fixtures (LF, CRLF, empty and
unterminated sources, unclosed fences, smuggled definitions in descriptions),
a batch that adds a gate and references it, a batch whose intermediate state
dangles, five dangling-reference shapes, a batch-introduced cycle, unknown and
duplicate IDs, stale revisions, an invalid base, previews across added, removed,
changed and presentation-only profiles, and a retired gate still described by
the qualification's captured snapshot and its refresh receipt. Import rows use
descriptions and metadata containing shell substitutions, YAML object tags,
script tags and Python expressions while subprocess.Popen, os.system, os.exec*,
os.fork, os.posix_spawn, eval and exec are patched to fail; the working
directory stays empty, an existing qualification's policy and evaluation are
unchanged, and no runner identity is created. File publication rows reject
stale, dangling and digest-mismatched proposals without writing.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Patched entry points show that these code paths make no such call; they are not
a sandbox for hostile catalogue content. Settings are resolved from supplied
mappings; parsing configuration files, CLI commands and storing proposals in
the ledger remain with 08.x and 09.x. Only this interpreter and platform were
executed. No acceptance criterion was deferred or weakened.
<!-- /task-completion: 01.05 cycle=6eaa2cdb79714dbaa606bf73842d5b21 9aa1804003e1d5597b75bd926941251aa4f7918120fef701e1a08ca1cce396e8 -->

<a id="todo-02-05"></a>
## 02.05 — Provide coherent read-only snapshots and projection verification

### Completion recorded 2026-10-04T03:54:23+00:00

Canonical task: [02.05](TASKS.md#todo-02-05). Recorded at HEAD `365d6ce890b10fe64bea4ce6714496425907faeb`.

<!-- task-completion: 02.05 cycle=bc69769cabbf4d0498cd6ca092dae93a 29d4243a9d252c54c13fe2ce2681ff7d3c6a15db7e0ce954146fe6c16bdb06b1 -->
Implemented 02.05 — Provide coherent read-only snapshots and projection verification.

Implementation

Added `storage/snapshots.py`. `snapshot` reads the root once and then only the
immutable files it names, returning a frozen detached `Snapshot` with the root
pointer, head transaction, per-qualification projections, policy snapshots,
receipts for every generation, pending intent names and diagnosed problems. It
takes no lock and writes nothing. Missing, unreadable and corrupt projections,
policies, transactions, manifests and evidence payloads are reported as
`Problem` values; a damaged projection has no data rather than empty state.
`transactions` returns the verified history or raises. `rebuild` recomputes
projections from that history and publishes them as a new generation through
the same publisher under the writer lock, replacing files proven corrupt, with
an idempotent operation ID. `write_view` and `view_status` render and label a
nonauthoritative LEDGER.md that no reader takes state from. The storage test
worker gained barrier pause points. Documented in doc/snapshots.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/02.05/attempt-001.command.txt.

`tools/run_checks.py` over test_storage_snapshots, test_storage_recovery,
test_storage_publication, test_storage_files, test_storage_identity and the
public architecture command: exit 0; all 117 expected, discovered and executed
methods passed (15 new), none missing or unexpected, inputs and tracker files
unchanged. Report SHA-256:
bc020f4f45b3f2c6fe28566481094dcd9a2d270787e6f62512800daf57dd4beb.

A real writer process was held by a process barrier after its intent, after its
manifest, immediately before and after root replacement and before cleanup; at
each point a snapshot equalled the literal old generation (before the root
replacement) or the literal new one (after), was coherent, and listed the
writer's pending intent. Other rows: snapshots unaffected by later publication
and by overwriting every projection file; inspection of a tree with every
directory mode 0500 with identical listings before and after; missing, corrupt
and chmod-000 projections and evidence payloads; a corrupt policy; a removed
transaction; rebuild after missing and corrupt projections, its retry, and its
refusals; and a LEDGER.md edited to claim a pass, left stale by a later
generation, and given a forged header, none of which changed any snapshot.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

History walking and payload verification are linear; the derive function is
supplied by the caller until qualification services exist. Only APFS on this
macOS host was executed. No acceptance criterion was deferred or weakened.
<!-- /task-completion: 02.05 cycle=bc69769cabbf4d0498cd6ca092dae93a 29d4243a9d252c54c13fe2ce2681ff7d3c6a15db7e0ce954146fe6c16bdb06b1 -->

<a id="todo-g01-1"></a>
## G01.1 — Accept readable catalogue and frozen policy semantics

### Completion recorded 2026-10-04T03:55:45+00:00

Canonical task: [G01.1](TASKS.md#todo-g01-1). Recorded at HEAD `88649cc7301c3c3a19acc373c0793f176b8e89d8`.

<!-- task-completion: G01.1 cycle=d618ceef0c354ae89c54ca12c27b343a 8152720bed09f0091c8210075cb1a8ac0f31248751ca42e9517be4c6936391a8 -->
Complete only G01.1: Accept readable catalogue and frozen policy semantics.

Members 01.01, 01.02, 01.03, 01.04 and 01.05 are complete in Queuetie with
their own retained evidence. This gate adds tests/test_catalogue_gate.py and
doc/catalogue-gate.md; it changes no runtime code.

Integrated scenario

One scenario reads an authored catalogue file through the file adapter with two
profiles (commit, release) sharing definitions, a two-cell matrix and requires,
after and consumes edges, and drives the catalogue services end to end:

- Multi-profile lifecycle: literal instance populations and edges per profile;
  one contract for a definition shared by both profiles; a requires edge
  blocking readiness without staling evidence; an optional member tightened to
  required by one profile only; an action kind refused for the wrong profile;
  a consumed result going stale when its upstream result is replaced while the
  after edge only orders execution.
- Changed-policy refusal: a dangling retirement is rejected; a valid batch edit
  is previewed for both profiles and published to the file; neither existing
  qualification nor an already prepared action changes; a stale-revision
  refresh and an unneeded scope decision conflict; after explicit refresh the
  old build report is stale, the case is not ready, action preparation is
  refused, the earlier preparation conflicts, a late old-contract report stays
  stale, and only a result under the new contract restores readiness with all
  history retained. A refresh that would remove a required gate is refused
  without its exact scope decision.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/G01.1/attempt-001.command.txt.

`tools/run_checks.py` over test_catalogue_gate, test_catalogue_authoring,
test_catalogue_parser, test_catalogue_editing, test_catalogue_files,
test_catalogue_literals, test_profile_schema, test_profile_resolution,
test_profile_contracts, test_graph_analysis, test_graph_profiles,
test_graph_contracts, test_policy_revisions and the public architecture
command: exit 0; all 300 expected, discovered and executed methods passed, none
missing, unexpected or skipped; inputs and tracker files unchanged. Report
SHA-256: 931ffbb7c889c1e30bfc17d17e481f09262349a5d7d694e7a7a209dad3c0837e.

`python3 -B tools/run_domain_checks.py --output-dir verification/G01.1/domain-regression-001`:
exit 0; domain and bootstrap rows passed and all 12 invariant mutations were
detected. Report SHA-256:
6e65ba87fb7531873be9754241cc33f59f5a2c0c00b6b717a01278467f39bb0a.

`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.
There was one earlier developer run of the new scenario that failed on an
incorrect expected edge order in the test itself (the product order was
correct); it ran outside the harness and its output was not retained.

Scope and limitations

Executed from source on one interpreter and platform. No installed-wheel row
was run for this gate, unlike G00.1; installed and platform acceptance remain
20.x obligations and are not claimed here. The catalogue services are internal
Python boundaries: no CLI command or public API version exposes them yet (08.x,
09.x), and policy snapshots are not yet stored in the ledger. The full-suite
failures that predate this work (recorded under 01.04) are unchanged. No later
sequence is completed by this gate.
<!-- /task-completion: G01.1 cycle=d618ceef0c354ae89c54ca12c27b343a 8152720bed09f0091c8210075cb1a8ac0f31248751ca42e9517be4c6936391a8 -->

<a id="todo-02-06"></a>
## 02.06 — Define version admission, upgrades and backup-compatible generations

### Completion recorded 2026-10-04T04:01:47+00:00

Canonical task: [02.06](TASKS.md#todo-02-06). Recorded at HEAD `daab6b0fe506163b4372c77f38fb391d5d86a8b0`.

<!-- task-completion: 02.06 cycle=e3e06e4b40344ce78ab534778c9c43ae 7d31e664b060a3031df95e5ddcb4426313e001bccc50318e42ff1558a8848058 -->
Implemented 02.06 — Define version admission, upgrades and backup-compatible generations.

Implementation

Added `storage/format.py`: the storage format marker (`format.json`, absent
means format 1), `storage_version`, `admit_version` and `UnsupportedVersion`.
Admission is now called by `read_root` and `stage_object`, so every reader and
writer refuses a newer format without changing anything. Added
`storage/versions.py`: `preview_upgrade`, the `upgrade` engine and `backup`.
An upgrade records each step with a digest of all authoritative content,
applies the step, refuses it if that content changed, then replaces the format
marker; steps keep originals of replaced derived files through `retain`.
`backup` copies and verifies one complete reachable generation into a new
independent root and fails, removing the destination, if anything reachable is
missing, altered or unreadable. The temporary sweep now covers the whole root
except `objects/`. Documented in doc/storage-versions.md with an R30 reference.

Only format 1 exists, so no migration is shipped (`STEPS` is empty) and none was
invented to have something to migrate. The engine is exercised with two
test-only steps in tests/storage_worker.py that build and then rewrite a
derived operation index.

Defect found by this item's verification

The first SIGKILL run showed temporaries left under `upgrades/` and a step's
own directory blocking the resumed upgrade; the root-wide sweep fixes it.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/02.06/attempt-001.command.txt.

`tools/run_checks.py` over test_storage_versions, test_storage_snapshots,
test_storage_recovery, test_storage_publication, test_storage_files,
test_storage_identity and the public architecture command: exit 0; all 133
expected, discovered and executed methods passed (16 new), none missing or
unexpected, inputs and tracker files unchanged. Report SHA-256:
0536e001f5f864ff6ac7a1647d8df25cc0eb0ab9c0dbabb5eac34a12eabd5eed.

New rows: a newer format refused by nine entry points with identical listings
before and after; malformed markers; reads of the markerless format 1 fixture
leaving it byte-identical; preview without change; an upgrade through two steps
with every authoritative file byte-identical, the retained original index and
the original result record and epoch; repeated and competing requests; steps
that edit a transaction epoch, add a projection or repoint the root, each
refused with the format unchanged; a child process killed with SIGKILL at every
upgrade checkpoint, after which the format is exactly the original or migrated
value, authoritative bytes are unchanged, another operation cannot take over,
and the same operation resumes to completion and then reports `replayed`;
content changed between interruption and resume refused; backups equal to the
source snapshot and usable independently; and backups failing on missing,
corrupt and unreadable objects, projection, policy, transaction and manifest
with no destination left behind.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

No real cross-version migration has been run because only one format exists;
the first real format change must add its own fixture and kill rows. Steps that
would need to rewrite authoritative records are deliberately impossible with
this engine. Interchange export/import and restore procedures are 17.03–17.04.
Only APFS on macos-host-a was executed. No acceptance criterion was weakened.
<!-- /task-completion: 02.06 cycle=e3e06e4b40344ce78ab534778c9c43ae 7d31e664b060a3031df95e5ddcb4426313e001bccc50318e42ff1558a8848058 -->

<a id="todo-g02-1"></a>
## G02.1 — Accept local publication, retry and coherent-read guarantees

### Completion recorded 2026-10-04T04:03:59+00:00

Canonical task: [G02.1](TASKS.md#todo-g02-1). Recorded at HEAD `767d613619d945c7a59be461fd3274ea547c9675`.

<!-- task-completion: G02.1 cycle=21444f81602c481783e8537e8ce619e7 6379fdaa946f697113275ee1c1c8656ca5c59f8313e4119d507f16fc08136514 -->
Complete only G02.1: Accept local publication, retry and coherent-read guarantees.

Members 02.01 through 02.06 are complete in Queuetie with their own retained
evidence. This gate adds tests/test_storage_gate.py and doc/storage-gate.md; it
changes no runtime code.

Integrated scenario

One scenario runs real processes against one state root on a real filesystem.
Five writer processes submit distinct requests at once and lock losers are
retried until all publish: the result is one gap-free verified history with each
request exactly once and literal expected projections. New processes retrying
three of the requests receive the original receipts with no checkpoint reached
and an unchanged directory listing. A writer is then killed with SIGKILL
immediately before root replacement: a snapshot still shows the complete
previous generation with the intent listed as pending, another request's
submission and a direct publish both conflict without finishing that attempt,
a separate process recovers it explicitly (roll_forward), the killed request's
retry is a replay and the blocked request then publishes. With every directory
mode 0500, inspection returns the same generation with an identical listing and
a write attempt fails as storage_failure. A backup reproduces the generation;
overwriting a current projection with a claim of success yields a non-coherent
snapshot, no usable value and a refused backup.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/G02.1/attempt-001.command.txt.

`tools/run_checks.py` over test_storage_gate, test_storage_versions,
test_storage_snapshots, test_storage_recovery, test_storage_publication,
test_storage_files, test_storage_identity and the public architecture command:
exit 0; all 134 expected, discovered and executed methods passed, none missing,
unexpected or skipped; inputs and tracker files unchanged. Report SHA-256:
c9934a49ed02d97b2f01d2ffa7e0b571c508b2cca7b7ea9cae99c38390fd3f8f.

`python3 -B tools/run_domain_checks.py --output-dir verification/G02.1/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
131abdb8d5bd53688fcb0c76409d23e6549369d02112977337a5da479163494e.

`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.
One earlier developer run of the new scenario errored in the test's own
sorting of identities; it ran outside the harness and was not retained.

Scope and limitations

The concurrent-writer step starts five processes together but does not force
them to overlap; forced contention is established by the barrier rows in
test_storage_recovery and test_storage_snapshots, which this run includes.
SIGKILL ends a process, not the machine: power loss and device sync honesty are
not observable here. Only APFS on macos-host-a and one interpreter were
executed; no installed-wheel row was run. The store holds caller-supplied
projections; qualification semantics over it arrive with 05.x. The full-suite
failures that predate this work (recorded under 01.04) are unchanged. No later
sequence is completed by this gate.
<!-- /task-completion: G02.1 cycle=21444f81602c481783e8537e8ce619e7 6379fdaa946f697113275ee1c1c8656ca5c59f8313e4119d507f16fc08136514 -->

<a id="todo-03-01"></a>
## 03.01 — Define versioned candidate and action adapter contracts

### Completion recorded 2026-10-04T04:07:22+00:00

Canonical task: [03.01](TASKS.md#todo-03-01). Recorded at HEAD `a2296ae331a00f2f6a5adbf77f0196f1ea4a2b7b`.

<!-- task-completion: 03.01 cycle=4f575c663b7a4c7f8626a82f6f55e8a2 215035e3e0baf58a1cb8122725e82d802c381b30d0888ac5cef8f6d30bad17ca -->
Implemented 03.01 — Define versioned candidate and action adapter contracts.

Implementation

Added `domain/candidates.py`: six explicit candidate kinds, `InventoryEntry`
(exact path bytes, type including `absent`, mode, algorithm-tagged identity),
`Inventory` with a mandatory complete-or-unknown marker that is part of its
content identity, `Provenance` (adapter, version, consistency level, facts) and
`CapturedCandidate`, whose `admitted()` value feeds the shared evaluator so an
incomplete inventory yields `unknown`, never current. Added the new `ports`
package with version 1 of `CandidateAdapter` (capture, enumerate_inputs,
describe_action, verify_result) and `services/adapters.py`: an explicit
`AdapterRegistry` of supplied objects plus checked call functions. The registry
loads nothing by name, reads declarations without executing adapter code,
refuses property-backed declarations, unknown kinds and capabilities, other
contract versions and two adapters for one kind, and raises
`UnsupportedCapability` for a kind or capability with no adapter rather than
trying another. Everything an adapter returns is validated against the request;
untyped adapter exceptions become integrity failures. Generic ledger logic does
not import Git. Documented in doc/candidate-adapters.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/03.01/attempt-001.command.txt.

`tools/run_checks.py` over test_candidate_contracts, test_architecture_imports,
test_domain_actions, test_domain_contracts and the public architecture command:
exit 0; all 89 expected, discovered and executed methods passed (17 new), none
missing or unexpected, inputs and tracker files unchanged. Report SHA-256:
bb31258018137c479a890871fed08f8e39a0f82e286e046e56442b9fc61a6001.

The new methods use a fake adapter that records every call: a literal
canonical inventory fixture with non-UTF-8 path bytes; inventories rejected for
a missing or contradictory completeness marker; nineteen malformed entries;
duplicate and nested paths; incomplete candidates evaluating as unknown;
registration and description with zero recorded adapter calls; a declaration
property that would execute code, refused without running; strings, bytes,
classes and None refused as adapters; ten malformed declarations; git.commit
and git.integration requests raising unsupported with no call reaching the
file-set adapter; an undeclared capability refused although the method exists;
and wrong-kind, wrong-ID, wrong-provenance, non-candidate, raising and
internally forged capture results, uncaptured or changed enumerated inputs,
false completeness, mismatched descriptors and mismatched verifications, each
rejected. `tools/check_architecture.py` (including the new ports layer),
`tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

No real adapter exists yet; Git and file-set capture are 03.02–03.07. Adapters
are trusted native code: the contract validates their outputs but is not a
sandbox, and a property refusal does not stop other forms of code at import
time, which the caller controls by constructing the adapter. Only this
interpreter and platform were executed. No acceptance criterion was weakened.
<!-- /task-completion: 03.01 cycle=4f575c663b7a4c7f8626a82f6f55e8a2 215035e3e0baf58a1cb8122725e82d802c381b30d0888ac5cef8f6d30bad17ca -->

<a id="todo-03-02"></a>
## 03.02 — Discover repositories and worktrees with explicit local identity

### Completion recorded 2026-10-04T04:10:43+00:00

Canonical task: [03.02](TASKS.md#todo-03-02). Recorded at HEAD `8eb20e86fafb18a3b1f3e113e2aee895c971abcb`.

<!-- task-completion: 03.02 cycle=aeca2b097c1f48fea686570d00b591dc 0a6428942103cfadf77730674894cfca9a802c499c07628647cc64e89cb7ab89 -->
Implemented 03.02 — Discover repositories and worktrees with explicit local identity.

Implementation

Added `adapters/git/discovery.py`: `discover` resolves the common Git
directory, worktree Git directory, top level, index, object format and HEAD
(branch, unborn or detached, with object-format-tagged commits) only through
`git rev-parse` and `git symbolic-ref`, with no shell, optional locks disabled
and inherited Git location variables removed; an alternate index is honoured
only when passed explicitly. Added `domain/repositories.py`: repository and
worktree IDs (new `repo` and `wt` identity kinds) bound to path plus filesystem
identity, `ContextKey` (repository, worktree, index), and `resolve`, `register`
and explicit `relocate`, which refuse to match a moved or replaced location
silently. Added `storage/registrations.py`, which keeps registrations in the
state root with compare-and-replace under the writer lock. Documented in
doc/repositories.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. The exact harness command is retained in
verification/03.02/attempt-001.command.txt.

`tools/run_checks.py` over test_candidate_discovery, test_candidate_contracts,
test_storage_identity, test_storage_files and the public architecture command
(with `--require-command git`): exit 0; all 99 expected, discovered and
executed methods passed (18 new), none missing, unexpected or unavailable;
inputs and tracker files unchanged. Report SHA-256:
c299486b9b30559bf0724d20814958b65f83fd2cd94374405bb60cfd15e4c57a.

All new rows use real repositories created by Git in a temporary directory
whose path contains spaces: a linked worktree (shared common directory and
repository ID, distinct Git directory, index, HEAD and worktree ID); detached
and unborn HEADs; a SHA-256 repository (supported by this Git, so it ran);
an alternate index used only when explicit, including with GIT_INDEX_FILE set
in the environment, and forming a distinct context key; GIT_DIR, GIT_WORK_TREE,
GIT_COMMON_DIR and GIT_OBJECT_DIRECTORY pointing at another repository without
effect; separate Git directory and bare repositories; discovery leaving the
working tree and index bytes unchanged; two clones with identical remote URL and
HEAD and a copied directory receiving three repository IDs; a renamed
repository, a directory replaced at the same path and a moved linked worktree
each conflicting, with explicit relocation accepted only when path or identity
agrees; and persisted registrations with stale-save conflicts.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

The first development run expected Git's worktree administrative directory to
keep a space; Git replaces it with a dash, and the test was corrected. Identity
by inode assumes a local filesystem with stable inode numbers; non-UTF-8 Git
paths are refused rather than registered. Only one Git version on one platform
was executed. Candidate capture is 03.03 onward. No acceptance criterion was
weakened.
<!-- /task-completion: 03.02 cycle=aeca2b097c1f48fea686570d00b591dc 0a6428942103cfadf77730674894cfca9a802c499c07628647cc64e89cb7ab89 -->

<a id="todo-03-03"></a>
## 03.03 — Capture complete staged commit candidates without modifying the real index

### Completion recorded 2026-10-04T04:17:59+00:00

Canonical task: [03.03](TASKS.md#todo-03-03). Recorded at HEAD `8d6cdb0dbeca4a188b3a504ba26a340e1317aea1`.

<!-- task-completion: 03.03 cycle=caa902a95b9a4387b68e40f108d6d841 f1b5bfbc7393df8e507ae789aad60b608499fd7593eff95fabf77d2217019cd0 -->
Implemented 03.03 — Capture complete staged commit candidates without modifying the real index.

Implementation

Added `adapters/git/staged.py` with `capture_staged` and `StagedCommitAdapter`
(`git.commit`, capture only). The selected index (default or explicit
alternate) is listed with `git ls-files -z --stage --debug --sparse`; entries
become an exact inventory (path bytes, mode, object-format-tagged IDs), and the
tree ID is computed in-process with Git's tree format and ordering, so no
object is written. Context records the tree and expected parents (HEAD, plus
MERGE_HEAD when merging); facts record Git directory, index, HEAD state, ref,
skip-worktree count and intent-to-add paths. Unmerged entries raise a conflict;
unsupported modes and bare repositories are unsupported; intent-to-add entries
are excluded like Git excludes them; sparse directory entries are expanded with
`git ls-tree` instead of letting Git expand the index; missing blobs found by
`cat-file --batch-check` make the inventory incomplete. Discovery's Git runner
now sets GIT_NO_LAZY_FETCH and accepts stdin. Documented in doc/staged-capture.md.

Defects found by this item's verification

Comparing full repository listings showed that letting `git ls-files` expand a
sparse index refreshed the timestamps of existing tree objects; capture now
uses `--sparse` and expands sparse directories itself. The same comparison
exposed detached automatic Git maintenance from fixture commits repacking
objects during the check; the Git fixtures now disable maintenance.auto and
gc.auto. A stray test-only directory outside the sparse cone was removed.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. The exact harness command is retained in
verification/03.03/attempt-001.command.txt.

`tools/run_checks.py` over test_candidate_staged, test_candidate_discovery,
test_candidate_contracts and the public architecture command (with
`--require-command git`): exit 0; all 48 expected, discovered and executed
methods passed (12 new), none missing, unexpected or unavailable; inputs and
tracker files unchanged. Report SHA-256:
d43d1e5576ea888badffef61f9275d6171794b69c246d016b27decbf3473397b.

Every capture row asserts the real index bytes, the index timestamp and the
complete listing (paths, types, sizes, timestamps) of the repository are
unchanged, and compares the tree with real `git write-tree` run on a copy of
the index (`--missing-ok` for the missing-object row). Rows: staged versus
unstaged divergence with untracked files present; deletion, executable bit and
file-to-symlink change; intent-to-add; sparse checkout and a collapsed sparse
index giving identical inventories and tree; an unmerged merge refused with the
conflicted file untouched; a resolved in-progress merge with both parents;
unborn repository; explicit alternate index; a deleted blob reported as unknown
without being fetched; a newline path and a non-UTF-8 path; a gitlink; SHA-256;
and capture through the adapter registry with other kinds unsupported.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Only the default commit mode (the whole index) is captured; `-a`, pathspec and
`--only` modes are 12.01. This APFS volume refuses non-UTF-8 file names, so
that path was placed in the index directly with `update-index --index-info`.
Unavailability is checked for blobs, not for trees, which are recomputed.
Only one Git version on one platform was executed. No acceptance criterion was
weakened.
<!-- /task-completion: 03.03 cycle=caa902a95b9a4387b68e40f108d6d841 f1b5bfbc7393df8e507ae789aad60b608499fd7593eff95fabf77d2217019cd0 -->

<a id="todo-03-04"></a>
## 03.04 — Capture workspace and non-Git file-set candidates with honest consistency

### Completion recorded 2026-10-04T04:20:37+00:00

Canonical task: [03.04](TASKS.md#todo-03-04). Recorded at HEAD `5344a8379f8a5660b1d2e8891cc2ce43ee513743`.

<!-- task-completion: 03.04 cycle=4520778b13524172a72d9eff22039a10 94410a9cc894189f72d4c3c4622a69cb530c6c20da86d0367319d1af79b105b5 -->
Implemented 03.04 — Capture workspace and non-Git file-set candidates with honest consistency.

Implementation

Added `adapters/files/workspace.py`. `capture_fileset` captures explicitly
declared relative files and directories (walked without following links) plus
named external inputs (`:external/<name>`); `capture_workspace` captures a Git
working tree as on disk, with every tracked path as an input (deleted ones
`absent`) and untracked or ignored files only when declared, naming excluded
files that exist in the `excluded_present` fact. Each input records path bytes,
type, executable mode and a SHA-256 of file bytes or link target. Inputs are
observed in two passes comparing content, type, mode, inode, change time and
modification time, and each read checks for replacement or modification; any
difference, special file or unreadable entry becomes a named unknown reason and
the inventory is incomplete. Without a store the level is `observation`; with a
state root the hashed bytes are staged as objects and the level is `immutable`.
`verify_unchanged` re-observes inputs after a check. Documented in
doc/workspace-capture.md, including what cannot be detected.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. The exact harness command is retained in
verification/03.04/attempt-001.command.txt.

`tools/run_checks.py` over test_candidate_workspace, test_candidate_staged,
test_candidate_discovery, test_candidate_contracts and the public architecture
command: exit 0; all 61 expected, discovered and executed methods passed (13
new), none missing or unexpected; inputs and tracker files unchanged. Report
SHA-256: fc1eb665ad6d87a71c18c66df7894944559a9cac3d4e94d9baf76909b55f7432.

Rows: a literal inventory with files, an executable, file and directory
symlinks (recorded as links) and an absent declared path; external inputs;
snapshot mode retaining exactly the hashed bytes; an edit and an addition
between passes reported as unknown with the edited path excluded and the shared
evaluator returning `unknown`; an ABA rewrite back to identical bytes detected
by change time; twenty captures under a real concurrent writer thread, none
complete with a wrong entry and at least one incomplete (stable across six
repeated runs before the harness run); a FIFO and a mode-000 file; drift after
a check; Git working trees with tracked edits, a deleted tracked file,
untracked files and ignored fixtures included only when declared and otherwise
named as excluded; the repository listing and index unchanged; bare refused.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

A change made and undone without altering inode change time, a change before
the first pass, and changes after the last pass are not detected by capture;
the documentation states this. APFS refuses non-UTF-8 file names, so that row
was not executed here; the code handles paths as bytes and the row remains for
a Linux platform run (20.01). Ignored-directory listing relies on Git's
standard exclude rules. Only one platform was executed. No acceptance
criterion was weakened.
<!-- /task-completion: 03.04 cycle=4520778b13524172a72d9eff22039a10 94410a9cc894189f72d4c3c4622a69cb530c6c20da86d0367319d1af79b105b5 -->

<a id="todo-04-01"></a>
## 04.01 — Stream message and regular-file evidence into owned objects

### Completion recorded 2026-10-04T04:23:36+00:00

Canonical task: [04.01](TASKS.md#todo-04-01). Recorded at HEAD `a1d4e0e96bd4de06f8a1c115edd831c54951191d`.

<!-- task-completion: 04.01 cycle=d317b56da5ce4555901a727b195a67f1 43acac8a99d52b6ee79ce833e1cb5b839a9320c97649120fbc6be35ba9d7856f -->
Implemented 04.01 — Stream message and regular-file evidence into owned objects.

Implementation

Added `storage/evidence.py` with `capture_message`, `capture_stream` and
`capture_file`. Each reads its input once in chunks of at most 1 MiB into a
private temporary file in the object store, computing SHA-256 and size as it
goes, then links the result into `objects/sha256/<digest>` without taking the
writer lock. A capture record in `staging/` holds the capture ID, kind, object
digest, size and provenance facts but never the payload. Identical bytes share
one object while captures stay distinct. Messages are exact UTF-8 without
normalization (invalid bytes and surrogates refused, checked incrementally
across chunks); streams and files are bytes. Empty evidence needs explicit
permission. Exceeding the size limit, read errors, interruption and disk
failures remove the temporary file and raise. Files must be regular, the
inspected inode, and unchanged in size and timestamps while read; source path,
device, inode and modification time are recorded. `read_capture` verifies
objects; `discard` removes staging records. Documented in doc/evidence-capture.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/04.01/attempt-001.command.txt.

`tools/run_checks.py` over test_evidence_capture, test_storage_publication,
test_storage_files and the public architecture command: exit 0; all 64
expected, discovered and executed methods passed (15 new), none missing or
unexpected; inputs and tracker files unchanged. Report SHA-256:
9113714853ffa20788f41e2a010f9fe474da5762e044d500ad60a70b0a09d179.

Rows: a Unicode message stored byte-exactly with a record that does not contain
the body; composed versus decomposed text giving different objects, a kept BOM,
and five invalid inputs refused; UTF-8 split across chunks; empty message and
stream refused unless allowed; identical bytes deduplicated across two captures
with a reused capture ID conflicting; a binary stream; a stream failing with EIO
and one interrupted with KeyboardInterrupt, each leaving no object, record or
temporary file; a limit rejecting rather than truncating; injected ENOSPC on
write, sync and link with descriptors closed; a source overwritten and deleted
after capture with the captured bytes intact; a 64 MiB file read in chunks no
larger than 1 MiB with its digest matching hashlib; a file appended to during
the read discarded as a conflict; FIFO, symlink, directory, unreadable, missing
and relative sources refused; tampered and deleted objects detected.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Capture records are not yet published into a ledger generation; binding,
pinning and reclamation of staged content are 04.03. A change to a file that
restores its size and timestamps within the read cannot be detected. Only one
platform was executed. No acceptance criterion was weakened.
<!-- /task-completion: 04.01 cycle=d317b56da5ce4555901a727b195a67f1 43acac8a99d52b6ee79ce833e1cb5b839a9320c97649120fbc6be35ba9d7856f -->

<a id="todo-04-02"></a>
## 04.02 — Capture directories with complete manifests and safe entry semantics

### Completion recorded 2026-10-04T04:26:06+00:00

Canonical task: [04.02](TASKS.md#todo-04-02). Recorded at HEAD `3c921d55c3f3f38f11d5f513b48cf39f821bbc13`.

<!-- task-completion: 04.02 cycle=4271af59d23c4ae1bcee50fa52eb81e6 e3c09df34b96371432c0e17a49d2dc6754c458e0dbb9926ae01ab4d86920ad6c -->
Implemented 04.02 — Capture directories with complete manifests and safe entry semantics.

Implementation

Split `storage/evidence.py` ingestion into object storage and record writing,
and added `capture_directory`, `directory_manifest` and `colliding`. Every
regular file is stored as an owned object and a canonical manifest (exact path
bytes, type, mode, identity, size, empty directories, hard-link groups) is
stored as an object named by the capture record. Symbolic links are recorded by
target and never followed; absolute or escaping targets are refused, as are
FIFOs, sockets and devices and paths colliding under case folding or Unicode
normalization. The population (paths, types, inodes, sizes, timestamps) is
listed before and after and each file must be unchanged while read; any
difference discards the capture. Empty directories are recorded unless the
caller declares them irrelevant. `read_capture` now checks size only for
non-directory kinds, whose object is the payload itself. Documented in
doc/evidence-capture.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/04.02/attempt-001.command.txt.

`tools/run_checks.py` over test_evidence_directories, test_evidence_capture,
test_storage_publication and the public architecture command: exit 0; all 43
expected, discovered and executed methods passed (9 new), none missing or
unexpected; inputs and tracker files unchanged. Report SHA-256:
dcb1bfc7ed2909589ffc09fd4da83c4bd63b2ff9557e2ec11194222f0b3fe7e7.

Rows: a literal manifest with a nested file, a zero-byte file, an executable, an
internal symlink, a newline in a name and an empty directory, plus the variant
without empty directories; a 60-level tree; three escaping symlink shapes and a
FIFO refused with no record left; a hard-link group; case and NFC/NFD collisions
detected and refused; a file added mid-capture, a file edited and a file
deleted while read, each discarding the capture; twenty captures under a real
concurrent writer with at least one refused and every accepted manifest's
object matching its digest; a size limit; a tampered object; and invalid paths.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

APFS is case- and normalization-insensitive, so colliding names cannot be
created here; collision detection was exercised directly and through the
capture path with an injected collision. Non-UTF-8 names likewise cannot be
created on APFS; names are handled as bytes and that row remains for a Linux
run (20.01). Objects stored before a discarded capture remain until 04.03's
reclamation. One earlier development run failed on two test-side mistakes (a
sort-order expectation and the size check for directory records, now fixed in
read_capture). No acceptance criterion was weakened.
<!-- /task-completion: 04.02 cycle=4271af59d23c4ae1bcee50fa52eb81e6 e3c09df34b96371432c0e17a49d2dc6754c458e0dbb9926ae01ab4d86920ad6c -->

<a id="todo-04-03"></a>
## 04.03 — Bind capture handles, manifests and staged-object lifetimes

### Completion recorded 2026-10-04T04:28:14+00:00

Canonical task: [04.03](TASKS.md#todo-04-03). Recorded at HEAD `089fda8ab492362abcb1e640f5159a63aa4dc2fe`.

<!-- task-completion: 04.03 cycle=0ce8631031a14063bcb1e8193080efa9 ec4a7639174f9931a97684b0989fdc326a36bd983dba85c3c4db3084d34d3a89 -->
Implemented 04.03 — Bind capture handles, manifests and staged-object lifetimes.

Implementation

Added `storage/lifetimes.py`. `handle` returns an immutable verified `Handle`
with the capture record, attachment identity (capture ID), blob identity
(stored object) and every needed object, including a directory's file objects.
`bind` builds a `Binding` of exact attachments and objects with a digest, and
`verify_binding` confirms at application time that the same captures still name
the same verified objects, reserving and completing nothing. `hold`/`release`
keep a binding's content alive until an expiry time; a hold on missing content
is refused. `reclaim` runs under the writer lock, refuses while a publication
is pending, treats as live everything referenced by any published transaction
(expanding directory manifests), by an unexpired hold, by a capture record
younger than the grace period, or written to the object store within it, and
deletes expired holds, abandoned capture records and unreferenced objects, with
a dry-run report. Documented in doc/evidence-capture.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/04.03/attempt-001.command.txt.

`tools/run_checks.py` over test_evidence_lifetimes, test_evidence_directories,
test_evidence_capture, test_storage_snapshots, test_storage_publication and the
public architecture command: exit 0; all 70 expected, discovered and executed
methods passed (12 new), none missing or unexpected; inputs and tracker files
unchanged. Report SHA-256:
d7dfd8215c295a5e1e207baa02d095704283de44d5aeb66820aa10f5c9c05a03.

Rows: two captures of identical bytes with one blob and two attachments;
directory handles listing file objects; a binding still valid after the source
file was overwritten and failing once the object was deleted; previews leaving
no hold or publication; recent staging kept and aged staging reclaimed after a
dry run; shared content kept while a published transaction references it;
published directory file objects kept; a hold keeping content until expiry and
release ending it; a hold on missing content refused; an object whose record
was not yet written kept within the grace period; reclamation refused under a
held lock and with a pending intent; and eight threads capturing identical
bytes concurrently into one object with eight distinct attachments.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Expired staging tokens are holds with an expiry; the grace period, not a lock,
protects captures racing reclamation, so a capture that takes longer than the
grace period between storing bytes and writing its record could lose its
object (it then fails verification rather than succeeding with missing bytes).
Retention classes and payload policies are sequence 16. One development run
failed because a test used a fixed future clock where it meant the real clock.
No acceptance criterion was weakened.
<!-- /task-completion: 04.03 cycle=0ce8631031a14063bcb1e8193080efa9 ec4a7639174f9931a97684b0989fdc326a36bd983dba85c3c4db3084d34d3a89 -->

<a id="todo-03-05"></a>
## 03.05 — Materialize captured candidates in isolated execution directories

### Completion recorded 2026-10-04T04:30:36+00:00

Canonical task: [03.05](TASKS.md#todo-03-05). Recorded at HEAD `277f500baafb0a3ed91fa5d315116f0195550ee1`.

<!-- task-completion: 03.05 cycle=ddcdad07c843447da4a66eebdf45477c 0af071022453c2990eebfbf442aad9bf7678237bdc73a29c6e72e62dca207960 -->
Implemented 03.05 — Materialize captured candidates in isolated execution directories.

Implementation

Added `adapters/files/materialize.py`. `materialize` writes a captured
candidate into a new private (0700) directory under the `raw` profile: exact
captured bytes and executable bits, captured symlink targets, absent entries
kept absent, and no checkout, filter, hook or download. Commit content comes
from `git cat-file --batch`; file-set and workspace content from the state
root's object store. Every byte string is checked against its captured identity
before writing and every entry is read back afterwards; the `Receipt` records
candidate, profile, destination and each path, type, mode and SHA-256 of the
effective bytes. Incomplete or observed-only candidates, unavailable or
mismatched objects, filter/text/eol/working-tree-encoding/ident attributes, LFS
pointers, submodule gitlinks, colliding paths, existing destinations and
destinations inside the source checkout are refused with no directory left.
Workspace snapshots now also retain symlink targets in the store. Documented
in doc/materialization.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. Exact harness commands are retained beside each attempt.

verification/03.05/attempt-001: exit 1, 66 of 67 passed. The failure was
test_candidate_workspace.FileSets.test_snapshot_mode_retains_the_hashed_bytes,
whose expected set of stored objects predated retaining symlink targets. The
expectation was updated to include the two targets; the report is retained
(SHA-256 d0c7ba379ee4c0199fae02f75ca38ab103155a2a98cbf12557c5100839d11c52).

verification/03.05/attempt-002: `tools/run_checks.py` over
test_candidate_materialize, test_candidate_workspace, test_candidate_staged,
test_candidate_discovery, test_candidate_contracts and the public architecture
command: exit 0; all 67 expected, discovered and executed methods passed (6
new), none missing or unexpected; inputs and tracker files unchanged. Report
SHA-256: c4024585471049081098c6aa87a07e1bbe7e48772d7975e2ccc99be112d3804d.

Rows: a staged candidate (partially staged file, executable, symlink) whose
materialized tree has exactly the staged bytes, modes and link, whose receipt
matches the inventory, and whose source checkout listing is unchanged; a
snapshot file set restored from the store after the source changed; refusals
for an observed file set, an incomplete commit capture, `filter=lfs`,
`eol=crlf` and `text` attributes, an LFS pointer, a submodule gitlink, an
injected path collision, a destination inside the checkout, an existing or
relative destination, an unknown profile and forged object content.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Only the raw profile exists; filter-applying, LFS-fetching and submodule
profiles are not implemented and are refused rather than approximated. A
candidate whose attributes declare `text=auto` is also refused, which is
conservative. Collisions cannot be created on APFS and were injected. Only one
platform was executed. No acceptance criterion was weakened.
<!-- /task-completion: 03.05 cycle=ddcdad07c843447da4a66eebdf45477c 0af071022453c2990eebfbf442aad9bf7678237bdc73a29c6e72e62dca207960 -->

<a id="todo-04-04"></a>
## 04.04 — Support external references without pretending to own their bytes

### Completion recorded 2026-10-04T04:32:15+00:00

Canonical task: [04.04](TASKS.md#todo-04-04). Recorded at HEAD `6f77517532fc0a56c558c2141d84a469732049a5`.

<!-- task-completion: 04.04 cycle=e03609462b594366b383360ea1cd647f 72a76feb85aa6c9dfedf06f79c605b4856d9b221f7317149fde6d7189d98a2a3 -->
Implemented 04.04 — Support external references without pretending to own their bytes.

Implementation

Added `storage/references.py`. `add_reference` records a locator in
`references/<id>.json` and, for a local file when `digest` is requested, the
SHA-256, size and file identity read once; no bytes are copied. Non-local
locators can be recorded only without a digest and are never fetched.
`status` reports ownership (owned or external) and availability: owned
evidence is `owned_original`, `corrupt` or `missing`; references are
`external_available` (noting identical bytes at a replaced file),
`external_missing`, `external_changed`, `external_unreadable` or
`external_unverified`. `require` refuses a reference where retained evidence is
needed and refuses anything unverifiable where verified evidence is needed.
Documented in doc/evidence-capture.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/04.04/attempt-001.command.txt.

`tools/run_checks.py` over test_evidence_references, test_evidence_lifetimes,
test_evidence_capture and the public architecture command: exit 0; all 36
expected, discovered and executed methods passed (8 new), none missing or
unexpected; inputs and tracker files unchanged. Report SHA-256:
effa1749e98a3196c8e887fc62bff1ea0059bb15d5daa3f968eb632bb14e4cb6.

Rows: a reference with literal digest and size and no stored objects, reported
external beside an owned capture of the same file; a file moved away and back,
rewritten, exchanged for identical bytes and replaced by a directory; chmod 000
on the file and on its parent directory; references without digests, an https
locator and a remote-host file URL with `socket.socket` patched to fail, and a
local file URL; an executable script referenced and captured with its marker
file never created; gates requiring retained or verified evidence against
digested, undigested, owned and deleted evidence; owned evidence with a
tampered and then deleted object; invalid locators, IDs, duplicates and FIFOs.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Human and API presentation of the distinction is the `Status.ownership` and
`availability` values; CLI rendering is 08.04. References are not yet
published into a generation or bound to results; that consumer is 05.03.
Only one platform was executed. No acceptance criterion was weakened.
<!-- /task-completion: 04.04 cycle=e03609462b594366b383360ea1cd647f 72a76feb85aa6c9dfedf06f79c605b4856d9b221f7317149fde6d7189d98a2a3 -->

<a id="todo-04-05"></a>
## 04.05 — Record assertion, import and execution provenance independently

### Completion recorded 2026-10-04T04:34:09+00:00

Canonical task: [04.05](TASKS.md#todo-04-05). Recorded at HEAD `5b65c32612056af850d378c551e585e0f4f70993`.

<!-- task-completion: 04.05 cycle=11e9bd7db55c4e429374b7e4cec19c9a 50e3de7ea3696cce91128f3c3b60e6c8b5f8428d5cb9c39136f6844ece57a873 -->
Implemented 04.05 — Record assertion, import and execution provenance independently.

Implementation

Added `domain/provenance.py`: four origin classes (manual_assertion,
imported_report, captured_execution, derived) in an `Origin` value with an
asserted actor, claimed run/candidate/epoch, attachment time, derived sources
and trusted verification facts. `captured_execution` requires an
`ExecutionReceipt` matching its claims, issued only through
`issue_execution_receipt` for the execution service; direct construction,
issuer replacement and dictionaries are refused. `origin_from_request` admits
only manual assertions and imports and refuses requests to label evidence as
observed execution. `import_report` preserves a report's own run, candidate and
epoch and refuses contradicting caller values. `with_verification` annotates
without changing the class. `admissible` applies the gate's `evidence.accept`
list: execution is satisfied only by captured execution, other kinds only where
accepted, and imports or executions must name the qualified candidate and
epoch. Documented in doc/provenance.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/04.05/attempt-001.command.txt.

`tools/run_checks.py` over test_evidence_provenance, test_evidence_references,
test_catalogue_parser and the public architecture command: exit 0; all 53
expected, discovered and executed methods passed (11 new), none missing or
unexpected; inputs and tracker files unchanged. Report SHA-256:
06597f4986c5b8bf9c14770c44cc1a2669998107dbf2dba1c55348583967c0bc.

`tools/run_domain_checks.py --output-dir verification/04.05/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
a1d7a52bf55308730d9b11ab80bb0676ab3ef4bc0a1b9baeabd513d72b527933.

Rows: requests for captured_execution, unknown kinds and smuggled execution
fields refused; an execution origin without a receipt, a receipt with a forged
issuer, a dictionary receipt, a replaced issuer and mismatched claims refused;
verification facts leaving an import unable to satisfy an execution-only gate;
derived sources required exactly for derived evidence; preserved report claims,
contradicting candidate and epoch refused, non-numeric epochs refused; a report
from epoch 0 attached today refused for epoch 1; a report without candidate
refused; manual messages accepted by unrestricted and message gates and
refused by execution-only and file gates; captured executions accepted only
for their own candidate and epoch.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Origins are not yet stored with results or attachments; recording them is the
consumer work of 05.03 and 10.x. The receipt-issuer restriction is in-process
API discipline, not protection against hostile code. Only this interpreter and
platform were executed. No acceptance criterion was weakened.
<!-- /task-completion: 04.05 cycle=11e9bd7db55c4e429374b7e4cec19c9a 50e3de7ea3696cce91128f3c3b60e6c8b5f8428d5cb9c39136f6844ece57a873 -->

<a id="todo-04-06"></a>
## 04.06 — Expose integrity inspection, withdrawal and derivation relations

### Completion recorded 2026-10-04T04:36:08+00:00

Canonical task: [04.06](TASKS.md#todo-04-06). Recorded at HEAD `3ee1fa55945a307fbf9714074950bca45d9ea7b5`.

<!-- task-completion: 04.06 cycle=69f0a328d9a94a889f5aca160ff10a00 dac5ccf0ad26883e8b4e7914d5000fce06b9bc519dbc77dd7b7a6c779459310b -->
Implemented 04.06 — Expose integrity inspection, withdrawal and derivation relations.

Implementation

Added `storage/inspection.py`: `inspect` looks up and verifies evidence
read-only and reports ownership, one availability and relations, keeping
`owned_original`, `corrupt` (including a damaged directory member or manifest),
`missing`, `deleted_by_policy`, `derivative_only`, `withdrawn` and the external
reference states distinct. `withdraw` records a permanent reasoned withdrawal;
`record_policy_deletion` writes the tombstone retention will use;
`record_derivation` records an immutable original-to-derivative relation, and a
derivative is reported as derived, never returned as its original. Added
`domain/withdrawal.py`: `withdraw_results` proposes the successor
qualification with the affected results withdrawn (applicable to every
qualification sharing the evidence, never editing results), and `annotate`
reports withdrawals affecting a finalized action without changing its receipt.
Documented in doc/evidence-capture.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/04.06/attempt-001.command.txt.

`tools/run_checks.py` over test_evidence_inspection, test_evidence_references,
test_evidence_provenance, test_evidence_lifetimes, test_evidence_directories,
test_evidence_capture, test_domain_actions, test_domain_contracts and the
public architecture command: exit 0; all 103 expected, discovered and executed
methods passed (7 new), none missing or unexpected; inputs and tracker files
unchanged. Report SHA-256:
a6c03dcdec5d7f2734d1cb9989f319a42531c147042ac00d8580f6932932d783.

`tools/run_domain_checks.py --output-dir verification/04.06/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
2afd708e0f095a7854e9692bec4ec6f60f41a57f1e2b825e5afb58639ce8d4ff.

Rows: six pieces of evidence that are respectively corrupt, missing, deleted by
policy, external and missing, withdrawn and intact, each reported distinctly;
an altered directory member and an altered manifest reported corrupt;
inspection of a store whose directories are all mode 0500 with an unchanged
listing; a lossy summary of a deleted original reported as `derivative_only`
with the original's identity; permanent, reasoned withdrawal; one withdrawal
applied to two qualifications making both not ready with results unchanged;
and a finalized action annotated with the withdrawal while its receipt and
captured qualification stay identical.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Mapping withdrawn attachments to result IDs and publishing withdrawal as a
ledger transaction are consumer work for 05.x and 08.04; retention writes
tombstones in 16.05. Only one platform was executed. No acceptance criterion
was weakened.
<!-- /task-completion: 04.06 cycle=69f0a328d9a94a889f5aca160ff10a00 dac5ccf0ad26883e8b4e7914d5000fce06b9bc519dbc77dd7b7a6c779459310b -->

<a id="todo-g04-1"></a>
## G04.1 — Accept owned evidence and provenance boundaries

### Completion recorded 2026-10-04T04:37:58+00:00

Canonical task: [G04.1](TASKS.md#todo-g04-1). Recorded at HEAD `0ad4812100bf763c6dfcd4de4b3da5a04172bf83`.

<!-- task-completion: G04.1 cycle=86831871804c41cba662cad81f8e9831 9510b7cf621584a3a009103728e2da64b50e443ff3ee99a2254e11aa949e003e -->
Complete only G04.1: Accept owned evidence and provenance boundaries.

Members 04.01 through 04.06 are complete in Queuetie with their own retained
evidence. This gate adds tests/test_evidence_gate.py and doc/evidence-gate.md,
and fixes one defect the integration found.

Defect found and fixed

Reclamation treated the capture record of published content as abandoned once
its hold expired, deleting the record (so the attachment could no longer be
inspected) while keeping the object. `storage/lifetimes.reclaim` now keeps any
capture record whose object a published transaction references. The 04.03
regression that encoded the old behaviour was corrected to assert no abandoned
captures and that the handle still resolves; a Queuetie note on 04.03 records
this. The first in-development run of the gate scenario that exposed it was not
under the harness and is not retained.

Integrated scenario

On a real store: message, stdin stream, file and directory captures with
literal digests; two threads capturing identical bytes sharing one blob with
distinct attachments; an EIO-interrupted stream leaving nothing; a binding over
message, file and directory verified after the source file was rewritten, held,
and referenced by a published generation whose snapshot is coherent; an import
preserving its report's run admitted for a file gate but not an execution-only
gate, a request for captured execution refused, and a runner-issued execution
admitted; a reference refused where retained evidence is required while the
owned capture passes; a withdrawal and a lossy derivation reported distinctly;
and reclamation after the hold expired deleting abandoned shared bytes while
the published file, message and directory content and their records remain.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/G04.1/attempt-001.command.txt.

`tools/run_checks.py` over test_evidence_gate, test_evidence_inspection,
test_evidence_references, test_evidence_provenance, test_evidence_lifetimes,
test_evidence_directories, test_evidence_capture, test_storage_snapshots,
test_storage_publication and the public architecture command: exit 0; all 97
expected, discovered and executed methods passed, none missing or unexpected;
inputs and tracker files unchanged. Report SHA-256:
a90beefe6ec12a4dc2015856fa330c9ebed50444d315fc4ebfa4d621ddb94841.

`tools/run_domain_checks.py --output-dir verification/G04.1/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
d6ae09ab1dfd9f092108e2cd762108e78026cb245b684e35c695b007b129eaf8.

`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Evidence is not yet attached to stored results through the qualification
services (05.x) or exposed by the CLI (08.x). Non-UTF-8 and colliding names
cannot be created on APFS and remain Linux rows for 20.01. Only one platform and
interpreter were executed; no installed-wheel row was run. No later sequence is
completed by this gate.
<!-- /task-completion: G04.1 cycle=86831871804c41cba662cad81f8e9831 9510b7cf621584a3a009103728e2da64b50e443ff3ee99a2254e11aa949e003e -->

<a id="todo-05-01"></a>
## 05.01 — Create, select, close and archive stable qualification cases

### Completion recorded 2026-10-04T04:41:19+00:00

Canonical task: [05.01](TASKS.md#todo-05-01). Recorded at HEAD `53b60c72ec1ba340362cbd8f4c5b5d2849944f91`.

<!-- task-completion: 05.01 cycle=02178a14f6984fcdaac484040bb8d031 bc70d6803854d7cd2fe3343c31688ae42068da96f12d2e8e88dcf4d1855568b3 -->
Implemented 05.01 — Create, select, close and archive stable qualification cases.

Implementation

Added `domain/cases.py`: `Case` (stable qualification ID, worktree-and-index or
explicit `none:<name>` context, frozen qualification, state open /
closed_finalized / abandoned / unresolved, archived flag, origin, closing
facts) and `CaseBook` with at most one selected open case per context.
`open_case` refuses existing IDs and requires a fresh frozen qualification;
`select_case` stays within the case's own context; `close_case` requires
exactly one of a finalized action or an abandonment reason and the expected
revision, and closes the qualification so reset, recording and refresh refuse
it; `mark_unresolved`/`resolve_case` cover unknown action outcomes;
`archive_case` hides settled cases without deleting anything; successors name
their origin. Added `domain/codec.py`, an allowlisted encoder that never stores
private capture fields and rebuilds every value through its constructor, and
`storage/cases.py`, which publishes changed cases as per-case projections of
one generation through the idempotent publisher and reloads the book.
Documented in doc/cases.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/05.01/attempt-001.command.txt.

`tools/run_checks.py` over test_qualification_cases, test_policy_revisions,
test_domain_contracts, test_storage_recovery, test_storage_snapshots and the
public architecture command: exit 0; all 94 expected, discovered and executed
methods passed (9 new), none missing or unexpected; inputs and tracker files
unchanged. Report SHA-256:
13c8e495cbb45ca36211be6e6ef01066925e1548fe7d5431987e148ef65d8b63.

`tools/run_domain_checks.py --output-dir verification/05.01/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
840e9f34e66834c67e50d2a5c41c52489f32aca647e299281cb2c9239c65f34c.

Rows: three cases across two worktrees of one repository with independent
current selections and cross-context selection refused; repeated IDs, recorded,
unfrozen and mismatched qualifications refused; abandonment recorded with its
reason and no selection, separately from finalized closure, and malformed or
stale closes refused; a closed case refusing reset, recording, refresh and
selection, with a successor linked to it; unresolved, resolved and archived
cases with archived history still retrievable; explicit non-Git contexts with
empty profiles that forbid and allow emptiness; a five-step case book stored
and reloaded identically after each generation, including a refreshed, recorded
and reset qualification evaluated identically; a replayed save and a stale book
refused; and codec refusals of unknown types, extra fields, bad bytes and a
tampered policy ID.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Candidate refresh within a case is 03.06; tickets and results are 05.02-05.03.
Each save rewrites the changed cases' complete projections; scaling is sequence
18. Only one platform was executed. No acceptance criterion was weakened.
<!-- /task-completion: 05.01 cycle=02178a14f6984fcdaac484040bb8d031 bc70d6803854d7cd2fe3343c31688ae42068da96f12d2e8e88dcf4d1855568b3 -->

<a id="todo-03-06"></a>
## 03.06 — Publish candidate refresh with immutable history and exact comparison bases

### Completion recorded 2026-10-04T04:43:29+00:00

Canonical task: [03.06](TASKS.md#todo-03-06). Recorded at HEAD `e682053996453415132e8d3de7a926b0e2500ebb`.

<!-- task-completion: 03.06 cycle=4eb0367640a746d8b7abec2e9172ac68 a0608ffac062afd83e7bd69c896f39596a4d50b136b580b0f16ab8bd2bf42a87 -->
Implemented 03.06 — Publish candidate refresh with immutable history and exact comparison bases.

Implementation

Cases now carry an immutable history of captured candidates, whose latest
admitted value must be the qualification's candidate, and the case store
persists it. `domain.cases.refresh_candidate` advances an open case to a new
captured candidate with each gate's projection for it, keeping every earlier
candidate and every result's original candidate ID; same content, context and
completeness is a no-op, and reused candidate IDs, another kind, stale
revisions and closed cases are refused. The shared evaluator already compares
each selected result with its own captured projection. `services/refresh.py`
adds publication-time checks: the capture must come from the case's own
worktree and index, and an immediate recapture must match, otherwise the
refresh conflicts. Concurrent publications are serialized by the case store's
stale-book check. Documented in doc/cases.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. The exact harness command is retained in
verification/03.06/attempt-001.command.txt.

`tools/run_checks.py` over test_candidate_refresh, test_qualification_cases,
test_candidate_staged, test_candidate_discovery, test_domain_contracts and the
public architecture command: exit 0; all 67 expected, discovered and executed
methods passed (6 new), none missing or unexpected; inputs and tracker files
unchanged. Report SHA-256:
506084d4fa872aa0b4d90f424a418f8532ecdaf7d4e2e358e471dd55cb4ced85.

Rows use real staged captures: an integration-only edit leaving the unit result
from candidate 1 current; a new integration result from candidate 2, then a
third candidate judged against each result's own baseline, then an exact
revert making both current, with four candidates in history and result
candidate IDs unchanged; a shared source edit staling both; a recapture with a
new ID but identical content returning the same book; a capture whose sources
were restaged before publication refused; a moved HEAD producing a new
candidate with different parents and unchanged applicability; captures from a
linked worktree and an alternate index refused; two refreshes computed from one
book where the second publication is refused and the store holds the first;
and stale revisions, missing projections, reused IDs and closed cases refused.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Gate projections are supplied by the caller (here, the identities of files
under declared prefixes); computing them from declared inputs is 06.03. The
recapture check narrows but cannot close the window between recapture and the
lock-protected publication. Only one platform was executed. No acceptance
criterion was weakened.
<!-- /task-completion: 03.06 cycle=4eb0367640a746d8b7abec2e9172ac68 a0608ffac062afd83e7bd69c896f39596a4d50b136b580b0f16ab8bd2bf42a87 -->

<a id="todo-03-07"></a>
## 03.07 — Represent branch, integration and artifact candidates explicitly

### Completion recorded 2026-10-04T04:45:52+00:00

Canonical task: [03.07](TASKS.md#todo-03-07). Recorded at HEAD `3109dfa58100900a611b017ea7aab69841d382bf`.

<!-- task-completion: 03.07 cycle=3885ccb140864e3bb293c6d671eec732 51288ee5f26b8b481c3bbd0183debdba1d09d4a5a24b32f7ecbfb3678fd83c24 -->
Implemented 03.07 — Represent branch, integration and artifact candidates explicitly.

Implementation

Added `adapters/git/integration.py`. `capture_branch` captures a source tip's
full tree as `git.branch`. `capture_integration` captures `git.integration`
candidates with source and destination refs and tips, every merge base, the
mode (merge, squash, fast-forward), the proposed result tree from
`git merge-tree --write-tree` (no ref, index or worktree change) and the
result's parents; fast-forward requires an ancestor destination, conflicts make
the inventory incomplete naming the paths, and unrelated histories are
unsupported. `integration_projection` makes destination tip, merge bases, mode
and result tree inputs of integration-bound gates. `capture_artifact` stores
named files as owned objects in an immutable `artifact` manifest whose
relation to any source exists only in explicit receipt facts. Documented in
doc/integration-candidates.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. The exact harness command is retained in
verification/03.07/attempt-001.command.txt.

`tools/run_checks.py` over test_candidate_integration and the other candidate
modules with the public architecture command: exit 0; all 82 expected,
discovered and executed methods passed (9 new), none missing or unexpected;
inputs and tracker files unchanged. Report SHA-256:
af96f0bc8f2b3e52c0bad136bdc515065f1c831fb8d6b4b7ca9561f18353bc1d.

Rows: a branch tree matching `rev-parse feature^{tree}`; a merge integration
recording the real merge base and result entries with refs, index and working
directory unchanged, and a squash with the same tree but one parent; a
fast-forward allowed then refused after the destination advanced; a content
conflict left unknown with the path named and an incomplete projection; a
criss-cross history recording two merge bases; an integration result and a
source-only branch result both stale after the destination advanced, and an
unchanged recapture giving an identical projection; source movement changing
the projection; invalid modes, refs and unrelated histories; and an artifact
manifest of owned files unaffected by a later rebuild, with relations present
only through allowed receipt facts.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Merge results follow this Git's default merge strategy with no options;
strategy options and resolved conflict results are 13.02-13.03. Integration
gates use `integration_projection`; mapping it into gate input contracts is
06.x. Only one Git version on one platform was executed. One development run
failed on a test fixture whose "unrelated" repository had an identical root
commit and on colliding derived capture IDs, which now use a hash. No
acceptance criterion was weakened.
<!-- /task-completion: 03.07 cycle=3885ccb140864e3bb293c6d671eec732 51288ee5f26b8b481c3bbd0183debdba1d09d4a5a24b32f7ecbfb3678fd83c24 -->

<a id="todo-g03-1"></a>
## G03.1 — Accept immutable candidate and input-domain capture

### Completion recorded 2026-10-04T04:48:20+00:00

Canonical task: [G03.1](TASKS.md#todo-g03-1). Recorded at HEAD `29cfb6b8209011b1b390f3c7ab773e81379f5893`.

<!-- task-completion: G03.1 cycle=e3c85e77428645db9959f6c242b3d8ec 6354413d116b35617bca5f5bd79f70e63a44d82f3345381788dd5c589645a1bb -->
Complete only G03.1: Accept immutable candidate and input-domain capture.

Members 03.01 through 03.07 are complete in Queuetie with their own retained
evidence. This gate adds tests/test_candidate_gate.py and
doc/candidate-gate.md and clarifies doc/integration-candidates.md; it changes
no runtime code.

Integrated scenario

In a real repository with a linked worktree, a partially staged edit, an
unstaged edit and an untracked file: one repository and two worktrees are
registered with shared repository and distinct worktree identities; staged
(through the adapter registry), workspace snapshot, branch, merge integration,
file-set snapshot and artifact candidates are captured; all six differ by kind,
content and context, staged and on-disk bytes of the same file differ, and the
untracked file appears only in the workspace candidate that declared it; the
staged and workspace candidates materialize with exactly their captured bytes;
an observed file set cannot be materialized, a kind without an adapter is
refused, and consistency levels are reported as immutable or observation.

Failed attempt

verification/G03.1/attempt-001: exit 1, 91 of 92 passed. The gate scenario
compared the entire repository listing after integration capture, and
`git merge-tree --write-tree` had refreshed the timestamp of an existing tree
object. That is expected behaviour of the documented object writes, not a
ref, index or working-tree change. The check now excludes the object store and
the documentation states the timestamp refresh. Report SHA-256:
b60e1b32781ec60daf7ddfc00dd56c260a2de1d9dd9887caa4b7b5374f904439. An earlier
development run also showed that a branch and a fast-forwardable merge share an
inventory; the scenario now asserts distinctness by kind, content and context.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. Exact harness commands are retained beside each attempt.

verification/G03.1/attempt-002: `tools/run_checks.py` over test_candidate_gate,
all candidate modules, test_qualification_cases and the public architecture
command: exit 0; all 92 expected, discovered and executed methods passed, none
missing or unexpected; inputs and tracker files unchanged. Report SHA-256:
ca8b4ae9d95c8458c32b16ae6dca7f9bfa27fd974690d5efa696b26a96e244e5.

`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Non-UTF-8 names and case collisions cannot be created on APFS and remain Linux
rows for 20.01. Integration capture writes tree objects into the repository's
object store by design. Only one Git version, platform and interpreter were
executed; no installed-wheel row was run. No later sequence is completed by
this gate.
<!-- /task-completion: G03.1 cycle=e3c85e77428645db9959f6c242b3d8ec 6354413d116b35617bca5f5bd79f70e63a44d82f3345381788dd5c589645a1bb -->

<a id="todo-05-02"></a>
## 05.02 — Issue run tickets bound to gate epochs and exact inputs

### Completion recorded 2026-10-04T04:50:19+00:00

Canonical task: [05.02](TASKS.md#todo-05-02). Recorded at HEAD `f0f4f249b54783315acd988344507fc9871bc91e`.

<!-- task-completion: 05.02 cycle=83a3c1be3f044172860c05b72482bded 74585d6c2457f2b9a52e64a800c3b898e74ecd0dfe3d7994136c35f360467a89 -->
Implemented 05.02 — Issue run tickets bound to gate epochs and exact inputs.

Implementation

Added `domain/tickets.py`. `Ticket` captures the qualification, candidate, gate
instance, current epoch, gate contract, input projection, the exact selected
results named by consumed edges, environment facts and the request digest.
`issue_ticket` leaves the qualification unchanged, returns the original ticket
for an exact retry, conflicts on a reused ID with a different request, refuses
unbindable consumed prerequisites and closed cases, and records a `started`
attempt event. `record_ticket_result` builds the result from the ticket's own
epoch, inputs, contract and prerequisites and records it through the shared
recorder, which never selects a pre-reset epoch; unknown tickets are refused.
`attempt_event` records interruptions and cancellations separately from
results. Cases now hold tickets and attempt events, persisted by the case store
and the codec. Documented in doc/cases.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/05.02/attempt-001.command.txt.

`tools/run_checks.py` over test_qualification_tickets, test_qualification_cases,
test_candidate_refresh, test_domain_contracts, test_graph_contracts and the
public architecture command: exit 0; all 67 expected, discovered and executed
methods passed (7 new), none missing or unexpected; inputs and tracker files
unchanged. Report SHA-256:
b9874f7d710a0e65401092f2b502bf53eeb19bd379f240426190a1780e3b2b33.

`tools/run_domain_checks.py --output-dir verification/05.02/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
e9a1192c393a2d28488de467abcc2b06085c41e141701b62c572b069111b74c9.

Rows: a ticket matching the gate's epoch, contract and projection while the
gate stays missing and the qualification unchanged; a reset between start and
finish, after which the late pass is retained but not selected and only a new
epoch-1 ticket clears; two concurrent attempts finishing in reverse order with
the later failure on identical inputs blocking clearance; consumed
prerequisites bound at issue and the dependent result staling when the
prerequisite is superseded; exact retries, conflicting reuse, unknown tickets
and gates, and closed cases; interruption recorded without a result; and
tickets and events persisted and reloaded.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Ticket issue and result recording are pure case-book transitions; callers
persist them with save_cases. Evidence attachment to results is 05.03 and the
runner that issues tickets is 10.x. Only this interpreter and platform were
executed. No acceptance criterion was weakened.
<!-- /task-completion: 05.02 cycle=83a3c1be3f044172860c05b72482bded 74585d6c2457f2b9a52e64a800c3b898e74ecd0dfe3d7994136c35f360467a89 -->

<a id="todo-05-03"></a>
## 05.03 — Record immutable results and explicit qualifying selections

### Completion recorded 2026-10-04T04:52:37+00:00

Canonical task: [05.03](TASKS.md#todo-05-03). Recorded at HEAD `1b77d79afc3e20525bfd5a1458f6fb06165e2d33`.

<!-- task-completion: 05.03 cycle=a5321882f86d4a3891bc65dbbcc83ff1 2c115311caf25ef733430a2920a5738cbf2021e5dd576fc054bc8e9181a3c7bb -->
Implemented 05.03 — Record immutable results and explicit qualifying selections.

Implementation

Added `domain/results.py`. `record_result` records a ticket's outcome through
the ticket recorder together with `EvidenceRef` rows (capture, kind,
availability at recording) and an `Origin`. A pass requires some available
evidence admissible under the gate's frozen evidence policy for the ticket's
candidate and epoch; otherwise it is refused with the reasons. Failures,
interruptions and not-run outcomes are recorded with whatever evidence exists.
Identical repeats are no-ops and conflicting reuse of a result ID is refused.
`select_result` explicitly chooses a gate's result within its current epoch and
refuses a pass recorded before a later failure on the same contract and inputs.
Cases persist result evidence; the codec stores origins and re-issues execution
receipts when reading the ledger. `storage.inspection.evidence_ref` describes a
stored capture or reference for recording. Documented in doc/cases.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/05.03/attempt-001.command.txt.

`tools/run_checks.py` over test_qualification_results, test_qualification_tickets,
test_qualification_cases, test_evidence_provenance, test_evidence_inspection,
test_domain_contracts and the public architecture command: exit 0; all 67
expected, discovered and executed methods passed (11 new), none missing or
unexpected; inputs and tracker files unchanged. Report SHA-256:
686c210c0a9895fdfd1e086674338a74f4aaba2534afc9a28e2a8e359f46ecb6.

`tools/run_domain_checks.py --output-dir verification/05.03/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
71496377d2fd63bc91259705f5f23309cfa4e71f24a4319fc91cb3cf6eb251cd.

Rows: an execution-only gate refusing a manual message, a pass with no report
and missing external evidence, then accepting a captured execution; a review
gate accepting a manual statement while a file-only gate refuses it; imports for
another candidate and another epoch refused and a matching import accepted; a
failure with corrupt evidence and an interruption both kept; an identical
repeat as a no-op and a conflicting repeat refused; a retry pass after a failure
selectable; an older pass refused in favour of a later failure on the same
inputs; out-of-order completion resolved only by explicit selection; a result
reused after refreshing to a candidate with matching inputs, keeping its
original candidate ID, and stale when inputs differ; and stored results with
evidence and execution origins reloaded identically.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Evidence availability is recorded as observed at recording time; later changes
are inspected through storage inspection and withdrawal (04.06). Waivers and
not-applicable decisions are 05.04. Only one platform was executed. No
acceptance criterion was weakened.
<!-- /task-completion: 05.03 cycle=a5321882f86d4a3891bc65dbbcc83ff1 2c115311caf25ef733430a2920a5738cbf2021e5dd576fc054bc8e9181a3c7bb -->

<a id="todo-05-04"></a>
## 05.04 — Implement waivers and not-applicable decisions as distinct satisfaction types

### Completion recorded 2026-10-04T04:55:40+00:00

Canonical task: [05.04](TASKS.md#todo-05-04). Recorded at HEAD `32243991902282e970f234381259a7b7526a9ae8`.

<!-- task-completion: 05.04 cycle=8176f4abcc854664a8654f87a5522371 8bc5a771af41d18c969e779e479878189a95404ae878472713f434db8cd61063 -->
Implemented 05.04 — Implement waivers and not-applicable decisions as distinct satisfaction types.

Implementation

Gate metadata accepts an optional `satisfaction` list (`waiver`,
`not_applicable`), parsed strictly and carried into `GateRevision` and the
semantic policy revision; widening it is a new `satisfaction_widened` scope
narrowing. Added `domain/satisfaction.py`: `Decision` (ID, kind, gate, epoch,
policy revision, reason, asserted actor, optional expiry), `decide` (refused
where policy does not permit the kind or the epoch/revision is not current),
`revoke`, `PredicateFact` with `record_predicate` (only for gates permitting
not_applicable), and `satisfaction`/`ready`, which report each gate as passed,
waived, not_applicable or unsatisfied. Decisions stop counting on expiry,
revocation, reset or policy change; predicate evaluations count only at the
current epoch with the gate's exact current complete inputs. Cases store
decisions, revocations and predicate facts. Documented in doc/cases.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/05.04/attempt-001.command.txt.

`tools/run_checks.py` over test_qualification_satisfaction, the other
qualification modules, test_policy_revisions, test_catalogue_parser,
test_catalogue_editing, test_catalogue_authoring, test_profile_resolution and
the public architecture command: exit 0; all 176 expected, discovered and
executed methods passed (8 new), none missing or unexpected; inputs and tracker
files unchanged. Report SHA-256:
6854b802eb08463df6e4ba6a528dd589e717d55265f7388b8e877d802f99cf9e.

`tools/run_domain_checks.py --output-dir verification/05.04/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
29469c118d9ebeb457df72ed8374b84605de14e0683233a1e2acf4372105b8fa.

Rows: passed, waived and not-applicable gates reported as themselves with what
satisfies each; waivers and not-applicable decisions refused for gates whose
policy does not list them, including a profile of all-required gates without
permissions; a waiver counting before its expiry and not at it, and a revoked
decision no longer counting; a reset clearing a waiver, a decision for the old
epoch refused and a fresh one accepted; a predicate evaluation that stops
counting when inputs change or after a reset, a fresh still-false evaluation
restoring not_applicable and a true one leaving the gate unsatisfied; stale
policy revisions and malformed decisions refused; widening permissions reported
as a scope narrowing; and persistence of decisions, revocations and predicates.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

`satisfaction`/`ready` sit beside the shared result evaluator; folding them
into aggregate readiness and dependency propagation is 05.05. Predicates are
evaluated by the caller and recorded as facts. Only one platform was executed.
No acceptance criterion was weakened.
<!-- /task-completion: 05.04 cycle=8176f4abcc854664a8654f87a5522371 8bc5a771af41d18c969e779e479878189a95404ae878472713f434db8cd61063 -->

<a id="todo-05-05"></a>
## 05.05 — Evaluate readiness, result dependencies and aggregate gates

### Completion recorded 2026-10-04T04:57:29+00:00

Canonical task: [05.05](TASKS.md#todo-05-05). Recorded at HEAD `6b4c8a023e3c0134e4a609f45c598060f9bf1460`.

<!-- task-completion: 05.05 cycle=e1d8297fc77943048bc929ea4eea2990 ebc6bce094b6d604a35223963732bf279b22ad6be26e5f1636453a4c547a4bd3 -->
Implemented 05.05 — Evaluate readiness, result dependencies and aggregate gates.

Implementation

Added `domain/readiness.py` with `assess`, the single readiness view of a case.
It re-checks the evidence of selected results against supplied current
availabilities (withdrawn and unusable evidence mark results withdrawn or
unavailable), runs the shared evaluator for applicability and transitive
consumes staleness, combines each gate's own satisfaction (current passing
certified result, or a valid waiver or not-applicable decision), and propagates
readiness in graph order: `requires` accepts any satisfaction, `consumes`
requires an actual current result. Each gate reports outcome, applicability,
what satisfies it, readiness, typed readiness and validity blockers and
reasons; aggregates list every active member instance per definition; missing
runtime rows stay in the output. Documented in doc/cases.md; R15 crosswalk
updated.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/05.05/attempt-001.command.txt.

`tools/run_checks.py` over test_qualification_readiness, the other
qualification modules, test_graph_contracts, test_graph_analysis,
test_domain_contracts and the public architecture command: exit 0; all 106
expected, discovered and executed methods passed (7 new), none missing or
unexpected; inputs and tracker files unchanged. Report SHA-256:
87e36d71031f4f4377f621ad2f9f656e55e8ffb19a41ea557bb8033fecdc5de3.

`tools/run_domain_checks.py --output-dir verification/05.05/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
eefec9aba12b78598f042fbe1923de636b3dd6445cfa52c5767e71ad21532c93.

Rows: a 30-gate consumes chain where replacing the 11th result leaves earlier
gates ready and stales every later gate; a diamond with consumes and requires
edges after resetting its base, where the consumes branch and its dependent go
stale, the requires branch keeps a current result but is blocked with the typed
edge and reason, and an unrelated gate stays ready; a new prerequisite result
on unchanged inputs leaving a requires dependent current; a waived prerequisite
satisfying requires but blocking consumes with a typed reason; withdrawn and
corrupt evidence removing satisfaction and staling a consumer, restored when
evidence is available; a matrix aggregate unsatisfied until both instances pass
and again after one is reset; and a profile member with no runtime row reported
missing so the case is not ready.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Current evidence availability is supplied by the caller (from storage
inspection); history queries are 05.06. Only one platform was executed. No
acceptance criterion was weakened.
<!-- /task-completion: 05.05 cycle=e1d8297fc77943048bc929ea4eea2990 ebc6bce094b6d604a35223963732bf279b22ad6be26e5f1636453a4c547a4bd3 -->

<a id="todo-05-06"></a>
## 05.06 — Expose case and result history with immutable action-use links

### Completion recorded 2026-10-04T04:59:13+00:00

Canonical task: [05.06](TASKS.md#todo-05-06). Recorded at HEAD `cc10da985127ce510955961c360f83c25a2f8ced`.

<!-- task-completion: 05.06 cycle=752ae2c09ffd44c987e155257acab74f af8fe29a52fd16789ad892cdc9a70da178ac0967d39a7ac8214d243dd8521039 -->
Implemented 05.06 — Expose case and result history with immutable action-use links.

Implementation

Closing a case for a finalized action now records a permanent action-use link
to the exact selected result IDs, persisted with the case. Added
`domain/history.py`: `history` lists every recorded event of a case (case,
candidates, tickets, attempt events, results with provenance and evidence,
resets, policy refreshes, decisions, revocations, withdrawals, action uses,
closure) in recorded order per kind with recorded revisions, and current
selections labelled `derived`; it invents no timestamps, labels missing
provenance `unknown` and never upgrades a message to an observed run.
`results_of` lists a gate's results across resets; `page` slices for display
only; `audit` reports disagreements between current state and history.
Documented in doc/cases.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/05.06/attempt-001.command.txt.

`tools/run_checks.py` over test_qualification_history and the other
qualification modules with the public architecture command: exit 0; all 49
expected, discovered and executed methods passed (6 new), none missing or
unexpected; inputs and tracker files unchanged. Report SHA-256:
3cf48c837c99a74782842f29695e99d8dd6c441d54cf9edc0f0441b0702404e8.

Rows: two passing unit results with identical evidence across a reset both
listed with their epochs; a reset, two waivers, a revocation and an
interruption with its detail in history, with only selections labelled
derived; a result recorded without provenance labelled unknown while a manual
assertion stays manual and no result gains a revision or timestamp; an action
use linking the exact selected results, closure listed and events frozen;
pages reassembling the full history and invalid paging refused; audits finding
an attempt for an unknown ticket and an action using an unrecorded result; and
history read from storage equal to the in-memory history and unchanged by later
in-memory work.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Kinds are not interleaved into one global order because transitions do not yet
record a shared sequence; each kind is ordered and revisions are shown where
recorded. Compaction (sequence 16) has not been run against history yet; only
resets were exercised. Withdrawal reasons live in storage inspection records
and are not repeated in case history. Only one platform was executed.
No acceptance criterion was weakened.
<!-- /task-completion: 05.06 cycle=752ae2c09ffd44c987e155257acab74f af8fe29a52fd16789ad892cdc9a70da178ac0967d39a7ac8214d243dd8521039 -->

<a id="todo-g05-1"></a>
## G05.1 — Accept qualification lifecycle and honest gate readiness

### Completion recorded 2026-10-04T05:00:29+00:00

Canonical task: [G05.1](TASKS.md#todo-g05-1). Recorded at HEAD `07d76cb1295a23d92cb63a7b18859e02668ec151`.

<!-- task-completion: G05.1 cycle=7e02a5c3a9f7468e8f2f02bb8e1c3ea9 0108c78b3800ceaab7e44bf0912fc324f0e008f7cf959cbc5749b15c25d91458 -->
Complete only G05.1: Accept qualification lifecycle and honest gate readiness.

Members 05.01 through 05.06 are complete in Queuetie with their own retained
evidence. This gate adds tests/test_qualification_gate.py and
doc/qualification-gate.md; it changes no runtime code.

Integrated scenario

One qualification in a real state root with build and unit (execution-only,
unit consuming build), a waivable docs gate and review requiring unit: an
interrupted build attempt, a build failure that blocks readiness, a later pass
selected explicitly after a stale-revision selection is refused; a manual
message refused for unit and a captured execution accepted; a replacement
build result staling unit and blocking review with a typed reason while action
preparation is refused; unit re-run and docs waived explicitly, making the case
ready with gates reported as passed or waived, and not ready again when the
build evidence is reported withdrawn; closure for an action; storage across two
generations with identical reload, no audit disagreements, history listing all
three build results, the interruption and the action's exact results; and a
closed case refusing a new ticket.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/G05.1/attempt-001.command.txt.

`tools/run_checks.py` over test_qualification_gate, all qualification modules,
test_evidence_inspection, test_policy_revisions, test_domain_contracts,
test_domain_actions and the public architecture command: exit 0; all 125
expected, discovered and executed methods passed, none missing or unexpected;
inputs and tracker files unchanged. Report SHA-256:
05eb891abd607829a5476e793696aab8e1ec5d8f11f19f1a4ac87ce9b3b49f86.

`tools/run_domain_checks.py --output-dir verification/G05.1/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
bee1a6ab2bdab3beb7ff8da60bebf7be680f52ac0bf92b01ef047dc13585a1a8.

`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

The qualification services are internal Python boundaries; no CLI or public API
exposes them yet (08.x, 09.x), and input projections are supplied rather than
computed from declared inputs (06.x). Only one platform and interpreter were
executed; no installed-wheel row was run. No later sequence is completed by
this gate.
<!-- /task-completion: G05.1 cycle=7e02a5c3a9f7468e8f2f02bb8e1c3ea9 0108c78b3800ceaab7e44bf0912fc324f0e008f7cf959cbc5749b15c25d91458 -->

<a id="todo-06-01"></a>
## 06.01 — Implement a deterministic path-selector grammar

### Completion recorded 2026-10-04T05:02:48+00:00

Canonical task: [06.01](TASKS.md#todo-06-01). Recorded at HEAD `06698bd7ef1ef4e528f0a0669f71e3a269558624`.

<!-- task-completion: 06.01 cycle=e234d5d562b042d29f9cc679a6892854 f3ae56cb97344da1efde9c21ccc3207cc975c7b5068f00ea9ff4fc13563ab7b6 -->
Implemented 06.01 — Implement a deterministic path-selector grammar.

Implementation

Added `domain/selectors.py`: `Selector` (literal, prefix ending in `/`, or
glob) matched on exact path bytes with an iterative segment matcher where `*`
and `?` stay within a segment and a whole `**` segment matches zero or more
segments (a trailing `**` after a directory matches descendants only).
Dotfiles are ordinary, backslash is a literal byte, and `[ ] { } !` are
rejected in globs; nothing is case-folded, normalized or passed to a shell or
host glob. `parse_selector` admits a glob string or one of `literal`, `prefix`,
`glob`, `literal_base64`; invalid paths and syntax fail validation. `InputSet`
and `select` compute a gate's selection as the union of its sets minus their
exclusions plus global sets, which exclusions cannot remove; `changed_paths`
treats a rename as affecting both paths. Approved the pure `base64` module in
the architecture policy for byte-path selectors. Documented in
doc/rule-language.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/06.01/attempt-001.command.txt.

`tools/run_checks.py` over test_invalidation_selectors, test_architecture_imports
and the public architecture command: exit 0; all 41 expected, discovered and
executed methods passed (9 new), none missing or unexpected; inputs and tracker
files unchanged. Report SHA-256:
7fe1c66cdfc196e32b7d3e291cc52eb411bdea24c3b3196a5fc31eb1c9b6c32e.

Rows: literals with metacharacters and backslashes; prefixes excluding a
similarly named sibling and the directory name; `*` and `?` within segments;
`**/a.py` matching root and nested files, `src/**` descendants including
dotfiles, middle and repeated `**`; Unicode matched by bytes without
normalization or case folding; a non-UTF-8 name by base64 literal and by `?`;
nineteen rejected selectors; shell-like text matching only itself; a
pathological pattern finishing quickly; set unions, exclusions, order
independence and globals surviving exclusion; and renames.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

A development run showed `src/**` matching a file named `src`; the trailing
`**` rule was defined as descendants only and documented. Parsing selectors
from `ledgislate.toml` and computing changes from inventories are 06.02-06.04.
No acceptance criterion was weakened.
<!-- /task-completion: 06.01 cycle=e234d5d562b042d29f9cc679a6892854 f3ae56cb97344da1efde9c21ccc3207cc975c7b5068f00ea9ff4fc13563ab7b6 -->

<a id="todo-06-02"></a>
## 06.02 — Compute complete typed changes from captured inventories

### Completion recorded 2026-10-04T05:04:01+00:00

Canonical task: [06.02](TASKS.md#todo-06-02). Recorded at HEAD `14ff83184d2cb509bf7d2f8d5e91b279d2a11a92`.

<!-- task-completion: 06.02 cycle=b35758b08a024921875f9b7136f233c9 1427570a2ea447de080b9de3d18c789ba2116e3d697fa5fa1b1d0aa977a8cebc -->
Implemented 06.02 — Compute complete typed changes from captured inventories.

Implementation

Added `domain/changes.py`: `diff(before, after)` compares every path in either
inventory by presence, type, mode and identity (content or symlink target) and
reports added, deleted, modified, type_changed and mode_changed changes. Renames
are deletion plus addition so both paths invalidate; a byte-equal rename is only
annotated with `rename_of` for explanations, and copies are additions. An
incomplete inventory on either side yields an incomplete diff carrying the
reasons rather than an empty one. Documented in doc/invalidation.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. The exact harness command is retained in
verification/06.02/attempt-001.command.txt.

`tools/run_checks.py` over test_invalidation_changes, test_invalidation_selectors,
test_candidate_staged and the public architecture command: exit 0; all 28
expected, discovered and executed methods passed (6 new), none missing or
unexpected; inputs and tracker files unchanged. Report SHA-256:
fbba13ff4db2300141dc1ae972a7a2317a185f352412a9b417d172a17cee6683.

Rows: modified, deleted, added (including a formerly absent optional literal),
mode-only and file-to-symlink changes; a byte-equal rename from test/unit to
test/integration reported as deletion plus annotated addition and selected by
both the unit and integration sets; a copy and a new file under a formerly
empty glob as additions; incomplete inventories on either side producing an
incomplete diff with reasons and no changes; a binary file change between two
real staged captures; a deleted Git object making the diff incomplete with the
object named; and a depth-1 clone's branch inventory equal to the full
repository's by tree identity.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Diffs operate on captured inventories; fingerprinting gate projections and
coverage classification are 06.03-06.04. Only one Git version on one platform
was executed. No acceptance criterion was weakened.
<!-- /task-completion: 06.02 cycle=b35758b08a024921875f9b7136f233c9 1427570a2ea447de080b9de3d18c789ba2116e3d697fa5fa1b1d0aa977a8cebc -->

<a id="todo-06-03"></a>
## 06.03 — Fingerprint complete gate input projections

### Completion recorded 2026-10-04T05:05:28+00:00

Canonical task: [06.03](TASKS.md#todo-06-03). Recorded at HEAD `c6950de600d883431257735552c6c898da1ecd61`.

<!-- task-completion: 06.03 cycle=6f1b7cb16ca94336b58df6fd5c48611b d8f7b09b18cc8855e373bc2fa7c6c46e22d0123f88a4ba6e0ece9571309caccf -->
Implemented 06.03 — Fingerprint complete gate input projections.

Implementation

Added `domain/fingerprints.py`. `project` builds a gate's projection from an
inventory and its input contract: the contract revision; for declared mode,
each selected path (gate sets plus global sets) with type, mode and identity,
each set's member population and an absence entry for each missing declared
literal; for whole-candidate mode, the candidate content identity; named
context and artifact values; and consumed results with epochs. Unselected paths
and modification times are not inputs. Missing context values and incomplete
inventories make the projection incomplete. `ProjectionCache` keys projections
by the exact identity of all inputs. Documented in doc/invalidation.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/06.03/attempt-001.command.txt.

`tools/run_checks.py` over test_invalidation_projections, test_invalidation_changes,
test_invalidation_selectors, test_domain_contracts and the public architecture
command: exit 0; all 44 expected, discovered and executed methods passed (7
new), none missing or unexpected; inputs and tracker files unchanged. Report
SHA-256: 84b7ccb3ff54c3b1bd55451a82d36fabb956685ecc8fb33e1d054d7727215d2e.

Rows: 200 seeded random add/edit/delete mutations where the selected paths of a
unit and an integration gate equal an independent regular-expression oracle at
every step; edits to integration tests, docs and excluded Markdown leaving the
unit projection identical while the candidate identity changes, and edits to
source, unit tests, the shared literal and the global `.gitattributes` changing
it; a first file under an empty unit glob and a missing declared literal
changing the projection with an explicit absence entry; a mode-only change;
context values, a missing context value, consumed results, contract revision
and inventory completeness; the whole-candidate and artifact modes; and cache
reuse only for identical inputs.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Input sets are supplied as values; parsing them from `ledgislate.toml` and
classifying unknown changes are 06.04. Only this interpreter and platform were
executed. No acceptance criterion was weakened.
<!-- /task-completion: 06.03 cycle=6f1b7cb16ca94336b58df6fd5c48611b d8f7b09b18cc8855e373bc2fa7c6c46e22d0123f88a4ba6e0ece9571309caccf -->

<a id="todo-06-04"></a>
## 06.04 — Enforce global inputs, explicit coverage and unknown-change fallback

### Completion recorded 2026-10-04T05:07:10+00:00

Canonical task: [06.04](TASKS.md#todo-06-04). Recorded at HEAD `bb7a06baed5fa083810d268c2f8c9e6767323197`.

<!-- task-completion: 06.04 cycle=1fe1eadae55842ae880aa97d4bc5e5be 7a1313e36ef4132efed803917850e349569f0af32d6ba2a71435ebc0ee027dd5 -->
Implemented 06.04 — Enforce global inputs, explicit coverage and unknown-change fallback.

Implementation

Added `domain/coverage.py`. `parse_input_policy` strictly admits the input
sections of a parsed `ledgislate.toml` (schema, `[inputs]` fallback and global
sets, `[input_sets.*]` include/exclude, `[[coverage.irrelevant]]` with a
written reason), refusing unknown tables and keys, undefined globals, invalid
selectors and reasonless irrelevance. `classify` labels each changed path as
known (with its declaring sets), irrelevant (with its reason) or unknown and
reports every gate as affected, unaffected or unknown: global sets affect all
declared-input gates regardless of exclusions; unknown paths or an incomplete
diff make required gates (or all gates under `invalidate-all`) unknown; a path
both declared and irrelevant is a contradiction. `rule_identities` covers each
set plus globals, fallback and irrelevance so they enter policy revisions.
Documented in doc/invalidation.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/06.04/attempt-001.command.txt.

`tools/run_checks.py` over test_invalidation_coverage and the other invalidation
modules with the public architecture command: exit 0; all 31 expected,
discovered and executed methods passed (8 new), none missing or unexpected;
inputs and tracker files unchanged. Report SHA-256:
b067ae1eba8da69f6eb58a44d2595e6e12d107a2ba212d80e46489a54001173e.

Rows, using the delivered `examples/ledgislate.toml`: a test/integration change
affecting only integration (and the whole-candidate review) without hitting the
unknown fallback for unit; shared source, test support, a runner script, the
lockfile and pyproject affecting both tests; `.gitattributes` affecting every
declared gate; a new root `new-test-config.ini` making required gates unknown,
leaving the optional gate unaffected under invalidate-required and unknown under
invalidate-all; a docs change classified irrelevant with its reason; an
incomplete inventory making required gates unknown; contradictory coverage;
eight invalid policies; undefined gate sets; and widening irrelevance changing
every set's rule identity.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Classification is pure; wiring it into candidate refresh so unknown paths mark
the candidate's unknown inputs is part of 06.05-06.06. Only one platform was
executed. No acceptance criterion was weakened.
<!-- /task-completion: 06.04 cycle=1fe1eadae55842ae880aa97d4bc5e5be 7a1313e36ef4132efed803917850e349569f0af32d6ba2a71435ebc0ee027dd5 -->

<a id="todo-06-05"></a>
## 06.05 — Carry applicable selections across candidate refresh without relabeling evidence

### Completion recorded 2026-10-04T05:09:27+00:00

Canonical task: [06.05](TASKS.md#todo-06-05). Recorded at HEAD `48077ef6f571b59c3d9c07b8b236e41c6b5801ca`.

<!-- task-completion: 06.05 cycle=59bdcda863d84ea0a6e5fe49a772f9dc 8eb25d4f9362f9d71166e13afcc08570a30ad7a3b963d95bb39058f06d7b6bc4 -->
Implemented 06.05 — Carry applicable selections across candidate refresh without relabeling evidence.

Implementation

Added `services/invalidation.py`: `gate_projections` computes each runtime
gate's projection of a candidate from its frozen input contract, the input
policy's sets and globals, context values and currently selected consumed
results; `refresh_with_policy` classifies the changes since the case's previous
candidate, records unknown paths as the new candidate's unknown inputs and
advances the case through `refresh_candidate`, which now accepts those extra
unknown inputs (the case invariant allows coverage-derived unknowns beyond the
capture's own). Selected results and their candidate IDs are unchanged; the
shared evaluator compares each with its own captured projection. Documented in
doc/invalidation.md; R12 and R14 crosswalk entries updated.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. The exact harness command is retained in
verification/06.05/attempt-001.command.txt.

`tools/run_checks.py` over test_invalidation_refresh, test_invalidation_coverage,
test_invalidation_projections, test_candidate_refresh, test_qualification_cases,
test_qualification_results, test_domain_contracts and the public architecture
command: exit 0; all 67 expected, discovered and executed methods passed (4
new), none missing or unexpected; inputs and tracker files unchanged. Report
SHA-256: 48d2fa564f83bc194e1afa8310ac5619f81b6e1e4614d797ea544faac889c3e3.

`tools/run_domain_checks.py --output-dir verification/06.05/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
e71ea2b524c977f0106a9f74d29ddab0ed105c70b951d375538a15106379ee4a.

The new rows use real staged captures, `examples/ledgislate.toml` and three
gates (declared unit and integration, whole-candidate review): an edit to
test/integration/test_sync.py stales integration and review while unit stays
current and all results keep candidate 1's ID; edits to src/app.py and to
test/support/fixtures.py each stale both test gates; a new root
`new-test-config.ini` makes all three required gates unknown with the path
recorded as an unknown input; a docs edit leaves both test gates current; and a
unit test edit followed by an exact revert restores unit to current.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Context values are supplied by the caller. Explanations and rule tests are
06.06; performance is 06.07. Only one Git version on one platform was executed.
No acceptance criterion was weakened.
<!-- /task-completion: 06.05 cycle=59bdcda863d84ea0a6e5fe49a772f9dc 8eb25d4f9362f9d71166e13afcc08570a30ad7a3b963d95bb39058f06d7b6bc4 -->

<a id="todo-06-06"></a>
## 06.06 — Explain, preview and test impact rules through public services

### Completion recorded 2026-10-04T05:11:44+00:00

Canonical task: [06.06](TASKS.md#todo-06-06). Recorded at HEAD `e571f344abb7b7c73a6f4752fb8a3ac1e6bf08f2`.

<!-- task-completion: 06.06 cycle=e0a90dc7e285467b986f43bd82d19bdd 7f742aa64b05d944269299dafde6d07f0ae241a6ce5accb316e9e20a827ca539 -->
Implemented 06.06 — Explain, preview and test impact rules through public services.

Implementation

Added `services/impact.py`. `explain` compares each selected result's own
captured inputs with the gate's inputs for an observed candidate and reports
the decision (retained, stale, unknown, missing), changed input keys with paths
decoded, changed paths matched by the gate's sets, unclassified paths and
changed consumed prerequisites, with a human `text()`; `preview` returns the
decisions only. Neither records a refresh or reset, so any command can evaluate
the current disk state without a watcher or hook; `refresh_with_policy` remains
the explicit durable transition. `rule_test` runs before/after inventory
fixtures against independently written per-gate expectations and reports each
mismatch. The selective-invalidation witness fixture was separated from its
tests so other modules can reuse it without re-running them. Documented in
doc/invalidation.md, doc/rule-language.md and doc/testing.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. Exact harness commands are retained beside each attempt.

verification/06.06/attempt-001 passed (40 of 40) but ran before a final
testing-document note was added; attempt-002 reran over the final inputs.
Report SHA-256 of attempt-001:
9c9cf2f1d33592f184001a1c6d1faf82810f29b155a0141f149d76196e25eda8.

verification/06.06/attempt-002: `tools/run_checks.py` over
test_invalidation_impact and the other invalidation modules with the public
architecture command: exit 0; all 40 expected, discovered and executed methods
passed (5 new), none missing or unexpected; inputs and tracker files unchanged.
Report SHA-256: 282d9cd34d6564c2c3f4b6d06db5777ed76a062e60fe6141a9ea944e1b7c9ca4.

Rows on real staged captures: an integration-only edit explained as unit
retained ("none of its declared inputs changed") and integration stale with the
changed path and matching `integration` set, review stale on the candidate
input; an unclassified root file explained as unknown with the path; a preview
after a source edit reporting all three gates stale while the case book object,
its candidate history, the repository listing, index bytes and index timestamp
are unchanged, followed by an explicit refresh that does record a candidate;
successive disk observations (edit, then revert) previewed without refreshing;
and rule-test fixtures for an integration edit and a cross-directory rename
passing and a deliberately wrong expectation reporting both mismatches.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

These are internal services; CLI `impact`/`rule-test` commands are 08.03.
Only one Git version on one platform was executed. No acceptance criterion
was weakened.
<!-- /task-completion: 06.06 cycle=e0a90dc7e285467b986f43bd82d19bdd 7f742aa64b05d944269299dafde6d07f0ae241a6ce5accb316e9e20a827ca539 -->

<a id="todo-06-07"></a>
## 06.07 — Optimize impact computation without pruning valid work

### Completion recorded 2026-10-04T05:13:46+00:00

Canonical task: [06.07](TASKS.md#todo-06-07). Recorded at HEAD `b79405cf655c410d26f05395856aab3f5771f95e`.

<!-- task-completion: 06.07 cycle=e1cd8097b6424e1bb5c2519980e28cba 5a74335f4b72c7e5917b86a626493f837ab01d9f54613cd34cd3ba3dd76417cc -->
Implemented 06.07 — Optimize impact computation without pruning valid work.

Implementation

Added `domain/impact_index.py`. `SetIndex.build` matches every inventory path
against every input set once (keeping include-only and include-minus-exclude
memberships); `project_indexed` assembles a declared gate's projection from the
index, shares identical projections through a cache keyed by every input, and
delegates other modes to the reference `fingerprints.project`. `affected`
walks only consumes edges downstream of changed gates. `Budget` counts work;
exhausting it makes the index and its projections incomplete and makes a
traversal report `exhausted` with every gate affected. No count limit is used
as a correctness shortcut. Documented in doc/invalidation.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/06.07/attempt-001.command.txt.

`tools/run_checks.py` over test_invalidation_performance,
test_invalidation_projections, test_invalidation_impact and the public
architecture command: exit 0; all 19 expected, discovered and executed methods
passed (6 new), none missing or unexpected; inputs and tracker files unchanged.
Report SHA-256: c2ac603528ba871243fdcd470a390f8e66ca0e76bff890011fdc93a9c037bdca.

Rows: 30 seeded random inventories (0-400 paths) where indexed projections
equal the reference for six contracts with and without a global set,
including a set whose members another set excludes; non-declared modes
delegated; index work exactly paths × selectors and unchanged after projecting
500 gates through a six-entry cache; a 10,000-node graph where a change visits
only its nine downstream consumes edges, an unrelated change visits none, and
a root change reaches all 5,000 consumers; exhausted index and traversal
budgets reported incomplete and fully affected; and a timed 20,001-path,
six-contract comparison equal to the reference.

The retained measurement in the attempt's worker stderr reads
`measurement paths=20001 contracts=6 indexed=1.000s reference=1.815s`;
verification/06.07/measurements.json records the workload, seed and platform.
A pre-harness developer run on the same workload printed 1.454s and 2.240s.
Timings are observations on this machine, not thresholds asserted by tests.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

The index rebuilds per inventory; incremental indexes across candidates and
memory policies are sequence 18 work. Only one platform was executed. No
acceptance criterion was weakened.
<!-- /task-completion: 06.07 cycle=e1cd8097b6424e1bb5c2519980e28cba 5a74335f4b72c7e5917b86a626493f837ab01d9f54613cd34cd3ba3dd76417cc -->

<a id="todo-g06-1"></a>
## G06.1 — Accept selective invalidation and conservative unknown handling

### Completion recorded 2026-10-04T05:19:25+00:00

Canonical task: [G06.1](TASKS.md#todo-g06-1). Recorded at HEAD `e650b8c1b387f0de1118e7fb5c0ad69de011da3d`.

<!-- task-completion: G06.1 cycle=17e1dea4315a42ba889fe3077676d583 3225ae99c03645bba23c9ddbb73ebb4706cc7279c010c84fea0c4401f295de96 -->
Complete only G06.1: Accept selective invalidation and conservative unknown handling.

Members 06.01 through 06.07 are complete in Queuetie with their own retained
evidence. This gate adds tests/test_invalidation_gate.py and
doc/invalidation-gate.md and fixes one defect the integration found.

Defect found and fixed

`domain.coverage.classify` refused a path that is both declared in an input set
and classified irrelevant as "contradictory coverage". Specification case I39
states that an irrelevant classification must not suppress a relevant match.
The declared match now governs and the overlap is reported in
`Classification.overlapping`; the 06.04 regression was corrected and a Queuetie
note on 06.04 records it. The pre-harness run that exposed it showed only I39
failing, in both capture variants.

Integrated scenario

All 40 cases of spec/invalidation-cases.json are materialized as real files in
real Git repositories (contents, executable modes, symbolic links), captured
from the index and from the working tree, and evaluated by production code:
inventory diff, coverage classification under each case's policy, before and
after projections with context, consumed selections and contracts, and the
shared evaluator. All 80 runs equal the independently authored expected
states, including the integration-only witness (I02), shared and lockfile
inputs (I04-I06), irrelevant docs (I07, I40), unknown root configuration (I08,
I29, I33), population changes, renames, modes and links (I09-I15, I28, I30),
globals (I16, I32, I37), a genuinely incomplete after-capture (I17: a removed
blob and an unreadable file), context (I18, I19), contracts (I20), epochs and
selections (I21-I24, I27), unavailable evidence (I25), exact reverts (I26),
consumed and readiness edges (I34-I36), interruption (I38) and overlapping
classification (I39). On every captured inventory the indexed projection
equals the reference projection. No watcher or hook is used.

Attempts

verification/G06.1/attempt-001: exit 1. The module list included
test_domain_fixtures, whose 40 methods are generated at load time, so the
source-enumerated expected-ID list reported them as unexpected; all executed
methods passed. Report SHA-256:
18acb95e08d71d261cb5a1d70a2bbfaf0bdeb4218e7c43292df266cef9581173.

verification/G06.1/attempt-002: `tools/run_checks.py` over test_invalidation_gate,
all invalidation modules, test_candidate_refresh, test_domain_contracts and the
public architecture command: exit 0; all 74 expected, discovered and executed
methods passed, none missing or unexpected; inputs and tracker files unchanged.
Report SHA-256: 53eca156c275091de4ac5106c778aadf111ca3fc2b618cd142853029fc1f1f80.

`tools/run_domain_checks.py --output-dir verification/G06.1/domain-regression-001`
(which runs test_domain_fixtures and the 40 reference-model fixtures): exit 0
with all 12 invariant mutations detected. Report SHA-256:
c1709a230b788b720a8598c28d131d520e4104b59745176c7c646f4c43fff14d.

`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

The driver builds qualifications directly from fixture facts for transition
cases (epochs, outcomes, evidence availability) rather than through tickets;
those transitions have their own sequence evidence (G05.1). Non-UTF-8 names
cannot be created on APFS. Only one Git version, platform and interpreter were
executed; no installed-wheel row was run. No later sequence is completed by
this gate.
<!-- /task-completion: G06.1 cycle=17e1dea4315a42ba889fe3077676d583 3225ae99c03645bba23c9ddbb73ebb4706cc7279c010c84fea0c4401f295de96 -->

<a id="todo-07-01"></a>
## 07.01 — Implement exact targeted and all-gate reset proposals

### Completion recorded 2026-10-04T05:21:36+00:00

Canonical task: [07.01](TASKS.md#todo-07-01). Recorded at HEAD `4bf44fb7c03cd7ec60269fa596a50eeaf70a0984`.

<!-- task-completion: 07.01 cycle=9b6c838e9c25498ebd980599fdff90d1 585f5d18fbdf4699b62db2e413640e6f08086e9d2eee4142965ce1d67444cadc -->
Implemented 07.01 — Implement exact targeted and all-gate reset proposals.

Implementation

Added `domain/resets.py`. `preview_reset` resolves targets for an open case (a
definition name to all its current instances, an instance ID to itself, `all`
to every current instance including optional, pending and waived ones), refuses
unknown, duplicate and overlapping names as a whole and requires a nonblank
reason; it reports each target's old and new epoch, cleared selections and
decisions, and each consuming dependent made stale with its consumes path, and
captures the case and policy revisions and a request body digest.
`apply_reset` applies only if those revisions are unchanged, records the
request ID with its body digest so an exact retry is a no-op and a different
body conflicts, records an explicit empty receipt for an empty scope, and
advances epochs through the shared `reset` (which also clears selections).
Cases persist their reset requests. Documented in doc/reset.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/07.01/attempt-001.command.txt.

`tools/run_checks.py` over test_reset_proposals, test_qualification_satisfaction,
test_qualification_readiness, test_qualification_cases, test_domain_contracts
and the public architecture command: exit 0; all 56 expected, discovered and
executed methods passed (10 new), none missing or unexpected; inputs and tracker
files unchanged. Report SHA-256:
7026f460e82d313d4a94edb316efdd8e9762985df13548e470b6e863bb979397.

`tools/run_domain_checks.py --output-dir verification/07.01/domain-regression-001`:
exit 0 with all 12 invariant mutations detected. Report SHA-256:
323a9663ecb38f82f6e754955eae0cbed65d48266a9fc63429790e83ebde881c.

Rows: `unit` resolving to both matrix instances with their selections; a
subset (integration, waived docs) previewing the waiver and the
integration→package→release consumes path while nothing changes; `all`
covering optional and pending gates; refused unknown, duplicate, overlapping
and non-tuple targets and a blank reason, with an empty tuple previewing empty;
application advancing only targeted epochs, keeping results, candidate and
candidate history, leaving integration missing, package and release stale with
unchanged epochs, an untouched unit instance current and the docs waiver no
longer counting; an exact retry returning the same book, a reused ID conflicting
and a changed reason refused; an already pending gate advancing again for a new
request; a preview made stale by a later result refused; an empty scope
recorded as an empty receipt; and persistence.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Prepared actions are not yet stored, so their invalidation is not listed in the
preview; that comes with actions (07.05, 11.x). Publication with barriers and
late results are 07.02. Only one platform was executed. No acceptance
criterion was weakened.
<!-- /task-completion: 07.01 cycle=9b6c838e9c25498ebd980599fdff90d1 585f5d18fbdf4699b62db2e413640e6f08086e9d2eee4142965ce1d67444cadc -->

<a id="todo-07-02"></a>
## 07.02 — Advance gate epochs and reject pre-reset completions

### Completion recorded 2026-10-04T05:23:20+00:00

Canonical task: [07.02](TASKS.md#todo-07-02). Recorded at HEAD `8f8eef2a25c2950cb241e00ea2df65d506af5aac`.

<!-- task-completion: 07.02 cycle=dd22f076ce3046fbbb1792e0c3b4f92c fcb6bf0a6bdd3eb70711f94aa45abfbc316a96395fc34447b61abe9adb3afc39 -->
Implemented 07.02 — Advance gate epochs and reject pre-reset completions.

Implementation

Added `storage.cases.transact`, which applies a case-book change under the
writer lock against the current generation as one idempotent operation
(generation derived from the operation ID), so concurrent processes serialize
and a retried operation returns its original receipt without re-running the
change. Resets (07.01), tickets (05.02) and results (05.03) publish through it.
Epoch advance, cleared selections and decisions, late-result handling and
history come from the existing shared transitions; this item adds the
concurrent publication path and the race worker `tests/case_worker.py`.
Documented in doc/reset.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5. The exact harness command is retained in
verification/07.02/attempt-001.command.txt.

`tools/run_checks.py` over test_reset_epochs, test_reset_proposals,
test_qualification_tickets, test_qualification_results, test_qualification_cases,
test_storage_recovery and the public architecture command: exit 0; all 63
expected, discovered and executed methods passed (5 new), none missing or
unexpected; inputs and tracker files unchanged. Report SHA-256:
7bd9765ef663097df2bed337f91d4dd37ffa2a7d5bf673b2ac98e212a12e4dfb.

Rows: a real child process issues a unit ticket in its own transaction and is
held at a process barrier while the parent publishes a reset, then records a
pass that the child itself reports as `missing`; history keeps it at epoch 0,
and a second child's fresh ticket clears the gate; a run finished before the
reset is cleared by it; reattaching the old report as an epoch-0 import is
refused, while a new manual assertion at epoch 1 with the same evidence bytes
is recorded as a distinct result; a duplicate reset operation replays its
receipt and the epoch advances once, a new request advances it again; and an
independent integration gate stays current.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Imports and queued bulk operations use the same recorder and are covered by
the reattachment row; the bulk request interface is 09.x. Only one platform
was executed. No acceptance criterion was weakened.
<!-- /task-completion: 07.02 cycle=dd22f076ce3046fbbb1792e0c3b4f92c fcb6bf0a6bdd3eb70711f94aa45abfbc316a96395fc34447b61abe9adb3afc39 -->

<a id="todo-07-03"></a>
## 07.03 — Derive downstream staleness without inventing unrelated resets

### Completion recorded 2026-10-04T05:24:14+00:00

Canonical task: [07.03](TASKS.md#todo-07-03). Recorded at HEAD `8a9c6e2d110f232a0f3c364f07915104eb46cc51`.

<!-- task-completion: 07.03 cycle=9d6e35c7480f43f087d26ac0c9192a34 f2fd085113e0700e73212336f7373e765246568aee3d34575ce6946d08c0c475 -->
Implemented 07.03 — Derive downstream staleness without inventing unrelated resets.

Implementation

No runtime change was needed: the shared evaluator (01.03, 05.05) already
propagates validity only through consumes edges and aggregates, and the reset
preview (07.01) lists each stale dependent with its consumes path while
advancing only targeted epochs. This item adds tests/test_reset_propagation.py
and documents the behaviour in doc/reset.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a, CPython 3.14.5.
The exact harness command is retained in verification/07.03/attempt-001.command.txt.

`tools/run_checks.py` over test_reset_propagation, test_reset_proposals,
test_qualification_readiness, test_graph_contracts, test_domain_contracts and
the public architecture command: exit 0; all 67 expected, discovered and
executed methods passed (5 new), none missing or unexpected; inputs and tracker
files unchanged. Report SHA-256:
5fece04d1592bc4cdb63fefe9a2e1d140946a00ebbd0391d2cc98b3dbc13292b.

Rows over a graph with unit, integration, package (consumes integration), sign
(consumes package), smoke (requires package), publish (consumes package and
unit, after smoke) and a two-instance e2e matrix consuming package: resetting
integration advances only its epoch, leaves unit current, stales package, sign,
publish and both e2e instances with no file change, leaves smoke's own pass
current but blocked by `requires:package`, makes the e2e aggregate unsatisfied
and previews the integration→package→sign and integration→package→publish
paths; resetting unit stales only publish; an explicit integration+sign reset
advances exactly those epochs; requalifying integration leaves package stale
until package is re-run, then sign, publish and e2e until each is re-run, after
which the case is ready; and resetting smoke leaves publish ready because
`after` carries no validity.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

Only one platform was executed. No acceptance criterion was weakened.
<!-- /task-completion: 07.03 cycle=9d6e35c7480f43f087d26ac0c9192a34 f2fd085113e0700e73212336f7373e765246568aee3d34575ce6946d08c0c475 -->

<a id="todo-08-01"></a>
## 08.01 — Implement explicit initialization and scoped context discovery

### Completion recorded 2026-10-04T08:58:17+00:00

Canonical task: [08.01](TASKS.md#todo-08-01). Recorded at HEAD `deff1d686dfebed75f9b89d090acad77a31cca24`.

<!-- task-completion: 08.01 cycle=b306d5dd55bf4479806699cc98dbe978 d6ef39328bc832c63e5fe986b627ec633d70310274e28d778b0187c43d95a93b -->
Implemented 08.01 — Implement explicit initialization and scoped context discovery.

Implementation

Architecture decision D06 (chosen on 2026-10-04): a new
`ledgislate.wiring` composition layer is the only runtime layer allowed to
import storage, adapters and cli together. It builds `FileLedger`, the real
implementation of the new `ports.ledger.Ledger` protocol, and the console
script and `python -m ledgislate` now call `wiring.main`. `cli.main` without a
ledger is unchanged and serves only the bootstrap commands. The import policy,
doc/decisions.md and the entry point were updated accordingly.

Added `cli/commands.py` with `init`, `begin`, `select` and `cases`. The state
root comes from `--state-root`, else `LEDGISLATE_STATE_ROOT`, with no discovery
or default; contexts come from an explicit `--repository` (registered as
repository and worktree) or `--context none:NAME`, never the current directory.
`begin` captures the staged candidate (or a file-set snapshot for non-Git
contexts), freezes the profile policy from `--catalogue` or the root's
GATES.md, computes projections with the root's ledgislate.toml and opens a case
through an idempotent case transaction keyed by `--request-id` (or a reported
generated ID). Argument errors are typed invalid requests; conflicts exit 2 and
storage/integrity failures exit 3. A ledger command mixed with bootstrap flags
is refused. `domain.cases.context_name` now accepts already-registered context
strings. Bootstrap and foundations tests were updated: the executables now list
the four ledger commands, and `init` without arguments is an invalid request
rather than unsupported. Documented in doc/cli.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. The exact harness command is retained in
verification/08.01/attempt-001.command.txt.

`tools/run_checks.py` over test_cli_workspace, test_bootstrap,
test_foundations_integration, test_architecture_imports, test_qualification_cases
and the public architecture command: exit 0; all 70 expected, discovered and
executed methods passed (8 new CLI methods and 1 new bootstrap method), none
missing or unexpected; inputs and tracker files unchanged. Report SHA-256:
90b69c79d5281d1d1648b7b75b095f17bd3fb618a8db8c3969750888c7028926.

Rows: `init` refusing a root inside the repository; `begin` leaving the
repository listing and commit count unchanged, retrying exactly and
conflicting after the index changed; a linked worktree and two cases in the
main worktree with independent current selections and cross-context selection
refused; an explicit `none:` context for an ordinary directory and three
malformed context requests refused; missing, environment-supplied, explicit
and relative state roots; a renamed state root still working and a renamed
repository refused with a relocation message; a read-only root allowing
`cases` but failing `begin` with storage_failure, a missing root and an
unwritable parent; and `python -m ledgislate cases` run as a separate process
from an unrelated directory, writing nothing there, plus help listing the
ledger commands. Bootstrap rows check that `init`, `begin` and `cases` without
arguments exit 2 with invalid_request and create no files.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

No installed-wheel run was made for the new entry point; installation rows
belong to 20.02. While running related suites, stale `__pycache__` directories
in `src/` (from earlier runs without `-B`) made foundations tests fail at the
baseline as well; removing them restored those tests. Recording, checking and
refresh commands are 08.02. Only one platform was executed. No acceptance
criterion was weakened.
<!-- /task-completion: 08.01 cycle=b306d5dd55bf4479806699cc98dbe978 d6ef39328bc832c63e5fe986b627ec633d70310274e28d778b0187c43d95a93b -->

<a id="todo-08-02"></a>
## 08.02 — Expose recording, gate checking and candidate refresh

### Completion recorded 2026-10-04T09:00:54+00:00

Canonical task: [08.02](TASKS.md#todo-08-02). Recorded at HEAD `a09bda755d1c3fa25c0b948ac2c321a8d776eb37`.

<!-- task-completion: 08.02 cycle=48d5bd1a3f814fd5a41f6c3ffedb79fc 825043f8121416682ee38b28d574e02644ad73172bc14c8fa3c28e4330a1bc40 -->
Implemented 08.02 — Expose recording, gate checking and candidate refresh.

Implementation

Extended `cli/commands.py` with `attempt start`/`attempt finish`, `record`,
`done`, `check` and `refresh`, naming a case by `--qualification` or by the
current case of an explicit `--repository`/`--context`. `attempt start` issues
an epoch-bound ticket; `finish` and `record` record outcomes through the shared
result validator, and `done` is `record --outcome passed` on the same path.
Message, file and directory evidence is captured as owned evidence; provenance
is a manual assertion unless import options are given, and nothing on the
command line can claim captured execution. `check` prints the readiness
assessment with current evidence availability and exits 0 when ready, 1 when
not; malformed input is exit 2. `refresh` captures the current candidate and
reevaluates through declared inputs without recording results. All mutations
go through idempotent case transactions. The Ledger port gained
`evidence_status`; the executables' capability lists and the bootstrap and
foundations expectations include the new commands. Documented in doc/cli.md.

Acceptance commands and outcomes

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. The exact harness command is retained in
verification/08.02/attempt-001.command.txt.

`tools/run_checks.py` over test_cli_recording, test_cli_workspace,
test_bootstrap, test_foundations_integration, test_qualification_results,
test_invalidation_refresh and the public architecture command: exit 0; all 51
expected, discovered and executed methods passed (6 new), none missing or
unexpected; inputs and tracker files unchanged. Report SHA-256:
cd2227d00cde0ab3a3c00ba6b7463acc6d4f78cd54e56334ed5c90c213121fca.

Rows on a real repository and state root: `check` exit 1 with every gate
missing; `done` with a file, `attempt start` with an environment fact and
`attempt finish` with a directory, and `done` with a message, after which
`check` exits 0 with all gates passed and current; a recorded failure keeping
the case not ready with the `outcome:failed` reason, and six malformed requests
(bad outcome, unknown gate, relative file, no case, unknown attempt verb,
unknown case) exiting 2 as invalid requests; an integration-only edit refreshed
so unit stays current and integration goes stale with no new results, then an
unclassified file reported as an unknown input making unit unknown; an import
for another candidate refused with the gate still missing; a waiver reported
as `waived`; and an exact `done` retry returning the original result with one
result stored.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check` exited 0.

Scope and limitations

There is no CLI command yet for waivers, resets or impact explanations (08.03)
or for status and history (08.04). Re-running a request captures its evidence
again before the replay is detected; the extra captures are unreferenced and
reclaimable. Only one platform was executed. No acceptance criterion was
weakened.
<!-- /task-completion: 08.02 cycle=48d5bd1a3f814fd5a41f6c3ffedb79fc 825043f8121416682ee38b28d574e02644ad73172bc14c8fa3c28e4330a1bc40 -->

<a id="todo-21-01"></a>
## 21.01 — Track Ledgislate's own qualification evidence in Ledgislate

### Completion recorded 2026-10-04T18:10:02+00:00

Canonical task: [21.01](TASKS.md#todo-21-01). Recorded at HEAD `e4d0f10e8957cf98c6f07ffd96c13de976b45984`.

<!-- task-completion: 21.01 cycle=91a9f4a8f60c4d5fbc5b7b7b77189967 50805881c0c7f122ce54c63417a902125b995f5345984715dda75d8d8d51c447 -->
Implemented 21.01 — Track Ledgislate's own qualification evidence in Ledgislate.

Store and import

The evidence store is a Ledgislate state root at
~/.local/state/ledgislate/self (chosen on 2026-10-04; override with
LEDGISLATE_EVIDENCE_ROOT), outside every checkout. Added
tools/evidence_store.py. `import` captured each of the 64 top-level entries of
verification/ as owned directory or file evidence and published one
`representation` record per entry tying it to its task ID, source path,
manifest digest and the label `imported_report` ("not observed by
Ledgislate"). Repeating `import` replayed all 64 records. `verify` read every
imported payload through its manifest and compared it with the tracked tree:
34,992 tracked files, 34,992 matching digests, 0 missing, 0 different; 8
ignored `.pyc`/`.pyo` test-fixture files present on disk were also imported and
are listed. The store is 173 MB after content de-duplication (the tree is 446
MB). `check` reported the store coherent at generation 64 with no pending
publication and 64 evidence records. Every import record names its task, so
each completed task or gate's evidence is listed by `show TASK`.

Workflow switch

New task evidence is recorded with `evidence_store.py record TASK DIR` from a
run directory outside the checkout; completion text goes in the Queuetie done
message. `verification/` is now ignored for new files, verification/README.md,
tools/README.md and doc/testing.md describe where evidence lives, how to
inspect it (`show`, `verify`, `check`) and how to back it up (`backup`, a
verified complete copy, or copying the directory while idle). tools/self/
GATES.md and tools/self/ledgislate.toml define a `task` profile and an input
policy (the whole repository as one declared set) for self-qualification cases
in the same store. Without that policy the first refresh made every changed
path unclassified and both gates `unknown`, which is the intended conservative
behaviour; the policy was added and the case refreshed. Nothing in the tree was deleted or rewritten; that is 21.02.

Fresh qualification through the CLI

`ledgislate begin --repository <checkout> --profile task` opened case
qual_5ecd7d2a11c9763722c3fb7a9354b4e0 in the store; after staging this change it
was refreshed, the focused harness ran into the scratch run directory (the
final run, attempt-005, on the final staged content after an intermediate
check correctly reported the earlier results stale), the run
directory was recorded in the store and attached with `ledgislate done --gate
tests/focused --directory`, this completion text was attached with `ledgislate
done --gate review/completion --file`, and `ledgislate check` reported the
case ready (exit 0).

Harness attempts (all recorded in the store under task 21.01)

attempt-001: controller error before any test ran — the expected-ID file in the
scratch directory was passed as an input, and the harness admits only inputs
inside the repository. attempt-002: one failure — the architecture command's
link check needs verification/README.md, which the helper had stopped passing
as an input. attempt-003: passed, but the tool was then changed (re-recording a
grown directory returned its earlier capture; new-work captures now get fresh
IDs and identical content replays its record). attempt-004 passed but preceded
the input-policy files. attempt-005: `tools/run_checks.py`
over test_self_hosting, test_cli_recording, test_cli_workspace, test_bootstrap
and the public architecture command: exit 0; all 31 expected, discovered and
executed methods passed (3 new), none missing or unexpected; inputs and tracker
files unchanged. Report SHA-256:
a9c0e44cb29fa9b29432a77dd7262cb65bfb5c3e924b2cee90bc8e3ebdc76e3f
(attempt-004 was 1fe3bcaee70b3f1e0adb39bf00d640d17a613f102ec97dbad1bda0de7c7def37).
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check`
exited 0.

Limits

The qualified candidate is the staged change before Queuetie's own bookkeeping
(`done` then rewrites TASKS.md, TODO.md, DONE.md and task-state.json), so the
commit differs from the qualified tree by those tracker files.

Imported records are evidence storage, not qualifications: they are not
recorded as gate results, because Ledgislate did not observe those runs and
they carry no candidate binding. Earlier completion.md files remain in the
imported directories. The store has one owner-local location; backups are the
owner's responsibility. No product sequence is accepted by self-hosting.
<!-- /task-completion: 21.01 cycle=91a9f4a8f60c4d5fbc5b7b7b77189967 50805881c0c7f122ce54c63417a902125b995f5345984715dda75d8d8d51c447 -->

<a id="todo-21-02"></a>
## 21.02 — Rewrite Git history to remove in-tree Ledgislate evidence

### Completion recorded 2026-10-04T22:04:32+00:00

Canonical task: [21.02](TASKS.md#todo-21-02). Recorded at HEAD `e25f3299a95c50558a299ede7d78bbeaa5dde222`.

<!-- task-completion: 21.02 cycle=e4e0601a2190442dbf14778a07049aa4 30b57a9109ae3d52646b61b7e9e54eea50a3ca21e0e058219e3857cc07f56d2f -->
Implemented 21.02 — Rewrite Git history to remove in-tree Ledgislate evidence.

Confirmation and backups

No push or force-push was made; updating `origin` needs separate confirmation.
Before rewriting: a mirror clone and a verified bundle of all refs were written
to ~/.local/state/ledgislate/backups/pre-21.02 (old head 3be89ddd).

Rewrite

`git filter-branch --index-filter 'git rm -r --cached --ignore-unmatch
verification' -- main` (git filter-repo is not installed) rewrote all 59 commits
without `--prune-empty`, so the mapping is one-to-one; the old-to-new map is
recorded in the store. Author, committer, dates and messages are identical for
all 59 pairs. The rewritten tip e25f329 differs from 3be89dd in exactly the
34,992 `verification/` files and nothing else. refs/original and the reflogs
were then expired and `git gc --prune=now` run: no object reachable from any
ref has a `verification/` path, and the packed size fell from 7.99 MiB to
1.22 MiB. The working-tree directory was removed (only 8 ignored test-fixture
`.pyc`/`.pyo` files remained, already in the store).

Store check against the backup

Before rewriting, `evidence_store.py verify` matched 34,991 of 34,992 tracked
files; the one difference was verification/README.md, which 21.01 deliberately
edited after the import. Its final content (sha256 2dfad178…) was recorded in
the store under `README`. After rewriting, `verify --source` on a checkout of
the backup bundle gave the same result. `verify` now uses each record's stored
capture ID, so any checkout can be compared (it previously re-derived IDs from
the original absolute path).

Follow-up commit on the rewritten history

doc/evidence-history.md explains where evidence lives and how to resolve the
`verification/…` paths still cited by historical TASKS/DONE/task-state records
(they are not rewritten). Live links in README.md, doc/index.md,
doc/sources.md and tools/README.md point to it; tools/validate_bundle.py no
longer requires verification/README.md; tools/foundations/runner.py and
tests/test_architecture_links.py stopped copying it. MANIFEST.json, the
original delivery inventory, still lists the removed scaffold reports as
history.

Outcomes

Full `unittest discover` on the final content: 1,162 tests, 2 failures, both
long-standing (the stale R01 row in test_architecture_requirements and the
path-prefix assertion in test_foundations_runner). The 6 test_bundle errors
that predated this work are gone: they came from a link inside the removed
verification/G00.1/README.md. Focused harness attempt-001 failed on the link
test that copied verification/README.md; attempt-002 failed because
test_bundle needs root tracker files the helper does not stage; attempt-003
over test_self_hosting, test_architecture_links, test_cli_recording,
test_bootstrap and the architecture command: exit 0, all 44 expected methods
passed (report SHA-256
bef4ff42af5a96315f375466cb2275426d63e70e839a9d19081e3ab83267c117), and
test_bundle passes when run directly. All runs, the full-suite log, the commit
map, sizes and verification reports are recorded in the store under 21.02.

Limits

The backups in ~/.local/state/ledgislate/backups/pre-21.02 should be kept until
the owner accepts the result. `origin` still has the old history; pushing the
rewrite requires a force-push and the owner's confirmation.
<!-- /task-completion: 21.02 cycle=e4e0601a2190442dbf14778a07049aa4 30b57a9109ae3d52646b61b7e9e54eea50a3ca21e0e058219e3857cc07f56d2f -->

<a id="todo-08-03"></a>
## 08.03 — Expose reset, impact and rule-test with coherent previews

### Completion recorded 2026-10-04T22:22:25+00:00

Canonical task: [08.03](TASKS.md#todo-08-03). Recorded at HEAD `e53b0902198013c5f5ce39e3847650fccfdc6cd9`.

<!-- task-completion: 08.03 cycle=bf998f824718439299d6d0816fcc3f30 4ad9efb5e559eea962c83c5464ff6f911e4f766e1dd762711e03a281fffba232 -->
Implemented 08.03 — Expose reset, impact and rule-test with coherent previews.

Implementation

Added `reset`, `impact` and `rules test` to cli/commands.py. `reset (--gate
G... | --all) --reason TEXT [--dry-run]` previews or applies through the
domain reset transitions (07.01), reporting targets with old and new epochs,
cleared selections and decisions, consuming dependents made stale with their
consumes paths, and the case's expected revision and policy;
`--expect-revision`/`--expect-policy` make application refuse when the case
changed since the reviewed preview. `impact` captures the current candidate and
explains each gate through services.impact without recording anything.
`rules test --cases FILE` runs JSON fixtures against the state root's input
policy, exit 1 on mismatches. The executables' capability lists and help gained
the three commands; the CLI recording tests now share a fixture-only base.
Documented in doc/cli.md and doc/testing.md.

Evidence (recorded in the self-hosted store under task 08.03)

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. attempt-001 passed (53/53) before a testing-document note
was added; attempt-002 reran over the final inputs: `tools/run_checks.py` over
test_cli_analysis, test_cli_recording, test_cli_workspace, test_bootstrap,
test_foundations_integration, test_reset_proposals and the architecture
command: exit 0; all 53 expected methods passed (7 new), none missing or
unexpected; inputs and tracker files unchanged. Report SHA-256:
1b8499ad848ca77d8d9300d4e97834a1f182795ba83164d549d66d7af463dfb4.

Rows on a real repository and state root: an integration-only edit explained by
`impact` as unit retained ("none of its declared inputs changed") and
integration changed at `path:test/integration/t.py`, with no candidate
recorded; after a unit reset and an integration edit, `check` reports unit
`missing` and integration and review `stale`; an `--all` dry run changing
nothing, then applied with expected revisions advancing all three epochs once,
and an identical retry replaying; a stale `--all` preview refused as a conflict
after a new result; a pending-gate reset and five invalid requests; CLI and
domain resets producing identical qualifications; and rule fixtures passing,
reporting a deliberate mismatch, and rejecting invalid JSON.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check`
exited 0.

Limits

`rules test` evaluates the state root's policy, not an uncommitted alternative.
Only one platform was executed. No acceptance criterion was weakened.
<!-- /task-completion: 08.03 cycle=bf998f824718439299d6d0816fcc3f30 4ad9efb5e559eea962c83c5464ff6f911e4f766e1dd762711e03a281fffba232 -->

<a id="todo-08-04"></a>
## 08.04 — Provide focused status, history and evidence inspection

### Completion recorded 2026-10-04T22:34:11+00:00

Canonical task: [08.04](TASKS.md#todo-08-04). Recorded at HEAD `c12f5301ccd8000404fc955fbc82e3b0c0cddf6b`.

<!-- task-completion: 08.04 cycle=e08d05fa9062433cb8777c2eab45029e 8fce0f4406a4cdfaf004f9f62511f1d48da0419c5f01197893e86cbbb04cbbe2 -->
Implemented 08.04 — Provide focused status, history and evidence inspection.

Implementation

Added read-only `status`, `history`, `evidence` and `action uses` commands
(cli/commands.py). Each assesses readiness over the whole case (domain
readiness with current evidence availability) before any filter or page, and
reports total/matched/displayed counts. `status` gives every gate's reasons
with a `why` sentence and the result currently clearing it; `history` pages
the domain history (default 50, at most 1000) and labels each result `current`
only while it clears its gate, so a pass from before a reset or with withdrawn
evidence stays visible as `historical`; `evidence` reports recorded and
current availability (withdrawn with reason, deleted_by_policy, missing,
corrupt) and, with `--capture`, pages a directory's entries as escaped text
plus exact hex; `action uses` matches whole action IDs only. The Ledger port
and wiring gained `inspect_evidence` (damaged records report `corrupt`, not an
exception) and `evidence_entries`. Human output and stderr messages pass
through `cli.escape`, which makes every nonprintable character (C0/C1
controls, bidi and format characters, separators, surrogates) a visible
`\u{XXXX}`. Bootstrap tests now use `diagnose` as the unimplemented example,
since `status` exists under the composition root. Documented in doc/cli.md and
doc/testing.md.

Evidence (recorded in the self-hosted store under task 08.04)

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. attempt-001: `tools/run_checks.py` over
test_cli_inspection, test_cli_analysis, test_cli_recording,
test_cli_workspace, test_bootstrap, test_foundations_integration and the
architecture command: exit 0; all 51 expected methods passed (8 new), none
missing or unexpected; inputs and tracker files unchanged. Report SHA-256:
5eb8e2e795b9551e8e77805002f74b7a5d9f8969bbc09a920130406c95e4b2a7.

Rows, on a real repository and state root: why-not-ready sentences and gate
filters; an old pass labelled historical after a reset in history and evidence
views while status shows the gate missing with no clearing result; 60 results
paged with counts, offsets past the end, empty filters and invalid paging
rejected, with readiness identical under every page; withdrawn, corrupt,
deleted-by-policy and damaged-staging-record evidence reported without
failing the view and with readiness withdrawn; directory entries named with
escape sequences, and undecodable path bytes rendered as backslash escapes;
escape, OSC, BEL, CSI, RLO and line-separator content in messages, reasons and
error arguments absent from human output; exact action-use lookup refusing
prefix, case and pattern near-matches; damaged case projections reported as
integrity_failure (exit 3). `tools/check_architecture.py`,
`tools/validate_bundle.py` and `git diff --check` exited 0.

Limits

There is no CLI to withdraw evidence or close a case with an action yet; the
tests use the storage and domain operations for those. APFS refuses
non-UTF-8 file names, so undecodable directory paths are exercised through the
path renderer rather than a real file. Only one platform was executed. No
acceptance criterion was weakened.
<!-- /task-completion: 08.04 cycle=e08d05fa9062433cb8777c2eab45029e 8fce0f4406a4cdfaf004f9f62511f1d48da0419c5f01197893e86cbbb04cbbe2 -->

<a id="todo-08-05"></a>
## 08.05 — Stabilize JSON envelopes, errors and process exit behavior

### Completion recorded 2026-10-04T22:48:42+00:00

Canonical task: [08.05](TASKS.md#todo-08-05). Recorded at HEAD `a99cd4e6cbd3cba53f4faad17be69cd19734be96`.

<!-- task-completion: 08.05 cycle=3a0f8cb692c54e47a5b090ef0642b5a5 ca5a05041a4714ff660ed02c6263066d8d16ad69ef7dfb92a9f54629d57addbe -->
Implemented 08.05 — Stabilize JSON envelopes, errors and process exit behavior.

Implementation

Froze the schema-1 envelope (cli/__init__.py): `schema`, `command` (stable
identifiers including `attempt.start`, `rules.test`, `action.uses`), `ok`,
`outcome` (`succeeded`, `not_ready`, `mismatch`, `failed`), `result`, typed
`error` and `publication` (`published`/`replayed` with request ID, generation
and sequence; `unknown` while a write was in flight; null for reads). Exits:
0 success, 1 negative answer, 2 invalid/conflict/unsupported, 3
storage/integrity/pending-recovery/internal, 4 output failed after completion,
128+N interrupted by signal N. The composition root reports each receipt
through `FileLedger.publications`; the CLI observes generated request IDs so an
interrupted or unprintable mutation still names its request. Unexpected
exceptions become `internal_error`; SIGINT/SIGTERM become `interrupted`.
Output is written and flushed inside a guard: an EPIPE or flush failure after
publication reports `output_failed` with the receipt on stderr, quiets stdout
so interpreter shutdown cannot print a traceback, and never retries. Added
`PendingRecovery` (a `Conflict` with code `pending_recovery`) for publications
blocked by another operation's pending intent; the storage gate test now
expects that more specific code. Bootstrap output uses the same guard.

Defect found and fixed by these tests: a `record`/`done` request body bound
only the evidence kind and availability, so repeating a request ID with a
different message silently replayed the old result. The body now binds each
evidence object's digest (new port method `evidence_object`), and that
repetition is a `conflict`. Case transactions accept a test checkpoint.
Documented in doc/cli.md (field and exit tables), doc/api.md and
doc/testing.md; R34 (and R20, for 08.04) gained delivered test references.

Evidence (recorded in the self-hosted store under task 08.05)

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0. attempt-001: `tools/run_checks.py` over
test_cli_envelopes, test_cli_inspection, test_cli_analysis,
test_cli_recording, test_cli_workspace, test_bootstrap,
test_foundations_integration, test_storage_gate, test_storage_recovery,
test_storage_publication and the architecture command: exit 0; all 99
expected methods passed (9 new), none missing or unexpected; inputs and
tracker files unchanged. Report SHA-256:
eb4af84934702dbd3db425bf87ed583600217029c5367fb780f01234c2e69cf7.

Rows: the envelope of all 17 command identifiers, with publication facts
exactly for the 8 mutations; published versus replayed (same generation, one
result), conflict, not-ready, invalid-subcommand and mismatch told apart by
fields; `pending_recovery`, exit 3, after a case publication stopped at a
real transaction checkpoint; usage errors for seven malformed invocations
against a missing state root, which stays uncreated; ENOSPC and EPIPE flush
failures after `record`, exit 4 with receipt, and a replaying retry; a human-
mode broken pipe naming the generated request; an injected defect and
KeyboardInterrupt as typed envelopes; SIGINT (130) and SIGTERM (143)
delivered to a real process; and `python -m ledgislate record` with its
stdout pipe's reader closed, in JSON and human modes, exiting 4 without a
traceback, then a retry replaying with no extra result. Full suite: 1186
tests, with only the two pre-existing failures (stale R01 row; foundations
runner journal) remaining after the storage gate expectation was updated.
`tools/check_architecture.py`, `tools/validate_bundle.py` and `git diff --check`
exited 0.

Limits

Shell conveniences, stdin and editor behavior remain 08.06. Signals other
than SIGINT and SIGTERM keep their default dispositions. Only one platform
was executed. No acceptance criterion was weakened.
<!-- /task-completion: 08.05 cycle=3a0f8cb692c54e47a5b090ef0642b5a5 ca5a05041a4714ff660ed02c6263066d8d16ad69ef7dfb92a9f54629d57addbe -->

<a id="todo-08-06"></a>
## 08.06 — Support safe stdin, explicit editors and offline completion

### Completion recorded 2026-10-05T00:04:14+00:00

Canonical task: [08.06](TASKS.md#todo-08-06). Recorded at HEAD `11c7ef0c7c8a99d30fdd50f2158aa44ec9f291f9`.

<!-- task-completion: 08.06 cycle=efe9991b87f8448785be73998f0cc1a9 438e6f9cf1158d66ef30c840f1266c13d1d2ff50590d184de73c4694ddbeda9c -->
Implemented 08.06 — Support safe stdin, explicit editors and offline completion.

Implementation

Standard input: `--message -` (record, done, attempt finish) and
`rules test --cases -` read stdin; a second `-` is refused before anything is
read; a terminal, a closed descriptor or non-UTF-8 text is refused instead of
waited on; `--file`/`--directory` still require absolute paths, so `-` is
literal only as a path component. Text is acquired before any lock.
Editors: `--edit` runs `--editor CMD`, else VISUAL, else EDITOR (shell-split,
as Git does) on a draft in the state root's `drafts/` named after the request
ID (adapters/files/editor.py, reached through new Ledger port methods
`edit_message` and `discard_draft`). The draft is removed after publication
and kept, with its path in the error, after an editor failure, an empty
message or a publication error; repeating the request reopens it. Nothing
runs an editor or prompts without `--edit`.
Completion: `completion bash|zsh|fish` (cli/completion.py) prints scripts from
static metadata; it never reads state, configuration or the ledger. Path
options defer to the shell's own file completion. Help text documents these.
Also fixed the stale R01 row in test_architecture_requirements (the document
lists 01.01, 01.02, 01.05), which had been a known baseline failure. Documented
in doc/cli.md and doc/testing.md; R34 gained a delivered test reference.

Evidence (recorded in the self-hosted store under task 08.06)

Run from the repository root on macos-host-a (APFS), CPython
3.14.5, Git 2.54.0, bash 5.3.9, zsh 5.9, fish (Homebrew). attempt-001 and
attempt-002 failed only on the stale R01 assertion (002 before the sed edit
took effect); attempt-003, after fixing it: `tools/run_checks.py` over
test_cli_input, test_cli_envelopes, test_cli_inspection, test_cli_analysis,
test_cli_recording, test_cli_workspace, test_bootstrap,
test_foundations_integration, test_architecture_requirements and the
architecture command: exit 0; all 99 expected methods passed (15 new), none
missing or unexpected; inputs and tracker files unchanged. Report SHA-256:
e6589bb00c5531545274c75a106d81b03197a2cb211f651a37b5f07dd4543690.

Rows: exact UTF-8 message bytes from a pipe; two `-` consumers refused
promptly while the pipe's writer stayed open, with nothing recorded; invalid
UTF-8, descriptor 0 closed by the shell, and a pseudo-terminal refused; a
missing --gate on a terminal with EDITOR set failing at once; rule cases from
stdin; a file named `-` in a folder named with quotes and spaces captured
byte-exact, and bare `--file -` refused. Fake editors: a message with a
non-header `#` line recorded and its draft removed; VISUAL/EDITOR ignored
without `--edit` and used with it; `--editor` without `--edit` and `--edit`
without any editor refused; an editor exiting 3 and an empty edit keeping
drafts, and the retained draft reused by the same request; a conflict after
editing keeping the edited draft with no extra result. Completion: metadata
equal to every parser's options; bash and fish candidate lists for commands,
subcommands, options, choices and shells; zsh registration and candidates via
bashcompinit; completion with a missing and a damaged state root producing
identical output, touching neither, and never using the ledger; help and
completion importing no storage, adapter or execution module. Full suite:
1201 tests, one failure (the pre-existing foundations runner journal
assertion). `tools/check_architecture.py`, `tools/validate_bundle.py` and
`git diff --check` exited 0.

Limits

zsh completion uses its bash-completion layer rather than a native _arguments
script; interactive menus in each shell were not driven, only the completion
functions. Completion offers no case, gate or ticket names, because those
would need state. Only one platform was executed. No acceptance criterion was
weakened.
<!-- /task-completion: 08.06 cycle=efe9991b87f8448785be73998f0cc1a9 438e6f9cf1158d66ef30c840f1266c13d1d2ff50590d184de73c4694ddbeda9c -->

<a id="todo-g08-1"></a>
## G08.1 — Accept ordinary CLI workflows and machine contracts

### Completion recorded 2026-10-05T00:14:02+00:00

Canonical task: [G08.1](TASKS.md#todo-g08-1). Recorded at HEAD `ee0d5155f744a3b379b5c76bcc2e9641ae676aaa`.

<!-- task-completion: G08.1 cycle=dee194f60f444043ad72e462c6c04b68 a03fb722c4cc94a0ab340c508d1c6b88be1cf93ebc3c4a24aee818c7e41c0fe7 -->
Accepted G08.1 — Accept ordinary CLI workflows and machine contracts.

Members 08.01–08.06 are complete (each with its own recorded evidence). This
gate adds tests/test_cli_gate.py and doc/cli-gate.md: one workflow run as real
processes from a directory outside the repository and state root, per entry
point. It covers:
- init and begin on a staged Git candidate; not ready at first;
- recording through a file, standard input, a ticketed attempt with a report
  directory, and a message; the case then ready;
- check/status/history/evidence printing identical facts in human and JSON
  form;
- an integration-only edit explained by impact (unit retained; integration and
  the diff review stale), refresh, the explained staleness, then reruns until
  ready again;
- an all-gate reset previewed, applied against its expected revision and
  policy, and replayed, after which every pass is historical and no gate is
  satisfied;
- completion printed without state;
- the repository's HEAD, index and files unchanged (no hidden execution,
  commit or write).

Every reachable typed failure family came through the public boundary:
- invalid_request, conflict and unsupported_capability (exit 2);
- not_ready (exit 1);
- output_failed after a published mutation with a closed stdout reader (exit
  4, then a replayed retry);
- interrupted by SIGINT (130) and SIGTERM (143) while blocked on stdin;
- pending_recovery from a publication interrupted at a real checkpoint;
- integrity_failure from damaged projections;
- storage_failure from a missing state root, which stayed uncreated (all
  exit 3).

The scenario first failed because the scenario was wrong, not the product:
the review gate covers the whole diff and was correctly stale after the edit,
so the scenario now redoes the review.

Evidence (recorded in the self-hosted store under task G08.1)

macos-host-a (APFS), CPython 3.14.5, Git 2.54.0.
1. Harness attempt-001: `tools/run_checks.py` over test_cli_gate,
   test_cli_input, test_cli_envelopes, test_cli_inspection, test_cli_analysis,
   test_cli_recording, test_cli_workspace, test_bootstrap,
   test_foundations_integration, test_storage_gate and the architecture
   command. It exited 0; all 77 expected methods passed, none were missing or
   unexpected, and inputs and tracker files were unchanged. Report SHA-256:
   5f1c6bac7009f8a01dda33e29e3aad844bfb3fba191bb1b22250f518cf7a173c.
   The harness's isolated environment does not pass
   LEDGISLATE_INSTALLED_PYTHON, so this run executed the source entry only.
2. installed-001, retained with the run: the wheel was built offline with
   `pip wheel --no-deps --no-build-isolation --no-index` from the 00.01
   build environment (setuptools 84.0.0) and installed with `--no-index
   --no-deps` into a fresh venv. Its installed package is byte-identical to
   src/ledgislate (diff -r). Wheel SHA-256: 5fc78a35c3a8bbe013fa0c865d4f5fb32cc7de7f00c9e9fb0e05f0ee118e8169.
   test_cli_gate passed on all three entry points (source, `python -I -m
   ledgislate`, and the console script); the test asserts that every
   configured entry executed. Command, output and environment are in the run
   directory.

Focused member evidence reused, still applicable: internal_error's envelope
(08.05's injected defect; not reachable through a correct public boundary),
the closed-descriptor, terminal and editor rows (08.06), and the bash, zsh
and fish completion rows (08.06). The full suite last ran after 08.06 (1201
tests, one pre-existing foundations runner failure); this gate changed only
tests and documentation. `tools/check_architecture.py`,
`tools/validate_bundle.py` and `git diff --check` exited 0.

Unexecuted rows (not passes)

Linux and Windows were not executed, and nothing is inferred for them.
Interactive completion menus were not driven. No later sequence is claimed.
<!-- /task-completion: G08.1 cycle=dee194f60f444043ad72e462c6c04b68 a03fb722c4cc94a0ab340c508d1c6b88be1cf93ebc3c4a24aee818c7e41c0fe7 -->

<a id="todo-11-01"></a>
## 11.01 — Define action descriptors and a versioned state machine

### Completion recorded 2026-10-05T00:16:25+00:00

Canonical task: [11.01](TASKS.md#todo-11-01). Recorded at HEAD `f880f8829f1cc2cafb2b7d48bf46eb9373a876f1`.

<!-- task-completion: 11.01 cycle=8654d9da8db542c39d633187c8763655 67aae1d83d32de92e0c547043c7f373f99771ecef2546369aeb765a9c6a8ef0c -->
Implemented 11.01 — Define action descriptors and a versioned state machine.

Implementation

Added domain/action_states.py, state machine version 1:
- `ActionIntent` / `intent_of` freeze the action ID and kind, the repository
  and worktree scope, the candidate, the expected external state, the frozen
  policy and the selected result vector. An intent comes only from a prepared
  action, and a required gate with no selection refuses it. Readiness itself
  produces no intent.
- `ActionRecord` holds the intent, its state (prepared, observed, finalized,
  aborted, unresolved, observed-unqualified), the observations that moved it
  and its result.
- `TRANSITIONS` lists every permitted move. Only `unresolved` may be resolved
  by a later observation; finalized, aborted and observed-unqualified are
  terminal.
- `observe` applies one verified Observation (from domain/actions.py) under
  the following rules:
  - an exact duplicate is a no-op;
  - the same outcome with a different derived state is a conflict;
  - an observation of another action is a conflict;
  - a qualified success must carry a result descriptor.
- `finalize` accepts only `observed`, and is idempotent once finalized.
- `ResultDescriptor` fixes each kind's facts: git.commit (commit, parents,
  tree, ref), git.fast_forward (ref, old, new) and artifact.publish
  (destination, digest, size). A result of the wrong kind for its intent is
  refused.

Documented in doc/actions.md and doc/testing.md.

Evidence (recorded in the self-hosted store under task 11.01)

macos-host-a, CPython 3.14.5. attempt-001: `tools/run_checks.py` over
test_action_states, test_domain_actions, test_qualification_gate and the
architecture command: exit 0; all 28 expected methods passed (7 new), none
missing or unexpected; inputs and tracker files unchanged. Report SHA-256:
e4d134ee42c7b945f9e0149adc098137376a22cfcf46604f342c6172f806eb5f.

Rows:
- All 30 (state, event) pairs checked against an independent hand-written
  transition model, covering 9 permitted moves and every refusal.
- Every three-observation path: none finalizes without finalize, and
  finalize succeeds only right after an observed success.
- Duplicate unresolved observations are no-ops; the same outcome contradicted
  is a conflict; resolution follows a later observed outcome; a stray
  observation from another action is refused.
- Success without a result, a result on an abort, and a result of the wrong
  kind are refused.
- The three kinds' descriptors are distinct; facts that are missing, extra or
  swapped between kinds, and an unknown kind, are rejected.
- A frozen intent (scope, policy and selected vector) is distinct from
  readiness and survives a later unselection, which also blocks a new
  preparation.
- Unknown versions and states are refused.

`tools/check_architecture.py`, `tools/validate_bundle.py` and
`git diff --check` exited 0.

Limits

Records are pure values: durable action storage, adapters producing verified
observations, and CLI commands remain 11.02 onward. Only one platform was
executed. No acceptance criterion was weakened.
<!-- /task-completion: 11.01 cycle=8654d9da8db542c39d633187c8763655 67aae1d83d32de92e0c547043c7f373f99771ecef2546369aeb765a9c6a8ef0c -->

<a id="todo-11-02"></a>
## 11.02 — Prepare exact actions and pin required evidence

### Completion recorded 2026-10-05T00:25:22+00:00

Canonical task: [11.02](TASKS.md#todo-11-02). Recorded at HEAD `584bed22533e6ea820dda6de5be27ceacc55c7b8`.

<!-- task-completion: 11.02 cycle=d74144e1e164482ba35c0856643b8994 d4f856f1a79f8d24301d0c8aaff9ea4edab6ec2e0904936fde1d1533bd337fb1 -->
Implemented 11.02 — Prepare exact actions and pin required evidence.

Implementation

domain/preparations.py adds:
- `Preparation`: the intent from 11.01, the case revision, every gate's epoch,
  the candidate content, prepared/expiry times, the pinned captures, and a
  state of active, cancelled or consumed, with a cancellation reason.
- `prepare_case`, `problems`, `cancel` and `required_pins`.

Preparations are stored with their case: a Case field, codec registration of
`ActionIntent` and `Preparation`, and case encoding.

New CLI commands:
- `action prepare --action ID [--kind K] [--ttl S]` runs without holding a lock
  across its steps:
  1. capture the candidate and HEAD commit/ref (the expected external state);
  2. pin the selected results' evidence with a storage hold expiring with the
     preparation (Ledger `pin`/`unpin`; missing evidence is `not_ready`);
  3. in one transaction, refresh if the candidate changed, reassess readiness
     with current evidence and record the preparation.
  A failure releases the pin. An exact retry replays without pinning again,
  and another request for the same action is a conflict.
- `action verify` re-captures the candidate and HEAD and reports problem
  codes, exiting 1 (outcome `invalid`) when the preparation is unusable. The
  codes are: cancelled, consumed, expired, case_<state>, reset,
  selection_changed, policy_changed, candidate_changed, external_state_changed
  and revision_changed.
- `action cancel` records a reason and releases the pins.

Preparation never executes anything, closes the case or records an action
use. The Ledger port gained `now` and `head`. Completion metadata, help, the
envelope documentation and the subcommand tests were updated. Documented in
doc/actions.md, doc/cli.md and doc/testing.md.

Evidence (recorded in the self-hosted store under task 11.02)

macos-host-a, CPython 3.14.5, Git 2.54.0.
- attempt-001 failed (104 of 105): test_expiry asserted validity of a
  one-second preparation before sleeping, and the whole-second clock had already passed the expiry. That assertion was a test
  race, not a product defect. It was removed, since validity is covered by
  the other tests, and the expiry assertion is unchanged.
- attempt-002: `tools/run_checks.py` over test_action_preparation,
  test_action_states, test_domain_actions, test_cli_input, test_cli_envelopes,
  test_cli_inspection, test_cli_recording, test_cli_analysis,
  test_qualification_cases, test_qualification_gate, test_bootstrap and the
  architecture command. It exited 0; all 105 expected methods passed (10 new),
  none were missing or unexpected, and inputs and tracker files were
  unchanged. Report SHA-256:
  418962c5a7a4f3b3583743112b3e2b846914e9b36a495c49e09d58415ab0db46.

Rows, on real repositories and state roots:
- a preparation freezes the three selections, epochs and HEAD/ref, and pins
  exactly the three selected captures (verified in the hold file); the case
  stays open with no action use and HEAD unchanged;
- not ready, and a staged integration edit refreshed into staleness, are
  refused with no pin left;
- a staged edit after preparation reports candidate_changed;
- deleted evidence objects refuse pinning;
- expiry is reported, and a zero lifetime is rejected;
- an exact retry replays with one preparation and one pin; another request is
  a conflict;
- a new commit reports external_state_changed;
- a reset after preparation reports reset and selection_changed;
- a reset landing between pinning and recording, from a racing ledger, makes
  the preparation not_ready, records nothing and releases its pin;
- cancellation releases pins, replays exactly and blocks re-preparation of the
  action; an unknown action is refused;
- a real policy revision (removing the review waiver) reports policy_changed.

`tools/check_architecture.py`, `tools/validate_bundle.py` and
`git diff --check` exited 0.

Limits

Consumption by observation and finalization is 11.03 onward. Expiry uses
whole seconds. Only one platform was executed. No acceptance criterion was
weakened.
<!-- /task-completion: 11.02 cycle=d74144e1e164482ba35c0856643b8994 d4f856f1a79f8d24301d0c8aaff9ea4edab6ec2e0904936fde1d1533bd337fb1 -->

<a id="todo-11-03"></a>
## 11.03 — Observe and finalize verified external outcomes

### Completion recorded 2026-10-05T00:56:56+00:00

Canonical task: [11.03](TASKS.md#todo-11-03). Recorded at HEAD `7424ab4aac21479bb4253fc447add0611476ffae`.

<!-- task-completion: 11.03 cycle=3c1bd6d14d5a4c4e93ce382b5bdcaebd c1dbb2c86025c1400defdb12cc372d526d44d0c44ef5bfcee3bb8a9d427bd01b -->
Implemented 11.03 — Observe and finalize verified external outcomes.

Implementation

`action observe --action ID --commit OID` verifies rather than trusts the
claimed ID. The Git verifier (adapters/git/verify.py, Ledger `inspect_commit`)
reads the commit's actual tree and parents and the prepared ref's value,
outside any lock. Under the transaction, the preparation's validity is
rechecked and domain/observations.py derives the state:
- unresolved: object_missing, commit_is_prepared_head, ref_not_at_commit;
- observed-unqualified: tree_differs, parents_differ, or any validity problem
  such as reset, policy_changed or cancelled (HEAD moving is expected and
  ignored);
- observed: otherwise.

The actual facts are kept as a git.commit result descriptor. Action records
are stored with the case (a Case field, codec and encoding).

`action finalize` accepts only `observed`. It writes a finalization receipt
(request ID, time), consumes the preparation, closes the case with action uses
linked to the exact prepared results (close_case gained `used`), and releases
the pins. An exact retry replays. Another request returns already_finalized
with the original receipt.

With only `--repository`, observe and finalize use the context's single case
holding that preparation, so late hooks work after finalization unselects it.

State-machine refinement from 11.01, found by these tests: an outcome recorded
as unresolved may now be resolved by a later observation, for example when
the ref reaches that commit. A definite judgment is never revised, and the CLI
returns it for repeats (`already_observed`) without re-deriving. Also, a claim
naming the prepared HEAD itself is now unresolved rather than a terminal
unqualified state. The 11.01 duplicate test was updated to the refined rule.

Completion metadata, help, the subcommand tests and docs were updated
(doc/actions.md, doc/cli.md, doc/testing.md). R22 gained delivered references
for 11.02 and 11.03.

Evidence (recorded in the self-hosted store under task 11.03)

macos-host-a, CPython 3.14.5, Git 2.54.0.
- attempt-001 passed (106/106) before the R22 crosswalk edit.
- attempt-002 reran over the final inputs: `tools/run_checks.py` over
  test_action_observation, test_action_preparation, test_action_states,
  test_domain_actions, test_cli_input, test_cli_envelopes,
  test_cli_inspection, test_cli_recording, test_qualification_cases,
  test_qualification_gate, test_bootstrap, test_architecture_requirements and
  the architecture command. It exited 0; all 130 expected methods passed (8
  new), none were missing or unexpected, and inputs and tracker files were
  unchanged. Report SHA-256:
  1fe45ede02d7bfadcdb9b57a17642ebfed87e72b031c603a6e786c482b147c73.

Rows, with real commits:
- the correct commit is observed and finalized: the case is closed_finalized,
  action uses equal the prepared selection, the preparation is consumed, holds
  are empty, and `action uses` finds it;
- a nonexistent ID, the prepared HEAD, and a real commit off the ref are each
  unresolved and unfinalizable; an abbreviated ID of the real commit then
  resolves to observed with its full ID; an option-like ID is refused;
- an edited tree, and parents moved by an intervening commit, are
  unqualified and unfinalizable, and the case stays open;
- observation after a reset is unqualified with `reset`;
- a reset after observation still finalizes with the prepared links;
- a repeated observation is a no-op; a late hook after finalization returns
  the original judgment; a different later commit is a conflict;
- finalize with a broken stdout pipe (exit 4, published) then replays the
  same receipt, and another request reports already_finalized with the
  original receipt, with a single action use.

`tools/check_architecture.py`, `tools/validate_bundle.py` and
`git diff --check` exited 0.

Limits

Only git.commit has a verifier; fast-forward and artifact verifiers belong to
later tasks. Only one platform was executed. No acceptance criterion was
weakened.
<!-- /task-completion: 11.03 cycle=3c1bd6d14d5a4c4e93ce382b5bdcaebd c1dbb2c86025c1400defdb12cc372d526d44d0c44ef5bfcee3bb8a9d427bd01b -->

<a id="todo-11-04"></a>
## 11.04 — Reconcile crashes and distinguish external success from ledger failure

### Completion recorded 2026-10-05T01:04:06+00:00

Canonical task: [11.04](TASKS.md#todo-11-04). Recorded at HEAD `2fb85de127b2bbafee6951ec92e8b7db926090d8`.

<!-- task-completion: 11.04 cycle=1fb5ab22bdcc4eea99c6dd6a6cedbc6f 552467f36d1c415eb599400ea459b1154997aaeeb08bb8fc6345d975a0d1c947 -->
Implemented 11.04 — Reconcile crashes and distinguish external success from ledger failure.

Implementation

`action diagnose` (read-only) starts from the durable preparation and action
record. It reads the prepared ref's value (Ledger `ref_value`) and inspects
that single commit; it searches no history, fetches nothing and writes
nothing. domain/observations.py `diagnose` reports one of:
- not_performed / not_performed_expired: the ref is still at the prepared HEAD;
- external_succeeded_ledger_pending: the ref names a commit with exactly the
  prepared tree and parents;
- ambiguous: the ref moved elsewhere;
- the record's own state.

Each diagnosis carries fixed advice (`ADVICE`). None issued after the ref
moved says to perform the action again.

`action reconcile` records what is proven and finalizes it in one
transaction: the exactly matching newest commit, an observed record, or an
explicitly named `--commit` reachable from the ref (reason
reachable_from_ref; the verifier now reports reachability). An unproven move
is recorded as an `unresolved` observation (reason ambiguous) and kept. A
not-performed or already-settled action changes nothing. The observe and
finalize logic was factored into shared helpers, used by observe, finalize
and reconcile.

Completion metadata, help, the subcommand tests and docs were updated
(doc/actions.md, doc/cli.md, doc/testing.md). R23 gained a delivered test
reference.

Evidence (recorded in the self-hosted store under task 11.04)

macos-host-a, CPython 3.14.5, Git 2.54.0.
- attempt-001 passed (136/136) before the R23 crosswalk edit.
- attempt-002 reran over the final inputs: `tools/run_checks.py` over
  test_action_reconcile, test_action_observation, test_action_preparation,
  test_action_states, test_domain_actions, test_cli_input, test_cli_envelopes,
  test_cli_inspection, test_cli_recording, test_qualification_cases,
  test_bootstrap, test_architecture_requirements and the architecture
  command. It exited 0; all 136 expected methods passed (7 new), none were
  missing or unexpected, and inputs and tracker files were unchanged. Report
  SHA-256: df9940a7f89777b002618144b39f54df5489b856cb941c79ff50d7991da34e77.

Rows (process deaths are real `os._exit(137)` in subprocesses):
- before invocation: not_performed, and reconcile changes nothing;
- after an external commit with no ledger write: ledger pending with "do not
  perform it again"; reconcile finalizes; refs, reflog and HEAD are unchanged;
- killed before the observe transaction: nothing recorded, still pending;
- killed after it: diagnosis observed with finalize advice; reconcile
  finalizes;
- killed after finalization before output: diagnosis finalized; reconcile is
  a no-op showing the original receipt; finalize replays it; one action use;
- a commit on top of the action: ambiguous; reconcile keeps it unresolved and
  the case open; naming the action commit proves it by reachability and
  finalizes;
- a partial commit: ambiguous, then unqualified with tree_differs when named;
- three concurrent reconciliations: exactly one finalization and one action
  use, the rest already_finalized or lock conflicts only.

`tools/check_architecture.py`, `tools/validate_bundle.py` and
`git diff --check` exited 0.

Limits

A crash in the middle of a publication leaves a pending intent that must go
through storage recovery (02.x) before reconciliation; that path is covered
by the storage gate, not repeated here. Only git.commit is verified.
Reset-order ambiguity for Git adapters is 12.05. Only one platform was
executed. No acceptance criterion was weakened.
<!-- /task-completion: 11.04 cycle=1fb5ab22bdcc4eea99c6dd6a6cedbc6f 552467f36d1c415eb599400ea459b1154997aaeeb08bb8fc6345d975a0d1c947 -->

<a id="todo-11-05"></a>
## 11.05 — Provide one non-Git action adapter and conformance harness

### Completion recorded 2026-10-05T01:17:55+00:00

Canonical task: [11.05](TASKS.md#todo-11-05). Recorded at HEAD `7490d915381c05b31fc99ae9aad77dae7f40022b`.

<!-- task-completion: 11.05 cycle=8e40e637d37e457f9b26e11891c72ec3 5dad096c04d0fa47bb27fe7a3059cf5876fde90a688099bf9861f00d2f9f9005 -->
Implemented 11.05 — Provide one non-Git action adapter and conformance harness.

Implementation

ledgislate.ports.actions defines the public, trusted `ActionAdapter` protocol:
`expected_state` at preparation, `current_state` for `action verify`, and
`verify` for a claimed outcome or the destination as it is now. `verify`
returns a domain `Verification` (absent, not_performed, elsewhere or present,
with result facts, mismatches, reason and notes). domain/observations.py now
derives observations and diagnoses from a Verification for every kind.

The Git logic moved into `adapters/git/commit_action.py`, keeping the 11.03
and 11.04 reason codes. The new `adapters/files/artifact.py` implements
`artifact.publish`, prepared with `--destination ABS --artifact REL` on a
file-set case:
- the expected digest is the captured candidate's own inventory identity for
  that path, rechecked against the bytes;
- the preparation also records the size and the destination's prior state;
- afterwards the destination is read without following links: unchanged
  means not_performed, removed means absent, the qualified bytes mean
  present, other bytes mean digest_differs, and a non-regular file means
  destination_not_regular_file.

The caller always performs the action. Adapters are selected explicitly by
kind through the composition root (Ledger `action_adapter`), imported only
then, and called before any lock. Prepare, verify, observe, diagnose and
reconcile all go through the selected adapter, so readiness, reset, pin and
recovery contracts are shared.

tests/action_conformance.py is the reusable conformance harness, run for both
adapters. MANIFEST.in now includes tests/test_action_*.py, which had been
missing since 11.01, and the harness module. R06 gained a delivered
reference. Documented in doc/actions.md and doc/testing.md.

Evidence (recorded in the self-hosted store under task 11.05)

macos-host-a, CPython 3.14.5, Git 2.54.0.
- attempt-001 failed: my scratch expected-ID generator read only each class's
  own body, so the 14 inherited conformance tests were "unexpected". In the
  same run, the R06 reference named an inherited method the crosswalk cannot
  resolve; it now names a method defined in the class.
- attempt-002 failed on four "missing" IDs, from a class-name collision
  (`Processes`) in the improved generator, which now resolves bases in their
  own module first. All executed tests passed in both runs.
- attempt-003: `tools/run_checks.py` over test_action_conformance,
  test_action_reconcile, test_action_observation, test_action_preparation,
  test_action_states, test_domain_actions, test_cli_input, test_cli_envelopes,
  test_cli_inspection, test_cli_recording, test_cli_workspace,
  test_qualification_cases, test_bootstrap, test_architecture_requirements and
  the architecture command. It exited 0; all 160 expected methods passed (16
  new), none were missing or unexpected, and inputs and tracker files were
  unchanged. Report SHA-256:
  d76e1ae0a49021c5c3616a5993666007973d3e80d06766878501f318b72f4b2e.

Conformance rows, for both artifact.publish and git.commit:
- a correct outcome is diagnosed as ledger-pending, observed, finalized with
  the prepared links, and replayed;
- a mismatched outcome (wrong bytes or tree) is unqualified and
  unfinalizable;
- a failed publication is not_performed and unresolved, then resolved by a
  later success;
- a destination disturbed after success is ambiguous, with no "perform"
  advice, and is kept unresolved with the case open;
- a reset is reported by verify, and an observation after it is unqualified
  with reset;
- an adapter that raises (internal_error) and an adapter whose process dies
  (os._exit) both record nothing, and reconcile then finalizes;
- the adapter module is not loaded by `status`.

Artifact rows:
- the digest equals sha256 of the qualified file, with destination_before
  absent and the size;
- an early write makes verify report external_state_changed;
- a directory at the destination is unqualified;
- missing, escaping and relative-destination artifacts are refused.

`tools/check_architecture.py`, `tools/validate_bundle.py` and
`git diff --check` exited 0.

Limits

No hosted release integration, as scoped. Destinations are local files. Only
one platform was executed. No acceptance criterion was weakened.
<!-- /task-completion: 11.05 cycle=8e40e637d37e457f9b26e11891c72ec3 5dad096c04d0fa47bb27fe7a3059cf5876fde90a688099bf9861f00d2f9f9005 -->

<a id="todo-09-01"></a>
## 09.01 — Publish detached versioned Python API types and services

### Completion recorded 2026-10-05T01:25:14+00:00

Canonical task: [09.01](TASKS.md#todo-09-01). Recorded at HEAD `14a692bafa5f689ff1a1164b639a587f146782e5`.

<!-- task-completion: 09.01 cycle=36ed24befd7c49ab963b10d4c65a9923 732609457baa42314d692f5f3569e095a0029b7aeca0ca780de3c3e8d125703a -->
Implemented 09.01 — Publish detached versioned Python API types and services.

Implementation

`ledgislate.api.v1` (api/v1/ledger.py) adds:
- `Ledger.open(state_root)`;
- `cases()`;
- `qualification(id)` with `snapshot()`, `history()` and `evidence()`;
- evidence staging through `capture_message` and `capture_file`, returning
  an `EvidenceHandle`;
- `batch(request_id=, expected=)` with exact `reset` and `record`
  operations, `preview()` and `apply(expected_preview=)`.

Returned values (`Snapshot`, `GateSnapshot`, `ResultSnapshot`,
`CandidateHandle`, `EvidenceHandle`, `CaseSummary`, `Event`,
`Effect`, `Preview`, `Receipt`) are frozen, slotted dataclasses of
immutable values. The `Ledger` and `Qualification` handles refuse
assignment.

Reads assess readiness with current evidence availability and never write or
change the selection. A batch applies its operations in order inside one
publication, checking expected revisions and epochs. The preview fingerprint
covers the effects. An identical retry returns the original receipt, rebuilt
from recorded state, and another body with the same request ID conflicts.

The api.v1 exports also include the typed errors (Conflict, NotReady,
PendingRecovery, IntegrityFailure, StorageFailure).

Architecture: recorded D07. The api layer may import `wiring`, lazily
inside Ledger.open, extending your D06 composition-root choice; importing
the API still does no storage or Git work. The public report contract probe
was extended to the new export inventory, with a structural check that every
value type is frozen and slotted. Its check count went from 7 to 8, and the
foundations integration test was updated to match.

MANIFEST.in includes tests/test_api_*.py. R18 gained a delivered reference.
Documented in doc/api.md, doc/scripting.md, doc/decisions.md and
doc/testing.md.

Evidence (recorded in the self-hosted store under task 09.01)

macos-host-a, CPython 3.14.5, Git 2.54.0.
1. attempt-001 failed only on the foundations integration test pinning the
   probe's check count at 7.
2. attempt-002, after updating it: `tools/run_checks.py` over test_api_v1,
   test_bootstrap, test_foundations_integration, test_architecture_imports,
   test_architecture_requirements, test_action_conformance,
   test_cli_envelopes, test_cli_recording and the architecture command. It
   exited 0; all 113 expected methods passed (5 new), none were missing or
   unexpected, and inputs and tracker files were unchanged. Report SHA-256:
   462aaff6e4b38c8c1a561308242a114d510f28d4b05e5ca14d7a6ca50e640632.
3. installed-001, retained with the run: a wheel built offline (00.01 build
   environment) and installed with --no-index --no-deps into a fresh venv.
   Its package is byte-identical to src/ledgislate. Wheel SHA-256: d1aa0c7c36129254c780034def57d4cacda74f503135ce145b3c97b59beb96b6.
   test_api_v1 passed with LEDGISLATE_INSTALLED_PYTHON set, so the user
   script ran `python -I` against the installed package with no source
   path.

Rows:
- the user-written script, outside the checkout, from source and from the
  installed package: open, query, stage evidence, preview, apply a
  reset-and-record batch, then replay it (replayed, same fingerprint and
  effects);
- recursive witnesses over every nested value of cases, snapshots, history,
  evidence, handles, previews and receipts (no lists, dicts or sets; every
  field refuses assignment; every type exported); a frozen-assignment bypass
  that reaches only the caller's copy;
- all state-root file bytes unchanged after reads and previews, with the
  current selection unchanged;
- current versus historical results after a reset;
- a failing second operation leaves nothing published; stale revisions and
  epochs conflict; a fingerprint survives an unrelated change but conflicts
  after a concurrent reset of the same gate; a changed body with a reused ID
  conflicts;
- typed InvalidRequest errors for bad input.

`tools/check_architecture.py`, `tools/validate_bundle.py` and
`git diff --check` exited 0.

Limits

Batches support reset and record only; the language-neutral JSON protocol
and whole-request validation belong to 09.02 and 09.03. Only one platform was
executed. No acceptance criterion was weakened.
<!-- /task-completion: 09.01 cycle=36ed24befd7c49ab963b10d4c65a9923 732609457baa42314d692f5f3569e095a0029b7aeca0ca780de3c3e8d125703a -->

<a id="todo-09-02"></a>
## 09.02 — Define strict declarative batch requests and result receipts

### Completion recorded 2026-10-05T04:54:33+00:00

Canonical task: [09.02](TASKS.md#todo-09-02). Recorded at HEAD `f79a7698f3b93e05ce1dfb9d4271a53bc4bf37b2`.

<!-- task-completion: 09.02 cycle=22a8ecfa53764f2e967a1040d520775c e690653f65048d08e53ad4810dbbca8cb97e05c2f09bccbceb0b55d1f0d0b568 -->
Implemented 09.02 — Define strict declarative batch requests and result receipts.

Implementation

services/batches.py defines the schema-1 JSON request: `schema`,
`request_id`, `expected` (each affected qualification mapped to its inspected
revision) and an ordered, nonempty `operations` list of `reset` and `record`
operations. Parsing rejects:
- duplicate keys, unknown fields at every level and missing fields;
- other schema versions, invalid UTF-8 and lone surrogates;
- empty or missing operations;
- wildcard or `all` gates, and duplicate gates or captures within an
  operation;
- touched cases missing from `expected`, and unused `expected` entries.

Unicode is kept unnormalized. There is no field naming another state root,
so cross-root transactions cannot be expressed.

The same module holds the canonical body, the operation ID, the ordered
change (one publication or nothing), effect fingerprints, receipts rebuilt
from recorded state on replay, and preview/apply over the Ledger port.

CLI:
- `ledgislate apply --request FILE|-` with `--preview` and
  `--expected-preview`; the receipt has request_id, state, fingerprint and
  effects, and the envelope carries publication facts;
- `ledgislate request resolve --select all|not-ready|failed|missing|stale`
  resolves a selector read-only into an exact request to apply separately.

The Python `Batch` (09.01) now builds the same JSON, validates it through the
same parser, exposes `request()`, and delegates preview and apply to the
service, so a CLI request and an API batch are one operation. Two API
corrections came out of this:
- The builder no longer binds unnamed cases to whatever revision exists at
  apply time, which would have made retries depend on later state. As in the
  protocol, every touched case must be named.
- Incremental validation while building no longer rejects `expected`
  entries for cases the batch hasn't touched yet.

Supporting changes: completion metadata, help, capability lists and envelope
tests were updated. The bootstrap test's unimplemented-command example
changed from `apply` to `maintenance`. MANIFEST.in includes
tests/test_batch_*.py. R19 gained a delivered reference. Documented in
doc/scripting.md, doc/cli.md and doc/testing.md.

Evidence (recorded in the self-hosted store under task 09.02)

macos-host-a, CPython 3.14.5. attempt-001: `tools/run_checks.py` over
test_batch_requests, test_api_v1, test_cli_envelopes, test_cli_input,
test_bootstrap, test_foundations_integration,
test_architecture_requirements, test_action_conformance, test_cli_recording,
test_cli_analysis and the architecture command. It exited 0; all 110
expected methods passed (6 new), none were missing or unexpected, and inputs
and tracker files were unchanged. Report SHA-256:
b06aa0878d9f3e4cdaeff017ea46a88d8620dd4ad8c9ed48da1e26a6102eb581.

Rows:
- positive fixtures with Unicode actors, and composed versus decomposed
  request IDs kept distinct;
- 22 negative fixtures, with exact messages for schema 2 and empty
  operations;
- a two-case request (reset and pass with staged evidence on one case, a
  failure on another): previewed with no new generation, applied against its
  fingerprint, replayed with the identical receipt, replayed again through
  api.v1 with the same fingerprint; a changed body with the same ID
  conflicts;
- a failing later operation publishes nothing, and a stale revision
  conflicts;
- `request resolve --select missing` yields exact gates, epochs and revision
  without writing; its request applies (1->2); an empty resolution's request
  is refused as empty;
- a request applied through `python -m ledgislate apply --request -` from
  stdin.

`tools/check_architecture.py`, `tools/validate_bundle.py` and
`git diff --check` exited 0.

Limits

Operations are reset and record. Full whole-request validation (dependencies,
resulting readiness, evidence availability) is 09.03, and concurrent exact
retries are 09.04. Only one platform was executed. No acceptance criterion
was weakened.
<!-- /task-completion: 09.02 cycle=22a8ecfa53764f2e967a1040d520775c e690653f65048d08e53ad4810dbbca8cb97e05c2f09bccbceb0b55d1f0d0b568 -->

<a id="todo-09-03"></a>
## 09.03 — Validate complete proposals and stage evidence without long locks

### Completion recorded 2026-10-05T04:59:53+00:00

Canonical task: [09.03](TASKS.md#todo-09-03). Recorded at HEAD `8c36f01b459ad34a8390189c8377f3afa81d035c`.

<!-- task-completion: 09.03 cycle=e9a86192823241da9b268f0e57f309fe 48ebf5d44849db043e6ea9c4af92a8d7d1005e634fe197ac97f15f001fe66b2b -->
Implemented 09.03 — Validate complete proposals and stage evidence without long locks.

Implementation

services/batches.py now does the following:
- Record operations accept inline `{"file": ABS}` and `{"message": TEXT}`
  evidence besides staged captures.
- `preview` hashes inline inputs without managed writes and applies every
  operation to one in-memory proposed generation. It returns the effects
  (each record carries its evidence digests), a fingerprint over them, and
  every named case's resulting readiness.
- `apply` checks referenced captures (any unusable one rejects the whole
  request) and captures inline inputs before the publication lock. It holds
  the lock only for final validation (revisions, epochs, the reviewed
  fingerprint) and publication. Replays skip capture and rebuild digests from
  the recorded captures.

API: `Batch.record(files=, messages=)`, `Preview.readiness` (new frozen
`Readiness` export, added to the public report contract) and
`Ledger.stage(files=, messages=, ttl=)`.

CLI:
- `apply --preview` reports readiness;
- new `stage --file/--directory/--message [--ttl]` captures and pins
  evidence (a storage hold) for later requests.

Completion metadata, help, capability lists and the envelope test were
updated. Documented in doc/scripting.md, doc/cli.md and doc/testing.md.

Evidence (recorded in the self-hosted store under task 09.03)

macos-host-a, CPython 3.14.5. attempt-001: `tools/run_checks.py` over
test_batch_validation, test_batch_requests, test_api_v1, test_cli_envelopes,
test_cli_input, test_bootstrap, test_foundations_integration,
test_action_conformance, test_cli_recording, test_cli_analysis,
test_evidence_lifetimes and the architecture command. It exited 0; all 105
expected methods passed (7 new), none were missing or unexpected, and inputs
and tracker files were unchanged. Report SHA-256:
0704fc25b98b005868d38e1c35a97839aee61e7e52af1f3146135b493eca904d.

Rows:
- a reset-and-pass preview shows epoch 1, the report's sha256 and a
  resulting ready case, with no new objects; a reset-only preview shows
  test/unit not ready;
- report bytes edited after review make apply with the reviewed fingerprint
  conflict, with the revision unchanged; a fresh apply records the new
  digest; replaying the identical batch returns the same receipt, and a
  rebuilt batch with the same ID conflicts;
- nine operations followed by a stale-epoch tenth publish nothing (same
  revision, epoch and result count);
- a competing writer runs to completion inside input acquisition, unblocked
  (status 0), on another case and then on the same case; the request then
  publishes in the first case and conflicts in the second;
- a withdrawn staged capture rejects preview and apply;
- `stage` pins its captures (hold attachments verified) and a JSON request
  uses one;
- a preview is invalidated by another apply, so it reserves nothing.

`tools/check_architecture.py`, `tools/validate_bundle.py` and
`git diff --check` exited 0.

Limits

Inline directories must be staged first, because a directory's manifest
digest is computed only when it is captured. Unpublished captures are left
for reclamation. Only one platform was executed. No acceptance criterion was
weakened.
<!-- /task-completion: 09.03 cycle=e9a86192823241da9b268f0e57f309fe 48ebf5d44849db043e6ea9c4af92a8d7d1005e634fe197ac97f15f001fe66b2b -->

<a id="todo-07-04"></a>
## 07.04 — Compose resets with batches and enforce anti-laundering semantics

### Completion recorded 2026-10-05T05:03:25+00:00

Canonical task: [07.04](TASKS.md#todo-07-04). Recorded at HEAD `404ce9e4e613d11d51ed4ac8b8213627db9b5b66`.

<!-- task-completion: 07.04 cycle=6ea87b4bcb4a43158bca957aff228eb5 66542528c3462d99ce4e92fb1ec348e07b3a363b1d06083d8b3b51723ef98343 -->
Implemented 07.04 — Compose resets with batches and enforce anti-laundering semantics.

Implementation

The batch protocol (services/batches.py) applies resets and results in
written order inside one publication. A reset raises the named gates' epochs
for every later operation in the request, and previews list every epoch
change. Additions:
- a `finish` operation for existing tickets;
- an optional `import` (run, epoch) on `record`.

Three anti-laundering rules:
- A ticket issued for an older epoch cannot finish, whether the reset came
  earlier in the same request or was published concurrently; a fresh ticket
  is required.
- After a reset of a gate in the same request, no result may reuse evidence
  captures that backed that gate's pre-reset results, so a reset cannot
  relabel the old run as new.
- An imported run must claim the gate's current epoch at that point.

Replays rebuild finish effects like record effects. api.v1 gained
`Batch.finish(...)` and `record(imported_run=, imported_epoch=)`. Documented
in doc/reset.md (resets in batches), doc/scripting.md and doc/testing.md.
R11 gained a delivered reference.

Evidence (recorded in the self-hosted store under task 07.04)

macos-host-a, CPython 3.14.5. My first harness invocation named a
nonexistent module, so the harness never started; that empty run directory
was removed. attempt-001: `tools/run_checks.py` over test_reset_batches,
test_reset_epochs, test_reset_propagation, test_reset_proposals,
test_batch_validation, test_batch_requests, test_api_v1,
test_architecture_requirements, test_cli_envelopes, test_bootstrap and the
architecture command. It exited 0; all 90 expected methods passed (5 new),
none were missing or unexpected, and inputs and tracker files were
unchanged. Report SHA-256:
293029711301311c2a6bb24598067036f6b27771a097d2acb634a652dfb1ad0c.

Rows:
- a two-gate reset with fresh file evidence: the preview enumerates both
  0->1 changes, both results at epoch 1, and a ready case; the apply's
  receipt equals the preview;
- reset-then-record reusing the pre-reset capture is refused ("cannot
  relabel") in preview and apply with the revision unchanged; an import
  claiming epoch 0 after the reset is refused; re-attaching the same capture
  without a reset in the request is accepted;
- a ticket started before a reset is refused in the same request and after a
  concurrently published reset; a fresh ticket finishes at epoch 1 and the
  case is ready;
- a reset plus a record plus an unknown-ticket finish publishes nothing
  (same revision and epochs);
- a KeyboardInterrupt before publication leaves nothing; a crash at the
  transaction checkpoint, after the intent was durable, leaves nothing
  visible; retrying the identical request resumes once (epoch 1, ready, two
  unit results) and then replays with identical effects.

`tools/check_architecture.py`, `tools/validate_bundle.py` and
`git diff --check` exited 0.

Limits

The relabelling rule applies within one request, as scoped. Across requests,
re-attached evidence keeps its own manual-assertion provenance. Policy and
action integration is 07.05. Only one platform was executed. No acceptance
criterion was weakened.
<!-- /task-completion: 07.04 cycle=6ea87b4bcb4a43158bca957aff228eb5 66542528c3462d99ce4e92fb1ec348e07b3a363b1d06083d8b3b51723ef98343 -->

<a id="todo-07-05"></a>
## 07.05 — Integrate reset with policy revisions and action preparation

### Completion recorded 2026-10-05T05:07:47+00:00

Canonical task: [07.05](TASKS.md#todo-07-05). Recorded at HEAD `6099ec0eef028704cae99fd13ac1e1f4a755aafe`.

<!-- task-completion: 07.05 cycle=0a15327db58d48249c8e0981426627a3 3266f8917cb442d19bec6e09b0c3664a5bc716758ba9a267e3e12ca02e2e044f -->
Implemented 07.05 — Integrate reset with policy revisions and action preparation.

Implementation

`ledgislate policy refresh` runs the domain refresh (01.04) and
services.policy:
- `--dry-run` lists the change kind, added, removed and recertified gates,
  narrowings, and the expected revision and policy;
- applying requires `--expect-revision` and `--expect-policy`, and every
  narrowing named exactly with `--accept-narrowing KIND:SUBJECT`. A missing
  or extra acceptance conflicts.

The refreshed qualification is published through the case transaction.
Results under a changed contract stay recorded but become stale, and an
unconsumed preparation reports policy_changed.

`begin --successor-of QUAL` opens a new case in the same context that records
its origin. That is how a finalized qualification is challenged; a closed case
keeps refusing in-place resets and refreshes through the CLI and batches, and
its action uses are untouched.

Earlier tasks already supplied the remaining integration, which these tests
now exercise together:
- resets invalidate unconsumed preparations (11.02 problems);
- an observation after or overlapping a reset is observed-unqualified
  (11.03);
- finalization ordered before a later reset links the prepared results.

Completion metadata, help, capability lists and the envelope test were
updated. Documented in doc/reset.md, doc/cli.md and doc/testing.md. R16
gained a delivered reference.

Evidence (recorded in the self-hosted store under task 07.05)

macos-host-a, CPython 3.14.5, Git 2.54.0. attempt-001:
`tools/run_checks.py` over test_reset_actions, test_reset_batches,
test_reset_proposals, test_policy_revisions, test_action_observation,
test_action_preparation, test_action_reconcile, test_cli_envelopes,
test_cli_input, test_bootstrap, test_foundations_integration,
test_architecture_requirements and the architecture command. It exited 0;
all 144 expected methods passed (6 new), none were missing or unexpected,
and inputs and tracker files were unchanged. Report SHA-256:
42b88c41a6178a157db3ecf9e23d3c940c4df05155ec48ae9d7273d5d0fff172.

Rows, against a real repository:
- reset before prepare: preparation is not_ready; reset after prepare:
  verify reports reset, the later commit is observed-unqualified and
  unfinalizable, and HEAD keeps the commit;
- a reset published from inside the Git adapter's verification makes that
  observation unqualified with reset;
- reset after observation: finalization succeeds with the prepared links, an
  exact retry replays, and another request reports the original receipt;
- removing review/diff from the profile: the dry run names
  gate_removed:review/diff; applying with no acceptance or with the wrong one
  conflicts, applying without the expected values is invalid, and the exact
  acceptance applies; verify then reports policy_changed and check covers
  two gates;
- changing test/unit's acceptance prose: semantic, recertify test/unit, no
  narrowing, and test/unit becomes stale;
- after finalization, reset, policy refresh and a batch reset are refused;
  `begin --successor-of` records the origin and accepts a challenge reset,
  the finalized case stays closed_finalized, HEAD is unchanged, and a
  successor in another context is refused.

`tools/check_architecture.py`, `tools/validate_bundle.py` and
`git diff --check` exited 0.

Limits

Only one platform was executed. No acceptance criterion was weakened.
<!-- /task-completion: 07.05 cycle=0a15327db58d48249c8e0981426627a3 3266f8917cb442d19bec6e09b0c3664a5bc716758ba9a267e3e12ca02e2e044f -->

<a id="todo-g11-1"></a>
## G11.1 — Accept recoverable action finalization

### Completion recorded 2026-10-05T05:12:02+00:00

Canonical task: [G11.1](TASKS.md#todo-g11-1). Recorded at HEAD `2275f8ab9f67ab1e153dd8de5812b49d47ea6779`.

<!-- task-completion: G11.1 cycle=e0b42c29a2df42ffa4e5e5f0af2a5a4b 437de15675bdde139693e2ffb205326ffdae8fb128f3727f3ab455222577f33d -->
Accepted G11.1 — Accept recoverable action finalization.

Members 11.01–11.05 and the required 07.05 are complete, each with its own
recorded evidence. This gate adds tests/test_actions_gate.py and
doc/actions-gate.md, with shared process helpers in tests/gate_processes.py.
Every step runs as a real `python -m ledgislate` process outside the
repository and the state root. Faults are real process deaths (os._exit)
before or after a transaction, and a closed stdout pipe.

Real local artifact action:
- prepared against the qualified file; not_performed before the copy;
  ambiguous after a partial copy;
- after the copy is completed, the observing process dies before recording,
  and the diagnosis becomes external_succeeded_ledger_pending with "do not
  perform it again";
- reconciliation finalizes once, linking exactly the prepared results and
  releasing the pins; a second reconciliation changes nothing; `action uses`
  finds one use.

Git observation:
- the observing process dies after recording, giving diagnosis observed;
- finalize publishes with its stdout closed (exit 4, published), and the
  retry replays the same links;
- a late hook keeps the original judgment, and HEAD is untouched;
- in a successor case, a commit that is not the qualified tree is ambiguous,
  stays unresolved through reconciliation and cannot be finalized.

Evidence (recorded in the self-hosted store under task G11.1)

macos-host-a, CPython 3.14.5, Git 2.54.0.
- attempt-001 reported two "missing" IDs: my scratch expected-ID generator
  resolved the gate's `Processes` base to an unrelated class of that name.
  All 86 executed tests passed. The generator now resolves bases through
  each module's imports.
- attempt-002: `tools/run_checks.py` over test_actions_gate,
  test_action_states, test_action_preparation, test_action_observation,
  test_action_reconcile, test_action_conformance, test_reset_actions,
  test_domain_actions, test_cli_envelopes, test_qualification_gate and the
  architecture command. It exited 0; all 86 expected methods passed (2 new
  gate rows), none were missing or unexpected, and inputs and tracker files
  were unchanged. Report SHA-256:
  5dc740eddd09b8c4c6a724ea88fe8fc12f96a901e8356e5866104607430a63a8.

Reused focused evidence that still applies, re-executed in this run:
- the 11.01 transition model;
- 11.02 expiry, drift and pins;
- 11.03 verified observation and finalization;
- 11.04 kills around each step and competing reconciliation;
- the 11.05 conformance harness for both kinds, including adapter crashes;
- 07.05 resets and policy revisions meeting actions.

Unexecuted rows (not passes)

Only macOS was executed; nothing is inferred for other platforms. The gate
ran from source; the installed-package mode was exercised for the CLI in
G08.1 and the API in 09.01, not repeated here. No later sequence is claimed.
<!-- /task-completion: G11.1 cycle=e0b42c29a2df42ffa4e5e5f0af2a5a4b 437de15675bdde139693e2ffb205326ffdae8fb128f3727f3ab455222577f33d -->

<a id="todo-g07-1"></a>
## G07.1 — Accept manual reset and stale-result barriers

### Completion recorded 2026-10-05T05:14:13+00:00

Canonical task: [G07.1](TASKS.md#todo-g07-1). Recorded at HEAD `52fe31bd95df1fd13500d7f9114e1cc245a07a97`.

<!-- task-completion: G07.1 cycle=065b36d2a7204544bbd125e0e84e356c 8004cdea907c8436a72c3639f2a8932635e07bee96072fac73d949736525d950 -->
Accepted G07.1 — Accept manual reset and stale-result barriers.

Members 07.01–07.05 are complete, each with its own recorded evidence. This
gate adds tests/test_reset_gate.py and doc/reset-gate.md. Every step runs as
a real `python -m ledgislate` process against a real repository.

Rows:
- A unit reset is previewed (0->1) and applied against the preview's
  revision and policy. Its old pass stays in history as historical, and the
  other gates keep epoch 0.
- An all-gate reset is previewed with each gate's own change (unit 1->2,
  others 0->1) and applied atomically.
- A ticket started before that reset finishes with its pass recorded at
  epoch 0 and selected=false. Integration stays missing at epoch 1, and both
  of its results are historical.
- One JSON request resets the diff review (1->2) and records passes for all
  three gates with staged evidence. Its preview reports the epoch change and
  a ready case; it applies against the reviewed fingerprint, all gates end
  current at their new epochs, and a retry replays.
- An integration-only edit is explained by impact (unit retained,
  integration stale) and recorded by refresh. No epoch changes and no reset
  event appears: staleness is a separate operation.
- A reset published between a commit and its observation leaves the
  observation unqualified with reset. It cannot be finalized, and HEAD keeps
  the commit.

Evidence (recorded in the self-hosted store under task G07.1)

macos-host-a, CPython 3.14.5, Git 2.54.0. attempt-001:
`tools/run_checks.py` over test_reset_gate, test_reset_proposals,
test_reset_epochs, test_reset_propagation, test_reset_batches,
test_reset_actions, test_cli_analysis, test_batch_validation,
test_invalidation_refresh and the architecture command. It exited 0; all 53
expected methods passed (3 new gate rows), none were missing or unexpected,
and inputs and tracker files were unchanged. Report SHA-256:
af2d754e770f4c97cfd69fb0edbb5f961efeee88bb9cbdcd9d0baa1308815eeb.

While writing the gate I had first allowed the late-result row to accept
either a refusal or an unselected result. I checked the actual behavior
(recorded, unselected) and pinned the assertion to it before this run.

Focused evidence re-executed here, still applicable:
- reset proposals (07.01);
- epochs and late barriers (07.02);
- propagation (07.03);
- batch composition and anti-laundering (07.04);
- policy refresh, preparations and successors (07.05);
- CLI reset previews (08.03).

Unexecuted rows (not passes)

Only macOS, run from source; nothing is inferred for other platforms or the
installed mode. No later sequence is claimed.
<!-- /task-completion: G07.1 cycle=065b36d2a7204544bbd125e0e84e356c 8004cdea907c8436a72c3639f2a8932635e07bee96072fac73d949736525d950 -->

<a id="todo-09-04"></a>
## 09.04 — Implement granular revision checks and retry receipts for bulk changes

### Completion recorded 2026-10-07T16:57:59+00:00

Canonical task: [09.04](TASKS.md#todo-09-04). Recorded at HEAD `f4ac0f8a7b26faa89219d07a2ceb15cd0b717fa4`.

<!-- task-completion: 09.04 cycle=0710b950d05945ff9f0d5c4c881fe89a 4959e56d3eff4810f25f971100131aab29b60996a3b9fa363868ad16452d3e7e -->
Completion evidence for 09.04

Acceptance (task definition): met.

Shared domain/service implementation binds independent gate history/selection revisions and epochs, candidate/policy monotonic epochs, exact populations/targets and consumed read sets, while retaining conservative integer revisions. The focused suite passes all 74 cases, including actual process barriers for overlapping/disjoint batches, both reset/result orders, same/different-body races, killed output and competing recoverers. All 512 affected regressions pass, including all 30 real storage cases, and the architecture contracts pass. Each new batch stores one durable original receipt in its publication; exact retries bypass mutable inputs and changed bodies conflict, with published-chain orphan protection. Reproduced legacy ordering/policy-deleted evidence and removed-population conflicts are fixed, and the identical six-case command passes. The isolated installed run passes 69 cases with 89 runtime files byte-verified across source/sdist/wheel/installation. All baseline documents, instructions, ledgers and configuration are exact; six added files, no deletions. Every earlier failure has later passing evidence. No later consumer, sequence gate, platform qualification or whole-project completion is claimed.
<!-- /task-completion: 09.04 cycle=0710b950d05945ff9f0d5c4c881fe89a 4959e56d3eff4810f25f971100131aab29b60996a3b9fa363868ad16452d3e7e -->

<a id="todo-09-05"></a>
## 09.05 — Ship temporary Python and language-neutral bulk workflow examples

### Completion recorded 2026-10-07T23:09:53+00:00

Canonical task: [09.05](TASKS.md#todo-09-05). Recorded at HEAD `4612750747e701264837b594b0d14f19ebfae2ac`.

<!-- task-completion: 09.05 cycle=1fe83b9a15d94a57a3ac8d87dea98cf8 152a2b40da4e18a22cbfb26c1a39e07790e4ff6cf5157f403e9f69c9882dba83 -->
Completion evidence for 09.05

Acceptance (task definition): met.

All four shipped examples run as exact copied scripts outside the checkout against a non-editable installation built from a real extracted sdist. The example suite passes all 17 valid, stale, mixed-invalid and reset-racing scenarios, including original candidate/epoch binding, imported_report provenance, execution-only policy refusal, explicit dry-run fingerprints, read-only scoped reports and Python/Node shared publication. The affected shape/API/batch/reset/CLI/provenance regressions pass, and all 89 installed and wheel runtime files equal the final source. Architecture/structure checks and all protected baseline source bytes/modes are verified. Earlier failures are resolved by later passing runs without source changes. No later task or project completion is claimed.
<!-- /task-completion: 09.05 cycle=1fe83b9a15d94a57a3ac8d87dea98cf8 152a2b40da4e18a22cbfb26c1a39e07790e4ff6cf5157f403e9f69c9882dba83 -->

<a id="todo-09-06"></a>
## 09.06 — Qualify API and CLI semantic equivalence

### Completion recorded 2026-10-09T09:32:47+00:00

Canonical task: [09.06](TASKS.md#todo-09-06). Recorded at HEAD `710f44b4f1b014732fed497803a3355c37197339`.

<!-- task-completion: 09.06 cycle=b1f3d225c60041c89710f0a78d6b5c06 27f1b15ec4cf37a32fb250ae0cb6a27e3f968578651c67ce9de308c961525aa4 -->
Completion evidence for 09.06

Acceptance (task definition): met.

Identical reference-operation streams run through direct services, the public Python API and the JSON batch CLI with controlled IDs/clocks; exact identities, epochs, readiness, evidence provenance, reset propagation and recovery effects match, as do rejection categories and externally visible publication on write/flush/closed-pipe failures. All 333 source tests, the offline sdist/wheel/89-file installed identity checks, 15 exact installed equivalence/fault cases, 17 installed example cases, seven parent/API checks and the protected-source audit pass. All baseline protected bytes, including doc/api.md, are preserved. No required check is skipped.
<!-- /task-completion: 09.06 cycle=b1f3d225c60041c89710f0a78d6b5c06 27f1b15ec4cf37a32fb250ae0cb6a27e3f968578651c67ce9de308c961525aa4 -->

<a id="todo-g09-1"></a>
## G09.1 — Accept the first-class bulk scripting interface

### Completion recorded 2026-10-09T12:00:37+00:00

Canonical task: [G09.1](TASKS.md#todo-g09-1). Recorded at HEAD `9f2082d2dc2bbf5bcfbd0fa83c0644cf44dcc889`.

<!-- task-completion: G09.1 cycle=97c91c1b5d874be19d5487d287b894f9 8bf29e7265972a08723028f4980f67bf15914254a24f3dc5e71588aaa9b9fff6 -->
Completion evidence for G09.1

Acceptance (task definition): met.

An installed run independently verifies Python and JSON: one request imports 64 reports across two 32-gate qualifications in one publication, selective reset advances exact targets and stales consumers while preserving unrelated results/history, and an invalid tenth operation rejects after a valid nine-operation preview without partial publication. Exact candidate/policy/population/epoch/revision/evidence identities, read-only previews, changed-input refusal, provenance and original receipt replay are verified. All 285 affected source cases pass with complete accounting; 17 installed exact-example scenarios and 15 installed equivalence/fault cases pass, including Node; 5 API cases pass, including installed outside-checkout execution. The wheel is built from a real extracted sdist and all 89 runtime modules match the complete source. 09.01-09.06 are complete; tracker/docs/config remain unchanged. The Fish completion body was not run because Fish was not installed; it affects no requested acceptance criterion.
<!-- /task-completion: G09.1 cycle=97c91c1b5d874be19d5487d287b894f9 8bf29e7265972a08723028f4980f67bf15914254a24f3dc5e71588aaa9b9fff6 -->

<a id="todo-10-01"></a>
## 10.01 — Run explicit argv commands against captured candidates

### Completion recorded 2026-10-09T13:21:44+00:00

Canonical task: [10.01](TASKS.md#todo-10-01). Recorded at HEAD `48ae96ca2829ec617e3b38625361116a620bf651`.

<!-- task-completion: 10.01 cycle=1e616d3f60ff48c6947cbd9a4fe0fdd4 763458045f16404931f7ef756efb7519e6eb4abbee6350a5179d418e62c73856 -->
Completion evidence for 10.01

Acceptance (task definition): met.

The explicit ticket-bound runner, private materialization, literal argv/cwd and declared environment overlays are implemented, with every baseline protected/reference document unchanged. All 427 cases pass across six complete retained-input rows, with no skips, missing IDs or source/tracker drift. Partial-staging/private-snapshot/explicit-workspace, original checkout/index preservation, unrelated workspace refusal, inert status/check, publication/lock and retry witnesses pass. A real sdist-derived wheel matches 93 runtime modules and passes 29 execution plus 9 materialization tests outside the source tree. Baseline HEAD, all 333 baseline source leaves, 75 protected/configuration/reference files and exact modes are confirmed. Failed attempts are retained with later passing resolutions. Tasks 10.02–10.05 and the sequence/project remain separate.
<!-- /task-completion: 10.01 cycle=1e616d3f60ff48c6947cbd9a4fe0fdd4 763458045f16404931f7ef756efb7519e6eb4abbee6350a5179d418e62c73856 -->

<a id="todo-10-02"></a>
## 10.02 — Capture processes, output, cancellation and incomplete runs honestly

### Completion recorded 2026-10-09T18:16:02+00:00

Canonical task: [10.02](TASKS.md#todo-10-02). Recorded at HEAD `0655799224ed2edc7563223f37811a72ccecf80c`.

<!-- task-completion: 10.02 cycle=5e4ea82e89cb4ff29822802a353a490c baa806ea035e6dc1b8a51f7ee8457c84e7210dd284aaabd3e24db1a64a3534cb -->
Completion evidence for 10.02

Acceptance (task definition): met.

Implemented through FileLedger.run_candidate and shared domain/publication operations. Separate bounded binary stdout/stderr evidence, actual process start/end/exit/signal facts, cancellation, supported Linux group cleanup, descendants, closed/broken pipes and output exhaustion retain explicit incomplete/interrupted observations. Every run remains parent_only and never selects a qualifying gate result; writer locks do not span execution/output. Direct and frozen execution runs each pass all 89 expected cases, including real flood/hang/signal/descendant/EBADF/EPIPE/kernel ENOSPC scenarios and positive controls. Nine direct suites pass 610 tests; architecture checks and frozen 89-case accounting pass without skips, missing cases or drift. All canonical design documents, instructions, local configuration and 339 baseline source leaves are preserved; only 15 allowed leaves change or are added.
<!-- /task-completion: 10.02 cycle=5e4ea82e89cb4ff29822802a353a490c baa806ea035e6dc1b8a51f7ee8457c84e7210dd284aaabd3e24db1a64a3534cb -->

<a id="todo-22-01"></a>
## 22.01 — Record gate weights, preferably measured from Ledgislate-run executions

### Completion recorded 2026-10-14T02:34:13+00:00

Canonical task: [22.01](TASKS.md#todo-22-01). Recorded at HEAD `0cf0b29ea70bc627d7c762f4a1c601433530fc31`.

<!-- task-completion: 22.01 cycle=f3d81994ec4948f6bd4b1cc9a5149f6f da61dd7220bf836ce6d21c2e4c20036312694421e00c985445bd292921682880 -->
Completion evidence for 22.01

Acceptance (task definition): met.

43 weight plus 14 timing checks pass using real captured subprocesses and exact injected-clock observations. All 57 checks also pass against 96 byte-matched installed runtime modules and from a fresh complete source archive. They verify captured-only provenance and exact run references, latest-five successful-claim medians, exclusions for failed/interrupted/timed-out/incomplete/drifted runs, unknown versus zero, authored fallback/override, environment/matrix isolation, status/API explanations, and nonsemantic weight revisions preserving applicability/readiness/reset behavior. Full discovery passes every runnable check; only the native Fish/zsh completion bodies are skipped because those shells were not installed, unrelated to this task. Packaging, architecture, bundle, ownership and installed examples are checked. All 347 baseline leaves and protected files are preserved.
<!-- /task-completion: 22.01 cycle=f3d81994ec4948f6bd4b1cc9a5149f6f da61dd7220bf836ce6d21c2e4c20036312694421e00c985445bd292921682880 -->

<a id="todo-22-02"></a>
## 22.02 — Support policies with a maximum gate weight

### Completion recorded 2026-10-14T03:18:00+00:00

Canonical task: [22.02](TASKS.md#todo-22-02). Recorded at HEAD `2735a0019a1f9fd777a84f3dcca078031628cfaf`.

<!-- task-completion: 22.02 cycle=4932bc49bd734a5db5d2f5c819df71e3 256a7f17ad6548b15e07134eabf20c256c2cd678408f0d6a49a9e6d8a6299433 -->
Completion evidence for 22.02

Acceptance (task definition): met.

Implemented strict optional max_gate_weight_ms as an inclusive per-required-instance ceiling; full populations and unknown costs remain explicit. Resolution reports support, authoring/binding/capture/refresh refuse unsupported targets, case execution changes recompute diagnostics without changing readiness, and transaction-time refresh rechecks measurements. Explicit membership edits and exact removal/limit-relaxation scope decisions are previewed and receipted. On final source 0fa16528a55bcad569e7b14333a9dbf5f82b0ec8554bee4a55c9558cfccab922 all 998 affected cases in 65 modules pass with zero skips/failures, including 22 unit and 12 real-capture/CLI/API acceptance cases. Coverage includes below/equal/above, unknowns, median growth, full matrix/missing runtime instances, refresh with/without scope decisions, history, immutable reports and unchanged readiness. The sdist build verifies new source/tests/docs byte identity, and all 354 baseline leaves, protected bytes and modes and the complete 358-leaf source inventory are verified. Earlier errors are resolved by successful reruns.
<!-- /task-completion: 22.02 cycle=4932bc49bd734a5db5d2f5c819df71e3 256a7f17ad6548b15e07134eabf20c256c2cd678408f0d6a49a9e6d8a6299433 -->

<a id="todo-10-03"></a>
## 10.03 — Bind execution environment and non-file inputs

### Completion recorded 2026-10-14T09:26:43+00:00

Canonical task: [10.03](TASKS.md#todo-10-03). Recorded at HEAD `a9188c21a4a50b38f516383a953d8811001b31c1`.

<!-- task-completion: 10.03 cycle=fb58ba6b943641d093bb0e971bc7b05c 1817b1b484bbe536196d1cad9861d4150784bc50eff9d2e8cdc2b3b88f0af4e4 -->
Completion evidence for 10.03

Acceptance (task definition): met.

Complete task-10.03 implementation at exact payload 703b19ebf829c4361ac76e1dafe77d48418d5f1728d443d3e65d76cf7f0a59e5. Canonical declaration/observation separation, pre-persistence redaction/explicit launch whitelist, unknown dimensions, original-ticket manifests and shared full/indexed/cached projection/publication/refresh paths satisfy the selected scope. 28 task cases pass, and 998 cases pass in 79 affected modules, including all 131 execution and 28 task cases, without missing or skipped cases. Complete journal/case identities and unchanged inputs are independently verified. Architecture, whitespace, sdist-derived wheel bytes and offline install, 13 installed bootstrap cases, 28 installed task cases, the complete source inventory and 28 exact fresh-extraction cases are verified. Variable/toolchain/platform/runner/service/data changes invalidate environment-sensitive gates despite identical source; secret/missing facts stay unknown; drift classification remains distinct from environment equality. All failed attempts are retained and resolved by later passes. No later consumer, sequence gate or project-wide completion is claimed.
<!-- /task-completion: 10.03 cycle=fb58ba6b943641d093bb0e971bc7b05c 1817b1b484bbe536196d1cad9861d4150784bc50eff9d2e8cdc2b3b88f0af4e4 -->

<a id="todo-10-04"></a>
## 10.04 — Validate structured reports and required test-instance coverage

### Completion recorded 2026-10-14T10:25:30+00:00

Canonical task: [10.04](TASKS.md#todo-10-04). Recorded at HEAD `956d793baca64b7392bf4a3bb2f8a3a25f5a5c11`.

<!-- task-completion: 10.04 cycle=17b601723bea436ab60a048ae17487a2 69dff94e9ecfeda06c9c8cd812264b16af6045ab6506424850400888c22aabc3 -->
Completion evidence for 10.04

Acceptance (task definition): met.

Implemented the generic version-1 test-report/plan/policy contract, original ticket/run/candidate/input binding, strict shard manifest and coverage validation, imported provenance, owned-byte validation and shared durable publication/result/readiness enforcement. All 36 new focused cases pass; the final complete 118-module regression row executes and passes all 1598 expected cases with no skips, including installed consumer checks. Independent fixtures and real subprocess controls cover zero/duplicate/missing/failing/skipped cases, required rows, merged shards, stale/wrong bindings, corrupted/truncated reports, unsupported attachments, replay and publication races. A real sdist->wheel->noneditable install verifies all 102 runtime source files. Earlier failures are preserved and resolved.
<!-- /task-completion: 10.04 cycle=17b601723bea436ab60a048ae17487a2 69dff94e9ecfeda06c9c8cd812264b16af6045ab6506424850400888c22aabc3 -->

<a id="todo-10-05"></a>
## 10.05 — Expose captured execution workflows and explicit result selection

### Completion recorded 2026-10-14T16:46:27+00:00

Canonical task: [10.05](TASKS.md#todo-10-05). Recorded at HEAD `953d9d91801aca7752b5ec4cba06bca9b72c9a9f`.

<!-- task-completion: 10.05 cycle=25fc312b3ac344ed8b34e312fa922dfa 03900d8defe3024e722630a8265abbd2e940399c0a3875cf5f0efb8f97237a62 -->
Completion evidence for 10.05

Acceptance (task definition): met.

Met for the selected implementation member, not the execution sequence or project. 25 source leaves are modified and 8 added; all 367 baseline tracked leaves and protected bytes/modes are preserved. Run/import-report, ticket start/show, evaluation and explicit result-choice CLI/API adapters use shared domain/publication operations and stable schema-1 receipts. Observations, report validations, frozen-policy evaluations, results and choices remain distinct. Automatic clearance requires an explicit exit_zero or structured-report rule plus current original-ticket/epoch/input/readiness checks. Retained failures/interruption and reimported old successes cannot be laundered. The source run passes 176 outer execution-family entries, including 15 independent real-process public workflows; the installed run builds a wheel from a real extracted sdist, verifies installed runtime bytes and runs all 15 scenarios outside the checkout as an unprivileged user. These include a live late result and report after reset, independent integration-only source changes, report-negative controls, explicit selection, immutable receipts, exact retries, and no execution during inspection. Architecture, storage, CLI, catalogue, policy, qualification, evidence, invalidation, API, batch, bootstrap, domain, candidate, profile, graph, reset and gate-weight checks pass. The CLI has 52 successful cases and two supplementary shell-completion cases not run because Fish and zsh were not installed; they are not task acceptance omissions.
<!-- /task-completion: 10.05 cycle=25fc312b3ac344ed8b34e312fa922dfa 03900d8defe3024e722630a8265abbd2e940399c0a3875cf5f0efb8f97237a62 -->

<a id="todo-g10-1"></a>
## G10.1 — Accept explicit execution capture and complete-check policies

### Completion recorded 2026-10-14T20:24:10+00:00

Canonical task: [G10.1](TASKS.md#todo-g10-1). Recorded at HEAD `f37e49e74c7f3e6999fedb63e31ba93dd2b2006f`.

<!-- task-completion: G10.1 cycle=0bebe9bc11a845baa5ecbe8308a1aa43 54ecb9ff0f3352fd678be9b201c8fcd7a5083bb0de58cd0cdc5871c7054be34d -->
Completion evidence for G10.1

Acceptance (task definition): met for every runnable check.

G10.1 implementation and all runnable verification are delivered. 10.01–10.05 are complete; their integrated obligations are exercised without changing the ledger. Fifteen reviewed changes add public begin/refresh environment binding, exact source/installed gate accounting, negative controls and documentation. Source accounting covers 1,442 cases across 107 modules: 1,440 passed and two real shell-completion bodies were not run. Permission-sensitive assertions pass when run as an unprivileged user. Complete 22-case source and installed public rows, a separate fresh source-archive 22-case row, actual extracted-sdist wheel build/offline install/runtime identity checks, six completeness negative controls, architecture/bundle/whitespace and source-integrity checks pass. Exact candidate/environment provenance, weaker workspace assurance, complete report refusal and separate execution/evaluation/selection are evidenced.

Not verified here: test_cli_input.Completion.test_fish and test_zsh, and so a fully unskipped aggregate, because Fish and zsh were not installed in the verification environment. There is no unmet implementation criterion; run those two tests where the shells are available. No later platform/release gate or whole-project completion is inferred.
<!-- /task-completion: G10.1 cycle=0bebe9bc11a845baa5ecbe8308a1aa43 54ecb9ff0f3352fd678be9b201c8fcd7a5083bb0de58cd0cdc5871c7054be34d -->

<a id="todo-12-01"></a>
## 12.01 — Capture the effective commit invocation and supported modes

### Completion recorded 2026-10-14T22:54:34+00:00

Canonical task: [12.01](TASKS.md#todo-12-01). Recorded at HEAD `f8dce78dea50704780a2315ec98f1d543bd9d10c`.

<!-- task-completion: 12.01 cycle=e5ee996ccd464436bc9836b11b998787 e568c5a1e984a546981349d9261805762274c25e3e83f72e25578319b5eb94c8 -->
Completion evidence for 12.01

Acceptance (task definition): met.

Complete 12.01 implementation on payload 53f8324f7a2e31b7eebf7ec10e112e2a0e0278e00a45f014bdae23f4a01c3b3f. All 18 real-Git candidate and 11 public-action/CLI cases pass: staged, --all, positional paths, --only, --include and explicit alternate indexes; native tree/parent/inventory equivalence, partial staging, pathspec magic/quoting, executable modes/symlinks, supported/refused contexts, read-only source/index sentinels, exact invocation binding, retained blobs and atomic publication, recapture races, and actual hook mutation mismatch/no clearance consumption. All 29 cases are independently discovered and executed in source and in an offline sdist-built installed wheel, validating runtime identities and console import origins, with no focused skips. The affected candidate/action/CLI/execution/storage/domain/invalidation/qualification/reset/API/bootstrap and architecture regressions pass. An interrupted CLI run is resolved by its successful rerun. Optional zsh/fish completion bodies were not run because those shells were not installed; no selected implementation criterion remains unmet or unverified. Later wrapper/amend/final-metadata/sequence-gate/platform/whole-project completion is not claimed.
<!-- /task-completion: 12.01 cycle=e5ee996ccd464436bc9836b11b998787 e568c5a1e984a546981349d9261805762274c25e3e83f72e25578319b5eb94c8 -->

<a id="todo-22-03"></a>
## 22.03 — Surface gate-cost overruns in successful command responses

### Completion recorded 2026-10-17T23:55:52+00:00

Canonical task: [22.03](TASKS.md#todo-22-03). Recorded at HEAD `244489727151197643fa1bdffb61769335791116`.

<!-- task-completion: 22.03 cycle=a37d14b1d75f488289df76ffd29d12d2 215b3b138350ddc3fcc63ce15544cc4a0ef662277371f35bacb45f3fa98575b2 -->
22.03 — Surface gate-cost overruns in successful command responses

## Implementation

The CLI now reports weight-limit overruns in the response to the command that was just run.

- **Commands:** `run`, `import-report`, `result evaluate`, `result select` and `check` add two top-level result fields; `status` already had `weight_limit` and gains the second. Code: `cli/commands.py` `weight_fields`, `cli/execution.py` `_with_weights`.
  - `weight_limit`: the existing full-required-population `WeightLimitReport`. It ignores `--gate`, `--not-ready` and `--weight-environment` filters.
  - `latest_executions`: per checked gate, the newest timed run's `run_id`, `duration_ms` and `state`.
- **Domain and API:** new `domain/weights.latest_executions` and exported `LatestExecution`, with public `Qualification.latest_executions()`. API `weight_limit()` and `latest_executions()` return the same data as the CLI fields.
- **Response-time only:** the fields are derived from recorded policy and execution facts after publication. They are never stored in receipts. An exact retry replays the original receipt (`publication.state: replayed`) beside the current report, with no re-execution. Deriving them runs no command, materializes no candidate and creates no evidence.
- **Human-mode warning:** for status `exceeded`, one escaped stderr line follows stdout (`ledgislate: warning: weight_limit_exceeded: ...`). It names:
  - the qualification and profile;
  - each exceeded gate instance with its estimate in ms and the estimate's source (measured median with rule and sample count, or authored override/fallback);
  - the separate latest execution duration;
  - the ceiling in ms per instance.
  Unknown entries are listed as unknown, never exceeded. Equal/below, unlimited and unknown reports do not warn.
- **JSON mode:** the diagnostic is only inside the single envelope's result; successful stderr stays empty.
- **No effect on outcomes:** exit status, readiness, selection, applicability and epochs are unchanged. A timeout stays an interrupted, nonpassing exit-1 outcome. Writing the warning is best effort: a stderr failure leaves the exit status unchanged and re-executes nothing.
- **Docs:** `doc/weight-limits.md` has a new "Overruns in command responses" section. `doc/cli.md`, `doc/execution-workflows.md`, `doc/api.md` and `doc/testing.md` are updated. The `tools/architecture/reports.py` export inventory adds `LatestExecution`.
- **Tests:** new `tests/test_weight_limit_responses.py` (9 tests). It covers:
  - human run: one stderr advisory, stdout/exit unchanged, readiness separate;
  - immediate JSON run: structured diagnostic with empty stderr, consistent with status, check and API;
  - exact retry that does not execute again;
  - failing stderr;
  - timeout;
  - equal, below, unlimited and unknown estimates;
  - a slow individual run that does not move the median;
  - multiple exceeded gates and matrix cells;
  - authored override with a slow observed run;
  - display filters that cannot hide overruns;
  - terminal-control escaping.
  The 22.02 fixture `status()` now expects the human advisory.

## Checks actually run

These ran on the final source and test inputs; only docs were edited afterward.

**Linux** (execution capture requires Linux; on macOS it reports `unsupported_capability` by design). `linux-vm-a`: Ubuntu, Linux 6.8.0-134-generic aarch64, Python 3.12.3, git 2.43.0. Runs used a scratch copy of the working tree on HEAD 2444897.
- `python3 -B -m unittest discover -s tests -p "test_weight_limit*.py" -v`: 43 tests, OK.
- `python3 -B -m unittest discover -s tests -t tests`: 10 failures/errors. All 10 reproduce identically on a pristine `git archive HEAD` copy in the same VM:
  - architecture_links doc-copy fixture (README icon link);
  - bootstrap import probe;
  - 2x candidate_invocation (copy has no .git);
  - 2x foundations_integration;
  - 2x scripting_gate installed (`LEDGISLATE_INSTALLED_PYTHON` unset);
  - 2x scripting_installed.
  All other modules passed, including CLI, execution, API, scripting-equivalence and weight modules.

**macos-host-a**, run after the doc edits:
- `python3 -B tools/check_architecture.py`: ok.
- `python3 -B tools/validate_bundle.py`: ok.
- `git diff --check`: clean.
- test_bootstrap: 13 OK.
- test_architecture_*: 85 tests, 1 error (`test_actual_document_copy_rejects_broken_target`). The same error occurs on pristine HEAD; it predates this task and came with the 12.01 README icons.

## Limitations

- Installed-wheel scripting equivalence and release/platform rows were not run; this task does not require them.
- The parsers reject control characters in IDs, so escaping is tested on the advisory formatter directly.
- `import-report` and `result evaluate` use the same `_with_weights` path as `run`, but their responses are not separately exercised.
- No Ledgislate evidence-store record was made. The Queuetie notes a4e1af2d… and 0f0591ba… hold the command/outcome detail.
<!-- /task-completion: 22.03 cycle=a37d14b1d75f488289df76ffd29d12d2 215b3b138350ddc3fcc63ce15544cc4a0ef662277371f35bacb45f3fa98575b2 -->

<a id="todo-12-02"></a>
## 12.02 — Wrap Git commit with durable prepare and observation

### Completion recorded 2026-10-18T00:26:36+00:00

Canonical task: [12.02](TASKS.md#todo-12-02). Recorded at HEAD `c2752473b6d9845f9d328779e77757ca3e2f7f8d`.

<!-- task-completion: 12.02 cycle=22c4bd4e632b4f6087bdc28be6976fea e89e9cae3e7fe0c73307455921cde7d76c725bc050c37f347e2f79a194a68164 -->
12.02 — Wrap Git commit with durable prepare and observation

## Implementation

New command (src/ledgislate/cli/git.py):

    ledgislate git commit [--qualification Q] --repository ABS [--index ABS] [--action ID] [--request-id ID] [--ttl S] -- GIT-COMMIT-ARGS

It composes the shared action operations and the publication protocol. There is no separate wrapper ledger. Steps:

1. `action prepare` with new explicit `--commit-args`. The preparation binds exactly the argv that will run. Readiness, pins and the expected HEAD/ref are frozen. Not-ready or unsupported argv (for example `--amend`) refuses before Git.
2. A durable `launch` publication under the wrapper's request ID, before Git starts.
3. The real Git (the capture's recorded executable) runs with no ledger lock held. stdin and stderr are inherited; Git's stdout goes to stderr, so stdout carries only the machine receipt and real Git output is kept separate from it.
4. A durable `exit` publication with the exit status or signal. SIGINT/SIGTERM waits for Git to end.
5. Settle from the prepared ref:
   - commit present: `action observe` then `action finalize`; a mismatch stays observed-unqualified;
   - ref unchanged and Git failed: action `aborted` (`git-exit:N`), preparation cancelled, pins released, case open;
   - otherwise `pending` with a reason and any `ledger_error`; no final receipt, and the exact retry settles.
6. A `complete` receipt that replays exactly.

Behavior:
- One wrapper invocation = one action ID (derived from the request ID) = one receipt.
- Git never runs twice for a request.
- Hook handoff variables: LEDGISLATE_STATE_ROOT, _QUALIFICATION, _ACTION, _REQUEST_ID, _REPOSITORY and _WRAPPER_PID. A nested wrapper is refused (LEDGISLATE_GIT_WRAPPER).
- The receipt has separate `external_outcome` and `ledger_outcome`. Exit 0 means finalized; otherwise exit 1 with outcome `not_finalized`.

Also updated:
- CLI help, `git.commit` command id, completion metadata (including `--commit-args` on action prepare/verify);
- docs: new doc/commit-wrapper.md; updates to cli, actions, git-integration, commit-invocations, workflows, hooks, testing, index, README;
- MANIFEST.in and the R22 crosswalk (production status stays pending for G12.1);
- the command-inventory tests (bootstrap, cli_envelopes with a real `git.commit` row, cli_input completion).

## Required verification

tests/test_git_commit_wrapper.py has 13 tests. Every wrapper call is a separate real process around real Git with real hooks/editors. Rows:
- commit success with an exact replay that does not run Git;
- handoff variables and human-mode output separation;
- hook rejection (pre-commit exit 1), then a new request commits;
- editor failure (GIT_EDITOR=false);
- cancellation: an emptied message, and SIGINT to the wrapper during the editor;
- signing failure (commit.gpgSign with gpg.program=false);
- refusals before launch: not ready, --amend, nested wrapper;
- nested hook callbacks: pre-commit status read and a refused nested wrapper; post-commit `action observe` and `action finalize` converging with the wrapper's own settle (one record, one observation);
- crash-after-commit: post-commit `kill -9` of the wrapper; diagnose reports external_succeeded_ledger_pending; the exact retry finalizes; still 2 commits;
- crash before exit with no commit: pending, Git not rerun;
- Git success with a ledger write failure: the transactions dir is made read-only from post-commit; the receipt is pending with ledger_error; then explicit storage.recovery.recover and the exact retry finalize with no second commit.

## Checks actually run

These ran on the final inputs; src/ledgislate/cli/git.py and the test file have not changed since.

macos-host-a (git 2.54.0 /opt/homebrew/bin/git, Python 3.14.5):
- test_git_commit_wrapper: 13 OK.
- test_cli_input: 15 OK.
- test_bootstrap, test_action_reconcile, test_action_conformance, test_action_states, test_actions_gate, test_reset_actions, test_domain_actions: 70 OK.
- Earlier run of test_action_invocation/observation/preparation, test_cli_*, test_candidate_invocation: the only failures were the command-inventory expectations, since updated.
- test_cli_envelopes every_public: the git.commit subtest passes; run/result subtests fail on macOS by design (Linux-only execution capture).
- tools/check_architecture.py ok; git diff --check clean.

Linux, linux-vm-a (Ubuntu aarch64, Linux 6.8.0, Python 3.12.3, git 2.43.0), on a scratch copy of the working tree:
- Full discover: failures equal the known baseline (also failing on pristine HEAD, recorded in 22.03), plus bootstrap/envelope inventory tests that were then fixed.
- Rerun of test_bootstrap, test_cli_envelopes, test_cli_input, test_git_commit_wrapper and test_action_invocation on the final tree: 61 tests, 1 failure, the known baseline bootstrap import probe.

## Limitations

- Storage recovery has no CLI yet; the test uses the documented storage.recovery API.
- Capture-based `action verify` inside hooks refuses Git's ambient index override; pre-commit candidate checks are 14.02.
- Out of scope here: final message/author/signature qualification (12.03), amend/detached/unborn (12.04), the reset-race audit (12.05), hook installation (sequence 14), installed-wheel runs and G12.1.
- No Ledgislate evidence-store record was made. Queuetie notes ead1e77e… and 994f1745… hold the command and outcome detail.
<!-- /task-completion: 12.02 cycle=22c4bd4e632b4f6087bdc28be6976fea e89e9cae3e7fe0c73307455921cde7d76c725bc050c37f347e2f79a194a68164 -->

<a id="todo-12-03"></a>
## 12.03 — Verify produced trees, parents and final commit metadata

### Completion recorded 2026-10-18T00:53:45+00:00

Canonical task: [12.03](TASKS.md#todo-12-03). Recorded at HEAD `901265041331eee3d072555bd453fa06d0159498`.

<!-- task-completion: 12.03 cycle=b23d779747ba4ec5a882a30778e03261 82a55d8fc745c1e5eab806ae3ef47eae6870b898a123c39ec4b270cd5e081e9b -->
12.03 — Verify produced trees, parents and final commit metadata

## Implementation

- **Commit object inspection.** The git.commit verifier reads the actual object: algorithm-tagged ID, tree, parent vector and message bytes. Tree and parents are always compared with the prepared candidate. A correct tree with moved parents is observed-unqualified (`parents_differ`).
- **Claims.** A claim must be a hexadecimal object ID, abbreviated or tagged with the repository's object format. Revision expressions are refused. A claim with another format's tag, or naming a non-commit, is unresolved (`object_missing`).
- **Configured metadata obligations.** A gate binds the final message by naming input context `message`. Invocation capture collects every -m/--message value and adds context `message`: the sha256 of Git's default `whitespace` cleanup of those paragraphs. The value is present only when a message is given, so an editor-written message is unknown and a message gate refuses before Git, not at an early pre-commit assumption.
- **Comparison after the commit exists.** The adapter reports the actual message identity as Verification.metadata; it is not a stored result fact, so the result schema is unchanged. The shared domain functions `metadata_obligations`/`metadata_mismatches` run in observe, diagnose and reconcile (CLI `_bound`). They yield `message_differs` or `message_unbound`, which make the observation observed-unqualified. diagnose reports ambiguous rather than ledger-pending, and reconcile records without finalizing. No automatic reset/amend/revert is used.
- **Docs:** actions (new 12.03 section), commit-invocations, git-integration, commit-wrapper, rule-language, testing, README.

## Required verification

tests/test_git_commit_metadata.py has 11 tests using real Git, real hooks, the public CLI and wrapper processes. Rows:
- **altered messages:**
  - commit-msg hook appending a trailer: observed-unqualified `message_differs`, the commit is kept, the case stays open, epochs unchanged;
  - the same hook with no message gate: finalized;
  - a different -m than qualified: not_ready before Git;
  - an editor message: refresh shows review/diff `unknown` while content gates stay ready, and the wrapper refuses before Git;
  - a matching message finalizes, and the digest equals the native commit message;
- **parent movement:** branch advanced via commit-tree/update-ref with the index untouched; the native commit has the qualified tree but `parents_differ` only, and finalize is refused;
- **correct tree and parents, other message:** diagnose ambiguous with `message_differs`; reconcile observed-unqualified; case open;
- **index changed by another hook:** pre-commit rewrites and stages a file; wrapper reports observed-unqualified `tree_differs`;
- **empty commits:** `--allow-empty` qualified and finalized (tree == parent tree); a plain empty commit is refused by Git and recorded as an aborted action with no new commit;
- **commit object mismatch:** a tree ID is object_missing; a sha256 tag on a sha1 repo is object_missing; `HEAD` is invalid_request; a correct `sha1:` tag is observed;
- the message parser and cleanup oracle.

## Checks actually run (final inputs unchanged since)

- **macos-host-a** (git 2.54.0, Python 3.14.5): test_git_commit_metadata, test_git_commit_wrapper, test_action_invocation/observation/preparation/reconcile/conformance/states, test_actions_gate, test_reset_actions, test_domain_actions, test_candidate_invocation, test_cli_input and test_cli_recording ran 149 tests, OK. tools/check_architecture.py ok; git diff --check clean.
- **Linux**, linux-vm-a (Ubuntu aarch64, Python 3.12.3, git 2.43.0), scratch copy of the final tree: full discover failures equal exactly the 10 known baseline failures (also failing on pristine HEAD, recorded in 22.03/12.02). Nothing new; the metadata and wrapper modules passed.

## Limitations

- Author/committer/signature are not bindable metadata and are not qualified.
- The expected message assumes Git's default cleanup for -m; other cleanup configuration surfaces as a mismatch, not a guess.
- Amend/detached/unborn (12.04), the reset-race audit (12.05) and G12.1 remain separate.
- No evidence-store record was made; Queuetie note 3b60c5c1… holds the command and outcome detail.
<!-- /task-completion: 12.03 cycle=b23d779747ba4ec5a882a30778e03261 82a55d8fc745c1e5eab806ae3ef47eae6870b898a123c39ec4b270cd5e081e9b -->

<a id="todo-12-04"></a>
## 12.04 — Handle amend, detached and unborn commits without losing lineage

### Completion recorded 2026-10-18T01:18:55+00:00

Canonical task: [12.04](TASKS.md#todo-12-04). Recorded at HEAD `3467e55f89a92c48ec508b3825dd3c938040ba3c`.

<!-- task-completion: 12.04 cycle=3b7b55f41a224ac1b395ce161db9838c aad1991578c69766d955ed2a31ca0f888efe4531c4830529d9183226c64a8fa9 -->
12.04 — Handle amend, detached and unborn commits without losing lineage

## Implementation

- **Amend as a rewrite-related action.**
  - The invocation grammar accepts `--amend` (with `-m`, `--no-edit`, or an editor) and `--no-edit` (only with `--amend`). `--amend --only` without paths is the native message-only form.
  - Capture copies the replaced commit's parents and their root trees into the private repository and runs the private native `git commit --amend`. That gives the new tree and the parent vector (HEAD's own parents).
  - The candidate context binds the new tree, parents and message identity (from -m, from the replaced commit with --no-edit, absent for an editor) plus `amends=<replaced commit>`.
- **Initial commits.** `parents` is the explicit empty vector "" and the expected external state is head=none. The produced root commit must have no parents; no HEAD is fabricated. `--amend` on an unborn branch is refused at capture.
- **Detached commits.** The verifier inspects `HEAD` (before this the wrapper could not settle a detached commit). Result fact ref=`HEAD`; branches are untouched.
- **Mapping for the later rewrite subsystem.** `rewrite_of(record)` derives {operation: amend, old (frozen intent), new (verified result), source: verified_action, action, qualified}. It is exposed in action results and wrapper receipts. The action that produced the replaced commit keeps its case, records, action uses and exactly replayable receipt; the replaced object is not deleted.
- **Message-only amend reuse.** A refresh from `--amend -m A` to `--amend -m B` changes only the `message` context: content-scoped results remain current with the same selected result IDs, and a message-bound gate becomes stale. Cross-case or related-object reuse is explicitly left to 15.03.
- **Docs and tests.** Docs: actions (new 12.04 section), commit-invocations, git-integration, commit-wrapper, testing, README. Tests that used `--amend` as the unsupported example now use `--signoff`/`--no-edit`.

## Required verification

tests/test_git_commit_amend.py has 7 tests using real Git through the public wrapper:
- **first commit:** unborn repository; amend refused; finalized root commit with parents "" in context and result; head=none;
- **detached commit:** finalized; ref fact HEAD; main unchanged;
- **message-only amend:** content gates current and reused, review/diff stale, re-reviewed; finalized; rewrite old=WIP, new=HEAD; parents and tree preserved; commit count unchanged;
- **content-changing amend:** all gates stale, wrapper not_ready, requalified, finalized with new content;
- **--no-edit amend** binds the existing message; an **editor amend** has no message context, so the message gate is not ready;
- **identical-object amend:** pending, no rewrite claimed;
- **original/current receipt distinctions:** after amending a commit finalized by an earlier action, the earlier case and records are unchanged; its wrapper request replays the original receipt (commit X, rewrite null); diagnose says finalized with X; the new receipt maps X to X'; X still exists.

## Checks actually run (inputs unchanged since)

- **macos-host-a** (git 2.54.0, Python 3.14.5): test_git_commit_amend, test_git_commit_metadata, test_git_commit_wrapper, test_action_invocation/observation/preparation/reconcile/conformance/states, test_actions_gate, test_reset_actions, test_domain_actions, test_candidate_invocation, test_cli_input and test_cli_recording ran 156 tests, OK. The run also showed one loader error for a nonexistent module name passed on the command line; it is not a test. tools/check_architecture.py ok; git diff --check clean.
- **Linux**, linux-vm-a (Ubuntu aarch64, Python 3.12.3, git 2.43.0), scratch copy: full discover failures equal exactly the 10 known baseline failures (also failing on pristine HEAD); nothing new.

## Limitations

- Cross-case and related-object result reuse (15.03) is not done here.
- Rewrite mapping schemas and imports (15.01/15.02) are not done here.
- Author/signature metadata qualification, the reset-race audit (12.05) and G12.1 remain open.
- No evidence-store record was made; Queuetie note 92477d5f… holds the command and outcome detail.
<!-- /task-completion: 12.04 cycle=3b7b55f41a224ac1b395ce161db9838c aad1991578c69766d955ed2a31ca0f888efe4531c4830529d9183226c64a8fa9 -->

<a id="todo-12-05"></a>
## 12.05 — Qualify reset races and unsupported commit invocation paths

### Completion recorded 2026-10-18T01:37:53+00:00

Canonical task: [12.05](TASKS.md#todo-12-05). Recorded at HEAD `61d0cb389899a20947cbb223419c54d40948780f`.

<!-- task-completion: 12.05 cycle=0772aa01ad5d40698d2266f887f57b14 c86c42c845b69a49a4402a2c7163d4c8f9401197ce501a165307c61063b403d6 -->
12.05 — Qualify reset races and unsupported commit invocation paths

## Implementation (audit of the wrapper/ref/hook ordering boundary)

Fixes in src/ledgislate/cli/git.py:
- **Unverifiable modes refused before Git.** Cases whose profile action or candidate kind is not git.commit are refused before preparation. Previously the wrapper would prepare another action kind and still run `git commit`. Unsupported invocations, active merge/rebase state and ambient Git locations remain refused at capture.
- **Last check before every launch.** `action verify` now runs before every launch, not only on retries. A reset, policy change, moved ref or index/source drift since capture cancels the preparation and returns `not_launched` without running Git.
- **Truthful nonqualifying outcomes after Git.** If Git fails and the ref has nevertheless moved (a competing commit), the action records an unresolved observation (`git-exit:N`): external failed, ledger unresolved, reason `ref_moved_after_git_failure`, commit null. Previously the foreign commit was observed as this action's outcome.
- **Ordering witness.** After launch it is the shared observation transaction, which rechecks resets, selections and policy under the writer lock:
  - a reset not provably after a verified observation leaves the outcome observed-unqualified;
  - a verified observation recorded before a reset finalizes only its frozen prepared results, and the reset epoch and missing selection stand.

Capability matrix and coverage:
- `commit-modes --json` now includes `coverage`: only the wrapper and explicit action observe/reconcile account for commits; a native git commit elsewhere is never observed, inferred or qualified; no hooks are installed.
- It also includes a 16-row `matrix` of supported modes, refusals before Git and race outcomes.

Docs: commit-wrapper ("Races and coverage" section and failure-table rows), actions (12.05 section), git-integration, testing. The R23 requirements crosswalk now references the race tests.

## Required verification

tests/test_git_commit_races.py has 10 tests. Process barriers are real: a Git hook writes a ready file and waits for a release file while another process acts. Kills crash the wrapper process itself. Rows:
- **reset while Git runs:** observed-unqualified (`reset`); the unit epoch stays 1 with no selection; no action uses; the commit is retained;
- **reset after a crash before observation:** observed-unqualified; never finalized;
- **reset after a verified observation:** finalized with exactly the prepared results; the reset epoch and missing selection are preserved (not undone);
- **index drift after preparation:** deterministic interleave with the Git launch guarded; not_launched with candidate_changed; preparation cancelled;
- **competing commit during Git:** Git fails; unresolved; nothing attributed;
- **same request concurrently** (barrier around launch publication): Git runs once; the second call is pending; the first finalizes;
- **competing requests:** one finalizes; the other's Git fails, unresolved and not attributed;
- **negative controls:** a native commit outside the wrapper records nothing; refusals before Git for an artifact.publish profile, an active merge (MERGE_HEAD) and ambient GIT_DIR;
- **retained capability matrix** contents.

## Checks actually run (inputs unchanged since)

- **macos-host-a** (git 2.54.0, Python 3.14.5): test_git_commit_races (also with -W error::ResourceWarning), test_git_commit_amend/metadata/wrapper, test_action_invocation/observation/preparation/reconcile/conformance/states, test_actions_gate, test_reset_actions, test_domain_actions, test_candidate_invocation, test_cli_input and test_cli_recording ran 166 tests, OK. tools/check_architecture.py ok; git diff --check clean.
- **Linux**, linux-vm-a (Ubuntu aarch64, Python 3.12.3, git 2.43.0), full discover on a scratch copy: the 10 known baseline failures (also failing on pristine HEAD) plus one intermittent failure, test_candidate_workspace.FileSets.test_aba_change_between_passes_is_detected_by_change_time. That is a file-set ctime timing test this task does not touch; it passed 3/3 in isolation on both the current tree and the pristine HEAD copy. The race tests passed on Linux.

## Limitations

- A competing commit landing after this action's Git succeeded but before settlement is the commit the ref names. It cannot match the prepared tree and parents, so it is recorded non-qualifying, never finalized.
- Cooperative hook installation (sequence 14) and the sequence gate G12.1 remain separate.
- No evidence-store record was made; Queuetie note bcc12d82… holds the command and outcome detail.
<!-- /task-completion: 12.05 cycle=0772aa01ad5d40698d2266f887f57b14 c86c42c845b69a49a4402a2c7163d4c8f9401197ce501a165307c61063b403d6 -->

<a id="todo-g12-1"></a>
## G12.1 — Accept qualified commit and amend workflows

### Completion recorded 2026-10-18T02:24:46+00:00

Canonical task: [G12.1](TASKS.md#todo-g12-1). Recorded at HEAD `88b47a0fe17c520766e605a600854a4a7a7a0e2e`.

<!-- task-completion: G12.1 cycle=494e4e6d4a7746e3b98cd68d42493729 531d5511554939a952e3d5f1fb68a6666bb8cc0abb105bf114e4aaa97fc8b6c7 -->
G12.1 — Accept qualified commit and amend workflows

## Members

12.01, 12.02, 12.03, 12.04 and 12.05 are all complete in native status; their completion cycles are preserved.

## Integrated gate implementation

- **tests/test_commit_gate.py** (public boundary: real CLI and wrapper processes, real Git):
  - **Every claimed commit mode:** staged, all, paths, only, include, explicit alternate index, first commit, detached HEAD and --amend, each with partial staging. Each is qualified and committed by the wrapper and produces a finalized receipt. Its tree and parent vector equal an independent native `git commit` of an exact repository copy, and its action uses equal the selected results.
  - **Sequence:**
    1. an unready case is refused before Git;
    2. a stale candidate cannot consume clearance;
    3. a crash after Git followed by a reset leaves the commit observed-unqualified with no consumption;
    4. a successor's message-only amend finalizes with its rewrite mapping;
    5. the original request replays its original receipt.
- **tools/run_commit_gate_checks.py.** Runs test_commit_gate and every member's focused modules: test_candidate_invocation, test_action_invocation, test_git_commit_wrapper, test_git_commit_metadata, test_git_commit_amend and test_git_commit_races.
  - It runs them from the tested source, then from a wheel built from the actual extracted sdist and installed offline (`--no-index --no-deps`) into a fresh venv outside every source tree.
  - It verifies installed runtime identity, refuses inputs changed mid-run, and records the exact Git executable/version, commands, logs, digests and AST test inventories.
  - The 12.01 runner was refactored into this shared `check()` with its defaults unchanged.
- **Docs:** doc/commit-gate.md, plus index and testing entries; MANIFEST entries.
- **Defect exposed and fixed.** test_candidate_invocation assumed native `git commit --include <untracked>` always refuses; git 2.43.0 accepts it, and capture follows native Git. The test now uses native Git on an exact copy as the oracle in both branches. (Earlier notes attributed these two Linux failures to a non-checkout copy; that was wrong and is corrected here.)
- **Test portability.** Wrapper/race tests now start child processes with the runtime actually imported, which the installed run requires.

## Gate runs (retained attempts in ~/.local/state/ledgislate/self, task G12.1)

| Attempt | Platform | Outcome | Capture |
| --- | --- | --- | --- |
| mac-attempt-001 | macOS | failed: default Python had no setuptools>=77 | cap_f9f9fa6d983b89d1e586dcf03276788b |
| linux-attempt-001 | Linux | failed: the two Git-version-dependent assertions on git 2.43.0 | cap_df8e1fbf802182d49e327871279b5e96 |
| mac-attempt-002 | macOS | all steps passed, rejected because a required test input changed mid-run | cap_72c27688cca72a20f00308fff9c68f96 |
| mac-attempt-003 | macOS | **passed** | cap_4d90c1bf16a1717bffffac578ea53e16 |
| linux-attempt-002 | Linux | **passed** | cap_f7e0347c7be47d7cdb3470a9f60eaac0 |

Passing attempts:
- **mac-attempt-003:** macos-host-a, git 2.54.0 (/opt/homebrew/Cellar/git/2.54.0/bin/git), Python 3.14.5. Source tests 72/72 and installed 72/72; 0 failures, errors or skips. runtime_manifest_sha256 938a34603789c9a9654f7ca183f37e4980ca8e49219e76cd234284044f0e79d3.
- **linux-attempt-002:** linux-vm-b, Linux 6.8.0 aarch64, glibc 2.39, git 2.43.0 (/usr/bin/git), Python 3.12.3. Source 72/72 and installed 72/72; 0 failures, errors or skips. Same runtime manifest digest.

Build tool: both used a scratch venv with setuptools 84.0.0 installed offline from a locally cached wheel (sha256 51a52592b3b99e102b609654876bd65f19f999935166d1352678931132b0c670); no network was used.

## Affected regressions

- Full discover on linux-vm-a (Ubuntu aarch64, git 2.43.0) of the final tree: 8 failures. All are outside the commit sequence and present on pristine HEAD: the README-icon link fixture, the bootstrap import probe, 2 foundations integration tests, and 4 installed-scripting tests that need LEDGISLATE_INSTALLED_PYTHON.
- tools/check_architecture.py ok; tools/validate_bundle.py ok; git diff --check clean.

## Limitations and unexecuted rows

- Only the two recorded platform/Git combinations were executed; no other platform or Git version is inferred, and release platform rows remain sequence 20.
- Not part of this gate: hook installation (14), rewrite import/reuse (15), author/signature qualification and Linux-only execution capture.
- The 12.01 runner's default-module path was not re-executed on its own; it shares `check()`, which both gate runs exercised.
- Detail: Queuetie note c1340f59….
<!-- /task-completion: G12.1 cycle=494e4e6d4a7746e3b98cd68d42493729 531d5511554939a952e3d5f1fb68a6666bb8cc0abb105bf114e4aaa97fc8b6c7 -->

<a id="todo-13-01"></a>
## 13.01 — Create branch and destination-bound integration cases

### Completion recorded 2026-10-18T02:54:39+00:00

Canonical task: [13.01](TASKS.md#todo-13-01). Recorded at HEAD `96dafeee88d3b1a2613017b29c8b9d8fb98b3c7c`.

<!-- task-completion: 13.01 cycle=f1a456e6f0a7453ebb37949c8c483073 65138cc4ea036f2c8d402224a0f0c54d530a524167ab8d70ffb3dc3a5a83262c -->
13.01 — Create branch and destination-bound integration cases

## Implementation

**Label-independent identity.** The git.integration adapter is now version 2.
- A branch candidate's context is source_tip and tree.
- An integration candidate's context is mode, strategy_options, source and destination tips, every merge base, result_tree and result_parents.
- Ref names are provenance labels only.
- Strategy options use a closed `-X` grammar passed to `merge-tree`. renormalize, subtree and unknown options are refused, and options with fast-forward are refused.

**Cases.**
- `begin --branch REF` or `begin --integrate SOURCE --into DESTINATION [--mode merge|squash|fast-forward] [--strategy-option X]` opens a branch or integration case through the composition-root capture.
- These cases are never the worktree's selected commit case.
- `refresh` and `impact` re-find the subject through the recorded labels, mode and options unless new ones are given; a renamed or deleted label must be named explicitly.

**Explicit source-evidence links.**
- New domain/links.py (ResultLink, link_result) and `link --qualification TARGET --from SOURCE --gate G`.
- The source's currently clearing pass is recorded in the target with its original candidate, projection, contract, evidence and provenance, plus a durable link record (history kind `link`).
- A link is refused unless:
  - the result is current at the source;
  - the contracts are equal;
  - the result consumed nothing from its own case;
  - the target gate epoch is 0 (old evidence cannot clear a reset epoch);
  - the link is current for the target's own projection.
- Applicability afterwards is the ordinary projection comparison.

**Storage and inventories.** Case.links is persisted through the codec allowlist and storage encoder (written only when non-empty, so earlier projections keep their bytes). This fixes a defect found by the focused test: the encoder had dropped the new field. Completion metadata, help, the ledger port and the bootstrap/envelope command inventories are updated; the envelope test exercises a real `link`.

**Docs.** integration-candidates (13.01 section), cli, workflows, git-integration, testing. The R05 crosswalk references the new tests; MANIFEST updated.

## Required verification

tests/test_integration_cases.py (6 tests, real Git):
- **Branch rename/delete.** A rename leaves content, context, gates and candidates unchanged, and refreshing with the new name records nothing. A deleted label must be named explicitly, while the case and its results stay intact.
- **Tip movement.** Changes source_tip and stales test/unit.
- **Integration-bound gate on a branch case.** A pass recorded there is never current (applicability unknown).
- **Integration binding.** Exact tips, merge bases, mode and strategy options; squash and merge differ in parents; invalid options and an impossible fast-forward are refused.
- **Source-only evidence reuse.**
  - Nothing flows across by itself.
  - test/unit is linked current with its original result, candidate and provenance, and an exact replay changes nothing.
  - Whole-candidate review is refused because the destination changed the result tree.
  - The integration-bound gate is refused, so source branch checks alone never qualify the integration case; it becomes ready only after its own bound gate passes.
  - The history shows the link.
- **Target advancement.**
  - A docs change on the destination stales review/diff and the bound gate, while the linked unit result stays current.
  - A unit-test change on the destination stales the linked unit result.
- **Reset gate.** A link into a reset gate is refused.
- **Distinct worktrees.** Both produce an identical subject and content in different case contexts; integration capture does not move the worktree's HEAD, index or status.

## Checks actually run (inputs unchanged since)

- **macos-host-a** (git 2.54.0, Python 3.14.5): test_integration_cases, test_candidate_integration, test_cli_input, test_bootstrap, test_cli_inspection, test_cli_recording, test_cli_analysis, test_action_invocation, test_git_commit_wrapper and test_domain_replay ran 91 tests, OK. Two loader errors came only from nonexistent module names passed on the command line. tools/check_architecture.py ok; git diff --check clean.
- **Linux**, linux-vm-a (Ubuntu aarch64, Python 3.12.3, git 2.43.0), full discover on a scratch copy of the final tree: exactly the 8 known baseline failures, all present on pristine HEAD and outside this change (README-icon link fixture, bootstrap import probe, 2 foundations integration, 4 installed-scripting tests needing LEDGISLATE_INSTALLED_PYTHON). Nothing new; the envelope test including `link` passed.

## Limitations

- Merge-result testing and merge actions/wrappers, conflict-resolution commits, ff/squash action outcomes and requalification explanations belong to 13.02–13.05 and G13.1.
- No platform claims beyond the runs above.
- No evidence-store record; Queuetie note 44bfc7f6… holds the detail.
<!-- /task-completion: 13.01 cycle=f1a456e6f0a7453ebb37949c8c483073 65138cc4ea036f2c8d402224a0f0c54d530a524167ab8d70ffb3dc3a5a83262c -->

<a id="todo-13-02"></a>
## 13.02 — Capture and test proposed merge results without mutating the checkout

### Completion recorded 2026-10-18T03:14:54+00:00

Canonical task: [13.02](TASKS.md#todo-13-02). Recorded at HEAD `6b1d897d575112b0580b94838adfc6ee91a9d98d`.

<!-- task-completion: 13.02 cycle=0ee3c5a9048d4421adcd4b6c784e0425 8649b124a84109b79ea9bfe8cc1a28f8230d8936e4bcba4a2ca89b390eecb7b9 -->
13.02 — Capture and test proposed merge results without mutating the checkout

## Implementation

The git.integration adapter is now version 3.

- **Supported construction path with explicit strategy/config inputs.** `git merge-tree --write-tree` runs with system and global config disabled and replacement objects off. All result-affecting merge settings are fixed and recorded in context `merge_config`: diff.renames=true, merge.conflictStyle=merge, merge.directoryRenames=conflict, merge.renameLimit=7000, merge.renames=true, merge.renormalize=false. Ambient repository config therefore cannot change a proposed result.
- **Explicit failures** (nothing is fetched and no conflict is resolved):
  - a repository with custom merge.*.driver programs is refused;
  - multiple merge bases are refused unless `--merge-base` names one of them (recorded as `merge_base` and reused by refresh);
  - merge-tree failures (missing objects, an old Git, an inapplicable option) are unsupported_capability with Git's detail;
  - the strategy-option grammar is closed (13.01).
- **The tested candidate is the actual proposed tree.** Durable capture of a complete branch or integration result retains every blob (Git identity verified) as `owned_git_blobs`, which generation publication references.
  - GIT_BLOB_KINDS extends retained-blob validation and materialization to git.branch and git.integration (both identities, attribute check).
  - Materialization and private `run` therefore rebuild exactly the proposed tree without the source checkout; the receipt is the manifest.
  - `impact` and `action verify` capture without retention.
- **Conflicts** stay incomplete candidates: nothing is retained, materialization refuses, gate projections are incomplete, and the checkout gets no MERGE_HEAD or changes. Resolution capture is 13.03.
- **CLI, docs and tests:** `--merge-base`; docs in integration-candidates (13.02 section), materialization, testing, cli; R05 crosswalk; MANIFEST. The 03.07 criss-cross test was updated for the explicit-base rule.

## Required verification

tests/test_integration_results.py has 8 tests. A native `git merge` in a separate clone with the same settings is the independent oracle.
- **Clean merge.**
  - The result tree equals the native merge; owned blobs cover the inventory.
  - Materialized from retained blobs with the source repository moved away, the files and receipt SHA-256 manifest equal the native checkout.
  - The source work tree, index, refs, HEAD and status are untouched.
- **Conflicted merge.** The candidate is incomplete and names the conflicted path; it is never materialized or retained, a recorded pass stays `unknown` and not ready, and no merge state is written.
- **Changed strategies.** -X ours and -X theirs each equal native, and they differ in content and identity.
- **Explicit config.** Ambient merge.renames/directoryRenames give identical content and context; a custom driver is refused.
- **Missing objects.** A deleted loose blob fails explicitly, naming the blob, and nothing is published.
- **Multiple bases.** Criss-cross history is refused without --merge-base; an explicit base is recorded and kept by refresh.
- **Target drift with manifest verification.** The manifest of the refreshed candidate differs exactly in the drifted file, and the old candidate still materializes identically.
- **Private run (Linux).** A test executes inside the proposed tree and sees the merged files.

## Checks actually run (inputs unchanged since)

- **macos-host-a** (git 2.54.0, Python 3.14.5): test_integration_results, test_integration_cases, test_candidate_integration, test_candidate_materialize, test_cli_input, test_bootstrap, test_action_invocation, test_candidate_invocation and test_git_commit_wrapper ran 102 tests. 101 passed; the 1 failure is the private-run row, because execution capture is Linux-only by design. tools/check_architecture.py ok; git diff --check clean.
- **Linux**, linux-vm-a (Ubuntu aarch64, Python 3.12.3, git 2.43.0), scratch copy of the final tree:
  - test_integration_results, test_integration_cases, test_candidate_integration and test_candidate_materialize ran 32 tests, OK, including the private-run row;
  - full discover: exactly the 8 known baseline failures (README-icon link fixture, bootstrap import probe, 2 foundations, 4 installed-scripting needing LEDGISLATE_INSTALLED_PYTHON); nothing new.

## Limitations

- Conflict-resolution capture and merge action wrapping (13.03), ff/squash outcomes (13.04), requalification explanations (13.05) and G13.1 remain.
- The private-run row is verified on Linux only.
- No evidence-store record; Queuetie note fadcb11b… holds the detail.
<!-- /task-completion: 13.02 cycle=0ee3c5a9048d4421adcd4b6c784e0425 8649b124a84109b79ea9bfe8cc1a28f8230d8936e4bcba4a2ca89b390eecb7b9 -->

<a id="todo-13-03"></a>
## 13.03 — Wrap merge commits and resumed conflict-resolution commits

### Completion recorded 2026-10-18T03:42:37+00:00

Canonical task: [13.03](TASKS.md#todo-13-03). Recorded at HEAD `37decb39495a749997ad25c022ad54fb04d9faa7`.

<!-- task-completion: 13.03 cycle=0d6d8cccdd24470a916a47ff591b41de b478a173bb3aabdb5924ecb5b0ddfa05ff9b8522b5fe17e6383ff9578c8bbdf6 -->
13.03 — Wrap merge commits and resumed conflict-resolution commits

## Implementation

One action identity is carried through merge preparation, conflict resolution, requalification and final commit observation.

- **Command.** New `ledgislate git merge` (src/ledgislate/cli/merge.py) for git.integration cases in merge mode with profile action git.merge. It is built on the commit wrapper's durable launch/exit/complete phases: Git runs at most once per request ID and no lock is held around Git. The base _Wrapper gained small hooks for this.
- **Clean, ready start.** The wrapper prepares `git.merge` and runs `git merge --no-ff` of the exact source tip, with the candidate's explicit merge config (-c) and strategy options (-X). It finalizes only a commit whose tree is the qualified result and whose parents are exactly the destination and source tips (new adapters/git/merge_action.py, plus a RESULT_FACTS entry).
- **--no-commit as an intermediate state** (also used for conflicted candidates):
  - a durable MergeHandoff (new domain/handoffs.py; Case.handoffs, codec, storage, history `merge_handoff`) is published before Git runs;
  - then `git merge --no-commit` runs and the receipt is `handed_off` (exit 1, not_finalized);
  - nothing is prepared or consumed, and the case stays open.
- **Conflict resolution and requalification.** `refresh --resolution` captures the staged tree from an index copy (no unmerged entries; the repository must still be stopped in the captured merge) as a complete candidate with resolution=index and retained blobs. Resolution edits change projections, so affected checks become stale and must be requalified.
- **Resume.** `--continue --action A` refuses before Git unless:
  - the handoff is in progress;
  - the repository is still stopped in exactly that merge;
  - no conflicts remain;
  - a resolution was captured when needed;
  - the staged index equals the qualified result;
  - the case is ready.
  It then prepares A once (reused by later continues), runs `git commit --no-edit`, and finalizes after exact verification; the handoff becomes completed. A failed commit keeps the merge stopped and the action usable.
- **Abort.** `--abort --action A` runs `git merge --abort`, verifies the destination is restored, records the handoff aborted and cancels any preparation.
- **Matching only.** A later commit that is not the matching merge (wrong parents) is observed-unqualified and cannot finalize. An explicitly chosen merge base is refused before Git, because `git merge` cannot use one.
- **Layering.** Wiring exposes merge_state, index_tree and merge_config, so the CLI reaches the adapters only through it (a cli→adapters edge flagged by check_architecture was fixed).
- **Docs.** New doc/merge-wrapper.md (indexed); actions, git-integration, integration-candidates, cli, workflows, testing; R25 crosswalk; MANIFEST; completion/help.

## Required verification

tests/test_merge_wrapper.py has 9 tests. Every wrapper call is a separate process running real Git.
- **Clean merge.** Parents are [main, feature] and the tree is the qualified result; the case is closed_finalized; an exact replay runs no Git.
- **--no-commit.** The receipt is handed_off with MERGE_HEAD set, the handoff in progress, no preparation and the case open. `--continue` with the same action ID finalizes and the handoff completes.
- **Conflict-resolution edit invalidates affected checks.** Continue is refused while the index differs. `refresh --resolution` stales test/unit, review/diff and test/integration; the case is not_ready until requalified, then finalizes with the edit.
- **Conflicts and resolution.**
  - The start hands off listing src/app.py.
  - Continue is refused while conflicts are unresolved, and again while the resolution is uncaptured.
  - Once the resolution is captured and requalified, the same action finalizes and history shows the handoff completed.
- **Abort.** MERGE_HEAD is removed, status is clean, the handoff is aborted, the case stays open, and a new merge can start.
- **Unrelated subsequent commit.**
  - A rejected continue keeps the handoff in progress.
  - The merge is then aborted natively and an unrelated commit is made; `--continue` refuses.
  - Observing the unrelated commit for the action gives observed-unqualified (parents_differ), finalize is refused, and the case stays open.
- **Interrupted handoff.** The wrapper is killed from post-commit (continue) and from post-merge (clean start). Each exact retry finalizes once without running Git again.
- **Refusals before Git.** A wrong branch checked out, and a git.commit profile.

## Checks actually run (inputs unchanged since)

- **macos-host-a** (git 2.54.0, Python 3.14.5): test_merge_wrapper, test_integration_results, test_integration_cases, test_candidate_integration, test_git_commit_wrapper/races/amend, test_action_invocation/observation/reconcile/conformance, test_cli_input and test_bootstrap ran 132 tests, 131 OK. The one failure is the 13.02 private-run row, which requires Linux execution capture (by design). check_architecture ok; git diff --check clean.
- **Linux**, linux-vm-a (Ubuntu aarch64, Python 3.12.3, git 2.43.0), full discover of the final tree: exactly the 8 known baseline failures, all pre-existing and outside this change. The merge wrapper and every other module passed.

## Limitations

- Completing a stopped merge with a native `git commit` outside the wrapper is not observed automatically; the action is prepared and finalized through `--continue`.
- Fast-forward/squash outcomes (13.04), requalification explanations (13.05) and G13.1 remain.
- No evidence-store record; Queuetie note e0b41de8… holds the detail.
<!-- /task-completion: 13.03 cycle=0d6d8cccdd24470a916a47ff591b41de b478a173bb3aabdb5924ecb5b0ddfa05ff9b8522b5fe17e6383ff9578c8bbdf6 -->

<a id="todo-13-04"></a>
## 13.04 — Handle fast-forward and squash as different action outcomes

### Completion recorded 2026-10-18T04:04:01+00:00

Canonical task: [13.04](TASKS.md#todo-13-04). Recorded at HEAD `b2177acaed294930c0861568be033ec7b4619c1c`.

<!-- task-completion: 13.04 cycle=816cecf1adf746b58d97b7a6fea865fb 38d7b057fb84715c0861b8d6fd27d47c5fd42346ef5d634931d9f3b293f51771 -->
13.04 — Handle fast-forward and squash as different action outcomes

## Implementation

- **Distinct action kinds.** An integration's mode selects its action kind, which must equal the profile action: merge→git.merge, squash→git.squash, fast-forward→git.fast_forward (cli/merge.py, adapters/git/merge_action.py, wiring).
- **Fast-forward.** One step, `git merge --ff-only <exact source tip>`.
  - GitFastForwardAction verifies the destination ref's old/new values with no newly created commit expected: observed only when new == source tip, otherwise `new_differs`.
  - Result facts are ref/old/new.
  - A diverged destination is refused before Git by the preparation's recapture. A destination that moves after the last check makes Git's own --ff-only refusal unresolved, with nothing attributed.
- **Squash.** `git merge --squash` only stages, so it is always a non-consuming MergeHandoff: nothing is prepared, nothing consumed, the case stays open (SQUASH_MSG present, no MERGE_HEAD).
  - Edits are captured with `refresh --resolution`, which merge_state and capture_resolution now accept for a staged squash, and requalified.
  - `--continue` prepares `git.squash` (GitSquashAction, new RESULT_FACTS entry) and commits with Git's squash message. It finalizes only the single-parent commit (parent = destination tip) with the qualified tree.
  - Source and destination context are retained in the candidate.
  - Git has no squash abort, so `--abort` records abandonment only after the person restores the index.
- **No action.** When the destination already contains the source (the source tip is a merge base, or equal tips for ff), the start is recorded as `no_action` (exit 0, external not_run) without running Git. It replays, nothing is prepared, and the case stays open.
- **Docs.** merge-wrapper (13.04 section), actions result table, testing, cli; R25 crosswalk; MANIFEST.

## Required verification

tests/test_ff_squash.py has 7 tests using real Git.
- **Fast-forward.** main moves to the source tip, no commit is created (the set of commits is unchanged), and the record facts are ref/old/new with kind git.fast_forward.
- **ff-only failure.**
  - Impossible ff: the destination diverged after qualification, so the merge is refused before Git and nothing is recorded.
  - Racing destination: the destination moves after the last check (in-process interleave). Git refuses, the record is unresolved (`ref_moved_after_git_failure`) with no result, and main stays at the racing commit.
- **No-op merge.** An up-to-date ff and an already-contained merge both give no_action, exit 0, HEAD unchanged, case open, nothing prepared, and the receipt replays.
- **Squash then edit/commit.**
  - Staging is handed off with the case open and no preparations or action uses; this is the squash-only-stages acceptance.
  - Continue is refused while the index differs; refresh --resolution stales test/unit; after requalification the squash finalizes as git.squash.
  - The commit has a single parent (the main tip), contains the edit and Git's "Squashed commit" message, and the context keeps the source and destination tips.
- **Destination movement races.** A move during a staged squash blocks continue with nothing recorded; the ff race is as above. An abandoned squash is recorded only after `git reset --merge`.

## Checks actually run (inputs unchanged since)

- **macos-host-a** (git 2.54.0, Python 3.14.5): test_ff_squash, test_merge_wrapper, test_integration_results, test_integration_cases, test_candidate_integration, test_action_invocation/observation/reconcile/conformance/states, test_git_commit_wrapper and test_cli_input ran 116 tests, 115 OK. The 1 failure is the 13.02 private-run row, which requires Linux execution capture (by design). check_architecture ok; git diff --check clean.
- **Linux**, linux-vm-a (Ubuntu aarch64, Python 3.12.3, git 2.43.0), full discover of the final tree: exactly the 8 known baseline failures, all pre-existing and outside this change; nothing new.

## Limitations

- Requalification explanations for merge-context changes (13.05) and G13.1 remain.
- No evidence-store record; Queuetie note f7d62fa8… holds the detail.
<!-- /task-completion: 13.04 cycle=816cecf1adf746b58d97b7a6fea865fb 38d7b057fb84715c0861b8d6fd27d47c5fd42346ef5d634931d9f3b293f51771 -->

<a id="todo-13-05"></a>
## 13.05 — Explain and requalify merge-context changes

### Completion recorded 2026-10-18T04:20:51+00:00

Canonical task: [13.05](TASKS.md#todo-13-05). Recorded at HEAD `4c583a65d11480c7cd3aa1fa246392c11f45d3e8`.

<!-- task-completion: 13.05 cycle=bc737e1da8f64ace8c37a4958b8090b4 19953f719491e58eedaabbef20c3e897d799b39610a74585cf6a4a3325cd4f8a -->
13.05 — Explain and requalify merge-context changes

## Implementation

- **Reuse only equivalent declared inputs.** Refreshing an integration case keeps exactly the gates whose projections are unchanged.
  - Content-only gates (declared sets or the whole proposed tree) follow the result tree.
  - Action-context gates follow the context keys they name (destination_tip, merge_bases, mode, strategy_options).
  - So the two kinds diverge in applicability.
- **Explanations (defect fixed).** services/impact.explain omitted the observed candidate's context values, so `impact` reported every context-bound gate as `unknown`. It now passes the context and names exact changed inputs per gate, for example `context:destination_tip`, `candidate` or `path:…`.
- **No label or patch correspondence preserves clearance.** A cherry-picked patch on a new base is a new source tip, even with an identical result tree. A deleted label must be named again, and a reused label pointing elsewhere is a different source. Original candidates, contexts and results stay in history.
- **Remote-host merges need explicit imported observations.** `action observe --imported-from SOURCE [--ref REF]` verifies the reported commit locally on the named ref against the prepared candidate.
  - The merge/squash/ff adapters honour a ref override only on this path, and `--ref` without `--imported-from` is refused.
  - The outcome is labelled `imported(SOURCE)` and results show observation=imported.
  - Finalization receipts record observation=imported, imported_from and local_enforcement=none, so there is never a claim of local enforcement.
  - Parsing the source label was fixed: a ':' in it was truncated before.
- **Docs.** integration-candidates (13.05 section), actions (imported observations), testing, cli; MANIFEST.

## Required verification

tests/test_merge_requalification.py (6 tests, real Git):
- **Target-only change.**
  - `impact` explains test/unit retained, review/diff stale (candidate) and test/integration stale on `context:destination_tip` only; the unchanged merge base is not blamed.
  - Refresh requalifies exactly those gates.
- **Identical result tree with changed parents** (an empty destination commit). result_tree is equal and result_parents differ; content-only test/unit and review/diff stay current while action-context test/integration goes stale. History keeps both candidates.
- **Patch correspondence.** A cherry-picked feature on a new base with an identical result tree stales test/integration while review/diff stays current.
- **Deleted refs.** Refresh without the deleted label is refused and clearance is unchanged. Reusing the name for another commit stales review/diff and test/integration.
- **Imported merge receipts.** A bare origin and a host clone merge and push; the local repository fetches.
  - The prepared local ref alone gives unresolved (ref_not_at_commit).
  - `--ref` without import is refused.
  - The imported observation is observed and finalized with observation=imported, imported_from=host:pr-7 and local_enforcement=none, and local main is untouched.
  - A hosted merge of other content is observed-unqualified (tree_differs) and cannot be finalized.

## Checks actually run (inputs unchanged since)

- **macos-host-a** (git 2.54.0, Python 3.14.5): test_merge_requalification, test_ff_squash, test_merge_wrapper, test_integration_cases, test_integration_results, test_cli_analysis, test_action_invocation/observation/reconcile/conformance, test_cli_input and test_git_commit_metadata ran 111 tests, 110 OK. The 1 failure is the 13.02 private-run row, which requires Linux execution capture (by design). test_invalidation_impact: 5 OK. check_architecture ok; git diff --check clean.
- **Linux**, linux-vm-a (Ubuntu aarch64, Python 3.12.3, git 2.43.0), full discover of the final tree: exactly the 8 known baseline failures, pre-existing and outside this change; nothing new.

## Limitations

- An imported observation needs a local preparation and an already-fetched commit; Ledgislate fetches nothing.
- G13.1 remains.
- No evidence-store record; Queuetie note abe2c880… holds the detail.
<!-- /task-completion: 13.05 cycle=bc737e1da8f64ace8c37a4958b8090b4 19953f719491e58eedaabbef20c3e897d799b39610a74585cf6a4a3325cd4f8a -->

<a id="todo-g13-1"></a>
## G13.1 — Accept branch and merge qualification modes

### Completion recorded 2026-10-18T04:31:50+00:00

Canonical task: [G13.1](TASKS.md#todo-g13-1). Recorded at HEAD `cd4dd84056b7fda9026714d579d2a0a5c209a0ee`.

<!-- task-completion: G13.1 cycle=0052d490e1fc410a8195196583ae2a36 a8275b8d9b86d707003552b05bae17b8af2783c8b6aced7e80da4249f5308fcf -->
G13.1 — Accept branch and merge qualification modes

## Members

13.01, 13.02, 13.03, 13.04 and 13.05 are all complete in native status; their completion cycles are preserved.

## Integrated gate implementation

**tests/test_merge_gate.py: real Git action matrix.** Each row runs a real `ledgislate git merge` process in a fresh repository with final object/ref checks, separate accounting and current evidence bindings (the finalized action's uses equal the currently clearing results):

| Row | Result |
| --- | --- |
| Merge commit | git.merge finalized; parents [main, feature]; tree equals the qualified result; no handoff |
| Conflict resume | handoff (case open), then resolution, requalification and `--continue` on the same action; finalized; handoff completed with the conflict path; resolved content committed |
| Fast-forward | git.fast_forward finalized; facts ref/old/new; no new objects |
| Squash | staging is a non-consuming handoff (no actions, no uses, case open); then a single-parent git.squash commit finalized; handoff completed |
| No-op | no_action; nothing prepared, recorded or moved |

**Sequence row.**
1. A branch case qualifies the source.
2. The unit result is linked into the integration case.
3. The integration-bound gates are qualified there.
4. Destination drift stales only the candidate and context gates.
5. The merge is refused until they are requalified.
6. The merge finalizes and its action uses include the linked result.
7. The branch case is unchanged.

**tools/run_merge_gate_checks.py.** Uses the shared source/installed `check()` of the commit runner. It runs test_merge_gate plus every member module (test_integration_cases, test_candidate_integration, test_integration_results, test_merge_wrapper, test_ff_squash, test_merge_requalification):
- first from the tested source copied outside the checkout;
- then from a wheel built from the extracted sdist, installed offline into a fresh venv, with the installed runtime identity verified;
- the report retains the exact Git version, commands, logs, identities and AST test inventories.

**Docs and packaging.** doc/merge-gate.md (+index, testing); MANIFEST.

## Gate runs (retained in ~/.local/state/ledgislate/self, task G13.1)

- **linux-attempt-001: PASSED** (cap_41345f6f23f48588a66668ff01813400)
  - linux-vm-b, Linux 6.8.0 aarch64, glibc 2.39, git 2.43.0 (/usr/bin/git), Python 3.12.3, setuptools 84.0.0 from the offline scratch build venv.
  - Source 51/51 and installed 51/51, 0 failures, errors or skips, including the private-run row.
  - runtime_manifest_sha256 d2bd3c4d81d6d302ea57e5f43f61e46c473f26b4c8509a6e89c071d61ead4857; sdist cb5d829c…; wheel d63e2a8f….
- **mac-attempt-001: FAILED (retained)** (cap_519bb348c69ad8069ad4c42b011b8f1c)
  - macos-host-a, git 2.54.0.
  - The source pass ran 51 tests with exactly one failure: test_integration_results…test_run_executes_against_the_proposed_tree, which requires Linux execution capture (unsupported on macOS by design). The installed pass was not reached.
  - No macOS platform claim is made.

## Affected regressions

- Full discover on linux-vm-a (Ubuntu aarch64, git 2.43.0) of the final tree: the 8 known pre-existing baseline failures, plus intermittent test_candidate_workspace…test_aba_change_between_passes_is_detected_by_change_time.
- That test is a pre-existing timing-dependent file-set ctime test that this sequence does not touch. In isolation it also fails intermittently on pristine commits: 1/5 on 88b47a0 (before sequence 13) and 2/5 on cd4dd84.
- tools/check_architecture.py ok; git diff --check clean.

## Limitations and unexecuted rows

- Only the Linux row above is a complete passing gate run; macOS installed rows were not executed. No other platform or Git version is inferred, and release platform rows remain sequence 20.
- Hook installation (sequence 14) and rewrite lineage (sequence 15) are not claimed.
- The intermittent file-set ctime test is reported for a future owner, not fixed here.
- Detail: Queuetie note 070c92dc….
<!-- /task-completion: G13.1 cycle=0052d490e1fc410a8195196583ae2a36 a8275b8d9b86d707003552b05bae17b8af2783c8b6aced7e80da4249f5308fcf -->

<a id="todo-14-01"></a>
## 14.01 — Install and remove owned hook components without clobbering others

### Completion recorded 2026-10-18T04:44:05+00:00

Canonical task: [14.01](TASKS.md#todo-14-01). Recorded at HEAD `e70885affdf0274e366cced36a562fcf8341f915`.

<!-- task-completion: 14.01 cycle=f9dd86195d274d58a871702078a46077 a869be96ab5f65a17f5f000674f556ba5710b46bebfa0a22a57707b2d7904a23 -->
14.01 — Install and remove owned hook components without clobbering others

## Implementation

- **Discovery** (adapters/git/hooks.py, via wiring):
  - the effective hooks directory from `git rev-parse --path-format=absolute --git-path hooks`, which honours core.hooksPath;
  - the core.hooksPath configuration scope (`git config --show-scope`);
  - the worktree and common directory;
  - which forwarded hook names the actual Git runs (pre-merge-commit needs Git 2.24 and reference-transaction 2.28).
  - `hooks status` reports all of this, plus per-hook owned/edited/foreign/absent states and the cooperative-coverage note.
- **Explicit scope.** `hooks install --scope common|hooks-path` must match the discovered scope, so installing into the shared common directory or a global/system/worktree core.hooksPath is deliberate. Unknown names and hooks this Git cannot run are refused.
- **Forwarding integration.** A POSIX sh forwarder runs `ledgislate hooks forward NAME --state-root … -- "$@"`. Every path and argument is shlex-quoted, and no repository text is interpolated. `forward` accounts for nothing yet and always succeeds; hook behaviours are 14.02–14.06.
- **No clobbering and no ambiguous composition.** All targets are preflighted. Any existing non-Ledgislate hook, or an edited Ledgislate hook, refuses the whole request with exact composition instructions; nothing is overwritten, chained or reordered. Files are linked into place only while the name is still free.
- **Ownership manifests.** storage/hooks.py keeps `hooks.json` in the state root, written under the writer lock with compare-and-swap durable writes. Each hook's path and SHA-256 are recorded `pending` before the write and `installed` after it, so an interrupted install is removable.
- **Uninstall.**
  - Removes only files whose bytes have the recorded digest. Edited files are kept, reported and released from ownership.
  - Unrelated hooks are untouched, and a created hooks directory is removed only when empty.
  - Git configuration is never written.
- **Inventories and docs.** Command inventories updated (completion, help, bootstrap, envelope `hooks.status` row). Docs: hooks.md (14.01 section), cli, testing, README scope refresh; R24 crosswalk; MANIFEST.

## Required verification

tests/test_hooks_install.py has 7 tests using real Git, with spaces in the repository and state paths.
- **Existing hooks and uninstall.** pre-commit and post-commit are installed (executable; the quoted command was checked with shlex). A real `git commit` succeeds through both forwarders. Uninstall removes only them, keeps an unrelated pre-push, and leaves the local Git config unchanged.
- **Scope and names.** A scope mismatch and an unknown hook name are refused with nothing written.
- **Existing user hook.** An existing user pre-commit refuses the whole request: instructions are given, the user file is intact, and no post-commit file or manifest is written.
- **Edited owned hook.** Status shows edited, reinstall is refused, and uninstall leaves the edited file while removing the other.
- **Partial installation.** A simulated failure on the second write leaves the manifest with installed + pending. Uninstall removes the first, reports the second missing, and empties the manifest.
- **core.hooksPath with spaces** ("custom hooks dir"). Scope is hooks-path/local; a common install is refused; installing there and committing work; uninstall removes the created directory; the config is kept.
- **Worktrees.** A linked worktree shares the common scope and hooks directory, and installing from it is visible from main; commits work. A worktree-specific core.hooksPath gives that worktree hooks-path/worktree while main stays common.

## Checks actually run (inputs unchanged since)

- **macos-host-a** (git 2.54.0, Python 3.14.5): test_hooks_install 7 OK; test_cli_input 15 OK; test_bootstrap OK; test_git_commit_wrapper and test_merge_wrapper OK. In test_cli_envelopes the new hooks.status row passed and only the known macOS-only run/result rows failed (Linux execution capture). check_architecture ok; git diff --check clean.
- **Linux**, linux-vm-a (Ubuntu aarch64, Python 3.12.3, git 2.43.0), full discover of the final tree: exactly the 8 known pre-existing baseline failures; nothing new. The envelope test including hooks.status passed.

## Limitations

- Coverage is cooperative: --no-verify and other tools bypass hooks.
- Hook behaviours (14.02–14.06) and G14.1 remain.
- No evidence-store record; Queuetie note 47de4b6d… holds the detail.
<!-- /task-completion: 14.01 cycle=f9dd86195d274d58a871702078a46077 a869be96ab5f65a17f5f000674f556ba5710b46bebfa0a22a57707b2d7904a23 -->

<a id="todo-14-02"></a>
## 14.02 — Check effective commit candidates in pre-commit integration

### Completion recorded 2026-10-18T05:07:46+00:00

Canonical task: [14.02](TASKS.md#todo-14-02). Recorded at HEAD `ad19961abc2b733a8bc0e7ba131568ea0ed216bb`.

<!-- task-completion: 14.02 cycle=3ddb65fc2bda44c18265c1d033490e3d 77d367a2448ccb41f21de13386b0dcf442bed6cbd4230da040c3ee75c743ab30 -->
14.02: the installed pre-commit forwarder checks the effective commit candidate.

Implementation (src/ledgislate/cli/hooks.py; `hooks forward pre-commit`):
- Honors hook-provided context only. The wrapper hand-off (LEDGISLATE_QUALIFICATION + LEDGISLATE_ACTION, or the same names set by hand for an action prepared with `action prepare`) checks that preparation: active, unexpired, case open, no reset, policy or selection change, the same candidate content, the prepared HEAD and ref, and the prepared tree. LEDGISLATE_QUALIFICATION alone checks readiness from recorded evidence (assess) plus the qualified content, tree and parents (for an amend, the amended HEAD). An action without its case is refused. With no context, one stderr line says the commit is neither checked nor accounted for and Git continues; no open case is ever chosen implicitly. A hand-off naming another state root is not checked.
- The effective candidate is the index Git hands the hook (GIT_INDEX_FILE: the temporary index for -a or pathspec commits, or an alternate index). It is captured privately as staged content without retaining blobs or writing into the repository. Git's GIT_PREFIX is ignored because hooks run at the worktree top; other ambient location overrides still refuse.
- Short: no gates or tests run, no evidence is collected, no ledger lock is held across Git, and nothing is recorded. A pass is not finalization: a wrapped commit is still observed and finalized by the wrapper. A refusal exits 1, so Git does not commit, and a wrapped commit settles as aborted. The final message is not assumed to exist; when policy binds `message`, the hook says it is not checked here.
- Docs: doc/hooks.md "Pre-commit candidate checks (14.02)", which documents --no-verify, other tools and other clones as bypasses and the feature as cooperative accounting; doc/commit-wrapper.md, doc/cli.md, doc/testing.md, README scope; R24 test reference in spec/requirements.json and doc/requirements.md; MANIFEST.in includes tests/test_hooks_pre_commit.py.

Verification (tests/test_hooks_pre_commit.py, 11 tests, real Git with the installed forwarder):
- Wrapped commits: pass and finalization by the wrapper only (one action record); a manually composed hook that modifies the index is refused (candidate_changed, tree_differs) with the wrapped commit aborted and HEAD unchanged; a wrapped alternate-index commit is the checked candidate and finalizes.
- Plain commits with a named case: pass without any preparation or action record; a modified staged candidate is refused; -a selection is the effective candidate; an alternate index is checked instead of the default index; stale evidence is reported as not_ready.
- Bypasses: --no-verify commits are never checked or accounted for; context-free commits are reported and allowed; an action without its case is refused; a hand-off for another state root is not checked.
- macos-host-a (Python 3.14.5): the new module passes 11/11. test_hooks_install, test_git_commit_wrapper/races/amend/metadata, test_cli_input and test_bootstrap pass. test_cli_envelopes fails only its run, result.evaluate and attempt.show rows, which need Linux execution capture. The architecture tests fail only the known README icon doc-copy baseline. tools/check_architecture.py, tools/validate_bundle.py and git diff --check pass.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, working-tree copy): full `python3 -B -m unittest discover -s tests -t tests` ran 1767 tests with 7 failures, 1 error and 1 skipped. All 8 are the known pre-existing baseline that also fails on pristine HEAD (architecture doc-copy, bootstrap import probe, 2 foundations_integration, 4 installed scripting tests without LEDGISLATE_INSTALLED_PYTHON). No new failures.

Limitations: cooperative accounting only. --no-verify, tools that skip hooks, core.hooksPath elsewhere and other clones bypass it. A plain commit that passes is not accounted for until post-commit accounting (14.03). Merge, reference and rewrite hooks (14.03-14.06) and the G14.1 gate are not claimed. No evidence-store record was made; the notes above carry the command outcomes.
<!-- /task-completion: 14.02 cycle=3ddb65fc2bda44c18265c1d033490e3d 77d367a2448ccb41f21de13386b0dcf442bed6cbd4230da040c3ee75c743ab30 -->

<a id="todo-14-03"></a>
## 14.03 — Observe post-commit outcomes and persist recovery spools

### Completion recorded 2026-10-18T05:27:51+00:00

Canonical task: [14.03](TASKS.md#todo-14-03). Recorded at HEAD `6cd95303d28e8b232f834c5460ecebe2c82bec0b`.

<!-- task-completion: 14.03 cycle=a2052a79f140452bb65e6cbbfa96d1c6 7484403f8be49f573dc69636c243d618511d377dcc98aa24f94c8429cc24a4b6 -->
14.03: post-commit observation with durable recovery spools.

Implementation:
- src/ledgislate/cli/hooks.py `_post_commit`: the installed `post-commit` forwarder accounts for the commit HEAD now names.
  - Only an explicitly named case (LEDGISLATE_QUALIFICATION) with an action prepared in it (LEDGISLATE_ACTION, from the wrapper hand-off or set by hand) matches.
  - Anything else becomes an `unmatched` spool entry with a reason: no_action_named, action_without_qualification, unknown_qualification or action_not_prepared_in_case. It is never attributed to the newest or current open case.
  - For a match, a durable pending entry is written to `spool/` in the state root first (write_durable, no writer lock). Then the ordinary `action observe --commit HEAD` and, when observed, `action finalize` run under request IDs derived from (case, action, commit). Duplicate callbacks and the wrapper therefore converge on one record.
  - The shared observation step verifies the commit against the prepared descriptor; a mismatch is recorded as observed-unqualified and consumes nothing.
  - When accounting fails, the hook reports that the commit exists with accounting pending and advises against committing again. The entry remains for `hooks replay`. If the spool cannot be written either, the hook prints the exact `action reconcile` command.
  - Git ignores the exit status; the forwarder exits 1 only when nothing durable was recorded.
- New `hooks spool` (list), `hooks replay` (same request identities; settled entries removed) and `hooks discard --entry` (unmatched only). `hooks status` reports pending and unmatched counts.
- Supporting changes: storage/hooks.py spool storage; adapters/git/hooks.py `head`; wiring/port methods; help, completion and test_cli_input.
- Docs: hooks.md "Post-commit observation and recovery spools (14.03)", which also notes that --no-verify still runs post-commit. Also commit-wrapper.md, cli.md, testing.md, README scope, the R24 reference in spec/requirements.json and doc/requirements.md, and MANIFEST.in.

Verification: tests/test_hooks_post_commit.py, 8 tests, with real Git and the installed forwarder:
- Duplicate callbacks: a prepared plain commit is finalized by the hook, and rerunning the hook twice changes nothing. Wrapper and hook converge on one record, and the wrapper's exact replay is unchanged.
- Matching descriptors: a mismatched commit is recorded observed-unqualified.
- State-root write failure: an injected publication failure leaves a pending spool entry, and `hooks replay` finishes it. A read-only state root is reported as an existing commit with exact reconcile advice; after storage recovery, the advised reconcile finalizes.
- Post-hook interruption: an interrupt at finalization (exit 130) leaves a replayable entry that a later duplicate callback finishes, still with one record.
- Multiple open cases: with two open prepared cases, an unmatched commit and a cross-case action are never attributed. Unmatched entries can be discarded explicitly; a pending entry cannot.

Results:
- macos-host-a (Python 3.14.5): test_hooks_post_commit 8 OK, test_hooks_pre_commit 11 OK, test_hooks_install 7 OK, test_git_commit_wrapper 13 OK, test_cli_input 15 OK, test_bootstrap 13 OK. tools/check_architecture.py ok, tools/validate_bundle.py ok, git diff --check clean.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, working-tree copy): the full suite ran 1775 tests with 8 failures, 1 error and 1 skipped.
  - 8 are the known pristine-HEAD baseline: architecture doc-copy, bootstrap import probe, 2 foundations_integration, and 4 installed scripting tests.
  - The 9th is the known intermittent test_candidate_workspace ABA timing test, which also failed on pristine earlier commits. Run alone it passed 4 of 6 times; it is unrelated file-set code.
  - All hook and commit-wrapper modules pass on Linux, including the read-only row as a non-root user.

Limitations:
- Cooperative accounting only. Commits made with hooks disabled, by other tools or in other clones are not seen.
- The interruption row is an in-process interrupt injected at finalization. With spool-first ordering, an interruption at any later point leaves the same replayable entry.
- Merge, reference and rewrite hook accounting (14.04-14.06) and the G14.1 gate are not claimed.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 14.03 cycle=a2052a79f140452bb65e6cbbfa96d1c6 7484403f8be49f573dc69636c243d618511d377dcc98aa24f94c8429cc24a4b6 -->

<a id="todo-14-04"></a>
## 14.04 — Integrate pre-merge-commit and post-merge with mode-specific semantics

### Completion recorded 2026-10-18T05:45:56+00:00

Canonical task: [14.04](TASKS.md#todo-14-04). Recorded at HEAD `955ff37509083a5dc2ddfe365f7040aca5f6649c`.

<!-- task-completion: 14.04 cycle=575ff07a2b8b4756b3009a70d65368bc 53cdd1e8f623a11af5fa20979a51c9c3d2d682c3418c33961231d168ca1bc840 -->
14.04: pre-merge-commit and post-merge with mode-specific semantics.

Implementation (src/ledgislate/cli/hooks.py):
- Exact result binding for integration cases. When the named case is a `git.integration`, the installed `pre-merge-commit` and `pre-commit` forwarders run `_integration_check` instead of the ordinary staged-commit check. It requires:
  - the tree of the index Git hands the hook (index_tree with an explicit index) to equal the qualified result_tree, which is a captured resolution once one exists;
  - HEAD to be the destination tip;
  - MERGE_HEAD to be the source tip for a concluding merge commit;
  - a staged squash with no MERGE_HEAD for a squash commit.
  It refuses an uncaptured resolution (resolution_not_captured) and checks the named preparation's problems, or, with only a case named, readiness. pre-merge-commit with a non-merge case is refused.
- Git writes MERGE_HEAD only after pre-merge-commit; this was observed with git 2.54.0 and 2.43.0. That hook says the merged commit is not visible yet, and both parents are verified when post-merge observes the commit. A refusal stops Git before the merge commit and leaves the merge in progress.
- Conflicted and --no-commit merges run no merge hook. Their concluding commit goes through pre-commit/post-commit, the commit integration path.
- `post-merge` reuses the 14.03 accounting: spool first, request IDs derived from case, action, commit and hook, replay, and unmatched entries for unnamed merges. The git.merge, git.fast_forward and git.squash adapters verify outcomes, and the wrapper converges on the hook's record.
- Squash flag `1` (staged squash): nothing is observed, consumed or spooled. Only the later single-parent commit is the git.squash outcome.
- `hooks status` gains `accounting` (only owned, unchanged hooks this Git runs) and `not_covered`: conflicted merges before their commit, nothing before ff or squash, --no-verify, and rebase, cherry-pick, am and reference transactions.
- adapters/git/integration.py `index_tree(index_file=)`, with wiring and port updated.
- Docs: hooks.md "Merge hooks with mode-specific semantics (14.04)" with a per-mode table, merge-wrapper.md, cli.md, testing.md, README scope, the R24 reference in spec/requirements.json and doc/requirements.md, and MANIFEST.in.

Verification: tests/test_hooks_merge.py, 10 tests, with real Git and pre-commit, post-commit, pre-merge-commit and post-merge installed:
- Automatic merges:
  - wrapped: checked by pre-merge-commit and finalized by post-merge; the record's commit equals the wrapper receipt's commit, there is one record, and post-commit does not run;
  - plain merge of a prepared action: the record facts equal the expected commit, parents, ref and tree;
  - a moved source tip is refused before the merge commit (tree_differs), with no commit and no record;
  - an unnamed plain merge is recorded as unmatched (post-merge).
- Conflicted merge: no merge hooks run. A plain concluding commit is refused before the resolution is captured. After refresh --resolution and requalification, the wrapper's continue is checked by pre-commit and finalized by post-commit; the record commit equals the receipt and the handoff is completed.
- Fast-forward: wrapped and plain runs are observed by post-merge only, with ref/old/new facts compared.
- Squash: a wrapped staged squash is reported and never consumed (no actions, preparations or spool); its continue commit is checked and finalized as git.squash with one parent. A plain squash with a named action records nothing.
- Coverage: status accounting lists only installed owned hooks, and removed or edited hooks claim nothing.

Results:
- macos-host-a (Python 3.14.5, git 2.54.0): test_hooks_merge 10 OK. Also OK: test_hooks_post_commit 8, test_hooks_pre_commit 11, test_hooks_install 7, test_merge_wrapper 9, test_ff_squash 7, test_merge_gate 6, test_git_commit_wrapper 13, test_cli_input 15, test_bootstrap 13. check_architecture ok, validate_bundle ok, git diff --check clean.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1785 tests with 7 failures, 1 error and 1 skipped. All 8 are the known pristine-HEAD baseline (architecture doc-copy, bootstrap import probe, 2 foundations_integration, 4 installed scripting tests). No new failures; test_hooks_merge passes.

Limitations:
- Cooperative accounting only. pre-merge-commit cannot see the merged commit, so parents are verified after the commit.
- Nothing is checked before a fast-forward or squash.
- Reference-transaction and rewrite hooks (14.05-14.06) and the G14.1 gate are not claimed.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 14.04 cycle=575ff07a2b8b4756b3009a70d65368bc 53cdd1e8f623a11af5fa20979a51c9c3d2d682c3418c33961231d168ca1bc840 -->

<a id="todo-14-05"></a>
## 14.05 — Add narrowly scoped reference-transaction verification

### Completion recorded 2026-10-18T06:02:29+00:00

Canonical task: [14.05](TASKS.md#todo-14-05). Recorded at HEAD `357cebce90f55b50607fa819d3463e1a7bd2df86`.

<!-- task-completion: 14.05 cycle=686957b8125341c5827876b2c438aec2 9dba5162253a540e2eb8f8defa3d9cecf57df7db0eb7c9043d53887a13f87831 -->
14.05: narrowly scoped reference-transaction verification.

Implementation (src/ledgislate/cli/hooks.py `_reference_transaction`; adapters/git/hooks.py token gate):
- Supported Git: the hook is installable only where Git runs it (2.28 or later; install refuses older Git with unsupported_capability, as in 14.01).
- Absent token: explicit policy `allow-unchecked`. Without both LEDGISLATE_QUALIFICATION and LEDGISLATE_ACTION, the installed script exits before starting Python, so fetch, reset, rebase and gc are never checked or blocked and no action is guessed. `hooks status` reports `reference_transaction_without_token`, and its `accounting`/`not_covered` lines describe the scope.
- Owned, matching scope only. Only lines updating the token's prepared ref (HEAD when detached), from the prepared HEAD, are enforced; an all-zero old value means the current ref value. Other refs, updates from other values (for example a stale token after the action finished) and tokens naming no usable preparation are not enforced. A hand-off for another state root is ignored.
- At the `prepared` phase an in-scope update is refused, which aborts the whole multi-ref transaction, when:
  - the preparation is no longer usable (reset, policy or selection change, expiry, cancellation, case closed);
  - the new value is not the prepared outcome (git.commit tree/parents; git.merge/git.squash result_tree/result_parents; git.fast_forward source tip);
  - the update is a deletion or symref.
  `committed` and `aborted` are only reported; `preparing` and unknown phases pass.
- Never accounting, and safe lock ordering. The callback only reads: it never writes the ledger, takes no writer lock and runs no ref-updating Git. Git ref locks and the ledger lock are never held in opposite orders. Observation and finalization remain with post-commit/post-merge and the wrapper.
- Docs: hooks.md "Reference-transaction verification (14.05)", cli.md, testing.md, README scope, the R24 reference in spec/requirements.json and doc/requirements.md, and MANIFEST.in.

Verification (tests/test_hooks_reference_transaction.py, 10 tests, with real Git, the installed forwarder and process barriers from the 12.05 race fixture):
- Multi-ref transactions: an `update-ref --stdin` transaction with a wrong prepared-ref outcome is refused whole, so neither ref moves. The prepared outcome passes; an aborted transaction is only reported; a committed one moves both refs and records nothing.
- Unrelated refs (tag, branch, notes) with a token, and a token-less update of the prepared ref, are never blocked or reported. A stale token is not enforced. Status shows the policy.
- Competing writers with barriers:
  - A reset during the wrapped Git is refused at the ref update, giving a verified `aborted` with HEAD unchanged.
  - A token-less competing writer is not blocked; the wrapper records unresolved, not attributed.
  - A rogue writer inheriting the token is refused and the real commit finalizes.
- Lock ordering and nested callbacks: a commit completes while another process holds the ledger writer lock (post-commit spools, replay finalizes). Inside a wrapped commit, a hook reads the ledger and starts an unrelated ref transaction, and both complete with one action record.

Results:
- macos-host-a (Python 3.14.5, git 2.54.0): test_hooks_reference_transaction 10 OK. Also OK: test_hooks_merge 10, test_hooks_post_commit 8, test_hooks_pre_commit 11, test_hooks_install 7, test_git_commit_races 10, test_git_commit_wrapper 13, test_merge_wrapper 9, test_cli_input 15, test_bootstrap 13. check_architecture ok, validate_bundle ok, git diff --check clean.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1795 tests with 8 failures, 1 error and 1 skipped.
  - 8 are the known pristine-HEAD baseline (architecture doc-copy, bootstrap import probe, 2 foundations_integration, 4 installed scripting tests).
  - The 9th is the known intermittent test_candidate_workspace ABA timing test, which is unrelated file-set code and also failed on pristine commits.
  - test_hooks_reference_transaction passes on git 2.43.0.

Limitations:
- Cooperative: token-less updates are deliberately unchecked.
- The check does not replace observation-time reset and epoch checks, and records nothing itself.
- Rewrite mapping (14.06) and the G14.1 gate are not claimed.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 14.05 cycle=686957b8125341c5827876b2c438aec2 9dba5162253a540e2eb8f8defa3d9cecf57df7db0eb7c9043d53887a13f87831 -->

<a id="todo-15-01"></a>
## 15.01 — Define validated rewrite mapping and event schemas

### Completion recorded 2026-10-18T06:15:02+00:00

Canonical task: [15.01](TASKS.md#todo-15-01). Recorded at HEAD `3876ea306d9a24e823b3d269dbe444d560c7878e`.

<!-- task-completion: 15.01 cycle=8614b3b744ad4ffc8c70ff10d13766d6 b5e203f88be1d083c742e34b441d1cdfff2b69c8106b98b758b3b3030fc7fa37 -->
15.01: validated rewrite mapping and event schemas.

Implementation (src/ledgislate/domain/lineage.py, a pure domain module importing only dataclasses and errors):
- RewriteRelation: original and replacement object IDs. The shape is derived from them: one_to_one, many_to_one (squash/fixup), one_to_many (split), dropped, or unknown (replacement not known). Many-to-many and self mappings are refused.
- RewriteEvent records:
  - the request identity and repository identity (repo_...);
  - the operation (amend, rebase, cherry-pick, squash, fixup, split, drop, unknown), which limits the shapes it may produce;
  - the relations;
  - a MappingSource provenance (verified_action and post-rewrite are observed; mapping-import and caller are claimed), with a reference and an optional sha256 digest of the exact bytes;
  - the recording time.
  The strict schema-1 encode_event/decode_event refuses unknown fields and schemas. amend_event turns a verified amend action's rewrite relation (12.04) into an observed event.
- Object formats: only full, algorithm-tagged sha1:/sha256: IDs are accepted. One format per event and per repository lineage; mixing or untagged IDs are refused.
- Duplicates and conflicts:
  - Exact duplicate relations collapse; a repeated request is idempotent; the same request with other content is a conflict.
  - Within an event, one fate per original and one producing relation per replacement, so Git's per-original squash lines must be one many_to_one relation.
  - Across events (record_rewrite): unknown may be resolved by a definite fate, never the reverse; dropped vs mapped conflict; two mappings of an original agree only when one refines or summarizes the other along recorded lineage.
  - Cycles are refused within and across events.
- Missing objects: verification(relation, present) is `verified` only when every named object exists, otherwise `unknown`; the recorded relation remains as a lineage claim. Unknown relations are never verified.
- No clearance cloning: lineage never touches cases, results or gate selections. reuse_basis(new) lists every transitive original (squash keeps all of them; split parts each name their one original) with clearance_copied=false. It always requires input-projection comparison, plus explicit coverage for squash/split.
- Docs: lineage.md "Rewrite relations and events (15.01)", testing.md, and the R26 test reference in spec/requirements.json and doc/requirements.md. MANIFEST.in already includes tests/test_domain_*.py.

Finding from real Git: an interactive fixup rebase reports intermediate `amend` post-rewrite mappings (A -> A', A' -> final) before the `rebase` summary (A, B, C -> final). The refinement rule accepts this order, as the test shows. Mappings that agree only through relations not yet recorded remain conflicts until those arrive.

Verification: tests/test_domain_lineage.py, 14 tests.
- Real Git fixtures with a plain post-rewrite hook capturing Git's own mapping input:
  - amend (verified one_to_one, reuse basis);
  - rebase (two one_to_one, originals kept);
  - interactive fixup squash (per-original pairs refused; intermediate amends then the many_to_one summary accepted; all originals kept; explicit coverage required).
- Explicit split (one_to_many, each part names the whole) and drop (dropped; missing object leaves verification unknown).
- A verified amend action event.
- Duplicate exact mappings and idempotent repeats; conflicting relations within and across events; unknown resolution; cycles and self mappings; object formats; operation and shape limits; missing objects; transitive basis and strict codec; isolation from cases and gate selections.

Results:
- macos-host-a (Python 3.14.5, git 2.54.0): test_domain_lineage 14 OK. test_domain_* 101 OK, test_bootstrap 13 OK, test_git_commit_amend 7 OK. check_architecture ok, validate_bundle ok, git diff --check clean. Architecture tests fail only the known README doc-copy baseline.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1809 tests with 7 failures, 1 error and 1 skipped. All 8 are the known pristine-HEAD baseline; no new failures. test_domain_lineage passes, including the fixup fixture.

Limitations:
- Domain schema only. Storage and publication of events, post-rewrite parsing and versioned mapping-file import (15.02), applicability reevaluation (15.03) and reconciliation/lineage views (15.04) are not claimed.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 15.01 cycle=8614b3b744ad4ffc8c70ff10d13766d6 b5e203f88be1d083c742e34b441d1cdfff2b69c8106b98b758b3b3030fc7fa37 -->

<a id="todo-15-02"></a>
## 15.02 — Import explicit mappings and native post-rewrite input

### Completion recorded 2026-10-18T06:31:50+00:00

Canonical task: [15.02](TASKS.md#todo-15-02). Recorded at HEAD `36275a04826312151324a31c7210168126535ed5`.

<!-- task-completion: 15.02 cycle=1c1b2b02c6d946cfb8f1a8bfe2c92d83 e809c4a362aa40ef766f91c4ed0276829bc0e7cc901b31a54f21bc9d19543078 -->
15.02: native post-rewrite input and versioned explicit mapping imports.

Implementation:
- domain/lineage.py `parse_post_rewrite(command, bytes, object_format)`: Git's post-rewrite stdin for amend or rebase. Lines are `<old> <new>` in the repository's object format. Several originals of one new commit become one many_to_one relation.
- Native version policy 1: Git documents optional command-dependent extra info, but only two fields are understood. A line with extra fields refuses the whole input rather than truncating it, as does an unterminated last line. Non-ASCII input, IDs of the wrong length or format, unknown commands, empty input and input over 1 MiB are refused.
- domain/lineage.py `parse_mapping_file`: a versioned explicit map (`ledgislate_rewrite_map: 1`, operation, object_format, optional tool, relations with originals and exactly one of replacements, dropped: true or unknown: true). It serves tools without the hook and the split, drop and unknown relations Git never reports. Unknown versions or fields, malformed relations and a declared format other than the repository's are refused.
- cli/rewrite.py `ledgislate rewrite import --repository P (--post-rewrite amend|rebase | --file F) [--request-id ID]`:
  - The input bytes are read once. Their sha256 binds the event's MappingSource (post-rewrite:<command>, or file:<name> with the optional tool), and the exact text is kept in the publication receipt.
  - The default request ID derives from repository, source and bytes, so a repeated callback or import replays, and the same request with other bytes is refused.
  - Publication goes through the shared _publish/transact path (workflow rewrite.import). record_rewrite runs against the recorded lineage under the writer lock, so conflicts and cycles are refused.
  - Object presence is checked outside the lock with `cat-file -e`, with no fetch, and reported per relation as verified or unknown. clearance_copied is always false.
- No heuristics: only the registered repository identity is resolved; no branch name, ref, newest commit or reflog is consulted.
- storage/lineage.py `load_lineage` folds the rewrite.import receipts in publication order, revalidating each event.
- Wiring and port: load_lineage, rewrite_repository, object_present. The command is registered in help, completion and COMMANDS (test_cli_input, test_bootstrap, and test_cli_envelopes with rewrite.import as a published mutation).
- Docs: lineage.md "Importing native and explicit mappings (15.02)", cli.md, testing.md, README scope, the R26 reference in spec/requirements.json and doc/requirements.md, and MANIFEST.in.

Verification: tests/test_rewrite_import.py, 9 tests, with real Git. A plain post-rewrite hook tees Git's actual input to a file and to the importer.
- Actual callbacks:
  - amend: exact bytes, digest, one_to_one verified; an exact repeat replays;
  - rebase: two one_to_one relations;
  - interactive fixup squash: intermediate amend events, then a many_to_one rebase summary keeping every original, with no clearance copied;
  - a commit dropped in an interactive rebase gets no invented relation.
- Explicit imports: a split (verified, tool in source) and a drop of a missing object (verification unknown); replay of the same file; a conflicting map refused with lineage unchanged. A mapping of objects unrelated to any ref is recorded exactly, and a branch rename changes nothing.
- Bad input: eight native cases, including the extra-field version policy and an unterminated input; mapping-file version, unknown field, fate, format, shape and ID-format errors; non-JSON; and no input. Nothing is published for any of them.
- Interrupted publication: with the transactions directory read-only, the import fails with storage_failure (exit 3). After restoring it and running explicit storage recovery, the exact retry finishes once, a further retry replays, and the same request ID with other bytes is refused.

Results:
- macos-host-a (Python 3.14.5, git 2.54.0): test_rewrite_import 9 OK. Also OK: test_domain_lineage 14, test_cli_input 15, test_bootstrap 13, test_storage_* 134, test_hooks_install 7. test_cli_envelopes fails only its known macOS-only run, result.evaluate and attempt.show rows; its rewrite.import row passes. check_architecture ok, validate_bundle ok, git diff --check clean.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1818 tests with 7 failures, 1 error and 1 skipped. All 8 are the known pristine-HEAD baseline; no new failures. test_rewrite_import and the full test_cli_envelopes pass.

Limitations:
- The owned post-rewrite forwarder and checkout observations are 14.06; the tests use a plain user hook calling the public command.
- Reevaluating result applicability across rewrites (15.03) and reconciliation and lineage views (15.04) are not claimed.
- Lineage is read by walking the published transaction chain.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 15.02 cycle=1c1b2b02c6d946cfb8f1a8bfe2c92d83 e809c4a362aa40ef766f91c4ed0276829bc0e7cc901b31a54f21bc9d19543078 -->

<a id="todo-14-06"></a>
## 14.06 — Capture checkout and rewrite observations without unsafe inference

### Completion recorded 2026-10-18T06:50:08+00:00

Canonical task: [14.06](TASKS.md#todo-14-06). Recorded at HEAD `e7ae026cf95521dfa4c79c0db35b8055c061e8ad`.

<!-- task-completion: 14.06 cycle=12507c9ec7194105a39178c8cc98066b 7050308058bacd29fac075f44269b75f298a7fd19408adbbadf59e36ea55eaa3 -->
14.06: checkout and rewrite observations without unsafe inference.

Implementation (src/ledgislate/cli/hooks.py, storage/hooks.py, storage/lineage.py, cli/rewrite.py):
- Owned `post-checkout` forwarder: a branch checkout (Git flag 1) publishes a `checkout.observe` receipt holding the repository identity, the previous and new HEAD, and the label (ref or "detached"). A file checkout (flag 0) records nothing. Identical observations collapse through a fact-derived request ID. A hint that cannot be published is reported and dropped (hints are optional). Hints are never used to select, refresh, reset or clear anything. `load_checkout_hints` reads them back.
- Owned `post-rewrite` forwarder:
  - Git's amend/rebase input is read once and spooled first, in a new spool variant (hook post-rewrite, command, exact input, request).
  - It is then imported through the lineage service: cli/rewrite.py `import_mapping`, refactored out of `rewrite import` and shared by command, hook and replay, under the same request identity, so all three converge on one event.
  - On success the entry is removed. A transient failure leaves a pending entry for `hooks replay`, which now imports rewrite entries: lost-callback recovery.
  - Lineage refusals (bad input, version policy, conflicts) become `refused` entries that change no lineage and are removable only by `hooks discard`.
  - Interactive fixup amend callbacks and the rebase summary are imported one by one and agree.
- No unsafe inference: no reflog, branch name or newest commit is followed. No check is cleared, no result reused, no history reset. Evidence, selections, executions, preparations and actions are unchanged.
- Small, idempotent, nonexecuting:
  - Forwarders start no process of their own and import no execution, retention/lifetime, version-maintenance or batch code, so compaction cannot run in a Git callback.
  - A recursion guard (LEDGISLATE_HOOK_ACTIVE, set for anything a forwarder starts and restored for in-process callers) makes a nested hook do nothing.
- `hooks status` coverage includes post-rewrite and post-checkout, and not_covered states that rewrites are lineage only. A bug where `hooks discard` assumed a commit field was found by the new test and fixed.
- Docs: hooks.md "Checkout and rewrite observations (14.06)", cli.md, lineage.md, testing.md, README scope, the R24 reference in spec/requirements.json and doc/requirements.md, and MANIFEST.in.

Verification: tests/test_hooks_rewrite_checkout.py, 7 tests, with real Git and the owned post-checkout/post-rewrite forwarders installed through `hooks install`.
- Checkout: branch, detached and repeated checkouts give exactly the expected hints; a file checkout records nothing. A branch checkout adds exactly one transaction, so there was no recursive callback.
- Amend: the mapping is imported as lineage only and the spool is empty.
- Rebase: per-commit relations plus the checkout hint Git's rebase produces.
- Lost callback: with the transactions directory read-only, Git's amend still succeeds and the mapping stays pending in the spool. After storage recovery, a manual `rewrite import` of the same bytes and `hooks replay` converge on one lineage event and an empty spool.
- Refused input (an extra native field) is kept as a refused entry, skipped by replay and removed only by discard.
- A nested hook (LEDGISLATE_HOOK_ACTIVE set) does nothing and adds no transaction.
- Static check: the forwarders import no execution or maintenance code and no subprocess.
- Every Git-driven row asserts unchanged evidence: qualification, evidence, executions, tickets, preparations, actions and case state.

Results:
- macos-host-a (Python 3.14.5, git 2.54.0): test_hooks_rewrite_checkout 7 OK. Also OK: test_hooks_* 53, test_rewrite_import 9, test_domain_lineage 14, test_git_commit_wrapper 13, test_git_commit_amend 7, test_cli_input 15, test_bootstrap 13. check_architecture ok (after replacing a lazy __import__ it rejected), validate_bundle ok, git diff --check clean.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1825 tests with 8 failures, 1 error and 1 skipped.
  - 8 are the known pristine-HEAD baseline.
  - The 9th is the known intermittent test_candidate_workspace ABA timing test, which is unrelated and also failed on pristine commits.
  - test_hooks_rewrite_checkout passes on git 2.43.0.

Limitations:
- Hints and lineage are recorded only; reevaluating result applicability (15.03), reconciliation and lineage views (15.04), and the G14.1 sequence gate are not claimed.
- Commits made with hooks disabled, by cherry-pick or am, or elsewhere are not seen.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 14.06 cycle=12507c9ec7194105a39178c8cc98066b 7050308058bacd29fac075f44269b75f298a7fd19408adbbadf59e36ea55eaa3 -->

<a id="todo-g14-1"></a>
## G14.1 — Accept optional hooks and honest enforcement coverage

### Completion recorded 2026-10-18T07:15:56+00:00

Canonical task: [G14.1](TASKS.md#todo-g14-1). Recorded at HEAD `31fe98ae9aa03c37778bfb10e4e750455fe82291`.

<!-- task-completion: G14.1 cycle=1bee194d81e64a238eb5b1727b28c78f d53a6b64c2ed605b92f60946a3b62117f03b74c85e124f8c4aebc948824bdcfe -->
G14.1: optional hooks and honest enforcement coverage accepted through the public boundary.

Members: 14.01, 14.02, 14.03, 14.04, 14.05 and 14.06 are complete (native status --context shows every group implementation prerequisite complete).

Gate assets:
- tests/test_hooks_gate.py.
  - Sequence row, one repository with real Git and real processes:
    - install beside the user's own pre-push and commit-msg hooks; a request naming the existing commit-msg is refused whole with composition instructions, then all seven forwarders are installed;
    - pre-commit fault: a post-qualification index change is refused (candidate_changed);
    - wrapped commit checked by pre-commit, then at the ref update by reference-transaction, then finalized by post-commit, with the record equal to the wrapper receipt;
    - ref fault: a rogue token-inheriting update-ref is refused and the branch does not move;
    - post fault and lock ordering: a plain commit of a prepared action made while another process holds the ledger writer lock completes; accounting spools and `hooks replay` finalizes it (no deadlock);
    - amend lineage and a checkout hint, with evidence unchanged;
    - coverage: `hooks status` claims only owned, unchanged hooks (an edited one is not claimed), lists the uncovered paths and the spool counts;
    - uninstall removes only unchanged owned files; the edited hook, the user's hooks and the local Git config remain, and later commits are not accounted.
  - Merge row: a wrapped automatic merge with all forwarders, checked by pre-merge-commit and at the ref update, and finalized by post-merge.
- tools/run_hooks_gate_checks.py uses the shared commit-gate check(): source pass, sdist build, wheel built from the extracted sdist, offline install outside source trees, installed runtime identity, installed console, then the installed pass with identical test bytes.
  - Modules (96 tests): test_hooks_gate; the focused test_hooks_install, test_hooks_pre_commit, test_hooks_post_commit, test_hooks_merge, test_hooks_reference_transaction and test_hooks_rewrite_checkout; and the affected regressions test_git_commit_wrapper, test_git_commit_races, test_merge_wrapper and test_rewrite_import.
- doc/hooks-gate.md, doc/index.md, doc/testing.md, MANIFEST.in, and the R24 test reference in spec/requirements.json and doc/requirements.md (production_status stays pending until 19.03).

Attempts, all preserved in the self-hosted evidence store (capture cap_c9c8f06d05d999e2753effac454f48e5, object sha256:3dcd566af7bd8d6e5b0afd2723617b407e517701c0ff9ce1a124859cfcc98fb6, generation 107; reports, logs, consoles and distributions):
- linux-001 and macos-001: FAILED. test_hooks_rewrite_checkout's static boundary test read ROOT/src/ledgislate/cli/hooks.py, which is absent once tests are copied outside the checkout. Source 95/96; the installed pass was not reached. Fixed by reading the imported runtime module's own file; the same correction was made in test_domain_lineage.
- linux-002: PASSED. linux-vm-b, Ubuntu aarch64 (Linux 6.8.0, glibc 2.39), Python 3.12.3, git 2.43.0 (/usr/bin/git), setuptools 84.0.0 build venv. Source 96/96 and installed 96/96 with identical inventories. sdist sha256 d57bafd8b344458fc0e29ca6e51e68b52f74c20714b57bbc7d3ddac81d829cf1, wheel sha256 46bd2b93e63224b98e5d76281e72313a7f37c414d83a66d393694dde0951887a.
- macos-002: PASSED. macos-host-a, git 2.54.0, setuptools 84.0.0 build venv. Source 96/96 and installed 96/96.
- After both passing runs, the working tree's runtime manifest and every gate build input still equal the tested ones.

Further checks: check_architecture ok and git diff --check clean. test_domain_lineage (14) and test_hooks_rewrite_checkout (7) pass locally after the fix.

Limitations:
- Only the two recorded platforms and Git versions were executed; no other platform is claimed.
- Coverage is cooperative: --no-verify, disabled hooks, other tools and other clones are outside it, and status reports this.
- Rewrite result reevaluation (15.03) and lineage reconciliation/views (15.04) are not claimed.
<!-- /task-completion: G14.1 cycle=1bee194d81e64a238eb5b1727b28c78f d53a6b64c2ed605b92f60946a3b62117f03b74c85e124f8c4aebc948824bdcfe -->

<a id="todo-15-03"></a>
## 15.03 — Reevaluate result applicability across related objects

### Completion recorded 2026-10-18T07:44:58+00:00

Canonical task: [15.03](TASKS.md#todo-15-03). Recorded at HEAD `f868e8edac86dffb33ac3684f9d6597a870fa317`.

<!-- task-completion: 15.03 cycle=8fc3d9f39bdb4bd4a7b94c96a566f9dd 4dbdf9055a116b0476f8d8b166b2ea7d608d6adab1af1a069acd68865bd9dfc1 -->
15.03: result applicability reevaluated across rewritten objects.

Implementation:
- Exact context for rewritten commits: adapters/git/integration.py capture_branch (adapter version 4) adds the tip's `parents` and `message` identity (sha256 of the commit message bytes, the same identity action verification reports) to branch candidate context, so gates may declare them in their input contracts. The test_integration_cases subject expectation and doc/integration-candidates.md were updated.
- domain/links.py:
  - `case_commit`: a branch case's tip, or a finalized action's outcome commit.
  - `reuse_across_rewrite`: requires an open target, the same repository, and a recorded lineage relation leading, transitively, from the source's commit to the target's commit (15.01 reuse_basis). Similarity is never a relation.
  - Each gate is then an ordinary 13.01 link_result. That means: current source clearance (a source reset leaves nothing), a never-reset target epoch (reset barriers survive every mapping), no consumed results (action context), the same contract, and an exact input projection including declared context values. Original candidate, epoch and evidence provenance are kept on the linked result, and each gate's decision has a reason.
  - The link refusal wording was generalized to name paths or context (tree, parents, message, destination, merge bases).
- cli/rewrite.py:
  - `ledgislate rewrite reuse --qualification TARGET --from SOURCE [--gate G]... [--request-id]`: refusals before publication, then one idempotent transaction with the decisions in its receipt, plus `reused` and `requalify` lists.
  - `ledgislate rewrite suggest --repository P --original REV... --candidate REV...`: `git patch-id --stable` correspondences only (adapters/git/verify.py patch_ids). Read-only, and explicitly never a reuse decision.
- Registered in help, completion and test_cli_input.
- Docs: lineage.md "Reevaluating results across rewritten objects (15.03)", integration-candidates.md, cli.md, testing.md, README scope (also corrected a stale sentence listing rewrite hook accounting and cross-commit reuse as planned), the R26 reference in spec/requirements.json and doc/requirements.md, and MANIFEST.in.

Verification: tests/test_rewrite_reuse.py, 7 tests, with real Git. The catalogue gates are test/unit (paths), review/diff (whole tree), test/integration (paths plus `parents`) and review/message (paths plus `message`).
- Message-only amend: unit, integration and diff reused; message not reused (reason given). Provenance (original candidate) kept; the exact request replays without duplicate links.
- Byte-equal tree with changed parents (commit-tree reparent): unit, diff and message reused; the parents-sensitive integration gate is invalidated.
- Rebase onto a changed base: unit and message reused; diff and integration invalidated.
- Whitespace-only patch-id collision: `rewrite suggest` pairs the commits, but `rewrite reuse` refuses without a recorded relation. With an explicit claimed mapping, nothing is reused, because the exact inputs differ.
- Squash: from the first original only the integration gate (whose exact inputs it saw) is reused. From the second, unit and diff are reused but not parent- or message-sensitive gates. Shape many_to_one with explicit_coverage required.
- Split: part one reuses nothing for unit; part two reuses unit and message but not diff or integration.
- Reset epochs: a source reset after the rewrite leaves no pass to reuse; a target reset before reuse refuses ("was reset"); the target epoch stays 1 with no selection.

Results:
- macos-host-a (Python 3.14.5, git 2.54.0): test_rewrite_reuse 7 OK. Also OK: test_rewrite_import 9, test_domain_lineage 14, test_candidate_integration 9, test_integration_cases 6, test_merge_gate 6, test_merge_requalification 6, test_ff_squash 7, test_merge_wrapper 9, test_cli_input 15, test_bootstrap 13, test_domain_* 101, test_hooks_gate 2. check_architecture ok, validate_bundle ok, git diff --check clean.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1834 tests with 8 failures, 1 error and 1 skipped.
  - 8 are the known pristine-HEAD baseline.
  - The 9th is the known intermittent test_candidate_workspace ABA timing test, which is unrelated and also failed on pristine commits.
  - test_rewrite_reuse and all integration and merge modules pass, including the Linux-only integration private-run row.

Limitations:
- Reuse covers cases with a commit identity (branch cases, and finalized commit/merge cases as sources).
- Reconciliation of missed hooks and forward/backward lineage views (15.04) and the G15.1 gate are not claimed.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 15.03 cycle=8fc3d9f39bdb4bd4a7b94c96a566f9dd 4dbdf9055a116b0476f8d8b166b2ea7d608d6adab1af1a069acd68865bd9dfc1 -->

<a id="todo-15-04"></a>
## 15.04 — Reconcile missing observations and maintain inspectable lineage

### Completion recorded 2026-10-18T08:02:25+00:00

Canonical task: [15.04](TASKS.md#todo-15-04). Recorded at HEAD `6bdb60556ba7b42177ba2d7e9bdf0275a8d57ac0`.

<!-- task-completion: 15.04 cycle=b78a10aa2215420980eb31a8488a8fab 16a0e90b845407bf47cc7658b6a611c009ef6cd38a72088bc62b3bb24c7f6d52 -->
15.04: missed observations reconciled and lineage made inspectable.

Implementation:
- domain/lineage.py:
  - `related(lineage, repository, commit, forward|backward)`: transitive edges, each naming its recording event, operation, shape, source and status.
  - New claimed MappingSource kind `reflog`, used only for explicitly accepted reflog hints; never authority.
- adapters/git/verify.py (with wiring and port):
  - `labels`: refs and a detached HEAD naming each commit now; presentation only.
  - `reflog_moves`: per-ref reflog availability (an absent or empty log is "unavailable", never "no rewrite") plus the logged old/new/message movements.
- cli/rewrite.py:
  - `publish_event`: factored shared locked validation and publication for every recorded event.
  - `ledgislate rewrite lineage --repository P --commit C`:
    - forward and backward edges, with verification computed now from object presence;
    - per commit: present, current labels, orphaned when no ref names it, and the cases whose historical identity it is;
    - labels never rebind identity, relations or receipts.
  - `ledgislate rewrite reconcile --repository P [--apply]`:
    - retained mapping records (pending post-rewrite spool entries);
    - external object verification of every recorded relation (claims kept even when objects are gone);
    - reflog hints for commits whose fate is unrecorded and that no label names. Only `commit (amend)` and `rebase` movements count; resets and checkouts never do. States are unambiguous, ambiguous, no_hint and reflog_unavailable, with per-ref log availability.
    - --apply imports retained records and records only unambiguous hints whose objects both exist, as claimed `reflog` relations. Ambiguous, unavailable or unverifiable hints stay unresolved.
- Registered in help, completion and test_cli_input.
- Docs: lineage.md "Reconciliation and lineage views (15.04)", cli.md, testing.md, README scope, the R26 reference in spec/requirements.json and doc/requirements.md, and MANIFEST.in.

Verification: tests/test_rewrite_reconcile.py, 7 tests, with real Git.
- Branch deletion and rename: forward and backward views across an amend and a rebase. The original and intermediate commits are orphaned, the tip is labelled. After a rename only the label changes; after deletion the tip is orphaned and the relations are unchanged. The branch case's stored receipts are byte-for-byte equal throughout.
- Object loss: a recorded replacement is made unreachable, then `git reflog expire --expire=now --all` and `git gc --prune=now`. View and reconcile verification are `unknown`, the object is not present, and the single recorded claim stands.
- Missed hook: an amend with no hook or mapping yields an unambiguous hint. Without --apply nothing is recorded; with --apply one claimed `reflog` amend relation is recorded, `rewrite reuse` then works, and a further --apply does nothing.
- Reflog expiry: after a missed amend and expired reflogs, the hint is reflog_unavailable/no_hint and nothing is recorded even with --apply.
- Multiple possible mappings: one original amended twice (with a reset between) is ambiguous with both candidates; nothing is recorded with --apply.
- Retained records: a pending post-rewrite spool entry is reported, imported by --apply as a post-rewrite event, and removed from the spool.
- Conflicting concurrent imports: two simultaneous processes map one original to different commits. Exactly one relation is recorded, the other fails with `conflict`, and the loser's retry is refused with `conflict`. This row ran 3 times, all OK.

Results:
- macos-host-a (Python 3.14.5, git 2.54.0): test_rewrite_reconcile 7 OK. Also OK: test_rewrite_* 23, test_domain_lineage 14, test_hooks_rewrite_checkout 7, test_cli_input 15, test_bootstrap 13, test_integration_cases 6. check_architecture ok, validate_bundle ok, git diff --check clean.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1841 tests with 8 failures, 1 error and 1 skipped.
  - 8 are the known pristine-HEAD baseline.
  - The 9th is the known intermittent test_candidate_workspace ABA timing test, which is unrelated and also failed on pristine commits.
  - test_rewrite_reconcile passes on git 2.43.0.

Limitations:
- Reflog hints cover branch and HEAD logs only, and are recorded solely on explicit --apply as claimed relations.
- Multi-commit rebases are hinted tip-to-tip only; intermediate commits need native or explicit mappings.
- The G15.1 sequence gate is not claimed.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 15.04 cycle=b78a10aa2215420980eb31a8488a8fab 16a0e90b845407bf47cc7658b6a611c009ef6cd38a72088bc62b3bb24c7f6d52 -->

<a id="todo-g15-1"></a>
## G15.1 — Accept rewrite lineage without false requalification

### Completion recorded 2026-10-18T08:23:30+00:00

Canonical task: [G15.1](TASKS.md#todo-g15-1). Recorded at HEAD `d9ed7dfb83c904911ade08f38d0df53ee870b7c7`.

<!-- task-completion: G15.1 cycle=0657d8ebf8324b27a8eef6ba49fe85df c7ec91aba0bb69471309dd5dc9c286f8ffc6be04e773de947d682b71f5e3113b -->
G15.1: rewrite lineage accepted without false requalification, through the public boundary.

Members: 15.01, 15.02, 15.03 and 15.04 are complete (native status --context shows every group implementation prerequisite complete).

Gate assets:
- tests/test_lineage_gate.py: one repository with real Git, real processes and the owned post-rewrite/post-checkout forwarders. Steps:
  1. A branch case qualified across four gates: content, whole tree, `parents` and `message`.
  2. Message-only amend: the hook records Git's native amend mapping. `rewrite reuse` keeps the content, tree and parent passes; the message gate is requalified and the case becomes ready.
  3. Rebase onto a changed base: native rebase mapping. Transitive reuse from the amended case keeps only content and message; a reuse from the original case resolves through the transitive lineage.
  4. Explicit split (verified) and drop (missing object, verification unknown) mappings. Reuse into one split part requires explicit coverage.
  5. Retained-history inspection after a branch rename: the lineage view shows the whole chain original -> amend -> rebase -> split, moved labels, the orphaned original commit and its attached case. `rewrite reconcile` verifies every relation except the dropped claim, and the original case's receipts are byte-for-byte unchanged.
  After every reuse, `check` confirms that the reused gates are exactly the gates now ready (each reused clearance passes its own applicability contract) and that every other gate is listed for requalification.
- tools/run_lineage_gate_checks.py uses the shared commit-gate check(): source pass, sdist build, wheel built from the extracted sdist, offline install outside source trees, installed runtime identity, installed console, then the installed pass with identical test bytes.
  - Modules (66 tests): test_lineage_gate; the focused test_domain_lineage, test_rewrite_import, test_rewrite_reuse and test_rewrite_reconcile; and the affected regressions test_hooks_rewrite_checkout (owned forwarder), test_integration_cases, test_candidate_integration and test_merge_gate (branch candidates gained parents/message context in 15.03).
- doc/lineage-gate.md, doc/index.md, doc/testing.md, MANIFEST.in, and the R26 test reference in spec/requirements.json and doc/requirements.md (production_status stays pending until 19.03).

Attempts, preserved in the self-hosted evidence store (capture cap_caf8a883fd496159bf149fc34d0f5875, object sha256:f66e1f94e05ff4fd7ebb79212716f634259992618f08f506f5470d60af004991, generation 108; reports, logs, consoles and distributions):
- linux-001: PASSED. linux-vm-b, Ubuntu aarch64 (Linux 6.8.0, glibc 2.39), Python 3.12.3, git 2.43.0 (/usr/bin/git), setuptools 84.0.0 build venv. Source 66/66 and installed 66/66 with identical inventories. sdist sha256 e0559c6fadbb75e709396b9e2b0c9a78bf46b125d081050d162c725ca06ab43c, wheel sha256 2cda5afbc55d161b5ab603ef5f45dccd61534e740e8be7a1f0b806be3f9ef915.
- macos-001: PASSED. macos-host-a, git 2.54.0, setuptools 84.0.0 build venv. Source 66/66 and installed 66/66.
- There were no failed attempts. After both runs, the working tree's runtime manifest and every gate build input still equal the tested ones.

Further checks: check_architecture ok, validate_bundle ok, git diff --check clean.

Limitations:
- Only the two recorded platforms and Git versions were executed; no other platform is claimed.
- Lineage records relations and never clears a check by itself.
- Reflog hints are recorded only on explicit --apply, as claimed relations.
<!-- /task-completion: G15.1 cycle=0657d8ebf8324b27a8eef6ba49fe85df c7ec91aba0bb69471309dd5dc9c286f8ffc6be04e773de947d682b71f5e3113b -->

<a id="todo-16-01"></a>
## 16.01 — Implement retention policy classes, stages and injectable clocks

### Completion recorded 2026-10-18T08:41:42+00:00

Canonical task: [16.01](TASKS.md#todo-16-01). Recorded at HEAD `1d0f65a44e52fa60998a725c45fd8259bb482be3`.

<!-- task-completion: 16.01 cycle=e2ce53950c3f4017b2a9d37c9059286a 0675b73fd2ae9f601ab8205a9d0112a6f534c5b266ed8c51b265051d01bf01fc -->
16.01: retention policy classes, ordered stages and injectable clocks.

Implementation (src/ledgislate/domain/retention.py, pure domain; no clock, filesystem or ledger access):
- Stages: `Stage(after_days, operation)`, where the kind is fixed by the operation: lossless-pack is lossless, retain-declared-derivatives is lossy-derivative, delete-payloads is payload-deletion. A configuration cannot set a kind or invent an operation, so compression can never be confused with lossy summarization.
- `RetentionPolicy` is an explicit snapshot: clock utc, age_origin closed-use, optional skew_seconds 0..86400, and named classes. `default` comes from [[retention.stages]]; [retention.classes.NAME] defines classes such as failing or release. Each class's thresholds strictly increase and its stages never become less lossy. The `digest` identity is reported by every evaluation.
- `parse_retention` admits [retention] strictly (unknown keys, operations and malformed stages are refused, with no permissive defaults). `parse_input_policy` now validates it, so an invalid retention policy makes ledgislate.toml invalid.
- `evaluate(policy, references, now=, pins=, current=)` takes an injected clock:
  - age is UTC seconds from the latest closure or use across every Reference (a successor case's use keeps evidence young), with exact `age >= after_days*86400` boundaries;
  - open or reopened cases, explicit pins and supplied holds (current selection, staged request, prepared/unresolved action) block lossy and deleting stages, while a due lossless stage may apply;
  - a recorded time after now+skew (clock rollback or skew) makes age uncertain, and nothing is eligible;
  - undefined classes keep originals; class conflicts resolve to the least lossy due stage and are reported as `class_conflict`;
  - it reports `validity: unaffected` (storage age is not validity), never proposes going back from the current representation (a longer revised policy says nothing is restored), and is proposal-only. Applying stages is 16.03-16.06.
- Docs: retention.md "Policy classes, stages and clocks (16.01)", configuration.md, testing.md, the R27 reference in spec/requirements.json and doc/requirements.md, and MANIFEST.in (test_retention_reads.py; test_domain_* was already included).

Verification:
- tests/test_domain_retention.py, 8 tests:
  - threshold boundaries at exact UTC-second offsets around 7, 30 and 180 days from a UTC datetime origin;
  - age from the latest closure or use, including a younger successor reference and a later use;
  - reopened and open cases, pins and current-selection holds (lossless only), and an open-only object with no age;
  - clock rollback (uncertain, nothing eligible, advanced objects kept) and declared skew (age 0, never negative);
  - class conflicts (failing vs default yields lossless), a release class keeping originals and an undefined class keeping originals;
  - policy revisions with different digests, where a longer schedule cannot restore an earlier stage;
  - strict configuration (unknown operation, compression after loss, equal thresholds, an extra kind key, a negative age, non-utc clock, other age origins, unknown keys, redefining default, uppercase class names, and invalid retention invalidating parse_input_policy), plus the example ledgislate.toml parsing;
  - stage kinds fixed by operation.
- tests/test_retention_reads.py, 1 test: an age-0 delete-payloads policy is written to the state root's ledgislate.toml, then `check`, `status` and `evidence` run through the CLI. Every state-root byte is unchanged and the evidence stays owned_original.

Results:
- macos-host-a (Python 3.14.5): test_domain_* 109 OK (including the 8 retention tests), test_retention_reads 1 OK. Also OK: test_cli_workspace 8, test_cli_recording 6, test_policy_* 28, test_architecture_requirements 24, test_evidence_inspection 7. check_architecture ok, validate_bundle ok, git diff --check clean.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1851 tests with 7 failures, 1 error and 1 skipped. All 8 are the known pristine-HEAD baseline; no new failures.

Limitations:
- Live reference and hold discovery (16.02), lossless packing (16.03), lossy derivatives (16.04), payload deletion (16.05) and maintenance plan/apply (16.06) are not claimed.
- This task supplies the policy and evaluation those tasks will use.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 16.01 cycle=e2ce53950c3f4017b2a9d37c9059286a 0675b73fd2ae9f601ab8205a9d0112a6f534c5b266ed8c51b265051d01bf01fc -->

<a id="todo-16-02"></a>
## 16.02 — Compute live references and retention holds across cases/actions

### Completion recorded 2026-10-18T09:22:56+00:00

Canonical task: [16.02](TASKS.md#todo-16-02). Recorded at HEAD `fabb8e048198a21d71b112f13105e312ec2f3882`.

<!-- task-completion: 16.02 cycle=62a9052c4d654d0399f49eb10b70d4f8 b166c2937f983a14f062f6c501e8981e7f02a498437b2f97942fec79d04ea28c -->
16.02: live references and retention holds across cases and actions, as a generation-bound reachability proposal.

Implementation:
- domain/holds.py (pure):
  - `case_references(book)` turns every case's references to captures into 16.01 References: evidence of all results (selected or not; failing evidence uses the `failing` class), execution output captures and report captures.
    - Open or reopened cases hold.
    - Finalized cases are aged from the `finalized_at` action receipt and their latest `prepared_at`.
    - Abandoned cases record no closure time and hold as `closure_time_unknown`.
    - Unsettled action records (prepared/observed/unresolved) and active preparations hold the case's selected evidence (`unresolved_action`, `prepared_action`), so deletion cannot break action recovery or active qualification requirements.
  - `propose(book, generation, attachments, leases, pins, policy, now=)` walks captures, objects (directory manifests and every member file) and derivation edges to a fixed point with an explicit worklist, so sharing, depth and cycles are traversed finitely.
    - Per object it reports attachments, cases, holds (unexpired `staging_lease:TOKEN`, `pin:REASON`, reference holds), due stage, age, uncertainty, class conflicts and `collectible`.
    - An object is collectible only when every reference, through every attachment, permits payload-deletion and nothing holds it. One aged-out attachment never suffices.
    - A pinned derivative is held but never holds its original's payload; the original lists its derivatives.
    - Unreferenced objects are left to staging reclamation, unknown captures are reported, and nothing is deleted.
- storage/retention.py: explicit pins in `retention-pins.json` (strict schema, replaced atomically under the writer lock only if unchanged), `load_attachments` (capture records with handle objects including directory members, plus recorded derivations; a payload-less record keeps its object) and `load_leases` (staging holds with expiry).
- Wiring and port: `retention_inputs` reads the case book and its generation from one snapshot, plus attachments, leases and pins; also `retention_pins` and `save_retention_pins`.
- cli/retention.py:
  - `ledgislate retention holds [--at UTC-SECONDS|ISO-8601-WITH-OFFSET]`: a read-only proposal naming its generation and policy digest.
  - `retention pin --capture C --reason R` and `retention unpin --capture C`.
  - Registered in help, completion, test_cli_input, test_bootstrap and test_cli_envelopes (retention.holds row).
- Docs: retention.md "Live references and holds (16.02)", cli.md, testing.md, the R28 reference in spec/requirements.json and doc/requirements.md, and MANIFEST.in.

Verification: tests/test_retention_holds.py, 5 tests, with real cases finalized through the commit wrapper and real captures.
- Shared evidence and multiple closed/open cases: the same log bytes are evidence in a finalized case and a younger open case. At +200 days the shared object (several attachments, both cases) is not collectible, held by `open_case`, while the finalized case's unshared message evidence is due `payload-deletion` and collectible. At +10 days it is only `lossless`. The proposal leaves the state-root listing unchanged and carries the current generation and the policy digest.
- Staging leases: a lease on closed-case evidence holds it until expiry and not after. Explicit pins hold with their reason; unpin releases. A prepared action in an open case holds its selected evidence (`prepared_action`).
- An abandoned case (no closure time) holds all its evidence (`closure_time_unknown`).
- Pinned derivatives: a staged derivative recorded from the closed case's evidence and pinned is held, while its original stays collectible and lists the derivative.
- Shared directory member: a closed case's directory evidence contains a file whose bytes are also an open case's evidence. That member is held while other objects of the directory capture are collectible.
- Deep graphs: a 500-capture derivation cycle plus a shared object and a lease is traversed to a fixed point (all 500 objects, shared attachments, lease hold, nothing collectible without a policy). Unknown captures are reported.

Results:
- macos-host-a (Python 3.14.5, git 2.54.0): test_retention_holds 5 OK. Also OK: test_retention_reads 1, test_domain_* 109, test_cli_input 15, test_bootstrap 13, test_evidence_inspection 7, test_storage_* 134, test_git_commit_wrapper 13. test_cli_envelopes fails only its known macOS-only run, result.evaluate and attempt.show rows; its retention.holds row passes. check_architecture ok, validate_bundle ok, git diff --check clean.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1856 tests with 7 failures, 1 error and 1 skipped. All 8 are the known pristine-HEAD baseline; no new failures. test_retention_holds and the full test_cli_envelopes pass.

Limitations:
- A proposal only. Lossless packing (16.03), lossy derivatives (16.04), payload deletion with tombstones (16.05), and race-safe maintenance plan/apply with revalidation (16.06) are not claimed.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 16.02 cycle=62a9052c4d654d0399f49eb10b70d4f8 b166c2937f983a14f062f6c501e8981e7f02a498437b2f97942fec79d04ea28c -->

<a id="todo-16-03"></a>
## 16.03 — Implement reversible lossless compression and packing

### Completion recorded 2026-10-18T09:44:17+00:00

Canonical task: [16.03](TASKS.md#todo-16-03). Recorded at HEAD `d222183cdc92075bfc5018393deff0068eb73de5`.

<!-- task-completion: 16.03 cycle=41468c160d2541f2bcbec6de7dbb8da5 a41e91ac014a9869a9bde69d16c96d255367c5954939044bab1c4df883b85b94 -->
16.03: reversible lossless compression and packing.

Implementation (src/ledgislate/storage/representations.py and reader integration):
- Representation objects: a packed object keeps its original SHA-256 digest, size, capture records and provenance. Only its representation moves, from a loose `objects/sha256/HEX` file to a zlib-compressed member of `packs/PACK.pack`, found through a locator `objects/packed/HEX.json` (object, pack, offset, length, original size, codec). Duplicate content is one object and is packed once; already-packed objects are skipped.
- Exact verified reads: `read_object` returns the exact decompressed original bytes, or raises IntegrityFailure when a member does not decompress to the recorded size and digest, or the locator or pack is missing or altered. A loose copy is preferred when present. Every object reader goes through it:
  - evidence `read_capture` and `directory_manifest` (manifest and every member);
  - references, which give packed presence for CORRUPT detection and report a verified packed object as `owned_original` with the detail "lossless packed representation, verified";
  - publication's required-object presence;
  - lifetimes directory expansion;
  - snapshot object verification (`_verify_object`);
  - version migration, which copies verified original bytes as loose objects.
  A corrupt compressed representation is therefore never reported as available original evidence.
- Verify before changing locators, with recovery intent:
  1. The pack is written durably and every member decompressed and verified outside the writer lock, with an intent file whose phases are written, located and removing.
  2. Under the writer lock, with no pending publication, each loose original is verified again and the locators are published durably.
  3. Only then are the loose copies removed and the intent cleared.
  `recover_packs` finishes a pack whose members all verify after its locators were published. It rolls back any other pack (its locators and pack file) while the loose originals are still present, and refuses rather than guessing if a pack is unsound after loose copies were removed. Partial packs never replace originals.
- CLI: `ledgislate retention pack --object DIGEST... [--request-id]` and `ledgislate retention recover-packs`, with wiring and port, plus help, completion and test_cli_input registrations.
- Docs: retention.md "Lossless packing (16.03)", the storage-and-recovery.md layout note, cli.md, testing.md, and the R27 reference in spec/requirements.json and doc/requirements.md. MANIFEST.in already includes tests/test_storage_*.py.

Verification: tests/test_storage_representations.py, 7 tests, on a real state root.
- Round trips: text, binary (with random tail) and a nested directory capture (manifest and members) all read back byte-identical after packing. The text really compresses, loose files are gone, capture metadata is unchanged, read_capture verifies, inspection says owned_original and the snapshot has no problems.
- Duplicate content: two captures of identical bytes share one object packed once, a repack is skipped, and both captures verify.
- Corrupted packs: a byte flipped inside one member (located through its locator) makes read_object and read_capture raise and inspection report `corrupt`, while the other member of the same pack stays owned_original. A truncated pack makes every member `corrupt`.
- Failures:
  - before locator publication (after:pack): recovery rolls back, the pack is removed and the loose originals are intact and verify;
  - after locator publication (after:locators) and after the first loose unlink (after:unlink): recovery finishes, the objects are packed and exact, and the intent is removed;
  - a pack corrupted during recovery of a located pack is rolled back, keeping the original loose and owned_original.
- Public boundary: recorded gate evidence is packed through `retention pack`, after which `check` stays ready, `evidence` shows owned_original, and `retention recover-packs` has nothing to do.

Results:
- macos-host-a (Python 3.14.5): test_storage_representations 7 OK, test_storage_* 141 OK, test_evidence_inspection 7, test_retention_holds 5, test_retention_reads 1, test_cli_input 15, test_bootstrap 13, test_check_isolation 25 OK. test_execution_capture fails on macOS as always (Linux-only capture); the architecture-links doc-copy baseline is unchanged. check_architecture ok, validate_bundle ok, git diff --check clean.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1863 tests with 7 failures, 1 error and 1 skipped. All 8 are the known pristine-HEAD baseline; no new failures. All execution-capture (including snapshot-verified output objects), storage, snapshot, evidence and migration modules pass with reads routed through the verified reader.

Limitations:
- Packing is explicit only. Choosing what to pack by policy and running it is maintenance (16.06); lossy derivatives (16.04) and payload deletion (16.05) are not claimed.
- Packs are not yet reclaimed.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 16.03 cycle=41468c160d2541f2bcbec6de7dbb8da5 a41e91ac014a9869a9bde69d16c96d255367c5954939044bab1c4df883b85b94 -->

<a id="todo-16-04"></a>
## 16.04 — Create explicit lossy derivatives without laundering their authority

### Completion recorded 2026-10-18T10:12:57+00:00

Canonical task: [16.04](TASKS.md#todo-16-04). Recorded at HEAD `d7ceae92d58985dcd8426a671492ef99da3ccbd2`.

<!-- task-completion: 16.04 cycle=cbe4d652832944699aa5ffee23e83165 8f734f468bb537c32eced8ed7ccf2fe30d7088ff531ece90961fe73196f2bca3 -->
16.04: explicit lossy derivatives without laundering their authority.

Implementation:
- src/ledgislate/adapters/files/derivatives.py: declared, versioned, deterministic transformations. They live in the adapter layer because the architecture check refuses XML parsing in the pure domain.
  - `junit-summary.v1`: suite count; tests, failures, errors and skipped totals only when every suite states them, otherwise listed as `unknown`; failing test cases up to `max_failures`.
  - `log-excerpts.v1`: lines matching `patterns` up to `max_lines`, with totals.
  - `derive` builds the derivative document: schema, kind, transformation {id, config}, source {capture, object, size}, facts, completeness {lossy: true, known, unknown, truncated, dropped} and an optional annotation.
  - `verify` accepts a supplied document only if recomputing its transformation from the verified source bytes yields exactly its facts, completeness and source. Extra or altered facts, unknown fields claimed as known, hidden truncation and another source are refused. Free annotation text is kept and marked unverified.
- Wiring `derive_evidence` reads verified original bytes (read_capture plus the 16.03 read_object), runs or verifies the transformation outside every lock with no model or external code, stores the document as new message evidence, and records the derivation with details (config, source object, completeness, annotation_unverified). storage/inspection.record_derivation gains the optional details.
- No substitution for originals:
  - wiring.evidence_status reports a derivative capture as `derivative`, which is outside USABLE, so it can never satisfy a gate.
  - storage/references.require refuses a derivative for retained or verified evidence requirements.
  - When an original's payload is removed and only derivatives remain it is `derivative_only`; its results become unavailable for readiness while their history stays.
  - storage/lifetimes.reclaim keeps recorded derivatives as retained evidence.
- cli/retention.py `ledgislate retention derive --capture C --transformation T [--config JSON] [--document FILE] [--request-id ID]` is idempotent through the shared publication helpers (workflow evidence.derive), with the transformation executed before any publication. Help, completion and test_cli_input are updated.
- Docs: retention.md "Explicit lossy derivatives (16.04)", cli.md, testing.md, the R27 reference in spec/requirements.json and doc/requirements.md, and MANIFEST.in.

Verification: tests/test_retention_derivatives.py, 7 tests, through the public CLI with real captures.
- JUnit summary: exact facts (3 tests, 1 failure, failing case app::bad) and completeness. The derivative's inspection names its original, and evidence_status says `derivative`. An exact replay returns the same derivative ("replayed") with exactly one derivation record. A report without totals yields `unknown` totals that are never claimed.
- Log excerpts: 30 lines, 10 matches, 4 kept, truncated with dropped counts annotated.
- Failed and partial transforms: truncated XML, a non-UTF-8 log and an unknown transformation are refused and no derivation is recorded.
- Missing source report: the original object is removed and tombstoned, and derive is refused with nothing recorded.
- Hallucinated claims: a changed total, an extra `coverage` fact, a completeness claiming unknown totals as known, and another source size are each refused with nothing recorded. An honest supplied document with free annotation is accepted, and its record flags the annotation unverified.
- Substitution: require(verified=True) and require(retained=True) refuse the derivative ("cannot substitute for original evidence") and accept the original.
- Pinned original and multiple reduction stages:
  1. The report is packed losslessly and the case stays ready.
  2. It is pinned, and a derivative is made; retention holds shows the pin and lists the derivative.
  3. It is unpinned, and its payload is removed and tombstoned (as 16.05 will do). The original is `derivative_only`, the dependent gate is no longer ready, the result history is kept, and the derivative stays owned_original even after reclaim.

Results:
- macos-host-a (Python 3.14.5): test_retention_derivatives 7 OK. Also OK: test_evidence_inspection 7, test_storage_* 141, test_retention_holds 5, test_retention_reads 1, test_cli_input 15, test_bootstrap 13, test_cli_recording 6. check_architecture ok, validate_bundle ok, git diff --check clean.
- test_check_isolation failed one timing-sensitive git-timeout row once on macOS (unrelated code). It passed 3 of 3 isolated reruns, and the whole module passed on Linux.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1870 tests with 7 failures, 1 error and 1 skipped. All 8 are the known pristine-HEAD baseline; no new failures. test_retention_derivatives passes.

Limitations:
- Only the two built-in deterministic transformations exist; gates cannot opt into derivatives as evidence.
- Payload deletion with tombstones (16.05) and policy-driven maintenance plan/apply (16.06) are not claimed; the test removed the payload directly.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 16.04 cycle=cbe4d652832944699aa5ffee23e83165 8f734f468bb537c32eced8ed7ccf2fe30d7088ff531ece90961fe73196f2bca3 -->

<a id="todo-16-05"></a>
## 16.05 — Delete eligible payloads with tombstones and retained minimal receipts

### Completion recorded 2026-10-18T10:39:44+00:00

Canonical task: [16.05](TASKS.md#todo-16-05). Recorded at HEAD `6e22c15eb326a1d3b142335d41f4c1f90b8bba99`.

<!-- task-completion: 16.05 cycle=80020c20894c448b828ac525176f3005 d0d3bbbd83d5c45db3082d7381ab800b079f56af8cbf86d4285e463982cba784 -->
16.05: payload deletion with tombstones and minimal retained receipts.

Implementation:
- src/ledgislate/storage/deletion.py `delete_payloads(root, captures, policy=)` deletes per attachment and reclaims per object.
  1. Availability transitions are published first: a tombstone naming the policy is written durably for every requested capture before any byte is removed.
  2. An object (blob, directory manifest or member) is reclaimed only when every capture storing it is tombstoned; otherwise it is reported as `kept_shared`. Loose files are unlinked; packed members are removed by rewriting their pack without them (representations.drop_packed verifies the new pack, switches the remaining locators under the writer lock, then unlinks the old pack); orphan packs are swept.
  Ledger transactions, projections, results, evidence rows, reset epochs, request identities and action uses are never touched, and no message or log text is copied into any receipt.
- `purge_metadata` is the separate, explicit all-metadata purge. It requires a prior tombstone, refuses captures that any case or derivative names, and returns the list of losses (identity/digest/size, deletion receipt, derivation relation, replay and recovery ability). Ordinary retention never calls it.
- storage/inspection.inspect: a tombstone makes a capture `deleted_by_policy` (or `derivative_only` when derivatives remain) immediately, even while bytes await reclamation. It is never usable and never corrupt.
- cli/retention.py:
  - `ledgislate retention delete --capture C... --policy LABEL [--request-id]` runs tombstones and reclamation, then publishes an idempotent `retention.delete` receipt with captures, policy, reclaimed and kept_shared, without bodies. An exact repeat finishes any interrupted reclamation and replays the receipt.
  - `ledgislate retention purge-metadata --capture C --confirm-history-loss`.
  - Wiring and port updated (purge refusal uses the captures named by cases); help, completion and test_cli_input updated.
- Docs: retention.md "Payload deletion and metadata purge (16.05)", cli.md, testing.md, the R28 reference in spec/requirements.json and doc/requirements.md, and MANIFEST.in.

Verification: tests/test_retention_deletion.py, 6 tests, through the public CLI with real captures.
- Every on-disk representation: a message containing a canary is evidence, and the canary is shown present in the state root first. After `retention delete` the capture is deleted_by_policy and its gate is not ready (not passed anew, not corrupt). The canary appears in no file under the state root and in no decompressed zlib member of any pack. The capture record (kind, digest) remains, and the receipt contains no body.
- Packed deletion: a canary message and a log are packed together. Deleting the message rewrites the pack, the log stays owned_original and exact, and the canary is absent everywhere.
- Shared blobs: the same file bytes are evidence for two gates (one object, two captures). The first deletion reclaims nothing and reports kept_shared, with the second capture still owned_original. The second deletion reclaims the object and the loose file is gone.
- Derivation references and history: a report with a log-excerpts derivative is deleted, and the original becomes derivative_only listing its derivative. Gates (including a reset epoch of 1), results, evidence rows and actions are unchanged, and the original `done` and `reset` request identities still replay ("replayed").
- Missing-byte recovery: a capture whose object was already missing (reported `missing`), plus a half-finished deletion (tombstone only, bytes present, reported deleted_by_policy "awaiting reclamation"), are deleted together. Both end deleted_by_policy with bytes reclaimed, and an exact repeat replays.
- Metadata purge: it is refused without --confirm-history-loss, refused for a case-referenced capture ("referenced by recorded history"), and works for an orphan staged capture after deletion, listing losses. The named capture's record stays.

Results:
- macos-host-a (Python 3.14.5): test_retention_deletion 6 OK. Also OK: test_retention_derivatives 7, test_evidence_inspection 7, test_storage_* 141, test_retention_holds 5, test_retention_reads 1, test_cli_input 15, test_bootstrap 13, test_cli_recording 6. check_architecture ok, validate_bundle ok, git diff --check clean.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0, working-tree copy): the full suite ran 1876 tests with 7 failures, 1 error and 1 skipped. All 8 are the known pristine-HEAD baseline; no new failures. test_retention_deletion passes.

Limitations:
- Deletion is explicit. Selecting due objects from the 16.02 proposal, revalidating the generation and holds immediately before destructive steps, coordinating with concurrent staging, and maintenance plan/apply are 16.06.
- Explicitly retained derivatives keep their own extracted text by design.
- No evidence-store record was made; the notes carry the command outcomes.
<!-- /task-completion: 16.05 cycle=80020c20894c448b828ac525176f3005 d0d3bbbd83d5c45db3082d7381ab800b079f56af8cbf86d4285e463982cba784 -->

<a id="todo-16-06"></a>
## 16.06 — Make reclamation race-safe, resumable and policy-visible

### Completion recorded 2026-10-18T11:24:34+00:00

Canonical task: [16.06](TASKS.md#todo-16-06). Recorded at HEAD `b13974e217af2a2c4935277abf378a19d38f75de`.

<!-- task-completion: 16.06 cycle=1b63a70f0b38482b8deed45df46c376f 36deaf76170fd4c2dd757612f3c5a37601ab77a082782156cd6cde28bbc50c44 -->
16.06 — Make reclamation race-safe, resumable and policy-visible: completed.

Implementation:
- Collection guard: storage/files.collection_guard, a flock on collect.lock. Evidence captures and staging holds (leases) take it shared; `maintenance apply` takes it exclusive. A capture that reuses an existing object can therefore never lose it to a concurrent deletion.
- Revalidation before destructive work:
  - delete_payloads now checks again and writes tombstones under the writer lock, with a revalidate callback.
  - Captures that a new reference, preparation, pin, lease or capture holds are skipped and reported under "dropped" with a reason.
  - A newly added pin of a capture whose payload was already deleted fails with a visible conflict.
- `maintenance plan [--at TIME]`: read-only. It lists delete, pack and derive steps from the generation-bound 16.02 proposal. Derive steps are listed only, never applied. The plan is named by a digest of its content.
- `maintenance apply --plan FILE [--request-id ID]`, run under the exclusive guard:
  - refuses an altered plan or a changed policy;
  - recovers interrupted packs first;
  - writes a resumable intent file (maintenance/PLAN.json);
  - applies only steps that both the plan and a fresh proposal allow;
  - publishes a retained maintenance.apply receipt through the shared publication protocol, then clears the intent.
  An exact retry resumes an interrupted apply; a further retry replays the receipt.
- Snapshot reachability treats objects deleted by retention (every storing capture tombstoned) as recorded deletions, not missing objects.
- Hooks, status, holds and plan never run maintenance. A static test keeps the retention and maintenance modules out of hook forwarders.
- Docs: retention.md (16.06 section), cli.md, testing.md, R28 in doc/requirements.md and spec/requirements.json, MANIFEST.in.

Verification run:
- tests/test_retention_maintenance.py, 9 tests, through the public CLI with real Git cases and captures. They cover:
  - plan, status and holds changing nothing;
  - pack-then-delete with a clean reachability snapshot;
  - an altered plan and a changed policy refused;
  - a pin or lease taken after planning dropping its step;
  - barrier races of GC vs pin and GC vs a capture of the same bytes, in both orders each;
  - GC vs a new case recording the same bytes, then a prepared action;
  - a reference published inside apply's window, dropped by the writer-lock recheck, with a concurrent `action prepare` process blocked behind maintenance and then succeeding;
  - injected disk failures during pack and delete, then resumed;
  - a subprocess killed with os._exit after the tombstones, then an exact retry and a replay, with an unrelated open case's evidence intact throughout.
  Results: OK on macOS (Python 3.14.5, git 2.54.0); 5 of 5 repeat runs OK on the Linux VM (Ubuntu aarch64, Python 3.12.3, git 2.43.0).
- Linux VM full suite (1884 tests), run before the final test was added; production code is unchanged since. Only the known baseline failures appeared: architecture_links doc-copy, bootstrap import probe, 2 foundations_integration, 4 installed scripting. That run surfaced an order-dependent capture selection in a new test, which was fixed and then passed 10 of 10 loops.
- macOS full suite: the execution-capture tests fail as expected because they need Linux. Stray src/__pycache__ directories had caused extra foundations_integration errors; after removing them those tests match the baseline.
- check_architecture, validate_bundle and git diff --check pass.

Limitations:
- The in-window reference race injects the reference through ledger.transact, because `link` correctly refuses a source whose commit context differs.
- No retained evidence store record was made; routine notes suffice per tools/README.md.
<!-- /task-completion: 16.06 cycle=1b63a70f0b38482b8deed45df46c376f 36deaf76170fd4c2dd757612f3c5a37601ab77a082782156cd6cde28bbc50c44 -->

<a id="todo-g16-1"></a>
## G16.1 — Accept staged retention and safe evidence reclamation

### Completion recorded 2026-10-18T11:34:30+00:00

Canonical task: [G16.1](TASKS.md#todo-g16-1). Recorded at HEAD `d553496eb6ab5720e74ad9d30fa45d1e7abcab17`.

<!-- task-completion: G16.1 cycle=210f86d9df314578b2cc96841f7c2c36 71666d460faec9b40dde77f72c03fbfe30b2625dabb5c976c0b20d363c63cf6b -->
G16.1 — Accept staged retention and safe evidence reclamation: completed.

Implementation:
- tests/test_retention_gate.py, RetentionSequence.test_every_stage_with_holds_shared_blobs_and_crash_recovery. It uses one real Git repository, a wrapped commit and real processes.
  - Policy: lossless-pack at 7 days, retain-declared-derivatives at 30 days, delete-payloads at 180 days. The clock is injected only through `maintenance plan --at`.
  - Inputs: a finalized case with a canary JUnit report, a canary review message and a pinned integration log, plus older log captures whose bytes a younger open case shares.
  - Before the first stage: nothing is due.
  - Lossless stage: apply is killed after pack locators are published. Originals stay exact; the exact retry recovers the pack.
  - Lossy stage: the derivative is listed, never made implicitly, then derived explicitly.
  - Deletion stage: apply is killed after its tombstones; the exact retry finishes and a further retry replays. The canary is absent from every file and pack member.
  - Results:
    - The report is derivative_only and the message deleted_by_policy; the pinned log and the shared blob held by the open case survive.
    - The derivative is refused as original evidence.
    - Historical clearance (the first case's state, results, evidence rows and actions) is unchanged.
    - Present eligibility: check clears only the gate whose original evidence remains, and the open case stays ready.
    - Unpinning lets the deletion stage proceed while the shared blob survives. Reachability is clean throughout.
- tools/run_retention_gate_checks.py runs it with every member's focused modules (16.01-16.06: domain_retention, retention_reads, retention_holds, storage_representations, retention_derivatives, retention_deletion, retention_maintenance) and the affected regressions (evidence_inspection, evidence_lifetimes, evidence_references, evidence_capture, hooks_rewrite_checkout). Each runs from source and from an installed wheel built from the extracted sdist.
- Docs: doc/retention-gate.md, doc/index.md, doc/testing.md, MANIFEST.in, R27 crosswalk.

Verification (all attempts preserved):
- linux-001 and macos-001 failed at source-invocations: test_storage_snapshots imports tools.checks, which is absent from the copied test tree. It was dropped from the gate modules; it passed in the 16.06 Linux full suite.
- linux-002 (linux-vm-b, Ubuntu aarch64, Python 3.12.3, setuptools 84.0.0, git 2.43.0): 93/93 source and 93/93 installed, passed.
- macos-002 (macos-host-a, Python 3.14.5, git 2.54.0): 93/93 source and 93/93 installed, passed.
- Same runtime manifest on both: 4c0779b07fac4fa270143d8364feb07088634a24bffe3d7b9b56786c138281c7. Current inputs were rechecked against the report's build_inputs and runtime manifest: unchanged.
- Members 16.01-16.06 are complete. check_architecture, validate_bundle and git diff --check pass.

Evidence: Ledgislate store capture cap_b3b189f230e586c292b7dc0efe549dd3 (sha256:6962ee8cff6a474cfe13c0b8780f5adcbc1f527502f1ed8fafc864e9f5109378). It holds all four attempts' reports, logs, test inventories and distributions.

Limitations:
- Only the Linux aarch64 and macOS arm64 platforms and Git versions listed above were executed.
- The linux-vm-b disk is full, so evidence was streamed out rather than archived in the VM.
<!-- /task-completion: G16.1 cycle=210f86d9df314578b2cc96841f7c2c36 71666d460faec9b40dde77f72c03fbfe30b2625dabb5c976c0b20d363c63cf6b -->

<a id="todo-17-01"></a>
## 17.01 — Implement full structural and payload integrity checking

### Completion recorded 2026-10-18T12:10:34+00:00

Canonical task: [17.01](TASKS.md#todo-17-01). Recorded at HEAD `614b49f161fa44a5d99e6984c1f221391c2ee274`.

<!-- task-completion: 17.01 cycle=fc245c35e1f44ad28f2e905383ef5ebb f7fb9961ff9e03e409c2fe19bb6f3a6c3c3fb7c21a7c2f6b26d79bb7a4ec4b5b -->
17.01 — Implement full structural and payload integrity checking: completed.

Implementation:
- src/ledgislate/storage/integrity.py verify(root, payloads=False) and CLI `ledgislate verify [--payloads]` (exit 0 ok; exit 1 with outcome integrity_problems). Read-only: no locks, writes or repair. What it checks:
  - Generation chain: every transaction back to sequence 1 is digest-checked and linked; historical manifests agree with their transactions and predecessors and retain earlier policy revisions; a gap makes the history scope partial.
  - Records: no repeated identities; references resolve with equal digests; qualification records match their generation's manifest projection, which binds historical manifests.
  - Projections and policies: every projection named by any generation, and every retained policy revision, is digest-checked. Unknown schemas are reported as unknown_schema and never interpreted. This applies to projections, transactions, manifests, capture records, tombstones and derivation records.
  - Cases: decoded through the shared domain types (refused values are reported as undecodable). Result bindings: a selected result belongs to its gate at the current epoch; no future-epoch results; evidence rows bind recorded results; owned evidence names retained capture records. Policy refresh receipts are continuous and increasing and lead to the current revision. Across generations, case revisions, gate epochs and selection revisions never decrease, and refresh receipts are append-only.
  - Evidence and manifests: capture records parse; directory manifests parse, members are present and sizes add up; derivation records name both captures. Missing retained objects are distinguished from legitimate deletions:
    - valid tombstones whose bytes are gone are reported as deleted_by_policy;
    - tombstones whose bytes remain are reported as awaiting_reclamation;
    - malformed or unknown-schema tombstones delete nothing.
  - Payloads (optional): every loose object and packed member is read and capture sizes are checked. Without payloads, scope.complete is false and `partial` states that evidence integrity is not established. Every report notes it is storage evidence only, never test execution evidence.
- Bug fixed: lifetimes.reclaim removed capture records of recorded case evidence as abandoned staging past the grace period, because case evidence is named in projections, not envelope object references. reclaim now keeps every capture a case names. reclaim has no production caller. A regression test fails without the fix and passes with it. The 16.06 adoption race test was corrected to bind a recorded result (verify flagged its fabricated row).
- Docs: storage-and-recovery.md (17.01 section), operations.md, cli.md, testing.md, R31 crosswalk.

Verification:
- tests/test_storage_integrity.py, 15 tests:
  - a clean real store (message, file, directory, reset, pack, policy deletion), read-only, with its scope reported;
  - partial scope without payloads; a clean check does not make an unqualified case ready;
  - one damage at a time in fresh copies: transaction, historical manifest, historical projection, policy revision, capture size and schema, missing capture record, loose blob, packed member, directory member and manifest, tombstones, derivation;
  - hash-consistent semantic damage published through the ordinary publisher: unknown, stale and future-epoch selections and results, policy mismatch, unbound evidence row, decreasing epochs, broken or dropped refresh receipts, dangling reference, mismatched qualification record, unknown schema;
  - 80-generation reference chains with a bad digest deep in the chain and a history gap.
- Results:
  - macOS: 15 OK.
  - Linux VM (Ubuntu aarch64, Python 3.12.3): integrity, maintenance, derivatives and evidence-lifetime suites 43 OK; cli_envelopes and cli_input 24 OK.
  - Linux full suite (1896 tests, run before the final integrity.py refinements, which only the verify command uses): only the 8 known baseline failures.
  - A false-positive sweep of verify --payloads over the state roots of about 45 existing suites flagged only deliberately damaged stores.
  - check_architecture, validate_bundle and git diff --check pass.

Limitations:
- Diagnosis, recovery and rebuild commands are 17.02; export, import and backups are 17.03-17.04.
- Historical manifests are bound only through their transactions and qualification records, which is what the check verifies.
<!-- /task-completion: 17.01 cycle=fc245c35e1f44ad28f2e905383ef5ebb f7fb9961ff9e03e409c2fe19bb6f3a6c3c3fb7c21a7c2f6b26d79bb7a4ec4b5b -->

<a id="todo-17-02"></a>
## 17.02 — Expose diagnosis, explicit recovery and projection rebuild

### Completion recorded 2026-10-18T12:34:46+00:00

Canonical task: [17.02](TASKS.md#todo-17-02). Recorded at HEAD `d5d24cb7575841cd8c53aa723f2d49db5793553d`.

<!-- task-completion: 17.02 cycle=9acf8a38b4974883aed40b3ffeebe2ca 49a09e901fa8eb91343a3ab85db9b1961df1a753d468281537e8bdfb4f093759 -->
17.02 — Expose diagnosis, explicit recovery and projection rebuild: completed.

Implementation (src/ledgislate/storage/repair.py plus CLI, port and wiring):
- `ledgislate diagnose [--payloads] [--grace]`: read-only (no locks, writes or repair). Exits 1 with outcome attention_needed when anything needs attention. Each finding is either recognized, with its exact repair command, or carries decision_required. It reports:
  - interrupted publications, with their storage recovery state;
  - interrupted packs and maintenance applies;
  - prepared or unsettled Git actions;
  - hook spool entries;
  - orphan staging;
  - a stale projection map;
  - every 17.01 integrity problem (corrupt or missing projections, altered policy, ...).
- `ledgislate recover [--reclaim-staging] [--grace]`: acts only on recognized states:
  - pending publications whose root is exactly the intent's before (roll forward or abandon) or after (clean up);
  - interrupted packs;
  - optionally, abandoned staging (never captures a case names).
  Ambiguous, damaged or contradictory states are refused untouched. Recovery never resolves Git actions (it points to action diagnose plus an explicit observe, reconcile or cancel) and never resumes maintenance applies.
- `ledgislate rebuild [--dry-run] [--restore-earlier CASE...] [--accept-loss] [--request-id]`:
  - re-derives the projection map from the authoritative qualification records and republishes verified bytes as one new generation through the publisher; history is appended, never rewritten, and the operation is idempotent by request id;
  - a lost or altered projection is never reconstructed by guesswork: it refuses until an explicit --restore-earlier CASE --accept-loss decision, which is recorded in a repair.rebuild receipt and reported by verify as acknowledged_losses;
  - any other integrity problem refuses the rebuild, including dry-run, as unrecognized corruption.
- Example unsupported-command names in test_bootstrap, test_cli_gate and test_foundations_integration changed from "diagnose" to "defragment".
- Docs: storage-and-recovery.md (17.02 section), operations.md, cli.md, testing.md, R30 crosswalk.

Verification:
- tests/test_storage_repair.py, 9 tests:
  - diagnosis never mutating (byte-identical listings), in a clean store and in one with an interrupted publication, pack and orphan staging;
  - interrupted transactions crashed at real publication checkpoints, then rolled forward or abandoned;
  - an ambiguous two-intent state refused untouched (rejected unsafe repair);
  - packs and staging recovered only explicitly;
  - a stale projection map rebuilt from records, with earlier receipts byte-identical and an exact replay;
  - a missing projection refused until an explicit, recorded --accept-loss decision, acknowledged by verify, with earlier requests still replaying;
  - an altered policy refusing every rebuild form;
  - an ambiguous Git action (prepared, with an outside commit) left untouched by recover.
- False-positive probe: the records-derived projection map matched the head manifest in all 239 real stores from about 45 suites.
- macOS: affected suites, 96 OK.
- Linux VM full suite (Ubuntu aarch64, Python 3.12.3), 1910 tests: the 8 known baselines, plus the known intermittent test_candidate_workspace aba_change, plus test_cli_gate, which failed because it used "diagnose" as an unsupported command. After the fix, test_cli_gate and test_candidate_workspace passed on Linux.
- check_architecture, validate_bundle and git diff --check pass.

Limitations:
- No CLI renders Markdown views. The derived data that rebuild re-creates is the projection map, from records and verified content-addressed bytes.
- Export, import and backups are 17.03-17.04.
<!-- /task-completion: 17.02 cycle=9acf8a38b4974883aed40b3ffeebe2ca 49a09e901fa8eb91343a3ab85db9b1961df1a753d468281537e8bdfb4f093759 -->

<a id="todo-17-03"></a>
## 17.03 — Export and import portable qualification records explicitly

### Completion recorded 2026-10-18T12:58:41+00:00

Canonical task: [17.03](TASKS.md#todo-17-03). Recorded at HEAD `c958f8a8cdf2b3e1169508709a771d013ab03b94`.

<!-- task-completion: 17.03 cycle=3c473293a2704a03a5e3c094dc9313e8 825dc7e94bda3fbc3943cb0867d0a683a11b706281fa17d36312d6b82cf18ead -->
17.03 — Export and import portable qualification records explicitly: completed.

Implementation:
- `ledgislate export (--qualification CASE...|--all) [--metadata-only] --output FILE` (storage/portable.py; never overwrites) writes a deterministic, uncompressed tar of regular files.
  - MANIFEST.json declares: the format; the source (first generation, exported generation and sequence); the scope (cases, full or metadata_only); each case's projection digest and source context; the captures; every payload left out, with its reason (not_exported, deleted_by_policy, unavailable); and a SHA-256/size integrity inventory of all other members.
  - Members: exact case projections, capture records, tombstones, derivations (with their originals), payloads (evidence, directory members, candidate Git blobs, execution and report output) and policy revisions.
- `ledgislate import --archive FILE [--attach CASE --repository PATH|--context C] [--request-id]` validates everything in memory before writing:
  - member paths, types, names, duplicates;
  - the inventory and digests;
  - schemas, domain decoding and completeness;
  - conflicts with local cases, captures and annotations.
  Identical cases are reported as already_present. Differing cases or capture records are refused as conflicting histories, with nothing written. New cases are published through the ordinary case transaction with a records.import receipt (archive digest, source, source projections and contexts, declared-absent payloads). An exact request replays.
- Imported results remain imported:
  - imported cases are never selected or matched to a local repository;
  - case resolution refuses them for every non-read command before any capture or pin, and the shared case transaction (and save_cases) refuses any change to them;
  - link and rewrite reuse refuse imported sources;
  - cases, check and status show their provenance;
  - local attachment is only the explicit --attach, which rebinds only the context.
- Reset barriers and historical action bindings (epochs, reset events and requests, preparations, actions, action uses) survive round trips unchanged.
- verify checks import markers against receipts and reports declared-absent payloads as declared_absent, not missing.
- Docs: storage-and-recovery.md (17.03 section), operations.md, cli.md, testing.md, R31 crosswalk, MANIFEST.in.

Verification:
- tests/test_portable_records.py, 8 tests:
  - full and metadata-only round trips of a finalized commit case (file, directory, message evidence, a reset barrier, a wrapped commit's action history) and an open case: identical Case values, verify --payloads ok, every omitted payload stated;
  - imported cases refuse done, reset, action prepare and observe, and link laundering, while check shows their provenance;
  - explicit --attach only;
  - duplicate cases already present, a conflicting case history and a conflicting capture identity, both refused untouched;
  - hostile archives (parent and absolute paths, symlink, hard link, device, unexpected, duplicate, undeclared and tampered members, no manifest, unknown format, gzip) and incomplete archives, all refused before any write.
- Results:
  - macOS: affected suites, 112 OK; later portable, CLI inspection and recording, 22 OK.
  - Linux VM (Ubuntu aarch64, Python 3.12.3), full suite of 1917 tests: the 8 known baselines, plus the known intermittent aba_change, plus test_cli_envelopes, which lacked export/import rows. The rows were added and import's publication reporting was fixed; portable, envelope and CLI gate suites then passed on Linux (18 OK).
  - check_architecture, validate_bundle and git diff --check pass.

Limitations:
- Archives are uncompressed tars only.
- Policy revisions are retained as content-addressed files; their meaning is carried by each case's captured policy snapshot.
- An imported case's clearance is informational locally.
<!-- /task-completion: 17.03 cycle=3c473293a2704a03a5e3c094dc9313e8 825dc7e94bda3fbc3943cb0867d0a683a11b706281fa17d36312d6b82cf18ead -->

<a id="todo-17-04"></a>
## 17.04 — Create and restore consistent backups with operational guidance

### Completion recorded 2026-10-18T13:16:17+00:00

Canonical task: [17.04](TASKS.md#todo-17-04). Recorded at HEAD `d97f64f19a45c5e4fdf585831be3e44fa11eda7a`.

<!-- task-completion: 17.04 cycle=0049ec9dd60545b6bba0bce50f7ee74b 5acf3029cd3a478741ec0b0eedbbde5ce9fd6a495c0946cd4fd3a84ae7c210ca -->
17.04 — Create and restore consistent backups with operational guidance: completed.

Implementation (src/ledgislate/storage/backups.py, cli/backups.py, ports and wiring):
- `ledgislate backup --output DIR` copies one reachable generation (root.json read once) while writers continue. It holds the collection guard shared, so GC and maintenance wait. It copies:
  - the full transaction and manifest chain;
  - every projection any generation names, and policy revisions;
  - capture records and append-only annotations, and the hook spool;
  - configuration and registrations;
  - every needed payload as verified original bytes.
  It verifies the copy with verify --payloads, then writes the BACKUP.json inventory last (source, pending work at backup time, exclusions with reasons, SHA-256 and size of every file). Pending publications, packs and maintenance applies are recorded, not copied. Any failure (including an object removed mid-copy) removes the partial copy.
- `ledgislate restore --backup DIR --state-root NEW`:
  - refuses live copies (no BACKUP.json) and backups with missing, unlisted, altered or linked files;
  - restores into a new path only, re-verifies with payloads at the backed-up generation, and requires that generation;
  - publishes a recorded backup.restore transaction, keeping epochs, reset barriers, results and receipts byte-identical, and cancelling every preparation active at backup time (stale external observations are not permission);
  - marks the restored registrations for explicit rebinding.
- `ledgislate rebind --repository PATH [--relocate REPOSITORY]` explicitly confirms or relocates a restored registration. Path resolution refuses unrebound restored repositories.
- tools/evidence_store.py backup now uses the complete backup; tools/README.md and the storage/versions.py docstring are updated.
- Docs: operations.md "Backups and disaster recovery" covers coherent backups vs live copies, local-state loss, restore semantics, rebinding, retention behavior, unsupported filesystems (network and cloud-synced) and a disaster-recovery procedure. Also storage-and-recovery.md (17.04 section), cli.md, testing.md, R31 crosswalk.

Verification:
- tests/test_storage_backups.py, 7 tests:
  - round trip with byte-identical gates, epochs, reset events, results, evidence and transactions; the recorded restore; the stale preparation cancelled; --repository refused until rebind;
  - a pending publication recorded, not copied;
  - writers publishing during a paused backup, which keeps its generation;
  - GC's exclusive collection guard refused while a backup runs;
  - an object removed mid-copy, which fails cleanly;
  - restores refused for a live copy and for tampered, extended and incomplete backups;
  - a consistently re-inventoried backup missing an object, which verify detects;
  - an existing destination refused;
  - explicit rebinding, including strangers and relocation.
- tests/test_self_hosting.py: the evidence-store backup restores through the CLI with all records present and verify --payloads passing; it fails with the old tool.
- macOS: affected suites, 71 OK; test_self_hosting, 3 OK.
- Linux VM (Ubuntu aarch64, Python 3.12.3):
  - full suite of 1925 tests: only the 8 known baselines plus the known intermittent aba_change;
  - envelope and backup suites, 16 OK;
  - self_hosting, storage_versions and storage_backups, 26 OK.
- check_architecture, validate_bundle and git diff --check pass.

Limitations:
- Supported filesystems are local ones with atomic rename, fsync and flock; network and cloud-synced folders are not supported.
- Cases keep their recorded context after a relocation and are addressed by --qualification.
<!-- /task-completion: 17.04 cycle=0049ec9dd60545b6bba0bce50f7ee74b 5acf3029cd3a478741ec0b0eedbbde5ce9fd6a495c0946cd4fd3a84ae7c210ca -->

<a id="todo-g17-1"></a>
## G17.1 — Accept integrity and local maintenance workflows

### Completion recorded 2026-10-18T13:27:17+00:00

Canonical task: [G17.1](TASKS.md#todo-g17-1). Recorded at HEAD `7539883477ad13770b79b1a9cbeae59cd58a90b7`.

<!-- task-completion: G17.1 cycle=5e7388ee167e4397aa1c70f761e756f1 b3a007108d7fd689721e8cc3cd6c9ac1b7b23b1faf71496bfc682be7d156abe5 -->
G17.1 — Accept integrity and local maintenance workflows: completed.

Implementation:
- tests/test_integrity_gate.py, MaintenanceWorkflows.test_inspect_preserve_and_recover_without_inventing_proof. Every workflow runs as a real `ledgislate` process (the installed build in the installed pass), against one repository and state root with message, file and directory evidence, a reset barrier and a prepared action:
  1. verify --payloads and diagnose inspect with byte-identical state;
  2. backup, restore to a new path and explicit rebind keep epochs and reset barriers, cancel the stale preparation, refuse path resolution until the rebind, and the restored root verifies;
  3. full and metadata-only export and import into fresh roots both verify, with omitted payloads declared absent;
  4. corrupted and incomplete controls:
     - a damaged payload is detected by verify and diagnose --payloads; backup refuses with no partial copy; rebuild claims no repair;
     - a missing capture record is detected;
     - a truncated archive is refused, leaving the destination unchanged;
     - an incomplete backup and a live directory copy are refused as restores;
     - an interrupted publication is diagnosed as recognized, rolled forward by recover, then verifies;
  5. in every resulting root, results and evidence equal the source's, no execution is recorded, and the source is untouched. No workflow invented proof or ran a check.
- tools/run_integrity_gate_checks.py runs it with the 17.01-17.04 focused modules (storage_integrity, storage_repair, portable_records, storage_backups) and the affected regressions (evidence_lifetimes, retention_maintenance, retention_deletion, cli_inspection, cli_recording), from source and from an installed sdist-built wheel.
- Docs: doc/integrity-gate.md, doc/index.md, doc/testing.md, MANIFEST.in, R31 crosswalk.

Verification:
- Attempt 001 passed on both platforms; there were no failed attempts:
  - linux-001 (linux-vm-b, Ubuntu aarch64, Python 3.12.3, setuptools 84.0.0, git 2.43.0): 81/81 source, 81/81 installed;
  - macos-001 (macos-host-a, Python 3.14.5 build venv, git 2.54.0): 81/81 source, 81/81 installed;
  - runtime manifest d3ae1064251987aaea60ec694c5f980020fa6144b086876abc2f5a89b83cd8be on both.
- Current inputs were rechecked against the report's build_inputs and runtime manifest: unchanged.
- Members 17.01-17.04 are complete; check_architecture, validate_bundle and git diff --check pass.
- Evidence: Ledgislate store capture cap_5a0384b701a144179df108fa7bb98d72 (sha256:45c860ea2a89b543b58bdde383796d7120f049169f122763f9301a42da5c1a70), holding both attempts' reports, logs, inventories and distributions.

Limitations:
- Only the Linux aarch64 and macOS arm64 platforms and Git versions listed above were executed.
- test_storage_recovery, test_storage_versions and test_self_hosting import repository tooling absent from the copied test tree, so they are covered by the full suite, not the gate.
- To make space for the Linux run, only my own earlier scratch source copies in the gate VM's /tmp were removed.
<!-- /task-completion: G17.1 cycle=5e7388ee167e4397aa1c70f761e756f1 b3a007108d7fd689721e8cc3cd6c9ac1b7b23b1faf71496bfc682be7d156abe5 -->

<a id="todo-18-01"></a>
## 18.01 — Audit hostile inputs, path boundaries and secret retention

### Completion recorded 2026-10-18T13:48:11+00:00

Canonical task: [18.01](TASKS.md#todo-18-01). Recorded at HEAD `a721451bbd499210306e0a225ad8a9c3a6834260`.

<!-- task-completion: 18.01 cycle=05477437063d444d98ca6b1314332dcd e0786378ac2079fd009b613c75ca0c0609e94cfa812c44e74be3b7712321f2d4 -->
18.01 — Audit hostile inputs, path boundaries and secret retention: completed.

Audit:
- An empirical probe ran the real CLI as subprocesses with timeouts against a real repository and state root, flagging tracebacks, internal_error, hangs and raw terminal controls. Inputs:
  - JSON corpora at every JSON boundary;
  - hostile Markdown catalogues;
  - FIFOs, devices, endless descriptors, unreadable files, symlink loops, escaping symlinks and hostile names;
  - damaged state files;
  - argv oddities;
  - terminal escapes.
- One defect class was found: JSON nested deeper than the decoder allows raised RecursionError, surfacing as internal_error at eight boundaries (apply --request, maintenance apply --plan, rules test --cases from file and stdin, rewrite import --file, --commit-args on begin and action prepare, retention derive --config).
- Fixed: every JSON input site, canonical state and manifest parsing (archive and backup manifests) and import/integrity case decoding now report it as a typed invalid_request. After the fix the probe reported 0 findings.

Secrets:
- Message text and inline batch evidence are stored only in deletable payload objects, and policy deletion removes them.
- Ambient secret environment variables never reach the state root.
- The capture whitelist's secret-name filter now also refuses *PWD, JWT, *_AUTH_*, session, DSN, webhook, NETRC and database/broker/cache URL names (previously missed: MYSQL_PWD, DOCKER_AUTH_CONFIG, CI_JOB_JWT, DATABASE_URL, SLACK_WEBHOOK_URL, SENTRY_DSN, NETRC). Ordinary names stay allowed. Known false positive: PWD.

Verification:
- tests/test_hostile_inputs.py, 9 tests. Every probe is a real process with a timeout and must end in a typed envelope (exit 2/3, known code; never a traceback, internal_error or hang). It covers:
  - 14 JSON corpus kinds at 10 boundaries plus stdin, and deep archive and backup manifests;
  - hostile catalogues and damaged state files;
  - FIFO, device, an endless pipe descriptor, unreadable, loop and missing paths, a FIFO GATES.md, hostile names;
  - directory capture refusing links out of the tree without reading their targets;
  - argv oddities;
  - terminal controls escaped in human output;
  - secret canaries confined to payload objects and removed by policy deletion, and the whitelist filter.
  The JSON boundary test fails with internal_error without the fixes.
- macOS: test_hostile_inputs 9 OK; with test_specification, 83 OK.
- Linux VM (Ubuntu aarch64, Python 3.12.3), full suite of 1935 tests: the 8 known baselines plus the intermittent aba_change, plus 3 harness errors from a 200 KB argv string exceeding Linux's per-argument limit. Argv corpora were capped at 100 KB, with a 50,000-level argv-sized deep input added; test_hostile_inputs then passed on Linux (9 OK).
- check_architecture, validate_bundle and git diff --check pass.

Docs: security.md "Hostile input audit (18.01)", testing.md, R32 crosswalk, MANIFEST.in.

Limitations:
- Nesting is bounded by the decoder's recursion limit; this is not a parser sandbox.
- Hashing is not encryption and worker separation is not a sandbox; no such guarantee is claimed.
- The name filter cannot detect secrets inside other values or files.
- Permission probes are skipped when running as root.
- The positive-controlled sentinel audit is 18.04.
<!-- /task-completion: 18.01 cycle=05477437063d444d98ca6b1314332dcd e0786378ac2079fd009b613c75ca0c0609e94cfa812c44e74be3b7712321f2d4 -->

<a id="todo-18-02"></a>
## 18.02 — Measure and optimize storage, projection and query work

### Completion recorded 2026-10-18T14:27:46+00:00

Canonical task: [18.02](TASKS.md#todo-18-02). Recorded at HEAD `703b5b06ab7552355e0acd4fd87761b6407de240`.

<!-- task-completion: 18.02 cycle=5629977f6ae94014ae9cc756e03072b3 bd49e7e109e5643c26acd34789e7ad4c8c800973a0a0bd89a2d781354f96e57e -->
18.02 — Measure and optimize storage, projection and query work: completed.

Measurement: tools/measure_storage.py (new) builds real state roots and runs ordinary commands with a cold projection cache, as a fresh process would. It reports file opens by state-root directory, bytes read, writes, listed entries, peak traced memory, time and environment (Python, platform, Git, CPUs).

Environment: macos-host-a, Python 3.14.5, git 2.54.0. Before and after, opens are transactions/manifests/captures/objects:
- 1 case, 200 results:
  - check: 202/202/603/402 in 1026 ms → 0/1/6/4 in 176 ms;
  - status: 984 → 231 ms;
  - evidence page: 969 → 298 ms (page-bounded);
  - cases: 202/202 in 368 ms → 0/1 in 92 ms;
  - done: 404/405 in 1247 ms → 2/5 in 480 ms.
- 120 cases: done read 242 → 122 projections (1699 → 698 ms).
- 302 gates (a 150-deep requires chain plus a 150-wide diamond): check 0.22 s; one apply of 302 records 10.4 s (durable captures).

Changes:
- snapshot(history=False) and case loading read only the root pointer, manifest, head and named projections; replays walk back only to their own transaction; history and policy checks belong to `verify`.
- readiness.clearing_captures: check, status, history and commit hooks inspect only the evidence of selected results and what they consume.
- The evidence view inspects only the shown page, or all matching rows for --availability.
- A process-local projection decode cache keyed by digest, revalidated by file identity, size, mtime and mode on every use.
- Unchanged cases are not re-encoded or rewritten.
- No limits added: directory capture, gate populations and graph walks remain uncapped. The explicit budgets (64 MiB stdin, 1 GiB capture, 8 MiB report, 100,000 archive members) refuse typed work with no publication.

Oracles: a sweep over the state roots of about 50 suites found readiness from clearing captures identical to readiness over all captures for 296 cases.

Verification:
- tests/test_storage_performance.py, 9 tests, with deterministic work counts and no time thresholds:
  - history independence of transaction, manifest, projection, capture and object opens for check, status, history, evidence, cases and done;
  - snapshot and replay bounds (failing on the old code with 31/31);
  - one projection written per publication;
  - clearing readiness equal to full readiness after deleting superseded and clearing evidence;
  - evidence pages and --availability counts equal to a full model;
  - cache revalidation;
  - a 120-level, 2,500-file directory captured completely;
  - the 302-gate catalogue fully reported, with failures equal to a transitive-closure model;
  - the stdin budget refusing typed with unchanged state, then a successful retry.
- macOS: the performance suite plus storage/CLI/hook/batch suites (104 OK); test_scripting_equivalence 6 OK.
- Linux VM (Ubuntu aarch64, Python 3.12.3), full suite of 1943 tests: the 8 known baselines plus the intermittent aba_change, plus test_scripting_equivalence, whose interleaving seam patched cases.snapshot. The seam moved to cases._manifest (a tighter interleaving), and it now proves the book stays paired with its generation. The equivalence and performance suites then passed on Linux (14 OK); after the many-gate addition the performance suite passed on Linux (9 OK).
- check_architecture, validate_bundle and git diff --check pass.

Docs: performance.md "Measured work (18.02)", testing.md, R33 crosswalk, MANIFEST.in (the tool).

Limitations:
- Each command still reads every case projection (~8.7 KB each), because --repository resolution and `cases` need their selections. This is measured and documented; a selection index could remove it.
- Timings are observations from one machine; the work counts are the comparable measure.
<!-- /task-completion: 18.02 cycle=5629977f6ae94014ae9cc756e03072b3 bd49e7e109e5643c26acd34789e7ad4c8c800973a0a0bd89a2d781354f96e57e -->

<a id="todo-18-03"></a>
## 18.03 — Audit lock ordering and concurrent external-action paths

### Completion recorded 2026-10-18T15:21:32+00:00

Canonical task: [18.03](TASKS.md#todo-18-03). Recorded at HEAD `1d80ff3eb1e3298a34502ae4e2c7e29f313d2fb2`.

<!-- task-completion: 18.03 cycle=6ccaa700aab246349fa0695d3401ce6c 284db78e1c6e0762d005681257fbad73e9e848d00a2f980579263caa3907fa8e -->
18.03 — Audit lock ordering and concurrent external-action paths: completed.

Audit and defects:
- Locks: the writer lock (exclusive flock) and the collection guard (shared for captures, holds, imports and backups; exclusive for maintenance apply and format upgrades). The order is always guard, then writer.
- Real-process races found two defects, both fixed:
  1. Independent cases could not progress: the writer lock never waited, so 5 of 8 concurrent `done` commands on independent cases failed.
  2. Every publication's temporary sweep deleted live temporaries of captures, holds, the spool, imports, packs and maintenance intents, which are written outside the writer lock, causing storage failures.

Fixes:
- An explicit lock wait policy: CLI writes wait for the writer lock up to LEDGISLATE_WRITER_WAIT seconds (default 30, 0 for fail-fast, validated), then raise a typed, retryable conflict. Storage library calls default to no wait. The wiring threads the policy through transactions and lookups, registrations, pins, hook manifest, recover, recover-packs, reclaim, rebuild, deletion and packing. The collection guard polls up to 600 s.
- The sweep covers only lock-owned files and directories and tolerates concurrent unlinks.
- Format upgrades take the collection guard exclusively before the writer lock and sweep every temporary outside objects/; a newer format is refused before any lock file is created.

Audit result: a lock-descriptor and spawn tracer over 440 macOS tests and 332 Linux tests (including execution runs) found 0 product spawns and 0 guard requests under the writer lock. The only hits were tests that hold the lock deliberately to prove hooks never block on it. Git, scripts, editors and captures run outside ledger locks, so waits are bounded by storage work.

Verification:
- tests/test_lock_ordering.py, 10 tests. Real CLI processes start behind a writer lock held by the test, are shown to be waiting, and are released. Each round retains a JSON trace (racer, exit, error code, published sequence, elapsed time) in LEDGISLATE_TRACE_DIR or the test directory. Covered:
  - 8 independent cases all progress in consecutive sequences;
  - reset vs result on one gate, consistent with the serialized order;
  - guarded resets: exactly one wins, the other gets a typed conflict;
  - prepare vs reset: never a valid stale preparation;
  - recover vs writer;
  - a capture waiting for exclusive collection;
  - a real `maintenance apply` racing a same-bytes capture and a pin: bytes never lost, the pin honoured or refused visibly, verify ok;
  - the wait policy: 0, bounded, invalid, then a retry;
  - the sweep regression, which fails on the old sweep;
  - a wrapped commit with a re-entrant post-commit hook racing 3 writers: finalized, no deadlock;
  - an in-process tracer around a wrapped commit, recover, backup and diagnose: 0 violations, with Git spawns observed as a positive control.
- macOS: affected suites, 139 OK; test_lock_ordering 10 OK with 6 traces retained.
- Linux VM (Ubuntu aarch64, Python 3.12.3):
  - the first full run found two regressions from these changes, both fixed and rerun: test_scripting_equivalence_faults' fake lookup signature, and test_storage_versions' killed-upgrade cleanup and newer-format refusal;
  - the final full suite (1953 tests) showed only the 8 known baselines plus the intermittent aba_change;
  - test_lock_ordering passed 4 repeated runs and a traced run.
- check_architecture, validate_bundle and git diff --check pass.

Docs: storage-and-recovery.md "Locks, ordering and wait policy (18.03)", performance.md pointer, testing.md.

Limitations:
- Waits are bounded polling, not fair queuing.
- Library callers of storage functions keep fail-fast semantics unless they pass a wait.
<!-- /task-completion: 18.03 cycle=6ccaa700aab246349fa0695d3401ce6c 284db78e1c6e0762d005681257fbad73e9e848d00a2f980579263caa3907fa8e -->

<a id="todo-18-04"></a>
## 18.04 — Verify pure reads and optional execution boundaries

### Completion recorded 2026-10-18T16:36:14+00:00

Canonical task: [18.04](TASKS.md#todo-18-04). Recorded at HEAD `58138aa77dc37a692458575560b63b500e2e13ca`.

<!-- task-completion: 18.04 cycle=27bf65e3e0b741e1b973e1d4e1719775 6d4884bfb0fa511c3db7bb48039d51bdcd0255257548c6b29be7743f19662bb3 -->
Verify pure reads and optional execution boundaries.

Implementation
- Read-only commands (check, status, history, evidence, impact, cases, action verify/diagnose/uses) resolve a repository context without persisting a first registration: `ledger.context(..., persist=False)`; the port documents the choice.
- `impact` and `actions verify` observe file-set and workspace candidates without retaining payloads (wiring `capture` honours `retain=False` for those kinds).
- Every Ledgislate Git child gets `core.fsmonitor=false` through GIT_CONFIG_COUNT (ambient entries preserved), so a repository-configured monitor program never runs; the commit-invocation guard reads the real value with `exact_config=True`.
- `rules test` validates documents and inventories, returning typed `invalid_request` instead of internal_error.
- Inspection runs only Git plumbing (rev-parse, symbolic-ref, ls-files, cat-file), opens no sockets, and loads no runner, process, editor, materialization, derivative or action module. check/status/impact never read the hook spool, checkout hints or lineage: check evaluates the recorded candidate, impact observes the live repository, refresh records it.

Verification
- tests/test_pure_reads.py (10 tests): audit-hook sentinels (writes, mutations, network, child processes, loaded modules, repository imports) in fresh interpreters for status, check, impact, history, evidence, cases, rules test, verify, diagnose, help, --version, capabilities, completion and commit-modes; in-process socket/Popen sentinels; entry-by-entry listings of the state root, .git and the working tree; a repository whose source, conftest.py and configured fsmonitor/filter/textconv/pager/external diff/ssh/askpass record execution. Every sentinel fires on a positive control (a write command, a lookup plus an import, plain git status). Hook spool deleted and spool/hint/lineage readers made to fail: results identical; a change staged with no hook installed is seen by impact immediately and recorded by refresh. Reverting the source fixes makes 10 subtests fail.
- Linux (linux-vm-a, Ubuntu aarch64, Python 3.12.3, git 2.43.0): full suite, 1963 tests, only the 8 known baseline failures (architecture_links doc-copy, bootstrap import probe, 2 foundations_integration, 4 installed scripting); test_pure_reads (10), candidate (103) and hooks (55) suites OK after the final change.
- macOS (Python 3.14.5, git 2.54.0): test_pure_reads and candidate suites OK; for every module with failures in the full run, the current failure set equals a clean HEAD worktree's (Linux-only execution capture, doc-copy, foundations probes).
- tools/check_architecture.py, tools/validate_bundle.py and git diff --check pass.

Docs: doc/security.md "Pure inspection (18.04)", doc/testing.md "Pure inspection checks (18.04)", doc/architecture.md read path; R20 and R32 in spec/requirements.json and doc/requirements.md; MANIFEST.in.

Limitations: the audit hook observes Python-level operations; Git children are covered by allowlisted plumbing plus .git/tree/state listings and execution sentinels. The git.workspace impact path is fixed in wiring but not reachable for a CLI-begun case, so it is not separately exercised. No stored evidence capture was added for this task.
<!-- /task-completion: 18.04 cycle=27bf65e3e0b741e1b973e1d4e1719775 6d4884bfb0fa511c3db7bb48039d51bdcd0255257548c6b29be7743f19662bb3 -->

<a id="todo-g18-1"></a>
## G18.1 — Accept measured hardening without semantic caps

### Completion recorded 2026-10-18T17:20:13+00:00

Canonical task: [G18.1](TASKS.md#todo-g18-1). Recorded at HEAD `c38ee15e9afda7c01c9b82230c1069d8404be4f8`.

<!-- task-completion: G18.1 cycle=cb4641e6ebeb4c8da2ebc59fa47f60c7 51c669e836055f9d685ef4b14ef5a14b0bc379af97c622ddd3426d63d3eb85db -->
Hardening gate: the 18.01-18.04 sequence qualified through its public boundary.

Implementation
- tests/test_hardening_gate.py, five integrated rows with every workflow a real `ledgislate` process (the installed build in the installed pass):
  1. optimized check, status and evidence pages equal a fresh full-capture reference oracle (no cache) after reset, file, directory and repeated message results, again after deleting a superseded capture (still ready) and a clearing capture (not ready); verify --payloads passes;
  2. six concurrent `done` writers race check, status, history and verify: every request published once (retries replay), live intents reported in flight, final state verified and equal to the oracle;
  3. hostile inputs (200,000-deep rule-case JSON, malformed rule shapes, 100,000-deep --commit-args, missing evidence file) fail typed without traceback before publication, state unchanged; recorded escape/bell characters never reach human output;
  4. inspection (status, check, impact, history, evidence, cases, verify, diagnose, rules test, help, completion) under positive-controlled 18.04 sentinels writes nothing, opens no socket, spawns only read-only Git plumbing, loads no provider and runs no repository program;
  5. `run` is recorded on Linux and visibly refused as unsupported_capability elsewhere (refusal retained, no execution or result, check unchanged).
- tools/run_hardening_gate_checks.py runs it with the members' focused modules (test_hostile_inputs, test_storage_performance, test_lock_ordering, test_pure_reads) and affected regressions (test_storage_integrity, test_storage_repair, test_cli_inspection, test_cli_recording) from source and from a wheel built from the extracted sdist, installed offline.
- Defect fixed: verify racing a live writer reported its pending intent as an integrity failure and diagnose would offer recover. `files.writer_active` (nonblocking shared probe, read-only descriptor) now classifies live intents as `in_flight` / `publication_in_flight`; regression test_storage_integrity::CleanStores.test_a_live_writers_intent_is_in_flight_not_interrupted.
- Test defect fixed: test_pure_reads subprocesses used the checkout src path, so outside a checkout inspection subtests passed vacuously; they now use the shared runtime path and require a real envelope and loaded ledgislate.cli.
- Docs: doc/hardening-gate.md, doc/testing.md, doc/index.md, doc/storage-and-recovery.md; MANIFEST.in; R30 and R33 in spec/requirements.json and doc/requirements.md.

Verification (evidence cap_05456c312375e0094173a7e6c0963e48, all attempts)
- Attempt 001 failed 8/82 in the source pass on Linux and macOS (the test_pure_reads path defect above); preserved.
- Attempt 002 passed: Linux (linux-vm-b, Ubuntu aarch64, Python 3.12.3, git 2.43.0, setuptools 84.0.0) 82/82 source and 82/82 installed; macOS (Python 3.14.5, git 2.54.0) 82/82 source and 82/82 installed. The committed test files match the attempt-002 hashes.
- Linux full suite (linux-vm-a, Python 3.12.3, git 2.43.0): 1970 tests, only the 8 known baseline failures (architecture_links doc-copy, bootstrap import probe, 2 foundations_integration, 4 installed scripting).
- check_architecture, validate_bundle and git diff --check pass.

Limitations: only Linux aarch64 and macOS were executed; execution capture is Linux-only and remains visibly unsupported elsewhere; oracle comparisons are exact on the tested shapes, not a proof over all histories; test_candidate_invocation (18.04 exact_config) needs a repository checkout and ran in the full suite rather than the gate passes.
<!-- /task-completion: G18.1 cycle=cb4641e6ebeb4c8da2ebc59fa47f60c7 51c669e836055f9d685ef4b14ef5a14b0bc379af97c622ddd3426d63d3eb85db -->

<a id="todo-19-01"></a>
## 19.01 — Complete model-based and mutation-based invariant coverage

### Completion recorded 2026-10-18T19:19:59+00:00

Canonical task: [19.01](TASKS.md#todo-19-01). Recorded at HEAD `a08ffd3157e43067b624a3a2dcff5c390c658aa4`.

<!-- task-completion: 19.01 cycle=b273a80adafb4450b25d513d3170f86d 9514da5daeecd80e66883e4d60a192b2277a24122e5b2de915a53c1bc2483ff5 -->
Requirement crosswalk and deterministic operation traces.

Implementation
- tests/test_operation_traces.py drives the production CLI in process against a real Git repository and state root, restored exactly per trace. Operations: passed/failed results; manual reset of one gate and of all gates; refreshes after source, unit, integration, irrelevant-doc and unclassified edits, exact reverts and empty refreshes; a recertifying policy revision and its revert; late results across a reset barrier; tickets started on an earlier candidate; action prepare, verify, observe (real commit) and finalize, after which every write is refused; retention deletion of clearing evidence; publications interrupted at three storage checkpoints, then recover and exact retry. After every step each gate's satisfaction/applicability and the check exit equal an independent scalar Model that imports nothing from the product.
- Corpus: every 1- and 2-operation trace over the 24-operation alphabet after all gates pass, every 3-operation trace over a 6-operation core (816 short traces), seeded 60-step traces (seeds 11, 1901, 20261018, plus LEDGISLATE_TRACE_SEEDS), and 18 named witnesses (including manual some/all reset, selective unit/integration invalidation, unknown inputs, epoch barriers).
- Negative controls: four production mutations (unclassified paths ignored, declared sets ignored, resets ignored, projections never recomputed) and three broken reference models (reset keeps results, unknown treated as irrelevant, integration feeds unit) are each caught by an independent expectation mismatch.
- Seeds, operations, the qualification ID and caught mismatches are retained as JSON in LEDGISLATE_TRACE_DIR.
- Crosswalk: spec/requirements.json and doc/requirements.md give every R01-R34 and R36 at least one focused production test and an `Integrated:` witness (sequence gate, real-process workflow or operation trace); R35 remains owned by later release tasks with no claim. tests/test_requirement_crosswalk.py checks the shape and that the requested behaviours are named trace witnesses cited by R10/R11/R12/R14.

Defects found by the traces and fixed
1. Unknown-input laundering: an empty refresh cleared candidate unknown inputs, making results recorded before an unclassified file current again; a result from an earlier-candidate ticket was also current and impact said retained. Unclassified paths are now projection inputs (`unclassified:` entries) of required declared gates (all declared gates under invalidate-all); only-unclassified differences evaluate to unknown; impact reports them per result. Regressions in tests/test_invalidation_refresh.py.
2. Policy refresh kept old projections for changed gates, so a result recorded after a recertifying revision went stale at the next unrelated refresh. `policy refresh` now projects changed/added gates under the new contract. Regression in tests/test_reset_actions.py.
Docs: invalidation.md, policy-revisions.md, testing.md, requirements.md; MANIFEST.in.

Verification (evidence cap_fafc1bea3df02b394d9e5f7fe11377ff, all attempts retained)
- macOS (Python 3.14.5, git 2.54.0): attempt 1 failed at seed 1901 step 22 (defect 2); attempt 2 passed 5/5; attempt 3 was stopped by me (its one FAIL was the CLI's SIGTERM interruption); attempt 4 on the final test bytes passed 5/5 (934 s).
- Linux linux-vm-a (Ubuntu aarch64, Python 3.12.3, git 2.43.0): full suite 1979 tests with retained traces, only the 8 known baseline failures; after the observe/finalize addition, a first trace rerun failed 3 subtests on a missing Git commit identity in the fixture (fixed), then the trace module 5/5 and crosswalk 2/2 passed.
- macOS regression groups (invalidation, reset, policy, catalogue, qualification, actions, rewrite, lineage, hooks, storage) passed; test_integration_* failed only its Linux-only run row.
- check_architecture, validate_bundle and git diff --check pass.

Limitations: the reference model covers a five-file, three-gate fixture without environment declarations; stored results recorded before this change go unknown/stale once at the next refresh where unclassified paths exist; results recorded on a candidate whose last refresh changed an unclassified path show unknown until the next refresh; R35 witnesses belong to the release tasks.
<!-- /task-completion: 19.01 cycle=b273a80adafb4450b25d513d3170f86d 9514da5daeecd80e66883e4d60a192b2277a24122e5b2de915a53c1bc2483ff5 -->

<a id="todo-19-02"></a>
## 19.02 — Run complete agent workflows through CLI and temporary scripts

### Completion recorded 2026-10-18T20:47:29+00:00

Canonical task: [19.02](TASKS.md#todo-19-02). Recorded at HEAD `870e0ad2a0babbca888144de0a45c5ff771a09d0`.

<!-- task-completion: 19.02 cycle=b9844148310a4eab9e28f168c8ab6639 11e637bda9ed4f4baee15a2aa58fb52ca497ec8ac519c1c79e84aec52523a57a -->
End-to-end workflows through the public boundary, from source and installed.

Implementation
- doc/workflows.md: the supplied examples (minimal patch, integration-only edit, explicit reset, branch to integration, conflicted merge) were proposed syntax with Q42/C1/INTEGRATION/BRANCH placeholders or prose; they are now five executed blocks that run unchanged under `sh -eu`, supplied only $STATE, $REPO, $EXAMPLES and $WORK. examples/MERGE-GATES.md adds the git.merge profile a merge case needs (the supplied catalogue had none, so the documented merge flow could not run).
- tests/test_end_to_end_workflows.py (11 tests; only `ledgislate` processes and scripts importing ledgislate.api.v1, with a static check that neither the module nor the blocks import private modules or touch ledger internals): the five blocks (wrapped commit finalized once; unit retained after an integration-only edit and both test gates stale after a fixture edit; a late result historical after reset, then reset --all; linked branch evidence kept while integration/review go stale after the target moves; a conflicted merge resolved, requalified and finalized as one two-parent commit); message/file/directory evidence with an independent second-worktree case; a whole batch whose invalid last operation publishes and captures nothing, then API/CLI agreement on preview fingerprint, receipt/replay and readiness; four reset/result races consistent with recorded epochs; history and evidence after maintenance deletes payloads (facts unchanged, results historical, evidence deleted_by_policy, verify --payloads ok).
- tools/run_workflow_checks.py runs it with scripting equivalence, batch resets and CLI recording from source and an installed sdist-built wheel; the shared check() now copies doc/ outside the checkout.
- Fixes: typed refusals raised from a publication (InvalidRequest, Conflict, NotReady, UnsupportedCapability) reported publication `unknown`; they now report none, since no write began. Batch apply now validates the whole request before capturing evidence, so an already-invalid request leaves no staged captures. Docs: workflows.md, testing.md, scripting.md, examples/README.md; MANIFEST.in.

Verification (evidence cap_ea7c81bc74b426a8c56820eb64c43987, all attempts retained)
- tools/run_workflow_checks.py: attempt 001 failed 2/41 on macOS and Linux (two modules start the checkout src, absent in the copied tree; moved out of the runner, they stay in the full suite); attempt 002 26/26; attempt 003 on the final bytes 28/28 source and 28/28 installed on macOS (Python 3.14.5, git 2.54.0) and Linux linux-vm-b (Ubuntu aarch64, Python 3.12.3, git 2.43.0).
- tools/run_execution_workflow_checks.py on Linux (checks and report import): 22/22 source and installed.
- Installed interpreter (attempt-002 wheel; product code unchanged since): macOS test_scripting_installed (exact copied examples, Python and Node.js), test_scripting_gate, test_api_v1, test_cli_gate OK; Linux the same OK except the copied-examples test, which requires Node.js (absent on the VM); installed equivalence 15/15 passed there.
- Linux full suite (linux-vm-a) 1988 tests: the 8 known baseline failures plus one execution-capture grace-period timing failure that passed 3/3 alone and with its module.
- check_architecture, validate_bundle and git diff --check pass.

Limitations: the Node.js example has executed only on macOS; execution capture (run) is Linux-only and was exercised there.
<!-- /task-completion: 19.02 cycle=b9844148310a4eab9e28f168c8ab6639 11e637bda9ed4f4baee15a2aa58fb52ca497ec8ac519c1c79e84aec52523a57a -->

<a id="todo-19-03"></a>
## 19.03 — Run the real Git action and rewrite acceptance matrix

### Completion recorded 2026-10-18T22:18:04+00:00

Canonical task: [19.03](TASKS.md#todo-19-03). Recorded at HEAD `f33d49b6693fec62c06bd6f90bd0c4602406099d`.

<!-- task-completion: 19.03 cycle=46eb9b5d3b62440fbfeca972a53f9e66 5ae887f098b021818b48cd1baf41d348adca03364b4b8cde5efce0eecd8f3459 -->
Git mode matrix on actual Git versions with configured hooks.

Implementation
- tests/test_git_mode_matrix.py (25 tests of real ledgislate and Git processes; Git chosen with LEDGISLATE_MATRIX_GIT and its version retained per test in LEDGISLATE_TRACE_DIR):
  - nine commit modes (staged, -a, pathspec, --only, --include, --amend, detached HEAD, first commit on an unborn branch, explicit alternate index) in wrapper-only, hooks-only (action prepare, then plain git with the case and action named) and combined styles; tree and parents equal plain Git's result from a private copy with hooks disabled, the ref moves once, one record is finalized, earlier receipts are unchanged, and an amend is recorded as lineage;
  - four merge modes (automatic, fast-forward, squash, conflict) in the three styles; a conflicted merge started by plain Git is the distinct, reported limitation (resolution not captured, concluding commit refused, nothing recorded);
  - probes: an unnamed plain commit is unmatched; with hooks disabled a named commit is unseen until action reconcile; reset overlap is refused by the wrapper, pre-commit and, despite --no-verify, the reference transaction, and is observed-unqualified when hooks are disabled; rebase lineage comes from post-rewrite, and with hooks disabled only from an explicit `rewrite import --post-rewrite rebase`; --patch is refused before Git, hooks status lists what is not covered, commit-modes states hook and hosted coverage, and a hosted merge is observed as imported, never locally enforced.

Defects found and fixed
1. --amend over a parent with nested directories was refused before Git ("unable to read tree"): the private selection now copies the parent's nested trees.
2. A wrapper-only amend left no lineage although commit-modes claimed "rewrite mapping recorded": `action finalize`/`action reconcile` (and so the wrapper) now publish the verified amend relation once per action. Regression tests/test_git_commit_amend.py::NestedAmend covers 1 and 2.
3. commit-modes still said "no hooks are installed" and "native git commit outside the wrapper: not observed"; its coverage statement and matrix now describe hook accounting, --no-verify, unmatched/unseen commits and hosted merges (tests/test_git_commit_races.py updated).
Docs: commit-wrapper.md, hooks.md (conflicted merges must start in the wrapper), lineage.md, testing.md; MANIFEST.in.

Verification (evidence cap_16afb8a89660d7ebb7df636b31698d43, including attempt-1)
- Final matrix 25/25 on macOS with Git 2.54.0 (Homebrew) and Apple Git 2.50.1, and Linux linux-vm-a (Ubuntu aarch64, Python 3.12.3) with Git 2.43.0. Attempt 1 (19 tests, before the first-commit and alternate-index rows) passed on the same three versions.
- macOS affected suites (git commit, commit gate, candidate invocation, actions, hooks, rewrite, lineage, merge, ff/squash, CLI gate) passed.
- Linux full suite (2010 tests, run in the same copy after the matrix): the known baseline failures plus test_foundations_integration errors caused only by interpreter caches the matrix's hook forwarders wrote into the copied src; after clearing them that module showed only its 2 baseline failures.
- check_architecture, validate_bundle and git diff --check pass.

Limitations: only Git 2.43.0, 2.50.1 and 2.54.0 were executed; hooks-only conflicted merges are unsupported and reported as such; hosted merges are observed as imported, not enforced.
<!-- /task-completion: 19.03 cycle=46eb9b5d3b62440fbfeca972a53f9e66 5ae887f098b021818b48cd1baf41d348adca03364b4b8cde5efce0eecd8f3459 -->

<a id="todo-19-04"></a>
## 19.04 — Run comprehensive crash and concurrent-publication qualification

### Completion recorded 2026-10-19T04:55:10+00:00

Canonical task: [19.04](TASKS.md#todo-19-04). Recorded at HEAD `df4ef70c223d9960214670bcbf3b2cdb1ecf139c`.

<!-- task-completion: 19.04 cycle=68dd93a926b44c15932f009682b2b841 44b915167e1ebafa7f0d74a4a4ef134d533e423a882921345388afa798b05742 -->
Abrupt-death injection at every publication, action handoff and retention boundary.

Implementation
- tests/test_fault_matrix.py writes a sitecustomize audit hook that, in real ledgislate processes, counts every mutating file operation under the state root or repository and every launch of the external Git action, and SIGKILLs before boundary K. For every boundary of every scenario: restore the exact start state (including Git's merge-in-progress files), kill, recover a private copy and the real state (identical outputs and files: deterministic recovery for the same recorded generation), retry the exact request, and require the uninterrupted outcome (readiness, gates, results, evidence availability, history, commits, HEAD tree, pin file) with `verify --payloads` passing. Outcomes are retained as JSON lines per scenario and boundary.
- Scenarios: publications (message, file and whole-batch results, a reset); action handoffs (wrapped commit including death just before Git, wrapped automatic merge, fast-forward, squash staging and its concluding commit, conflicted merge --continue); retention (payload deletion, pin, maintenance apply, lossless pack, lossy derivative); conflicting edits by independent processes (evidence bytes and the index changed before the retry; the edit is never committed under the old qualification) and two recover processes racing two retries.
- Death after the launch intent but before Git ran retries as pending (git_exit_unknown_no_commit), never reruns Git and never advises repeating it; diagnosis says not_performed and a new request performs it once.

Defects found and fixed
1. Retries were refused forever by what a dead process left: deterministic temporary names collided ("temporary file already exists") and completed exclusive writes conflicted ("state file already exists"). write_durable now adds a per-process suffix to temporaries and treats an existing final with identical bytes as the same write; holds are written with replace.
2. Evidence loss (pre-existing): pack recovery read a dead writer's temporary intent (its name ends in .intent.json), finished the pack (removing loose originals) and then rolled back the real intent (removing the pack and locators). A stray temporary locator also made verify fail. Every name-matching scan now uses files.entries(), which skips temporaries, and pack rollback refuses whenever a loose original is missing.
Regressions: tests/test_storage_files.py, tests/test_storage_representations.py (both fail on the old code). Docs: storage-and-recovery.md (Abrupt death and exact retries), testing.md; MANIFEST.in.

Verification (evidence cap_971fe8f9f42813908d97fec3edba84c3, all attempts retained)
- macOS (Python 3.14.5, git 2.54.0): attempts 1-5 exposed the defects and test-harness bugs (restore of files a baseline added; the settle step's request rewrite); on the current product code every class passed: publications, wrapped commit, retention and conflicting edits (macos-7), representations and merges (macos-4, macos-5b), fast-forward and squash (macos-6).
- Linux linux-vm-a (Ubuntu aarch64, Python 3.12.3, git 2.43.0) on the current product code: publications, wrapped commit, retention, representations and conflicting edits OK; merge class 4/4 OK. Full suite 2033 tests: the 8 known baseline failures plus 5 merge settle rows from a test copy made before the settle fix (that class passed after it); the maintained failpoint matrix, coherent-reader and GC/pin/result/reset/action race modules are part of that suite and passed.
- Storage, retention, evidence and integrity-gate regressions passed on macOS; check_architecture, validate_bundle and git diff --check pass.

Limitations: boundaries are the file operations visible to Python's audit hooks plus Git action launches; read-only Git queries and work inside Git itself are not separate boundaries. Only macOS and Linux aarch64 were executed.
<!-- /task-completion: 19.04 cycle=68dd93a926b44c15932f009682b2b841 44b915167e1ebafa7f0d74a4a4ef134d533e423a882921345388afa798b05742 -->

<a id="todo-19-05"></a>
## 19.05 — Reconcile documentation, public schemas and executable examples

### Completion recorded 2026-10-19T05:08:58+00:00

Canonical task: [19.05](TASKS.md#todo-19-05). Recorded at HEAD `9229bd37b55fbc1d5804119b8a8656ceafc4dfff`.

<!-- task-completion: 19.05 cycle=ce2546dcbc69493186001806acce90e3 ce9bce896cab5da85a95d91008e58ee3617c951d3f07f6438b5ea4c06cb6c4b0 -->
Documentation truthfulness, drift checks and owner audit.

Implementation
- Speculative or stale documentation replaced with what is delivered: doc/cli.md (title, a command table that advertised a nonexistent `capture` command, `hooks remove` and `diagnose/reconcile`, and a wrong `capabilities` statement), README (retention and maintenance described as planned), doc/reset.md ("Proposed production CLI, not delivered yet"), doc/api.md (proposed operations, a snapshot field list, a batch example the parser refused, error codes never emitted), doc/scripting.md, doc/architecture.md, doc/index.md and doc/configuration.md. Reserved configuration tables ([workspace], [execution], [hooks], [output]: accepted, not read) are labelled reserved. The `finish` operation fields and the granular `expected` fields are documented from the parser. doc/testing.md names the owners of 11 previously unowned test modules.
- tests/test_documentation_audit.py (17 tests), each check with negative controls: documented commands, subcommands and options (multi-line and the command table) exist; no stale labels or universal platform claims; reserved tables labelled; selector forms, unknown_changes values, retention operations, reset options and batch fields agree with their parsers and across files; example and documented batch requests parse with the real parser; the snapshot example names only real snapshot fields; documented error codes equal the source's codes; documented Python parses and imports only real names; local links resolve; every cited task is catalogued, every test module is named by a document and every named module exists; the requirement crosswalk has no missing owner (negative controls: a removed integrated witness, a removed verification owner, a nonexistent test reference, a drifted requirement row, an uncatalogued task, an undocumented module). tests/test_requirement_crosswalk.py exposes crosswalk_problems() for those controls. Run against the docs as they were before this task, the audit fails on every drift item listed above.

Verification
- macOS (Python 3.14.5) and Linux linux-vm-a (Python 3.12.3): test_documentation_audit (17), test_requirement_crosswalk, test_scripting_examples OK; Linux also test_architecture_requirements OK; macOS also catalogue parser, bundle, specification, architecture requirements, end-to-end workflows and CLI gate OK. test_architecture_links has only its known baseline README icon doc-copy error. check_architecture (including link and requirement-document checks), validate_bundle and git diff --check pass.

Limitations: phrase-based stale-label detection catches the labels found in this audit and any reintroduction of them, not every possible future wording; prose claims without commands, options, fields or codes are reviewed by hand. No evidence capture was stored (the logs are small and summarized here).
<!-- /task-completion: 19.05 cycle=ce2546dcbc69493186001806acce90e3 ce9bce896cab5da85a95d91008e58ee3617c951d3f07f6438b5ea4c06cb6c4b0 -->

<a id="todo-g19-1"></a>
## G19.1 — Accept the integrated Ledgislate feature set

### Completion recorded 2026-10-19T05:46:42+00:00

Canonical task: [G19.1](TASKS.md#todo-g19-1). Recorded at HEAD `3028486d24cfafaa644539bdb0202cd8ee2845b1`.

<!-- task-completion: G19.1 cycle=1e6aeb8a89a649bfae25152772ebaaec 15b0c9ecdbcecc6dad350567b1848b61f02474feb45d3770280a90407174c912 -->
Release-acceptance sequence qualified through its public boundary.

Implementation
- tests/test_acceptance_gate.py tells one story in one repository and state root with real ledgislate processes and api.v1-only scripts: message, file and directory evidence make the case ready; an integration-only edit keeps unit (impact, refresh); a reset's late result stays historical; a requalifying batch built through api.v1 is previewed and applied by the JSON CLI and replayed through the API with the same fingerprint; a wrapped commit is finalized once; with hooks installed a prepared amend made by plain Git is finalized by post-commit, lineage relates the commits and the original receipt is unchanged; maintenance deletes finalized payloads while history keeps every recorded fact, verify --payloads passes, and a backup restored to a new root verifies.
- tools/run_acceptance_gate_checks.py runs it with the members' product modules (test_end_to_end_workflows, test_operation_traces, test_git_mode_matrix, test_scripting_equivalence, test_cli_recording) from source and from a wheel built from the extracted sdist and installed offline. doc/acceptance-gate.md documents the gate and lists outstanding release-platform rows separately; doc/testing.md, doc/index.md and MANIFEST.in updated. Test harness changes: the end-to-end fixture split (WorkflowFixture) with options placed before `--`; Git-matrix rows made explicit so the runner's static inventory sees them.

Verification (evidence cap_640e2e08c63e2e9ce23c86930419c152)
- Attempt 001 on macOS and Linux failed before running tests (static inventory missed generated Git-matrix rows); preserved.
- Attempt 002: macOS (Python 3.14.5, git 2.54.0) 54/54 source and 54/54 installed; Linux linux-vm-b (Ubuntu aarch64, Python 3.12.3, git 2.43.0) 54/54 source and 54/54 installed.
- Source-only rows: test_documentation_audit (17), test_requirement_crosswalk, test_architecture_requirements, check_architecture and validate_bundle OK.
- Git mode matrix with Apple Git 2.50.1: 25/25 on the current code.
- Reused: the abrupt-death matrix from 19.04 (cap_971fe8f9f42813908d97fec3edba84c3), whose product code is unchanged; the members 19.01-19.05 are complete with their own evidence.

Outstanding release-platform rows (blockers for sequence 20, not passes): only macOS arm64 and Linux aarch64 with Git 2.54.0, 2.50.1 and 2.43.0 were executed; execution capture is Linux-only; the Node.js copied example ran on macOS only; R35 (real end-to-end, platform and exact-artifact acceptance) is owned by the release tasks and claims no witness.
<!-- /task-completion: G19.1 cycle=1e6aeb8a89a649bfae25152772ebaaec 15b0c9ecdbcecc6dad350567b1848b61f02474feb45d3770280a90407174c912 -->

<a id="todo-20-01"></a>
## 20.01 — Execute the declared runtime and platform matrix

### Completion recorded 2026-10-20T06:10:49+00:00

Canonical task: [20.01](TASKS.md#todo-20-01). Recorded at HEAD `739b4000be5e63ab571e5548ddf240c0f49a6e3f`.

<!-- task-completion: 20.01 cycle=5a205cccba5a469f9c21ec05b5c32771 8f94d8a22f8eeb80a4f4e743355936ab042a7fd34d2bdb4bac8b71e99e09c742 -->
20.01 — Execute the declared runtime and platform matrix: completed.

Implementation
- tools/run_platform_row.py executes one host/interpreter/Git row with the row's own interpreter. It snapshots tracked plus unignored checkout files outside the source tree, then runs the installed workflows (tools/run_acceptance_gate_checks.py under --build-python: source run plus wheel built from the extracted sdist and installed offline). Next it runs full discovery of every tests/test_*.py module through the shared tools/checks journal worker, with LEDGISLATE_INSTALLED_PYTHON set to that exact wheel's venv. It retains host/OS release, interpreter, Git, /bin/sh, filesystem, euid and inherited-signal identities, commands, logs, per-case outcomes, and before/after input manifests. A row passes only if every case passed, the installed workflows passed and the inputs were unchanged. Skips declared in tests/platform_support.py (execution capture off Linux; non-UTF-8 names where the filesystem refuses them) count only when the row's interpreter confirms the host refusal, and such a row is reported qualified_except_unsupported, never as a pass. A missing or mismatched build interpreter, or a narrowed --module run, never passes. The tool restores SIGINT/SIGQUIT that background shell jobs inherit as ignored.
- doc/platform-matrix.md: run instructions, executed rows, unexecuted rows, and per-adapter Git commands and settings with the first Git version for each (verified against Git release notes and docs at each tag), plus OS/shell requirements. README, operations, security, acceptance-gate, testing, verification-harness, workspace-capture, tools/README and index updated; MANIFEST.in ships the new files.
- Defects exposed by the rows and fixed:
  - Bootstrap probe denied stdlib optional imports (3.11 copy -> org.python.core; 3.12 platform -> _wmi).
  - adapters/git/verify.patch_ids ran git patch-id without the shared timeout or typed errors.
  - security.md overclaimed offline partial-clone inspection: GIT_NO_LAZY_FETCH is honoured only from Git 2.45, and Ubuntu ships 2.43.
  - tools/checks process-group signals raised EPERM on macOS for zombie-only groups.
  - Hook-running fixtures (GitFixture, WorkflowFixture, operation traces) wrote __pycache__ into the tested src, which broke foundations_integration.
  - Stale foundations_integration expectations.
  - A /var alias in test_foundations_runner.
  - An ext4 timestamp-granule race in the ABA ctime test (limit documented).
  - The architecture link copy omitted assets/.
  - ~120 macOS execution-capture tests failed instead of declaring the Linux-only capability; test_cli_envelopes now asserts the typed off-Linux refusals.
- Regressions: tests/test_platform_matrix.py (tool accounting in a real checkout, declared-capability rules, inherited ignored SIGINT, host declarations, bounded patch-id); test_check_process GroupSignals (real zombie group plus a lasting EPERM).

Verification (final inputs: manifest 217f69c9747bdee645e4d1873c4856920aba84e4f0e3f58ecd0ffc3485c644c9, 817 files = 739b400 plus this task's changes; every row's inputs unchanged during its run)
Command: <row python> -B tools/run_platform_row.py --timeout 43200 --output-dir <new> --build-python <same-version venv, setuptools>=77> [--git <abs>]
- Ubuntu 24.04.4 aarch64 (Lima VM, Linux 6.8.0-134, ext4, dash), CPython 3.11.15 (minimum supported; python.org source build), Git 2.43.0: passed. Installed workflows passed; full discovery 2066/2066 passed.
- Ubuntu 24.04.4 aarch64, Python 3.12.3, Git 2.43.0: passed. Installed passed; 2066/2066 passed.
- macos-host-a (APFS), Python 3.11.17, Git 2.54.0: qualified_except_unsupported. Installed passed; 1944 passed; 122 host-confirmed declared skips (121 execution capture, 1 non-UTF-8 names); no other nonpassing outcome.
- macos-host-a (APFS), Python 3.14.5, Apple Git 2.50.1: qualified_except_unsupported, with the same counts.
- All rows ran as euid 501.
- After the post-run results edit of doc/platform-matrix.md: test_documentation_audit, test_architecture_links, test_requirement_crosswalk and test_platform_matrix (50 tests) OK, and tools/check_architecture.py ok. The only other file differing from the tested snapshot is tracker state (task-state.json, from the Queuetie note).
Evidence: tools/evidence_store.py record 20.01 $TMPDIR/l2001-evidence-final -> cap_d9e7350447755bc949490dec5f6bf406. It holds reports, journals, logs, installed reports and wheels for all four rows. Interrupted and scouting attempts on older inputs are kept on the hosts and are not claimed.

Limitations and open rows (not claimed): any OS other than macOS 26.6 / Ubuntu 24.04 (native Windows cannot load the runtime: fcntl); x86_64; Python 3.13 and unlisted versions (3.12 on macOS, 3.14 on Linux); Git other than 2.43.0, 2.50.1 and 2.54.0; non-local filesystems; root; execution capture and non-UTF-8 names on macOS (refused). The Linux rows ran in Lima VMs (real kernel, local ext4). Exact-artifact acceptance belongs to the later release tasks.
<!-- /task-completion: 20.01 cycle=5a205cccba5a469f9c21ec05b5c32771 8f94d8a22f8eeb80a4f4e743355936ab042a7fd34d2bdb4bac8b71e99e09c742 -->

<a id="todo-20-02"></a>
## 20.02 — Build complete source distributions and isolated installations

### Completion recorded 2026-10-20T09:34:12+00:00

Canonical task: [20.02](TASKS.md#todo-20-02). Recorded at HEAD `3e8248b1820cda76fafaa5a2bed347aec0e2af4c`.

<!-- task-completion: 20.02 cycle=f789aaa5e9314c97b01e3af0ab26f1c3 d11644fd3c32ff66488c92a585246d6385d26a32842451e0d3a6df7f9815646d -->
20.02 — Build complete source distributions and isolated installations: completed.

Implementation
- tools/build_release.py builds every distribution from one frozen copy of the maintained inputs: the tracked files (git ls-files), carrying Git's 0644/0755 modes, copied outside the checkout. Tracked caches, tracker locks (.task-lock/.task-state.lock) and verification/ files are refused. The distributed set must include src, tests and fixtures, doc, spec schemas, examples, tools and the Queuetie records (TASKS.md, TODO.md, DONE.md, task-state.json, task-policy.json, queuetie.toml). Only codette.toml, the local agent-runner config, is excluded. Queuetie itself is not included.
- Artifacts and checks:
  - Source ZIP: deterministic (sorted, fixed timestamp, Git modes); members must equal the distributed inputs by bytes and mode.
  - sdist: python -m build --sdist --no-isolation under a complete MANIFEST.in; members equal the inputs by bytes and mode, plus only setuptools' PKG-INFO, setup.cfg and egg-info.
  - Wheel: built from the safely extracted sdist; payload is exactly src/ledgislate plus dist-info, pure py3-none-any, entry point ledgislate.wiring:main, top level ledgislate, full RECORD verified; no tests, tools or Queuetie.
  - Declarations: no runtime or optional dependencies, no license field, file or classifier, Requires-Python >=3.11, build requires only setuptools>=77.
  - Offline install (pip --isolated --no-index --no-deps) into a fresh venv outside every tree; installed files must equal the wheel runtime, with no dependency, queuetie or tools module.
  - Smoke: the installed console runs --version, capabilities, init and verify.
  - Complete suite: runs from the extracted sdist through the tools/checks journal, with LEDGISLATE_INSTALLED_PYTHON set to that exact wheel's venv.
  - Installed acceptance: the acceptance modules run against the installed wheel.
  - Unchanged: the checkout inputs, the frozen copy and the artifacts are rechecked at the end.
- Fixed: tools/foundations verify_wheel (G00.1) expected entry point ledgislate.cli:main while pyproject declares ledgislate.wiring:main, so it rejected every real wheel; the expectation and its fixture are corrected.
- Regressions: tests/test_release_build.py (11 tests: Git-mode authority, refusal of tracked caches/locks/evidence, distributed set, real declarations, deterministic ZIP, changed/missing/extra/forbidden detection, sdist generated-metadata rule, wheel payload/dependency/license/RECORD and metadata checks).
- Docs: doc/release-build.md (method and executed builds), testing, tools/README, README, index.

Verification. Maintained inputs: 820 tracked files, manifest digest 37db0a066251f237…; 819 distributed. The checkout was at 3e8248b plus this task's changes (new files intent-added). The only later changes are the doc/release-build.md results section and tracker state.
Command: <python3.11> -B tools/build_release.py --output-dir <new abs> --build-python <3.11 venv with build, setuptools>=77>
- Ubuntu 24.04.4 aarch64, CPython 3.11.15, setuptools 79.0.1: PASSED.
  - Source ZIP: 819 members equal, sha256 b1211165….
  - sdist: 826 = 819 equal + 7 generated.
  - Wheel: 133 runtime files, no problems.
  - Offline install and smoke passed (ledgislate 0.1.0).
  - Complete suite from the extracted sdist: 2077/2077 passed.
  - Installed acceptance passed; inputs and artifacts unchanged.
- macos-host-a, Python 3.11.17, setuptools 84.0.0: PASSED.
  - Same checks; the source ZIP is byte-identical to Linux.
  - Complete suite: 1955 passed + 122 host-confirmed declared skips (execution capture: Linux only; non-UTF-8 names: APFS); no other nonpassing outcome.
  - Installed acceptance passed.
- The sdist and wheel bytes differ between hosts (setuptools timestamps and versions); each was verified against the same inputs.
- After the doc results edit: test_documentation_audit, test_architecture_links and test_release_build OK; tools/check_architecture.py ok.
Evidence: tools/evidence_store.py record 20.02 $TMPDIR/l2002-evidence -> cap_7d8f556bfd7b63e0666d29e47afa5a50 (both reports, logs, journals, artifacts). Smoke-only and superseded attempts are kept under $TMPDIR/l2002-scout and not claimed.

Limitations: building from the extracted sdist needs the declared build dependency (setuptools>=77, plus the build frontend used here) provisioned beforehand; no network was used. No license was added (owner decision pending). The external checksum of the delivered archive and exact-artifact acceptance belong to task 20.03.
<!-- /task-completion: 20.02 cycle=f789aaa5e9314c97b01e3af0ab26f1c3 d11644fd3c32ff66488c92a585246d6385d26a32842451e0d3a6df7f9815646d -->

<a id="todo-20-03"></a>
## 20.03 — Verify the exact delivered archive and retained qualification evidence

### Completion recorded 2026-10-20T10:43:12+00:00

Canonical task: [20.03](TASKS.md#todo-20-03). Recorded at HEAD `909980d1707a458cbc8b692187a77f3aa678c6f5`.

<!-- task-completion: 20.03 cycle=3ce69d45c9da4586a77eda21e30f7654 3b56fd0388096d2c676f3ec1023513fb473bcaef71e77ce1399e489601f9299c -->
20.03 — Verify the exact delivered archive and retained qualification evidence: completed.

Implementation
- tools/verify_archive.py verifies a delivered source ZIP against the inputs.json (tested-input manifest) of a build whose tests passed:
  - external checksum: archive size and SHA-256 written to <archive>.sha256 and report.json in the output directory, never inside the archive; optional --expected-sha256;
  - ZIP member safety: exactly one root; relative paths with no .., backslash, NUL or empty part; only ordinary 0644/0755 files (no links, devices, directories, setuid or world-write); no duplicates, case-fold collisions or encryption; stored/deflated only; CRC verified; size bounds;
  - source-versus-tracker difference report (differences.json): every production input must equal the tested bytes and mode, with nothing missing or added and no caches, locks, evidence or codette.toml. Only TASKS.md/TODO.md/DONE.md/task-state.json may differ, each reported as tracker-only with both identities and a unified diff;
  - fresh extraction into a new directory, which must equal the members;
  - final structural checks on the extraction: Queuetie check --strict-evidence --generated (external launcher; an unavailable launcher fails), tools/check_architecture.py, 15 artifact-sensitive test modules, and an sdist/wheel built from a copy of the extraction (wheel payload equal to the delivered runtime) installed offline and smoke-tested; optional --complete runs the whole suite;
  - archive and extraction unchanged.
- tools/build_release.py --archive-only rebuilds the delivered ZIP after a tracker-only closure; such a report never passes on its own.
- Regressions: tests/test_archive_verify.py (11 tests with real ZIPs: unsafe member shapes, duplicates, encryption, checksum line, tracker-only vs production differences including mode, forbidden members, extraction).
- Docs: doc/archive-verification.md (procedure and checks), testing, tools/README, release-build, index.

Verification (executed procedure)
1. Tested build: tools/build_release.py on Ubuntu 24.04.4 aarch64, CPython 3.11.15, setuptools 79.0.1. Production inputs: 823 tracked files (manifest a87bf038…), 822 distributed; the checkout was at 909980d plus this task's changes. PASSED, including the complete suite from the extracted sdist (2088/2088) and installed acceptance. Tested ZIP sha256 1c83912c…. Its inputs.json and frozen tracker bytes are kept.
2. Tracker-only closure update after testing: Queuetie note 01c699c6 (task-state.json only).
3. Delivered archive rebuilt on macOS with --archive-only: ledgislate-0.1.0-source.zip, sha256 750f026695b4b46bc7471e2ddd72570b62ebf3d034011d8e801e4d021b2d8056 (checksum file outside the archive).
4. tools/verify_archive.py against the tested inputs, with --expected-sha256 computed independently by shasum/sha256sum:
   - macos-host-a, Python 3.11.17: PASSED.
     - checksum matched; member safety clean;
     - 0 production differences, 818 production inputs unchanged; tracker-only task-state.json, whose diff is exactly note 01c699c6;
     - fresh extraction equal;
     - Queuetie strict generated check ok; architecture ok;
     - 15 artifact modules passed;
     - build/wheel equality, offline install and smoke (ledgislate 0.1.0) passed;
     - unchanged.
   - Ubuntu 24.04.4, CPython 3.11.15: PASSED, same results. A first attempt failed at the Queuetie step because the VM had no launcher (kept); the rerun used a clean copy of the external Queuetie checkout at 08f519db, outside Ledgislate.
5. After verification, the checkout differs from the tested inputs only in task-state.json (later notes). This completion and later closures are tracker-only too.
Evidence: tools/evidence_store.py record 20.03 $TMPDIR/l2003-evidence -> cap_bbae9b6bec04ff7014fda2068235919a (tested report, journal and inputs, tested tracker bytes, the delivered ZIP and checksum, both verification reports and difference reports, the failed first Linux attempt, the Queuetie identity).

Limitations: the archive verified here precedes 20.04 (handoff docs) and G20.1. Those will change production docs and tracker records, so the documented procedure (tested build, tracker-only closure, --archive-only, verify_archive) must be repeated for the final delivery. Results are kept in evidence and completion notes, not in the verified documents.
<!-- /task-completion: 20.03 cycle=3ce69d45c9da4586a77eda21e30f7654 3b56fd0388096d2c676f3ec1023513fb473bcaef71e77ce1399e489601f9299c -->

<a id="todo-20-04"></a>
## 20.04 — Close evidence-backed tasks and publish the operational handoff

### Completion recorded 2026-10-20T10:54:47+00:00

Canonical task: [20.04](TASKS.md#todo-20-04). Recorded at HEAD `5ff5dd6d5e283272275590f9ba7388e191498a40`.

<!-- task-completion: 20.04 cycle=f588c50019ab4e7eb2bf5490bed6f11d 22c18a80f4989b75bf0ff4097d12d61b2d8eb1a24e2ecf853051285c48457731 -->
20.04 — Close evidence-backed tasks and publish the operational handoff: completed.

Implementation
- doc/handoff.md, the operational handoff, with exact commands for:
  - installation: offline wheel install into a venv, or pip install . from source; platform matrix limits; no license chosen;
  - state backup and restore: backup, verify --payloads, diagnose, restore into a new root, rebind; plus recover/rebuild;
  - hook installation, status, removal and spool recovery: hooks spool/replay/discard; action reconcile when the spool could not be written;
  - reviewed resets: --dry-run, then --expect-revision/--expect-policy;
  - rule maintenance: GATES.md and ledgislate.toml, rules test, reviewed policy refresh with explicit --accept-narrowing KIND:SUBJECT, impact, check;
  - release records: strict Queuetie check and closure audit.
  Linked from README and the docs index.
- tests/test_handoff.py (5 tests): runs every handoff workflow through the real ledgislate executable against a real repository and state root, and requires each executed command shape to appear in the handoff. It found that `impact` on a repository case needs --repository; the handoff was corrected.
- tools/audit_closure.py, a read-only closure audit through the external Queuetie launcher plus the in-repo catalogue parser:
  - the strict check and its warnings;
  - every task's completion history, flagging completion messages that are missing, shorter than 120 characters or without recorded verification; reopen cycles counted, never rewritten;
  - every sequence and gate, with violations for a gate closed over unfinished members or a task closed before its prerequisites; pending work listed, not waived;
  - an optional deliverable-manifest comparison split into production and tracker-only changes.
  tests/test_closure_audit.py has 7 tests with a stand-in launcher.
- tools/verify_archive.py's artifact-sensitive set now includes test_closure_audit and test_handoff. Testing, tools/README and archive-verification docs updated.

Verification (macos-host-a, Python 3.14.5 unless stated)
- test_handoff, test_closure_audit, test_archive_verify, test_documentation_audit (handoff commands and options against the CLI), test_architecture_links (handoff links), test_requirement_crosswalk, test_release_build: 74 tests OK. tools/check_architecture.py ok.
- Remaining-work views: `queuetie sync` result ok; TODO.md and task-state.json byte-identical before and after (already current).
- Closure audit on the live tracker:
  - strict check ok, no warnings;
  - 137 tasks, 135 complete, 23 sequences;
  - 0 violations, 0 flagged completions; the shortest completion message is 2118 characters, with commands and outcomes;
  - reopen histories intact for 00.04, G00.1 and 01.01 (two completions and one reopen each);
  - pending: 20.04, G20.1.
- Deliverable manifests: build_release --archive-only (Python 3.11.17) compared with the 20.03 tested inputs. Production changes are exactly this task's 10 files (README.md, doc/archive-verification.md, doc/handoff.md, doc/index.md, doc/testing.md, tests/test_closure_audit.py, tests/test_handoff.py, tools/README.md, tools/audit_closure.py, tools/verify_archive.py). Tracker-only: DONE.md, TASKS.md, TODO.md, task-state.json. 813 unchanged. Since then the checkout differs only in task-state.json (progress note).
Evidence: tools/evidence_store.py record 20.04 $TMPDIR/l2004-evidence -> cap_5a2ee219fe378e639628e0ff8658d411 (closure-audit.json, per-sequence listing, current deliverable manifest and archive-only report).

Limitations: no unavailable required row was waived; the platform matrix keeps every unexecuted row as not claimed. The archive verified in 20.03 predates this task's production changes, so G20.1 must rerun the tested build and verify_archive procedure on the final inputs. Completion-message adequacy is checked mechanically (length, recorded verification) plus manual review of the shortest records, not by re-executing every task's acceptance.
<!-- /task-completion: 20.04 cycle=f588c50019ab4e7eb2bf5490bed6f11d 22c18a80f4989b75bf0ff4097d12d61b2d8eb1a24e2ecf853051285c48457731 -->

<a id="todo-g20-1"></a>
## G20.1 — Accept the complete verified Ledgislate release

### Completion recorded 2026-10-20T16:09:14+00:00

Canonical task: [G20.1](TASKS.md#todo-g20-1). Recorded at HEAD `388461bad2e5caae04fbc5f5f51c493f8e7a1c2d`.

<!-- task-completion: G20.1 cycle=3a66493ab0c947ffafe228795dea1bd3 4d5fb67d98888cf14015345b3bf3257d7b46dc44a87242fdfaff38b10b8cf0ce -->
G20.1 — Accept the complete verified Ledgislate release: completed.

Members: 20.01 (platform matrix), 20.02 (release build), 20.03 (delivered-archive verification) and 20.04 (handoff and closure audit) are complete, each with its own evidence. G19.1 is complete.

Gate implementation
- doc/release-gate.md: the gate procedure (final production inputs; tested build; tracker-only closure; delivered archive; verify_archive --complete on every claimed row; closure audit), members, reuse rule and where results are kept. Linked from the docs index, testing and README (which now points release status at G20.1 instead of saying "pending").
- Requirement R35 (real end-to-end, platform and exact-artifact acceptance) now cites focused release tests: test_platform_matrix, test_release_build, test_archive_verify and test_closure_audit. Its integrated witnesses are test_acceptance_gate and test_handoff. tests/test_requirement_crosswalk.py applies the normal focused-plus-integrated rule to R35 and still requires a release-task owner. The doc/requirements.md row was regenerated with the architecture formatter; prose updated there and in acceptance-gate.md.
- Checks after these changes: test_requirement_crosswalk, test_documentation_audit, test_architecture_links, test_architecture_requirements and test_handoff OK; tools/check_architecture.py ok.

Gate procedure as executed
1. Final production inputs: 828 tracked files (manifest b7196f15…), 827 distributed. The checkout was at 388461b plus the gate's changes. The runtime package is unchanged since 3e8248b (20.01), so the 20.01 platform rows' runtime results still apply.
2. Tested build: tools/build_release.py, Ubuntu 24.04.4 aarch64, CPython 3.11.15, setuptools 79.0.1. PASSED:
   - declarations: no dependency or license claim;
   - ZIP/sdist members equal by bytes and mode;
   - wheel payload equal to the runtime;
   - offline install and smoke;
   - complete suite from the extracted sdist: 2100/2100;
   - installed acceptance;
   - unchanged.
3. Tracker-only closure: Queuetie note 76b67b97 (task-state.json only).
4. Delivered archive: build_release --archive-only on macOS, ledgislate-0.1.0-source.zip, sha256 76ee3b3bf8acb853f91669b20d2726a2504cad56b24b4809581d8156cb21e388, recorded outside the archive.
5. tools/verify_archive.py --complete against the tested inputs.json, with --expected-sha256, on every claimed row (interpreter and Git recorded per row):
   - Ubuntu 24.04.4 aarch64, CPython 3.11.15, Git 2.43.0: PASSED; complete suite 2100/2100.
   - Ubuntu 24.04.4 aarch64, Python 3.12.3, Git 2.43.0: PASSED; complete suite 2100/2100.
   - macos-host-a, Python 3.11.17, Homebrew Git 2.54.0: PASSED; complete suite 1978 passed + 122 host-confirmed declared skips (121 execution capture, Linux only; 1 non-UTF-8 names, refused by APFS).
   - macos-host-a, Python 3.14.5, Apple Git 2.50.1: PASSED; same counts.
   Every row:
   - checksum matched; ZIP member safety clean;
   - 0 production differences, 823 production inputs unchanged; tracker-only task-state.json (exactly note 76b67b97);
   - fresh extraction equal;
   - Queuetie check --strict-evidence --generated on the extraction ok (external launcher at 08f519db; clean copies in the Linux VMs); architecture ok;
   - 255 artifact-sensitive cases passed;
   - wheel built from the extraction equal to the delivered runtime; offline install and smoke (ledgislate 0.1.0) passed;
   - archive and extraction unchanged.
6. Closure audit (tools/audit_closure.py):
   - strict check ok, no warnings;
   - 137 tasks, 136 complete; only G20.1 pending before this completion;
   - 23 sequences, 0 violations, 0 flagged completions; reopen histories intact;
   - delivered vs tested manifest: 0 production changes, tracker-only task-state.json, 827 unchanged.
Consumer workflows (G19.1 acceptance story, end-to-end workflows, scripting, Git modes, operator handoff) ran inside each complete suite and in installed acceptance.

Evidence: tools/evidence_store.py record G20.1 $TMPDIR/g201-evidence -> cap_b2419840502d1b407268e158b2098870 (tested report, journal and inputs; tested tracker bytes; delivered ZIP with checksum and build report; all four verification reports with row identities; closure audit). Earlier member evidence: cap_d9e7350447755bc949490dec5f6bf406 (20.01), cap_7d8f556bfd7b63e0666d29e47afa5a50 (20.02), cap_bbae9b6bec04ff7014fda2068235919a (20.03), cap_5a2ee219fe378e639628e0ff8658d411 (20.04). Failed and superseded attempts are kept with their member tasks' evidence.

Claims and limitations: the release is claimed only for the four executed rows above. Every unexecuted row in doc/platform-matrix.md stays unclaimed and remains a blocker for any release that names it: other OSes including Windows, x86_64, Python 3.13 and unlisted versions, other Git versions, non-local filesystems, running as root, and run/non-UTF-8 names on macOS. No license was added; that is the owner's decision. No planned capability is reported as implemented: the documentation audit passed on these inputs. This completion and its commit change only tracker records (TASKS.md, TODO.md, DONE.md, task-state.json) relative to the verified archive.
<!-- /task-completion: G20.1 cycle=3a66493ab0c947ffafe228795dea1bd3 4d5fb67d98888cf14015345b3bf3257d7b46dc44a87242fdfaff38b10b8cf0ce -->

<a id="todo-23-01"></a>
## 23.01 — Withdraw evidence explicitly through the CLI and API

### Completion recorded 2026-10-20T22:06:08+00:00

Canonical task: [23.01](TASKS.md#todo-23-01). Recorded at HEAD `e586226eb9d668b777a1bc7ae7538f7fb24035b7`.

<!-- task-completion: 23.01 cycle=7ac861ddc5054e4a94570d5d4331b895 a2cd25ee6fc2eb0616871a20b7244e5e2e282c281c9b8b404cc2a3dd55482dc4 -->
Evidence withdrawal through the CLI (`ledgislate evidence withdraw --capture ID --reason TEXT`) and the Python API (`Ledger.preview_withdrawal`, `Ledger.withdraw`).

Implementation
- `services/withdrawals.py`: the preview lists every case whose results cite the capture: the results and current selections that lose support, the gates that become not ready, `ready_before`/`ready_after`, and the cases that stop being ready. All of this comes from the existing `domain.readiness.assess`, not a new rule. Finalized/closed cases are reported as `historical` with the action uses that relied on the evidence; imported cases as `imported`. Apply requires the preview fingerprint or the exact `{qualification: revision}` (`--expect-preview` / `--expect-revision Q=N`), both rechecked under the writer lock; a mismatch is a `conflict` that writes nothing. The withdrawal is published as one idempotent request (the request ID binds capture and reason): open cases record the affected results via `domain.withdrawal.withdraw_results`; finalized and imported cases are never rewritten.
- Storage: the existing append-only withdrawal record now also keeps the request ID; `load_withdrawals`; Ledger port and FileLedger `withdraw_evidence`/`withdrawals`. Nothing is deleted or undone in place, and a second withdrawal conflicts. A publication interrupted after the record is written can be completed only by the same request ID.
- `history` (CLI and API) adds an `evidence_withdrawal` event with its reason for each result that cites a withdrawn capture, including in finalized cases; the `evidence` view shows `withdrawn` with the reason. Withdrawn captures are refused by batch preview/apply (Python and `ledgislate apply`).
- CLI command ID `evidence.withdraw`, help and shell completion (bash and fish now handle a command that has both its own options and a subcommand). The new frozen API values are exported and registered in `tools/architecture/reports.py`.
- Docs: `doc/evidence.md` (Explicit withdrawal), `doc/cli.md`, `doc/api.md`, `doc/cases.md`, `doc/testing.md`, `README.md`.

Checks run (macOS host, Python 3.14.5, 2026-10-20)
- `tests/test_evidence_withdrawal.py` (10 tests, real state root, public CLI dispatcher and `api.v1`) OK. It covers:
  - CLI preview/apply and API preview/apply;
  - exact retries replayed, and request-ID reuse with another reason refused;
  - stale previews and revisions refused without writes;
  - a capture shared by two results of one case and a result of a second case;
  - refusal to attach a withdrawn capture (API and `apply`);
  - a finalized case that stays byte-identical, with its action uses reported;
  - hostile reason text stored exactly and escaped in human output, with ASCII JSON;
  - an interrupted publication;
  - malformed input.
- New `test_api_v1` detachment witness and extended `test_cli_input` completion checks. The 17 affected modules (204 tests) pass.
- `tools/check_architecture.py` ok; `tools/validate_bundle.py` passes; `git diff --check` clean.
- Full regression:
  - The `unittest discover` run was stopped at its time cap inside `test_fault_matrix`; the remaining modules then ran in two shards, and `test_fault_matrix` ran alone: 17 tests OK.
  - Four signal/timing tests failed only under the nohup launch (SIGINT ignored): `test_cli_envelopes` signals, `test_cli_gate`, the `test_git_commit_wrapper` interrupt test and `test_platform_matrix` SIGINT restoration. Each passed when rerun alone in the foreground.
  - The installed-distribution tests (`test_scripting_installed`, the installed `test_scripting_gate` rows) passed with `LEDGISLATE_INSTALLED_PYTHON` set to a venv holding a wheel built from this working tree.
  - `test_foundations_build`/`test_foundations_inventory` passed (27 tests) with the repo root on PYTHONPATH.

Limitations
- No full suite was completed as a single uninterrupted run; coverage came from the sharded and individual reruns above.
- No requirement row owns 04.06/23.01, so `spec/requirements.json` is unchanged.
- No Ledgislate evidence-store capture was recorded; the Queuetie note a3fa6311551448d4adcb2ebe5ec1108b holds the command outcomes.
<!-- /task-completion: 23.01 cycle=7ac861ddc5054e4a94570d5d4331b895 a2cd25ee6fc2eb0616871a20b7244e5e2e282c281c9b8b404cc2a3dd55482dc4 -->

<a id="todo-23-02"></a>
## 23.02 — Carry current results forward into successor cases

### Completion recorded 2026-10-21T00:05:14+00:00

Canonical task: [23.02](TASKS.md#todo-23-02). Recorded at HEAD `7e4581b68e3b052cf709d0f9d24404a3eeb33a14`.

<!-- task-completion: 23.02 cycle=a2938e8ae1464113ab97b63a3d534a1c 0109c963771baa5841f62e6f706b9f2dad253d8b4d2aa7ac2b364ff1fbddd6a5 -->
Successor cases carry the predecessor's current results forward (`begin --successor-of`, the batch `adopt` operation and the Python `Batch.adopt`).

Implementation
- `domain/adoption.py` `adopt()` decides per successor gate: `adopted`, `stale`, `missing` or `kept`, each with a reason. A gate is adopted only when:
  - the predecessor is `closed_finalized` and not imported; open cases, including those with an observed-unqualified action, and abandoned or unresolved cases are `missing: predecessor_<state>`;
  - both cases are under the same policy revision; otherwise every gate is `stale: policy_revision`;
  - the predecessor's *selected* result passed and clears its gate there now; reset, withdrawn, unavailable, stale, failed and superseded results are never adopted;
  - it consumed no other results, its contract is unchanged, its report epoch matches, and its exact input projection equals the successor gate's; otherwise the gate is `stale` with `inputs_changed` (with readable `changed_inputs` paths), `contract_changed`, `inputs_unknown` or `report_epoch`.
- An adopted selection is a successor result under a derived ID with the original candidate, projection, contract, origin, report proof and evidence references unchanged. A new `Adoption` record (case field `adoptions`, stored only when non-empty) links it to the source case, result, candidate, epoch and request. It stays current only while its own inputs match.
- The predecessor, its receipts and its action uses are never changed. The successor's evidence rows hold the adopted evidence for retention while the successor is open.
- CLI: `begin --successor-of` adopts by default and reports `adoption` rows; exact retries return the original decisions from the request receipt. `--no-adopt` opts out. `--predecessor-policy` freezes the predecessor's revision so a later `policy refresh` (dry run plus expectations) reconciles a new catalogue under the existing scope-decision rules. `status` adds `adopted_from`; `history` adds `adoption` events.
- Batch protocol `adopt` {qualification, from, gates?}: `from` must be the case's own predecessor, never a search. Evidence and the clock are re-read under the writer lock. The Python API adds `Batch.adopt(qualification=, predecessor=, gates=None)`.
- Docs: `doc/cases.md` (Carrying results forward), `doc/lifecycle.md`, `doc/scripting.md`, `doc/api.md`, `doc/reset.md`, `doc/cli.md`, `doc/testing.md`, `README.md`; shell-completion metadata.

Checks run (macOS host, Python 3.14.5, 2026-10-20; source inputs unchanged since these runs)
- `tests/test_successor_adoption.py`: 7 tests OK, with real Git commits through the wrapped `git commit`. They cover:
  - a commit followed by an integration-only edit (unit adopted; integration and the candidate-bound review stale, then `missing` in `check`);
  - original provenance, candidate and evidence kept, with the predecessor and its action uses unchanged;
  - `status` `adopted_from` and `history` adoption events;
  - retention holds from the open successor;
  - exact replay, and staleness after a later edit plus `refresh`;
  - an unchanged follow-up and an exact revert, then a second commit using only its own results (the predecessor's action is not counted twice);
  - open, observed-unqualified and withdrawn predecessors, and `--no-adopt`;
  - a pass rerun after a reset carried with its reset epoch;
  - a policy revision between cases, reconciled via `--predecessor-policy` and an explicit refresh;
  - adoption through the Python `Batch` (preview, apply, replay) and through `ledgislate apply` JSON, plus refusal for a case that is not the predecessor.
- The 26 affected modules (298 tests) pass. `tools/check_architecture.py` ok; `tools/validate_bundle.py` passes; `git diff --check` clean.
- Full suite, all 180 modules:
  - Run in four background shards, with the repo root on PYTHONPATH and `LEDGISLATE_INSTALLED_PYTHON` set to a venv holding a wheel built from this working tree: 720 + 765 + 616 tests, plus `test_fault_matrix` (17 OK) and the installed worker runs (OK).
  - Only the five SIGINT-dependent tests failed, because background launches ignore SIGINT (exit 2 instead of 130): `test_cli_gate` (3 entry points), `test_cli_envelopes` SIGINT, the `test_git_commit_wrapper` interrupt test and `test_platform_matrix` SIGINT restoration. All 5 pass when rerun in the foreground.

Limitations
- Results that consumed other results are reported as `missing: consumes_results` rather than adopted as a chain.
- The full suite was sharded rather than run as one discover process.
- No evidence-store capture was recorded; Queuetie note b16370e629d74800af48a2d04d0bb360 holds the outcomes.
<!-- /task-completion: 23.02 cycle=a2938e8ae1464113ab97b63a3d534a1c 0109c963771baa5841f62e6f706b9f2dad253d8b4d2aa7ac2b364ff1fbddd6a5 -->

<a id="todo-23-03"></a>
## 23.03 — Follow a repository-tracked catalogue through explicit policy refresh

### Completion recorded 2026-10-21T02:27:35+00:00

Canonical task: [23.03](TASKS.md#todo-23-03). Recorded at HEAD `cdc856dac0fd3f5b29923787f118d66ce0203dd1`.

<!-- task-completion: 23.03 cycle=0303eaf2f9bd4dfa9805a43ca9ca3fa4 bcfffd5570d5c6271caae53e8e46ed90ee3948155cfb714061e70be348ab3f8d -->
A state root can follow a repository-tracked catalogue; changes reach a case only through explicit `policy refresh`.

Implementation
- Configuration:
  - The state root's `ledgislate.toml` takes `[catalogue] tracked = "GATES.md"` and an optional `max_bytes`. These are resolved by `services.settings`, with a built-in 8 MiB ceiling that no layer can exceed.
  - The path must be repository-relative and classified (normally in `[[coverage.irrelevant]]`), so catalogue edits are not unknown input changes that would invalidate required gates; otherwise following it is refused.
  - A `ledgislate.toml` in the repository is never read, so the repository supplies no settings and cannot raise a limit.
- Reading:
  - The catalogue comes from each case's own captured candidate, by its recorded blob identity.
  - `adapters/git/blobs.py` uses `--no-replace-objects cat-file` with the type and size checked first and the bytes hashed again; no filter, textconv, hook or file-system monitor runs. Bytes the candidate already retained are used when present.
  - The Ledger port's `tracked_catalogue` finds the repository from the case context's registration.
- Comparison: `services/tracked_catalogue.py` compares the tracked catalogue with the frozen policy via `preview_refresh` and never applies anything. States: `current`, `presentation`, `pending` (with the exact changed, added and removed obligations and narrowings), `missing`, `unreadable`, `invalid`, `unsupported` or `closed`.
- CLI:
  - `begin` without `--catalogue` freezes the candidate's tracked catalogue and records `catalogue` {source, path, blob}; a catalogue missing at that candidate is refused.
  - `status` and `check` report `tracked_catalogue` without changing the frozen policy, readiness or exit status.
  - `policy refresh` without `--catalogue` applies the tracked catalogue at the case's latest candidate; the dry run shows the source. Narrowings still need `--accept-narrowing`, and semantic changes stale only the recertified contracts. The semantic and presentation policy IDs of each case remain recorded and visible.
- Docs: `doc/configuration.md` (Repository-tracked catalogue), `doc/policy-revisions.md`, `doc/security.md`, `doc/cli.md`, `doc/testing.md`, `README.md`. `tests/test_documentation_audit.py` lists `catalogue` as an interpreted table.

Checks run (macOS host, Python 3.14.5, 2026-10-20; inputs unchanged since)
- `tests/test_tracked_catalogue.py`: 8 tests OK with a real repository and a staged, tracked `GATES.md`. They cover:
  - `begin` recording the tracked blob;
  - presentation-only edits that invalidate nothing;
  - a semantic edit reported as pending, leaving the frozen policy and results untouched until refresh, after which only test/unit goes stale;
  - a narrowing (requirement weakened) on a branch, refused without and applied with the named scope decision;
  - a catalogue missing at the candidate (status `missing`, refresh and `begin` refused, explicit `--catalogue` still works);
  - a wrapped commit that resets nothing, with the successor adopting under the same policy;
  - configured smudge/clean/textconv programs that never run, a repository `ledgislate.toml` that is ignored, the state root's `max_bytes` and the built-in ceiling;
  - strict configuration.
- The affected modules pass (22 modules, 275 tests, plus the documentation audit and weight-limit modules). `tools/check_architecture.py` ok; `tools/validate_bundle.py` passes; `git diff --check` clean.
- Full suite, 181 modules:
  - Run in four background shards, with the repo root on PYTHONPATH and `LEDGISLATE_INSTALLED_PYTHON` set to a venv holding a wheel built from this working tree: 712 + 773 + 624 tests plus the installed worker runs (OK).
  - The only failures were the 5 SIGINT-dependent tests, because background launches ignore SIGINT: `test_cli_gate` (3 entry points), `test_cli_envelopes` SIGINT, the `test_git_commit_wrapper` interrupt test and `test_platform_matrix` SIGINT restoration. All 5 pass in the foreground.
  - The `test_fault_matrix` shard reached the 2 h time limit after 11 passing tests; its remaining 6 then passed via nohup, so all 17 pass.

Limitations
- Only the catalogue is followed; input rules stay in the state root.
- The tracked blob identity is reported in responses, while the case durably records the resulting semantic and presentation policy IDs.
- No evidence-store capture was made; Queuetie note 2d6fa154d54c4f11b59c936a391547fe holds the outcomes.
<!-- /task-completion: 23.03 cycle=0303eaf2f9bd4dfa9805a43ca9ca3fa4 bcfffd5570d5c6271caae53e8e46ed90ee3948155cfb714061e70be348ab3f8d -->

<a id="todo-24-01"></a>
## 24.01 — Declare per-gate path exclusions with reasons

### Completion recorded 2026-10-21T04:40:30+00:00

Canonical task: [24.01](TASKS.md#todo-24-01). Recorded at HEAD `705edec88f0ca3c9b4abe9758a5c4af0e02c484d`.

<!-- task-completion: 24.01 cycle=43d13eb133f24770925ec92122d0a629 22bb7a8d308ec3a9f55cddd23aba1f63beb21fb2f5453d7c66065cb3406f7996 -->
Per-gate path exclusions with reasons, as part of each gate's frozen input contract.

Implementation
- Catalogue: a declared-mode gate's `inputs.exclude` is a list of `{include: [selectors], reason}` rules. They use the existing deterministic selector grammar (glob strings or literal/prefix/glob/literal_base64 objects), need a written reason of at least 10 characters, and are refused outside declared mode. They are stored as `InputExclusion` values (registered in the codec together with `Selector`) in `InputContract.exclude`.
- Contract: exclusions join the gate's `inputs` contract aspect only when present. Adding, removing or changing one is a policy revision that recertifies that gate; gates without exclusions keep their exact earlier contract identity.
- Semantics: an exclusion classifies only paths that no input set and no global `coverage.irrelevant` rule names, and only for its own gate. It never removes the gate's own set inputs or a global input; such overlaps are reported and the path stays an input. Every other unclassified path keeps the conservative unknown-change fallback. This is applied in three places:
  - `domain.coverage.classify`, which filters unknown paths per gate and adds `excluded` and `exclusion_overlaps` to the classification;
  - `services.invalidation.gate_projections`, which builds per-gate unclassified projection entries;
  - the shared evaluator, which filters the candidate's unknown inputs by the gate's own exclusions.
- Explanations: rules are named `GATE#exclude[N]`.
  - `impact` rows add `excluded` (path, rule, reason) and mention it in the text.
  - `status` rows add `exclusions` for the current candidate.
  - `rules test` fixture gates accept `exclude`, and results list `exclusions`, including overlaps. The `test_cli_analysis` and `test_cli_input` expectations now include that key.
- Docs: `doc/rule-language.md` (Per-gate exclusions), `doc/invalidation.md`, `doc/format.md`, `doc/configuration.md`, `doc/testing.md`, `README.md`.

Checks run (macOS host, Python 3.14.5, 2026-10-20; inputs unchanged since)
- `tests/test_gate_exclusions.py`: 10 tests OK. They cover:
  - directory (`docs/**`) and pattern (`**/*.md`) exclusions naming the rule and reason;
  - declared and shared-set inputs, plus a global input (`.gitattributes`), never excluded, with overlaps reported;
  - unclassified and globally irrelevant paths;
  - contract identity, unchanged for gates without exclusions, and malformed rules refused;
  - with a real repository, `impact`, `check` and `status` naming the rule, and a declared input matching a pattern that still stales the gate;
  - a policy refresh that removes and then adds an exclusion (stale, rerun, unknown versus current);
  - `rules test` fixtures with exclusions, overlaps, mismatches and invalid rules.
- The 29 affected modules (389 tests, including `test_invalidation_performance`) pass. `tools/check_architecture.py` ok; `tools/validate_bundle.py` passes; `git diff --check` clean.
- Full suite, 182 modules:
  - Run with the repo root on PYTHONPATH and `LEDGISLATE_INSTALLED_PYTHON` set to a venv holding a wheel built from this working tree. Three background shards ran 662 + 779 + 678 tests plus the installed worker runs (OK).
  - The only failures were the 5 SIGINT-dependent tests, because background launches ignore SIGINT; all 5 pass in the foreground.
  - `test_fault_matrix` ran as a separate nohup shard: 17 tests OK.

Limitations
- A pattern without a slash is not implicitly recursive (use `**/*.md`), as in the existing grammar.
- Adding an exclusion is not treated as a narrowing that needs a scope decision; it is an ordinary policy revision that recertifies the gate.
- No evidence-store capture was recorded; Queuetie note c7e678ff6fef4717a3ae23456cc61457 holds the outcomes.
<!-- /task-completion: 24.01 cycle=43d13eb133f24770925ec92122d0a629 22bb7a8d308ec3a9f55cddd23aba1f63beb21fb2f5453d7c66065cb3406f7996 -->

<a id="todo-24-02"></a>
## 24.02 — Ignore whitespace- or comment-only changes per gate through versioned normalizers

### Completion recorded 2026-10-21T06:18:56+00:00

Canonical task: [24.02](TASKS.md#todo-24-02). Recorded at HEAD `a82853f8c2aa9f81e73673f9515fdcc850087d4f`.

<!-- task-completion: 24.02 cycle=26a1116f887f422e92af0844a4a3fb8b fdda1b96f3bfba231652e81d4f5a7f66c3c223b4e2760aaef9afa6f58da55e1c -->
Per-gate, opt-in, versioned content normalizers that ignore whitespace-only or comment-only edits conservatively.

Implementation
- Catalogue: a declared-mode gate's `inputs.normalize` is a list of `{include: [selectors], normalizer: "name@version"}` rules (`InputNormalization`, registered in the codec). Normalization is opt-in per gate and per pattern, never global; the first matching rule applies. Unknown normalizers are refused: `domain.normalizers` holds the registered names.
- Contract: the rules and normalizer identities join the gate's `inputs` contract aspect (tagged `normalize`) only when present. Adding, removing or upgrading a normalizer is a policy revision that recertifies the gate; gates without rules keep their earlier contract identity.
- `services/normalizers.py` holds the reviewed product code; it runs in-process, and no project-supplied code is loaded.
  - `whitespace@1`: CRLF/CR become LF and trailing spaces/tabs are removed; NUL-containing (binary) files keep their raw identity.
  - `python-comments@1`: uses the standard `tokenize` module and never imports the file. It removes ordinary comments and the whitespace before them while keeping every line, so line numbers never move. Strings, docstrings and doctests are untouched. Shebangs, encoding declarations on line 1 or 2, pragmas (`type:`, `noqa`, `pragma`, `pylint:`, `fmt:`, `isort:`, `mypy:`, `pyright:`, `ruff:`, `nosec`, `pyre-`) and `>>>` comments count as significant. The detected encoding and any byte-order mark are part of the identity. Tokenize or decode failures, files over 8 MiB and unreadable files keep the raw identity.
- Projection:
  - `services.invalidation.normalized_identities` computes normalized identities through a content reader.
  - `fingerprints.project` uses a normalized identity only for paths that one of the gate's rules names.
  - Raw identities remain recorded in the candidate inventory.
  - The `impact_index` fast path defers to the reference projection when a gate normalizes, and the projection-cache key covers rules and identities.
- The Ledger port's `candidate_blob` reads retained bytes or the stored Git object, running nothing; tracked-catalogue reading (23.03) now shares it. The CLI passes the reader to `begin`, `refresh`, action-preparation refresh, `policy refresh` and `impact`.
- `impact` rows add `ignored` (path, normalizer), and the explanation says "PATH changed only in content ignored by NORMALIZER".
- Docs: `doc/rule-language.md` (Content normalizers), `doc/invalidation.md`, `doc/format.md`, `doc/security.md`, `doc/testing.md`, `README.md`.

Checks run (macOS host, Python 3.14.5, 2026-10-20; inputs unchanged since)
- `tests/test_gate_normalizers.py`: 12 tests OK. They cover:
  - whitespace-only and comment-only edits;
  - line moves, code changes and mixed edits, which count as changes;
  - docstring, doctest, type pragma, noqa, pragma, shebang, encoding-line, `>>>`-comment and byte-order-mark edits, all counted as changes;
  - parse and decode failures, unknown codecs, binary and oversized files;
  - contract identity, and refused normalizers;
  - projection substitution only for named paths;
  - with a real repository: `impact` naming the normalizer, the unit gate staying current while integration goes stale, raw identities still recorded, significant edits, parse failures and binary edits going stale, and exact reverts becoming current again;
  - an upgrade to a test-registered `whitespace@2` as a policy revision.
- The 29 affected modules (382 tests) pass. `tools/check_architecture.py` ok; `tools/validate_bundle.py` passes; `git diff --check` clean.
- Full suite, 183 modules:
  - Run with the repo root on PYTHONPATH and `LEDGISLATE_INSTALLED_PYTHON` set to a venv holding a wheel built from this working tree. Three background shards ran 718 + 729 + 684 tests plus the installed worker runs (OK).
  - The only failures were the 5 SIGINT-dependent tests, because background launches ignore SIGINT; all 5 pass in the foreground.
  - `test_fault_matrix` ran as a nohup shard: 17 tests OK.

Limitations
- Only `whitespace@1` and `python-comments@1` exist; other languages need new, explicitly registered normalizers.
- One normalizer applies per path (first matching rule).
- Python comment removal keeps line structure, so adding or removing a whole comment line counts as a change.
- No evidence-store capture was recorded; Queuetie note a7daf30a75b44d03b77a5284c9bd03c5 holds the outcomes.
<!-- /task-completion: 24.02 cycle=26a1116f887f422e92af0844a4a3fb8b fdda1b96f3bfba231652e81d4f5a7f66c3c223b4e2760aaef9afa6f58da55e1c -->

<a id="todo-25-01"></a>
## 25.01 — Keep stored evidence within an aggregate size budget

### Completion recorded 2026-10-21T08:03:37+00:00

Canonical task: [25.01](TASKS.md#todo-25-01). Recorded at HEAD `cab2f0ba06a005a01151b309d53f74edfd274c7a`.

<!-- task-completion: 25.01 cycle=c9b7a31f44044b9184872c5c1f04e6ca edc24cf4a567627dae1952a164c0ab85aedbd56d3eb8c625a4c093397c3425ad -->
An aggregate evidence size budget (`[retention] max_bytes`) drives the existing retention stages without touching held evidence.

Implementation
- Policy: `RetentionPolicy.max_bytes` is a positive integer, part of the snapshot and its digest only when set, so earlier policy identities are unchanged. A budget change is therefore a captured retention policy revision, and `maintenance apply` refuses a plan made under another budget. `RetentionPolicy.operations(classes)` gives the operations every class configures.
- Planner: `domain.holds.budget_steps` is pure.
  - It counts the stored bytes of every captured object (a loose file or a pack member) after the age-driven steps.
  - Then, oldest evidence first and only with operations every referencing class configures, it proposes:
    1. lossless packing, using the exact zlib-9 member size computed without writing; held evidence may be packed because it stays exactly recoverable;
    2. explicit derivatives listed for captures about to be deleted (never made implicitly, as with age-driven stages);
    3. payload deletion of whole captures; a shared object is freed only with its last capture.
  - Held evidence is never degraded or deleted: open cases (including current required and adopted selections), prepared or unresolved actions, staging leases and explicit pins. Neither is evidence of unknown age, clock-uncertain evidence, or evidence with an unreferenced attachment.
  - The plan's `budget` reports `max_bytes`, `stored_bytes`, `before` (below/at/over), `after_age_stages_bytes`, `after_plan_bytes`, `status` (met/shortfall) and `shortfall_bytes`. When short, `remaining` lists each object with its bytes and what keeps it.
- Storage: `storage.representations.storage_facts`, exposed as the Ledger port's `object_storage`. Proposal rows now carry their retention classes.
- Maintenance:
  - `maintenance plan|apply` share one computation of age-driven plus budget steps.
  - Apply judges packing before any deletion, including packs already finished by recovery.
  - It revalidates every deletion with fresh steps under the writer lock, writes the same tombstones (`retention-policy:DIGEST`), and its receipt also carries `budget`.
- Docs: `doc/retention.md` (Aggregate size budget), `doc/configuration.md`, `doc/operations.md`, `doc/testing.md`, `README.md`.

Checks run (macOS host, Python 3.14.5, 2026-10-20/21; inputs unchanged since)
- `tests/test_evidence_budget.py`: 9 tests OK.
  - Planner:
    - stores below, at and above budget, and no budget;
    - packing before deletion, oldest first, stopping once met;
    - derivatives listed;
    - class-limited operations reported as a shortfall;
    - held, pinned, unknown-age and clock-uncertain evidence never deleted, with the shortfall naming the holds;
    - a shared object freed only with its last capture, and kept by a pin on one attachment;
    - age-driven steps counted first;
    - the budget as part of the policy digest, with invalid values refused.
  - Real store through `maintenance plan|apply`:
    - below/at/over, with apply producing the ordinary tombstone and receipt;
    - an open case holding evidence and named in the shortfall;
    - a pin taken after planning dropping its deletion with the reason;
    - a budget change after planning refused at apply.
- The 21 affected modules (216 tests, including every retention module and `test_retention_gate`) pass. `test_retention_gate` caught, and now covers, the resumed-apply pack regression found during development. `tools/check_architecture.py` ok; `tools/validate_bundle.py` passes; `git diff --check` clean.
- Full suite, 184 modules:
  - Run with the repo root on PYTHONPATH and `LEDGISLATE_INSTALLED_PYTHON` set to a venv holding a wheel built from this working tree. Three background shards ran 776 + 722 + 642 tests plus the installed worker runs (OK).
  - The only failures were the 5 SIGINT-dependent tests (background launches ignore SIGINT) and `test_platform_matrix.PatchIdTimeout`, where `git rev-parse` itself timed out after 10 s. All 6 pass rerun in the foreground.
  - `test_fault_matrix` ran as a nohup shard: 17 OK.

Limitations
- The budget counts objects stored for captures; retained candidate blobs that no capture stores are not counted.
- Budget-listed derivatives must be made explicitly with `retention derive`, as with age-driven stages.
- Automatic budget maintenance is 25.02.
- No evidence-store capture was recorded; Queuetie note 1e1977c6a6cc4c7aab844b69ec5e50e9 holds the outcomes.
<!-- /task-completion: 25.01 cycle=c9b7a31f44044b9184872c5c1f04e6ca edc24cf4a567627dae1952a164c0ab85aedbd56d3eb8c625a4c093397c3425ad -->

<a id="todo-25-02"></a>
## 25.02 — Cull old evidence automatically as new evidence arrives (opt-in)

### Completion recorded 2026-10-21T09:34:41+00:00

Canonical task: [25.02](TASKS.md#todo-25-02). Recorded at HEAD `e68f988fc0c964b88ac60168f71604b0ee5c86ba`.

<!-- task-completion: 25.02 cycle=0de20a35f15e4f508f5ded687e0abded b67a96d1dee8c6a635d940f532163d06798cb76a4f610b45c803dcebdb9673de -->
Opt-in automatic budget maintenance after new evidence arrives (`[retention] automatic = true`).

Implementation
- Configuration: `RetentionPolicy.automatic` requires `max_bytes` and is part of the policy snapshot and digest only when enabled. It is off unless configured.
- Runner: `cli.maintenance.run_automatic`:
  - first resumes interrupted applies (the intents under `maintenance/`);
  - then plans, and only when the budget is `over` applies the plan through the ordinary `maintenance apply` code with request `auto:PLAN_ID`. That is the same collection guard, the same revalidation under the writer lock (taken only around tombstones, never across capture or packing work), and the same tombstones and receipt.
  - Each run is recorded under `maintenance-runs/` (running, then completed or failed) with its trigger, plan, request, budget report and what was deleted, reclaimed, packed, kept shared, dropped or listed for derivation.
  - Errors are recorded and never raised. Run names carry a sequence, so runs started in the same second stay ordered (a flaky-ordering bug found and fixed during verification).
  - Storage gains `write_run`/`read_runs`, exposed through the Ledger port as `record_maintenance_run`/`maintenance_runs`.
- Trigger: `cli._automatic_maintenance`.
  - It runs only after a command has published (or `stage` captured evidence), and only once that command's output and exit status are settled.
  - Reads, previews, hooks and maintenance, retention, recovery and interchange commands never trigger it.
  - In human mode, one stderr line reports what was culled or that a run failed; `--json` keeps stderr empty.
  - A ledger without these methods, or unreadable configuration, is skipped silently.
- Visibility: `maintenance runs` lists every run and interrupted apply. `status` reports `automatic_maintenance` (configured, run count, last run, interrupted applies) whenever it is configured or has run. Help and shell completion are updated.
- Docs: `doc/retention.md` (Automatic budget maintenance), `doc/configuration.md`, `doc/operations.md`, `doc/cli.md`, `doc/testing.md`, `README.md`.

Checks run (macOS host, Python 3.14.5, 2026-10-21; inputs unchanged since)
- `tests/test_automatic_maintenance.py`: 8 tests OK on a real store, repeated runs stable. They cover:
  - the option off;
  - a write over budget culling the finalized case's evidence, with the trigger's exit 0 and output first, stderr "automatic maintenance culled ...", a completed run record, a tombstone, and `status`;
  - reads and previews never running it;
  - an injected StorageFailure leaving the trigger at exit 0, with a recorded failed run, the interrupted apply resumed by the next write, and evidence then culled;
  - process death (`os._exit` at payload deletion) mid-run, with the trigger's published output intact, a `running` record and an intent, then recovery by the next write;
  - a budget unreachable because of pins and an open case (shortfall, nothing deleted);
  - a concurrent writer started during the run, completing afterwards with its evidence available;
  - configuration needing a budget.
- The 22 affected modules (215 tests) pass. `tools/check_architecture.py` ok; `tools/validate_bundle.py` passes; `git diff --check` clean.
- Full suite, 185 modules:
  - Run with the repo root on PYTHONPATH and `LEDGISLATE_INSTALLED_PYTHON` set to a venv holding a wheel built from this working tree. Three background shards ran 626 + 828 + 694 tests plus the installed worker runs (OK); `test_fault_matrix` ran as a nohup shard: 17 OK.
  - The 5 SIGINT-dependent tests (background launch) and `test_platform_matrix.PatchIdTimeout` failed in the background and pass in the foreground.
  - `test_hooks_reference_transaction` LockOrdering (a 60 s limit around a roughly 35 s hook lock wait) failed in the shard and once more in a combined foreground run, then passed. Comparing against a `git archive HEAD` copy, the whole module passed twice on both trees with similar times. It is a pre-existing timing margin, and hook forwarders never trigger automatic maintenance.

Limitations
- Automatic maintenance runs in the same process after the triggering command's output, so it can lengthen that process's lifetime (not its result).
- Run history is store-level (`maintenance runs` and `status`), not per-case history.
- No evidence-store capture was recorded; Queuetie note 26803cc8317a45b38e416511309d2fbc holds the outcomes.
<!-- /task-completion: 25.02 cycle=0de20a35f15e4f508f5ded687e0abded b67a96d1dee8c6a635d940f532163d06798cb76a4f610b45c803dcebdb9673de -->

<a id="todo-26-01"></a>
## 26.01 — Follow repository-tracked input rules through explicit policy refresh

### Completion recorded 2026-10-23T18:19:02+00:00

Canonical task: [26.01](TASKS.md#todo-26-01). Recorded at HEAD `3e3dc7463d0ab0618802653f52b659d2abffe1b9`.

<!-- task-completion: 26.01 cycle=e6203ca100f44c4eaec7ab54d6b129eb 49465dd30adf817e01125187a9f78d0cf638d95614ac258257cd7c050fe6d905 -->
26.01 completion: repository-tracked input rules followed through explicit policy refresh (macOS host, Python 3, 2026-10-23).

Implementation:
- State root `[rules] tracked = "<path>"` (optional max_bytes, built-in 1 MiB ceiling). While following, the state root declares no rules of its own; the two sources are never merged.
- The tracked file may hold only schema, [inputs], [input_sets.*] and [[coverage.irrelevant]]; any machine-local table (retention, execution, workspace, hooks, output, catalogue, rules) refuses the whole file. It must classify itself and any followed catalogue. It is read from the case's captured candidate by blob identity; no filter, textconv or other project code runs.
- domain/tracked_rules.py: RulesRevision (path, blob, candidate, text, request, reason, narrowings) kept on Case.rules (persisted only when nonempty, so earlier projections keep their bytes); rules_changes names narrowings input_set_removed, input_set_narrowed, global_set_removed, irrelevant_added, fallback_relaxed; apply_rules reprojects every gate.
- services/tracked_rules.py: setting, strict parsing, loading, status comparison (also reports a gate's input set left undefined).
- CLI: begin freezes the candidate's rules (--predecessor-policy keeps the predecessor's) and reports `rules`; refresh, impact, prepare and per-gate exclusions use the case's frozen rules; status/check report `tracked_rules` (frozen source/blob and current, pending with exact changes and narrowings, missing, unreadable, invalid, unsupported, closed, not_followed); policy refresh applies a rules change with any catalogue change, needs each rules narrowing named exactly with --accept-narrowing, reprojects so only gates whose inputs changed go stale, and records the revision; history --kind rules lists revisions; rules test --rules FILE. Completion metadata updated.
- Narrowing decisions are documented as a record for good-faith actors, not an enforcement boundary.
- Docs: configuration.md (Repository-tracked input rules (26.01)), security.md, cli.md, policy-revisions.md, rule-language.md, testing.md, README.md.

Checks run (from tests/ with PYTHONPATH=..):
- tests/test_tracked_rules.py, 13 tests: rules narrowing kinds and broadening; strict revisions; begin freezing and status/check/history naming source and blob; a branch rules change pending until refresh, then recorded with its blob and staling only the affected gate; narrowing refused without, with partial and with extra decisions, then applied and recorded; rules arriving through a real git merge; missing, unparsable, self-unclassified and set-undefining rules; machine-local tables refused and state-root rules refused while following; a commit resetting nothing with successor adoption under unchanged rules and --predecessor-policy; filters/textconv never running, state-root limit and built-in ceiling; rules test --rules; a case keeping its rules after unfollowing. All pass.
- 23 affected modules (tracked rules/catalogue, CLI analysis/recording/input, documentation audit, architecture cli/imports/links/reports/requirements, invalidation changes/coverage/gate/impact/projections/refresh/selectors, policy revisions, successor adoption, hostile inputs, pure reads, actions gate): 249 tests, 1 failure (completion metadata lacked `rules test --rules`); fixed, test_cli_input then 15/15 OK.
- test_api_v1, test_batch_requests, test_batch_validation, test_domain_contracts, test_domain_replay, test_storage_{gate,integrity,versions,identity,publication}, test_documentation_audit, test_architecture_links, test_architecture_requirements, test_cli_analysis: 196 tests OK.
- tools/check_architecture.py ok; tools/validate_bundle.py passes; git diff --check clean.

Limitations: the full suite and the Linux platform rows were not run; no evidence-store record was made.
<!-- /task-completion: 26.01 cycle=e6203ca100f44c4eaec7ab54d6b129eb 49465dd30adf817e01125187a9f78d0cf638d95614ac258257cd7c050fe6d905 -->

<a id="todo-27-01"></a>
## 27.01 — Expose configurable capture size limits through the CLI

### Completion recorded 2026-10-25T05:45:03+00:00

Canonical task: [27.01](TASKS.md#todo-27-01). Recorded at HEAD `a11c32f4f649cf2adf96d73fd5a55ebf8cee73c1`.

<!-- task-completion: 27.01 cycle=cd0880b05a1742dd965f5b06f00510af 33dde5ca84fc92b86a51f1dbf396505a86e9c06a4f287a2da81fd20d15602f4d -->
27.01 completion: configurable capture size limits through the CLI and API (macOS host, Python 3, 2026-10-24).

Implementation:
- services/capture_limits.py resolves the limit in force: --max-bytes (or API max_bytes), else the state root's [evidence] max_capture_bytes, else 1 GiB. Every limit stays at or below [evidence] capture_ceiling, itself at or below a built-in 1 TiB; exceeding a ceiling is refused before anything is read. FileLedger resolves it for message, stdin, file, directory (aggregate of its files) and imported-report captures, so CLI, API and batch requests share one rule. Storage raises a typed LimitExceeded; the refusal names the limit and its source and how to change it.
- CLI: --max-bytes on record, done, attempt finish, stage and import-report; `--message -` streams standard input as UTF-8 (kind stdin) instead of a 64 MiB in-memory read; status reports capture_limit when [evidence] is configured. API capture_message, capture_file, stage and import_report take max_bytes. Completion metadata updated.
- Captures stay streamed and hashed while written. A refusal or interruption publishes no capture record and removes its temporary file; reclaim (recover --reclaim-staging) now removes objects/sha256/.tmp-cap_* left by a killed capture once untouched for the grace period and reports stale_temporaries.
- Docs: evidence-capture.md (Configurable limits (27.01)), configuration.md, cli.md, testing.md, README.md.

Checks run (from tests/ with PYTHONPATH=..):
- tests/test_capture_limits.py, 7 tests, all pass: precedence, operator and built-in ceilings and strict settings; file limits at and above the limit from the option and the configuration; directory aggregate limit; streamed stdin at and above a limit and above the old 64 MiB buffer; the API limit; a capture killed mid-stream (SIGKILL) that never becomes evidence, whose temporary file reclaim keeps within the grace period and removes after it, followed by a normal retry; and a real sparse file of 1 GiB + 1 byte refused by the default limit and captured completely with --max-bytes 2 GiB (4 GiB were free).
- 22 affected modules (capture limits, evidence capture and lifetimes, CLI input/recording/analysis, storage performance/recovery/repair, API, batch validation/requests, execution workflow domain, documentation audit, architecture cli/imports/links/reports/requirements, tracked rules, hostile inputs, pure reads): 262 tests, 3 skipped, 1 failure in test_storage_performance (it compared directory entries; a streamed refusal now creates the empty staging directory). The assertion now compares files only and the test passes.
- Existing tests updated for intended behavior: the invalid-UTF-8 stdin message text, and the stdin budget test now passing an explicit --max-bytes.
- tools/check_architecture.py ok; tools/validate_bundle.py passes; git diff --check clean.

Limitations: a directory refused part-way may leave unreferenced objects of files already stored, removed by reclamation after its grace period (documented). The killed-capture cleanup was exercised through storage reclaim, which `recover --reclaim-staging` calls. The full suite and Linux rows were not run; no evidence-store record was made.
<!-- /task-completion: 27.01 cycle=cd0880b05a1742dd965f5b06f00510af 33dde5ca84fc92b86a51f1dbf396505a86e9c06a4f287a2da81fd20d15602f4d -->

<a id="todo-27-02"></a>
## 27.02 — Check the evidence budget without reading or compressing payloads

### Completion recorded 2026-10-25T06:02:02+00:00

Canonical task: [27.02](TASKS.md#todo-27-02). Recorded at HEAD `451f748f07f91851dbb78adb95ddbb7e612a86c1`.

<!-- task-completion: 27.02 cycle=7362d2589d1f462dbf85ce81adf07f64 aa4c69c6f332c85e58a628f94bdc0bb9717debd1c206eb277e6376a23d2d963a -->
27.02 completion: check the evidence budget without reading or compressing payloads (macOS host, Python 3, 2026-10-24).

Finding: besides storage_facts() compressing every loose object at zlib level 9, retention_inputs built every attachment through lifetimes.handle(), which reads and verifies every capture's payload and every file of a directory capture, so every plan (explicit or automatic after each write) read the whole collection.

Implementation:
- storage/retention.load_attachments is metadata-only: the capture record's object, plus a directory's file objects from its manifest (one small object checked against its digest); no file payload is read. Planning, deletion and reachability use it; payload integrity stays with verify.
- storage/representations.storage_sizes gives each object's representation and stored bytes from metadata (loose: file size; packed: locator length). packed_size estimates a pack member on demand. storage_facts is removed; ledger.object_storage returns sizes and ledger.object_packed_size is added (port updated).
- domain/holds.budget_steps takes an estimate callable, used only when the store is over budget and only for objects considered for packing; below or at the budget the after_* figures count age-due packing at the stored size (an upper bound). Accounting counts each object once, as before.
- No index: sizes are read afresh each check, so nothing derived can be stale or make the store look smaller.
- Docs: retention.md (Accounting without reading payloads (27.02)), testing.md.

Checks run (from tests/ with PYTHONPATH=..):
- tests/test_budget_accounting.py, 5 tests OK, with sentinels on loose-object and pack reads and on zlib.compress: below- and at-budget plans (also with age-due packing) read no payload except the directory manifest and compress nothing, and one byte over the budget estimates packing; the accounted total equals reading and verifying every unique object, with a duplicated capture counted once and loose and packed objects mixed after a budget apply; over-budget planning estimates packing; automatic maintenance after 8 small writes reads no pre-existing payload and compresses nothing; a damaged directory manifest and a missing object.
- 18 existing modules (evidence budget, automatic maintenance, retention maintenance/gate/holds/deletion/derivatives, evidence lifetimes, storage integrity/repair/recovery/backups, documentation audit, architecture imports/links/requirements, pure reads): 219 tests OK. The same command named two nonexistent modules, which failed to import and contain no tests. test_retention_reads, test_domain_retention, test_execution_retention: 13 OK, 4 skipped. test_documentation_audit rerun OK after the final test addition.
- tools/check_architecture.py ok; tools/validate_bundle.py passes; git diff --check clean.

Limitations: a directory whose manifest is damaged counts only its record's object until repaired (unchanged from before). Over-budget planning still estimates each considered object in memory; incremental planning and streaming are 27.03 and 27.04. The full suite was not run; no evidence-store record was made.
<!-- /task-completion: 27.02 cycle=7362d2589d1f462dbf85ce81adf07f64 aa4c69c6f332c85e58a628f94bdc0bb9717debd1c206eb277e6376a23d2d963a -->

<a id="todo-27-03"></a>
## 27.03 — Plan budget reclamation incrementally, stopping once the shortfall is covered

### Completion recorded 2026-10-25T06:14:25+00:00

Canonical task: [27.03](TASKS.md#todo-27-03). Recorded at HEAD `47fa4e792e7123b43d69ce7baf16822f6da6f617`.

<!-- task-completion: 27.03 cycle=916fa44d82e54b34ba82ab652335c210 4c67ef3292df4467136e6959d3307e9f1438b08c6ff3aec368c4f447058f367e -->
27.03 completion: plan budget reclamation incrementally, stopping once the shortfall is covered (macOS host, Python 3, 2026-10-24).

Implementation (domain/holds.budget_steps):
- A running total: each pack or deletion adjusts the counted bytes, with per-object live-holder counts so a shared object stops counting only with its last capture, instead of recounting the store after every step (previously O(n^2)).
- Over budget, age-due packing (applied anyway) is estimated oldest first only while still needed, then budget packing oldest first, then whole-capture deletion within the existing classes, stages, holds and clocks; planning stops as soon as the shortfall is covered. Each saving is estimated at most once and objects freed by deletion are never estimated. The steps are those of a planner knowing every saving; only after_age_stages_bytes may be an upper bound (documented).
- Apply unchanged: it recomputes under the collection guard, revalidates deletions under the writer lock, refuses a plan made under another budget or policy, and resumes from its intent.
- Docs: retention.md (Incremental planning (27.03)), testing.md.

Checks run (from tests/ with PYTHONPATH=..):
- tests/test_budget_incremental.py, 7 tests OK: identical pack/delete/derive steps, status, shortfall and remaining as eager estimates over 40 random 300-object stores (shared objects, holds, classes, unknown ages, uncertain clocks, age-driven steps) at 7 budgets each, with no estimate at or below budget and none repeated; a 5,000-object store 2,500 bytes over estimating exactly 3 objects for budget packing and 3 for age-due packing; an unreachable budget estimating only packable objects and naming the pins; shared objects counted once and freed with their last capture; a real store of 20 old captures where a small shortfall compresses one object (read/compress sentinels) and the applied plan meets the budget; a pin and a new write between plan and apply dropping the pinned capture with its reason; an apply killed after its tombstones and loose removals resumed with one receipt and then replayed.
- 15 modules (budget incremental/accounting, evidence budget, automatic maintenance, retention maintenance/gate/holds/deletion/derivatives/reads, domain retention, storage integrity, documentation audit, architecture imports/links): 152 tests OK, including the existing refusal of a plan made under another budget and holds for open cases, staged leases, adopted selections and pins.
- tools/check_architecture.py ok; tools/validate_bundle.py passes; git diff --check clean.

Limitations: estimating a considered object still reads and compresses it whole in memory (streaming is 27.04). The full suite was not run; no evidence-store record was made.
<!-- /task-completion: 27.03 cycle=916fa44d82e54b34ba82ab652335c210 4c67ef3292df4467136e6959d3307e9f1438b08c6ff3aec368c4f447058f367e -->

<a id="todo-27-04"></a>
## 27.04 — Pack and verify large objects with bounded memory

### Completion recorded 2026-10-25T06:47:43+00:00

Canonical task: [27.04](TASKS.md#todo-27-04). Recorded at HEAD `eae92cf27f87b578f64620bf3f8a242aa0a565ea`.

<!-- task-completion: 27.04 cycle=52fc6d2aafa441d3a13e74b7ce32fd98 fdf15354e59d8cc6584b7185a00743bc39bb18e48153ab500e63744aa2e93c19 -->
27.04 completion: pack and verify large objects with bounded memory (macOS host, Python 3.14, 2026-10-24).

Implementation:
- storage/files: stream_regular reads a stable file, or a byte range of it, in 1 MiB pread chunks; write_durable also accepts an iterable of byte chunks, and an exception while iterating removes the temporary file, so nothing partial is published.
- storage/representations: iter_object yields an object's original bytes in chunks and checks its digest (and a packed member's recorded size) after the last chunk; verify_object consumes it. Pack members are decompressed from a range of their pack with bounded output; streamed level-9 compression is used by packed_size and pack_objects; recovery verifies members by streaming; drop_packed copies kept members' compressed bytes after verifying them. The pack is now written before its intent (which records offsets); a pack without an intent has no locators and is swept as an orphan before its name is reused. Verified publication is unchanged: each member is complete and rehashed, and each loose original verified again under the writer lock, before locators are published; a failure leaves loose originals intact. The format is unchanged: streamed compression equals one-shot zlib.compress, so earlier packs read as before.
- Streaming is used by capture verification and directory members, snapshot verification, verify --payloads (referenced objects, capture sizes, the loose sweep, packed members), recovery's pending-intent object check, reclamation's manifest detection (first chunk only), export (new export_to streams payloads into the tar file, verifying them again; the CLI uses it), backup create and restore, and format migration.
- Docs: retention.md (16.03, bounded memory), storage-and-recovery.md (Bounded memory for large objects (27.04)), testing.md.

Checks run (from tests/ with PYTHONPATH=..):
- tests/test_streaming_memory.py OK: a 160 MiB incompressible report captured through the CLI, then each operation in a fresh interpreter, peak resident memory above an idle interpreter: capture 17.1, estimate 10.3, verify loose 3.9, pack 9.0, verify packed 8.9, read capture 11.8, verify --payloads 19.8, export 25.8, backup 26.0 MiB, all under the 48 MiB bound. Before the integrity loose sweep was streamed, backup measured 337 MiB.
- tests/test_streaming_representations.py, 8 tests OK: streamed compression equal to one-shot; chunked round trips; a pack written in the earlier format read back; estimates equal stored members; a write failure mid-pack and an altered original abort the pack with loose originals intact; a member corrupted when verified leaves the intent and recover_packs rolls it back; a truncated pack is never original evidence.
- Regression shards: 28, 77 and 186 tests OK; a fourth shard of 47 tests had 4 failures in the 27.02/27.03 read and compression sentinels, which counted only zlib.compress and read_regular; after the sentinels also counted compressobj and stream_regular, test_budget_accounting and test_budget_incremental passed (12 tests). test_fault_matrix Representations and Retention (kill at each syscall during packing, payload deletion and maintenance apply): 5 OK.
- tools/check_architecture.py ok; tools/validate_bundle.py passes; git diff --check clean.

Limitations: portable import still reads its archive into memory, and read_object still returns whole bytes for small objects such as manifests and derivation sources (at most 64 MiB). The full suite and Linux rows were not run; no evidence-store record was made.
<!-- /task-completion: 27.04 cycle=52fc6d2aafa441d3a13e74b7ce32fd98 fdf15354e59d8cc6584b7185a00743bc39bb18e48153ab500e63744aa2e93c19 -->

<a id="todo-27-05"></a>
## 27.05 — Design a retention-aware workflow for development evidence and imports

### Completion recorded 2026-10-25T06:53:43+00:00

Canonical task: [27.05](TASKS.md#todo-27-05). Recorded at HEAD `bec8d7fbf8bf49a2e44527421d11ae18b37a7d9e`.

<!-- task-completion: 27.05 cycle=29431cb9d1354f32bee66459bdcd84e7 b881ff398e2055627ec15f6c704de38098235c1c34a25c0742995c14fbfdbc61 -->
27.05 completion: design a retention-aware workflow for development evidence and imports (docs-only; macOS host, 2026-10-24).

Delivered:
- doc/run-evidence.md, linked from doc/index.md. It explains why tools/evidence_store.py records (transactions no case references) are never reclaimed, and designs a case-based workflow: one case per run or import in an explicit non-Git context; an evidence-only `run` profile whose gates are slots; a file-set candidate over build identity files; results recording the run's observed outcome with manual_assertion, execution or imported_report provenance; --import-run/--import-candidate for original provenance; pins for baselines; availability through status and evidence. For each need it names the existing mechanism or the exact gap: task/run identity, source/build identity, commands, outcomes and original provenance; active and closed lifetimes with unresolved failures and baselines protected; honest historical imports; separate retention for summaries and bulky captures; stable references and availability after compression or deletion; retryable imports. It needs no Git commit wrapper and no acceptance claim, and states the budget scope: objects that captures store and cases reference count; retained candidate source blobs, metadata, backups and exports, and temporary files do not.
- Gaps for 27.06, found in code and confirmed by the worked example: (A) retention class chosen by result outcome only; (B) no command closes a case without an action, and an abandoned case records no closure time, so run evidence never ages; (C) unresolved failures, covered by B's proposed hold plus the failing class; (D) record/done/stage capture before the request lookup, so a retry stores and reports a second, unreferenced capture; (E) import cases need a candidate, today a file-set over identity files.
- 27.06's definition was edited (queuetie edit) to name these gaps and reference the design.

Checks run:
- Worked example: a driver script run with PYTHONPATH=src against a fresh state root (run profile, 1 MB budget, default and failing classes). begin in none:run-123 with a file-set candidate, record of a summary and a trace, an import case with --import-run ci-777 (history: provenance imported_report; capture classed failing), retention holds (all open_case) and maintenance plan (below budget) worked; retrying the trace request replayed the result but stored and reported a new capture (gap D); close and abandon are unknown commands (exit 2, gap B). Outcomes are recorded in the design's Worked example section.
- Documentation review; test_documentation_audit and test_architecture_links: 38 tests OK; tools/check_architecture.py ok; tools/validate_bundle.py passes; git diff --check clean; queuetie check --strict-evidence --generated ok.

Limitations: design only, as the task specifies; the gaps are implemented in 27.06. No evidence-store record was made.
<!-- /task-completion: 27.05 cycle=29431cb9d1354f32bee66459bdcd84e7 b881ff398e2055627ec15f6c704de38098235c1c34a25c0742995c14fbfdbc61 -->

<a id="todo-27-06"></a>
## 27.06 — Record development evidence and imports in reclaimable cases

### Completion recorded 2026-10-25T07:37:43+00:00

Canonical task: [27.06](TASKS.md#todo-27-06). Recorded at HEAD `a1ed5d2f7ce242403cf304b848e49980cd13443f`.

<!-- task-completion: 27.06 cycle=e3287d4712c049928ab99ef807f79f3b 34f244f1886cf329e84048e57b2235d800c257350223e603d70f78f55510467b -->
27.06 completion: record development evidence and imports in reclaimable cases (macOS host, Python 3.14, 2026-10-25).

Implementation (closing the 27.05 gaps):
- Per-gate retention classes: a gate may declare "retention": "<class>" in GATES.md; it reaches GateRevision, is bound by the presentation identity only (excluded from the contract), and domain.holds classes a passed result's evidence by its gate's class and non-passed evidence as failing.
- Closing without an action: `close --reason TEXT [--accept-failure GATE]... [--request-id ID]` (services/closing.py; CLI; Python API Qualification.close) closes an open case as abandoned with a recorded closed_at, from which retention ages its evidence. Failed or interrupted required gates are recorded as unresolved and held (unresolved_failure:CASE) until another case of the same context closes no earlier with them passing, unless accepted by name; a bad name is refused.
- Retry safety: record, done, attempt finish and stage --request-id derive capture IDs from the request ID; FileLedger.capture_evidence reuses an existing record when the same bytes are supplied again, conflicts on different bytes, and binds the reused capture as freshly supplied so a published request replays even after retention deleted its payload. Capture conflicts keep the editor-draft note.
- Identity for imports: a single identity.json file candidate (documented; used by the helper).
- tools/evidence_store.py now uses cases: record (a run case in none:task-TASK with run/captures and run/summary, then closed; request IDs derived from task, path and content, so repeats replay), import (closed import cases with imported_report provenance and outcome not_run), adopt (pre-27.06 case-less records held in closed none:legacy-TASK cases through the batch protocol, referencing the same captures, outcome not_run, nothing rewritten), and show/verify/check/backup over cases and old records. tools/self/GATES.md gains the run profile with summary/bulky classes; tools/self/ledgislate.toml gains summary, bulky and failing classes and a 20 GiB budget.
- Docs: doc/run-evidence.md (delivered workflow), retention.md, catalogue-parser.md, cli.md, api.md, testing.md, tools/README.md, README.md.

Checks run (from tests/ with PYTHONPATH=..):
- tests/test_run_evidence.py, 8 tests OK: a development run recorded and closed, aging by gate class (bulky captures deleted at 60 days, the summary packed); a historical import keeping imported_report provenance, classed failing and reclaimed after 365 days; closed import evidence reclaimed while active, pinned and shared evidence stays protected, with the budget shortfall naming open_case and pin; unresolved failures held until a passing successor, or accepted by name; retried record and stage reusing captures and conflicting on different bytes; a record killed before publication (at record_result) retried with no second capture record and one result; a retention class change that is presentation-only; Qualification.close through the API, replaying.
- tests/test_self_hosting.py, 4 tests OK, including adoption of a pre-27.06 record that then ages out under tools/self/ledgislate.toml with verify --payloads clean.
- Regression shards: 109 OK; 234 OK (16 skipped); 142 with failures in test_cli_envelopes (close missing from its table), the editor-draft note on capture conflicts and two editor timeouts; 180 with a test_retention_deletion retry conflict after policy deletion and a test_pure_reads sentinel timeout. After fixes, 9 affected modules: 82 tests OK, and the editor tests pass on rerun. test_pure_reads.ProcessSentinels times out on plain `git status` in this environment, also on a clean `git archive HEAD` copy; recorded as environmental.
- Real store migration (~/.local/state/ledgislate/self, 3.1 GB): verified backup at ~/.local/state/ledgislate/backups/self-before-27.06-adopt (10,738 files); adopt held all 114 legacy records in closed cases and replayed all 114 on repetition; the new tools/self/ledgislate.toml was installed; maintenance plan is below budget with nothing to delete or pack; retention holds at +400 days shows 9,935 of 10,463 objects collectible (the rest belong to existing self-qualification cases whose default class is undefined, so kept); check after: coherent, no pending, no problems.
- tools/check_architecture.py ok; tools/validate_bundle.py passes; git diff --check clean.

Limitations: batch requests that capture files at apply still use fresh capture IDs (record, done, attempt finish and stage are covered). Self-qualification task-profile evidence stays unreclaimable until a default class is defined. The full suite and Linux rows were not run; no evidence-store record was made for this task.
<!-- /task-completion: 27.06 cycle=e3287d4712c049928ab99ef807f79f3b 34f244f1886cf329e84048e57b2235d800c257350223e603d70f78f55510467b -->

<a id="todo-28-01"></a>
## 28.01 — Never sweep a live pack as an orphan

### Completion recorded 2026-10-25T17:29:23+00:00

Canonical task: [28.01](TASKS.md#todo-28-01). Recorded at HEAD `8d7b36678ec8b8cd2ad6d143b131ce3b40cfe6f6`.

<!-- task-completion: 28.01 cycle=1405a336a61249c292bf6102a7543963 07a7078e23e2ba6cb0e002117fc506efe797f24897a907d8d41514d68204e414 -->
28.01 completion: never sweep a live pack as an orphan (corrects 27.04; macOS host, Python 3.14, 2026-10-25).

Implementation (storage/representations.py):
- pack_objects records an intent in a new `writing` phase before the pack's first byte, then writes the pack (streamed, outside the writer lock), then records the `written` intent with member offsets; checkpoints after:intent and after:write were added. A write failure inside the process removes the intent (nothing was published); a process that dies leaves it for recovery.
- sweep_orphan_packs reads locators and intents under the writer lock immediately before each decision, so a pack named by any intent or current locator is never swept, including one that published while the sweeper waited.
- drop_packed (rewriting a pack to drop members) records the replacement's intent from before its first byte (writing, then written), marks it located before any locator moves, and removes it after the old pack is unlinked.
- recover_packs rolls back a writing or written intent when every member survives elsewhere (a loose copy, or a locator naming another live pack) and finishes a located one, as before. Compression and verification still stream with bounded memory; the pack format is unchanged.
- Docs: retention.md (pack ownership, bounded-memory paragraph), testing.md.

Checks run (from tests/ with PYTHONPATH=..):
- tests/test_pack_ownership.py, 6 tests OK, with real storage operations: the reviewed race (a full pack publishes and removes its loose originals between the sweeper's start and its lock; the pack is kept, every object verifies, snapshot clean); a concurrent sweep at each pack phase keeps the pack or is refused while the writer lock is held; death after the writing intent and after the pack write, rolled back by recovery with originals intact; a failed write publishing nothing and releasing its intent; an orphan pack still swept; an interrupted rewrite dropped before its locators move and finished after. Negative control: on an unfixed `git archive HEAD` copy the race test fails with the live pack deleted, as the review reproduced.
- 12 affected modules (pack ownership, streaming representations, storage representations, retention deletion/maintenance/gate, automatic maintenance, budget incremental, storage integrity/recovery/backups, documentation audit): 115 tests OK on the final code. An earlier run failed two streaming tests because a failed write left its writing intent; pack_objects now releases it and the rerun passed.
- test_fault_matrix Representations and Retention (process killed at each system call during packing, payload deletion and maintenance apply): 5 OK on the final code.
- tools/check_architecture.py ok; git diff --check clean.

Limitations: `retention recover-packs` still treats every intent as interrupted, so it should not be run while another process is packing (unchanged; maintenance apply holds the collection guard). The full suite and Linux rows were not run; no evidence-store record was made.
<!-- /task-completion: 28.01 cycle=1405a336a61249c292bf6102a7543963 07a7078e23e2ba6cb0e002117fc506efe797f24897a907d8d41514d68204e414 -->

<a id="todo-28-02"></a>
## 28.02 — Resolve unresolved failures by recorded closure order

### Completion recorded 2026-10-25T17:34:23+00:00

Canonical task: [28.02](TASKS.md#todo-28-02). Recorded at HEAD `d50ce9f08c8ae6f09b0ac9dfc170bf981ad9709a`.

<!-- task-completion: 28.02 cycle=6e48d20b1a914cbe92b3eacd20feaa4f f75c626fde5b558ab4c743c0c176035b2188e9311e3b1e1d03c25abafe2d533f -->
28.02 completion: resolve unresolved failures by recorded closure order (corrects 27.06; macOS host, Python 3.14, 2026-10-25).

Implementation:
- services/closing.py: each `close` records close_sequence, one more than the highest recorded, computed inside the publishing transaction under the writer lock, so closes are strictly ordered whatever the clock resolution.
- domain/holds.py: _unresolved releases a failure's hold only for a same-context case closed after it (_closed_after): when both carry sequences the higher one is later; a sequenced close is later than an unsequenced one (sequences were introduced afterwards); otherwise (cases closed by action finalization, closes recorded before 28.02) only a strictly later closure time counts, so a same-second pair conservatively keeps the hold. Existing closures stay readable.
- Docs: run-evidence.md, retention.md, testing.md.

Checks run (from tests/ with PYTHONPATH=..):
- tests/test_failure_order.py, 5 tests OK, with a fixed clock so every command runs in the same second: the reviewed probe (a pass closed, then a failure closed at the same timestamp: the failure stays held and its captures are absent from a plan under a 1-byte budget at +400 days); a failure then a pass in the same second, which releases the hold; different seconds in both orders; three closes in one second recording sequences 1, 2 and 3; unit rules for finalized cases and pre-28.02 closes. Negative control: on an unfixed `git archive HEAD` copy the reviewed probe fails with the hold gone.
- test_run_evidence.py was split into RunFixture and RunEvidence (no behavior change). Affected modules (failure order, run evidence, self hosting, retention holds, qualification cases and history, domain retention, documentation audit): 62 tests OK.
- tools/check_architecture.py ok; tools/validate_bundle.py passes; git diff --check clean.

Limitations: a pass finalized by an action in the same second as a failure closed with `close` does not release it (conservative, documented). The full suite and Linux rows were not run; no evidence-store record was made.
<!-- /task-completion: 28.02 cycle=6e48d20b1a914cbe92b3eacd20feaa4f f75c626fde5b558ab4c743c0c176035b2188e9311e3b1e1d03c25abafe2d533f -->

<a id="todo-28-03"></a>
## 28.03 — Keep every retention class a capture carries

### Completion recorded 2026-10-25T17:41:26+00:00

Canonical task: [28.03](TASKS.md#todo-28-03). Recorded at HEAD `4a7dcb59491993026ea10d10dd626400f99aec51`.

<!-- task-completion: 28.03 cycle=4f4b333a9f654deeacc2254180186b98 6aed29218c9aeddc3de0362c097795d503430100eeb0fdabc66e4c3f318e4ad3 -->
28.03 completion: keep every retention class a capture carries (corrects 27.06; macOS host, Python 3.14, 2026-10-25).

Implementation:
- domain/holds.py: _case_captures collects every retention class each capture carries in a case (a passed result's declared gate class or default; failing for a result that did not pass) instead of collapsing them to default or failing. case_references emits one Reference per class, so retention.evaluate applies the least lossy due stage across all of them (reporting the class conflict as before) and the budget planner only uses operations every referencing class configures. No class is assumed to provide the strongest protection.
- Docs: retention.md (Classes), testing.md.

Checks run (from tests/ with PYTHONPATH=..):
- tests/test_retention_classes.py, 4 tests OK, citing one staged capture from several results through the batch protocol: a capture cited by a non-deleting summary gate and a deleting default gate in one case keeps both classes and survives plan and apply (control: a capture cited by the deleting gate alone is deleted); the same capture cited in two cases; a failing and a bulky citation, kept at 100 days and deleted at 366 under the failing schedule; a 1-byte budget that cannot delete the protected capture and reports a shortfall. Negative control: on an unfixed `git archive HEAD` copy three of the four fail (classes collapsed to default or failing, and the budget plan deletes the protected capture).
- Affected modules (retention classes, run evidence, failure order, self hosting, retention holds, evidence budget, budget incremental and accounting, domain retention, retention maintenance, documentation audit): 81 tests OK.
- tools/check_architecture.py ok; tools/validate_bundle.py passes; git diff --check clean.

Limitations: the full suite and Linux rows were not run; no evidence-store record was made.
<!-- /task-completion: 28.03 cycle=4f4b333a9f654deeacc2254180186b98 6aed29218c9aeddc3de0362c097795d503430100eeb0fdabc66e4c3f318e4ad3 -->

<a id="todo-28-04"></a>
## 28.04 — Report budget plans as true upper bounds, including compression expansion

### Completion recorded 2026-10-25T18:03:16+00:00

Canonical task: [28.04](TASKS.md#todo-28-04). Recorded at HEAD `bad7fdf423b36caa4d142dc2a7c59990ca1e36a0`.

<!-- task-completion: 28.04 cycle=e7072ea29fd248b1a8ec796df0110a46 82ca4357784bae23527292484bbbb0ada07c82a2b51d777a68bd2121bbbb1a4e -->
28.04 completion: report budget plans as true upper bounds, including compression expansion (corrects 27.03; macOS host, Python 3.14, 2026-10-25).

Implementation:
- domain/holds.py: pack_bound(n) is zlib's compressBound (n + n/4096 + n/16384 + n/2^25 + 13). Age-due loose packs not yet estimated count at pack_bound(stored), never at their stored size; estimates replace bounds oldest first only while the bound total is over the budget; a budget pack is chosen only when its estimate is smaller than what the object stores now. Every after_* figure is therefore a true upper bound of what applying the plan stores, met is reported only when that bound is within the budget, and otherwise the shortfall is explicit. Planning stays incremental, metadata-driven and bounded in memory; nothing recompresses the whole store.
- cli/maintenance.py: the apply receipt reports stored_bytes_after, the bytes the store holds once the plan is applied (metadata-only sizes).
- Packing itself is unchanged. A first attempt that kept expanding members loose was reverted before completion: incompressible objects (for example compressed historical captures) would have been recompressed by every maintenance run.
- Docs: retention.md (accounting, incremental planning), testing.md.

Checks run (from tests/ with PYTHONPATH=..):
- tests/test_budget_expansion.py, 5 tests OK: the reviewed example (two 100-byte objects packing to 12 and 108 bytes, a 112-byte budget) now reports 120 bytes and an 8-byte shortfall instead of 112/met; an incompressible object is never chosen as a budget pack; bounds are replaced by estimates oldest first only as far as the budget needs, and none for a generous budget; over 30 random stores where about 30% of objects expand, steps and status equal a planner knowing every saving, the lazy figure is never below the exact one and is within the budget whenever met; a real store with compressible and incompressible reports applies a plan whose receipt reports stored_bytes_after within the plan's bound and equal to a fresh plan's stored_bytes. Negative control: on an unfixed `git archive HEAD` copy three of the four planner tests fail (112/met, incompressible object packed, no estimates).
- Existing tests updated for the honest behavior: test_budget_incremental (the age-due case now needs the bound-driven number of estimates, 74 of 5,000), test_evidence_budget (short messages that would not shrink are no longer budget packs), test_budget_accounting (an at-budget plan with packing due by age now estimates; with nothing due it still reads and compresses nothing).
- 13 affected modules (budget expansion, incremental and accounting, evidence budget, retention maintenance, gate and classes, automatic maintenance, run evidence, streaming representations, pack ownership, documentation audit, architecture imports): 119 tests OK.
- tools/check_architecture.py ok; tools/validate_bundle.py passes; git diff --check clean.

Limitations: the 27.02 guarantee is narrowed: a plan at or below budget reads and compresses nothing unless age-due packing's worst case could exceed the budget, in which case it estimates those packs. The full suite, the fault matrix and Linux rows were not run for this planner-only change; no evidence-store record was made.
<!-- /task-completion: 28.04 cycle=e7072ea29fd248b1a8ec796df0110a46 82ca4357784bae23527292484bbbb0ada07c82a2b51d777a68bd2121bbbb1a4e -->

<a id="todo-28-05"></a>
## 28.05 — Resume an interrupted legacy adoption with its original request

### Completion recorded 2026-10-25T18:08:38+00:00

Canonical task: [28.05](TASKS.md#todo-28-05). Recorded at HEAD `7c99327077703fd703150bcf3ab9d1030848f22d`.

<!-- task-completion: 28.05 cycle=dd1df8988ab34c5b882f291c60ec4dab 09d647e31646b7f5d83b2add0bec568454060dbe167c5530931eabc092647275 -->
28.05 — Resume an interrupted legacy adoption with its original request (macOS host, 2026-10-25).

Implementation
- tools/evidence_store.py: `adopt` checks whether the legacy case already holds the adopted capture before applying its batch. The batch publishes the capture and the summary atomically, so a held capture means the adoption already published; the helper then goes straight to `close` instead of rebuilding the request (whose `expected` revision would now differ and conflict under the same request ID). Batch construction moved into `_adopt()`. Completed adoptions still replay.
- Docs: doc/run-evidence.md (helper `adopt` bullet describes resumption), doc/testing.md (self-hosting interruption checks).

Verification (run during implementation; recorded in progress note 9d1d81ee888642adb4645fa2292e0bb3)
- tests/test_self_hosting.py: new `test_an_interrupted_adoption_resumes_without_duplicates` stops the real helper (`os._exit` in a subprocess) at three points: before the batch applies (after begin), after the batch publishes but before close, and after close. Each retry ends with exactly one closed `none:legacy-05.01` case with one `run/captures` and one `run/summary` result, no new capture records after the batch published, and a replay on the next `adopt`.
- Negative control: on an unfixed `git archive HEAD` copy the publish-then-stop case fails with "request ID is already bound to a different request body", matching the review finding.
- test_self_hosting (5 tests), test_run_evidence, test_documentation_audit, test_architecture_links: 51 OK.
- check_architecture ok; validate_bundle passes; `git diff --check` clean.

Limitations
- Full suite not rerun for this task; only the affected modules above. No Ledgislate store records were created for this completion.
<!-- /task-completion: 28.05 cycle=dd1df8988ab34c5b882f291c60ec4dab 09d647e31646b7f5d83b2add0bec568454060dbe167c5530931eabc092647275 -->

<a id="todo-29-01"></a>
## 29.01 — Retry an interrupted capture without a leftover temporary blocking it

### Completion recorded 2026-10-25T20:27:40+00:00

Canonical task: [29.01](TASKS.md#todo-29-01). Recorded at HEAD `db2e2c23d20a62fb55197cd7bbe2e29f1861ce6c`.

<!-- task-completion: 29.01 cycle=8b4844fd8a14478d964323503861e711 162bca3f658e843849b8ea0f9160e87ef99f5d59e720a7056ce38b37a07bcec4 -->
29.01 — Retry an interrupted capture without a leftover temporary blocking it (macOS host, Darwin 25.6.0, 2026-10-25).

Implementation
- storage/evidence.py: open_temporary() gives each capture attempt its own temporary `.tmp-<stem>-<16 hex>` (O_EXCL) and holds a non-blocking exclusive flock on it for the attempt's life (best effort; without locks the grace period still applies). _store links the object and removes the temporary before closing the descriptor, so the lock covers the temporary until its bytes are published.
- storage/execution.py: ExecutionOutput uses the same per-attempt, locked temporaries and links its output before closing.
- storage/lifetimes.py: the stale-temporary sweep covers `.tmp-cap_` and `.tmp-execution-` leftovers and skips any temporary a live attempt still locks, so a silent capture or process is never swept.
- wiring capture_evidence: a concurrent attempt of the same request that recorded the capture first is compared like any retry.
- Task definition corrected via native edit (progress note 4ac7c5dfce11428d8b7d34bb01899570): a killed `run` is never repeated (its claim precedes the process), so for execution output the defect was only that leftovers were never swept.
- Docs: doc/evidence-capture.md, doc/run-evidence.md, doc/testing.md ("Capture retry checks (29.01)").

Verification (run during implementation)
- tests/test_capture_retry.py (6 tests): message, file and directory `done` captures killed by os._exit at the publishing link in a CLI subprocess, and a stdin capture SIGKILLed mid-stream, each retried at once with the same request ID -> one capture record, replay on a further retry, only the dead attempt's temporary left; different bytes under a captured request -> conflict; the sweep removes unlocked capture and execution-output leftovers past the grace period, keeps young ones and live silent attempts (capture temporary and ExecutionOutput, which then publishes complete); per-attempt names; concurrent same-request attempt.
- Negative control on an unfixed `git archive HEAD` copy: all four retry cases fail with "cannot create staging file: File exists".
- Affected modules (test_capture_retry, test_capture_limits, test_evidence_capture, test_evidence_lifetimes, test_execution_capture, test_execution_output, test_lock_ordering, test_storage_recovery, test_streaming_memory, test_streaming_representations, test_documentation_audit, test_architecture_links): 164 tests, 25 skipped, one docs-audit failure (new module undocumented) fixed by the testing.md section; rerun of test_documentation_audit, test_architecture_links, test_capture_retry: 44 OK.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- Process capture (`run`) is Linux-only; its 25 tests were skipped on this host. Execution-output temporaries were exercised through ExecutionOutput directly, which is platform-independent. Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 29.01 cycle=8b4844fd8a14478d964323503861e711 162bca3f658e843849b8ea0f9160e87ef99f5d59e720a7056ce38b37a07bcec4 -->

<a id="todo-29-02"></a>
## 29.02 — Never replay a self-hosted run recorded with a different outcome

### Completion recorded 2026-10-25T20:34:09+00:00

Canonical task: [29.02](TASKS.md#todo-29-02). Recorded at HEAD `591c0e241b943a6d1a6cfedf871d9db0ef7b9308`.

<!-- task-completion: 29.02 cycle=783cf08c933e49609822048b0de0a341 cc14deddcfdbdd9b2297c4728bc5ab2a769a32dfbe919f89b8436fdaa319c676 -->
29.02 — Never replay a self-hosted run recorded with a different outcome (macOS host, Darwin 25.6.0, 2026-10-25).

Implementation
- tools/evidence_store.py: a run's identity (and so its case and request IDs) derives from everything it asserts: task, origin, source, content digest, outcome and note. Recording identical content with a different outcome or note is a new run; an identical assertion replays its own run. The summary also records the content digest (and run name).
- `record --run ID` identifies a run by (task, ID) alone: the same ID and assertion replays; a different outcome or content is refused ("already recorded a different assertion; use a new run ID").
- A run recorded under the pre-29.02 derivation replays only when its recorded run/summary asserts exactly the request; otherwise it is left alone and a new run is recorded. Results now report the outcome.
- Task definition aligned via native edit (progress note bd45981344cb48e98f2940a25a283a00): a mismatched pre-change case is left alone rather than refused, since refusing would contradict the first acceptance criterion.
- Docs: tools/README.md (identity rule, --run, explicit identities recommended to other adopters), doc/run-evidence.md, doc/testing.md.

Verification (run during implementation)
- tests/test_self_hosting.py, 4 new tests: the reviewed defect (same file passed then failed -> two runs, outcomes passed and failed, same stored object); a changed note is a new run; identical assertions replay their own runs; a run recorded by the helper at commit 591c0e2 (extracted with git archive and run as a subprocess) replays for the same assertion and not for a changed outcome; --run reuse, refusal of a changed outcome and of changed content, and a distinct --run; a record killed (os._exit) before close and retried with --outcome failed records a new failed run, and retrying the original assertion resumes and closes its run.
- Negative control on an unfixed `git archive HEAD` copy: the changed-outcome test fails with a silent replay, --run is unrecognized, and the interrupted retry fails with "request ID is already bound to a different request body".
- test_self_hosting, test_run_evidence, test_documentation_audit, test_architecture_links: 55 OK. check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- A run interrupted before closing and retried with a different assertion stays open, holding its evidence, until its own assertion is retried (documented).
- The pre-change test extracts the helper from commit 591c0e2 by hash; a history rewrite would require updating it.
- Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 29.02 cycle=783cf08c933e49609822048b0de0a341 cc14deddcfdbdd9b2297c4728bc5ab2a769a32dfbe919f89b8436fdaa319c676 -->

<a id="todo-29-03"></a>
## 29.03 — Report an over-budget store after writes and in status

### Completion recorded 2026-10-25T20:46:15+00:00

Canonical task: [29.03](TASKS.md#todo-29-03). Recorded at HEAD `52ef4f981f7b1b3d4e08b52a75a64f3ab7ec5a12`.

<!-- task-completion: 29.03 cycle=bec7902b680c40aea8948230fb3f8aa2 fbcb9a8471973f3b993a2eb99bd904bf7eb87ac7e85b215778c019bd7aaf6d1d -->
29.03 — Report an over-budget store after writes and in status (macOS host, Darwin 25.6.0, 2026-10-25).

Implementation
- cli/maintenance.py: budget_check() compares the stored total (the plan's stored_bytes, from object metadata only) with [retention] max_bytes and returns max_bytes, stored_bytes, status (below/at/over), over_bytes and automatic; holding() groups a budget report's remaining evidence by reason.
- cli/__init__.py: after a command that published (or `stage`), the check runs before output. When over budget, the --json envelope gains an additive `budget` member (with `inspect: ledgislate maintenance plan`); within budget it is unchanged. Human mode prints a stderr warning naming stored bytes, the overrun, the budget and `maintenance plan` when automatic maintenance is off; with it, the run's line now includes any remaining shortfall and its holds, a new warning reports a run that could reclaim nothing and what holds the rest, and a failed run adds the plain warning. Reporting never changes results, outcomes or exit codes, and a failed check reports nothing.
- cli/commands.py: `status` reports `budget` whenever max_bytes is set, with `last_automatic` (state, start, status, shortfall, held_by) under automatic maintenance.
- Docs: doc/retention.md "Reporting an over-budget store (29.03)", doc/run-evidence.md budget scope, doc/testing.md "Budget reporting checks (29.03)".

Verification (run during implementation; progress note f14375b0c95e4656b4965258852422c5)
- tests/test_budget_reporting.py (6 tests): no budget reports nothing; status below/at/over matching the plan's stored total; within budget nothing new in either mode; over budget without automatic maintenance: envelope member, outcome succeeded, empty stderr, human warning, and no report from status, maintenance plan or a replay; a pinned store that can never meet its budget with automatic maintenance: shortfall and pin:baseline holds after a packing run, a "could reclaim nothing" warning after the next, the envelope member with automatic=true, and status last_automatic completed/shortfall with holds; Sentinels show no reads of existing payloads and no compression during an over-budget write and status.
- Negative control on an unfixed `git archive HEAD` copy: 4 of 6 fail (the two "nothing reported" tests pass there by construction).
- test_budget_reporting, test_automatic_maintenance, test_cli_envelopes, test_budget_accounting, test_evidence_budget, test_budget_incremental, test_budget_expansion: 49 OK.
- test_retention_maintenance, test_retention_classes, test_run_evidence, test_cli_recording, test_retention_holds, test_documentation_audit, test_architecture_links: 70 run; the only failure (docs audit: new module undocumented) was fixed by the testing.md section, and test_documentation_audit with test_architecture_links then passed.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- In --json mode the envelope reflects the store after the write and before the automatic run, which follows the output by 25.02's design; that run's outcome is reported through status and maintenance runs.
- With max_bytes set, each write and status loads the case book and object metadata for the check (no payload I/O).
- Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 29.03 cycle=bec7902b680c40aea8948230fb3f8aa2 fbcb9a8471973f3b993a2eb99bd904bf7eb87ac7e85b215778c019bd7aaf6d1d -->

<a id="todo-30-01"></a>
## 30.01 — Build retention proposals and budget checks in linear time

### Completion recorded 2026-10-26T19:28:28+00:00

Canonical task: [30.01](TASKS.md#todo-30-01). Recorded at HEAD `0d8b412ae557662bfddc34f1dc78fb00c5ed01e1`.

<!-- task-completion: 30.01 cycle=3c3d5493bffe4653833d0c1e9ab70f11 0dd56b2b0ca7c19e6051e2bf65281eb412ca6d68f1c84f2c913d2f4e9c04df13 -->
30.01 — Build retention proposals and budget checks in linear time (macOS host, Darwin 25.6.0, 2026-10-26).

Implementation
- domain/holds.py propose: each original's derivatives are indexed once per proposal, replacing a scan of every attachment per object (quadratic -> linear). New proposal_objects(attachments) returns exactly the objects a proposal has rows for: the union of every capture record's objects.
- cli/maintenance.py budget_check: the stored total now comes from capture records (new ledger method retention_attachments) and object sizes over proposal_objects; it loads no cases and builds no proposal. Its figures equal the plan's stored_bytes, so 29.03 reporting and status are unchanged.
- Docs: doc/performance.md (30.01 gap marked fixed, with before/after), doc/retention.md (what the budget check reads), doc/testing.md "Proposal scaling checks (30.01)".

Verification (run during implementation; progress note ca59d6d04aee4066addba4c156add402)
- tests/test_proposal_scaling.py (3 tests): a counting oracle shows propose walks the attachments a constant number of times at 100, 1,000 and 5,000 objects; derivatives equal a brute-force join over 25 randomized stores (shared objects, derivative chains, unknown originals, a lease and a pin) and rows equal proposal_objects; on a real store, status's budget total equals the plan's before and after maintenance apply packed or deleted, and budget_check succeeds with case loading and proposal building patched to fail.
- Negative control (ad-hoc script on a `git archive HEAD` copy, same fixture): the previous propose walks attachments 79/774/3,900 times at 100/1,000/5,000 objects (773 ms at 5,000); the new one walks them twice (15 ms).
- test_proposal_scaling, test_retention_holds, test_budget_reporting, test_budget_accounting (payload/compression sentinels), test_evidence_budget, test_budget_incremental, test_budget_expansion: 40 OK.
- test_retention_maintenance, test_retention_classes, test_automatic_maintenance, test_retention_derivatives, test_documentation_audit, test_architecture_links: 66 run; the only failure (docs audit: new module undocumented) was fixed by the testing.md section and the rerun passed.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- A below-budget check still opens every capture record (linear metadata reads), the first of the two options the task allowed; a maintained accounting summary would make it constant.
- Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 30.01 cycle=3c3d5493bffe4653833d0c1e9ab70f11 0dd56b2b0ca7c19e6051e2bf65281eb412ca6d68f1c84f2c913d2f4e9c04df13 -->

<a id="todo-30-02"></a>
## 30.02 — Project all gates from one shared candidate context

### Completion recorded 2026-10-26T19:46:57+00:00

Canonical task: [30.02](TASKS.md#todo-30-02). Recorded at HEAD `3463892d0827d1ebe7e7769e6c6f08527a2449a6`.

<!-- task-completion: 30.02 cycle=00cbc91f6f624a1197c2ec54f0d650e1 24bcd1096b611d13ddf684f2eb9c498a42ad7ebf05cb0f15451f2c5c46749393 -->
30.02 — Project all gates from one shared candidate context (macOS host, Darwin 25.6.0, 2026-10-26).

Implementation
- domain/candidates.py: Inventory keeps its content_id digest after first computing it (immutable value; equality, hashing and pickling unchanged).
- services/invalidation.py gate_projections: one candidate digest and one SetIndex of the admitted policy's sets per call; every gate is projected with project_indexed; gates with identical inputs share their exclusion filtering. Nothing is cached across calls.
- domain/impact_index.py: SetIndex keeps a path map; project_indexed applies normalized identities (24.02) itself, with the normalize rules and map in its key. Fixed: global sets contributed include-minus-exclude instead of every included path as the reference does (no production caller existed before this task).
- tests/test_operation_traces.py: the `sets-ignored` production mutation now breaks the shared SetIndex, since production no longer calls fingerprints.select for declared projections; it is caught again.
- Docs: doc/invalidation.md, doc/performance.md (30.02 gap marked fixed), doc/testing.md "Projection service checks (30.02)".

Verification (run during implementation; progress note ca395dfb630d4ee8b05b155d92fc2cbe)
- tests/test_projection_service.py (3 tests): production gate_projections equals a copy of the pre-30.02 per-gate project service over 12 randomized catalogues and inventories (declared, normalized, excluding, candidate and artifact gates; required and optional; consumed selections; missing context; unclassified paths; with and without normalizer content); project_indexed equals project for excluding global sets; one inventory digest per call and selector matches not growing from 10 to 100 gates at 200 and 1,000 paths.
- Negative control on a `git archive HEAD` copy: 10/100 digests instead of 1/1, and the global-set equality fails.
- Timing, same fixture, 100 mixed gates: 2,042 -> 150 ms at 1,000 paths; 6,977 -> 934 ms at 5,000.
- test_projection_service, test_invalidation_performance, test_invalidation_refresh, test_execution_environment, test_gate_normalizers, test_gate_exclusions: 65 OK (12 skipped).
- Candidate, invalidation, policy, qualification, tracked-rules and operation-trace modules: 140 run; the only failure (sets-ignored mutation) was fixed and NegativeControls rerun OK.
- test_cli_workspace, test_tracked_catalogue, test_candidate_integration, test_candidate_discovery, test_documentation_audit, test_architecture_links: 81 run; the only failure (docs audit: new module undocumented) was fixed and the rerun passed.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- Per-gate normalizer and exclusion rules are still matched per gate over that gate's own paths, proportional to its output.
- Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 30.02 cycle=00cbc91f6f624a1197c2ec54f0d650e1 24bcd1096b611d13ddf684f2eb9c498a42ad7ebf05cb0f15451f2c5c46749393 -->

<a id="todo-30-03"></a>
## 30.03 — Materialize a candidate without quadratic path lookups

### Completion recorded 2026-10-26T19:53:52+00:00

Canonical task: [30.03](TASKS.md#todo-30-03). Recorded at HEAD `3685407a869c7eeb28455af2cfbf8939fd03daa5`.

<!-- task-completion: 30.03 cycle=1374d181c384445989c2c0e4deee97a2 1be96aa465c130a0bd4abbdf9f589346545ea47b9147dd97561381d87dc74e56 -->
30.03 — Materialize a candidate without quadratic path lookups (macOS host, Darwin 25.6.0, 2026-10-26).

Implementation
- adapters/files/materialize.py: the content check looks each path's inventory entry up in a path->entry map built once, replacing a linear search of the inventory per path. Refusals (LFS pointers, identity mismatches, collisions, captured attributes) and receipts are unchanged.
- Docs: doc/performance.md (30.03 gap marked fixed, with timings), doc/testing.md "Materialization lookup checks (30.03)".

Verification (run during implementation; progress note b71309009a3e4a87a0c693d2253a0632)
- tests/test_candidate_materialize.py, new test_path_lookups_do_not_grow_with_the_candidate: store-backed file sets of 1,000/4,000/12,000 files with the inventory's entries wrapped to count passes; the count is constant (5) at every size and every file is materialized.
- Negative control on a `git archive HEAD` copy with the updated test: passes [1005, 4005, 12005], failing.
- Timing, 12,000 files on macOS APFS: 11,603 ms before, 5,347 ms after; the rest is file creation and read-back verification.
- test_candidate_materialize: 10 OK. test_candidate_gate, test_check_isolation, test_execution_runner, test_integration_results, test_candidate_invocation: 81 OK (21 skipped: Linux-only process capture). test_documentation_audit, test_architecture_links: OK.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- Bounded-memory streaming of materialization is task 30.10.
- Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 30.03 cycle=1374d181c384445989c2c0e4deee97a2 1be96aa465c130a0bd4abbdf9f589346545ea47b9147dd97561381d87dc74e56 -->

<a id="todo-30-04"></a>
## 30.04 — Validate each Python batch operation once

### Completion recorded 2026-10-26T20:08:04+00:00

Canonical task: [30.04](TASKS.md#todo-30-04). Recorded at HEAD `c287c240538fe8436a74e0d00cb4b0724ca57795`.

<!-- task-completion: 30.04 cycle=01cb4e5eb679456ebcc2094fc9b2c2ae ee6a5f19ea183e57310ec26c474949cefa8e73368db5f9111bf3b2a46ad8d480 -->
30.04 — Validate each Python batch operation once (macOS host, Darwin 25.6.0, 2026-10-26).

Implementation
- services/batches.py: parse_request's per-operation checks are now parse_operation(raw_op, index), used for every operation of a request (same checks and messages). New admit_operation(request_id, expected, row, index) admits one more operation as parsing the request so far would: a JSON round trip, then the request ID, the expected entry of a case touched first, and the row.
- api/v1/ledger.py Batch._add: admits each new row once and keeps touched cases incrementally; earlier rows are never parsed again. request(), preview() and apply() still parse the complete request once.
- One behaviour difference: a row json.dumps cannot encode raises the same TypeError as before but is no longer left in the builder's operation list.
- Docs: doc/api.md (builder admission), doc/performance.md (30.04 gap marked fixed), doc/testing.md "Batch builder checks (30.04)".

Verification (run during implementation; progress note ed1f2b5d30694f8097d8344e5b18f719)
- tests/test_batch_builder.py (3 tests): over 60 randomized call sequences with invalid input of every kind the parser refuses, each refusal (type and message), the kept operations and the final request equal a copy of the pre-30.04 builder; a replay with expected naming exactly the touched cases compares more than 20 complete requests byte for byte; a built request equals parsing its own JSON; one admission per operation while building and one final parse at 100, 300 and 900 operations.
- Negative control on a `git archive HEAD` copy (row parses counted via _fields): 5,150 / 45,450 / 406,350 admissions and 322 / 1,611 / 8,392 ms at 100/300/900 operations; working tree 200 / 600 / 1,800 and 11 / 9 / 99 ms.
- Batch, API and scripting modules (test_batch_builder, test_api_v1, test_batch_evidence_kinds, test_batch_expectations, test_batch_imports_empty, test_batch_imports, test_batch_legacy_receipts, test_batch_requests, test_batch_validation, test_successor_adoption, test_scripting_equivalence, test_scripting_examples): 113 OK.
- test_batch_concurrency, test_reset_actions, test_scripting_equivalence_faults, test_scripting_gate, test_documentation_audit, test_architecture_links: 70 run; the docs-audit failure was fixed and rerun OK, and the two installed rows were then run properly.
- Installed rows: a wheel built from the working tree, installed in a fresh Python 3.11 venv; LEDGISLATE_INSTALLED_PYTHON set; test_scripting_gate and test_scripting_installed: 15 OK, exit 0.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 30.04 cycle=01cb4e5eb679456ebcc2094fc9b2c2ae ee6a5f19ea183e57310ec26c474949cefa8e73368db5f9111bf3b2a46ad8d480 -->

<a id="todo-30-05"></a>
## 30.05 — Verify each inspected capture once and index derivations

### Completion recorded 2026-10-26T20:17:47+00:00

Canonical task: [30.05](TASKS.md#todo-30-05). Recorded at HEAD `5eabe0f88deab35917866fbc5242a195dacd0607`.

<!-- task-completion: 30.05 cycle=55fa68b00cdd476ba808061854f2cab3 b859c6394e5ecd0fbb49cd25d55df7893b033a1f1cdb21eb7d7339e986605006 -->
30.05 — Verify each inspected capture once and index derivations (macOS host, Darwin 25.6.0, 2026-10-26).

Implementation
- storage/evidence.py: ObjectChecks caches object verification for one operation, keyed by content-addressed ObjectID (a size, or a remembered IntegrityFailure raised afresh), plus verified directory-manifest bytes. read_capture and directory_manifest accept it; a directory's manifest is read and verified once and then parsed. The manifest's separate digest recheck was removed because read_object already verifies loose and packed copies against the digest.
- storage/references.py: status accepts and passes the checks.
- storage/inspection.py: Inspector holds the checks and an original->derivatives index read once; inspect and evidence_ref accept one (a fresh one per call otherwise), and inspect no longer re-verifies what status verified.
- wiring FileLedger.inspect_evidence (behind evidence, readiness and status): one Inspector per call.
- Docs: doc/evidence-capture.md (per-operation inspector), doc/performance.md (30.05 gap marked fixed), doc/testing.md "Inspection verification checks (30.05)".

Verification (run during implementation; progress note e6a673fd53394a53965188b3d588582c)
- tests/test_inspection_checks.py (7 tests, counting object-file and derivation-record reads): message object read once; directory manifest once and each distinct file object once; 20 captures of identical bytes read once; a packed object's pack read once; derivation records read once per operation; a shared inspection equals separate inspections for owned, shared, corrupt (including shared), missing, deleted, withdrawn, derivative, damaged-directory and unknown captures; a new operation sees damage made after an earlier one.
- Negative control (standalone script with the same counters, `git archive HEAD` copy vs working tree): message 2 -> 1 reads; directory manifest 3 -> 1; 20 shared captures 40 -> 1; derivation-record reads for 30 captures with 10 derivations 410 -> 20.
- test_inspection_checks, test_evidence_inspection, test_cli_inspection, test_evidence_gate, test_portable_records, test_execution_reports, test_lock_ordering, test_batch_validation, test_evidence_lifetimes, test_storage_representations, test_storage_integrity (corrupted and replaced objects): 121 OK (5 skipped).
- test_evidence_budget, test_evidence_capture, test_evidence_withdrawal, test_retention_derivatives, test_cli_recording, test_api_v1, test_documentation_audit, test_architecture_links: 91 run; the only failure (docs audit: new module undocumented) was fixed and the rerun passed.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- Verification is shared within one operation only, by design; there is no persistent cache.
- Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 30.05 cycle=55fa68b00cdd476ba808061854f2cab3 b859c6394e5ecd0fbb49cd25d55df7893b033a1f1cdb21eb7d7339e986605006 -->

<a id="todo-30-06"></a>
## 30.06 — Assess readiness from one evaluation and indexed edges

### Completion recorded 2026-10-26T20:39:05+00:00

Canonical task: [30.06](TASKS.md#todo-30-06). Recorded at HEAD `4239aab515df6337b5cbca14c6861eef996b1c99`.

<!-- task-completion: 30.06 cycle=7abc880489714593943186ee95c64302 582141224e4c5705d98ca13b49630a919c0a1833ee254da2b6039d3fd0778268 -->
30.06 — Assess readiness from one evaluation and indexed edges (macOS host, Darwin 25.6.0, 2026-10-26).

Implementation
- domain/readiness.py assess: evaluates the evidence-adjusted qualification once and passes it with that evaluation to satisfaction, instead of satisfaction evaluating a rebuilt case book again; each gate's incoming requires/consumes edges are indexed once (graph order kept); a qualification whose evidence changes nothing is not copied and revalidated.
- domain/satisfaction.py: new satisfied(case, qualification, evaluation, now), used by assess and by satisfaction(); decisions and predicates grouped by gate once (recorded order kept).
- domain/contracts.py evaluate: each instance's structured-report policy mapped once (first revision naming an instance wins, as before).
- No readiness answer is cached; waiver expiry, withdrawals and evidence availability are read on every assessment.
- Docs: doc/cases.md, doc/performance.md (30.06 gap marked fixed), doc/testing.md "Readiness scaling checks (30.06)".

Verification (run during implementation; progress notes 07b3dca0c0b74f4b827cb813d1118772 and e12cf586d47445a698edaab9be976466)
- tests/test_readiness_scaling.py (3 tests): assess equals a copy of the pre-30.06 algorithm over 40 randomized populations (requires/consumes chains, optional gates, passes and failures, waivers and not-applicable decisions with expiry, replaced consumed results, withdrawn or missing evidence); per-gate readiness equals the independent reference model (spec/reference_model.py) over 60 randomized decision-free populations with and without unusable evidence, more than 1,000 gate comparisons (a deliberately broken readiness fails it); at 200/800/3,200 independent and chained gates, 1 evaluation, 1 qualification validation and a constant 20 passes over the graph's edges.
- Negative control on a `git archive HEAD` copy: (evaluations, validations, edge passes) = (2, 3, 250/850/3,250), failing. Timing on macOS: 3,200 gates 1,041 -> 175 ms (mixed) and 1,065 -> 162 ms (chain).
- Domain, graph, qualification and reset modules, including the fixture-based reference checks (test_domain_contracts, test_domain_fixtures, test_domain_replay, test_graph_*, test_qualification_*, test_reset_epochs, test_reset_propagation, test_reset_proposals, test_execution_reports): 235 OK (5 skipped).
- test_qualification_gate, test_reset_gate, test_reset_batches, test_hardening_gate, test_scripting_equivalence, test_storage_performance, test_documentation_audit, test_architecture_links: 67 run; the only failure (docs audit: new module undocumented) was fixed. After the reference-model test: test_readiness_scaling, test_documentation_audit, test_architecture_links: 41 OK.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- The reference model has no waivers or not-applicable decisions, so those populations are compared with the previous implementation only.
- evaluate's own per-gate work (linear in gates) is unchanged apart from the report-policy lookup.
- Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 30.06 cycle=7abc880489714593943186ee95c64302 582141224e4c5705d98ca13b49630a919c0a1833ee254da2b6039d3fd0778268 -->

<a id="todo-30-07"></a>
## 30.07 — Capture an ordinary staged commit without rebuilding Git objects twice

### Completion recorded 2026-10-26T21:06:36+00:00

Canonical task: [30.07](TASKS.md#todo-30-07). Recorded at HEAD `ed330044a66909ceabf2c38ca5fcf282826fbe82`.

<!-- task-completion: 30.07 cycle=3d2b4bffe67f4015815104412fb48a5d 203e2b8de8779efff0009ec608f0714dbd69fe1a01c6f0f1d2f526a254b24f68 -->
30.07 — Capture an ordinary staged commit without rebuilding Git objects twice (macOS host, Darwin 25.6.0, Git 2.54.0, 2026-10-26).

Implementation
- adapters/git/invocation.py: after every existing guard (ambient overrides, worktree check, frozen index snapshot and framing, configuration and repository-state refusals, unmerged and skip-worktree refusals), a staged selection without --amend (the hook's empty argv, plain -m and flag argv) is computed from the frozen snapshot: the tree hashed with the staged adapter's tree hash (intent-to-add excluded), the named blobs checked present with `cat-file --batch-check` without reading bytes (a missing object gives the native path's error), and HEAD as the parent. Bytes are read only when retaining. Every other mode, --amend included, runs the previous native private-repository selection, moved unchanged into _native_selection. The post-capture rediscovery, index-snapshot and configuration recheck stays.
- The guard reads configuration once (`config --list -z`, checked to match `config --get` semantics) instead of nine processes; discovery (adapters/git/discovery.py) answers five queries with one `rev-parse`, falling back per query when a path contains a newline.
- wiring capture: staged-only argv captures once (its internal two observations of context, snapshot and configuration are the race check, and the selection comes from the snapshot alone); other modes still capture twice and compare.
- Docs: doc/commit-invocations.md (ordinary staged commit), doc/repositories.md (batched discovery), doc/performance.md (30.07 gap marked fixed), doc/testing.md "Hook capture checks (30.07)".

Verification (run during implementation; progress note 7cb6784675894396b8344639e0fe6de5)
- tests/test_hook_capture.py (6 tests): staged-only captures equal the native path's in kind, content identity, inventory, context, provenance (including retained blob mapping) and materialization for partial staging, deletion, intent-to-add, symlink, executable, untracked files, unborn, detached, alternate index, empty change and several argv forms, retained or not, with trees equal to `git write-tree`; the hook capture at 0/16/64 MiB tracked binaries runs the same number of Git processes (under 40) and reads no object bytes; -a, --amend and pathspec argv still run native Git; a missing object is refused identically; discovery's newline fallback.
- Negative control (standalone script, 300 files plus a 0/16/64 MiB binary, FileLedger.capture with commit_args=() and retain=False, `git archive HEAD` copy vs working tree): HEAD 96 Git processes, 389,342 / 67,499,536 / 268,826,120 output bytes, 1,269 / 2,043 / 5,074 ms; now 15 processes, about 71,000 bytes, 158 / 143 / 141 ms. A staged capture of the same repository: 7 processes, about 100–125 ms.
- Existing suites, all OK: test_candidate_invocation + test_action_invocation 29 (against real native commits, including unborn, detached, intent-to-add, SHA-256, alternate indexes, linked worktrees, racy-clean and cached-tree); test_candidate_invocation + test_candidate_discovery 36; hooks pre-commit, post-commit, reference-transaction, action invocation, staged and candidate gate 53; git commit wrapper + hooks gate 15; commit amend, metadata, races (12.05), mode matrix, merge hooks, rewrite/checkout hooks and reset actions 77; commit gate + hooks install 9; docs audit and links.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- A hook capture runs about twice a staged capture's Git processes (15 vs 7): discovery and the guard run twice for the race check, plus `git --version` for the recorded facts. It no longer depends on unchanged payload size.
- Measured on macOS only.
- Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 30.07 cycle=3d2b4bffe67f4015815104412fb48a5d 203e2b8de8779efff0009ec608f0714dbd69fe1a01c6f0f1d2f526a254b24f68 -->

<a id="todo-30-08"></a>
## 30.08 — Load only the cases an operation needs

### Completion recorded 2026-10-27T01:12:47+00:00

Canonical task: [30.08](TASKS.md#todo-30-08). Recorded at HEAD `aba1b85f478499b21071d0b6beb70b52477a242b`.

<!-- task-completion: 30.08 cycle=ffc43f97612d4c36ace4ca7bcaba7ce8 b7022b2cae67199196a0b69147d84a9580201c2823d3b79d99f395a65a478345 -->
30.08 — Load only the cases an operation needs (macOS host, Darwin 25.6.0, 2026-10-26).

Implementation
- domain/cases.py: CaseBook.has/replaced/with_case/summaries (plain books keep the previous logic) and LazyCaseBook, a book over one stored generation: get/current/history decode only the named case or a context's cases, `cases` decodes all (unchanged meaning), selections and listings come from the case index, changes are an overlay on the same generation that checks only the selections they change, equality compares contents, and construction from case tuples yields a plain CaseBook. Every book reconstruction (CLI, import, preparations, adoption, links, tracked rules, handoffs, withdrawals) goes through replaced/with_case.
- storage/case_index.py (new): derived per-generation index (case-indexes/<generation>.json) of each case's projection digest, context, state, archived flag, profile and selections, outside the published format; entries are used only while their digest is the manifest's; built from the previous generation's index plus changed projections; damaged projections refuse only questions that need them. Only the writer of a generation stores it, right after publishing; reads never write.
- storage/cases.py: load_cases returns a LazyCaseBook over StoredCases (verified on-demand loads from one manifest; a context's current case from the index, confirmed against that case's own projection); transact publishes only overlay cases and cases whose selections changed; load_every_case for whole-store work that must see damage at once (diagnosis).
- `cases` (CLI) and Ledger.cases() list from the index; batch preview checks only stored evidence of the named cases and their predecessors.
- Docs: doc/cases.md, doc/performance.md (30.08 gap marked fixed), doc/testing.md "Case scoping checks (30.08)".

Verification (progress notes 1e4a5dc092de43a0a3b55b153a6e784b, 69917565ecee49dc80cc59433978c896, dcdeb0440b184962b33c61b710c6c092)
- tests/test_case_scoping.py (4 tests): projection opens identical among 1, 120 and 1,000 cases (CLI status by repository and ID, check, evidence: 1; done: 3; API snapshot: 1; API batch: 3; listing: 0); after every step of a workflow (record, unselected begin, select, reselect, close, successor with adoption, two-case batch, reset) the lazy book, each context's current case and history, and the listing equal a full decode, and the writer's index is stored; a damaged unrelated projection leaves the named case, the repository's current case, recording and the listing working while a full decode refuses, and the case's own damage refuses; reads leave the root unchanged.
- Negative control (same test on a `git archive HEAD` copy): reads open 1 / 120 / 1,000 projections, writes 2 / 121 / 1,001, the listing 1,000 at 1,000 cases.
- Full suite (4 background shards, after fixing three regressions the first full run exposed: class-based rebuilds of a lazy book, eager-damage diagnosis, preview readiness for uncaptured inline evidence): all passing except the background signal baseline (test_cli_envelopes, test_git_commit_wrapper, test_platform_matrix SIGINT) and test_bootstrap/test_foundations_integration 'module' entry, which fail identically on HEAD; test_acceptance_gate, test_cli_input and test_cli_gate failures in the background pass in the foreground (17 OK); the fault-matrix shard passed (21 tests, OK). Installed rows against a wheel of this tree: test_scripting_installed and test_scripting_gate OK.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- Readers of a root written before 30.08 (no stored index yet) build the index in memory by decoding every case until the next write stores one.
- Whole-store commands (verify, retention planning, export) still decode every case by design.
- No Ledgislate store records were created.
<!-- /task-completion: 30.08 cycle=ffc43f97612d4c36ace4ca7bcaba7ce8 b7022b2cae67199196a0b69147d84a9580201c2823d3b79d99f395a65a478345 -->

<a id="todo-30-09"></a>
## 30.09 — Find retry receipts and leftover temporaries without scanning history

### Completion recorded 2026-10-27T04:09:32+00:00

Canonical task: [30.09](TASKS.md#todo-30-09). Recorded at HEAD `12ab99a7f0d77942633810ecb5f405a0720c5430`.

<!-- task-completion: 30.09 cycle=9c611c07c3a8494dab3c02ed5a4e2dba 63fac7e387d005fc0bc4012b7d197955f599be7de905ee747c577f1cc2eb828d -->
30.09 — Find retry receipts and leftover temporaries without scanning history (macOS host, Darwin 25.6.0, 2026-10-26).

Implementation
- storage/request_index.py (new): a derived request index outside the published format (no format change; the task definition was edited to say so). request-index/<operation>.json records each published operation's sequence, generation, transaction digest and request digest; through.json names the head it is complete through; claims/<operation> is written by publish_locked before any other file of a publication. Entries are written only by a writer holding the lock after the root names the generation; published history only grows from the head, so an entry proves membership, and it is still checked against the transaction's bytes, sequence, generation and bound request digest. With the index complete through the head, a missing entry and no claim prove a request unpublished without listing; a claim without an entry (a possible unpublished branch), or a lagging, missing or foreign index, falls back to the previous full scan, so orphan branches refuse exactly as before. The writer catches the index up after each publication or recovery, walking only the missing tail; from nothing it lists transactions once to claim existing operations. Reads never write it.
- storage/recovery.py: _published uses the index first; submit and recovery catch it up under the lock.
- storage/files.py write_durable(staging=...) and storage/publication.py: publications make temporaries in writer-staging/ and link them into place; publication sweeps only the root's own files, pending/ and writer-staging/; explicit recovery and rebuild also sweep the history directories (history=True), where older writers left theirs.
- Docs: doc/recovery.md (sweep and "Request index (30.09)"), doc/performance.md (30.09 gap marked fixed), doc/testing.md "Request index checks (30.09)". tests/test_storage_publication.py counts the claim's link and sync; tests/test_lock_ordering.py expects legacy temporaries beside history to survive publication and be removed by explicit recovery.

Verification (progress notes 0737f90ee8f74c6e87545139c22729cb, 906126d88c9e462db612a0f7dc4a6c8c)
- tests/test_request_index.py (5 tests): entries listed and history files opened by a new write, the latest retry and the oldest retry are the same at 10, 100 and 500 transactions; replays, body conflicts and unknown requests are identical with and without the index; a lagging index after a simulated death before indexing still replays and is caught up; a root without an index is claimed and indexed by its next write; staging temporaries are swept by publication and legacy ones only by explicit recovery.
- Negative control (same counters, `git archive HEAD` copy): a write listed 58 / 508 / 2,508 directory entries and an oldest retry read 33 / 303 / 1,503 history files (656 ms at 500 transactions); now 10 entries and 2 files (about 1 ms) at every size. Writes are about 20 ms slower (claim and index fsyncs, constant).
- Storage suites, including orphan-branch refusals and SIGKILL at all 38 publication checkpoints (test_storage_recovery), publication OS-error injection at every sync, link and replace (test_storage_publication), snapshots, versions, repair, integrity and legacy receipts: pass.
- Full suite (wheel of this tree for the installed rows): the fault matrix passed (17 tests); other shards' only failures are the background signal baseline and the bootstrap/foundations 'module' entry baseline that fails identically on HEAD; test_lock_ordering (updated expectation) and test_cli_gate pass in the foreground; installed scripting rows OK.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- A root written before 30.09 is scanned as before until its next write builds the index.
- No Ledgislate store records were created.
<!-- /task-completion: 30.09 cycle=9c611c07c3a8494dab3c02ed5a4e2dba 63fac7e387d005fc0bc4012b7d197955f599be7de905ee747c577f1cc2eb828d -->

<a id="todo-30-10"></a>
## 30.10 — Stream candidate observation and materialization with bounded memory

### Completion recorded 2026-10-27T04:26:52+00:00

Canonical task: [30.10](TASKS.md#todo-30-10). Recorded at HEAD `c922138ee596be002495adeee0246717162439a9`.

<!-- task-completion: 30.10 cycle=393a07a8791f44178de66010b7c62da0 f2eaf1faf2841d7fab5e0bfb8e3791e772bf968a3d781967622c87d552939acd -->
30.10 — Stream candidate observation and materialization with bounded memory (macOS host, Darwin 25.6.0, 2026-10-26).

Implementation
- adapters/files/workspace.py: each file is hashed in 1 MiB chunks and, with a store, streamed into the object store as it is hashed (evidence._store: locked temporary linked by digest; an existing identical object is shared), never held whole. Only the first observation pass stages; the second hashes and must agree, so content is never staged twice and drift detection is unchanged.
- adapters/files/materialize.py: every source is checked present before any byte is read (same refusals and order as before); each object is then streamed from one `cat-file --batch` session (one request, one answer) or the verified store into a private staging directory; one read of each written file checks the LFS pointer and identity and gives the receipt digest; a blob named by several paths is read once and copied; captured attributes are evaluated from the staged .gitattributes; the destination is claimed with mkdir (existing refused as before) and replaced by the staging directory only after every check, and any failure removes both.
- Docs: doc/workspace-capture.md, doc/materialization.md, doc/performance.md (30.10 gap marked fixed), doc/testing.md "Streaming candidate checks (30.10)". tests/test_candidate_materialize.py forges blob bytes through the streaming session.

Verification (run during implementation; progress note 4d704ce36db4490dab226f32ddcaccc6)
- tests/test_streaming_candidates.py (5 tests): tracemalloc peaks under 6 MiB observing 8/32/64 MiB files with and without a store (the retained object equals the file); materializing 16/64/128 MiB candidates of one repeated 4 MiB blob, the store read once; a Git candidate with a 32 MiB blob named twice streamed from one session; a write failure partway leaving no destination or staging directory, then a successful retry; an existing destination still refused untouched.
- Negative control (same fixtures, `git archive HEAD` copy): observation 16/64/128 MiB (32/128/256 with a store) and materialization 24.1/72.1/136.1 MiB before; 2.0 MiB and 2.3 MiB after at every size.
- Existing suites: materialization, check isolation and candidate gate 41 OK; workspace, materialization and CLI workspace 31 OK; candidates, execution runner, integration results, invalidation gate, capture retry, evidence lifetimes and pure reads 123 OK (21 skipped: Linux-only process capture). Docs audit and links OK.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- Private execution, which materializes inside Linux-only process capture, was not run on this macOS host; it uses the materialization path tested here.
- Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 30.10 cycle=393a07a8791f44178de66010b7c62da0 f2eaf1faf2841d7fab5e0bfb8e3791e772bf968a3d781967622c87d552939acd -->

<a id="todo-30-11"></a>
## 30.11 — Read Git blobs in one session and reuse normalized identities

### Completion recorded 2026-10-27T04:38:16+00:00

Canonical task: [30.11](TASKS.md#todo-30-11). Recorded at HEAD `b4e5ea357fb1dee1f37b4de1e830d6da26200447`.

<!-- task-completion: 30.11 cycle=ffa514ae832f4f7788c31054d30aa024 9299b4ca1ed7d15711774786a1d7cdd2c601c1872d6774c5f97fe9542a549621 -->
30.11 — Read Git blobs in one session and reuse normalized identities (macOS host, Darwin 25.6.0, 2026-10-26).

Implementation
- adapters/git/blobs.py: BlobSession, one `git --no-replace-objects --git-dir D cat-file --batch` process (no lazy fetch, no file-system monitor, no prompts) answering one request at a time; each read validates the identity, refuses a non-blob, reads past and refuses a blob over the limit (the session stays in step), returns None for a missing object, and hashes the bytes again. read_blob keeps its API and messages as a one-shot wrapper.
- wiring: FileLedger.blob_reader(root, context, candidate) resolves the case's repository once and reads every object through one session (retained bytes first); candidate_blob keeps its signature; the port declares it; the CLI's normalizer input uses it.
- services/invalidation.normalized_identities: each blob read once, every normalizer it needs run, bytes released; pure results reused from a bounded process-local cache keyed by (versioned normalizer, raw identity); unavailable bytes never cached; nothing written, so inspection stays read-only.
- Docs: doc/rule-language.md (reading and reuse), doc/performance.md (30.11 gap marked fixed), doc/testing.md "Blob session checks (30.11)".

Verification (run during implementation; progress note 0923c895d0014e368b4aa877baf1746b)
- tests/test_blob_session.py (5 tests): one cat-file process for normalized identities over 30 and 300 blobs; identities equal normalize() of the bytes `git cat-file blob` returns; a repeat call does no reads and unavailable bytes are not remembered; non-blob, oversized (session still in step), missing, malformed identity and a `git replace` replacement object handled as before; the CLI `impact` with a normalizing gate reads through one --batch session with no -t/-s calls.
- Negative control (300 distinct blobs through the production read path, `git archive HEAD` copy): 900 cat-file processes and 16.1 s before; 1 process and 83 ms after, with the same 300 identities.
- test_blob_session, test_gate_normalizers, test_tracked_catalogue, test_tracked_rules (existing blob-safety cases), test_projection_service, test_invalidation_refresh, test_invalidation_impact, test_cli_workspace, test_pure_reads, test_documentation_audit, test_architecture_links: 108 run; the only failure (docs audit: new module undocumented) was fixed and the rerun passed.
- check_architecture ok; validate_bundle passes; git diff --check clean.

Limitations
- The normalized-identity cache is per process by design (inspection never writes); a fresh CLI process starts empty.
- Full suite not rerun; no Ledgislate store records were created.
<!-- /task-completion: 30.11 cycle=ffa514ae832f4f7788c31054d30aa024 9299b4ca1ed7d15711774786a1d7cdd2c601c1872d6774c5f97fe9542a549621 -->

<a id="todo-30-12"></a>
## 30.12 — Design case storage whose current state is independent of history length

### Completion recorded 2026-10-27T05:34:23+00:00

Canonical task: [30.12](TASKS.md#todo-30-12). Recorded at HEAD `9d449157094d42e3547dbedc92188137726c0e6a`.

<!-- task-completion: 30.12 cycle=5dde0fe1a689401d9abc7fedc94b0d9c 93dc3939d399fcb669c2db8119377615e4fe1b89e6a593b37918e80e420409ed -->
Design case storage whose current state is independent of history length (design only; no production code changed).

Design: doc/case-storage-design.md, linked from doc/index.md; the 30.12 row of doc/performance.md cites it.
- Layout:
  - history entries (row versions with explicit predecessors; rows without an ID are append-only with a null key);
  - one immutable batch per write per case;
  - an append-only 64-ary log;
  - a persistent radix row map for lookups by ID, with derived keys (attempts per ticket, withdrawn/unavailable added and deleted, fresh predicate per gate/epoch/inputs);
  - a compact schema-2 current record with per-gate readiness locations; readiness over the located rows, with the full scan as its oracle.
- Covers format versioning and migration, exactly-once receipts, deterministic replay (which must return a lazy book), recovery, snapshot coherence, damage isolation, independent oracles and metadata accounting.
- A contract table checks every storage rule in the publication, recovery, storage-and-recovery, storage-versions, snapshots, cases and architecture docs.
- Superseded current records cannot be rebuilt from transactions, so reclamation-as-cache is rejected in favour of accounting (31.06).

Measured on the tests/test_storage_performance.py fixture (macOS, 2026-10-26; one case, three gates, manual results):
- current projection 27,295 / 192,716 / 928,316 B at 10 / 100 / 500 results;
- retained projections 201,180 / 10,200,811 / 234,848,211 B;
- 1,837 B per result (ticket 783, attempt 54, evidence 446, result 554).

Worked model, derived by encoding the fixture's actual rows in the layout (scratchpad simulation, not committed):
- current record 4.3 KB constant;
- metadata written per done 10.2 / 15.9 / 19.2 KB (O(log H));
- retained 0.10 / 1.5 / 8.8 MB (O(H log H) instead of O(H²));
- check reads 9.6 KB;
- about 12 files per write.

Review: an independent read-only review in three passes against the docs and code. The first two passes found substantive flaws, all addressed (in-place row replacement, missing collections, ID lookups, readiness scans, withdrawn/unavailable semantics, model arithmetic, whole-root readers, the second backup path, snapshot/views). The final pass found nothing significant.

Implementation tasks: the case-storage sequence 31.01, 31.07, 31.02, 31.03, 31.04, 31.05, 31.06, added and edited with native queuetie commands.

Checks run: test_documentation_audit and test_architecture_links (OK), tools/check_architecture.py and tools/validate_bundle.py (ok), git diff --check (clean), queuetie check --strict-evidence --generated (ok).

Limitations:
- The model comes from one fixture shape, in which all results are on one gate.
- File count rises to about 12 per write.
- A damaged shared batch can no longer be bypassed by --restore-earlier; it needs a backup or an acknowledged loss.
- 31.01 must confirm the model with the real implementation.
<!-- /task-completion: 30.12 cycle=5dde0fe1a689401d9abc7fedc94b0d9c 93dc3939d399fcb669c2db8119377615e4fe1b89e6a593b37918e80e420409ed -->

<a id="todo-31-01"></a>
## 31.01 — Store case history as immutable entries with a compact current-case record

### Completion recorded 2026-10-27T15:47:45+00:00

Canonical task: [31.01](TASKS.md#todo-31-01). Recorded at HEAD `3eff0d1c7f6c4842c40dd7df0112c8d13fd1c860`.

<!-- task-completion: 31.01 cycle=4d4190d03d3642ccacc9f533f46061e7 ac87dd669939a40ae9733b5e4fc48bab1e3518d67ed995fd8441455c24211e3c -->
Store case history as immutable entries with a compact current-case record (storage layout of the 30.12 design).

Implementation:
- src/ledgislate/storage/case_entries.py:
  - every row of every case collection, and of the qualification's lists, is an entry [collection, epoch, position, row, previous];
  - a row replaced in place names its predecessor's exact location; a removal or reordering rewrites that collection under a new epoch;
  - one immutable batch per write per case under history/<xx>/; candidates and the frozen policy are shared by digest;
  - an append-only 64-ary log;
  - a persistent radix row map for lookups by ID;
  - a schema-2 current record (header, qualification without its lists, policy digest, per-collection epoch and count, log and map roots);
  - rebuild reproduces the schema-1 value byte for byte.
- format.ENTRIES = 2; admission still refuses it (CURRENT stays 1) until 31.02.
- publication: writes history files through writer-staging and lists them in the pending intent.
- recovery: verifies them.
- cases.py: writes schema 2 at format 2 by diffing against the previous value in memory, decodes schema 2 by rebuilding, and makes replays (_load_cases_at) lazy.
- Docs: case-storage-design "As implemented" (with measurements), storage-versions, publication, recovery.

Checks run:
- Focused tests: tests/test_case_entries.py, 9 tests OK. They cover:
  - a constant record and write growth;
  - the full-decode oracle;
  - a lookup by ID reading one map path plus one batch;
  - the version chain and epoch rewrite;
  - recovery after a crash at every publication point, including history checkpoints, matching the uninterrupted record;
  - damage refused for that case;
  - pure reads;
  - earlier schema-1 generations readable and replays lazy;
  - format-1 roots unchanged and format 2 refused.
- Measured at 10 / 100 / 500 results (storage fixture, macOS 2026-10-26):
  - current record 4,933 / 4,939 / 4,939 B;
  - written per done 10,047 / 15,277 / 19,048 B, against a model of 10.2 / 15.9 / 19.2 KB;
  - retained 0.11 / 1.4 / 8.0 MB (schema 1: 235 MB at 500);
  - the oracle passed at 500.
- Full-decode oracle (tests/case_entries_oracle.py) at format 2 over 187 suite modules: 6,505 writes checked, 0 mismatches. The fault matrix with patched children: 7,827 writes checked, 0 mismatches. At every one of its 2,672 kill boundaries, recover-on-copy equals recover-in-place, the retry is accepted and the outcome equals the uninterrupted one.
- Remaining suite failures at format 2, classified:
  - verify, diagnose, rebuild, export/import and backup/restore read projection bytes and report schema 2 as unknown_schema (31.07);
  - one isolated-child digest comparison (python -I children stay at format 1);
  - environment baselines (installed rows without LEDGISLATE_INSTALLED_PYTHON, background SIGINT tests, cli_gate);
  - a load flake (passes on rerun).
  None is attributable to the layout.
- Format 1: storage suites (116 tests) and replay, batch, API and CLI suites (93 tests) OK. One test_pure_reads git-status timeout under load passes in the foreground.
- Negative controls on mutated copies:
  - dropping replaced entries fails the version-chain test, and the oracle reports mismatches on the action suites;
  - disabling map lookups fails the lookup and version-chain tests.
- Documentation audit, architecture links and check_architecture OK; git diff --check clean.

Limitations, tracked as later tasks:
- check and status still decode the whole case (31.08);
- verify, diagnose, rebuild, export/import, backups and the snapshot API do not yet read schema 2 (31.07);
- format 2 is not admitted until migration (31.02);
- node bundling and file counts are measured in 31.06.
<!-- /task-completion: 31.01 cycle=4d4190d03d3642ccacc9f533f46061e7 ac87dd669939a40ae9733b5e4fc48bab1e3518d67ed995fd8441455c24211e3c -->

<a id="todo-31-08"></a>
## 31.08 — Read check's current case state without decoding history

### Completion recorded 2026-10-27T17:55:01+00:00

Canonical task: [31.08](TASKS.md#todo-31-08). Recorded at HEAD `4056031e24d0200520b2e6c2fe4d893adc8faf8e`.

<!-- task-completion: 31.08 cycle=da57a3e2e59e451c9dad3069b296201c 264ec5e2c4ff4a9afd201aefb582c98b2a45dbb0d06b712e306b44a482fca412 -->
Read check's current case state without decoding history.

Implementation:
- domain/current.py `current_rows` names, from the whole case at each write, the rows current state reads:
  - each gate's selected result, and the evidence rows of it and of the results it consumes;
  - the decisions of each gate's current epoch and their revocations;
  - the newest fresh predicate per gate;
  - the latest candidate and rules;
  - under a weight limit, the executions its report samples and each checked gate's newest timed run, with their tickets, candidates and reports.
- storage/case_entries.py: the schema-2 record's `current` keeps each located row's [position, batch, index]. It comes from the write itself, the previous record, the row map, or one log walk for an older unkeyed row. `current_value` decodes only those rows.
- StoredCases.view and CaseBook.view return a partial case through the ordinary constructors, and `check` assesses it.
- CaseBook.current_id resolves a context to its case without decoding it.
- A schema-2 record cache revalidated by file identity (_RECORDS), so one read serves the header lookup, the full decode and the writer's extension. Without it, `done` read the record 4 times instead of the scoping test's limit of 3.
- Docs: "Reading current state (31.08)" in doc/case-storage-design.md, with measurements.
- Scope: `status` moved to new task 31.09, because its per-gate weight output lists every excluded run and needs an output contract decision.

Checks run:
- check reads, measured on the storage fixture (macOS, 2026-10-27): 4 history files and about 14.3 KB (history plus record) at 10, 100 and 500 results. Decoding the whole case reads 13 / 105 / 511 files and 36.6 KB / 226 KB / 1.07 MB. The 14.3 KB is about 5 KB above the design's 9.6 KB model, which left out the shared candidate and the record's locations and collection counts. Measured before the record cache, which only removes repeated reads within a process.
- tests/test_case_entries.py: 12 tests OK. They include:
  - constant check opens at 5 versus 30 results, against over 30 history files for the whole case;
  - check output equal to the whole case's across waiver, reset and new results;
  - a partial case holding only current rows.
- Oracle at storage format 2 (tests/case_entries_oracle.py, 187 modules, child processes patched) compares the partial case with the whole on every write: assessment under 2 clocks × 2 evidence states, clearing captures, the weight limit report with latest executions, and the latest candidate and rules. Rerun after the record cache: 6,495 writes, 0 problems. Failures per shard are identical to the 31.01 baseline: verify, backup and export in 31.07 scope, isolated-child digests, and environment baselines.
- Format 1: test_cli_recording, test_cli_inspection, test_cli_envelopes, test_qualification_cases, test_api_v1, test_batch_requests, test_case_entries, test_storage_performance and test_case_scoping, 69 tests. The only failure is the known background SIGINT envelope test.
- Negative control: dropping located decisions makes the oracle report "assessment differs" on 3 writes of the CLI recording and inspection suites.
- Documentation audit, architecture links/imports and check_architecture OK; git diff --check clean.

Limitations:
- Writes still decode the whole case and recompute located rows; the design's derived attempts:/predicate: keys are only needed once writes stop doing that.
- status still decodes the whole case (31.09).
- Format 2 is not admitted until 31.02.
<!-- /task-completion: 31.08 cycle=da57a3e2e59e451c9dad3069b296201c 264ec5e2c4ff4a9afd201aefb582c98b2a45dbb0d06b712e306b44a482fca412 -->

<a id="todo-31-09"></a>
## 31.09 — Read status without decoding history and bound its weight detail

### Completion recorded 2026-10-27T18:56:05+00:00

Canonical task: [31.09](TASKS.md#todo-31-09). Recorded at HEAD `e1fff76331bd69b89b875e49edb6e8daf4c53669`.

<!-- task-completion: 31.09 cycle=36721bae06ac4265be2c61de0523e411 82a23beae8c85d26fe5125ce569ae80122e71f4731c282bb8c7c5e4d47b7c84d -->
Read status without decoding history and bound its weight detail.

Implementation:
- domain/current.py `summary(case)` holds what status derives from the whole history: each gate's revision, the expectation fields (candidate_epoch, policy_epoch, population_revision) and each gate's weight via `weight_view`.
- Adoptions of selected results are located rows.
- The writer keeps the summary in the schema-2 record under `derived`. StoredCases.derived and CaseBook.derived return it.
- `status` reads book.view plus the kept summary. _assessment and _clearance take the case. Schema-1 roots derive the same summary from the decoded case.
- Output contract change, for both formats: each gate's `weight` counts excluded runs (`excluded_count`, `excluded_reasons`) instead of listing them, because that list grows with every run of the gate.
- New `status --excluded-runs` lists every excluded run, reading the whole case, as `--weight-environment` does.
- Shell completion lists the new option. doc/gate-weights.md, doc/cli.md and doc/case-storage-design.md ("Reading status (31.09)", with measurements) state the change. No scripting example used status's weight.excluded, and the Python API's GateWeight values are unchanged.

Checks run:
- status reads on the storage fixture (macOS, 2026-10-27): 4 history files and about 15.9 KB at 10 / 100 / 500 results (8.9 KB of history plus a 7.0 KB record). Decoding the whole case reads 13 / 105 / 511 history files.
- tests/test_case_entries.py StatusState, 2 tests OK. They use literal finished execution records, since process capture is unsupported on this host. status opens the same files with 2 and 8 runs, its output equals the whole-case output, and excluded runs are counted; `--excluded-runs` lists all of them with exact counts, equal to the whole case's.
- Oracle at storage format 2 (tests/case_entries_oracle.py, 187 modules), comparing on every write the kept summary and selected adoptions with the whole case, besides the 31.08 comparisons: 7,157 writes, 0 problems. Test failures beyond the 31.01 baseline:
  - verify, backup and import of schema 2 (31.07): test_portable_records (2), test_handoff backup, test_acceptance_gate and test_end_to_end_workflows (2);
  - test_cli_input completion-import, a harness artifact: the oracle's usercustomize imports ledgislate.storage into children. It passes at format 1.
- Format 1: 17 suites, 190 tests (weights, adoption, CLI, API, batch expectations, docs audit). The only failure is the known background SIGINT envelope test; 36 skipped need execution capture.
- Negative control: dropping adoptions from the located rows makes the oracle report "selected adoptions differ" on 13 of 73 writes of test_successor_adoption.
- Documentation audit, check_architecture and git diff --check OK.

Limitations:
- Weight scenarios with real timed executions are skipped on this host (execution capture unsupported). No Linux row was run, because the local Lima VMs belong to other projects. The kept weights are computed by the same gate_weight function from the whole case at write time.
- Format 2 is not admitted until 31.02.
<!-- /task-completion: 31.09 cycle=36721bae06ac4265be2c61de0523e411 82a23beae8c85d26fe5125ce569ae80122e71f4731c282bb8c7c5e4d47b7c84d -->

<a id="todo-31-07"></a>
## 31.07 — Verify, rebuild, export and back up entry-based cases

### Completion recorded 2026-10-28T01:12:04+00:00

Canonical task: [31.07](TASKS.md#todo-31-07). Recorded at HEAD `4925555eed8ac3004e97b03e6b6ddb8da0117958`.

<!-- task-completion: 31.07 cycle=e1223d96958c43a0a3f589bff31c290c f49b147612dcd0e9c6dafd0a0a64a83c9956ed45eb29ddda9442b661281c39b1 -->
Verify, rebuild, export and back up entry-based cases.

Implementation:
- storage/case_entries.py:
  - `check` verifies everything a schema-2 record reaches: digests and schemas of every history file; log heights and length; batch ownership and entries; that a replacing entry names its prior version; complete current-epoch rows; that the row map names each identity's newest entry; and the located rows;
  - `Files.probe` classifies missing, corrupt, unreadable and unknown_schema;
  - `reachable` lists every history file a record reaches.
- verify (integrity.py): at storage format >= 2, schema-2 projections are checked with `check`, and their located rows and kept derivations are compared with the decoded case. Problems are reported against the case's projection, so `diagnose` reports them and `rebuild` treats them as that projection's loss. Below format 2 a schema-2 projection is an unknown schema.
- rebuild (repair.py): a schema-2 record is intact only when everything it reaches verifies, so `--restore-earlier` steps back to the newest such record.
- snapshot: `Projection.value()` is the rebuilt schema-1 value (`Projection.full`), so views and the snapshot API are unchanged.
- export writes that schema-1 value, so no new archive format was needed: an archive of a schema-2 root equals the equivalent schema-1 root's. import publishes through the ordinary writer, in the destination's format. The task definition records this decision.
- Both backups (backups.create_backup and versions.backup) copy every reachable history file.
- The upgrade's authoritative digest covers history/, and the upgrade's whole-root sweep skips it.
- Capture index (storage/capture_index.py):
  - domain.holds is split into the pure `case_facts` and `references_from`, which decides clock- and case-dependent holds when read;
  - the writer keeps capture-index/<case>.json tagged with the projection digest;
  - reclamation, diagnose's orphan staging, metadata purge and retention proposals read it, deriving any stale or missing entry from the decoded case in memory; reads never write.
- Oracle harness (tests/case_entries_oracle.py): child processes are now patched through a chained sitecustomize, since a virtual environment never loads usercustomize. Earlier runs had checked in-process writes only; correction notes are on 31.01, 31.08 and 31.09.
- Tests adapted:
  - tests/test_failure_order.py uses the facts form of `_closed_after`;
  - an integrity-test forgery uses schema 99, since schema 2 is real.
- Docs: storage-and-recovery.md and case-storage-design.md, with measurements; performance.md row.

Checks run:
- tests/test_case_entries.py SchemaTwoOperations: 7 tests OK. They cover:
  - a clean root verifies and diagnoses clean;
  - damage to each of current record, batch, log node, map node and shared value is found by verify and diagnose and refused by rebuild without a decision;
  - `--restore-earlier` restores the newest intact record, with the acknowledged loss listed;
  - export equals the schema-1 value and imports into format 1 and format 2 roots that verify clean;
  - both backups and restore verify and equal the source;
  - whole-root readers open the capture index and no history file at 5 and 20 results, with references equal to the full walk;
  - schema 2 is unknown below format 2, and the upgrade authority covers history files.
- Capture index on the storage fixture (macOS, 2026-10-27): one index file of 1.1 / 5.7 / 26.1 KB at 10 / 100 / 500 results, against 13 / 105 / 511 history files for the full walk; references are equal at every size.
- Oracle at format 2 with patched children over 187 modules: 7,178 writes, 0 problems. Every verify, diagnose, rebuild, backup, restore, export and import failure of the 31.01 baseline is gone. The remaining 10 failures:
  - harness artifacts: completion-import, and the closed-stdout test's isolated (-I) child;
  - environment: three installed rows without LEDGISLATE_INSTALLED_PYTHON;
  - background baselines: the git wrapper interrupt, cli_envelopes SIGINT, and cli_gate, which passes in the foreground under the oracle.
- Fault matrix at format 2 with patched children: 17 tests OK in 15,709 s, 8,113 child writes checked, 0 problems. Every kill boundary passes verify --payloads.
- Format 1: integrity, repair, portable, backups, snapshots, versions, retention, lifetimes, maintenance, recovery, publication, handoff, end-to-end and lock-ordering suites, 201 tests OK. test_failure_order OK.
- Negative controls: ignoring the capture index fails the whole-root-reader test; skipping history in backups fails the backup test.
- Documentation audit, architecture links/imports and check_architecture OK; git diff --check clean.

Limitations:
- The capture-index entry is rewritten with each write of its case and grows by about 50 B per capture. It is a replaced cache, not retained history.
- verify, and so diagnose, reads every history file by definition.
- Format 2 is admitted only once 31.02 ships.
<!-- /task-completion: 31.07 cycle=e1223d96958c43a0a3f589bff31c290c f49b147612dcd0e9c6dafd0a0a64a83c9956ed45eb29ddda9442b661281c39b1 -->

<a id="todo-31-02"></a>
## 31.02 — Migrate existing roots to entry-based case storage

### Completion recorded 2026-10-28T04:06:34+00:00

Canonical task: [31.02](TASKS.md#todo-31-02). Recorded at HEAD `95d10585f7cd6151c3df92871fd579f0bdb63acb`.

<!-- task-completion: 31.02 cycle=2aaaf8fae8ab4cba8ea9e12ad977acdb 0af11ce0ac778bd5c4c912601789a0b30c52c866621ea5fd874e475d3f7fab88 -->
Migrate existing roots to entry-based case storage.

Implementation:
- Format and upgrade:
  - storage format 2 (format.ENTRIES) is current;
  - the shipped 1 -> 2 upgrade step changes no file and only declares the format;
  - a root without format.json stays format 1 and keeps writing schema-1 projections.
- storage/migration.py `migrate_cases` is one ordinary publication through submit that re-encodes every current schema-1 case as a schema-2 record, with located rows and kept derivations:
  - each record is rebuilt first and must equal the case's schema-1 value byte for byte and decode to the same Case; any difference refuses the whole migration and publishes nothing;
  - the receipt (batch_receipt, workflow migrate-cases) names each migrated case's schema-1 projection digest and the comparison;
  - the same request ID replays, a crash resumes through the pending-intent protocol, and a later request finds nothing to migrate;
  - earlier generations keep their schema-1 projections.
- CLI `ledgislate migrate-cases [--request-id ID]`: upgrade, then migrate. Its envelope reports the publication (the CLI observer wraps migrate_cases). It has shell completion and is excluded from automatic maintenance.
- Defect found by migrating the real store, and fixed: projections written before six collections existed omit those keys, so a rebuild added empty lists and the oracle refused. Records now note `omitted` collections, rebuild omits them again, case_entries.check requires them empty, and a later full write drops the note.
- tests/migration_oracle.py migrates a copy of every clean state root the named suites leave behind and compares decoded cases and verify.
- Docs:
  - storage-versions.md ("Migrating cases (31.02)");
  - cli.md;
  - case-storage-design.md.

Checks run:
- Copy-on-write clone of the self-hosted evidence store (~/.local/state/ledgislate/self, 3.1 GB, 116 cases; the original untouched):
  - verify was clean before migration;
  - after upgrade and migrate-cases, all 116 cases migrated with every comparison equal, and they decode equal to the pre-migration decode;
  - every current record is schema 2, and verify is clean (470 history files);
  - the same request replayed; 108 s.
  - The first attempt, before the omitted fix, refused one old case and published nothing.
- tests/migration_oracle.py over all 187 suite modules in four shards: 780 fixture roots migrated, 0 differences; 275 not clean before migration (tests damage roots on purpose), 12 empty.
- tests/test_case_entries.py: 27 tests OK. They include:
  - Migration: one publication; replay with no files written; nothing left to migrate; ordinary writes continuing at schema 2; earlier generations still schema 1;
  - a backup taken before migration restoring as format 1 with schema-1 projections;
  - a crash at every publication point, then recover and retry, equal to the uninterrupted migration;
  - a difference refusing with nothing published;
  - refusal by a format-1-only reader;
  - the old-projection byte-exact rebuild, and a newer format refused.
- tests/test_storage_versions.py: 16 tests OK, including the shipped 1 -> 2 step changing no recorded file.
- test_cli_envelopes every-public-command test OK, with migrate-cases covered.
- Format 1, the same shard runs unpatched with CURRENT = 2. Beyond the known baselines (installed rows without LEDGISLATE_INSTALLED_PYTHON, background SIGINT and git-wrapper interrupt, cli_gate), every failure passes when rerun without the harness and parallel load:
  - hooks pre-commit, git-wrapper reentry and rewrite checkout: 9 tests OK;
  - hooks gate, lineage gate and pure-reads sentinels: 6 tests OK;
  - git mode matrix and acceptance gate: 26 tests OK;
  - reference-transaction lock ordering: passed.
- Documentation audit, check_architecture and git diff --check OK.

Limitations:
- New roots start at format 1; moving to format 2 is explicit (`migrate-cases`).
- The self-hosted store itself was not migrated, only a copy.
<!-- /task-completion: 31.02 cycle=2aaaf8fae8ab4cba8ea9e12ad977acdb 0af11ce0ac778bd5c4c912601789a0b30c52c866621ea5fd874e475d3f7fab88 -->

<a id="todo-31-03"></a>
## 31.03 — Page case history and evidence from entries

### Completion recorded 2026-10-28T06:44:00+00:00

Canonical task: [31.03](TASKS.md#todo-31-03). Recorded at HEAD `eb73df35a57b6fb6e78333658450267cbbcaa93d`.

<!-- task-completion: 31.03 cycle=d5c45c574e7746e0ab96eebb0f2b6a51 2149225c6b6407da943a61d9bc89dc255e47468756225994caac0c2cdf0190f8 -->
Page case history and evidence from entries.

Implementation:
- storage/case_entries.py: one append-only 16-ary position tree per collection (record `positions`), whose leaves name each row's newest version by position in the current epoch:
  - evidence items also carry the evidence items before them and their result's gate;
  - result items carry their evidence row's position, updated when evidence is appended later;
  - interior items carry the evidence count before their first row, so an item offset is found by descending the tree;
  - an evidence row replaced in place rewrites its collection, so counts stay exact;
  - the row map lists the evidence rows citing each capture (`capture:<id>`);
  - a record from before 31.03 is indexed on its next write;
  - `check` validates every tree against the history, and `reachable` includes tree nodes, so backups copy them.
- domain/history.py: history() is built from per-collection event functions (SEGMENTS, result_event, case_event, closing_events), shared by full and paged listings.
- storage/case_pages.py: history_page and evidence_page read only the rows shown, through the trees; totals come from the record's counts. The CLI and API reach them through FileLedger.history_page and evidence_page, since they may not import storage.
- CLI `history` and `evidence` page this way and report `read`: "page", or "whole case" for --gate, --capture, --availability and schema-1 cases, which must see every row.
- Python API Qualification.history_page(offset=, limit=, kinds=) returns (events, total).
- Docs: cli.md, api.md, case-storage-design.md ("Paged history and evidence (31.03)", with measurements).

Checks run:
- History files read by a 50-row page at 10 / 100 / 500 results (storage fixture, macOS, 2026-10-27):
  - first events: 20 / 58 / 59;
  - results from mid-history: 11 / 64 / 68;
  - evidence from mid-history: 10 / 59 / 61;
  - the whole case: 17 / 109 / 515.
  A page costs about one batch per row shown, plus a tree node at the 16 and 256 row levels.
- tests/test_case_entries.py Pages, 4 tests OK:
  - every page offset (0, 3, near and past the end) and kind filter equals the whole listing on a case with resets, a waiver and a withdrawal;
  - evidence pages are equal too, and a gate filter reports "whole case";
  - Python API pages equal history() slices with totals;
  - 5-row page reads are exactly equal at 20 and 60 results (at most 15 files), while the whole case reads more than 60;
  - a pre-31.03 record lists whole, then becomes paged and passes `check`.
- All 31 test_case_entries tests pass. Layout's write bound was relaxed from 1/4 to 1/3 of the schema-1 projection.
- Writes with the trees: record 8,016 / 8,029 / 8,031 B; per done 16,803 / 24,144 / 32,671 B; retained 0.16 / 2.2 / 13.5 MB; oracle ok. Schema 1 costs 928 KB and 235 MB at 500.
- Format-2 oracle with patched children, 187 modules: 7,178 writes, 0 problems. Failures equal the 31.07 baseline, except the migrate-cases envelope row: under the harness every root is already schema 2, so nothing is published. It is a harness artifact; the test passes at format 1.
- Format 1: test_qualification_history, test_cli_inspection, test_evidence_withdrawal and test_case_entries pass.
- Negative control: an off-by-one in the page window fails 13 equality subtests (CLI and API).
- Documentation audit, architecture links/imports and check_architecture OK; git diff --check clean.

Limitations:
- Filters that must see every row decode the whole case.
- A page reads one more tree node each time a collection passes 16 or 256 rows.
- Position trees make each write larger (32.7 KB at 500 results, against 19 KB without them).
<!-- /task-completion: 31.03 cycle=d5c45c574e7746e0ab96eebb0f2b6a51 2149225c6b6407da943a61d9bc89dc255e47468756225994caac0c2cdf0190f8 -->

<a id="todo-31-04"></a>
## 31.04 — Bound the decoded-projection cache by bytes

### Completion recorded 2026-10-28T07:54:16+00:00

Canonical task: [31.04](TASKS.md#todo-31-04). Recorded at HEAD `627926189118b1c54bfb1e7158e19985d5ae33a8`.

<!-- task-completion: 31.04 cycle=22f4f924dea74199acb0c0c0dfac9818 4c840c5714777acf60d93ca5caebba018255d60847795298a3e2cd172ed62331 -->
Bounded the decoded-projection cache by bytes.

Implementation:
- storage.cases.DecodeCache replaces the 4,096-entry dicts that were cleared wholesale when full and kept every superseded version.
  - It is keyed by projection digest, and each entry has a size in bytes.
  - `put` drops the case's earlier version, then evicts least recently used entries one at a time until the total fits the budget. An entry larger than the budget is not kept.
  - `get` makes a hit the most recently used entry.
- _DECODED has a 32 MiB budget, counted in canonical JSON bytes; a schema-2 case counts its whole rebuilt value. _RECORDS has an 8 MiB budget of schema-2 record bytes.
- Hits are still used only while the file's identity matches (18.02).
- Docs: doc/performance.md and the related-changes entry in doc/case-storage-design.md.

Checks run (at head 6279261 plus this change):
- tests/test_decode_cache.py: all 5 tests pass. They cover:
  - per-entry LRU eviction;
  - a new version dropping the old one, and oversized entries not being kept;
  - the cache staying under a 64 KiB budget over 30 versions of four cases, with at most one version per case;
  - traced memory against the pre-31.04 behaviour;
  - an in-place rewrite of a projection being read again, with results equal to an uncached decode.
- Traced memory, four cases in one process, at 25, 50 and 100 versions:
  - bounded: 842, 940 and 1,122 KiB (4 entries);
  - unbounded: 10,601, 22,882 and 53,841 KiB (104 entries at 100 versions).
- Existing cache-invalidation and cache-user tests pass: test_storage_performance, test_case_scoping, test_case_entries, test_operation_traces (5 tests) and test_hardening_gate (5 tests).
- test_pure_reads: 9 of 10 pass. The sentinel test timed out on `git status` (60 s limit) under machine load, and passes when run alone (34 s). This is a known load timeout, not a cache defect.
- Negative control: a cache that keeps superseded versions fails 3 of the 5 tests.
- The documentation audit, architecture links and `git diff --check` are clean.

Limitations: the budgets are fixed constants, not configurable. Sizes are approximated by canonical JSON bytes rather than the in-memory size of the objects.
<!-- /task-completion: 31.04 cycle=22f4f924dea74199acb0c0c0dfac9818 4c840c5714777acf60d93ca5caebba018255d60847795298a3e2cd172ed62331 -->

<a id="todo-31-05"></a>
## 31.05 — Stream metadata into backups and restores

### Completion recorded 2026-10-28T09:13:13+00:00

Canonical task: [31.05](TASKS.md#todo-31-05). Recorded at HEAD `7db6f7d91f65b38deaaf1ecd157be142208e229a`.

<!-- task-completion: 31.05 cycle=186a3752dc0d49f6837d7e9b2028617b 6678d6e6ddbd0f14fcdfa5a324eb9c64a2c4e79597b2140d4604f6e1200d5e5a -->
Backups and restores now stream metadata and keep only its inventory.

Implementation:
- create_backup walks the generations one at a time and streams each file into the copy while hashing it.
  - Transactions, manifests, projections, policy revisions and history files must match their digests, or the backup is refused.
  - The inventory keeps only each file's name, SHA-256 and size.
  - A history file is read once, however many versions reach it (case_entries.reachable with `known`; Files with no retention).
- The verify that backup and restore both run no longer holds every version and manifest:
  - it keeps one projection at a time, with per-version marks and each case's latest version;
  - it keeps each generation's root pointer and rereads transactions and manifests, verified, for each pass;
  - its decoded history cache is bounded by HISTORY_BUDGET (16 MiB of canonical JSON);
  - its reports are unchanged, problem order included, and history_files counts distinct files.
- Restore already hashed and streamed files in chunks.

Checks run (at HEAD 7db6f7d plus this change; HEAD was the "before" side):
- Traced peak memory, backup / restore, at 10 / 100 / 500 results:
  - format 1 (228 KB / 10 MB / 236 MB of metadata): 2,489 / 51,914 / 1,165,953 KiB and 1,876 / 42,138 / 937,640 KiB before; 1,682 / 2,513 / 11,580 KiB and 1,282 / 2,685 / 12,588 KiB after;
  - format 2 (0.2 / 2.7 / 16.4 MB): 2,270 / 13,361 / 206,687 KiB and 1,807 / 12,707 / 202,733 KiB before; 2,041 / 7,541 / 39,781 KiB and 1,668 / 8,613 / 46,188 KiB after.
- New tests/test_backup_streaming.py: all 8 tests pass. They cover:
  - memory growth;
  - the inventory equal to a direct hash of every copied file;
  - an altered file refusing the backup;
  - each history file read once;
  - an identical verify report with no history cache.
- Negative control: on HEAD both memory tests fail.
- Existing suites pass:
  - backup, integrity, repair and integrity gate (33 tests);
  - case entries, storage performance, decode cache and case scoping (49);
  - portable records, snapshots, versions, archive verify and recovery (71);
  - the documentation audit (17).
- The architecture check and `git diff --check` are clean.

Limitations:
- Peak memory still grows with the largest case, which any whole-case decode holds.
- verify keeps small per-generation pointers and per-version marks.
- versions.backup (02.06) is unchanged.
- The rest of 32.04 (verify and diagnose at scale, progress output) stays open; a note on it records the overlap.
<!-- /task-completion: 31.05 cycle=186a3752dc0d49f6837d7e9b2028617b 6678d6e6ddbd0f14fcdfa5a324eb9c64a2c4e79597b2140d4604f6e1200d5e5a -->

<a id="todo-31-06"></a>
## 31.06 — Account for case metadata beside the evidence budget

### Completion recorded 2026-10-28T09:29:06+00:00

Canonical task: [31.06](TASKS.md#todo-31-06). Recorded at HEAD `70546bf99611c4d4102b4571a6aedf283abe8b27`.

<!-- task-completion: 31.06 cycle=4dccc09a3c584737bbd09938c564c5e3 6aebde9f6ccd4829868277daba7f5fbffb9e4098b64f12a3fdd01864ff60b7d8 -->
Case metadata is now reported beside the evidence budget, and the node-file and compaction decisions are recorded with measurements.

Implementation:
- storage.metadata.usage counts metadata files and bytes, in total and by kind:
  - transactions;
  - manifests;
  - current_projections (what the head manifest names);
  - superseded_projections;
  - history;
  - policies.
  It works from directory listings and sizes, opening only root.json and the head manifest.
- It is exposed through the ledger port as metadata_usage. `status` always reports `metadata`. `maintenance plan` reports it outside the plan_id, and apply ignores it, so older saved plans still apply.
- tools/measure_metadata.py measures growth against an independent os.walk count, and models storing a write's log and row-map nodes in one file.
- Docs: retention.md (Case metadata beside the budget, 31.06), case-storage-design.md (measurements and decisions), run-evidence.md (budget scope), performance.md.

Measurements (tools/measure_metadata.py, formats 1 and 2, at 10/100/500 results; the reported figures equal the direct count at every checkpoint):
- Format 1: 33/303/1,503 files, 208 KB/10.3 MB/235 MB.
- Format 2: 138/2,030/12,067 files, 168 KB/2.3 MB/14.0 MB, about 28 KB per write at 500 results.
- One file per write for log and row-map nodes: those files per write fall from 10.3 to 1 at 500 results, but a row-map lookup reads 38,772 bytes instead of 3,597, and listing the log 108,063 instead of 38,006. Rejected.
- Compaction: at 500 results the head reaches 925 history files (1.5 MB) and one 7.8 KB record. 9,639 history files (8.0 MB) and 3.9 MB of superseded current records are needed only by earlier generations. Every generation is retained and these files cannot be rebuilt from transactions, so nothing is compacted or removed. Only a future explicit operation that stops retaining generations could reclaim them.

Checks run:
- tests/test_metadata_accounting.py: all 5 tests pass. They check the figures against a direct count at format 1, at format 2, after migrate-cases and after a restore, per-write growth, and that counting opens only the head and writes nothing. They also check that the plan reports metadata and applies with or without it.
- Budget, maintenance, CLI, performance and documentation suites: 72 tests pass. The documentation audit passed again after the docs named the new module.
- Case scoping, retention reads, scripting equivalence and case entries: 42 tests pass.
- The architecture check and `git diff --check` are clean.

Limitation: test_pure_reads' sentinel positive control times out on `git status` after 60 s in this environment, run alone too. It fails identically on the pre-31.05 source, so it is not caused by this change; the suite's other 9 tests pass.
<!-- /task-completion: 31.06 cycle=4dccc09a3c584737bbd09938c564c5e3 6aebde9f6ccd4829868277daba7f5fbffb9e4098b64f12a3fdd01864ff60b7d8 -->

<a id="todo-32-01"></a>
## 32.01 — Report a missing lock on an initialized root as a recoverable storage state

### Completion recorded 2026-10-28T14:13:10+00:00

Canonical task: [32.01](TASKS.md#todo-32-01). Recorded at HEAD `5a0bae92f72732ac64d56bc212062ab5d89c5cb4`.

<!-- task-completion: 32.01 cycle=eaee4162e42d405baec4a0474999c0f2 af0b2677002cde7e157f0c4c68bf81522c5cffe7ef410325cf8b120e503ec909 -->
A missing writer lock on an initialized state root is now reported as a recoverable storage state, never as an uninitialized root.

Implementation:
- domain.errors.NeedsRecovery is a StorageFailure with code `needs_recovery`, exit 3. It carries `state` and `repair`, which the CLI envelope's error object includes.
- storage.files decides initialization by root.json, ledgislate.toml or format.json (INITIALIZED), never by the lock.
- lock_missing(root) returns NeedsRecovery (state `missing_lock`, repair `ledgislate recover --state-root PATH`) on an initialized root without `lock`, and InvalidRequest on a path never initialized.
  - acquire_writer_lock raises it.
  - writer_active raises it instead of answering False.
  - collection_guard raises it before creating collect.lock.
- verify reports a `missing` problem with subject `lock` and does not probe; a pending intent stays pending.
- diagnose reports a recognized `missing_lock` finding with `repair: ledgislate recover` and publication_in_flight false. Neither takes a lock.
- Decision: collection_guard still creates collect.lock on first use (create_root never made it), but only while the writer lock exists. Documented in storage-and-recovery.md.
- The API export inventory is unchanged: NeedsRecovery is caught as StorageFailure.
- Docs: cli.md (exit codes and error fields), api.md, cli-gate.md, state-files.md, storage-and-recovery.md, recovery.md.
- Recreating the lock is left to 32.02. Until then `recover` refuses with the same error, as the acceptance requires.

Checks run (inputs: HEAD 7db6f7d plus this change):
- tests/test_missing_lock.py: all 6 tests pass. The setup removes `lock` and `collect.lock` after a publication.
  - CLI: begin (which also registers a repository), done, done --file, retention pin, hooks install, recover, rebuild and maintenance apply each give needs_recovery, exit 3, state and repair, and an unchanged tree.
  - API: capture_message, capture_file, stage, batch record and reset, withdraw, close, start_attempt and select_result each raise NeedsRecovery and leave the tree unchanged.
  - verify and diagnose, with and without a pending intent, call no flock.
  - A never-initialized path gives invalid_request with exit 2.
  - A present lock works as before.
- Negative control on HEAD:
  - every CLI writer gave invalid_request with exit 2;
  - verify reported no problem;
  - API writers raised InvalidRequest, and capture_message raised nothing.
- test_cli_gate: passes, producing the new needs_recovery family through real processes (source entry point; no installed environment was configured).
- 18.03 and 19.04 lock tests, unchanged:
  - test_storage_files and test_lock_ordering pass (46 tests with the new module);
  - test_fault_matrix: all 17 pass, 11 in one run and 6 in a separate detached run after the 2 h limit under a load average of about 19.
- test_storage_integrity, test_storage_repair, test_storage_recovery, test_cli_envelopes, test_storage_representations, test_storage_backups, test_retention_maintenance, test_integrity_gate, test_hardening_gate and test_documentation_audit all pass.
- check_architecture is ok and `git diff --check` is clean.
<!-- /task-completion: 32.01 cycle=eaee4162e42d405baec4a0474999c0f2 af0b2677002cde7e157f0c4c68bf81522c5cffe7ef410325cf8b120e503ec909 -->

<a id="todo-32-02"></a>
## 32.02 — Recreate a lost lock in recovery and refuse to publish through a replaced one

### Completion recorded 2026-10-28T16:42:53+00:00

Canonical task: [32.02](TASKS.md#todo-32-02). Recorded at HEAD `089dc65ab709ac15799d77fb39c159ee6e3ded3c`.

<!-- task-completion: 32.02 cycle=edd6a86888d343f180c76b4ad706ee9f 4133e78a759b651073763b9f0109ce6408af6662e752887f3a137c79fb694711 -->
`recover` now recreates a lost writer lock, and a writer holding the removed inode can no longer publish.

Implementation:
- files.recreate_locks recreates `lock` and `collect.lock` as create_root does (O_CREAT|O_EXCL|O_NOFOLLOW, 0600, file and directory fsync), only on an initialized root.
- recovery.recreate_lost_locks runs from the ledger and CLI `recover`, then ordinary recovery continues under the new lock.
  - It records the recreation under the new lock in `recoveries/` and publishes nothing, so the generation chain is unchanged.
  - verify lists the records as `lock_recreations`, and backups copy them.
- acquire_writer_lock and every other path still never recreate (32.01).
- WriterLock.check() compares the lock name's (st_dev, st_ino) with the held inode in one lstat.
  - write_durable calls it, at the new checkpoint `before:lock-check`, immediately before linking or renaming any file written under a lock this thread holds. That covers every publication file, the root.json replace, and the saves of registrations, pins and the hook manifest.
  - A mismatch raises `conflict`, writes nothing further and leaves any pending intent for recover.
- Docs: recovery.md, state-files.md, storage-and-recovery.md.
- New follow-up task 32.06: the collection guard is not re-checked against its name.

Checks run (the 32.01 commit plus this change):
- tests/test_lock_recreation.py: all 6 tests pass. They cover:
  - each save, and a publication, under a lock replaced after acquisition: conflict, target unchanged;
  - lock lstat count equal to durable publishes in publish_locked;
  - the recreation record and mode, with nothing published;
  - no recreation outside recover;
  - a two-process race at intent:before:file-sync and at manifest:after:directory-sync: the stale writer gets conflict and the recovered writer's publish stands;
  - CLI recover, then verify ok listing the record, then begin and the Git commit wrapper finalized, with an unchanged chain.
- Negative control on the 32.01 commit: with the stale writer paused at manifest:after:directory-sync, the recovered writer published sequence 3 and the stale writer then replaced root.json with its own sequence 2. Both published; the recovered publication was lost.
- Crash points: test_storage_recovery's SIGKILL-at-every-checkpoint test now covers 44 points, including the 6 new lock checks. Each leaves a state recover recognizes and an exact retry publishes once.
- Storage and crash-point suites pass, all 20 modules:
  - test_lock_recreation, test_missing_lock, test_storage_files, test_storage_publication, test_storage_recovery;
  - test_lock_ordering (the 18.03 tracer: no process and no guard under the writer lock);
  - test_storage_integrity, test_storage_repair, test_storage_backups, test_storage_versions, test_storage_snapshots, test_storage_gate, test_storage_representations;
  - test_cli_envelopes, test_retention_maintenance, test_request_index;
  - test_integrity_gate, test_hardening_gate, test_git_commit_wrapper, test_documentation_audit.
- test_fault_matrix (19.04): all 17 tests pass in 8,264 s, run detached at a load average of about 13-16.

Limitation: a window remains between the re-check's lstat and the rename that follows it.
<!-- /task-completion: 32.02 cycle=edd6a86888d343f180c76b4ad706ee9f 4133e78a759b651073763b9f0109ce6408af6662e752887f3a137c79fb694711 -->

<a id="todo-32-03"></a>
## 32.03 — Lock the state root through something that cannot be deleted on its own

### Completion recorded 2026-10-29T10:02:26+00:00

Canonical task: [32.03](TASKS.md#todo-32-03). Recorded at HEAD `d42127bcb46b667ed40b1083f9299d734649981a`.

<!-- task-completion: 32.03 cycle=a3e70b1427fe45edbb3f036e2a68b816 1aa1d0e346d04e8f4e995e0fe38f3375255efc04720deb23076e3ff23c2904fc -->
The writer lock and the collection guard are now `flock`s on directories that cannot be deleted on their own.

Evaluation: directory locking was accepted. It was probed directly on macOS 26.6 (Darwin 25.6.0) and Ubuntu 24.04 (Linux 6.8.0-134), with identical results on both:
- an exclusive lock on a directory blocks another process's exclusive lock and its shared probe;
- subdirectories lock independently;
- a second descriptor in the same process conflicts;
- a non-empty directory cannot be removed.

Implementation (storage.files):
- The writer lock is an flock on the state root directory, checked against the admitted inode, then on the legacy `lock` file when present, so earlier versions stay excluded both ways.
- The collection guard is an flock on `objects/` (created on first use), then on `collect.lock` as before.
- writer_active probes the root directory, and `lock` when present.
- A root whose lock files were deleted stays lockable, and writers never recreate `lock`. 32.01's needs_recovery and missing-lock reports are removed.
- 32.02's re-check covers only the legacy file: at most one lstat; a different inode is a conflict, a removed file is not.
- recover recreates the legacy files for earlier versions when `lock` is missing, under the writer lock with the writer wait, and records it.
- guarantees() gains `locking` and lists directory flock outside macOS 26.6 and Ubuntu 24.04 as unverified.
- Existing roots need no upgrade, and the format version is unchanged.
- The 18.03 tracer identifies locks by role (root directory, objects/, legacy files) and asserts both directory locks were seen.
- Docs: state-files.md, storage-and-recovery.md (locks section), recovery.md, platform-matrix.md, cli.md, api.md, cli-gate.md.

Checks run:
- tests/test_directory_locks.py, 6 tests, all pass on macOS and Linux:
  - every top-level regular file except root.json is deleted during a live publication at two pause points: the writer keeps the lock, recover and other writers get conflict, the publication lands, and the root stays lockable;
  - the lock files are deleted during a capture held by another process: maintenance still waits;
  - two-way exclusion with an earlier-version holder of the legacy files;
  - the probe;
  - existing roots without upgrade;
  - guarantees().
- Negative control on the 32.02 commit: after the deletion the root was not lockable (NeedsRecovery).
- test_missing_lock and test_lock_recreation were rewritten for the new meaning and pass.
- test_lock_ordering (the 18.03 tracer), the storage, recovery and crash-point suites, test_cli_gate and test_git_commit_wrapper pass.
- Release-matrix rows (tools/run_platform_row.py) on identical inputs edf3335d796f5d0ea48744c86a914d979053fab5e9c9982e56c99c5799da7969, 891 files:
  - Linux, ledgislate-linux VM (Ubuntu 24.04.4 aarch64, ext4, Python 3.12.3, Git 2.43.0): passed. 2,363/2,363 cases, and installed workflows passed.
  - macOS 26.6.2 arm64, APFS, Python 3.11.17, Git 2.54.0: qualified except unsupported. 2,241 passed, 122 declared-unsupported skips, 0 failed, and installed workflows passed.
  - Reports are kept outside Git: the VM's ~/row-3203-linux-2 and the scratchpad's row-3203-macos-2.
- Changed after the rows:
  - the guarantees() statement string and its test assertion, in the same value and split for line length;
  - doc/platform-matrix.md.
  - test_directory_locks and test_storage_files were rerun on both hosts; test_documentation_audit and test_platform_matrix on macOS. All pass.
- Fixed along the way:
  - two capability lists missing close and migrate-cases;
  - test_self_hosting needed Git history in a row snapshot; the row tool now passes LEDGISLATE_GIT_HISTORY;
  - 31.05 memory thresholds too tight on Python 3.11 (correction noted on 31.05).
- Planning: 32.06 (collection guard re-check against a replaced legacy file) joined lock-resilience; 32.04 and 32.05 got their own sequences.

Limitations:
- Directory flock is verified only on macOS 26.6 and Ubuntu 24.04.
- A held collect.lock is not re-checked against its name (32.06).
<!-- /task-completion: 32.03 cycle=a3e70b1427fe45edbb3f036e2a68b816 1aa1d0e346d04e8f4e995e0fe38f3375255efc04720deb23076e3ff23c2904fc -->

<a id="todo-32-04"></a>
## 32.04 — Verify and diagnose large roots with bounded memory and reported progress

### Completion recorded 2026-10-29T20:18:48+00:00

Canonical task: [32.04](TASKS.md#todo-32-04). Recorded at HEAD `89dba2a70d30b5ed8ef2c650e0dbbfa406946d05`.

<!-- task-completion: 32.04 cycle=f1d48e98e5d644a1bc7febf068932b4d 3abf797df8dc77e5258d8ca7e6df5439b973d1cf5ac73c9c37a73566f1137d6f -->
Completed 32.04 — Verify and diagnose large roots with bounded memory and reported progress.

Implementation: structural verification releases each parsed historical projection after feeding per-case revision, gate-epoch, selection-revision and policy summaries. Digest-matched projection/history bytes use strict parse_recorded without canonical re-encoding. Shared metadata indexes stay within 512 rows / 256 KiB before spilling outside the inspected state root to a private temporary SQLite file with a 512 KiB page cache. Generation pointers, record references, projection identities, capture metadata, schema-2 bookkeeping and directory enumeration no longer accumulate in Python with history length. Current cases are decoded one at a time. Diagnosis reuses one historical verification, retains only latest per-case projection digests for planning, and derives missing capture-index facts without a retaining case book. Actual restoration keeps its required historical alternatives.

The public verify/diagnose CLI supports --recent N (head plus N earlier projection generations) and optional --progress JSON lines on stderr with phase, generation and bytes. Full history remains the default, including with --payloads. Progress leaves stdout unchanged. Documentation records scope, measured costs, returned-output memory, private scratch-space requirements and errors, and possible rereads of reverted versions. Architecture decision D02 explicitly limits the SQLite exception to disposable inspection metadata in storage.inspection_index; published state remains immutable files.

Verification reused at completion; no tests or performance runs were repeated for this hook:
- PYTHONPATH=tests:src python3 -B -m unittest test_integrity_scale test_storage_integrity test_storage_repair test_storage_backups test_backup_streaming test_portable_records test_integrity_gate test_case_entries test_architecture_imports test_documentation_audit -v: 143 tests passed in 732.549 seconds.
- Later affected behavior was checked separately: test_integrity_scale.ScopeAndProgress, 6 passed (actual CLI, recent scope, optional progress/stdout equality, corrupt-byte counts, temporary-locator filtering, cleanup and space refusal); strengthened spill cleanup/root-entry comparison, 1 passed; test_cli_input.Completion, 7 passed, including actual bash/zsh/fish; test_pure_reads.ProcessSentinels.test_inspection_writes_nothing_and_runs_only_read_only_git, 1 passed.
- Existing fixture comparison: 16 integrity tests passed, with 54 full reports equal to actual predecessor 02024719350eabde1266ea5fa5d05c107b5b5c32 after removing only the additive projections_checked scope entry. Focused oracles compare both verify and diagnose, with/without payloads, forced spills, schema-1 and migrated schema-2 roots, and injected corruption.
- Architecture imports/links/reports/requirements all passed; final documentation audit, 17 passed; git diff --check passed during implementation.

Scale measurements: actual production CLI in fresh processes on macOS 26.6.2 arm64, Python 3.14.5; distinct fixed-size versions, isolated immutable checkpoint views at 10/100/1,000 generations. Largest projections are 999,400 and 49,999,921 bytes. The two seed generations are smaller. The 1 MB shape is structured inventory; the 50 MB shape combines about 1 MB of inventory with a retained provenance value. The real consumer below separately covers dense inventories. All six rows exit 0, have full history and zero problems/findings, with no runtime-source drift. Presence-only scope does not claim payload verification.

| Target projection | Generations | Verify seconds / RSS KiB | Diagnose seconds / RSS KiB | Storage bytes read verify / diagnose | Projection opens verify / diagnose |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 MB | 10 | 1.75 / 50848 | 2.24 / 50688 | 9088382 / 11134320 | 12 / 16 |
| 1 MB | 100 | 17.71 / 50880 | 17.99 / 50080 | 99656114 / 101960181 | 102 / 106 |
| 1 MB | 1000 | 182.29 / 45584 | 260.34 / 46784 | 1005344126 / 1010233902 | 1002 / 1006 |
| 50 MB | 10 | 3.54 / 248688 | 5.27 / 258320 | 450093101 / 550140101 | 12 / 16 |
| 50 MB | 100 | 35.43 / 249856 | 37.73 / 247440 | 4950707723 / 5051012852 | 102 / 106 |
| 50 MB | 1000 | 454.01 / 247152 | 456.05 / 246528 | 49956864635 / 50059755473 | 1002 / 1006 |

Work is linear on these two-case fixtures: verify opens 5G transactions and 7G-1 manifests; diagnose opens 7G transactions and 10G manifests. FileOps counts exclude private SQLite I/O. At 1,000 generations the 50 MB fixture contains 49,899,938,899 projection bytes; both readers use approximately 241 MiB RSS, independent of generation count.

Retention negative control: actual pre-31.05 code 7db6f7d91f65b38deaaf1ecd157be142208e229a on the same bounded 1 MB fixture grows from 81,984 to 524,000 KiB RSS for verify and 83,984 to 527,568 KiB for diagnose between 10 and 100 generations. Final positive controls on that fixture stay near 49-52 MiB. The recorded predecessor 0202471 many-case negative control grows 2,110,367 bytes against a 305,566-byte bound; final focused memory cases cover current cases and missing capture-index facts. Negative-control inputs remain unchanged.

Timed real consumer root: guarded APFS clone of ~/.local/state/ledgislate/swift-outlining at sequence 1,307, with 573 physical projection files totaling 13,524,571,745 bytes, largest 89,873,489 bytes. Actual verify --progress --json completed in 2,822.47 seconds (47.0 minutes), max RSS 750.72 MiB; diagnose --progress --json completed in 2,879.74 seconds (48.0 minutes), max RSS 792.30 MiB. Each emitted 795 progress lines. User+system CPU was 1,433.20 / 1,555.06 seconds. Readers overlapped under shared host load; these are observed timings, not idle-host guarantees, and dense full-history checks remain expensive.

Both real commands exited 1 because this root is damaged, with exactly the same 1,339 integrity problems (kind, subject and detail): 1 missing manifest, 41 missing projections and 1,297 missing objects. Diagnosis added no other findings; there were no pending intents. These expected damaged-input results do not represent failing implementation checks. History is explicitly partial: surviving generations 586-1,307 (722 generations), 613 named projection digests. The original intact 1,003-generation / 21 GB state no longer exists; this run does not claim to inspect missing history. The intact 1,000-generation matrix and the timed actual consumer are separate evidence. Consumer loss acknowledgment/repair remains task 32.07, which is not a gate or prerequisite for completing 32.04.

Relevant input identity: HEAD 89dba2a70d30b5ed8ef2c650e0dbbfa406946d05 plus the recorded working-tree implementation. The current source fingerprint is 5e47efaca6c9ca7d40d95c6cce0a491aad659f23b47d57fdeccee8b02ff3b521 and matches the retained final-runtime snapshot. Saved relevant test and documentation inputs also match. input-reuse.json records real-run and matrix source identities and exact snapshots. The later temporary-locator restoration is unreachable for these payloads=False timings; the later byte-counter movement changes only corrupt-projection progress (timed inputs have no corrupt projections); completion metadata is not imported by verify/diagnose. Fresh targeted checks above cover those changed paths. No relevant change requires repeating the retained timings.

Retained evidence: /Users/nate/.local/state/ledgislate-task-runs/32.04-bounded-indexes-20261029/final-evidence (SUMMARY.txt, raw final logs, six scale rows, negative controls, real stdout/progress/timings and input snapshots). Ledgislate qualification qual_bcdb4230ac22fdd73054fb1404416735, capture cap_e0e6815309eebed8c939bff8c484b616, directory object sha256:ac8920b496859475108ac095e5d326da94b4c0d1ab967010c62611010bf06cc8, outcome passed. Native final verification note: operation 96bc091a53474dd19a8fa4d14a41887a. Superseded prototype/fixture/command failures are retained separately as failed qualification qual_5ad4bde7f9535f57f63bace26c721158 / capture cap_0c8e9bf19c73d21098b13dc3d181a5ed; they are not used as passing evidence. Interrupted runs are excluded.

Native context/history were inspected before completion: no prior completed cycle, no blockers or deferrals, and prerequisites 17.01, 17.02, 27.04, 30.08 and 31.06 complete. Complete only 32.04; preserve the remaining integrity-cost sequence and its history. No new Ledgislate report/capture or store-wide check was created for completion. No commit is performed by this hook.
<!-- /task-completion: 32.04 cycle=f1d48e98e5d644a1bc7febf068932b4d 3abf797df8dc77e5258d8ca7e6df5439b973d1cf5ac73c9c37a73566f1137d6f -->

### Completion recorded 2026-10-30T01:14:27+00:00

Canonical task: [32.04](TASKS.md#todo-32-04). Recorded at HEAD `4b551b1d724ef04c8c8a3464427113edb6dfcfbb`.

<!-- task-completion: 32.04 cycle=3778f2e01d27452b9094ccc8d863000d 24bea3c16fd716b9ae96b0c4ca23c30bf830465d9c6776ce6025fd1e360ae657 -->
Complete the reopened correction of 32.04 — Verify and diagnose large roots with bounded memory and reported progress.

Native context/history were inspected before this operation. 32.04 is planned, active, unfinished, prerequisite-ready and not deferred; 17.01, 17.02, 27.04, 30.08 and 31.06 are complete. Preserve the original completion cycle f1d48e98e5d644a1bc7febf068932b4d and recorded reopen a77669db0af44497adbdaf24c8c06cb2. That reopen addressed real failures exposed by 32.05's tagged Python 3.11 run; this is completion of the correction, not a retry or replacement of the old completion. Complete only 32.04. Tasks 32.05 and 32.07 remain unfinished, and sequence membership/history stay intact.

Implementation

Structural verification streams historical projections: digest-matched bytes use strict parse_recorded without canonical re-encoding, each decoded value feeds per-case revision/gate-epoch/selection-revision/policy summaries and is released, and current cases are decoded one at a time for bindings. Generation, reference, capture, directory and schema-2 history metadata share bounded inspection indexes (512 rows / 256 KiB encoded data before spilling to a private external SQLite database with a 512 KiB page cache). The schema-2 history-file cache has a fixed 16 MiB byte budget. Required report output occupies additional memory. Published state remains immutable files; inspection never writes or locks the state root, and temporary-space failures are explicit storage errors.

Diagnosis runs one historical integrity check, reuses its report for planning, keeps latest projection digests rather than historical payloads, and decodes current cases individually for action and missing capture-index facts. The public verify/diagnose CLI supports --recent N (head plus N earlier projection generations) and optional --progress JSON lines on stderr with phase, generation and cumulative bytes. Full history remains the default, including --payloads. Progress leaves stdout unchanged and includes corrupt projection bytes actually read. Documentation records scope, measured cost, scratch-space requirements and limitations.

Correction after reopening: case_entries._check_pages now catches StorageFailure when a position-tree history file cannot be read and returns an unreadable projection finding instead of aborting verify/diagnose. Existing reported corruption kinds/subjects are unchanged. Deterministic regressions choose reachable nodes, cover batch/log/map/shared/positions damage, and remove every reachable position node with both zero and 16 MiB history-cache budgets plus forced inspection-index spill. Predecessor report equality is checked wherever predecessor 0202471 returned a report; missing positions have a separate explicit regression because that predecessor raised an exception.

The generation-memory witness now publishes 40 distinct equal-size valid projections and compares 10 versus 40 versions for both commands. It warms bounded CPython tuple freelists/lazy imports, then clears application caches before tracing. Both observations are beyond the inspection-index warmup; the unchanged growth limit is four projection sizes (80,468 bytes on this fixture). This isolates historical retention from growth of the largest projection. Default index budgets, many-current-case memory and the full scale matrix remain separately checked. Performance/testing documentation explains this correction. Version 0.1.1 preparation was saved separately in 32.05 WIP commit 4b551b1; it is not a new release claim.

Verification actually run and reused

No tests or expensive measurements were repeated for completion. Commands ran from /Users/nate/project/ledgislate with PYTHONPATH=tests:src unless noted.

- /Users/nate/.local/state/ledgislate-task-runs/32.05-release-pinning-20261029/build-venv/bin/python -B -m unittest test_integrity_scale test_case_entries test_storage_integrity test_storage_repair -v: exit 0, 72 passed in 273.143 s, Python 3.11.17.
- /opt/homebrew/opt/python@3.14/bin/python3.14 -B -m unittest test_integrity_scale -v: exit 0, 16 passed in 67.402 s, Python 3.14.5.
- After the final reachable-node test refinement, each interpreter ran -B -m unittest test_integrity_scale.Oracle.test_schema_2_reports_equal_with_spilled_history_indexes test_integrity_scale.Oracle.test_missing_position_nodes_return_reports_with_or_without_a_history_cache -v: exit 0, 2 passed each, 13.181 / 14.465 s. Other test bodies were unchanged.
- Earlier affected regression command python3 -B -m unittest test_integrity_scale test_storage_integrity test_storage_repair test_storage_backups test_backup_streaming test_portable_records test_integrity_gate test_case_entries test_architecture_imports test_documentation_audit -v: 143 passed in 732.549 s. Later changed paths were verified separately. The repaired fixture/error paths use the newer results above.
- Retained public-boundary checks include ScopeAndProgress (6 passed: actual processes, recent scope, optional progress/stdout equality, corrupt-byte counts, temporary locators, cleanup and space refusal); strengthened state-root entry comparison around success/interruption/refusal; seven CLI completion checks including actual bash/zsh/fish; and the actual read-only process sentinel. Existing-fixture comparison passed all 16 fixture tests with 54 returned reports equal to actual predecessor 0202471 after removing only the additive projections_checked scope entry. Architecture checks and the 17-case documentation audit passed. git diff --check passes on current changes.

Scale evidence (production CLI in fresh processes)

Host: macOS 26.6.2 arm64/APFS, Python 3.14.5 under shared load. Distinct fixed-size versions use a structured inventory for 1 MB, and inventory plus a valid retained provenance value for 50 MB. Largest stored projections are 999,400 and 49,999,921 bytes; the two seed generations are smaller. All six complete-history rows exit 0 with no problems/findings and no runtime drift. Presence-only checking does not claim payload verification.

| Target | Generations | Verify seconds / RSS KiB | Diagnose seconds / RSS KiB | Storage bytes read V / D | Projection opens V / D |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 MB | 10 | 1.75 / 50848 | 2.24 / 50688 | 9088382 / 11134320 | 12 / 16 |
| 1 MB | 100 | 17.71 / 50880 | 17.99 / 50080 | 99656114 / 101960181 | 102 / 106 |
| 1 MB | 1000 | 182.29 / 45584 | 260.34 / 46784 | 1005344126 / 1010233902 | 1002 / 1006 |
| 50 MB | 10 | 3.54 / 248688 | 5.27 / 258320 | 450093101 / 550140101 | 12 / 16 |
| 50 MB | 100 | 35.43 / 249856 | 37.73 / 247440 | 4950707723 / 5051012852 | 102 / 106 |
| 50 MB | 1000 | 454.01 / 247152 | 456.05 / 246528 | 49956864635 / 50059755473 | 1002 / 1006 |

At 1,000 generations the 50 MB fixture holds 49,899,938,899 projection bytes and both readers use approximately 241 MiB RSS, independent of generation count. On these two-case fixtures, verify opens 5G transactions and 7G-1 manifests; diagnose opens 7G and 10G. FileOps counts exclude private SQLite I/O. tools/measure_integrity.py generated the shapes and used immutable checkpoint reader views; original roots were not modified.

Negative controls

Actual pre-31.05 commit 7db6f7d91f65b38deaaf1ecd157be142208e229a on the same bounded 1 MB fixture grows from 81,984 to 524,000 KiB RSS for verify and 83,984 to 527,568 KiB for diagnose between 10 and 100 generations; final positive controls remain around 49-52 MiB. The retained 0202471 many-case witness grows 2,110,367 bytes against a 305,566-byte limit. The current fixed-shape/warmup witness also rejects actual 0202471: verify peaks 1,365,344 then 1,519,542 bytes; diagnose 1,499,623 then 1,650,945, each exceeding 80,468 bytes allowable growth. The external memory-negative-control.py wrapper exits 0 only because it requires that predecessor failure. Negative-control inputs remain unchanged; a predecessor failure is not called a passing product result.

Timed real consumer and limitations

A guarded APFS clone of ~/.local/state/ledgislate/swift-outlining at sequence 1,307 has 573 physical projections totaling 13,524,571,745 bytes, largest 89,873,489. Actual verify --progress --json completed in 2,822.47 s (47.0 min), max RSS 750.72 MiB; diagnose --progress --json completed in 2,879.74 s (48.0 min), max RSS 792.30 MiB. Each emitted 795 progress lines. CPU user+system time was 1,433.20 / 1,555.06 s. The readers overlapped under shared load; these are observed wall times, not idle-host guarantees, and dense full-history checks remain expensive.

Both real commands exited 1 for the root's existing damage, with exactly the same 1,339 problems: one missing manifest, 41 missing projections and 1,297 missing objects. Diagnosis added no other findings; no pending intents existed. These are expected damaged-input results, not healthy-root passes. History is explicitly partial: surviving generations 586-1,307 (722), 613 named projection digests. The original intact 1,003-generation/21 GB state no longer exists; no missing history is claimed checked. The intact 1,000-generation scale matrix and timed actual consumer are separate evidence. Consumer loss acknowledgement/repair belongs to 32.07, which remains pending.

Inputs, evidence retention and reuse

Completion describes HEAD 4b551b1d724ef04c8c8a3464427113edb6dfcfbb plus the recorded uncommitted 32.04 correction. Current runtime fingerprint (sorted src/**/*.py relative names followed by bytes) is 1ad664421c1290623a48ee2f1b16b09ca48a6d22e4dbe290ccf916a70d5f1d08, matching the recorded final repair. case_entries.py SHA256 is 8ccb6e681b22c6b4380e9c30466ce1cdcde185db0bc724d95b6aabe2174f618b; test_integrity_scale.py is a907ecf5d4b76a1c5897bdf3855b9314d95dc8dfb1aae78ed3c36020dd9b788b. The final reachable-node runs cover the final test helper changes. Version metadata changes are covered by recorded bootstrap/version checks and do not affect inspection paths.

Compared with the original final timing snapshot, only version metadata and the schema-2 missing-position reporting catch differ. Healthy format-1 scale inputs and the real consumer clone do not enter the new catch, and neither inspection uses version introspection. The fixture/profiler changes do not alter measurement inputs or tools/measure_integrity.py (SHA256 31e8ca9e57e6d11da22510819e739bf096bbc11056ddaa15481b08824c6d8b6d). input-reuse.json also documents earlier real/matrix-to-final changes: temporary-locator filtering is inside the unused payloads=True branch, corrupt-projection byte counting is irrelevant to their matching-digest/missing-file inputs, and completion metadata is not imported by these commands. Separate targeted checks cover those changed paths. These narrow input/behavior checks justify reusing the expensive measurements.

Original scale, real-root, equivalence and regression output remains in Ledgislate task 32.04 qualification qual_bcdb4230ac22fdd73054fb1404416735, capture cap_e0e6815309eebed8c939bff8c484b616, directory object sha256:ac8920b496859475108ac095e5d326da94b4c0d1ab967010c62611010bf06cc8; original attempt directory /Users/nate/.local/state/ledgislate-task-runs/32.04-bounded-indexes-20261029/final-evidence.

New focused repair output and effective negative control were retained once under 32.05 qualification qual_a829f9e228cb135ef9f121e3e81da0cc, capture cap_5178402abe4c03f2ab4fe53a412a656f, directory sha256:6cd7e7fae0b8ff50dc6c9ad679d8ded69dc30c6c45ce08f15bd8ebac92e08b4c; original files /Users/nate/.local/state/ledgislate-task-runs/32.05-release-pinning-20261029/focused-evidence. They are cited here rather than duplicated under another task ID. Superseded failures remain failed: qual_943c600ee828a804de62316ed0c67516 / cap_7644947e8dcdef8cdbbb4fd0882db0f5, and original prototype failures qual_5ad4bde7f9535f57f63bace26c721158 / cap_0c8e9bf19c73d21098b13dc3d181a5ed. The immutable 32.05 v0.1.0 full release remains failed (qual_6f3c10e11b34319b72a131fb0ea11738 / cap_aa2df04a3ef02e3fdc190bddcb96109a); the later corrected tagged full build and installed acceptance remain obligations of 32.05, not passing evidence or additional checks claimed here.

All required 32.04 item-level verification is satisfied within the explicit damaged-root/history limits above. This completion creates no new platform-support or license claim, Ledgislate capture, store-wide check, release build or source commit. Preserve unrelated native 01.06 changes and complete no other task. Verification/progress details also remain in notes 623812a3d9254550810495e6185eee68 and 8dec6ba5ea0844128b76992a59676090. Committing remains for its later hook.
<!-- /task-completion: 32.04 cycle=3778f2e01d27452b9094ccc8d863000d 24bea3c16fd716b9ae96b0c4ca23c30bf830465d9c6776ce6025fd1e360ae657 -->

<a id="todo-32-05"></a>
## 32.05 — Let consumers pin a released Ledgislate and check root compatibility at startup

### Completion recorded 2026-10-30T16:02:13+00:00

Canonical task: [32.05](TASKS.md#todo-32-05). Recorded at HEAD `8b8ada85033368c2757cf01c02298a9648e755f6`.

<!-- task-completion: 32.05 cycle=9a260b31c74145158004594018260c14 7bcda1a69e05af64fc1a9b57ca87c63332064259e905370abbc7ab256ad4b3cd -->
Complete 32.05 — Let consumers pin a released Ledgislate and check root compatibility at startup.

Inspected native status/context/history, the complete current task definition and actual verification outcomes. This is 32.05's first completion; its planned, unfinished, nondeferred state has no blockers and prerequisites 02.06, 20.02 and 32.04 are complete. Preserve 32.04's existing completion cycles and all sequence/history records. Complete only 32.05.

Implemented annotated immutable version tags, a verified tagged stable branch, offline noneditable consumer installation instructions, and real CLI/public-API startup compatibility regressions. The existing production admission guard already refuses a newer storage format before case loading, locking or writes, so no duplicate runtime guard was added. New process/API checks reject storage 999 with typed unsupported_capability naming both 999 and the supported maximum 2; filesystem entry names, bytes, inode/mode/timestamps and backup/capture/publication side effects remain unchanged. Unmarked roots and supported formats 1/2 remain read-only on admission. The tests execute the exact installed wheel when LEDGISLATE_INSTALLED_PYTHON is set, as in the qualified build.

Release development tooling now accepts --source-root, records the selected source and driver identities independently, and supplies selected Git history to historical oracle checks. A real independent-source regression verifies this boundary. Fixed the development bundle validator's treatment of retained unplanned/rejected review records after the intermediate release exposed an error; four regressions retain strict planned contracts, sequence/gate checks, reference/disposition validation and cycle detection. Unplanned 01.06 was not implemented. Prepared runtime version 0.1.2 and matching bootstrap expectations. README, doc/handoff.md, doc/release-build.md, doc/storage-versions.md, doc/testing.md and tools/README.md document the delivered behavior. Ledgislate remains Python 3.11+ standard library only, independent of external development Queuetie.

Qualified source is 8b8ada85033368c2757cf01c02298a9648e755f6, reached through annotated v0.1.2 (tag object 190d86def284d056b34e56494133da50401a57ec). Console/API/distribution versions agree at 0.1.2. Only after the full build passed, created local stable at that exact peeled commit; equality is verified. Earlier rejected v0.1.0/v0.1.1 tags and failed/interrupted results remain immutable historical attempts, not promoted releases or passing evidence. No remote publication or push is claimed.

Actual full release command, from /Users/nate/project/ledgislate:
/Users/nate/.local/state/ledgislate-task-runs/32.05-release-pinning-20261029/build-venv/bin/python -B tools/build_release.py --source-root /Users/nate/.local/state/ledgislate-task-runs/32.05-release-pinning-20261029/tagged-source-v0.1.2 --output-dir /Users/nate/.local/state/ledgislate-task-runs/32.05-release-pinning-20261029/release-003 --build-python /Users/nate/.local/state/ledgislate-task-runs/32.05-release-pinning-20261029/build-venv/bin/python

No smoke-only/archive-only option. The driver completed passed true/status passed, with every step ok: declarations, frozen inputs, ZIP, sdist, wheel, offline install, installed smoke, full extracted-source suite, exact installed acceptance and final unchanged. Host: macOS 26.6.2 arm64, Python 3.11.17, Git 2.54.0, build 1.6.1, setuptools 84.0.0, wheel 0.48.0. The selected tag worktree stayed clean. All 895 maintained inputs (894 distributed) were frozen; manifest SHA256 ec1e72ed176f58b74b3d7108921e99635124cfd972d6878a3423bb901fefaecd. Driver SHA256 6035f0aa58274adc542a489e2ac8e9d44f6fa6d861317091f01bbf4db0dd864a. Current sorted src Python path/bytes fingerprint is still 0f00318fc227c3d50beb13b3cbad5de12f091110ed6257b36433a8dca6cc13e4; before this completion, only native progress notes differed from the tag. Existing evidence is reused for unchanged relevant inputs; no tests were rerun for completion.

All 2,389 frozen-source discovered IDs have terminal outcomes: 2,267 passed and 122 declared, independently host-confirmed skips, with no missing IDs, undeclared nonpassing outcome, timeout or protocol error. The source worker exits 1/strict_pass false because skips are not all-tests-executed passes; complete_suite.ok is true under the existing release contract's declared host-refusal exception. Exactly 121 skips are Linux-only execution capture and one is this filesystem's refusal of non-UTF-8 filenames. These are not new Linux/execution-capture/byte-filename verification claims; no required new platform row was waived. The complete production fault matrix, Git modes/hooks, exhaustive/seeded operation traces, bounded-memory/history repairs, installed scripting examples, new startup compatibility checks and bundle regressions passed.

Exact-wheel installed acceptance ran outside all source trees using the installed bin/python -I -B, copied commit_invocation_worker.py with source '-', and modules test_acceptance_gate, test_end_to_end_workflows, test_operation_traces, test_git_mode_matrix, test_scripting_equivalence and test_cli_recording. All 54 independently expected/discovered/executed IDs passed, exit 0, zero failures/errors/skips, runtime only in release-003/venv site-packages. Final source inputs, frozen files and all three artifacts were unchanged. ZIP SHA256 4682a809acb74ae60001f18604bfa97d8014e1f71ca55e36944c33bd70bf0b12; sdist 7a784aa1006a34f1c75175caf7f26e2a5dfaf62c465a25ea8f5329774674a244; wheel ledgislate-0.1.2-py3-none-any.whl SHA256 e799065dce9963ba2e78dd7a850557791a402c4f8c8b8144641d14882dd2b890.

Actual external consumer workflow updated: /Users/nate/project/swiftlang/project/outlining/docs/LOCAL-WORKFLOW.md. Its AGENTS.md and only prompts.initial, prompts.initial_no_tests and prompts.keep_going in codette.toml were aligned to the pinned executable. Live files were compared with reviewed originals before applying; file modes and unrelated changes were preserved, TOML parsed, and the intended documentation/configuration diff was verified. The workflow records the actual tag, peeled commit, wheel checksum, absolute install and persistent existing state root /Users/nate/.local/state/ledgislate/swift-outlining. No external tracker/compiler change or external commit was made. No existing Ledgislate-owned hook/core.hooksPath required migration.

Persistent install is /Users/nate/.local/share/ledgislate/installs/v0.1.2, noneditable and installed offline with --isolated --no-index --no-deps --no-compile. All 152 runtime files match the exact wheel; no runtime dependencies, package symlinks or queuetie/tools module. Its current runtime hashes remain equal to recorded installation identity. Actual consumer verification command python3 -B /Users/nate/.local/state/ledgislate-task-runs/32.05-release-pinning-20261029/verify-consumer-workflow-003.py exited 0: it read and ran the actual documented lg helper for --version and capabilities --json from outside every source tree with deliberately conflicting PYTHONPATH, and isolated installed Python identified the pinned module/prefix/API/distribution version. Documentation and actual intended consumer diffs were reviewed and retained. Existing git diff --check and native strict-evidence/generated validation passed; post-completion native validation follows this operation.

Full existing release outputs, manifest, report, journal, exact artifacts, tag message, install identity, actual consumer verification and documentation diffs were retained once with Ledgislate under qualification qual_5692424a729ec1b00b782dee009becc8, capture cap_0f8a452cece85e82d90259ff2d1b0006, directory sha256:e3617492f96af12b3a9c4536ea7b7fab67ccd0017f2b1d1af05f44095fb3f483. Original attempt/capture input: /Users/nate/.local/state/ledgislate-task-runs/32.05-release-pinning-20261029/release-003-evidence. Detailed progress remains in native note 13beffe00853472aaf3d739b0477342b and earlier notes. No new report, capture, duplicate store record, test run or store-wide check was created merely for completion.

Limits: existing damaged consumer state was not repaired or called healthy; that is separate work. Existing long-running Codette sessions were not killed/restarted and retain startup prompts until a normal restart, as documented; following the updated workflow uses the verified install. No license decision or unsupported-platform claim was added. All item-level acceptance/verification obligations are satisfied within the explicit release-host contract. Leave other unfinished tasks pending. This operation creates no Git commit or push.
<!-- /task-completion: 32.05 cycle=9a260b31c74145158004594018260c14 7bcda1a69e05af64fc1a9b57ca87c63332064259e905370abbc7ab256ad4b3cd -->

<a id="todo-32-06"></a>
## 32.06 — Refuse a collection guard whose lock file was replaced while held

### Completion recorded 2026-10-30T16:40:24+00:00

Canonical task: [32.06](TASKS.md#todo-32-06). Recorded at HEAD `b8c90b40ba5241454e2c5fc64fdedd32765615d9`.

<!-- task-completion: 32.06 cycle=b82ef95daf7c471693ffec62b71e3815 22ca836ad6908ed6fc6ae12963095ba38b7b94939f9c7749a22bb73dcf083c8b -->
Complete 32.06 — Refuse a collection guard whose lock file was replaced while held.

Inspected native status/context/history, the full current definition and actual verification before this operation. This is the first completion of 32.06. It is planned, unfinished, active, prerequisite-ready and not deferred, with 32.02 and prior sequence member 32.03 complete and no external blocker. Complete only 32.06; preserve all stable IDs, sequence membership and earlier completion cycles. Other unfinished work remains pending.

Implemented production inode/device checks for the held objects/ directory and legacy collect.lock name after flock, before durable publication under a held guard, and immediately before destructive unlinks under an exclusive guard. A missing or replaced name gives typed conflict; capture/staging-pin publication refuses and maintenance stops. Loose payload, pack/locator/recovery/orphan, maintenance-intent and publication/sweep cleanup paths use unlink_guarded. Maintenance records its intent before potentially destructive pack recovery, retaining resumable work on conflict. Admission does not follow symlinks or block on special files, and failed acquisition releases descriptors. Guard-before-writer ordering remains intact.

The documented decision is to retain lazy collect.lock creation only after acquiring the objects/ directory guard on an admitted root. A held guard never recreates its own lost name; after it releases, a fresh acquisition may recreate the file. Losing that file alone needs no recover. Explicit retention pins still serialize against tombstones under the writer lock; staging pins use the shared collection guard. Updated doc/storage-and-recovery.md, doc/retention.md and doc/testing.md explain this decision and retry behavior.

Added tests/test_collection_guard.py and tests/collection_guard_worker.py. Real two-process public-CLI barriers remove/replace collect.lock under exclusive maintenance after revalidation and before unlink. Current captures serialize after the collector's conflict; a file-only compatibility capture deduplicates/stages before the collector resumes. Both preserve the raced payload through exact maintenance retry/replay and reachability checking. The file-only worker disables only its directory flock to represent the pre-32.03 protocol, not an entire ancient release. Acquisition tests cover removed/replaced names in both modes, descriptor cleanup, safe lazy creation and symlink/FIFO refusal. Capture/staging-pin publication rejects a replaced name. Packing conflict preserves both maintenance and pack intents. Six real SIGKILL rows cover before/after acquisition, publication and unlink checks; retry/replay preserves payloads and correctly distinguishes unpublished intent temporaries from recorded maintenance intents.

Evidence describes HEAD b8c90b40ba5241454e2c5fc64fdedd32765615d9 plus the verified uncommitted 32.06 changes. Current sorted src Python path/bytes fingerprint is 0acf6387d73d02c088745002428f73a27d1c4225a13c6e2ee8f8f4adc7374d61. All relevant current files still match the passing corrected-case input manifest. Actual environment: macOS 26.6.2 arm64, Python 3.11.17, Git 2.54.0. Outputs are outside Git under /Users/nate/.local/state/ledgislate-task-runs/32.06-collection-guard-20261030.

Focused nine-module command:
/Users/nate/.local/state/ledgislate-task-runs/32.05-release-pinning-20261029/build-venv/bin/python -B tools/run_checks.py --root . --output-dir /Users/nate/.local/state/ledgislate-task-runs/32.06-collection-guard-20261030/final-003 --input src --input tests --input tools/checks --input examples --module test_collection_guard --module test_retention_maintenance --module test_lock_ordering --module test_lock_recreation --module test_missing_lock --module test_storage_files --module test_storage_representations --module test_retention_deletion --module test_pack_ownership --require-command git --timeout 900

That row discovered/started/executed all 88 IDs: 87 passed and one crash-test assertion failed, 120.633456 s. The report remains failed. Required maintenance (16.06) passed all 9 and lock-ordering (18.03) all 10. Other passes: lock recreation 6, missing lock 5, storage files 30, storage representations 9, retention deletion 6, pack ownership 6, and the other collection-guard cases 6. Source, workspace, harness and protected tracker were unchanged; no skips, timeout, protocol error or leftover owned processes. The failure was the new test counting an unpublished .tmp as a recorded maintenance intent in its two pre-publication crash rows. Four other crash rows passed.

Corrected only Processes.test_killed_at_each_new_check_resumes_without_losing_payloads to query recorded intents through the ledger port, allowing unpublished temporaries that retry intentionally ignores. Rechecked every selected input hash: only tests/test_collection_guard.py differs from final-003. Replacing only that corrected method AST with the captured version makes the entire module AST identical; no runtime, other method/import/global, fixture or harness changed. This explicitly establishes compatible-input reuse of the other 87 passing results, rather than claiming a new unchanged-source full-suite pass.

Corrected-case command:
/Users/nate/.local/state/ledgislate-task-runs/32.05-release-pinning-20261029/build-venv/bin/python -B tools/run_checks.py --root . --output-dir /Users/nate/.local/state/ledgislate-task-runs/32.06-collection-guard-20261030/crash-004 --input src --input tests --input tools/checks --input examples --module test_collection_guard.Processes.test_killed_at_each_new_check_resumes_without_losing_payloads --require-command git --timeout 300

Exit 0, passed true/status passed: one independently discovered/started/executed case and all six SIGKILL subtests passed in 19.983991 s. Source/workspace/harness/tracker inputs were unchanged; no failures/skips/timeouts/protocol errors/cleanup leftovers. This passing ID is exactly the sole failed ID from final-003. Its union with the 87 applicable passing IDs covers exactly the full 88-case focused population. No required failure is waived and no single all-88-pass harness report is claimed.

Documentation command: PYTHONPATH=tests:src PYTHONDONTWRITEBYTECODE=1 /Users/nate/.local/state/ledgislate-task-runs/32.05-release-pinning-20261029/build-venv/bin/python -B -m unittest test_documentation_audit -v. All 17 passed, exit 0, 1.618 s, documentation.log. Its documentation/runtime/module-name/link inputs remain unchanged by the later crash-test assertion correction.

Required negative control ran the same new file-only race test/worker against the actual previous committed runtime b8c90b40ba5241454e2c5fc64fdedd32765615d9 copied into negative-previous/src, with PYTHONPATH naming the copied tests/src and Python 3.11.17 -B -m unittest test_collection_guard.Processes.test_file_only_capture_cannot_lose_the_object_it_deduplicated -v. Expected exit 1, one assertion failure, 4.358 s. Old maintenance incorrectly succeeded (exit 0), deleted the deduplicated blob, and the racing capture failed integrity_failure (exit 3); deduplicated_blob_exists was false. This reproduced actual data loss, not a harness/import/checkpoint error. Prior runtime fingerprint is 0f00318fc227c3d50beb13b3cbad5de12f091110ed6257b36433a8dca6cc13e4. That selected race method, worker and dependencies are unchanged by the later unrelated crash-method correction. The fixed-runtime race passed in final-003.

Earlier diagnostic/nonpassing attempts are preserved, not relabelled: focused-001 had five passes and two parser errors because typed CLI conflicts were on stderr; its exact pre-fix input snapshot was not captured. The two corrected races passed in races-002 (10.315 s). final-001 ran zero tests because its frozen inputs omitted examples/ledgislate.toml. final-002 had 88 product-case passes but failed the protected-tracker check because my progress note changed task-state.json during the run; tracker protection was not weakened. The definitive final-003 and crash-004 runs had unchanged tracker inputs. Existing relevant results were reused; no tests were rerun merely for completion.

Useful existing outputs, captured inputs and reports were retained once through Ledgislate. Failed/negative and superseded evidence: qualification qual_6a96f2cf0510706b16fe7db00632e48e, capture cap_bf69558ccd1bc1d41cc376bb0e4d8b83, directory sha256:bfe342c3b588ea24dda1053fbe500d5f042a7538acf7524bc00ca4f74e93e36d (failed-evidence under the output base). It contains final-003's unmodified failed report and reusable 87 pass outcomes, plus actual negative-control inputs/output. Corrected crash/documentation evidence: qualification qual_53436283886d361d72ffedd49354cb0a, capture cap_54ede5cdbf6b73f9a3cb568591e1b8ef, directory sha256:d66c92ae58f231c8d05ad977b4bd0a10ca54880d30abf34bd58eca81088ff1e7 (passed-evidence). Detailed commands, input accounting and limitations also remain in native progress note 312bcff626b340a5a5ef75e34f24ea2e and earlier history. No new report, capture, duplicate output or store-wide check was made for completion.

Limits: advisory coordination of cooperating processes, not containment of hostile pathname replacement between system calls. Only the recorded macOS/Python row ran; no new platform-support, release-wide or license claim is made. No runtime dependency or format/version change. The earlier verified v0.1.2 tag/stable and consumer install were not changed. No external prerequisite or deferral remains. All item-level acceptance and verification obligations are satisfied by the actual results and explicit reuse model above. Native strict-evidence/generated validation and git diff --check passed during implementation; post-completion native validation follows this operation. Create no commit or push here, and leave every other unfinished task pending.
<!-- /task-completion: 32.06 cycle=b82ef95daf7c471693ffec62b71e3815 22ca836ad6908ed6fc6ae12963095ba38b7b94939f9c7749a22bb73dcf083c8b -->

<a id="todo-32-07"></a>
## 32.07 — Acknowledge unrecoverable losses so a damaged root verifies clean

### Completion recorded 2026-10-31T00:14:43+00:00

Canonical task: [32.07](TASKS.md#todo-32-07). Recorded at HEAD `fad51cc4b2160dcbc01132e93d4c52c42ffbfc9f`.

<!-- task-completion: 32.07 cycle=3bf93e7621a24b779fc1e58fd68e90f5 ce8f3653e71c045d3d19b040d7c3ce8ec9e310d843ad6c764d21caf0cf81b823 -->
32.07 — Acknowledge unrecoverable losses so a damaged root verifies clean.

Implementation: new `ledgislate accept-loss --confirm-history-loss [--request-id ID] [--dry-run] [--progress]` (src/ledgislate/storage/losses.py, wiring, CLI commands/completion/metadata). It reuses the integrity checker to find losses and publishes one receipt naming: the lost history prefix (oldest intact generation becomes the recorded start of verifiable history, with the lost interval); wholly lost cases (removed from the published projection map; receipt keeps ID, context, last known state, lost projection digests; case/capture-index facts follow, retained capture identities stay named); and missing payloads with their exact dependencies, including payloads referenced by current open cases. verify/diagnose read the receipt (integrity.py, repair.py, snapshots.py), report acknowledged losses in their own fields and still report unnamed or later losses and later references. Altered files, missing open-case projections/state and unknown lost-case state are refused (dry run lists refusals). Exact retry replays; a changed loss set or head since preview conflicts; interrupted publication recovers only its exact request. Acknowledged payloads stay unavailable to evidence/readiness; no result or gate clearance. Backups, restore, export and import carry the receipt (backups.py, portable.py). Nothing is deleted or rewritten. Docs: doc/storage-and-recovery.md, doc/recovery.md, doc/cli.md, doc/testing.md.

Checks actually run (raw outputs outside the checkout under ~/.local/state/ledgislate-task-runs/32.07-loss-acknowledgement-20261030):
- Final focused row focused-008: 55/55 passed (26 loss/public-CLI fixture tests in tests/test_loss_acknowledgement.py covering each loss kind separately and combined, before/after verify/diagnose, further deletion and new reference as problems, dry run, refusals, exact retry, changed-plan conflict, unchanged open case/selection/readiness with unavailable file and directory evidence, interruption recovery, capture/accept locking, backup/restore and export/import receipts; plus integrity/repair and the 32.04 bounded-memory checks with unchanged limits). inputs_unchanged=true, tracker_unchanged=true. All 410 selected input files still match the working tree byte-for-byte (rechecked 2026-10-31). Retaining-reader negative control still fails both growth bounds as expected. Stored: qual_a6ab566e2ac4a2da4e60d8af4f3c1236 / cap_f7e1012200fd56bae561781373a5e985 / sha256:97d9bfe5af4c942fd15095c8c4a129bf4c376ce23decc3101d9c244549efbd75.
- Earlier broad focused-005 remains FAILED (124 passed, 1 memory assertion, 1 editor-process timeout; qual_3d10fc6a6fb29826819c0fdcaaeaa62b). Memory assertion resolved by focused-008; editor timeout rerun alone (editor-009) passed 1/1 with its original 60 s limit, inputs unchanged. Historical oracle-005 (2 cases) and documentation audit docs-005 (17 cases) pass.
- Consumer root: coherent separate clone of ~/.local/state/ledgislate/swift-outlining at sequence 1366; original live root untouched. Before (predecessor fad51cc full verify): exit 1, 1,339 problems (1 missing manifest, 41 missing case projections, 1,297 missing-object findings over 109 distinct payloads). accept-loss --confirm-history-loss --request-id 32.07-consumer-1366-all-missing-payloads exit 0 in 2,323.9 s, published 1367 once: history start 586 / lost 1-585, 41 closed_finalized cases, 109 missing payloads with exact needs (incl. one 149-byte payload used by a current open case, per owner clarification), 1,103 retained capture identities. Exact retry exit 0 in 0.37 s, replayed=true, root pointer unchanged. After: full verify --progress (no --recent limit) exit 0 in 1,841.6 s, ok=true, 0 problems, 41 acknowledged projections, 109 declared-absent payloads over 782 generations; diagnose --recent 0 exit 0, attention=false; final-runtime verify --recent 0 exit 0, 0 problems. Invariants: exactly the 41 receipt cases removed, surviving projection digests, policies and prior head manifest unchanged; public evidence inspection for the open case identical before/after (open/revision 3, availability=missing, content.available=false, ready=false). Negative control: predecessor fad51cc verify --recent 0 on the same acknowledged clone exit 1, 1,298 problems. Stored: qual_190b62271f56132b892ff63560bbc0e2 / cap_6dd4102e47706806492a2bff2c36e703 / sha256:656b781baf656944e5091fa5a9fbf02cf2cb8e9d132803e2b74fc2b84d1e8bdb (passed); original before/superseded failed attempt qual_635f98265f85137fe39918236481b3d1.

Limitations: consumer accept-loss/full-verify/diagnose ran on frozen candidate-005 runtime; the final runtime (45d7bec2…) differs only by releasing dead current-case locals (other 152 runtime files byte-identical, integrity AST identical modulo del statements), and its own verify --recent 0 passed on the clone. The lost prefix is acknowledged, not verified. No platform release row or exact-artifact qualification was run or claimed. Moving roots out of temporary directories is separate work.
<!-- /task-completion: 32.07 cycle=3bf93e7621a24b779fc1e58fd68e90f5 ce8f3653e71c045d3d19b040d7c3ce8ec9e310d843ad6c764d21caf0cf81b823 -->

<a id="todo-32-08"></a>
## 32.08 — Warn when a state root is inside an automatically cleaned temporary directory

### Completion recorded 2026-10-31T01:03:39+00:00

Canonical task: [32.08](TASKS.md#todo-32-08). Recorded at HEAD `35f56c04c020d59ef128249edc4a505bd012498d`.

<!-- task-completion: 32.08 cycle=11aac4012fb049c8b591b290a2186347 bab56bbd8cae6d61bff64b4333d0d035c49897587a7c755f0bc7bd6e27229463 -->
32.08 — Warn when a state root is inside an automatically cleaned temporary directory.

Implementation: new src/ledgislate/cli/locations.py (temporary_root) resolves symbolic links, then matches the root against /tmp, /private/tmp, /var/tmp, /private/var/tmp, $TMPDIR and tempfile.gettempdir() (deepest match wins; TMPDIR=/ ignored). init, status, verify and diagnose add a result field temporary_root: null for a root elsewhere, otherwise path, directory, kind (system/per_user/platform), cleaning (macOS tmp_cleaner or dirhelper; systemd-tmpfiles or distribution defaults on Linux), suggested ~/.local/state/ledgislate/<name>, allowed, opt_out and warning. Human mode writes the warning once to stderr. Outcomes, exit statuses and root files are unchanged; nothing is refused, moved or deleted. LEDGISLATE_ALLOW_TEMPORARY_ROOT=1 is recorded in the field (allowed=true, opt_out set, warning null) and silences stderr.
Decision (doc/state-files.md): the field lives inside result, outside the frozen schema-1 envelope keys, and --json stderr stays empty, so existing tests keep their exact envelopes without any change or opt-out. Docs: doc/state-files.md (Temporary directories), doc/operations.md (State root location), doc/cli.md, doc/testing.md, README demo note.

Checks actually run (CPython 3.11.17 on macOS via tools/run_checks.py; raw output in /Users/nate/.local/state/ledgislate-task-runs/32.08-temporary-roots-20261031):
- focused-004: 301 tests in 26 modules, 300 passed, 1 failed; inputs and tracker unchanged. Modules: test_temporary_roots (10 new tests: real roots under /tmp, /private/tmp, /var/tmp, $TMPDIR and the platform dir; Linux wording on real /tmp and /var/tmp roots; symlink alias both ways; negatives; opt-out; real init/verify/diagnose processes in JSON and human mode with and without opt-out and unchanged files; in-process status; failing verify keeps exit 1), cli_envelopes, cli_input, bootstrap, cli_inspection, cli_recording, cli_workspace, storage_integrity, storage_repair, missing_lock, loss_acknowledgement, api_v1, scripting_equivalence, handoff, end_to_end_workflows, hostile_inputs, storage_backups, lock_recreation, automatic_maintenance, budget_reporting, integrity_gate, check_reporting, documentation_audit, architecture_links/cli/imports. The one failure is the SIGINT subtest of test_cli_envelopes.Processes.test_signals_exit_with_signal_derived_status: the nohup launch ignores SIGINT, so the fake ledger returned None. Stored as failed: qual_9f4fef85733ff83e316696f4d859c431 / cap_e95213e79d87df0df212891e0b59bf2a.
- signals-005 (foreground, same inputs): test_cli_envelopes.Processes and the integrated G08.1 test_cli_gate, 3/3 passed. Stored: qual_7b1300aa4cf83a5caf7a0998aea314e6 / cap_7c99015ef36961eefc03cfc7ebe530b3.
- All 1,191 input files of both runs were rechecked against the working tree before completion; only task-state.json differs (progress note), and no source, test or doc file changed.
- Negative control: predecessor 35f56c0 init/verify/diagnose on a real /private/tmp root exit 0 with empty stderr and no temporary_root field; the candidate warns and reports it (predecessor/negative.log).
- tools/check_architecture.py, tools/validate_bundle.py, git diff --check and queuetie check --strict-evidence --generated pass.
- Earlier attempts focused-001, focused-002 and docs-001 failed because of my own input selection, a mid-run tracker note and the same nohup SIGINT artifact. They are kept and do not count as passes.

Limitations: macOS host only. The Linux cleaning description is checked by selecting system="linux" on real /tmp and /var/tmp roots, with no Linux host run (Linux VMs need owner permission). No platform or release qualification is claimed. On macOS, /var/tmp is described only as possibly cleaned, because tmp_cleaner's configuration covers /tmp.
<!-- /task-completion: 32.08 cycle=11aac4012fb049c8b591b290a2186347 bab56bbd8cae6d61bff64b4333d0d035c49897587a7c755f0bc7bd6e27229463 -->
