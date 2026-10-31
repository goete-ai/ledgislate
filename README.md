<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/icons/variants/dark-color/Windows/png/ledgislate-dark-color-256.png">
  <img src="assets/icons/variants/light-color/Windows/png/ledgislate-light-color-256.png" width="128" height="128" alt="Ledgislate: a gavel above a slate of checks and connected changes">
</picture>

# Ledgislate

**Local qualification and evidence accounting for changes.**

Ledgislate connects checks and their evidence to the exact inputs they qualify.
It helps people and coding agents keep useful results, identify what needs to run
again, and retain an honest history of the decisions that followed. State and
evidence live in an explicit local directory outside the source repository.

A unit-test pass can remain current when only independently declared integration
tests change. A shared input change invalidates the affected checks. An explicit
reset creates a new clearance epoch: an old result cannot clear it, even if the
file contents later revert. A recorded pass, currently applicable evidence, and
readiness for an action are separate facts.

## Current scope

Version **0.1.2** is under active development. The CLI and public Python API
already support local qualification workflows:

- Capture staged Git or explicit file-set candidates and freeze their gate policy.
- Record assertions and imported reports, capture owned evidence, and inspect
  readiness, history and reasons for stale or missing results.
- Withdraw recorded evidence explicitly, after a preview of the results, selections
  and cases that lose support; nothing is deleted and finalized receipts stay intact.
- Carry a committed case's current results into the next case
  (`begin --successor-of`), adopting only gates whose exact inputs still match.
- Follow a `GATES.md` tracked in the repository: changes are reported per case and
  applied only through explicit `policy refresh`; a commit alone resets nothing.
- Capture large reports with an explicit `--max-bytes` or a configured
  `[evidence]` limit under an operator ceiling; refusals capture nothing.
- Record development runs and historical imports as closable cases whose
  summaries and bulky captures age under separate retention classes.
- Track the input rules in the repository too: each case keeps the rules it froze,
  and rule changes, including named narrowings, are recorded at `policy refresh`.
- Let a gate exclude paths that cannot affect it (`inputs.exclude`, with reasons),
  without ever removing a declared or global input.
- Let a gate ignore whitespace- or comment-only edits through versioned, conservative
  normalizers (`inputs.normalize`), with `impact` naming the normalizer.
- Keep stored evidence within a size budget (`[retention] max_bytes`): maintenance
  packs, then deletes the oldest unheld evidence, and reports any shortfall;
  `automatic = true` runs it after writes.
- Refresh candidates, preview targeted resets, and reuse results through declared
  input contracts and distinct readiness/order/certification dependencies.
- Run commands explicitly with captured inputs, output, environment and structured
  test accounting; report gate weights and enforce authored weight limits.
- Preview and apply atomic JSON or Python batches with exact preconditions and
  retryable request IDs.
- Prepare, observe and reconcile external actions, including verified local
  artifact publication.
- Wrap one real `git commit` as one prepared, observed and finalized action
  (`ledgislate git commit ... -- ARGS`), recoverable without committing twice.
  The produced tree, parents and, where a gate binds it, the final message are
  verified after the commit exists.

First, detached and amended commits are supported, as are branch and
destination-bound integration cases, wrapped merges with conflict resume,
fast-forward and squash outcomes (`ledgislate git merge`). Owned Git hook
components can be installed and removed (`ledgislate hooks`), and an installed
`pre-commit` hook checks the effective candidate of a wrapped commit or a named
case. An installed `post-commit` hook observes and finalizes a named prepared
action, with a durable recovery spool. Installed `pre-merge-commit` and
`post-merge` hooks check and observe automatic merges and fast-forwards, and
report staged squashes without consuming them. An installed
`reference-transaction` hook refuses a token-scoped ref update that is not
the prepared outcome. `ledgislate rewrite import` and the owned `post-rewrite`
hook record validated rewrite lineage from Git's post-rewrite input or a
versioned mapping file, without copying any clearance. An owned
`post-checkout` hook records label and tip hints. `ledgislate rewrite reuse`
reuses a related case's passes only where exact inputs still match, and
`rewrite lineage`/`rewrite reconcile` show and reconcile lineage without
inventing continuity. Staged retention with explicit `maintenance plan|apply`,
integrity checking, diagnosis, recovery, export/import and backups are
implemented. Author/signature qualification is not. The executed runtime and
platform rows are listed in the [platform matrix](doc/platform-matrix.md);
exact-artifact release acceptance follows the [release gate](doc/release-gate.md),
and its status is task G20.1 in [TASKS.md](TASKS.md). Platform icon files do not
imply runtime support on that platform. Use `ledgislate capabilities --json` for the
installed command surface and [TASKS.md](TASKS.md) for implementation and
acceptance status. Anything a design document still describes as not yet
delivered is labelled planned or reserved; `tests/test_documentation_audit.py`
keeps every documented command and option implemented.

## Install and inspect

