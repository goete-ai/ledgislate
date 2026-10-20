# Delivered-archive verification (20.03)

`tools/verify_archive.py` checks the exact source ZIP being delivered against
the inputs of the build whose tests passed. Those inputs are the `inputs.json`
written by [`tools/build_release.py`](release-build.md).

## Procedure

1. Run the full release build, `tools/build_release.py`, on the production
   inputs. Its report must pass. Keep its output directory: `inputs.json` is the
   tested-input manifest, and `frozen/` holds the tested bytes.
2. Any later change must be tracker-only: a Queuetie note, completion or
   regenerated view. It touches only `TASKS.md`, `TODO.md`, `DONE.md` or
   `task-state.json`.
3. Rebuild the delivered archive from the current checkout:

   ```sh
   python3 -B tools/build_release.py --archive-only --output-dir /abs/new/final \
     --build-python /path/to/build-venv/bin/python
   ```

   An `--archive-only` report never passes on its own. It only produces the
   ZIP for the next step.
4. Verify that ZIP against the tested inputs:

   ```sh
   python3 -B tools/verify_archive.py \
     --archive /abs/new/final/artifacts/ledgislate-<version>-source.zip \
     --tested-inputs /abs/tested/inputs.json --output-dir /abs/new/verify \
     --build-python /path/to/build-venv/bin/python [--complete]
   ```

## What is checked

- **External checksum.** The archive's size and SHA-256 are written to
  `<archive>.sha256` (in `sha256sum` format) and `report.json` in the output
  directory, never inside the archive. `--expected-sha256` compares it with an
  independently recorded value.
- **Member safety.** There must be exactly one root directory. Paths must be
  relative, with no `..`, backslash, NUL or empty component. Members must be
  ordinary files with mode 0644 or 0755: no links, devices, directories,
  setuid or world-writable bits. Duplicate names, names that collide when case
  is folded (unsafe on case-insensitive filesystems) and encrypted members are
  refused. Only stored or deflated members are allowed, with CRCs verified and
  bounded sizes (512 MiB per member, 2 GiB in total).
- **Source versus tracker.** Every production input (runtime source, tests,
  fixtures, documentation, schemas, examples, tools and configuration) must
  equal the tested bytes and mode, with nothing missing or added. Caches,
  locks, evidence and `codette.toml` must be absent. Only the Queuetie closure
  records may differ. `differences.json` reports each one as tracker-only,
  with both identities and a unified diff. A mode change, even to a tracker
  record, is a production difference.
- **Fresh extraction.** The archive is extracted into a new directory, and
  the files must equal the members.
- **Final structural checks** on the extraction:
  - Queuetie's `check --strict-evidence --generated` (run through the external
    launcher, `--queuetie`; an unavailable launcher fails the step);
  - `tools/check_architecture.py`;
  - the artifact-sensitive test modules, whose results depend on the delivered
    tree: documentation audit, requirement crosswalk, architecture,
    specification, bundle, seed plan, self-hosting, bootstrap, platform matrix,
    release build, closure audit, operational handoff and this verifier;
  - an sdist and wheel built from a copy of the extraction, with the wheel's
    payload equal to the delivered runtime, installed offline outside every
    tree and smoke-tested.

  `--complete` also runs the whole suite from the extraction against that
  installation.
- **Unchanged.** Neither the archive nor the extraction may change during
  verification.

The report passes only if every step passes. `tests/test_archive_verify.py`
checks member safety, the difference report and extraction with real ZIP
files. Executed verification records belong in Ledgislate's external evidence
store and in task completion notes, not in this document. A recorded result
must not itself change the verified production inputs.
