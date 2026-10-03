# CLI: implemented bootstrap and proposed ledger operations

**Status:** the installed `ledgislate` command and `python -m ledgislate` share
one bootstrap dispatcher. The development tracker remains the separate Queuetie
checkout, invoked through `../queuetie/queuetie --root .`.

## Implemented bootstrap

`--help` (also `-h`, `help`, or no arguments), `--version` (also `version`), and
`capabilities` work without any workspace or repository. `--json` before or after
`version`/`capabilities` emits a schema-1 envelope with `command`, `ok`, `result`
and `error`. Version results contain `version`; capability results also contain
`capabilities`, currently exactly `help`, `version`, and `capabilities`.
Help is text-only. Success returns exit 0; invalid arguments and unimplemented
commands return exit 2 with empty stdout and an error on stderr. With `--json`,
errors use the same envelope and a typed `invalid_request` or
`unsupported_capability` code. Option abbreviations are rejected.

No bootstrap command reads project configuration, discovers workspaces, loads
project/plugin code, invokes Git or other processes, writes application files, or
accesses the network. Ordinary interpreter imports are still necessary; use Python
`-B` or `PYTHONDONTWRITEBYTECODE=1` to suppress interpreter bytecode-cache writes.
Requesting `init`, `status`, `check`, `apply`, `run`, or another future command
fails explicitly, including when combined with `--help`.

## Proposed core command families

| Command | Responsibility |
|---|---|
| `init` | Explicitly create/register local external state. |
| `begin` | Open a case with profile and captured candidate. |
| `status` | Inspect current cases/gates, explanations or history without mutation. |
| `attempt start/finish` | Bind and record an explicit run/effort with its original epoch. |
| `record` / `done` | Record an outcome; `done` is only a passed-result convenience on the same validator. |
| `check` | Evaluate current readiness/integrity at a stated scope; never run tests implicitly. |
| `refresh` | Capture and publish a successor candidate and applicability decisions. |
| `impact` | Explain differences and affected/retained/unknown gates. |
| `reset` | Explicitly reset named/all gate instances with a reason. |
| `rules test` | Validate input-rule expectations on supplied inventories. |
| `capture` | Explicitly stage evidence and return immutable handles. |
| `run` | Optionally execute an explicit check command with recorded inputs. |
| `apply` | Preview/apply one versioned declarative batch. |
| `action prepare/observe/finalize` | Perform the local/external handoff with exact identities. |
| `git commit/merge` | Optional adapters around actual Git invocations. |
| `hooks install/remove/status` | Explicit cooperative integration and ownership-safe removal. |
| `rewrite import` | Record provided lineage mappings, not automatic passing results. |
| `maintenance plan/apply` | Explicit staged compaction/deletion. |
| `diagnose/reconcile` | Read-only diagnosis versus explicit recognized recovery. |
| `export/import/backup` | Explicit local interchange and preservation. |

Global options include explicit `--state-root`, repository/worktree selection,
`--qualification`, `--json` and request identity where applicable. Resolve ambient
conveniences only when unambiguous. Scripts should name case and candidate/ticket.
No omitted argument launches an editor or interactive prompt unexpectedly.

## Machine streams and exits

Proposed envelope fields are `schema`, `command`, `ok`, `result` and `error`, with
one trailing newline. Successful results go to stdout. Expected error envelopes
go to stderr with empty stdout; runner/Git chatter is separately captured or routed
outside JSON channels. A readiness check that executes normally but is not ready
returns a structured result on stdout with exit 1. Usage/invalid-data/conflict
errors return exit 2; internal/storage/pending-recovery failures use exit 3, with
structured publication state. Interruptions use a documented signal-derived exit.

These mappings must be frozen and tested together before public release. A broken
output pipe does not undo a successful mutation and must not cause automatic
replay. Exact retry returns its prior receipt. An action with external success and
pending ledger accounting exposes both outcomes even with a nonzero exit.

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
