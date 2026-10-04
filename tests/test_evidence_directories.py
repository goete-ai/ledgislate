"""Directory evidence: complete manifests of owned objects on a real filesystem."""

import hashlib
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest
from ledgislate.domain.identity import new_id
from ledgislate.storage import evidence
from ledgislate.storage.evidence import (capture_directory, colliding, directory_manifest,
                                         read_capture)
from ledgislate.storage.files import create_root
from test_storage_files import Failing


def cid(number):
    return new_id("capture", number.to_bytes(16, "big"))


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


class Directories(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-dir-evidence-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = create_root(self.base / "state")
        self.reports = self.base / "reports"
        (self.reports / "unit" / "deep").mkdir(parents=True)
        (self.reports / "unit" / "deep" / "case.xml").write_bytes(b"<case/>")
        (self.reports / "unit" / "zero.txt").write_bytes(b"")
        (self.reports / "empty").mkdir()
        (self.reports / "tool").write_bytes(b"#!/bin/sh\n")
        os.chmod(self.reports / "tool", 0o755)
        os.symlink("unit/deep/case.xml", self.reports / "latest")
        (self.reports / "line\nbreak.txt").write_bytes(b"n")

    def rows(self, manifest):
        return [(bytes.fromhex(p), kind, mode, identity, size)
                for p, kind, mode, identity, size in manifest["entries"]]

    def test_manifest_lists_every_entry_and_empty_directory(self):
        record = capture_directory(self.root, cid(1), self.reports)
        manifest = directory_manifest(self.root, read_capture(self.root, cid(1)))
        self.assertEqual(self.rows(manifest), [
            (b"latest", "symlink", "120000", sha(b"unit/deep/case.xml"), 18),
            (b"line\nbreak.txt", "file", "100644", sha(b"n"), 1),
            (b"tool", "file", "100755", sha(b"#!/bin/sh\n"), 10),
            (b"unit/deep/case.xml", "file", "100644", sha(b"<case/>"), 7),
            (b"unit/zero.txt", "file", "100644", sha(b""), 0)])
        self.assertEqual(manifest["empty_directories"], [b"empty".hex()])
        self.assertEqual((record.kind, record.size), ("directory", 18))
        without = capture_directory(self.root, cid(2), self.reports, empty_directories=False)
        self.assertEqual(directory_manifest(self.root, without)["empty_directories"], [])
        self.assertNotEqual(without.object, record.object)

    def test_deep_tree(self):
        path = self.reports
        for depth in range(60):
            path = path / f"d{depth}"
        path.mkdir(parents=True)
        (path / "leaf").write_bytes(b"leaf")
        record = capture_directory(self.root, cid(1), self.reports)
        self.assertIn(sha(b"leaf"), [row[3] for row in self.rows(
            directory_manifest(self.root, record))])

    def test_escaping_links_and_special_files_are_refused(self):
        for index, target in enumerate(("../outside", "/etc/passwd", "unit/../../x")):
            link = self.reports / f"escape{index}"
            os.symlink(target, link)
            with self.subTest(target=target):
                with self.assertRaisesRegex(InvalidRequest, "points outside the directory"):
                    capture_directory(self.root, cid(1), self.reports)
            link.unlink()
        os.mkfifo(self.reports / "pipe")
        with self.assertRaisesRegex(InvalidRequest, "pipe is a special file"):
            capture_directory(self.root, cid(1), self.reports)
        self.assertFalse((self.root.path / "staging" / f"{cid(1)}.json").exists())

    def test_hard_links_are_recorded(self):
        os.link(self.reports / "tool", self.reports / "unit" / "tool-copy")
        manifest = directory_manifest(self.root, capture_directory(self.root, cid(1), self.reports))
        self.assertEqual(manifest["hard_links"], [sorted([b"tool".hex(), b"unit/tool-copy".hex()])])

    def test_case_and_normalization_collisions_are_detected(self):
        self.assertEqual(colliding((b"Report.xml", b"report.XML", b"other")),
                         ((b"Report.xml", b"report.XML"),))
        self.assertEqual(colliding(("caf\u00e9".encode(), "cafe\u0301".encode())),
                         (("cafe\u0301".encode(), "caf\u00e9".encode()),))
        self.assertEqual(colliding((b"a", b"b")), ())
        original = evidence.colliding
        evidence.colliding = lambda paths: ((b"tool", b"TOOL"),)
        try:
            with self.assertRaisesRegex(InvalidRequest, "collide ignoring case"):
                capture_directory(self.root, cid(1), self.reports)
        finally:
            evidence.colliding = original

    def test_population_change_during_capture_is_refused(self):
        original = evidence._store
        calls = []

        def store(*arguments, **options):
            calls.append(1)
            if len(calls) == 2:
                (self.reports / "unit" / "late.xml").write_bytes(b"late")
            return original(*arguments, **options)

        evidence._store = store
        try:
            with self.assertRaisesRegex(Conflict, "changed while it was being captured"):
                capture_directory(self.root, cid(1), self.reports)
        finally:
            evidence._store = original
        self.assertFalse((self.root.path / "staging" / f"{cid(1)}.json").exists())

    def test_deleted_and_changed_files_during_reading_are_refused(self):
        for action in ("change", "delete"):
            class Racing(Failing):
                done = False

                def read(self, descriptor, size, action=action):
                    chunk = super().read(descriptor, size)
                    target = self_.reports / "unit" / "deep" / "case.xml"
                    if not self.done and chunk == b"<case/>":
                        self.done = True
                        if action == "change":
                            target.write_bytes(b"<case result='fail'/>")
                        else:
                            target.unlink()
                    return chunk

            self_ = self
            with self.subTest(action=action):
                with self.assertRaises(Conflict):
                    capture_directory(self.root, cid(1), self.reports, ops=Racing())
            (self.reports / "unit" / "deep" / "case.xml").write_bytes(b"<case/>")

    def test_real_concurrent_writer_never_yields_a_complete_capture_of_mixed_state(self):
        target = self.reports / "unit" / "deep" / "case.xml"
        stop = threading.Event()

        def writer():
            count = 0
            while not stop.is_set():
                count += 1
                target.write_bytes(b"<case n='%d'/>" % count)

        thread = threading.Thread(target=writer)
        thread.start()
        outcomes = []
        try:
            for number in range(20):
                try:
                    record = capture_directory(self.root, cid(number + 1), self.reports)
                    outcomes.append(directory_manifest(self.root, record))
                except Conflict:
                    outcomes.append(None)
        finally:
            stop.set()
            thread.join()
        self.assertIn(None, outcomes)
        for manifest in filter(None, outcomes):
            row = next(r for r in self.rows(manifest) if r[0] == b"unit/deep/case.xml")
            stored = (self.root.path / "objects" / "sha256" / row[3][7:]).read_bytes()
            self.assertEqual(sha(stored), row[3])

    def test_limit_tampering_and_bad_requests(self):
        with self.assertRaisesRegex(InvalidRequest, "exceeds"):
            capture_directory(self.root, cid(1), self.reports, limit=10)
        record = capture_directory(self.root, cid(2), self.reports)
        manifest = directory_manifest(self.root, record)
        case = next(r for r in self.rows(manifest) if r[0] == b"unit/deep/case.xml")
        (self.root.path / "objects" / "sha256" / case[3][7:]).write_bytes(b"tampered")
        with self.assertRaisesRegex(IntegrityFailure, "missing or altered"):
            directory_manifest(self.root, record)
        for path in ("relative", self.reports / "tool", self.reports / "latest"):
            with self.assertRaises(InvalidRequest):
                capture_directory(self.root, cid(3), path)


if __name__ == "__main__":
    unittest.main()
