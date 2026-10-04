"""Message, stream and file evidence captured into owned objects on disk.

Expected object identities are hashlib digests of the literal input bytes.
"""

import errno
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest, StorageFailure
from ledgislate.domain.identity import new_id
from ledgislate.storage import evidence
from ledgislate.storage.evidence import (capture_file, capture_message, capture_stream,
                                         discard, read_capture)
from ledgislate.storage.files import create_root
from test_storage_files import Failing


def cid(number):
    return new_id("capture", number.to_bytes(16, "big"))


def chunks(*parts, error=None):
    items = list(parts)

    def read(size):
        if items:
            return items.pop(0)
        if error is not None:
            raise error
        return b""
    return read


class Store(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-evidence-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = create_root(self.base / "state")

    def objects(self):
        folder = self.root.path / "objects" / "sha256"
        return sorted(os.listdir(folder)) if folder.exists() else []

    def stored(self, record):
        return (self.root.path / "objects" / "sha256" / record.object.hex).read_bytes()

    def assert_clean(self):
        leftovers = [name for folder, _, files in os.walk(self.root.path) for name in files
                     if name.startswith(".tmp-")]
        self.assertEqual(leftovers, [])


class Messages(Store):
    def test_message_is_stored_as_exact_utf8_and_the_record_holds_no_body(self):
        text = "All checks passed — résumé ✓\n"
        record = capture_message(self.root, cid(1), text)
        data = text.encode("utf-8")
        self.assertEqual((record.kind, record.size, str(record.object)),
                         ("message", len(data), "sha256:" + hashlib.sha256(data).hexdigest()))
        self.assertEqual(self.stored(record), data)
        receipt = (self.root.path / "staging" / f"{cid(1)}.json").read_bytes()
        self.assertNotIn("passed".encode(), receipt)
        self.assertEqual(read_capture(self.root, cid(1)), record)

    def test_unicode_is_not_normalized_and_invalid_text_is_refused(self):
        composed = capture_message(self.root, cid(1), "é")
        decomposed = capture_message(self.root, cid(2), "é")
        self.assertNotEqual(composed.object, decomposed.object)
        bom = capture_message(self.root, cid(3), b"\xef\xbb\xbfhi")
        self.assertEqual(self.stored(bom), b"\xef\xbb\xbfhi")
        for index, bad in enumerate((b"\xff", b"ok\xc3", b"\xed\xa0\x80", "\ud800", 7)):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidRequest):
                    capture_message(self.root, cid(10 + index), bad)
        self.assertEqual(len(self.objects()), 3)
        self.assert_clean()

    def test_utf8_split_across_chunks_is_valid(self):
        data = "✓".encode() * 3
        record = capture_stream(self.root, cid(1), chunks(data[:1], data[1:4], data[4:]),
                                text=True)
        self.assertEqual(self.stored(record), data)
        with self.assertRaisesRegex(InvalidRequest, "not valid UTF-8"):
            capture_stream(self.root, cid(2), chunks(data[:2]), text=True)

    def test_empty_evidence_requires_explicit_permission(self):
        for call in (lambda n: capture_message(self.root, cid(n), ""),
                     lambda n: capture_stream(self.root, cid(n), chunks())):
            with self.assertRaisesRegex(InvalidRequest, "empty .* refused"):
                call(1)
        self.assertEqual(self.objects(), [])
        record = capture_message(self.root, cid(1), "", allow_empty=True)
        self.assertEqual((record.size, str(record.object)),
                         (0, "sha256:" + hashlib.sha256(b"").hexdigest()))
        self.assert_clean()

    def test_identical_bytes_share_one_object_but_are_distinct_captures(self):
        first = capture_message(self.root, cid(1), "same")
        second = capture_stream(self.root, cid(2), chunks(b"same"))
        self.assertEqual(first.object, second.object)
        self.assertNotEqual((first.id, first.kind), (second.id, second.kind))
        self.assertEqual(len(self.objects()), 1)
        with self.assertRaisesRegex(Conflict, "already exists"):
            capture_message(self.root, cid(1), "different")


class Streams(Store):
    def test_binary_stream_in_chunks(self):
        parts = [bytes(range(256)) * 10, b"\x00" * 7, b"\xff\xfe"]
        record = capture_stream(self.root, cid(1), chunks(*parts))
        self.assertEqual(self.stored(record), b"".join(parts))
        self.assertEqual(dict(record.facts)["encoding"], "binary")

    def test_interrupted_stream_captures_nothing(self):
        for index, error in enumerate((OSError(errno.EIO, "Input/output error"),
                                       KeyboardInterrupt())):
            with self.subTest(error=type(error).__name__):
                expected = StorageFailure if isinstance(error, OSError) else KeyboardInterrupt
                with self.assertRaises(expected):
                    capture_stream(self.root, cid(index + 1), chunks(b"partial", error=error))
                self.assertEqual(self.objects(), [])
                self.assertFalse((self.root.path / "staging" / f"{cid(index + 1)}.json").exists())
                self.assert_clean()

    def test_limit_rejects_instead_of_truncating(self):
        with self.assertRaisesRegex(InvalidRequest, "exceeds the 10-byte limit"):
            capture_stream(self.root, cid(1), chunks(b"123456", b"78901"), limit=10)
        self.assertEqual(self.objects(), [])
        self.assert_clean()
        self.assertEqual(capture_stream(self.root, cid(2), chunks(b"1234567890"), limit=10).size, 10)

    def test_disk_failure_while_writing_captures_nothing(self):
        for call in ("write", "sync_file", "link"):
            ops = Failing(call, errno.ENOSPC)
            with self.subTest(call=call):
                with self.assertRaises(StorageFailure):
                    capture_stream(self.root, cid(1), chunks(b"payload"), ops=ops)
                self.assertEqual(self.objects(), [])
                self.assertEqual(sorted(ops.opened), sorted(ops.closed))
                self.assert_clean()

    def test_invalid_requests(self):
        for arguments in ((new_id("result", bytes(16)), chunks(b"x")), (cid(1), b"bytes"),
                          (cid(1), chunks("text"))):
            with self.assertRaises(InvalidRequest):
                capture_stream(self.root, *arguments)
        with self.assertRaises(InvalidRequest):
            capture_stream(self.root, cid(1), chunks(b"x"), limit=-1)
        with self.assertRaises(InvalidRequest):
            capture_stream(self.root.path, cid(1), chunks(b"x"))
        self.assert_clean()