The runtime requires **Python 3.11+** and uses only the standard library. From a
checkout, the following installs a development copy in a POSIX shell. Consumers
should instead follow the [pinned release installation](doc/handoff.md#install-a-pinned-release-3205)
and invoke its versioned executable outside the checkout:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
ledgislate --version
ledgislate capabilities --json
```

Setuptools is a build dependency. Queuetie and the optional icon-building tools
are separate development tools, not runtime dependencies. The
[release build](doc/release-build.md) makes the source ZIP, sdist and wheel
from the tracked inputs and verifies an offline installation. The
[operational handoff](doc/handoff.md) covers installation, state backup, hook
recovery, resets and rule maintenance. To inspect the current
source without installing it:

```sh
PYTHONPATH=src python3 -B -m ledgislate capabilities --json
```

## Try a local case

This example creates a temporary source directory and a separate ledger. It
qualifies a manual review of one file without changing a Git repository.
Because the ledger is in a temporary directory, `init` and `status` warn that
the operating system may delete it; keep real state roots elsewhere, such as
`~/.local/state/ledgislate/<name>` ([state root location](doc/operations.md#state-root-location)).

```sh
demo_root="$(mktemp -d)"
mkdir "$demo_root/source"
printf 'Hello.\n' > "$demo_root/source/hello.txt"
export LEDGISLATE_STATE_ROOT="$demo_root/state"
ledgislate init --source-root "$demo_root/source"

cat > "$LEDGISLATE_STATE_ROOT/GATES.md" <<'GATES'
# Demo gates

## Profile demo — Review a file

<!-- profile: {"id":"demo","action":"artifact.publish","gates":["review/file"]} -->

- [ ] **review/file — Review the demo file**

<!-- gate: {"id":"review/file","inputs":{"mode":"candidate"},"evidence":{"accept":["message"]}} -->

Confirm that hello.txt contains the expected greeting.
GATES

ledgislate begin --context none:demo --path "$demo_root/source" \
  --include hello.txt --profile demo --request-id demo-begin
ledgislate status --context none:demo --json
```

The gate starts missing and the case is not ready. Read the file, then record
what you actually verified:

```sh
cat "$demo_root/source/hello.txt"
ledgislate done --context none:demo --gate review/file \
  --message 'Read hello.txt; it contains Hello.' --request-id demo-review
ledgislate check --context none:demo --json
```

`done` records a manual assertion; it does not run a test. `check` returns exit 0
when ready and 1 when not ready. The example stops at readiness and does not
publish an artifact. For your own project, author its gates and input policy
explicitly; see [catalogue format](doc/format.md),
[input rules](doc/rule-language.md) and the [implemented CLI](doc/cli.md#implemented-ledger-commands).

## Use from scripts and agents

Use `ledgislate.api.v1` for Python and `--json` for command-line automation. With
the demo environment still set, this reads the same case through the public API:

```python
import os
from ledgislate.api.v1 import Ledger

ledger = Ledger.open(os.environ["LEDGISLATE_STATE_ROOT"])
for case in ledger.cases(context="none:demo"):
    snapshot = ledger.qualification(case.id).snapshot()
    print(snapshot.id, snapshot.ready)
```

Use exact case and gate IDs, inspect structured outcomes, and preserve the same
request ID and request body when retrying an uncertain mutation. Preview batches
before applying them. Read-only inspection does not run checks or repair state.
The [working scripting examples](examples/README.md) cover result imports, reset
previews and history queries; [execution workflows](doc/execution-workflows.md)
cover captured runs and explicit result selection.

## Find your way around

| Purpose | Start here |
| --- | --- |
| Understand the problem and vocabulary | [Pitch](doc/pitch.md), [glossary](doc/glossary.md), [domain model](doc/domain-model.md) |
| Use the CLI and Python API | [CLI](doc/cli.md), [API v1](doc/api.md), [examples](examples/README.md) |
| Understand why a result is current or stale | [Input rules](doc/rule-language.md), [invalidation](doc/invalidation.md), [reset](doc/reset.md), [dependencies](doc/dependency-graphs.md) |
| Change the implementation | [Architecture](doc/architecture.md), [implementation strategy](doc/implementation-strategy.md), [testing](doc/testing.md) |
| Inspect plans and completion evidence | [TASKS.md](TASKS.md), [TODO.md](TODO.md), [DONE.md](DONE.md), [evidence location](doc/evidence-history.md) |
| Use or rebuild the icons | [Artwork guide](assets/README.md), [variant overview](assets/icons/previews/overview.png) |
| Browse all contracts | [Documentation index](doc/index.md) |

`src/ledgislate/` contains the runtime; `tests/` exercises production behavior;
`spec/` contains requirements and independent reference fixtures; `tools/` holds
development checks. `assets/icons/` preserves all light/dark color and grayscale
assets for macOS, Windows and Linux, including original artwork and checksums.

## Contribute, including with an LLM

Read the relevant task and design contract before editing. `TASKS.md` owns task
definitions and acceptance criteria; `TODO.md` is a generated view and may be
stale; `DONE.md` retains completion evidence. Runtime `GATES.md` defines checks
for a qualification and is separate from this development tracker.

From this repository root, use the external Queuetie checkout:

```sh
../queuetie/queuetie --root . plan --id
../queuetie/queuetie --root . status TASK_ID --context
../queuetie/queuetie --root . check --strict-evidence --generated
```

Replace `TASK_ID` with the actual item. Use native Queuetie commands for selection,
notes and completion; preserve stable IDs and sequence history. Do not manually
edit generated tracker files, vendor Queuetie, or rerun the frozen seeder.

Run focused tests for each change and the integrated checks required by its
acceptance gate. Keep exact inputs, commands, outcomes and limitations; a design,
reference-model pass or unexecuted platform row is not production verification.
The [testing guide](doc/testing.md) and [development tools](tools/README.md) define
the workflow. Task evidence is stored outside the checkout in Ledgislate's
[self-hosted evidence store](doc/evidence-history.md).

For a quick documentation and architecture check:

```sh
python3 -B tools/check_architecture.py
```
