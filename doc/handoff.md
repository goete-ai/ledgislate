# Operational handoff (20.04)

This is the operator's path through a working installation. Each section
gives the exact commands and links to the contract that explains them. The
state root is named by `--state-root` or `LEDGISLATE_STATE_ROOT`. There is no
discovery or default, and the root belongs outside the repository on a local
filesystem.

## Install a pinned release (32.05)

The runtime needs Python 3.11 or later and nothing outside the standard
library. Use an immutable annotated version tag, such as `v0.1.1`, and the
wheel produced from that tag by the [release build](release-build.md).
The `stable` branch names a verified tagged commit; consumers pin the tag,
since `stable` can advance. Record the tag, peeled commit and wheel checksum
alongside the consumer's workflow.

Install that wheel offline into a version-specific virtual environment outside
the development checkout. Do not use an editable install or set `PYTHONPATH`
to a working tree:

```sh
python3 -m venv "$HOME/.local/share/ledgislate/installs/v0.1.1"
"$HOME/.local/share/ledgislate/installs/v0.1.1/bin/python" -m pip install \
  --isolated --no-index --no-deps \
  /path/to/ledgislate-0.1.1-py3-none-any.whl
env -u PYTHONPATH "$HOME/.local/share/ledgislate/installs/v0.1.1/bin/ledgislate" --version
env -u PYTHONPATH "$HOME/.local/share/ledgislate/installs/v0.1.1/bin/ledgislate" capabilities --json
```

The version must be `ledgislate 0.1.1` for `v0.1.1`. Invoke that absolute console
path in automation; `env -u PYTHONPATH` prevents an inherited development path
from shadowing the installation. The public Python API can likewise run with
the environment's `bin/python -I`. Moving or editing the development checkout
does not change this installation. To update, install another tagged wheel
into a new directory, check its version and compatibility, then change the
consumer's configured executable. Keep the old install for rollback; never
downgrade a state root's format marker to make an old binary accept it.

An operator building from source first creates a detached worktree of the
chosen tag and follows the full release-build procedure. Ordinary
`python -m pip install .` is still available for development; it does not by
itself identify a qualified release. The only build requirement is
`setuptools>=77`. Before relying on a host,
check it against the [platform matrix](platform-matrix.md). Execution capture
(`run`) needs Linux. Hosts, interpreters and Git versions outside the
executed rows are not claimed. No license has been chosen for the project.

Create a state root and point it at the source it qualifies:

```sh
export LEDGISLATE_STATE_ROOT=/var/lib/ledgislate/project
ledgislate init --source-root /abs/repo
```

