# CLI sequence gate

G08.1 accepts the integration of tasks 08.01–08.06 through
`tests/test_cli_gate.py`. Each scenario runs as real processes from a working
directory outside both the repository and the state root, once per entry
point: the source tree, and, when `LEDGISLATE_INSTALLED_PYTHON` names an
environment where the built wheel is installed, `python -I -m ledgislate` and
the `ledgislate` console script from that environment, with no source path.

The workflow creates a state root, opens a case on a staged Git candidate, and
reports it not ready (exit 1). It then records evidence through each input
path:

- a unit pass with a file;
- an integration failure read from standard input;
- a ticketed integration attempt finished with a report directory;
- a review message.

After that the case is ready. `check`, `status`, `history` and `evidence`
print the same facts in human and JSON form.

An integration-only edit is explained by `impact`: unit is retained, and
integration and the diff review are stale. `refresh` records the edit, and
`status` explains why integration is stale. Rerunning integration and redoing
the review make the case ready again.

An all-gate reset is previewed, then applied with the expected revision and
policy, and a retry replays it. Afterwards every recorded pass appears in
history as `historical` and no gate is satisfied. Completion prints a script
without touching state. The repository's HEAD, index and files are exactly as
the user left them, so nothing was committed, run or written there.

Each typed failure family is produced through the public boundary:

| Family | How it is produced | Exit |
|---|---|---|
| `invalid_request` | an out-of-range `--limit` | 2 |
| `conflict` | reusing a request ID with different evidence | 2 |
| `unsupported_capability` | an unimplemented command | 2 |
| `not_ready` | `check` on a case that is not ready (an outcome, not an error) | 1 |
| `output_failed` | a mutation whose stdout reader is closed; a retry replays it | 4 |
| `interrupted` | SIGINT or SIGTERM delivered while the command is blocked reading stdin | 130 / 143 |
| `pending_recovery` | a copy of the state root with a publication interrupted at a real checkpoint | 3 |
| `integrity_failure` | a copy of the state root with damaged case projections | 3 |
| `storage_failure` | a state root that does not exist, which stays uncreated | 3 |

A copy of the state root whose lock files were removed still records a
result (32.03): the writer lock is the root directory.

`internal_error` cannot be produced through a correct public boundary. Its
envelope is covered by the focused 08.05 test, which injects a defect into the
ledger.
