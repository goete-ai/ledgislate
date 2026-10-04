"""Handles, bindings, holds and reclamation of staged evidence on disk.

Time is injected: `now` is passed explicitly and file ages are set with utime.
"""

import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest
from ledgislate.domain.identity import digest_bytes, new_id
from ledgislate.domain.records import Envelope, Record, RecordRef
from ledgislate.storage.evidence import capture_directory, capture_file, capture_message
from ledgislate.storage.files import acquire_writer_lock, create_root
from ledgislate.storage.lifetimes import (Binding, bind, handle, hold, reclaim, release,
                                          verify_binding)
from ledgislate.storage.publication import Batch, publish, read_root

NOW = 2_000_000_000.0
OLD = NOW - 10 * 3600


def cid(number):
    return new_id("capture", number.to_bytes(16, "big"))


class Store(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-lifetimes-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = create_root(self.base / "state")
        self.sequence = 0

    def age(self):
        """Make every staging record and object look old."""
        for folder in ("staging", "objects/sha256"):
            for name in os.listdir(self.root.path / folder):
                os.utime(self.root.path / folder / name, (OLD, OLD))

    def objects(self):
        return set(os.listdir(self.root.path / "objects" / "sha256"))

    def publish_reference(self, *digests):
        head = read_root(self.root)
        self.sequence += 1
        record = Record("result", f"result-{self.sequence}", {"outcome": "passed"},
                        tuple(RecordRef("object", str(d), d) for d in digests))
        publish(self.root, Batch(Envelope(
            self.sequence, new_id("operation", self.sequence.to_bytes(16, "big")),
            digest_bytes(b"r%d" % self.sequence),
            new_id("generation", self.sequence.to_bytes(16, "big")),
            None if head is None else head.generation,
            None if head is None else head.transaction, (record,))))


class Handles(Store):
    def test_attachment_identity_is_separate_from_blob_identity(self):
        first = handle(self.root, capture_message(self.root, cid(1), "same").id)
        second = handle(self.root, capture_message(self.root, cid(2), "same").id)
        self.assertEqual(first.blob, second.blob)
        self.assertNotEqual(first.attachment, second.attachment)
        binding = bind((first, second))
        self.assertEqual(len(binding.attachments), 2)
        self.assertEqual(binding.objects, (first.blob,))
        with self.assertRaises(InvalidRequest):
            bind((first, first))
        with self.assertRaises(InvalidRequest):
            bind([first])

    def test_directory_handle_includes_every_file_object(self):
        folder = self.base / "reports"
        folder.mkdir()
        (folder / "a").write_bytes(b"a")
        (folder / "b").write_bytes(b"b")
        record = capture_directory(self.root, cid(1), folder)
        value = handle(self.root, record.id)
        self.assertEqual(set(value.objects),
                         {record.object, digest_bytes(b"a"), digest_bytes(b"b")})

    def test_binding_survives_source_changes_and_detects_store_changes(self):
        source = self.base / "report.txt"
        source.write_bytes(b"passed 3 of 3")
        binding = bind((handle(self.root, capture_file(self.root, cid(1), source).id),))
        source.write_bytes(b"passed 0 of 3")
        verify_binding(self.root, binding)  # Previewed bytes are owned, not the path.
        (self.root.path / "objects" / "sha256" / binding.objects[0].hex).unlink()
        with self.assertRaisesRegex(IntegrityFailure, "missing or altered"):
            verify_binding(self.root, binding)
        forged = Binding(binding.attachments, (digest_bytes(b"other"),))
        capture_file(self.root, cid(2), source)
        with self.assertRaises(Exception):
            verify_binding(self.root, forged)
        with self.assertRaises(InvalidRequest):
            verify_binding(self.root, "binding")

    def test_preview_binding_reserves_nothing(self):
        binding = bind((handle(self.root, capture_message(self.root, cid(1), "x").id),))
        self.assertIsNone(read_root(self.root))
        self.assertFalse((self.root.path / "holds").exists())
        self.assertEqual(binding.digest, bind((handle(self.root, cid(1)),)).digest)


class Reclaiming(Store):
    def test_recent_staging_is_kept_and_abandoned_staging_is_reclaimed(self):
        capture_message(self.root, cid(1), "abandoned")
        report = reclaim(self.root, grace=3600)  # Real clock: the files are seconds old.
        self.assertEqual((report.deleted_objects, report.abandoned_captures), ((), ()))
        self.age()
        preview = reclaim(self.root, now=NOW, dry_run=True)
        self.assertEqual((preview.abandoned_captures, len(preview.deleted_objects)),
                         ((str(cid(1)),), 1))
        self.assertEqual(len(self.objects()), 1)
        report = reclaim(self.root, now=NOW)
        self.assertEqual(report.deleted_objects, (digest_bytes(b"abandoned"),))
        self.assertEqual((self.objects(), os.listdir(self.root.path / "staging")), (set(), []))

    def test_published_references_keep_shared_content_until_every_reference_is_gone(self):
        published = capture_message(self.root, cid(1), "shared bytes")
        capture_message(self.root, cid(2), "shared bytes")
        self.publish_reference(published.object)
        self.age()
        report = reclaim(self.root, now=NOW)
        self.assertEqual(report.deleted_objects, ())
        # Records of published content are history, not abandoned staging.
        self.assertEqual(report.abandoned_captures, ())
        self.assertEqual(self.objects(), {published.object.hex})
        self.assertEqual(handle(self.root, cid(1)).blob, published.object)

    def test_published_directory_keeps_its_file_objects(self):
        folder = self.base / "reports"
        folder.mkdir()
        (folder / "case.xml").write_bytes(b"<case/>")
        record = capture_directory(self.root, cid(1), folder)
        self.publish_reference(record.object)
        self.age()
        reclaim(self.root, now=NOW)
        self.assertEqual(self.objects(), {record.object.hex, digest_bytes(b"<case/>").hex})

    def test_holds_keep_staging_until_they_expire_or_are_released(self):
        record = capture_message(self.root, cid(1), "held")
        binding = bind((handle(self.root, record.id),))
        token = new_id("capture", b"\xff" * 16)
        hold(self.root, token, binding, expires=NOW + 60)
        self.age()
        self.assertEqual(reclaim(self.root, now=NOW).deleted_objects, ())
        self.assertEqual(self.objects(), {record.object.hex})
        report = reclaim(self.root, now=NOW + 61)
        self.assertEqual((report.expired_holds, report.deleted_objects),
                         ((str(token),), (record.object,)))
        record = capture_message(self.root, cid(2), "released")
        hold(self.root, token, bind((handle(self.root, record.id),)), expires=NOW + 60)
        release(self.root, token)
        release(self.root, token)
        self.age()
        self.assertEqual(reclaim(self.root, now=NOW).deleted_objects, (record.object,))

    def test_hold_on_missing_staged_object_is_refused(self):
        record = capture_message(self.root, cid(1), "gone")
        binding = bind((handle(self.root, record.id),))
        (self.root.path / "objects" / "sha256" / record.object.hex).unlink()
        with self.assertRaises(IntegrityFailure):
            hold(self.root, new_id("capture", b"\xee" * 16), binding, expires=NOW)
        self.assertFalse((self.root.path / "holds").exists())

    def test_recently_written_object_without_a_record_is_kept(self):
        orphan = self.root.path / "objects" / "sha256"
        capture_message(self.root, cid(1), "racing")
        (self.root.path / "staging" / f"{cid(1)}.json").unlink()  # Record not yet written.
        self.assertEqual(reclaim(self.root, now=os.lstat(orphan).st_mtime + 1).deleted_objects, ())
        self.assertEqual(len(self.objects()), 1)

    def test_reclamation_needs_the_writer_lock_and_a_clean_store(self):
        with acquire_writer_lock(self.root):
            with self.assertRaisesRegex(Conflict, "another writer"):
                reclaim(self.root, now=NOW)
        (self.root.path / "pending").mkdir(exist_ok=True)
        (self.root.path / "pending" / "op_x.json").write_bytes(b"{}")
        with self.assertRaisesRegex(Conflict, "pending publication"):
            reclaim(self.root, now=NOW)
        for arguments in ({"now": "now"}, {"now": NOW, "grace": -1}):
            with self.assertRaises(InvalidRequest):
                reclaim(self.root, **arguments)

    def test_concurrent_captures_of_identical_bytes_share_one_object(self):
        errors = []

        def capture(number):
            try:
                capture_message(self.root, cid(number), "x" * 100000)
            except Exception as error:  # Report any failure to the main thread.
                errors.append(error)

        threads = [threading.Thread(target=capture, args=(n,)) for n in range(1, 9)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.objects()), 1)
        self.assertEqual(len({handle(self.root, cid(n)).attachment for n in range(1, 9)}), 8)
        self.assertEqual(len({handle(self.root, cid(n)).blob for n in range(1, 9)}), 1)


if __name__ == "__main__":
    unittest.main()
