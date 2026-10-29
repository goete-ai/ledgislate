# Runtime and platform matrix (20.01)

A platform row is one host, one interpreter and one Git executable, running
unchanged inputs. A row counts only if it was actually executed: a label,
configuration or emulation is not evidence. Every row not listed as executed
below is an open requirement for a release that claims it.

## Run a row

Run the tool with the row's interpreter, from a checkout, with a new output
directory outside the source tree:

```sh
python3.11 -B tools/run_platform_row.py --output-dir /absolute/new/row \
  --build-python /path/to/py311-build-venv/bin/python [--git /absolute/git]
```

`--build-python` is the same interpreter version with `setuptools>=77` (for
example a virtual environment with `pip install build 'setuptools>=77'`).
`--git` puts that Git first on `PATH`; otherwise `PATH` decides.

The tool copies the tracked and unignored checkout files outside the source
tree and runs two parts from that copy:

1. **full test discovery**: every `tests/test_*.py` module, through the
   shared journal worker in `tools/checks`. Every discovered case needs exactly
   one passing outcome. A skip, expected failure, error or missing outcome
   keeps the row nonpassing;
2. **installed workflows**: `tools/run_acceptance_gate_checks.py` under
   `--build-python`. It runs the acceptance modules from source and from a
   wheel built from the actual extracted sdist, installed offline.

`report.json` keeps the commit and dirty flag, the input manifest digest, the
host (`uname`, OS release), the interpreter (version, resolved executable),
the Git executable and version, `/bin/sh`, the filesystem type, and the
effective user. Permission-denial tests are not meaningful as root, so the
user identity is recorded. A background job of a non-interactive shell starts
with SIGINT and SIGQUIT ignored, and every test process would inherit that.
The tool restores the default handling and records what it inherited. It also keeps every command and log, each case's
outcome and both input manifests. A row passes only if every case passed, the
installed workflows passed and no input changed. Without `--build-python`, or
with one of another version, the installed part is `not_executed` and the row
fails. `--module` narrows a run for the tool's own regressions. Such a row is
not a complete suite and never passes. `tests/test_platform_matrix.py`
checks these rules in a small real checkout.

## Executed rows

