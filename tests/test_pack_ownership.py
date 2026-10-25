"""Orphan cleanup never deletes a live pack (28.01)."""

import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import Conflict, StorageFailure
from ledgislate.domain.identity import new_id, parse_digest
from ledgislate.storage import representations
from ledgislate.storage.evidence import capture_file
from ledgislate.storage.files import FileOps, create_root
from ledgislate.storage.representations import (drop_packed, pack_objects, recover_packs,
                                                representation, sweep_orphan_packs,
                                                verify_object)
from ledgislate.storage.snapshots import snapshot


class Crash(Exception):
    """Stands in for a process that dies at a checkpoint."""


class Ownership(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="ledgislate packs "))
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.root = create_root(self.base / "state")
        self.objects = []
        for number in range(1, 4):
            path = self.base / f"input-{number}"
            path.write_bytes(os.urandom(4000) + b"report" * number * 500)
            record = capture_file(self.root, new_id("capture", number.to_bytes(16, "big")),
                                  str(path))
            self.objects.append(record.object)

    def packs(self):
        folder = self.root.path / "packs"
        return sorted(os.listdir(folder)) if folder.is_dir() else []

    def intact(self):
        for digest in self.objects:
            verify_object(self.root, digest)

    def test_a_sweep_that_looked_before_the_pack_published_keeps_it(self):
        """The reviewed race: the sweeper looks, a pack publishes, then the sweeper locks."""
        real = representations.acquire_writer_lock
        state = {"raced": False}
        (self.root.path / "packs").mkdir(mode=0o700)  # Another pack's directory exists.

        def lock(root, **kwargs):
            if not state["raced"] and threading.current_thread() is threading.main_thread():
                state["raced"] = True
                # Between any earlier look and this lock, a whole pack publishes
                # its locators and removes its loose originals.
                worker = threading.Thread(target=pack_objects, args=(self.root, self.objects),
                                          kwargs={"pack": "live"})
                worker.start()
                worker.join()
            return real(root, **kwargs)

        representations.acquire_writer_lock = lock
        try:
            removed = sweep_orphan_packs(self.root)
        finally:
            representations.acquire_writer_lock = real
        self.assertTrue(state["raced"])
        self.assertEqual(removed, [])
        self.assertEqual(self.packs(), ["live.pack"])
        self.assertEqual({representation(self.root, d) for d in self.objects}, {"packed"})
        self.intact()
        self.assertEqual(snapshot(self.root).problems, ())

    def test_a_sweep_at_every_phase_of_a_live_pack_keeps_it(self):
        for phase in ("after:intent", "after:write", "after:pack", "after:locators",
                      "after:unlink"):
            with self.subTest(phase=phase):
                pack = "p" + phase.split(":")[1]
                swept = []

                def sweep():
                    try:
                        swept.append(sweep_orphan_packs(self.root))
                    except Conflict:  # The writer lock is held: it refuses, never guesses.
                        swept.append("refused")

                def checkpoint(name, phase=phase):
                    if name == phase and not swept:
                        # A concurrent sweeper runs here, in another thread.
                        worker = threading.Thread(target=sweep)
                        worker.start()
                        worker.join(timeout=30)

                done = pack_objects(self.root, self.objects, pack=pack, checkpoint=checkpoint)
                locked = phase in ("after:locators", "after:unlink")
                self.assertEqual(swept, ["refused"] if locked else [[]])
                self.assertEqual(sweep_orphan_packs(self.root), [])
                if done["members"]:
                    self.assertIn(f"{pack}.pack", self.packs())
                self.intact()
                # Unpack again for the next phase: restore loose copies from the pack.
                self.restore()

    def restore(self):
        from ledgislate.storage.publication import _object_path
        from ledgislate.storage.representations import read_object
        for digest in self.objects:
            if representation(self.root, digest) == "packed":
                data = read_object(self.root, digest)
                _object_path(self.root, digest).write_bytes(data)
        drop_packed(self.root, self.objects)
        sweep_orphan_packs(self.root)

    def test_death_while_writing_rolls_back_with_originals_intact(self):
        for phase in ("after:intent", "after:write"):
            with self.subTest(phase=phase):
                def checkpoint(name, phase=phase):
                    if name == phase:
                        raise Crash(phase)

                with self.assertRaises(Crash):
                    pack_objects(self.root, self.objects, pack="dying", checkpoint=checkpoint)
                self.assertIn("dying.intent.json", self.packs())
                # The owned pack is never an orphan, however long recovery waits.
                self.assertEqual(sweep_orphan_packs(self.root), [])
                self.assertEqual(recover_packs(self.root),
                                 {"finished": [], "rolled_back": ["dying"]})
                self.assertEqual(self.packs(), [])
                self.assertEqual({representation(self.root, d) for d in self.objects},
                                 {"loose"})
                self.intact()

    def test_a_failed_write_publishes_nothing_and_releases_its_intent(self):
        class Full(FileOps):
            calls = 0

            @staticmethod
            def write(descriptor, data):
                Full.calls += 1
                if Full.calls > 3:
                    raise OSError(28, "No space left on device")
                return os.write(descriptor, data)

        with self.assertRaises(StorageFailure):
            pack_objects(self.root, self.objects, pack="full", ops=Full())
        self.assertEqual(self.packs(), [])
        self.assertEqual(recover_packs(self.root), {"finished": [], "rolled_back": []})
        self.intact()

    def test_an_orphan_pack_is_still_swept(self):
        folder = self.root.path / "packs"
        folder.mkdir(mode=0o700)
        (folder / "orphan.pack").write_bytes(b"left by an interrupted rewrite")
        self.assertEqual(sweep_orphan_packs(self.root), ["orphan"])
        self.assertEqual(self.packs(), [])

    def test_an_interrupted_rewrite_is_dropped_or_finished_safely(self):
        pack_objects(self.root, self.objects, pack="first")
        doomed, kept = self.objects[0], self.objects[1:]
        real = representations._phase

        for stop, outcome in (("written", "rolled_back"), ("located", "finished")):
            with self.subTest(stop=stop):
                def phase(root, pack, name, members, ops, stop=stop):
                    real(root, pack, name, members, ops)
                    if name == stop and pack != "first":
                        raise Crash(stop)

                representations._phase = phase
                try:
                    with self.assertRaises(Crash):
                        drop_packed(self.root, [doomed])
                finally:
                    representations._phase = real
                self.assertEqual(sweep_orphan_packs(self.root), [])  # Both packs owned or named.
                result = recover_packs(self.root)
                self.assertEqual(len(result[outcome]), 1)
                for digest in kept:
                    verify_object(self.root, digest)
                if stop == "written":
                    verify_object(self.root, doomed)  # Still in the first pack.
        sweep_orphan_packs(self.root)
        for digest in kept:
            verify_object(self.root, digest)
        self.assertEqual(snapshot(self.root).problems, ())


if __name__ == "__main__":
    unittest.main()
