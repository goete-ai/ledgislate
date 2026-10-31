# CLI: bootstrap and ledger commands

**Status:** the installed `ledgislate` command and `python -m ledgislate` share
one bootstrap dispatcher. The development tracker remains the separate Queuetie
checkout, invoked through `../queuetie/queuetie --root .`.

## Implemented bootstrap

`--help` (also `-h`, `help`, or no arguments), `--version` (also `version`), and
`capabilities` work without any workspace or repository. `--json` before or after
`version`/`capabilities` emits a schema-1 envelope with `command`, `ok`, `result`
and `error`. Version results contain `version`; capability results also contain
`capabilities`: `help`, `version` and `capabilities` from the bootstrap
dispatcher alone, followed by every ledger command when the installed
`ledgislate` (the `ledgislate.wiring` composition root) serves the request.
Help is text-only. Success returns exit 0; invalid arguments and unimplemented
commands return exit 2 with empty stdout and an error on stderr. With `--json`,
errors use the same envelope and a typed `invalid_request` or
`unsupported_capability` code. Option abbreviations are rejected.

No bootstrap command reads project configuration, discovers workspaces, loads
project/plugin code, invokes Git or other processes, writes application files, or
accesses the network. Ordinary interpreter imports are still necessary; use Python
`-B` or `PYTHONDONTWRITEBYTECODE=1` to suppress interpreter bytecode-cache writes.
Without the composition root, requesting `init`, `status`, `check`, `apply`,
`run`, or another ledger or future command fails explicitly, including when
combined with `--help`.

## Implemented ledger commands

Task 08.01 adds the first ledger commands, wired through the `ledgislate.wiring`
composition root ([D06](decisions.md)); `cli.main` without a ledger still serves
only the bootstrap commands. The console script and `python -m ledgislate`
advertise them in `capabilities` and help.

- `init --state-root PATH [--source-root DIR]... [--allow-inside-source --exclude REL]`
  creates a private state root; a root inside a source root is refused unless
  explicitly allowed and excluded.
- `begin --profile NAME (--repository PATH [--index FILE] | --context none:NAME
  --path DIR --include REL...) [--catalogue FILE] [--qualification ID]
  [--no-select] [--request-id ID]` captures the staged candidate (or a file-set
  snapshot for a non-Git context), registers the repository and worktree,
  freezes the profile's policy from `--catalogue` or the state root's
  `GATES.md`, computes gate projections with the state root's
  `ledgislate.toml`, and opens (and by default selects) a case.
- `select --qualification ID (--repository PATH | --context none:NAME)` makes an
  open case current in its own context.
- `cases [--repository PATH | --context none:NAME] [--archived]` lists cases.

The state root comes from `--state-root`, otherwise `LEDGISLATE_STATE_ROOT`;
there is no discovery or default, and relative paths are refused. A context
comes from an explicit `--repository` or `--context`, never the current
directory, so scripts can run from anywhere with explicit IDs. Mutations take
`--request-id` or report a generated one; repeating a request returns the same
result, and repeating it with different content (for example a changed index)
conflicts. Nothing creates commits, fetches, or writes into the source tree.
`--json` emits the schema-1 envelope; invalid input and conflicts exit 2 and
storage or integrity failures exit 3, each with a typed error. A command name
combined with bootstrap flags (`--help init`) is invalid rather than ignored.

Task 08.02 adds recording, checking and refresh. Each names a case with
`--qualification ID`, or uses the current case of an explicit `--repository` or
`--context`.

- `attempt start --gate G [--environment K=V]...` issues a ticket bound to the
  gate's current epoch and inputs; `attempt finish --ticket T --outcome O`
  records that attempt's outcome.
- `record --gate G --outcome passed|failed|interrupted|not_run` issues a ticket
  and records in one transaction; `done --gate G` is the same with `passed`,
  through the same validator.