All rows ran the same inputs (manifest digest
`217f69c9747bdee645e4d1873c4856920aba84e4f0e3f58ecd0ffc3485c644c9`, 817
files: the checkout at `6b8319e` plus this task's uncommitted changes) on
2026-10-19, with each row's inputs unchanged throughout. The
reports, logs and journals are kept in Ledgislate's external evidence store
under task 20.01, not in Git. This section was written after the rows ran, so
this document's own bytes are the one change beyond that digest.

| Host | Interpreter | Git | Full discovery (2066 cases) | Installed workflows | Row |
| --- | --- | --- | --- | --- | --- |
| Ubuntu 24.04.4 LTS, aarch64, Linux 6.8.0-134, ext4, `/bin/sh` = dash | CPython 3.11.15, built from the python.org source | 2.43.0 | 2066 passed | passed (setuptools 79.0.1) | passed |
| Ubuntu 24.04.4 LTS, aarch64, Linux 6.8.0-134, ext4, `/bin/sh` = dash | Python 3.12.3 (Ubuntu) | 2.43.0 | 2066 passed | passed (setuptools 84.0.0) | passed |
| macOS 26.6.2 (25G83), arm64, APFS | Python 3.11.17 (Homebrew) | 2.54.0 (Homebrew) | 1944 passed; 122 declared unsupported | passed (setuptools 84.0.0) | qualified except unsupported |
| macOS 26.6.2 (25G83), arm64, APFS | Python 3.14.5 (Homebrew) | 2.50.1 (Apple Git-155, `/usr/bin/git`) | 1944 passed; 122 declared unsupported | passed (setuptools 84.0.0) | qualified except unsupported |

The Linux rows ran in Lima virtual machines (Apple Virtualization framework)
on the macOS host. They run a real Linux kernel on a local ext4 disk, so they
are actual executions, not emulation of a label. Every row ran as an ordinary
user (euid 501). On macOS, 121 cases need execution capture and 1 needs
non-UTF-8 file names; the host's own probe confirmed both refusals
(`execution capture requires Linux POSIX process groups, nonblocking pipes
and waitid(WNOWAIT)`; `OSError: Illegal byte sequence` from APFS). So macOS is
qualified for everything except `run` and non-UTF-8 names, which it refuses.

A full row took well over three
hours, so the macOS and final Linux rows used `--timeout 43200`. An earlier
macOS attempt that stopped at the default three-hour limit is kept as an
interrupted, nonpassing attempt. Earlier scouting rows on older inputs found
the defects fixed by this task. They are kept beside these rows and are not
claimed.

## Directory locks (32.03)

Since 32.03 the writer lock and the collection guard are `flock`s on
directories. Two full rows ran these inputs (manifest digest
`edf3335d796f5d0ea48744c86a914d979053fab5e9c9982e56c99c5799da7969`, 891
files: the checkout at `bc0f5c7` plus 32.03's uncommitted changes) on
2026-10-28 and 2026-10-29. Their reports, logs and journals are kept outside
Git.

| Host | Interpreter | Git | Full discovery (2363 cases) | Installed workflows | Row |
| --- | --- | --- | --- | --- | --- |
| Ubuntu 24.04.4 LTS, aarch64, Linux 6.8.0-134, ext4, `/bin/sh` = dash | Python 3.12.3 (Ubuntu) | 2.43.0 | 2363 passed | passed (setuptools 84.2.1) | passed |
| macOS 26.6.2 (25G83), arm64, APFS | Python 3.11.17 (Homebrew) | 2.54.0 (Homebrew) | 2241 passed; 122 declared unsupported | passed (setuptools 84.0.0) | qualified except unsupported |

The Linux row ran in `ledgislate-linux`, a Lima virtual machine (Apple
Virtualization framework) made for this project, on a local ext4 disk, as an
ordinary user. The 122 macOS skips are the same refused capabilities as in
the rows above. Directory `flock` was also probed directly on both hosts:

- an exclusive lock on a directory excludes another process's lock and its
  shared probe;
- subdirectories lock independently;
- a second descriptor in one process conflicts;
- a non-empty directory cannot be removed.

After the rows, two things changed:

- this section, and the `guarantees()` statement naming the two platforms,
  with its test assertion;
- `tests/test_directory_locks.py` and `tests/test_storage_files.py`, rerun
  on both hosts.

## Unexecuted rows

These are not claimed. Each remains an open requirement for a release that
names it:

- any operating system other than macOS 26.6 and Ubuntu 24.04, including
  native Windows (storage imports `fcntl`, so the runtime cannot load there);
- x86_64 or any CPU architecture other than arm64/aarch64;
- Python 3.12 on macOS, 3.14 on Linux, Python 3.13, and every other Python
  version not listed above;
- Git versions other than 2.43.0, 2.50.1 and 2.54.0, including everything
  below 2.43.0 (the adapter table below gives where features first appear,
  not executed rows);
- execution capture (`run`) and non-UTF-8 file names on macOS, which are
  refused there;
- network, FUSE, case-insensitive Linux and other non-local filesystems;
- running as root, where permission-denial behaviour differs;
- Linux kernels or C libraries other than the one recorded.

## Adapter capabilities

Git is always run as an explicit argument vector, never through a shell. The
first release Git that offers each feature comes from Git's release notes,
or from its documentation at each tag where the notes are silent. Those
versions describe where a feature appears. They are not executed rows: only
the Git versions listed above have run.

| Adapter | Git commands and settings it needs | First Git with them |
| --- | --- | --- |
| Discovery (`adapters/git/discovery.py`), used by every Git path | `rev-parse --path-format=absolute` (`--git-common-dir`, `--git-dir`, `--show-toplevel`, `--git-path index`), `rev-parse --show-object-format`, `symbolic-ref --quiet HEAD`; environment `GIT_OPTIONAL_LOCKS=0`, `GIT_CONFIG_COUNT` (sets `core.fsmonitor=false`), `GIT_NO_LAZY_FETCH=1` | 2.31 (`--path-format`, `GIT_CONFIG_COUNT`) |
| Staged capture (`adapters/git/staged.py`) | `ls-files -z --stage --debug --full-name --sparse` (reads the undocumented `flags:` field of `--debug`), `ls-tree -r -z --full-tree`, `cat-file --batch-check` | 2.35 (`ls-files --sparse`) |
| Commit invocation (`adapters/git/invocation.py`) | `config --get`, `for-each-ref`, `check-attr -z --stdin`, `--no-replace-objects cat-file --batch`, `ls-tree -r -t -z`; a private repository from `init --template= --object-format=<algorithm>` and `commit`; `GIT_CONFIG_GLOBAL=/dev/null`; index versions 2-4 without split or sparse indexes | 2.35 (through staged capture); SHA-256 repositories from 2.29 |
| Integration capture (`adapters/git/integration.py`) | `merge-base --all`, `merge-tree --write-tree --name-only --no-messages -z`, with `--merge-base` when one is chosen and `-X` for strategy options; `write-tree` against a copied index | 2.38; 2.40 for `--merge-base`; 2.43 for `-X` |
| Outcome verification (`adapters/git/verify.py`) | `rev-parse --verify --end-of-options`, `cat-file`, `merge-base --is-ancestor`, `diff-tree -p --root --end-of-options`, `patch-id --stable`, `for-each-ref`; reflogs read as files under `logs/` (the files ref backend; under reftable they are reported unavailable) | 2.30 (`rev-parse --end-of-options`) |
| Hooks (`adapters/git/hooks.py`, `cli/hooks.py`) | `rev-parse --path-format=absolute --git-path hooks` (honours `core.hooksPath`), `config --show-scope --get core.hooksPath`, `cat-file -e`; installed scripts are `#!/bin/sh` POSIX shell. `pre-merge-commit` needs 2.24 and `reference-transaction` 2.28; installation refuses a hook the running Git does not run | 2.31 (through discovery) |
| Wrapped `git commit` and `git merge` (`cli/git.py`, `cli/merge.py`) | the user's own `git commit`, `merge --ff-only`, `merge --squash`, `merge --no-ff [--no-commit]`, `merge --abort`, with the user's configuration and hooks | the capture adapters above |
| Materialization (`adapters/files/materialize.py`) | `cat-file --batch`; `check-attr -z --stdin` in a scratch repository; refuses LFS pointers, gitlinks and names that collide on case- or normalization-insensitive filesystems | 2.31 (through discovery) |
| Workspace and file sets (`adapters/files/workspace.py`) | `ls-files -z --full-name --cached` and `--others [--ignored] --exclude-standard` | 2.31 (through discovery) |

So every Git operation needs at least 2.31. Staged and commit capture need
2.35, and merge or squash capture 2.38. Two settings are silently ignored by
older Git. `GIT_NO_LAZY_FETCH` takes effect from 2.45. With an older Git,
inspecting a partial clone can still fetch missing objects from its promisor
remote, so offline inspection of a partial clone holds only with Git 2.45 or
later. Before 2.36, `core.fsmonitor=false` is read as a hook command named
`false`, which fails, and Git falls back to a full scan. Only SHA-1 and
SHA-256 object formats are supported.

The operating system must be POSIX. Storage uses `fcntl` locks (`flock`),
`fsync` (`F_FULLFSYNC` on macOS), directory fsync, `O_NOFOLLOW`/`O_EXCL`
creation, hard links (`os.link`) for exclusive publication and `os.replace`.
A state root must be owned by the effective user and not group- or
other-writable. Materialization needs symbolic links and executable mode bits.
Execution capture (`run`) needs Linux: process groups, `os.waitid` with
`WNOWAIT`, nonblocking pipes, the default `SIGCHLD` disposition and readable
`/proc/<pid>/stat` and `status`. Elsewhere it is refused as
`unsupported_capability`. The editor for `--edit` is split with `shlex` and run
without a shell. Shell completion scripts are generated for bash, zsh and fish
and execute nothing when generated.
