"""Each inspected object is read and hashed once per operation (30.05)."""

from collections import Counter
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import new_id
from ledgislate.storage import inspection, representations
from ledgislate.storage.evidence import capture_directory, capture_message
from ledgislate.storage.files import create_root
from ledgislate.storage.inspection import (Inspector, inspect, record_derivation,
                                           record_policy_deletion, withdraw)
from ledgislate.wiring import FileLedger


def cid(number):
    return new_id("capture", number.to_bytes(16, "big"))


class Reads:
    """Count reads of object files (loose or packed) and of derivation records."""

    def __init__(self, root):
        self.root, self.objects, self.derivations = root, Counter(), 0

    def __enter__(self):
        real_read, real_stream = representations.read_regular, representations.stream_regular
        real_inspection = inspection.read_regular
        objects, packs = str(self.root.path / "objects"), str(self.root.path / "packs")

        def note(path):
            if str(path).startswith((objects, packs)):
                self.objects[os.path.basename(str(path))] += 1

        def read(path, *args, **kwargs):
            note(path)
            return real_read(path, *args, **kwargs)

        def stream(path, *args, **kwargs):
            note(path)
            return real_stream(path, *args, **kwargs)

        def inspected(path, *args, **kwargs):
            if "derivations" in Path(path).parts:
                self.derivations += 1
            return real_inspection(path, *args, **kwargs)

        self.patches = [mock.patch.object(representations, "read_regular", read),
                        mock.patch.object(representations, "stream_regular", stream),
                        mock.patch.object(inspection, "read_regular", inspected)]
        for patch in self.patches:
            patch.start()
        return self

    def __exit__(self, *exc):
        for patch in reversed(self.patches):
            patch.stop()


class Checks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-checks-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = create_root(self.base / "state")

    def rows(self, captures):
        return FileLedger().inspect_evidence(self.root, tuple(str(c) for c in captures))

    def test_one_inspection_reads_each_object_once(self):
        message = capture_message(self.root, cid(1), "one message")
        with Reads(self.root) as seen:
            found = inspect(self.root, cid(1))
        self.assertEqual(found.availability, "owned_original")
        self.assertEqual(seen.objects, Counter({message.object.hex: 1}))  # Twice before 30.05.

    def test_a_directory_reads_its_manifest_and_files_once(self):
        folder = self.base / "tree"
        (folder / "sub").mkdir(parents=True)
        (folder / "a.txt").write_text("a\n")
        (folder / "sub" / "b.txt").write_text("b\n")
        (folder / "sub" / "same.txt").write_text("a\n")  # The same object as a.txt.
        record = capture_directory(self.root, cid(1), folder)
        with Reads(self.root) as seen:
            found = inspect(self.root, cid(1))
        self.assertEqual(found.availability, "owned_original")
        self.assertEqual(seen.objects[record.object.hex], 1)  # Three times before 30.05.
        self.assertEqual(sorted(seen.objects.values()), [1, 1, 1])  # Manifest, a, b.

    def test_identical_bytes_under_many_captures_are_verified_once(self):
        records = [capture_message(self.root, cid(n), "shared bytes") for n in range(1, 21)]
        with Reads(self.root) as seen:
            rows = self.rows([cid(n) for n in range(1, 21)])
        self.assertEqual({r["availability"] for r in rows.values()}, {"owned_original"})
        self.assertEqual(seen.objects, Counter({records[0].object.hex: 1}))  # 40 before.

    def test_a_packed_object_is_read_once(self):
        record = capture_message(self.root, cid(1), "packed " * 200)
        representations.pack_objects(self.root, [record.object], pack="pack1")
        with Reads(self.root) as seen:
            found = inspect(self.root, cid(1))
        self.assertEqual((found.availability, found.detail),
                         ("owned_original", "lossless packed representation, verified"))
        # The pack is read once; its locator is metadata, not the payload.
        self.assertEqual({k: v for k, v in seen.objects.items() if not k.endswith(".json")},
                         {"pack1.pack": 1})

    def test_derivation_records_are_read_once_per_operation(self):
        for n in range(1, 31):
            capture_message(self.root, cid(n), f"original {n}")
        for n in range(31, 41):
            capture_message(self.root, cid(n), f"summary {n}")
            record_derivation(self.root, cid(n), cid(n - 30), transformation="summarize",
                              lossy=True)
        captures = [cid(n) for n in range(1, 41)]
        with Reads(self.root) as seen:
            rows = self.rows(captures)
        # Ten records read once for the index, plus each derivative's own record.
        self.assertEqual(seen.derivations, 10 + 10)  # 40 x 10 + 10 before 30.05.
        self.assertEqual(rows[str(cid(31))]["derived_from"], str(cid(1)))
        inspector = Inspector(self.root)
        self.assertEqual(inspector.inspect(cid(1)).derivatives, (str(cid(31)),))
        self.assertEqual(inspector.inspect(cid(2)).derivatives, (str(cid(32)),))

    def test_shared_inspection_reports_what_separate_inspections_do(self):
        good = capture_message(self.root, cid(1), "good")
        capture_message(self.root, cid(2), "good")  # Shares the object with cid(1).
        damaged = capture_message(self.root, cid(3), "damaged")
        capture_message(self.root, cid(4), "damaged")  # Shares the damaged object.
        (self.root.path / "objects" / "sha256" / damaged.object.hex).write_bytes(b"x")
        gone = capture_message(self.root, cid(5), "gone")
        (self.root.path / "objects" / "sha256" / gone.object.hex).unlink()
        capture_message(self.root, cid(6), "deleted")
        record_policy_deletion(self.root, cid(6), "logs-30-days")
        capture_message(self.root, cid(7), "withdrawn")
        withdraw(self.root, cid(7), "it was the wrong log")
        capture_message(self.root, cid(8), "summary of good")
        record_derivation(self.root, cid(8), cid(1), transformation="summarize", lossy=True)
        folder = self.base / "tree"
        folder.mkdir()
        (folder / "a.txt").write_text("damaged")  # A file object that is damaged.
        capture_directory(self.root, cid(9), folder)
        captures = [cid(n) for n in range(1, 10)] + [cid(99)]  # 99 does not exist.
        shared = self.rows(captures)
        separate = {}
        for capture in captures:
            separate.update(self.rows([capture]))
        self.assertEqual(shared, separate)
        self.assertEqual({k: v["availability"] for k, v in shared.items()}, {
            str(cid(1)): "owned_original", str(cid(2)): "owned_original",
            str(cid(3)): "corrupt", str(cid(4)): "corrupt", str(cid(5)): "missing",
            str(cid(6)): "deleted_by_policy", str(cid(7)): "withdrawn",
            str(cid(8)): "owned_original", str(cid(9)): "corrupt", str(cid(99)): "missing"})
        self.assertEqual(Inspector(self.root).inspect(cid(1)).derivatives, (str(cid(8)),))
        del good

    def test_an_inspector_does_not_outlive_its_operation(self):
        """A new operation sees damage done after the previous one."""
        record = capture_message(self.root, cid(1), "later damaged")
        self.assertEqual(self.rows([cid(1)])[str(cid(1))]["availability"], "owned_original")
        (self.root.path / "objects" / "sha256" / record.object.hex).write_bytes(b"x")
        self.assertEqual(self.rows([cid(1)])[str(cid(1))]["availability"], "corrupt")


if __name__ == "__main__":
    unittest.main()
