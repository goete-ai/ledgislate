# Release build (20.02)

`tools/build_release.py` builds every distribution from one frozen copy of the
maintained inputs and checks each artifact against it. The maintained inputs
are the tracked files (`git ls-files`); their modes are Git's (0644 or 0755),
not the working tree's umask-dependent ones.

## Run it

Use a build interpreter with `build` and `setuptools>=77` (for example a venv
with `pip install build 'setuptools>=77'`) and a new absolute output directory
outside the checkout:

```sh
python3 -B tools/build_release.py --output-dir /absolute/new/release \
  --build-python /path/to/build-venv/bin/python
```

`--smoke-only` stops after the smoke test, and `--archive-only` after the
source ZIP. Such a report never passes. `--archive-only` rebuilds the
delivered archive after a tracker-only closure, for
[archive verification](archive-verification.md).
`--timeout` bounds each complete suite (default 12 hours).

## Tagged releases and the stable branch (32.05)

Release names are annotated `v<version>` tags, agreeing with the runtime's
`ledgislate --version`. Tags are immutable: correct a release with a new version,
never by moving its tag. The `stable` branch advances only to a verified tagged
commit, never to an in-progress development commit. Consumers install a named
tag's wheel into a separate versioned environment, as in the
[handoff](handoff.md#install-a-pinned-release-3205).

Create the annotated tag on the intended committed source, then build its
detached worktree outside the development checkout:

```sh
git tag -a v0.1.1 COMMIT -m 'Ledgislate 0.1.1'
git worktree add --detach /absolute/releases/v0.1.1 'v0.1.1^{commit}'
python3 -B tools/build_release.py --source-root /absolute/releases/v0.1.1 \
  --output-dir /absolute/new/release --build-python /path/to/build-venv/bin/python
```

`--source-root` selects the source checkout, independently of the build driver's
location. The report records both the source HEAD/input manifest and the driver's
path and digest. This allows a maintained driver to verify an existing tag
without including uncommitted driver or documentation edits in its artifacts.
The original checkout remains the default. Git-history oracle tests receive the
source checkout as `LEDGISLATE_GIT_HISTORY`; only their historical baseline comes
from Git, while the runtime and all ordinary test inputs come from the extracted
sdist or the installed wheel.

Before promoting, require `report.json` to say `passed: true`, no tracked source
changes, HEAD equal to the peeled tag, and the installed smoke version equal to
the tag's version. Only then create `stable` at `v0.1.1^{commit}` (or advance it
to a later verified tag). Check that the tag object is `tag` with `git cat-file
-t refs/tags/v0.1.1`, and compare `git rev-parse stable` with `git rev-parse
'v0.1.1^{commit}'`. Do not commit on `stable`. Keep the full build report and
artifact checksums outside Git. These local refs do not imply that a remote
release or a new platform row has been published.

## What is built and checked

1. **Frozen inputs.** Every tracked file is copied once, with its Git mode, to
   `frozen/ledgislate-<version>/` outside the checkout. A tracked interpreter
   cache, tracker lock (`.task-lock`, `.task-state.lock`), or `verification/`
   file is refused. `inputs.json` records each input's size,
   SHA-256 and mode.
2. **Distributed set.** Distributions carry every maintained input except
   `codette.toml`, the local Codette agent-runner configuration (it names this
   machine's tool paths). The set must include the runtime source, tests and
   fixtures, documentation, schemas, examples and tools, and the top-level
   Queuetie records: `TASKS.md`, `TODO.md`, `DONE.md`, `task-state.json`,
   `task-policy.json` and `queuetie.toml`. Queuetie itself is not included.
3. **Source ZIP** `ledgislate-<version>-source.zip`, deterministic: sorted
   members under one root, one fixed timestamp, Git modes. Its members must
   equal the distributed set exactly, byte for byte and mode for mode.
4. **sdist**, built with `python -m build --sdist --no-isolation` from the
   frozen copy, under the complete `MANIFEST.in`. Its members must equal the
   distributed set in bytes and modes. The only additions allowed are
   setuptools' `PKG-INFO`, `setup.cfg` and `src/ledgislate.egg-info/`. A cache,
   lock, evidence file or `codette.toml` is a failure.
5. **Wheel**, built from the safely extracted sdist. Its payload must equal
   `src/ledgislate` exactly, plus its `dist-info`: a pure `py3-none-any` wheel,
   console entry point `ledgislate = ledgislate.wiring:main`, top level
   `ledgislate`, and a RECORD covering every member. Tests, tools and Queuetie
   never enter it.
6. **Declarations.** `pyproject.toml` and the built metadata require Python
   `>=3.11`, declare no runtime or optional dependency, and the only build
   requirement is `setuptools>=77`. No license is declared or invented: there is
   no license field, file or classifier.
7. **Offline installation.** The wheel is installed with
   `pip --isolated --no-index --no-deps` into a fresh venv outside every
   source tree. The installed files must equal the wheel's runtime, with no
   dependency, `queuetie` or `tools` module. The installed console then runs
   `--version`, `capabilities`, `init` and `verify` from an unrelated
   directory.
8. **Complete suites.** Every test module runs from the extracted sdist
   through the shared `tools/checks` journal, with
   `LEDGISLATE_INSTALLED_PYTHON` naming the venv, so the installed-distribution
   tests use this exact wheel. The suite passes when every case passes. The
   only allowed exception is a skip declared by `tests/platform_support.py`
   that the host itself confirms (see the
   [platform matrix](platform-matrix.md)). The acceptance modules then run
   against the installed wheel from a copy of the sdist's tests outside every
   tree.
9. **Unchanged.** At the end, the checkout's maintained inputs, the frozen
   copy and all three artifacts must be unchanged.

`report.json` keeps every step, command and log, the artifact identities and
the complete suite's journal. Building from the extracted sdist needs only the
declared build dependency already provisioned; no network access is used.
`tests/test_release_build.py` checks the input selection and every verifier
with real archives. Retained runs belong in Ledgislate's external evidence
store, not in Git. The delivered archive's external checksum and its
verification are described in [archive verification](archive-verification.md).

## Executed builds

Both builds ran the same maintained inputs (820 tracked files, manifest digest
`37db0a066251f237…`; 819 distributed, `codette.toml` excluded) on 2026-10-20.
Each passed every step, and its inputs and artifacts were unchanged. This
section was written afterwards. The reports are kept in Ledgislate's external
evidence store under task 20.02, not in Git.

| Host | Build interpreter | Source ZIP | sdist | Wheel | Complete suite from the sdist | Installed acceptance |
| --- | --- | --- | --- | --- | --- | --- |
| Ubuntu 24.04.4 aarch64 | CPython 3.11.15, setuptools 79.0.1 | 819 members, equal | 826 members (819 + 7 generated), equal | 133 runtime files, no problems | 2077/2077 passed | passed |
| macOS 26.6.2 arm64 | Python 3.11.17, setuptools 84.0.0 | 819 members, equal | 826 members, equal | 133 runtime files, no problems | 1955 passed, 122 host-confirmed declared skips | passed |

The source ZIP was byte-identical on both hosts (SHA-256 `b1211165d4f3…`).
The sdist and wheel bytes differ between hosts: setuptools embeds timestamps
and the setuptools versions differ. Each host's artifacts were checked against
the same inputs. The offline installation and the smoke test (`ledgislate
0.1.0`, `capabilities`, `init`, `verify`) passed on both.