- Evidence: `--message TEXT`, `--file ABS`, `--directory ABS` (repeatable) are
  captured as owned evidence. Provenance is a manual assertion by `--actor`
  unless `--import-run R [--import-candidate C --import-epoch E]` records an
  import; nothing on the command line can claim a captured execution.
- `check` prints the readiness assessment for every gate and exits 0 when
  ready, 1 when not ready; malformed input stays exit 2. Current evidence
  availability is inspected for each result.
- `refresh` captures the current candidate (staged for repository cases, the
  file set for non-Git cases) and reevaluates applicability through declared
  inputs; it never reruns checks. Unclassified changes are reported as unknown
  inputs.

Task 08.03 adds analysis commands:

- `reset (--gate G... | --all) --reason TEXT [--dry-run]` previews or applies a
  reset. The result lists each target with its old and new epoch, the
  selections and decisions cleared, every consuming gate made stale with its
  consumes path, and the case's `expected_revision` and `expected_policy`.
  Passing those back with `--expect-revision` and `--expect-policy` makes the
  application refuse if anything changed since the reviewed preview, so a stale
  `--all` preview can neither include nor omit work silently. The command uses
  the same domain transitions as the API.
- `impact` captures the current candidate and explains each gate (`retained`,
  `stale`, `unknown`, `missing`) with changed inputs, without recording
  anything. After a reset `check` reports the gate `missing`; a gate whose
  inputs changed is `stale`.
- `rules test --cases FILE` runs JSON before/after inventory fixtures against
  the state root's input policy and exits 1 listing every mismatch.

Task 08.04 adds read-only inspection. Each view assesses readiness over the
whole case before any filter or page is applied, so paging never changes it,
and each reports `total`, `matched` and `displayed` counts.

- `status [--gate G]... [--not-ready]` lists every gate with its applicability,
  outcome, what satisfies it, its selected result, the result currently
  `clearing` it (if any), its reason codes and a `why` sentence for each.
- `history [--kind K]... [--gate G]... [--offset N] [--limit N]` pages
  through recorded events (default 50, at most 1000). A result shows
  `clearance: current` only while it clears its gate now; a pass from before a
  reset, or one whose evidence was withdrawn, stays visible as `historical`.
  Since 31.03 a case stored as history entries reads only the events a page
  shows (`"read": "page"`); a `--gate` filter, which must look at every
  event to count matches, decodes the whole case (`"read": "whole case"`),
  as does every listing of a schema-1 case. `evidence` pages the same way,
  except with `--gate`, `--availability` or `--capture`.
- `evidence [--gate G]... [--availability A]... [--capture C]` lists each
  capture with the result and gate it supports, its recorded and current
  availability (`owned_original`, `withdrawn` with the reason,
  `deleted_by_policy`, `missing`, `corrupt`, ...) and detail; a damaged record
  is reported as such rather than failing the view. With `--capture` it also
  pages through a directory's entries, giving each path as escaped text and as
  exact `path_hex`.
- `action uses --action ID` finds the cases and exact results one action used.
  It matches the whole identity only: no prefix, case folding or pattern.

Human output replaces every nonprintable character, including escape and CSI
controls, bidirectional and other format characters, line separators and the
surrogates that stand for undecodable bytes, with a visible `\u{XXXX}` form;
error messages on stderr are escaped the same way. JSON output is ASCII. A
damaged case record makes these views fail with `integrity_failure` (exit 3).

Task 22.01 adds gate [weight reports](gate-weights.md) to `status`, including
authored/measured/unknown labels, durations in milliseconds, exact captured-run
provenance and exclusions. `--weight-environment ID` selects one reported
environment cohort and requires exactly one `--gate`. Status and its filters
remain read-only and do not affect readiness or gate selection. Since 31.09
excluded runs are counted (`excluded_count`, `excluded_reasons`), and
`--excluded-runs` lists them all.

