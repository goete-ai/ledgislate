"""Candidate observation and materialization with bounded memory (30.10)."""

import os
from pathlib import Path
import sys
import tracemalloc
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.files import materialize as module
from ledgislate.adapters.files.materialize import materialize
from ledgislate.adapters.files.workspace import capture_fileset, observe
from ledgislate.adapters.git.staged import capture_staged
from ledgislate.storage.files import create_root
from test_candidate_discovery import GitFixture, ident

MiB = 1 << 20
BOUND = 6 * MiB  # A few chunks of 1 MiB, whatever the file or candidate size.


def peak(action):
    tracemalloc.start()
    try:
        result = action()
        return result, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


class Streaming(GitFixture):
    def setUp(self):
        super().setUp()
        self.store = create_root(self.base / "state")

    def tree(self, name, files):
        base = self.base / name
        (base / "src").mkdir(parents=True)
        for path, data in files.items():
            (base / "src" / path).write_bytes(data)
        return base

    def test_observation_memory_does_not_grow_with_file_size(self):
        for size in (8, 32, 64):
            base = self.tree(f"observe-{size}", {"big.bin": os.urandom(size * MiB)})
            for store in (None, self.store):
                with self.subTest(size=size, store=store is not None):
                    (inventory, _), traced = peak(lambda: observe(base, ("src",), store=store))
                    self.assertTrue(inventory.complete)
                    self.assertLess(traced, BOUND)  # 2 x size (4 x with a store) before 30.10.
            # The retained object is the observed bytes, staged once.
            entry = inventory.entries[0]
            stored = self.store.path / "objects" / "sha256" / entry.identity.split(":", 1)[1]
            self.assertEqual(stored.stat().st_size, size * MiB)

    def test_store_materialization_memory_does_not_grow_with_the_candidate(self):
        blob = os.urandom(4 * MiB)
        for copies in (4, 16, 32):  # 16, 64 and 128 MiB of logical files.
            base = self.tree(f"files-{copies}", {f"f{index:02d}.bin": blob
                                                 for index in range(copies)})
            candidate = capture_fileset(ident("candidate", copies), base, ("src",),
                                        store=self.store)
            reads = []
            real = module._file_chunks

            def counted(path):
                reads.append(Path(os.fsdecode(path)).parent.name)
                return real(path)

            out = self.base / f"out-{copies}"
            with self.subTest(copies=copies), mock.patch.object(module, "_file_chunks", counted):
                receipt, traced = peak(lambda: materialize(candidate, out, store=self.store))
                self.assertEqual(len(receipt.entries), copies)
                self.assertLess(traced, BOUND)  # Logical size + 8 MiB before 30.10.
                self.assertEqual((out / "src" / "f00.bin").read_bytes(), blob)
                # The store is read once for the shared blob; other paths copy it.
                self.assertEqual(reads.count("sha256"), 1)

    def test_git_materialization_streams_from_one_session(self):
        path = self.repo("git-big")
        (path / "big.bin").write_bytes(os.urandom(32 * MiB))
        (path / "copy.bin").write_bytes((path / "big.bin").read_bytes())
        self.git(path, "add", ".")
        candidate = capture_staged(ident("candidate", 99), path)
        sessions = []
        real = module._GitBlobs.__init__

        def counted(session, *args, **kwargs):
            sessions.append(1)
            return real(session, *args, **kwargs)

        with mock.patch.object(module._GitBlobs, "__init__", counted):
            receipt, traced = peak(lambda: materialize(candidate, self.base / "git-out",
                                                       repository=path))
        self.assertEqual(sessions, [1])
        self.assertLess(traced, BOUND)
        self.assertEqual((self.base / "git-out" / "copy.bin").read_bytes(),
                         (path / "big.bin").read_bytes())
        self.assertEqual(len(receipt.entries), 3)

    def test_a_failure_mid_materialization_publishes_nothing(self):
        base = self.tree("fail", {f"f{index}.txt": b"%d" % index for index in range(6)})
        candidate = capture_fileset(ident("candidate", 7), base, ("src",), store=self.store)
        real, calls = module._write, []

        def failing(target, chunks, mode):
            calls.append(target)
            if len(calls) == 4:
                raise OSError(28, "No space left on device")
            return real(target, chunks, mode)

        out = self.base / "failed-out"
        with mock.patch.object(module, "_write", failing), self.assertRaises(OSError):
            materialize(candidate, out, store=self.store)
        self.assertFalse(out.exists())
        self.assertEqual([p.name for p in self.base.iterdir()
                          if p.name.startswith(".ledgislate-materialize-")], [])
        # A later attempt succeeds into the same destination.
        self.assertEqual(len(materialize(candidate, out, store=self.store).entries), 6)

    def test_an_existing_destination_is_still_refused(self):
        base = self.tree("exists", {"a.txt": b"a"})
        candidate = capture_fileset(ident("candidate", 8), base, ("src",), store=self.store)
        out = self.base / "taken"
        out.mkdir()
        with self.assertRaises(FileExistsError):
            materialize(candidate, out, store=self.store)
        self.assertEqual(list(out.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