Existing roots are admitted before case loading, locking, capture or publication.
A `format.json` declaring a newer format produces the typed
`unsupported_capability` error, naming its storage version and the highest
version the installed code supports, without changing the root. Missing markers
remain format 1; supported older formats are not automatically upgraded. See
[format admission](storage-versions.md#format-admission).

## Back up and restore state

The state root is the only record of local qualification; Git history and CI
logs do not contain it. Back it up with Ledgislate, never with `cp`, `rsync`
or a sync client:

```sh
ledgislate backup --output /backups/ledgislate-2026-10-20
ledgislate verify --payloads
```

To recover after loss or damage, stop writers and restore into a new root:

```sh
ledgislate diagnose
ledgislate restore --backup /backups/ledgislate-2026-10-20 --state-root /new/root
ledgislate verify --payloads --state-root /new/root
ledgislate rebind --repository /abs/repo --state-root /new/root
```

Preparations active at backup time are cancelled, so prepare those actions
again. Re-run any check whose evidence was produced after the backup. The
full procedure, and what a backup does and does not contain, is in
[backups and disaster recovery](operations.md#backups-and-disaster-recovery-1704)
and [backups, restore and rebinding](storage-and-recovery.md#backups-restore-and-rebinding-1704).
A writer interrupted mid-publication leaves state that `diagnose` reports.
`recover` settles recognized interrupted publications and packs, and
`rebuild` republishes derived projections. See
[diagnosis, recovery and rebuild](storage-and-recovery.md#diagnosis-recovery-and-rebuild-1702).

## Hooks and their recovery

Hooks are optional and cooperative. `--no-verify` and other clones are not
seen. Install them explicitly, with the scope Git reports:

```sh
ledgislate hooks status --repository /abs/repo
ledgislate hooks install --repository /abs/repo --scope common \
  --hook pre-commit --hook post-commit
ledgislate hooks uninstall --repository /abs/repo --hook pre-commit
```

Installation never overwrites or chains an existing hook. Uninstall removes
only files whose bytes are unchanged. When a commit or merge succeeded but
its accounting could not finish (the state root was busy or unwritable), the
hook leaves a spool entry and says so. Settle it once storage is writable:

```sh
ledgislate hooks spool
ledgislate hooks replay
ledgislate hooks discard --entry ENTRY-ID
```

`replay` reuses the same request identities, so it never records a commit
twice. `discard` drops only an unmatched entry. If even the spool could not
be written, the hook prints the exact `action reconcile` command to run. See
[installing and removing owned hooks](hooks.md#installing-and-removing-owned-hooks-1401)
and [post-commit recovery spools](hooks.md#post-commit-observation-and-recovery-spools-1403).

## Reset gates

A reset clears selected satisfaction for named gates, or all gates, and keeps
history. A result finishing after the reset can never clear the new epoch.
Preview first, then apply exactly what was reviewed:

```sh
ledgislate reset --qualification CASE --gate test/unit --reason "runner was wrong" --dry-run
ledgislate reset --qualification CASE --gate test/unit --reason "runner was wrong" \
  --expect-revision REVISION --expect-policy POLICY
```

`--expect-revision` and `--expect-policy` come from the preview. If anything
changed since then, the reset refuses rather than silently including or
omitting work. `--all` resets every gate the same way. See [reset](reset.md).

## Maintain rules and gates

Gates and profiles live in the state root's `GATES.md`. Input sets, irrelevant
changes and unknown-change behaviour live in its `ledgislate.toml`. See the
[rule language](rule-language.md) and [configuration](configuration.md).
Editing them never changes an existing case by itself. Test rule changes
against before/after inventory fixtures, then activate the new policy for a
case explicitly:

```sh
ledgislate rules test --cases rule-cases.json
ledgislate policy refresh --qualification CASE --reason "new integration gate" --dry-run
ledgislate policy refresh --qualification CASE --reason "new integration gate" \
  --expect-revision REVISION --expect-policy POLICY
ledgislate impact --qualification CASE --repository /abs/repo
ledgislate check --qualification CASE
```

A refresh keeps every recorded result verbatim. Changed contracts make only
their gates stale. Narrowing the required population, by removing a gate or
relaxing a limit, must be accepted by naming each narrowing the dry run lists:
`--accept-narrowing KIND:SUBJECT`, repeated. See
[policy revisions](policy-revisions.md).

## Release records

The executed runtime rows, the release build and the delivered-archive
verification are described in the [platform matrix](platform-matrix.md),
[release build](release-build.md) and [archive verification](archive-verification.md).
Their raw outputs are kept in Ledgislate's external evidence store, under each
task's ID. Task status, completion messages and remaining work are in
Queuetie's native records (`TASKS.md`, `DONE.md`, `TODO.md`); check them with
the external launcher:

```sh
../queuetie/queuetie --root . check --strict-evidence --generated
python3 -B tools/audit_closure.py --output /abs/closure-audit.json
```

`tools/audit_closure.py` is read-only. It reports the strict check, every
sequence and gate, and each completed task's latest completion record, and
flags a record with no verification. A gate closed over unfinished members,
or a task closed before its prerequisites, is a violation. Unfinished work
is listed as pending, not waived. Given two release-build `inputs.json` files
(`--previous-inputs`, `--current-inputs`), it also lists every difference
between the two deliverables, split into production and tracker-only
changes. `tests/test_closure_audit.py` and `tests/test_handoff.py` check the
audit and the commands in this document.
