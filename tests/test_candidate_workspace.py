"""Workspace and file-set capture on a real filesystem and real Git repositories.

Drift during capture is produced by a real concurrent writer thread or by
changing files between the two observation passes through a hook on the
production read path; expected identities are hashlib digests of literal bytes.
"""

import hashlib
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.files import workspace
from ledgislate.adapters.files.workspace import (capture_fileset, capture_workspace,
                                                 verify_unchanged)
from ledgislate.domain.contracts import Gate, Projection, Qualification, Result, evaluate
from ledgislate.domain.errors import InvalidRequest, UnsupportedCapability
from ledgislate.storage.files import create_root
from test_candidate_discovery import GitFixture, ident

CID = ident("candidate", 1)


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


class FileSets(GitFixture):
    def tree(self):
        base = self.base / "work"
        (base / "src" / "pkg").mkdir(parents=True)
        (base / "src" / "pkg" / "a.py").write_bytes(b"a\n")
        (base / "src" / "run").write_bytes(b"#!/bin/sh\n")
        os.chmod(base / "src" / "run", 0o755)
        os.symlink("pkg/a.py", base / "src" / "link")
        os.symlink("pkg", base / "src" / "dirlink")
        (base / "other.txt").write_bytes(b"not declared\n")
        return base

    def test_declared_inputs_are_inventoried_exactly(self):
        base = self.tree()
        captured = capture_fileset(CID, base, ("src", "missing.cfg"))
        rows = [(e.path, e.type, e.mode, e.identity) for e in captured.inventory.entries]
        self.assertEqual(rows, [
            (b"missing.cfg", "absent", "000000", ""),
            (b"src/dirlink", "symlink", "120000", sha(b"pkg")),
            (b"src/link", "symlink", "120000", sha(b"pkg/a.py")),
            (b"src/pkg/a.py", "file", "100644", sha(b"a\n")),
            (b"src/run", "file", "100755", sha(b"#!/bin/sh\n"))])
        self.assertTrue(captured.inventory.complete)
        self.assertEqual((captured.kind, captured.provenance.consistency), ("fileset", "observation"))

    def test_external_named_inputs_are_separate_entries(self):
        base = self.tree()
        outside = self.base / "settings.toml"
        outside.write_bytes(b"x = 1\n")
        captured = capture_fileset(CID, base, ("src/run",), externals=(("settings", str(outside)),))
        self.assertEqual([(e.path, e.identity) for e in captured.inventory.entries],
                         [(b":external/settings", sha(b"x = 1\n")),
                          (b"src/run", sha(b"#!/bin/sh\n"))])
        for bad in ((("settings", "relative"),), (("not a name", str(outside)),),
                    (("a", str(outside)), ("a", str(outside)))):
            with self.assertRaises(InvalidRequest):
                capture_fileset(CID, base, ("src",), externals=bad)

    def test_snapshot_mode_retains_the_hashed_bytes(self):
        base = self.tree()
        store = create_root(self.base / "state")
        captured = capture_fileset(CID, base, ("src",), store=store)
        self.assertEqual(captured.provenance.consistency, "immutable")
        stored = {(store.path / "objects" / "sha256" / name).read_bytes()
                  for name in os.listdir(store.path / "objects" / "sha256")}
        # File bytes and symlink targets are both retained.
        self.assertEqual(stored, {b"a\n", b"#!/bin/sh\n", b"pkg/a.py", b"pkg"})

    def test_change_between_passes_is_unknown_not_unchanged(self):
        base = self.tree()
        original = workspace._pass
        calls = []

        def edit_between(*arguments):
            result = original(*arguments)
            calls.append(1)
            if len(calls) == 1:
                (base / "src" / "pkg" / "a.py").write_bytes(b"edited\n")
                (base / "src" / "new.py").write_bytes(b"added\n")
            return result

        with mock.patch.object(workspace, "_pass", edit_between):
            captured = capture_fileset(CID, base, ("src",))
        self.assertFalse(captured.inventory.complete)
        self.assertEqual(captured.inventory.unknown,
                         ("src/new.py: appeared or disappeared during capture",
                          "src/pkg/a.py: changed during capture"))
        self.assertNotIn(b"src/pkg/a.py", [e.path for e in captured.inventory.entries])
        admitted = captured.admitted()
        inputs = Projection((("src", "x"),))
        value = Qualification("q", admitted, "p", (Gate("unit", 0, inputs, selected="r"),),
                              (Result("r", "unit", admitted.id, 0, "passed", inputs),))
        self.assertEqual(evaluate(value).gates[0].applicability, "unknown")

    def test_aba_change_between_passes_is_detected_by_change_time(self):
        base = self.tree()
        target = base / "src" / "pkg" / "a.py"
        original = workspace._pass
        calls = []

        def aba(*arguments):
            result = original(*arguments)
            calls.append(1)
            if len(calls) == 1:
                # Same bytes and size as before. Detection relies on the change
                # time advancing, so repeat until the filesystem's timestamp
                # granule (a kernel tick on ext4) has actually moved.
                before = target.stat().st_ctime_ns
                deadline = time.monotonic() + 5
                while target.stat().st_ctime_ns == before and time.monotonic() < deadline:
                    target.write_bytes(b"temporary\n")
                    target.write_bytes(b"a\n")
                self.assertNotEqual(target.stat().st_ctime_ns, before)
            return result

        with mock.patch.object(workspace, "_pass", aba):
            captured = capture_fileset(CID, base, ("src",))
        self.assertEqual(captured.inventory.unknown, ("src/pkg/a.py: changed during capture",))

    def test_concurrent_writer_never_yields_a_complete_wrong_inventory(self):
        base = self.tree()
        target = base / "src" / "pkg" / "a.py"
        before = capture_fileset(CID, base, ("src",))
        self.assertTrue(before.inventory.complete)
        self.assertEqual(next(e.identity for e in before.inventory.entries
                              if e.path == b"src/pkg/a.py"), sha(b"a\n"))

        stop = threading.Event()
        write_requested = threading.Event()
        write_completed = threading.Event()
        written = []
        errors = []

        def writer():
            try:
                while True:
                    if not write_requested.wait(5):
                        errors.append("writer timed out waiting for a capture boundary")
                        write_completed.set()
                        return
                    write_requested.clear()
                    if stop.is_set():
                        return
                    value = b"version %d\n" % (len(written) + 1)
                    target.write_bytes(value)
                    written.append(value)
                    write_completed.set()
            except Exception as error:
                errors.append(repr(error))
                write_completed.set()

        original = workspace._pass
        passes = 0

        def capture_boundary(*arguments):
            nonlocal passes
            result = original(*arguments)
            passes += 1
            if passes % 2:
                # The first real observation is complete before the separate
                # writer changes the file; the second starts after that write.
                write_completed.clear()
                write_requested.set()
                self.assertTrue(write_completed.wait(5), "writer did not complete its change")
                self.assertEqual(errors, [])
            return result

        thread = threading.Thread(target=writer, daemon=True)
        thread.start()
        try:
            with mock.patch.object(workspace, "_pass", capture_boundary):
                results = [capture_fileset(CID, base, ("src",)) for _ in range(20)]
        finally:
            stop.set()
            write_requested.set()
            thread.join(5)
        self.assertFalse(thread.is_alive(), "writer did not stop")
        self.assertEqual(errors, [])
        self.assertEqual(passes, 40)
        self.assertEqual(written, [b"version %d\n" % number for number in range(1, 21)])
        for captured in results:
            self.assertFalse(captured.inventory.complete)
            self.assertEqual(captured.inventory.unknown,
                             ("src/pkg/a.py: changed during capture",))
            self.assertNotIn(b"src/pkg/a.py", [e.path for e in captured.inventory.entries])
        after = capture_fileset(CID, base, ("src",))
        self.assertTrue(after.inventory.complete)
        self.assertEqual(next(e.identity for e in after.inventory.entries
                              if e.path == b"src/pkg/a.py"), sha(b"version 20\n"))

    def test_special_and_unreadable_files_are_unknown(self):
        base = self.tree()
        os.mkfifo(base / "src" / "pipe")
        (base / "src" / "secret").write_bytes(b"x")
        os.chmod(base / "src" / "secret", 0o000)
        captured = capture_fileset(CID, base, ("src",))
        self.assertEqual(captured.inventory.unknown,
                         ("src/pipe: is a special file",
                          "src/secret: cannot read: Permission denied"))

    def test_verify_unchanged_reports_drift_after_a_check(self):
        base = self.tree()
        captured = capture_fileset(CID, base, ("src",))
        self.assertEqual(verify_unchanged(captured, base), ())
        (base / "src" / "pkg" / "a.py").write_bytes(b"changed by the check\n")
        (base / "src" / "generated").write_bytes(b"new\n")
        os.unlink(base / "src" / "link")
        self.assertEqual(verify_unchanged(captured, base),
                         ("src/generated", "src/link", "src/pkg/a.py"))

    def test_invalid_requests(self):
        base = self.tree()
        for includes in ((), ("/abs",), ("../up",), ("a/./b",), (":external/x",), "src"):
            with self.subTest(includes=includes):
                with self.assertRaises(InvalidRequest):
                    capture_fileset(CID, base, includes)
        with self.assertRaises(InvalidRequest):
            capture_fileset(CID, "relative", ("src",))
        with self.assertRaises(InvalidRequest):
            capture_fileset(CID, base, ("src",), store=str(self.base))


