"""Backups and restores stream metadata and keep only its inventory (31.05).

`create_backup` used to hold every copied transaction, manifest, projection,
history file and annotation in memory until it wrote them, and `verify`, which
both a backup and a restore run on the copy, kept every version of every case.
Now:

- each metadata file is streamed into the copy while it is hashed, and only
  its name, SHA-256 and size are kept for the inventory; a file with a known
  digest must match it;
- a history file is read once per backup however many versions reach it;
- `verify` holds one projection at a time and a bounded number of decoded
  history files, and reports the same problems in the same order;
- so peak memory no longer grows with the bytes of metadata history, while
  inventories and verification are unchanged.
"""

import gc
import hashlib
import json
from pathlib import Path
import sys
import tracemalloc
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import IntegrityFailure
from ledgislate.domain.identity import canonical_json, parse_canonical, parse_digest
from ledgislate.storage import backups, case_entries, cases as stored, format as formats
from ledgislate.storage import integrity
from ledgislate.storage.files import admit_root, create_root
from ledgislate.storage.publication import _manifest, read_root
from test_storage_performance import PerformanceFixture


def files_of(path: Path) -> dict:
    """Every file of a backup with its SHA-256 and size, read directly."""
    return {p.relative_to(path).as_posix(): {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                                             "size": p.stat().st_size}
            for p in sorted(path.rglob("*"))
            if p.is_file() and p.relative_to(path).as_posix() not in backups._NEVER}


class Streamed(PerformanceFixture):
    results = 10

    def setUp(self):
        super().setUp()
        self.history(self.results)
        self.root = admit_root(self.state)

    def peak(self, run):
        stored._DECODED.clear()
        stored._RECORDS.clear()
        gc.collect()
        tracemalloc.start()
        try:
            base = tracemalloc.get_traced_memory()[0]
            run()
            return tracemalloc.get_traced_memory()[1] - base
        finally:
            tracemalloc.stop()

    def measure(self, name):
        """(Metadata bytes copied, backup peak, restore peak) at the current history."""
        backup = self.base / name
        made = self.peak(lambda: backups.create_backup(self.root, backup, now=0))
        restored = self.peak(lambda: backups.restore_backup(backup, self.base / f"{name}-r"))
        copied = sum(entry["size"] for name, entry in files_of(backup).items()
                     if not name.startswith("objects/"))
        return copied, made, restored

    def test_memory_does_not_grow_with_the_metadata_copied(self):
        # Before 31.05 the peak grew several times faster than the metadata:
        # every copied file's bytes and every decoded version were held at once.
        small = self.measure("small")
        self.history(30, start=self.results)
        large = self.measure("large")
        grown = [b - a for a, b in zip(small, large)]
        self.assertGreater(grown[0], 512 << 10)
        # Measured 0.26x (Python 3.14) to 0.55x (3.11 under load), 4.4x before.
        self.assertLess(grown[1], grown[0])
        self.assertLess(grown[2], grown[0])

    def test_the_inventory_names_every_copied_file_with_its_digest_and_size(self):
        backup = self.base / "backup"
        made = backups.create_backup(self.root, backup, now=0)
        inventory = json.loads((backup / backups.BACKUP).read_text())["inventory"]
        self.assertEqual(inventory, files_of(backup))
        self.assertEqual(made["files"], len(inventory))
        for folder in ("transactions", "generations", "projections", "staging", "objects"):
            self.assertTrue(any(name.startswith(folder + "/") for name in inventory), folder)
        # Every transaction, manifest and projection is the source's exact bytes.
        for name in inventory:
            if name.split("/")[0] in ("transactions", "generations", "projections"):
                self.assertEqual((backup / name).read_bytes(), (self.state / name).read_bytes())

    def test_a_metadata_file_that_differs_from_its_digest_refuses_the_backup(self):
        projection = sorted((self.state / "projections").iterdir())[0]
        projection.chmod(0o600)
        projection.write_bytes(projection.read_bytes() + b" ")
        with self.assertRaises(IntegrityFailure) as caught:
            backups.create_backup(self.root, self.base / "backup", now=0)
        self.assertIn(f"projections/{projection.name} differs from its digest",
                      str(caught.exception))
        self.assertFalse((self.base / "backup").exists())  # No partial copy remains.


class StreamedEntries(Streamed):
    """The same at storage format ENTRIES, whose versions share history files."""

    def setUp(self):
        super(PerformanceFixture, self).setUp()
        (self.state / "format.json").write_bytes(
            canonical_json({"schema": 1, "storage": formats.ENTRIES}))
        self.history(self.results)
        self.root = admit_root(self.state)

    def test_memory_does_not_grow_with_the_metadata_copied(self):
        # Here the metadata copied is mostly the case's own history, which one
        # whole-case decode reads too: the peak may grow with that decode, but
        # not with every version, as it did before 31.05.
        def one_case():
            text = _manifest(self.root, read_root(self.root), stored._OS)["projections"][self.case]
            record = parse_canonical((self.state / "projections"
                                      / f"{parse_digest(text).hex}.json").read_bytes())
            return self.peak(lambda: case_entries.check(case_entries.Files(self.root), record))

        small, decode = self.measure("small"), one_case()
        self.history(30, start=self.results)
        large, decoded = self.measure("large"), one_case() - decode
        grown = [b - a for a, b in zip(small, large)]
        self.assertGreater(decoded, 0)
        # A bound, measured 4x to 6.5x; it does not separate the previous code at
        # this size (8x). The read-once and no-cache tests below do.
        self.assertLess(grown[1], 12 * decoded)
        self.assertLess(grown[2], 12 * decoded)

    def test_each_history_file_is_read_once(self):
        reads = []
        real = case_entries.Files.get

        def get(files, digest, kind):
            before = files.reads
            value = real(files, digest, kind)
            if files.reads > before:
                reads.append(digest)
            return value

        copy = backups._Copy(self.root, create_root(self.base / "copy"), stored._OS)
        with mock.patch.object(case_entries.Files, "get", get):
            backups._copy_generation(self.root, read_root(self.root), copy, stored._OS)
        reached = set()  # What every version reaches, walked separately.
        for path in (self.state / "projections").iterdir():
            value = parse_canonical(path.read_bytes())
            if value.get("schema") == case_entries.SCHEMA:
                reached |= case_entries.reachable(case_entries.Files(self.root), value)
        copied = {name.split("/")[-1][:-5] for name in copy.inventory
                  if name.startswith(case_entries.FOLDER + "/")}
        self.assertGreater(len(reached), self.results * 3)
        self.assertEqual(copied, {parse_digest(d).hex for d in reached})
        self.assertEqual(len(reads), len(set(reads)))  # Each read once, not per version.
        self.assertLessEqual(set(reads), reached)

    def test_verify_reports_the_same_with_a_tiny_history_budget(self):
        whole = integrity.verify(self.root, payloads=True)
        with mock.patch.object(integrity, "HISTORY_BUDGET", 0):
            tiny = integrity.verify(self.root, payloads=True)
        self.assertTrue(whole["ok"], whole["problems"])
        self.assertEqual(tiny, whole)


if __name__ == "__main__":
    unittest.main()
