"""Task 10.02 output storage: exact prefixes, durable facts and failure paths."""

import errno
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import digest_bytes, new_id, parse_id
from ledgislate.storage.evidence import read_capture
from ledgislate.storage.execution import CHUNK, ExecutionOutput
from ledgislate.storage.files import FileOps, acquire_writer_lock, create_root
from ledgislate.storage.publication import sweep_temporaries


def capture_id(number):
    return new_id("capture", number.to_bytes(16, "big"))


class SinkOps(FileOps):
    """Identify stream and metadata descriptors without affecting other I/O."""

    def __init__(self):
        self.stream_fd = None
        self.metadata_fd = None

    def open(self, path, flags, mode=0o777):
        descriptor = super().open(path, flags, mode)
        if Path(path).name.startswith(".tmp-execution-"):
            if Path(path).name.endswith("-metadata"):
                self.metadata_fd = descriptor
            else:
                self.stream_fd = descriptor
        return descriptor

    def close(self, descriptor):
        if descriptor == self.stream_fd:
            self.stream_fd = None
        if descriptor == self.metadata_fd:
            self.metadata_fd = None
        return super().close(descriptor)


class OutputStorage(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-execution-output-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = create_root(self.base / "state")

    def output(self, number=1, stream="stdout", *, limit=1 << 20, **options):
        sink = ExecutionOutput(self.root, capture_id(number), stream, limit=limit, **options)
        self.addCleanup(sink.close)
        return sink

    def stored(self, output):
        record = read_capture(self.root, parse_id(output.capture_id, "capture"))
        self.assertEqual(str(record.object), output.object_id)
        self.assertEqual(record.size, output.size)
        return (self.root.path / "objects" / "sha256" / record.object.hex).read_bytes()

    def assert_clean(self):
        self.assertFalse(list(self.root.path.rglob(".tmp-*")))

    def test_separate_binary_captures_share_bytes_without_sharing_capture_identity(self):
        payload = b"\xff\0\xfe\r\nexact bytes\n"
        request = str(digest_bytes(b"explicit command"))
        outputs = []
        for number, stream in ((1, "stdout"), (2, "stderr")):
            sink = self.output(number, stream, facts=(("request", request),))
            sink.feed(payload[:3])
            sink.feed(payload[3:])
            output = sink.finish(eof=True, interrupted=False)
            self.assertTrue(output.complete)
            self.assertFalse(output.truncated or output.interrupted or sink.failed)
            self.assertEqual((output.size, output.observed_bytes), (len(payload), len(payload)))
            self.assertEqual(self.stored(output), payload)
            facts = dict(read_capture(self.root, capture_id(number)).facts)
            self.assertEqual((facts["stream"], facts["request"], facts["encoding"],
                              facts["complete"]), (stream, request, "binary", "true"))
            outputs.append(output)
        self.assertNotEqual(outputs[0].capture_id, outputs[1].capture_id)
        self.assertEqual(outputs[0].object_id, outputs[1].object_id)
        self.assert_clean()

    def test_empty_and_exact_quota_streams_are_complete(self):
        for number, payload in enumerate((b"", b"1234567"), 1):
            with self.subTest(payload=payload):
                sink = self.output(number, limit=len(payload))
                sink.feed(payload)
                sink.feed(b"")
                output = sink.finish(eof=True, interrupted=False)
                self.assertTrue(output.complete)
                self.assertEqual(self.stored(output), payload)
                self.assertEqual(output.observed_bytes, len(payload))
        self.assert_clean()

    def test_quota_preserves_exact_prefix_and_counts_discarded_cleanup_bytes(self):
        sink = self.output(limit=7)
        sink.feed(b"12345")
        sink.feed(b"6789abcdef")
        self.assertTrue(sink.failed)
        self.assertEqual(sink.failure_reason, "output_limit")
        sink.feed(b"discarded")
        output = sink.finish(eof=True, interrupted=False)
        self.assertEqual((output.size, output.observed_bytes), (7, 24))
        self.assertEqual(self.stored(output), b"1234567")
        self.assertTrue(output.truncated)
        self.assertFalse(output.complete)
        self.assertIn("7-byte limit", output.error)
        facts = dict(read_capture(self.root, capture_id(1)).facts)
        self.assertEqual((facts["complete"], facts["truncated"], facts["observed_bytes"]),
                         ("false", "true", "24"))
        self.assert_clean()

    def test_zero_quota_keeps_empty_evidence_but_records_output_loss(self):
        sink = self.output(limit=0)
        sink.feed(b"x")
        output = sink.finish(eof=True, interrupted=False)
        self.assertTrue(sink.failed and output.truncated)
        self.assertEqual((output.size, output.observed_bytes), (0, 1))
        self.assertFalse(output.complete)
        self.assertEqual(self.stored(output), b"")

    def test_interruption_or_missing_eof_never_becomes_complete(self):
        for number, (eof, interrupted) in enumerate(((True, True), (False, False)), 1):
            with self.subTest(eof=eof, interrupted=interrupted):
                sink = self.output(number)
                sink.feed(b"prefix")
                output = sink.finish(eof=eof, interrupted=interrupted)
                self.assertFalse(output.complete)
                self.assertEqual((output.eof, output.interrupted), (eof, interrupted))
                self.assertEqual(self.stored(output), b"prefix")
                self.assertTrue(output.error)

    def test_open_enospc_is_a_failed_capture_not_an_exception_or_empty_success(self):
        class Full(FileOps):
            def open(self, path, flags, mode=0o777):
                if Path(path).name.startswith(".tmp-execution-"):
                    raise OSError(errno.ENOSPC, "No space left on device")
                return super().open(path, flags, mode)

        sink = self.output(ops=Full())
        self.assertTrue(sink.failed)
        self.assertEqual(sink.failure_reason, "output_error")
        output = sink.finish(eof=False, interrupted=False)
        self.assertEqual((output.capture_id, output.object_id, output.size), (None, None, 0))
        self.assertIn("No space left on device", output.error)
        self.assertFalse(output.complete)
        self.assert_clean()

    def test_partial_enospc_and_epipe_writes_keep_only_actual_written_bytes(self):
        class PartialFailure(SinkOps):
            def __init__(self, code):
                super().__init__()
                self.code, self.calls = code, 0

            def write(self, descriptor, data):
                if descriptor == self.stream_fd:
                    self.calls += 1
                    if self.calls == 1:
                        return super().write(descriptor, data[:3])
                    raise OSError(self.code, os.strerror(self.code))
                return super().write(descriptor, data)

        for number, code in enumerate((errno.ENOSPC, errno.EPIPE), 1):
            with self.subTest(errno=code):
                sink = self.output(number, ops=PartialFailure(code))
                sink.feed(b"abcdefgh")
                sink.feed(b"cleanup")
                output = sink.finish(eof=True, interrupted=False)
                self.assertEqual((output.size, output.observed_bytes), (3, 15))
                self.assertEqual(self.stored(output), b"abc")
                self.assertEqual(sink.failure_reason, "output_error")
                self.assertTrue(output.truncated)
                self.assertFalse(output.complete)
                self.assertIn(os.strerror(code), output.error)
        self.assert_clean()

    def test_zero_negative_and_oversized_write_results_cannot_spin_or_invent_bytes(self):
        class InvalidWrite(SinkOps):
            def __init__(self, count):
                super().__init__()
                self.count, self.calls = count, 0

            def write(self, descriptor, data):
                if descriptor == self.stream_fd:
                    self.calls += 1
                    if self.calls == 1:
                        return super().write(descriptor, data[:2])
                    return self.count
                return super().write(descriptor, data)

        for number, count in enumerate((0, -1, 1_000_000), 1):
            with self.subTest(write_result=count):
                ops = InvalidWrite(count)
                sink = self.output(number, ops=ops)
                sink.feed(b"abcde")
                output = sink.finish(eof=True, interrupted=False)
                self.assertEqual(ops.calls, 2)
                self.assertEqual(self.stored(output), b"ab")
                self.assertEqual((output.size, output.observed_bytes), (2, 5))
                self.assertIn("invalid progress", output.error)
                self.assertFalse(output.complete)
        self.assert_clean()

    def test_large_feed_is_written_in_bounded_chunks_with_short_write_support(self):
        class ShortWrites(SinkOps):
            def __init__(self):
                super().__init__()
                self.lengths = []

            def write(self, descriptor, data):
                if descriptor == self.stream_fd:
                    self.lengths.append(len(data))
                    return super().write(descriptor, data[:1009])
                return super().write(descriptor, data)

        ops = ShortWrites()
        payload = bytes(range(256)) * 1000
        sink = self.output(ops=ops)
        sink.feed(payload)
        output = sink.finish(eof=True, interrupted=False)
        self.assertTrue(output.complete)
        self.assertEqual(self.stored(output), payload)
        self.assertLessEqual(max(ops.lengths), CHUNK)
        self.assertGreater(len(ops.lengths), 200)

    def test_sync_failure_claims_no_durable_output_and_finish_is_idempotent(self):
        class SyncFailure(SinkOps):
            def sync_file(self, descriptor):
                if descriptor == self.stream_fd:
                    raise OSError(errno.ENOSPC, "injected output fsync full")
                return super().sync_file(descriptor)

        sink = self.output(ops=SyncFailure())
        sink.feed(b"uncommitted")
        output = sink.finish(eof=True, interrupted=False)
        self.assertEqual((output.capture_id, output.object_id, output.size), (None, None, 0))
        self.assertEqual(output.observed_bytes, 11)
        self.assertIn("output fsync full", output.error)
        self.assertTrue(output.truncated and sink.failed)
        self.assertIs(sink.finish(eof=True, interrupted=False), output)
        self.assert_clean()

    def test_object_and_metadata_link_failures_leave_no_claimed_capture(self):
        class LinkFailure(SinkOps):
            def __init__(self, folder):
                super().__init__()
                self.folder = folder

            def link(self, source, target):
                if Path(target).parent.name == self.folder:
                    raise OSError(errno.ENOSPC, "injected " + self.folder + " link full")
                return super().link(source, target)

        for number, folder in enumerate(("sha256", "staging"), 1):
            with self.subTest(folder=folder):
                sink = self.output(number, ops=LinkFailure(folder))
                sink.feed(b"bytes")
                output = sink.finish(eof=True, interrupted=False)
                self.assertEqual((output.capture_id, output.object_id, output.size), (None, None, 0))
                self.assertIn(folder + " link full", output.error)
                self.assertFalse(output.complete)
                self.assertFalse((self.root.path / "staging" / f"{capture_id(number)}.json").exists())
        self.assert_clean()

    def test_metadata_write_nonprogress_fails_without_looping(self):
        class MetadataFailure(SinkOps):
            def write(self, descriptor, data):
                if descriptor == self.metadata_fd:
                    return 0
                return super().write(descriptor, data)

        sink = self.output(ops=MetadataFailure())
        sink.feed(b"bytes")
        output = sink.finish(eof=True, interrupted=False)
        self.assertEqual((output.capture_id, output.object_id, output.size), (None, None, 0))
        self.assertIn("metadata write made invalid progress", output.error)
        self.assert_clean()

    def test_directory_sync_failure_is_not_reported_as_durable_evidence(self):
        class DirectoryFailure(SinkOps):
            publishing = False

            def link(self, source, target):
                result = super().link(source, target)
                if Path(target).parent.name == "sha256":
                    self.publishing = True
                return result

            def sync_directory(self, descriptor):
                if self.publishing:
                    raise OSError(errno.EIO, "injected output directory sync failure")
                return super().sync_directory(descriptor)

        sink = self.output(ops=DirectoryFailure())
        sink.feed(b"bytes")
        output = sink.finish(eof=True, interrupted=False)
        self.assertEqual((output.capture_id, output.object_id, output.size), (None, None, 0))
        self.assertIn("directory sync failure", output.error)
        self.assertFalse(output.complete)
        self.assert_clean()

    def test_existing_corrupt_or_symlinked_object_cannot_be_deduplicated_as_success(self):
        for number, symlink in ((1, False), (3, True)):
            with self.subTest(symlink=symlink):
                original = self.output(number)
                payload = b"same bytes" + bytes([number])
                original.feed(payload)
                retained = original.finish(eof=True, interrupted=False)
                path = self.root.path / "objects" / "sha256" / retained.object_id.split(":")[1]
                path.unlink()
                if symlink:
                    target = self.base / "external"
                    target.write_bytes(payload)
                    path.symlink_to(target)
                else:
                    path.write_bytes(b"corrupt")
                second = self.output(number + 1)
                second.feed(payload)
                output = second.finish(eof=True, interrupted=False)
                self.assertFalse(output.complete)
                self.assertIsNone(output.object_id)
                self.assertIn("cannot publish", output.error)
                self.assertFalse((self.root.path / "staging" / f"{capture_id(number + 1)}.json").exists())
        self.assert_clean()

    def test_stream_and_metadata_temporaries_survive_an_unrelated_publication_sweep(self):
        root = self.root

        class Sweeping(SinkOps):
            metadata_swept = False

            def sync_file(self, descriptor):
                if descriptor == self.metadata_fd:
                    with acquire_writer_lock(root):
                        sweep_temporaries(root)
                    self.metadata_swept = True
                return super().sync_file(descriptor)

        ops = Sweeping()
        sink = self.output(ops=ops)
        sink.feed(b"before sweep")
        with acquire_writer_lock(self.root):
            sweep_temporaries(self.root)
        sink.feed(b" after sweep")
        output = sink.finish(eof=True, interrupted=False)
        self.assertTrue(output.complete)
        self.assertTrue(ops.metadata_swept)
        self.assertEqual(self.stored(output), b"before sweep after sweep")
        self.assert_clean()

    def test_close_is_idempotent_and_cannot_convert_unfinished_output_to_empty_success(self):
        sink = self.output()
        sink.feed(b"bytes")
        sink.close()
        sink.close()
        output = sink.finish(eof=False, interrupted=True)
        self.assertEqual((output.capture_id, output.object_id, output.size), (None, None, 0))
        self.assertEqual(output.observed_bytes, 5)
        self.assertFalse(output.complete)
        self.assertTrue(output.interrupted and output.truncated)
        with self.assertRaises(InvalidRequest):
            sink.feed(b"too late")
        self.assert_clean()

    def test_reused_capture_identity_does_not_remove_or_replace_earlier_output(self):
        original = self.output()
        original.feed(b"earlier")
        retained = original.finish(eof=True, interrupted=False)
        reused = self.output()
        self.assertTrue(reused.failed)
        output = reused.finish(eof=False, interrupted=False)
        self.assertIsNone(output.capture_id)
        self.assertEqual(self.stored(retained), b"earlier")
        self.assert_clean()

    def test_close_error_stays_visible_and_no_descriptor_is_left_open(self):
        class CloseFailure(SinkOps):
            def close(self, descriptor):
                stream = descriptor == self.stream_fd
                result = super().close(descriptor)
                if stream:
                    raise OSError(errno.EIO, "injected output close failure")
                return result

        ops = CloseFailure()
        sink = self.output(ops=ops)
        sink.feed(b"bytes")
        output = sink.finish(eof=True, interrupted=False)
        self.assertIsNone(output.object_id)
        self.assertIn("close failure", output.error)
        self.assertIsNone(ops.stream_fd)
        self.assertFalse(output.complete)
        self.assert_clean()


if __name__ == "__main__":
    unittest.main()