class Files(Store):
    def test_file_bytes_are_owned_and_later_overwrites_do_not_change_evidence(self):
        source = self.base / "report.xml"
        source.write_bytes(b"<testsuite tests='3'/>\n")
        record = capture_file(self.root, cid(1), source)
        facts = dict(record.facts)
        self.assertEqual((facts["source"], facts["inode"]),
                         (str(source), str(os.stat(source).st_ino)))
        source.write_bytes(b"<testsuite tests='0'/>\n")
        os.unlink(source)
        self.assertEqual(self.stored(read_capture(self.root, cid(1))),
                         b"<testsuite tests='3'/>\n")

    def test_large_file_is_streamed_in_bounded_chunks(self):
        source = self.base / "large.bin"
        block = os.urandom(1 << 16)
        with open(source, "wb") as stream:
            for _ in range(64 * 16):  # 64 MiB
                stream.write(block)
        sizes = []
        original = evidence._ingest

        def watched(root, capture, kind, read, **options):
            def wrapped(size):
                chunk = read(size)
                sizes.append(len(chunk))
                return chunk
            return original(root, capture, kind, wrapped, **options)

        evidence._ingest = watched
        try:
            record = capture_file(self.root, cid(1), source)
        finally:
            evidence._ingest = original
        self.assertEqual(record.size, 64 << 20)
        self.assertLessEqual(max(sizes), evidence.CHUNK)
        digest = hashlib.sha256()
        with open(source, "rb") as stream:
            for block in iter(lambda: stream.read(1 << 20), b""):
                digest.update(block)
        self.assertEqual(str(record.object), "sha256:" + digest.hexdigest())
        with self.assertRaisesRegex(InvalidRequest, "exceeds"):
            capture_file(self.root, cid(2), source, limit=1 << 20)

    def test_file_changed_while_being_read_captures_nothing(self):
        source = self.base / "growing.log"
        source.write_bytes(b"line\n" * 1000)

        class Appending(Failing):
            done = False

            def read(self, descriptor, size):
                chunk = super().read(descriptor, size)
                if not self.done:
                    self.done = True
                    with open(source, "ab") as stream:
                        stream.write(b"late line\n")
                return chunk

        with self.assertRaisesRegex(Conflict, "changed while it was being read"):
            capture_file(self.root, cid(1), source, ops=Appending())
        self.assertFalse((self.root.path / "staging" / f"{cid(1)}.json").exists())
        self.assert_clean()

    def test_non_regular_and_unreadable_sources_are_refused(self):
        os.mkfifo(self.base / "pipe")
        (self.base / "target").write_bytes(b"x")
        os.symlink(self.base / "target", self.base / "link")
        (self.base / "dir").mkdir()
        for name in ("pipe", "link", "dir"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(InvalidRequest, "not a regular file"):
                    capture_file(self.root, cid(1), self.base / name)
        (self.base / "secret").write_bytes(b"x")
        os.chmod(self.base / "secret", 0o000)
        with self.assertRaisesRegex(StorageFailure, "cannot read"):
            capture_file(self.root, cid(1), self.base / "secret")
        with self.assertRaises(StorageFailure):
            capture_file(self.root, cid(1), self.base / "missing")
        with self.assertRaises(InvalidRequest):
            capture_file(self.root, cid(1), "relative")
        (self.base / "empty").write_bytes(b"")
        with self.assertRaisesRegex(InvalidRequest, "empty file evidence"):
            capture_file(self.root, cid(1), self.base / "empty")
        self.assertEqual(capture_file(self.root, cid(1), self.base / "empty",
                                      allow_empty=True).size, 0)
        self.assert_clean()


class Records(Store):
    def test_altered_or_missing_objects_are_detected_and_discard_cleans_staging(self):
        record = capture_message(self.root, cid(1), "evidence")
        path = self.root.path / "objects" / "sha256" / record.object.hex
        path.write_bytes(b"tampered")
        with self.assertRaisesRegex(IntegrityFailure, "missing or altered"):
            read_capture(self.root, cid(1))
        path.unlink()
        with self.assertRaises(IntegrityFailure):
            read_capture(self.root, cid(1))
        discard(self.root, cid(1))
        discard(self.root, cid(1))
        self.assertEqual(os.listdir(self.root.path / "staging"), [])
        with self.assertRaises(StorageFailure):
            read_capture(self.root, cid(1))


if __name__ == "__main__":
    unittest.main()
