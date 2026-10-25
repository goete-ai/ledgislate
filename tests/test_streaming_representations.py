"""Streamed packing and verification keep the pack format and fail safely (27.04)."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import IntegrityFailure, StorageFailure
from ledgislate.domain.identity import new_id
from ledgislate.storage import representations
from ledgislate.storage.evidence import capture_file
from ledgislate.storage.files import CHUNK, FileOps, create_root
from ledgislate.storage.publication import _object_path
from ledgislate.storage.representations import (_compressed, _locator, iter_object, pack_objects,
                                                packed_size, read_object, recover_packs,
                                                representation, verify_object)

SAMPLES = (b"", b"x", os.urandom(CHUNK - 1), os.urandom(CHUNK) + b"tail",
           (b"repetitive line of a large JSON report\n" * 90_000) + os.urandom(300_000))


def capture(number: int) -> object:
    return new_id("capture", number.to_bytes(16, "big"))


class Format(unittest.TestCase):
    def test_streamed_compression_equals_one_shot(self):
        for data in SAMPLES:
            with self.subTest(size=len(data)):
                member = {}
                pieces = [data[i:i + CHUNK] for i in range(0, len(data), CHUNK)] or [b""]
                self.assertEqual(b"".join(_compressed(iter(pieces), member)),
                                 zlib.compress(data, 9))
                self.assertEqual((member["size"], member["length"]),
                                 (len(data), len(zlib.compress(data, 9))))


class Store(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="ledgislate streaming "))
        self.root = create_root(self.base / "state")
        self.objects = []
        for number, data in enumerate(SAMPLES[1:], 1):
            path = self.base / f"input-{number}"
            path.write_bytes(data)
            record = capture_file(self.root, capture(number), str(path))
            self.objects.append((record.object, data))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.base, ignore_errors=True)

    def pack_file(self, name="p1"):
        return self.root.path / "packs" / f"{name}.pack"

    def test_packs_keep_the_one_shot_format_and_round_trip_in_chunks(self):
        pack_objects(self.root, [d for d, _ in self.objects], pack="p1")
        expected = b"".join(zlib.compress(data, 9) for _, data in self.objects)
        self.assertEqual(self.pack_file().read_bytes(), expected)  # Earlier packs: same bytes.
        for digest, data in self.objects:
            with self.subTest(size=len(data)):
                self.assertEqual(representation(self.root, digest), "packed")
                chunks = list(iter_object(self.root, digest))
                self.assertTrue(all(len(c) <= CHUNK for c in chunks))
                self.assertEqual(b"".join(chunks), data)
                self.assertEqual(read_object(self.root, digest), data)
                self.assertEqual(verify_object(self.root, digest), len(data))
                self.assertEqual(_locator(self.root, digest, FileOps())["length"],
                                 len(zlib.compress(data, 9)))

    def test_a_pack_written_by_the_one_shot_packer_reads_back(self):
        digest, data = self.objects[-1]
        folder = self.root.path / "packs"
        folder.mkdir(mode=0o700)
        member = zlib.compress(data, 9)
        (folder / "old.pack").write_bytes(b"padding" + member)
        located = self.root.path / "objects" / "packed"
        located.mkdir(mode=0o700)
        from ledgislate.domain.identity import canonical_json
        (located / f"{digest.hex}.json").write_bytes(canonical_json(
            {"schema": 1, "object": str(digest), "pack": "old", "codec": "zlib",
             "offset": 7, "length": len(member), "size": len(data)}))
        os.unlink(_object_path(self.root, digest))
        self.assertEqual(b"".join(iter_object(self.root, digest)), data)

    def test_estimates_equal_the_stored_member(self):
        for digest, data in self.objects:
            self.assertEqual(packed_size(self.root, digest), len(zlib.compress(data, 9)))

    def test_a_write_failure_mid_pack_leaves_the_originals(self):
        class Failing(FileOps):
            calls = 0

            @staticmethod
            def write(descriptor, data):
                Failing.calls += 1
                if Failing.calls > 2:
                    raise OSError(28, "No space left on device")
                return os.write(descriptor, data)

        with self.assertRaises(StorageFailure):
            pack_objects(self.root, [d for d, _ in self.objects], pack="p1", ops=Failing())
        self.assertEqual(sorted(os.listdir(self.root.path / "packs")), [])
        for digest, data in self.objects:
            self.assertEqual((representation(self.root, digest), read_object(self.root, digest)),
                             ("loose", data))

    def test_an_altered_original_aborts_the_pack(self):
        digest, data = self.objects[-1]
        path = _object_path(self.root, digest)
        os.chmod(path, 0o600)
        with open(path, "r+b") as handle:  # The last byte, read in the last chunk.
            handle.seek(len(data) - 1)
            handle.write(bytes([data[-1] ^ 1]))
        with self.assertRaises(IntegrityFailure):
            pack_objects(self.root, [d for d, _ in self.objects], pack="p1")
        self.assertEqual(sorted(os.listdir(self.root.path / "packs")), [])
        self.assertEqual(representation(self.root, self.objects[0][0]), "loose")

    def test_a_corrupt_member_found_by_verification_rolls_back(self):
        real = FileOps.pread
        # The last member starts here in the pack; loose objects are never read at
        # this offset, so only verification of the written pack sees the flip.
        start = sum(len(zlib.compress(d, 9)) for _, d in self.objects[:-1])

        class Flipping(FileOps):
            @staticmethod
            def pread(descriptor, size, offset):
                data = real(descriptor, size, offset)
                if offset == start and len(data) > 10:
                    return data[:5] + bytes([data[5] ^ 0xFF]) + data[6:]
                return data
        with self.assertRaises(IntegrityFailure):
            pack_objects(self.root, [d for d, _ in self.objects], pack="p1", ops=Flipping())
        self.assertTrue((self.root.path / "packs" / "p1.intent.json").exists())
        self.assertEqual(recover_packs(self.root), {"finished": [], "rolled_back": ["p1"]})
        self.assertEqual(sorted(os.listdir(self.root.path / "packs")), [])
        for digest, data in self.objects:
            self.assertEqual((representation(self.root, digest), read_object(self.root, digest)),
                             ("loose", data))

    def test_a_truncated_pack_is_never_original_evidence(self):
        pack_objects(self.root, [d for d, _ in self.objects], pack="p1")
        body = self.pack_file().read_bytes()
        os.chmod(self.pack_file(), 0o600)
        self.pack_file().write_bytes(body[:-100])
        digest, _ = self.objects[-1]
        with self.assertRaises(IntegrityFailure):
            verify_object(self.root, digest)
        self.assertEqual(verify_object(self.root, self.objects[0][0]), 1)


if __name__ == "__main__":
    unittest.main()
