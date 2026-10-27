"""Writes and retries do not scan history under the writer lock (30.09)."""

from collections import Counter
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import Conflict
from ledgislate.domain.identity import canonical_json
from ledgislate.storage import files
from ledgislate.storage.files import create_root
from ledgislate.storage.publication import WRITER_STAGING, read_root
from ledgislate.storage.recovery import Receipt, lookup, recover, submit
from ledgislate.storage.request_index import CLAIMS, FOLDER, THROUGH
from storage_worker import builder, ident, request_body


class Work:
    """Directory entries listed and files opened, by state-root directory."""

    def __init__(self, root):
        self.root = root.path.resolve()
        self.listed, self.opened = Counter(), Counter()

    def where(self, path):
        try:
            parts = Path(path).resolve().relative_to(self.root).parts
        except ValueError:
            return "outside"
        return parts[0] if len(parts) > 1 else "root"

    def __enter__(self):
        real_listdir, real_scandir, real_open = os.listdir, os.scandir, files.FileOps.open

        def listdir(path="."):
            names = real_listdir(path)
            self.listed[self.where(path)] += len(names)
            return names

        def scandir(path="."):
            entries = list(real_scandir(path))
            self.listed[self.where(path)] += len(entries)
            return iter(entries)

        def opened(path, flags, mode=0o777, *args, **kwargs):
            self.opened[self.where(path)] += 1
            return real_open(path, flags, mode, *args, **kwargs)

        self.patches = [mock.patch("os.listdir", listdir), mock.patch("os.scandir", scandir),
                        mock.patch.object(files.FileOps, "open", staticmethod(opened))]
        for patch in self.patches:
            patch.start()
        return self

    def __exit__(self, *exc):
        for patch in reversed(self.patches):
            patch.stop()

    def history(self):
        """Entries listed and files opened in the history directories."""
        return sum(self.listed[d] + self.opened[d] for d in ("transactions", "generations"))


class Index(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-requests-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()

    def store(self, count, name="state"):
        root = create_root(self.base / name)
        for number in range(1, count + 1):
            submit(root, ident("operation", number), request_body(number), builder(number))
        return root

    def test_write_and_retry_work_does_not_grow_with_history(self):
        rows = {}
        for count in (10, 100, 500):
            root = self.store(count, f"state-{count}")
            with Work(root) as write:
                submit(root, ident("operation", count + 1), request_body(count + 1),
                       builder(count + 1))
            with Work(root) as latest:
                found = lookup(root, ident("operation", count + 1), request_body(count + 1))
            with Work(root) as oldest:
                first = lookup(root, ident("operation", 1), request_body(1))
            self.assertTrue(found.replayed and first.replayed)
            self.assertEqual(first.pointer.sequence, 1)
            rows[count] = (write.history(), sum(write.listed.values()),
                           latest.history(), oldest.history())
        self.assertEqual(len(set(rows.values())), 1, rows)  # Independent of history length.
        write_history, write_listed, latest, oldest = rows[10]
        self.assertLessEqual(oldest, 3)  # Its transaction and manifest, not every later one.
        self.assertLess(write_listed, 40)  # The root, pending and staging: bounded.

    def test_replays_and_conflicts_with_and_without_the_index(self):
        root = self.store(5)
        receipts = {n: lookup(root, ident("operation", n), request_body(n)) for n in (1, 3, 5)}
        with self.assertRaisesRegex(Conflict, "different request body"):
            lookup(root, ident("operation", 2), request_body(99))
        self.assertIsNone(lookup(root, ident("operation", 6), request_body(6)))
        # The same answers from the full scan, with the index gone.
        shutil.rmtree(root.path / FOLDER)
        for n, receipt in receipts.items():
            self.assertEqual(lookup(root, ident("operation", n), request_body(n)), receipt)
        with self.assertRaisesRegex(Conflict, "different request body"):
            lookup(root, ident("operation", 2), request_body(99))
        # A retry through submit replays, and the next write rebuilds the index.
        self.assertEqual(submit(root, ident("operation", 3), request_body(3), builder(3)),
                         receipts[3])
        latest = submit(root, ident("operation", 6), request_body(6), builder(6))
        self.assertEqual(latest, Receipt(read_root(root), False))
        self.assertTrue((root.path / FOLDER / THROUGH).exists())
        self.assertEqual(lookup(root, ident("operation", 1), request_body(1)), receipts[1])

    def test_a_writer_that_died_before_indexing(self):
        root = self.store(4)
        # As if the writer died after the root named request 4 but before indexing it.
        (root.path / FOLDER / f"{ident('operation', 4)}.json").unlink()
        marker = root.path / FOLDER / THROUGH
        marker.write_bytes(marker.read_bytes())
        lagging = canonical_json({"schema": 1, "sequence": 3,
                                  "generation": str(lookup(root, ident("operation", 3),
                                                           request_body(3)).pointer.generation)})
        marker.chmod(0o600)
        marker.write_bytes(lagging)
        # Lookups fall back to the scan and still replay it.
        self.assertTrue(lookup(root, ident("operation", 4), request_body(4)).replayed)
        submit(root, ident("operation", 5), request_body(5), builder(5))
        self.assertTrue((root.path / FOLDER / f"{ident('operation', 4)}.json").exists())
        with Work(root) as work:
            self.assertTrue(lookup(root, ident("operation", 4), request_body(4)).replayed)
        self.assertLessEqual(work.history(), 3)

    def test_a_root_written_before_the_index(self):
        root = self.store(3)
        shutil.rmtree(root.path / FOLDER)
        submit(root, ident("operation", 4), request_body(4), builder(4))
        claims = sorted(p.name for p in (root.path / FOLDER / CLAIMS).iterdir())
        self.assertEqual(claims, sorted(str(ident("operation", n)) for n in range(1, 5)))
        for n in range(1, 5):
            self.assertTrue(lookup(root, ident("operation", n), request_body(n)).replayed)

    def test_temporaries_are_swept_from_staging_not_history(self):
        root = self.store(2)
        staging = root.path / WRITER_STAGING
        stale = staging / ".tmp-deadwriter-x.json"
        stale.write_bytes(b"left by a dead writer")
        legacy = root.path / "transactions" / ".tmp-oldwriter-y.json"
        legacy.write_bytes(b"left before 30.09")
        with Work(root) as work:
            submit(root, ident("operation", 3), request_body(3), builder(3))
        self.assertFalse(stale.exists())
        self.assertTrue(legacy.exists())  # Publication no longer lists history.
        self.assertEqual(work.listed["transactions"], 0)
        recover(root)  # Explicit recovery still sweeps everywhere.
        self.assertFalse(legacy.exists())
        self.assertEqual(sorted(staging.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