Task 22.02 adds top-level `weight_limit` diagnostics for the entire required
population, independent of those display filters. Equality meets the inclusive
per-instance ceiling; unknown and excessive weights are named explicitly.
`policy refresh --dry-run` reports the target limit and any relaxation. Applying
refresh rechecks current weights inside the transaction and refuses unsupported
targets; exact scope decisions remain required for explicit required-gate removal
or limit relaxation. See [maximum-weight policies](weight-limits.md).

Task 22.03 adds the same `weight_limit` report and `latest_executions` rows to
`run`, `import-report`, `result evaluate`, `result select` and `check`, beside
`status`. They are derived for each response and never stored in a receipt, so
an exact retry shows its original receipt beside the current report. When the
status is `exceeded`, human mode writes one escaped
`ledgislate: warning: weight_limit_exceeded: ...` line to stderr after stdout.
`--json` keeps the diagnostic in the result and leaves successful stderr empty.
The advisory changes no exit status, readiness or selection. A failed stderr
write is ignored and nothing reruns. See
[overruns in command responses](weight-limits.md#overruns-in-command-responses-task-2203).

Task 12.02 adds `git commit [--qualification Q] --repository ABS [--index ABS]
[--action ID] [--request-id ID] [--ttl S] -- GIT-COMMIT-ARGS`. It prepares the
action for exactly those arguments, then runs the real Git once with no ledger
lock held. Git's stdout and stderr both go to stderr; stdout carries only the
receipt. Then it observes and finalizes the commit, or records a verified
abort. Exit 1 (`not_finalized`) covers aborted, unqualified, unresolved and
pending outcomes. An exact retry never reruns Git. See
[wrapped commit](commit-wrapper.md).

Task 13.01 adds branch and integration cases (`begin --branch REF`, or
`--integrate SOURCE --into DESTINATION [--mode M] [--strategy-option X]
[--merge-base COMMIT]`) and
`link --qualification Q --from SOURCE --gate G` for explicitly linking a
source case's current pass. See
[branch and integration cases](integration-candidates.md#branch-and-integration-cases-1301).

Task 13.03 adds `git merge [--message T] [--no-commit] | --continue --action A |
--abort --action A` for `git.merge` integration cases and `refresh --resolution`.
A stopped merge is `handed_off` (exit 1, `not_finalized`). Task 13.04 maps
fast-forward and squash integrations to `git.fast_forward` and `git.squash`
actions and records up-to-date merges as `no_action`. Task 13.05 adds
`action observe --imported-from SOURCE [--ref REF]` for outcomes performed
elsewhere and makes `impact` compare context values. See the
[wrapped merge](merge-wrapper.md).

Task 14.01 adds `hooks install|uninstall|status` with an explicit `--scope` and
ownership records in the state root; see
[installing and removing owned hooks](hooks.md#installing-and-removing-owned-hooks-1401).
Task 14.02 makes the installed `pre-commit` forwarder check the effective
candidate when the environment names an action or case; see
[pre-commit candidate checks](hooks.md#pre-commit-candidate-checks-1402).
Task 14.03 adds post-commit accounting and `hooks spool|replay|discard` for
its durable recovery spool; see
[post-commit observation](hooks.md#post-commit-observation-and-recovery-spools-1403).
Task 14.04 adds `pre-merge-commit` and `post-merge` accounting with
mode-specific semantics, and coverage in `hooks status`; see
[merge hooks](hooks.md#merge-hooks-with-mode-specific-semantics-1404).
Task 14.05 adds token-scoped `reference-transaction` verification; see
[reference-transaction verification](hooks.md#reference-transaction-verification-1405).
Task 15.02 adds `rewrite import --repository PATH (--post-rewrite amend|rebase |
--file PATH) [--request-id ID]`. It records Git's post-rewrite input from
standard input, or a versioned explicit mapping file, as lineage only; see
[importing mappings](lineage.md#importing-native-and-explicit-mappings-1502).
Task 14.06 adds owned `post-checkout` (label and tip hints) and `post-rewrite`
(spooled lineage imports) forwarders. `hooks replay` also imports pending
rewrite entries, and `hooks discard` also removes refused ones; see
[checkout and rewrite observations](hooks.md#checkout-and-rewrite-observations-1406).
Task 15.03 adds `rewrite reuse` (per-gate reuse across a recorded rewrite,
decided by exact input projections) and `rewrite suggest` (patch-id hints
only); see
[reevaluating results](lineage.md#reevaluating-results-across-rewritten-objects-1503).
Task 15.04 adds `rewrite lineage` (forward and backward views with current
labels) and `rewrite reconcile [--apply]` (retained records, object checks and
reflog hints); see
[reconciliation and lineage views](lineage.md#reconciliation-and-lineage-views-1504).
Task 16.02 adds `retention holds [--at TIME]` (a read-only, generation-bound
proposal of live references, holds and retention-eligible objects) and
`retention pin|unpin`; see
[live references and holds](retention.md#live-references-and-holds-1602).
Task 16.03 adds `retention pack --object DIGEST...` (verified lossless packing)
and `retention recover-packs`; see
[lossless packing](retention.md#lossless-packing-1603).
Task 16.04 adds `retention derive` (explicit, recomputation-verified lossy
derivatives that never count as original evidence); see
[explicit lossy derivatives](retention.md#explicit-lossy-derivatives-1604).
Task 16.05 adds `retention delete` (tombstones before reclamation, shared
objects kept) and the separate, explicit `retention purge-metadata`; see
[payload deletion](retention.md#payload-deletion-and-metadata-purge-1605).
Task 17.04 adds `backup --output DIR` (a coherent, verified backup of one
generation), `restore --backup DIR` (into a new `--state-root`; refuses live
copies and damaged backups, and cancels stale preparations) and
`rebind --repository PATH [--relocate ID]` (explicit workspace rebinding). See
[backups](storage-and-recovery.md#backups-restore-and-rebinding-1704).
Task 17.03 adds `export` (a portable archive with declared scope and an
integrity inventory; `--metadata-only` states every payload it leaves out) and
`import`. Import validates everything first, keeps imported cases read-only
and unselected, and attaches one to a local worktree only with `--attach`. See
[portable export and import](storage-and-recovery.md#portable-export-and-import-1703).
Task 17.02 adds the read-only `diagnose` (exit 1, outcome `attention_needed`,
when anything needs attention), `recover` (recognized interrupted
publications, packs and, with `--reclaim-staging`, abandoned staging) and
`rebuild` (republishes the projections records derive; a lost projection needs
`--restore-earlier CASE --accept-loss`). See
[diagnosis, recovery and rebuild](storage-and-recovery.md#diagnosis-recovery-and-rebuild-1702).
Task 32.08 adds a `temporary_root` field to the results of `init`, `status`,
`verify` and `diagnose`: `null`, or the resolved root inside an automatically
cleaned temporary directory with the cleaning that applies and a suggested
location. Human mode also warns on standard error; outcomes and exit statuses
are unchanged. `LEDGISLATE_ALLOW_TEMPORARY_ROOT=1` records an opt-out and
silences the warning. See
[temporary directories](state-files.md#temporary-directories-3208).
Task 32.07 adds `accept-loss --dry-run [--progress]` and
`accept-loss --confirm-history-loss [--plan-digest DIGEST] [--request-id ID]`.
It records exact unrecoverable missing history, finished cases and payloads,
and refuses altered files or missing open-case projections. Missing payloads
can be acknowledged even when open cases use them; their evidence remains
unavailable. A dry-run digest detects changed
losses or root state; exact retries replay one receipt. See
[loss acknowledgement](storage-and-recovery.md#explicit-acknowledgement-of-unrecoverable-losses-3207).
Task 31.02 adds `migrate-cases [--request-id ID]`, which upgrades the root to
storage format 2 and moves its cases to history entries as one repeatable,
oracle-checked publication ([migrating cases](storage-versions.md#migrating-cases-3102)).

Task 17.01 adds `verify [--payloads]`, a read-only structural integrity check
that also reads every retained payload with `--payloads`. It exits 1 with
outcome `integrity_problems` when anything does not hold. It is never test
execution evidence. Since 32.04, `verify` and `diagnose` accept two options.
`--recent N` checks projections and cases of the head and N earlier
generations only. `--progress` writes one JSON line per step on standard
error and leaves standard output unchanged. See
[integrity checking](storage-and-recovery.md#integrity-checking-1701).
Large inspections may need temporary disk space for bounded metadata indexes;
they leave the state root unchanged and refuse if that space is unavailable.
Task 16.06 adds `maintenance plan [--at TIME]` (read-only) and
`maintenance apply --plan FILE [--request-id ID]`. Apply revalidates every step
under the collection guard and the writer lock, and an exact retry resumes an
interrupted apply. See
[maintenance plan and apply](retention.md#maintenance-plan-and-apply-1606).

Task 23.01 adds `evidence withdraw --capture ID --reason TEXT (--dry-run |
--expect-preview FINGERPRINT | --expect-revision QUALIFICATION=REVISION...)
[--request-id ID]`. `--dry-run` lists every affected case with the results and
selections that lose support, `newly_not_ready` gates, `ready_before` and
`ready_after`, historical action uses of finalized cases, the `fingerprint`
and `expected_revisions`. Applying needs one of those back and refuses with
`conflict` if anything changed; it never deletes bytes. See
[explicit withdrawal](evidence.md#explicit-withdrawal-2301).

Task 23.02 makes `begin --successor-of QUAL` adopt the predecessor's current
selections whose inputs still match. The response's `adoption` lists each gate
as `adopted`, `stale` or `missing` with the reason. `--no-adopt` opts out, and
`--predecessor-policy` freezes the predecessor's revision so a later
`policy refresh` reconciles a newer catalogue. `status` reports each gate's
`adopted_from` and `history` an `adoption` event; see
[carrying results forward](cases.md#carrying-results-forward-2302).

Task 23.03 lets a state root follow a repository-tracked catalogue
(`[catalogue] tracked = "GATES.md"`). `begin` freezes it from the captured
candidate, and `status` and `check` report `tracked_catalogue` (`current`,
`presentation`, `pending` with the exact changes, `missing`, ...). `policy
refresh` without `--catalogue` applies it. See
[repository-tracked catalogue](configuration.md#repository-tracked-catalogue-2303).

Task 26.01 does the same for input rules (`[rules] tracked = "..."`). `begin`
reports the frozen `rules`, and `status` and `check` report `tracked_rules`.
`policy refresh` applies a rules change, reports it under `rules` in its dry
run, and needs `--accept-narrowing` for each rule narrowing.
`rules test --rules FILE` tests a rules file. See
[repository-tracked input rules](configuration.md#repository-tracked-input-rules-2601).

Task 27.01 adds `--max-bytes N` to `record`, `done`, `attempt finish`, `stage`
and `import-report`, overriding `[evidence] max_capture_bytes` under the
operator's `capture_ceiling`. `--message -` streams standard input instead of
buffering it, and `status` reports `capture_limit` when `[evidence]` is set. See
[configurable limits](evidence-capture.md#configurable-limits-2701).

Task 27.06 adds `close (--qualification ID | --context ...) --reason TEXT
[--accept-failure GATE]... [--request-id ID]`. It closes an open case without
an action and records `closed_at`, from which retention ages its evidence.
Failed required gates are reported as `unresolved` unless accepted by name.
Captures made by `record`, `done`, `attempt finish` and `stage --request-id`
now take IDs derived from the request ID. A retried request reuses the captures
of its earlier attempt, even one that died before publishing, and evidence
that differs under the same request ID conflicts. See
[run evidence](run-evidence.md).

Task 25.02 adds `maintenance runs`, which lists automatic budget maintenance
runs and interrupted applies; see
[automatic maintenance](retention.md#automatic-budget-maintenance-2502).

Task 08.06 adds input conveniences that never prompt:

- `--message -` (on `record`, `done` and `attempt finish`) and
  `rules test --cases -` read standard input. Only one argument per command
  may be `-`; a second one is refused before anything is read. Standard input
  that is a terminal, closed, or not UTF-8 text is refused rather than waited
  on. A literal `-` is read nowhere else: `--file` and `--directory` take
  absolute paths, so a file named `-` is given as `/its/folder/-`.
- `--edit` opens `--editor CMD`, else `VISUAL`, else `EDITOR`, on a draft
  under the state root's `drafts/` folder named after the request ID. An
  editor runs only when `--edit` is given. Text is captured before any lock
  is taken. The draft is removed once the message is published, and kept, with
  its path in the error, when the editor fails, the message is empty or
  publication conflicts. Repeating the same request reopens it. Like Git, the
  editor command is shell-split, so quote paths containing spaces.
- `completion bash|zsh|fish` prints a completion script built from static
  command metadata (a test keeps it equal to each parser). It never reads a
  state root or configuration and never uses the ledger, so missing or damaged
  state cannot be initialized or repaired by it. Path options fall back to the
  shell's own file completion and quoting. zsh uses its bash-completion layer.
  `--help` and `completion` import no storage, adapter or runner modules.

## Command families

Every command below is implemented. `ledgislate capabilities --json` lists the
installed surface, and `tests/test_documentation_audit.py` checks that every
command, subcommand and option the documentation shows exists.

| Command | Responsibility |
|---|---|
| `init` | Explicitly create/register local external state. |
| `begin` | Open a case with profile and captured candidate. |
| `status` / `history` / `evidence` / `cases` | Inspect cases, gates, history and evidence without mutation. |
| `evidence withdraw` | Preview or apply the permanent withdrawal of one capture, with a reason. |
| `attempt start/finish/show` | Bind and record an explicit run/effort with its original epoch. |
| `record` / `done` | Record an outcome; `done` is only a passed-result convenience on the same validator. |
| `check` | Evaluate current readiness at a stated scope; never run tests implicitly. |
| `refresh` | Capture and publish a successor candidate and applicability decisions. |
| `impact` | Explain differences and affected/retained/unknown gates. |
| `reset` | Explicitly reset named/all gate instances with a reason. |
| `rules test` | Validate input-rule expectations on supplied inventories. |
| `stage` | Explicitly stage evidence and return immutable handles. |
| `run` / `import-report` / `result evaluate|select` | Execute an explicit check command with recorded inputs (Linux), or import and evaluate a report. |
| `apply` | Preview/apply one versioned declarative batch. |
| `action prepare/verify/observe/finalize/reconcile` | Perform the local/external handoff with exact identities. |
| `git commit/merge` | Optional adapters around actual Git invocations. |
| `hooks install/uninstall/status/spool/replay/discard` | Explicit cooperative integration and ownership-safe removal. |
| `rewrite import/reuse/suggest/lineage/reconcile` | Record provided lineage mappings, never automatic passing results. |
| `retention ...` / `maintenance plan/apply/runs` | Explicit staged compaction and deletion; opt-in automatic budget runs. |
| `verify` / `diagnose` / `recover` / `rebuild` | Integrity checking, read-only diagnosis and explicit recognized recovery. |
| `migrate-cases` | Move a root to storage format 2 (case history entries). |
| `export` / `import` / `backup` / `restore` / `rebind` | Explicit local interchange and preservation. |

Global options include explicit `--state-root`, repository/worktree selection,
`--qualification`, `--json` and request identity where applicable. Resolve ambient
conveniences only when unambiguous. Scripts should name case and candidate/ticket.
No omitted argument launches an editor or interactive prompt unexpectedly.

## Machine streams and exits

Task 08.05 freezes the schema-1 envelope. With `--json` every invocation writes
exactly one line: successes to stdout, failures to stderr with empty stdout.

| Field | Meaning |
|---|---|
| `schema` | `1`. A change to any field or exit below needs a new schema. |
| `command` | The command identifier: `init`, `begin`, `select`, `cases`, `attempt.start`, `attempt.finish`, `record`, `done`, `check`, `refresh`, `reset`, `impact`, `rules.test`, `status`, `history`, `evidence`, `evidence.withdraw`, `action.prepare`, `action.verify`, `action.cancel`, `action.observe`, `action.finalize`, `action.diagnose`, `action.reconcile`, `action.uses`, `apply`, `request.resolve`, `stage`, `policy.refresh`, `completion`, or a bootstrap command. |
| `ok` | `true` when the command produced its result, including a negative one. |
| `outcome` | `succeeded`, `not_ready` (`check`), `mismatch` (`rules.test`), `invalid` (`action.verify`) or `failed`. |
| `result` | The command's result object, or `null` on failure. After an output failure it holds the result that could not be written. |
| `error` | `null`, or `{code, message}`; scripts branch on `code` only. |
| `publication` | `null` for reads. For a mutation: `state` (`published`, or `replayed` for an already-applied request ID), `request_id`, `generation` and `sequence`. `unknown` means a write was in flight when the command stopped. |

| Exit | Meaning | Error codes |
|---|---|---|
| 0 | succeeded | |
| 1 | negative answer: not ready, rule mismatches, an unusable preparation | |
| 2 | the request cannot be applied as given | `invalid_request`, `conflict`, `not_ready` (preparing an action), `unsupported_capability` |
| 3 | the state or the program failed | `storage_failure`, `integrity_failure`, `pending_recovery`, `internal_error` |
| 4 | standard output failed after the command completed | `output_failed` |
| 128+N | interrupted by signal N (130 for SIGINT, 143 for SIGTERM) | `interrupted` |

Arguments are parsed before the state root, Git or any file is touched, so
usage errors never depend on discovery. Git output is captured by the adapter
and never reaches either stream. An unexpected defect is reported as
`internal_error` rather than a traceback.

A mutation is published before its output is written, so a closed pipe or a
failed flush cannot undo it, and nothing is retried automatically. The error
envelope (or, in human mode, the stderr line `(request ID: published)`) names
the request ID, including a generated one; repeating that request ID returns
the stored receipt with `publication.state` `replayed` and records nothing
new. A request ID is bound to the request's content, including the digests of
its evidence, so repeating it with a different message or report is a
`conflict`. When another operation's publication was left pending, mutations
fail with `pending_recovery` until explicit recovery runs.

## Text, files and safety

A literal `-` is stdin only in documented file-input positions. Reject competing
stdin consumers before reading. Acquire text outside locks and preserve exact
captured UTF-8 bytes subject to explicit validation. File/directory evidence uses
owned capture by default; external references require an explicit flag.

Preview must enumerate exact IDs and derived effects. For all-gate reset, bind
population revision. No glob or status filter implicitly authorizes a mutation.
Metadata-only completion works offline and cannot initialize state, load runners
or repair corruption. Human output escapes control characters and undecodable
path bytes.

See [workflows](workflows.md), [API](api.md), [scripting](scripting.md) and
[operations](operations.md).


## Explicit captured execution

The delivered `run`, `import-report`, `attempt show`, `result evaluate` and
`result select` commands are documented in [captured execution workflows](execution-workflows.md).
`attempt start --report-plan` freezes the independent expected inventory. These
commands share the domain/publication path with `api.v1`; process observation,
policy evaluation and passing-result selection are distinct records. None is
implicitly invoked by inspection or a hook.
