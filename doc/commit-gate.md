# Commit sequence gate (G12.1)

G12.1 accepts the integration of the commit sequence:

- [invocation capture](commit-invocations.md) (12.01);
- the [wrapped commit](commit-wrapper.md) (12.02);
- produced tree, parent and message verification (12.03);
- first, detached and amended commits (12.04);
- races and coverage (12.05).

It runs everything through the public CLI and real wrapper processes around
the actual Git.

```sh
python3 -B tools/run_commit_gate_checks.py --output-dir /absolute/new/output
```

The runner first copies the tested source outside the checkout. It runs the
selected modules against that source, then builds an sdist and builds a wheel
from the *extracted* sdist. It installs the wheel offline (`--no-index
--no-deps`) into a fresh virtual environment and verifies that every installed
runtime file equals the tested source. It then runs the same test bytes again,
copied from the sdist, outside every source tree. Child wrapper processes
import the same runtime as the test that starts them.

`report.json` retains the exact Git executable and version, every inner
command, working directory, exit status and log, the interpreters, source and
artifact digests and the AST-derived test inventories (expected, discovered,
executed). Failed attempts stay in the report and output directory.

## Rows

`tests/test_commit_gate.py` adds the integrated rows:

- **Every claimed mode.** staged, all, paths, only, include, explicit alternate
  index, first commit, detached HEAD and `--amend`, each with partial staging.
  Each is qualified, then committed by the wrapper. Each produces a finalized
  receipt whose tree and parent vector equal an independent native
  `git commit` of an exact copy of the repository. Its action uses equal the
  selected results.
- **Sequence.** It runs in this order:
  1. an unready case is refused before Git;
  2. a stale candidate cannot consume clearance;
  3. a crash after Git followed by a reset leaves the commit
     observed-unqualified, with no consumption;
  4. a successor qualifies a message-only amend of that commit, and it
     finalizes with its rewrite mapping;
  5. the first request still replays its original receipt.

The members' focused modules run in the same source and installed passes:

- `test_candidate_invocation` and `test_action_invocation` (12.01);
- `test_git_commit_wrapper` (12.02);
- `test_git_commit_metadata` (12.03);
- `test_git_commit_amend` (12.04);
- `test_git_commit_races` (12.05).

They supply the other required rows: cancellation, signing, editor and hook
failures, nested callbacks, crash recovery, metadata and parent mismatches,
reset and competing-commit barriers, the capability matrix and negative
controls.

## Boundaries

Platforms and Git versions are only those actually executed and recorded in
the report. Unexecuted platforms are not passes, and execution capture's
Linux-only rows are not part of this gate. Hook installation (sequence 14),
rewrite import and reuse (sequence 15), and author/signature qualification
are not claimed.