class Workspaces(GitFixture):
    def workspace(self):
        path = self.repo()
        (path / ".gitignore").write_text("fixtures/\n*.log\n")
        (path / "tracked.py").write_text("t\n")
        self.git(path, "add", ".")
        self.git(path, "commit", "--quiet", "-m", "more")
        (path / "tracked.py").write_text("unstaged edit\n")
        (path / "untracked.py").write_text("u\n")
        (path / "fixtures").mkdir()
        (path / "fixtures" / "data.bin").write_bytes(b"\x00ignored fixture")
        (path / "run.log").write_text("log\n")
        os.unlink(path / "file.txt")
        return path

    def paths(self, captured):
        return {e.path: e for e in captured.inventory.entries}

    def test_tracked_only_by_default_with_excluded_files_named(self):
        path = self.workspace()
        captured = capture_workspace(CID, path)
        entries = self.paths(captured)
        self.assertEqual(sorted(entries), [b".gitignore", b"file.txt", b"tracked.py"])
        self.assertEqual(entries[b"tracked.py"].identity, sha(b"unstaged edit\n"))
        self.assertEqual(entries[b"file.txt"].type, "absent")
        facts = dict(captured.provenance.facts)
        self.assertEqual(sorted(bytes.fromhex(x) for x in facts["excluded_present"].split(",")),
                         [b"fixtures/data.bin", b"run.log", b"untracked.py"])
        self.assertEqual((captured.kind, captured.provenance.consistency, facts["untracked"],
                          facts["ignored"]), ("git.workspace", "observation", "false", "false"))
        self.assertTrue(captured.inventory.complete)

    def test_untracked_and_ignored_inputs_only_when_declared(self):
        path = self.workspace()
        with_untracked = self.paths(capture_workspace(CID, path, untracked=True))
        self.assertIn(b"untracked.py", with_untracked)
        self.assertNotIn(b"fixtures/data.bin", with_untracked)
        everything = capture_workspace(CID, path, untracked=True, ignored=True)
        self.assertEqual(self.paths(everything)[b"fixtures/data.bin"].identity,
                         sha(b"\x00ignored fixture"))
        self.assertEqual(dict(everything.provenance.facts)["excluded_present"], "")
        self.assertNotEqual(everything.content_id,
                            capture_workspace(CID, path).content_id)

    def test_workspace_capture_leaves_the_repository_unchanged(self):
        from test_storage_files import listing
        path = self.workspace()
        before = (listing(path), (path / ".git" / "index").read_bytes())
        capture_workspace(CID, path, untracked=True, ignored=True)
        self.assertEqual((listing(path), (path / ".git" / "index").read_bytes()), before)

    def test_bare_repository_is_unsupported(self):
        bare = self.base / "bare.git"
        self.git(self.base, "init", "--quiet", "--bare", str(bare))
        with self.assertRaises(UnsupportedCapability):
            capture_workspace(CID, bare)


if __name__ == "__main__":
    unittest.main()
