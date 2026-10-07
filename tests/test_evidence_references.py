"""Reference-only evidence against real files that move, change and vanish."""

import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import digest_bytes, new_id
from ledgislate.storage.evidence import capture_file
from ledgislate.storage.files import create_root
from ledgislate.storage.references import (add_reference, read_reference, require, status)


def cid(number):
    return new_id("capture", number.to_bytes(16, "big"))


class References(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-references-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = create_root(self.base / "state")
        self.report = self.base / "report.xml"
        self.report.write_bytes(b"<testsuite failures='0'/>")

    def state(self, number):
        current = status(self.root, cid(number))
        return current.ownership, current.availability

    def test_reference_records_locator_digest_and_identity_but_owns_no_bytes(self):
        record = add_reference(self.root, cid(1), str(self.report))
        self.assertEqual((record.digest, record.size),
                         (digest_bytes(b"<testsuite failures='0'/>"), 25))
        self.assertEqual(read_reference(self.root, cid(1)), record)
        self.assertFalse((self.root.path / "objects" / "sha256").exists()
                         and os.listdir(self.root.path / "objects" / "sha256"))
        self.assertEqual(self.state(1), ("external", "external_available"))
        capture_file(self.root, cid(2), self.report)
        self.assertEqual(self.state(2), ("owned", "owned_original"))

    def test_moved_deleted_changed_and_exchanged_files(self):
        add_reference(self.root, cid(1), str(self.report))
        self.report.rename(self.base / "moved.xml")
        self.assertEqual(self.state(1), ("external", "external_missing"))
        (self.base / "moved.xml").rename(self.report)
        self.assertEqual(self.state(1), ("external", "external_available"))
        self.report.write_bytes(b"<testsuite failures='3'/>")
        self.assertEqual(self.state(1), ("external", "external_changed"))
        replacement = self.base / "replacement.xml"
        # Allocate while the original inode is still live. Unlinking first can
        # let the filesystem recycle its inode, which is not a file exchange
        # under the reference's recorded (device, inode) identity contract.
        replacement.write_bytes(b"<testsuite failures='0'/>")
        info = replacement.stat()
        self.assertNotEqual((info.st_dev, info.st_ino), read_reference(self.root, cid(1)).identity)
        self.report.unlink()
        replacement.rename(self.report)
        current = status(self.root, cid(1))
        self.assertEqual((current.availability, current.detail),
                         ("external_available", "same bytes at a different file"))
        self.report.unlink()
        self.report.mkdir()
        self.assertEqual(self.state(1), ("external", "external_unreadable"))

    def test_permission_loss_is_unreadable_not_missing(self):
        add_reference(self.root, cid(1), str(self.report))
        os.chmod(self.report, 0o000)
        self.assertEqual(self.state(1), ("external", "external_unreadable"))
        os.chmod(self.report, 0o600)
        locked = self.base / "locked"
        locked.mkdir()
        inner = locked / "r.txt"
        inner.write_bytes(b"x")
        add_reference(self.root, cid(2), str(inner))
        os.chmod(locked, 0o000)
        self.addCleanup(os.chmod, locked, 0o700)
        self.assertEqual(self.state(2), ("external", "external_unreadable"))

    def test_absent_digests_and_remote_locators_are_never_verified_or_fetched(self):
        add_reference(self.root, cid(1), str(self.report), digest=False)
        self.assertEqual(self.state(1), ("external", "external_unverified"))
        with mock.patch.object(socket, "socket", side_effect=AssertionError("network used")):
            add_reference(self.root, cid(2), "https://ci.example.invalid/run/7/report.xml",
                          digest=False)
            self.assertEqual(self.state(2), ("external", "external_unverified"))
            with self.assertRaisesRegex(InvalidRequest, "nothing is fetched"):
                add_reference(self.root, cid(3), "https://ci.example.invalid/x")
            add_reference(self.root, cid(4), "file://remote-host/share/x", digest=False)
            self.assertEqual(self.state(4)[1], "external_unverified")
        add_reference(self.root, cid(5), self.report.as_uri())
        self.assertEqual(self.state(5), ("external", "external_available"))

    def test_attachments_are_read_not_executed(self):
        script = self.base / "evidence.sh"
        marker = self.base / "marker"
        script.write_bytes(f"#!/bin/sh\ntouch {marker}\n".encode())
        os.chmod(script, 0o755)
        add_reference(self.root, cid(1), str(script))
        status(self.root, cid(1))
        capture_file(self.root, cid(2), script)
        self.assertFalse(marker.exists())

    def test_gates_requiring_retained_or_verified_evidence_refuse_references(self):
        add_reference(self.root, cid(1), str(self.report))
        add_reference(self.root, cid(2), str(self.report), digest=False)
        capture_file(self.root, cid(3), self.report)
        with self.assertRaisesRegex(InvalidRequest, "requires retained evidence"):
            require(self.root, cid(1), retained=True)
        self.assertEqual(require(self.root, cid(1), verified=True).availability,
                         "external_available")
        with self.assertRaisesRegex(InvalidRequest, "external_unverified"):
            require(self.root, cid(2), verified=True)
        self.assertEqual(require(self.root, cid(3), retained=True, verified=True).availability,
                         "owned_original")
        self.report.unlink()
        with self.assertRaisesRegex(InvalidRequest, "external_missing"):
            require(self.root, cid(1), verified=True)
        self.assertEqual(require(self.root, cid(3), retained=True).ownership, "owned")
        self.assertEqual(require(self.root, cid(2)).availability, "external_missing")

    def test_owned_evidence_reports_corrupt_and_missing_distinctly(self):
        record = capture_file(self.root, cid(1), self.report)
        stored = self.root.path / "objects" / "sha256" / record.object.hex
        stored.write_bytes(b"tampered")
        self.assertEqual(self.state(1), ("owned", "corrupt"))
        stored.unlink()
        self.assertEqual(self.state(1), ("owned", "missing"))
        with self.assertRaisesRegex(InvalidRequest, "missing"):
            require(self.root, cid(1), retained=True)

    def test_invalid_requests(self):
        for arguments in ((cid(1), "relative/path"), (cid(1), ""), (cid(1), "a\nb"),
                          (new_id("result", bytes(16)), str(self.report))):
            with self.assertRaises(InvalidRequest):
                add_reference(self.root, *arguments)
        add_reference(self.root, cid(1), str(self.report))
        with self.assertRaisesRegex(Conflict, "already exists"):
            add_reference(self.root, cid(1), str(self.report))
        os.mkfifo(self.base / "pipe")
        with self.assertRaisesRegex(InvalidRequest, "not a regular file"):
            add_reference(self.root, cid(2), str(self.base / "pipe"))
        with self.assertRaisesRegex(InvalidRequest, "no capture or reference"):
            status(self.root, cid(9))


if __name__ == "__main__":
    unittest.main()
