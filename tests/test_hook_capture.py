"""An ordinary staged commit is captured without rebuilding Git's objects (30.07)."""

import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.git import invocation
from ledgislate.storage.files import create_root
from ledgislate.wiring import FileLedger
from test_candidate_discovery import GitFixture, ident

MiB = 1 << 20


def described(candidate):
    """Everything a capture returns, for comparison."""
    return (candidate.kind, candidate.content_id, candidate.inventory, candidate.context,
            candidate.provenance, candidate.materialization)


class Git:
    """Count Git processes and the bytes their standard output carried."""

    def __enter__(self):
        real = subprocess.run
        self.processes, self.output = [], 0

        def run(command, *args, **kwargs):
            result = real(command, *args, **kwargs)
            if os.path.basename(str(command[0])) == "git":
                self.processes.append(tuple(map(str, command[1:])))
                if isinstance(result.stdout, (bytes, str)):
                    self.output += len(result.stdout)
            return result

        self.patch = mock.patch("subprocess.run", run)
        self.patch.start()
        return self

    def __exit__(self, *exc):
        self.patch.stop()


class Capture(GitFixture):
    def setUp(self):
        super().setUp()
        self.root = create_root(self.base / "state")
        self.number = 0

    def capture(self, path, argv=(), *, retain=False, index=None, native=False):
        self.number += 1
        options = mock.patch.object(invocation, "_staged_only", lambda found: False) \
            if native else mock.patch.object(invocation, "_staged_only",
                                             invocation._staged_only)
        with options:
            return FileLedger().capture(self.root, "git.commit", ident("candidate", 1), path,
                                        index=index, commit_args=argv, retain=retain)

    def same(self, path, argv=(), **options):
        fast, native = (self.capture(path, argv, **options),
                        self.capture(path, argv, native=True, **options))
        self.assertEqual(described(fast), described(native), argv)
        return fast

    def populated(self, name="populated"):
        path = self.repo(name)
        (path / "src").mkdir()
        (path / "src" / "app.py").write_text("print('app')\n")
        (path / "run.sh").write_text("#!/bin/sh\n")
        os.chmod(path / "run.sh", 0o755)
        os.symlink("src/app.py", path / "link")
        (path / "gone.txt").write_text("gone\n")
        self.git(path, "add", ".")
        self.git(path, "commit", "--quiet", "-m", "second")
        (path / "src" / "app.py").write_text("print('staged')\n")
        self.git(path, "add", "src/app.py")
        (path / "src" / "app.py").write_text("print('unstaged')\n")  # Partially staged.
        self.git(path, "rm", "--quiet", "gone.txt")
        (path / "later.txt").write_text("intent\n")
        self.git(path, "add", "-N", "later.txt")  # Intent to add: not committed.
        (path / "untracked.txt").write_text("not staged\n")
        return path

    def test_the_staged_path_equals_native_selection(self):
        path = self.populated()
        for argv in ((), ("-m", "message"), ("-q", "--no-verify", "--message=m")):
            for retain in (False, True):
                with self.subTest(argv=argv, retain=retain):
                    fast = self.same(path, argv, retain=retain)
                    self.assertEqual(dict(fast.context)["tree"],
                                     "sha1:" + self.git(path, "write-tree"))
        retained = dict(self.capture(path, retain=True).provenance.facts)
        self.assertIn("owned_git_blobs", retained)

    def test_unborn_detached_and_alternate_index(self):
        unborn = self.repo("unborn", commit=False)
        (unborn / "a.txt").write_text("a\n")
        self.git(unborn, "add", "a.txt")
        self.same(unborn)
        detached = self.populated("detached")
        self.git(detached, "checkout", "--quiet", "--detach")
        self.same(detached, ("-m", "detached"))
        alternate = self.populated("alternate")
        index = self.base / "alternate.index"
        self.git(alternate, "read-tree", "HEAD", env={"GIT_INDEX_FILE": str(index)})
        self.same(alternate, index=str(index))
        empty = self.repo("empty")  # Nothing staged: an empty-change commit.
        self.same(empty)

    def test_hook_capture_does_not_grow_with_unchanged_payload(self):
        rows = []
        for size in (0, 16, 64):
            path = self.repo(f"payload-{size}")
            for index in range(30):
                (path / f"f{index:02d}.py").write_text(f"x = {index}\n")
            if size:
                (path / "big.bin").write_bytes(os.urandom(size * MiB))
            self.git(path, "add", ".")
            self.git(path, "commit", "--quiet", "-m", "payload")
            (path / "f00.py").write_text("x = 'changed'\n")
            self.git(path, "add", "f00.py")
            with Git() as seen:
                self.capture(path)  # As the pre-commit hook does: argv (), retain=False.
            rows.append((len(seen.processes), seen.output))
            with self.subTest(size=size):
                # Presence is checked (--batch-check); no object bytes are read.
                self.assertFalse(any("--batch" in p for p in seen.processes))
                self.assertLess(seen.output, 64 * 1024)  # No payload bytes.
        self.assertEqual(len({count for count, _ in rows}), 1)  # Same processes per size.
        self.assertLess(rows[0][0], 40)  # 96 before 30.07.

    def test_amend_and_selection_modes_still_use_native_git(self):
        path = self.populated("modes")
        for argv in (("-a", "-m", "all"), ("--amend", "--no-edit"), ("-m", "p", "--", "src")):
            with self.subTest(argv=argv), Git() as seen:
                self.capture(path, argv)
            self.assertTrue(any("--batch" in p for p in seen.processes))

    def test_discovery_falls_back_when_a_path_contains_a_newline(self):
        from ledgislate.adapters.git.discovery import discover
        path = self.repo("line\nbreak")
        with Git() as seen:
            context = discover(path)
        self.assertEqual((context.observed.worktree, context.index),
                         (str(path), str(path / ".git" / "index")))
        # The batched query, then each query alone, then the top level and HEAD.
        self.assertEqual(len(seen.processes), 1 + 5 + 1 + 2)
        plain = self.repo("plain")
        with Git() as seen:
            discover(plain)
        self.assertEqual(len(seen.processes), 1 + 1 + 2)

    def test_a_missing_object_is_refused_like_native_git(self):
        path = self.repo("missing")
        (path / "a.txt").write_text("will vanish\n")
        self.git(path, "add", "a.txt")
        blob = self.git(path, "rev-parse", ":a.txt")
        (path / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        refusals = []
        for native in (False, True):
            with self.assertRaises(Exception) as caught:
                self.capture(path, native=native)
            refusals.append((type(caught.exception).__name__, str(caught.exception)))
        self.assertEqual(refusals[0], refusals[1])


if __name__ == "__main__":
    unittest.main()
