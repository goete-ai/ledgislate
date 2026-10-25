"""Budget checks from sizes and metadata, without reading or compressing payloads (27.02)."""

import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import parse_digest, parse_id
from ledgislate.storage import representations
from ledgislate.storage.evidence import read_capture_metadata
from ledgislate.storage.lifetimes import handle
from ledgislate.storage.retention import load_attachments
from test_evidence_budget import BUDGET
from test_retention_maintenance import MaintenanceFixture

AUTOMATIC = BUDGET.replace("max_bytes = {limit}", "max_bytes = {limit}\nautomatic = true")


class Sentinels:
    """Count payload reads (loose objects and packs) and compressions.

    Reads are counted whether whole (`read_regular`) or streamed
    (`stream_regular`, 27.04), and compressions whether one-shot or streamed.
    """

    def __init__(self, state: Path):
        self.state, self.reads, self.compressed = state, [], 0

    def __enter__(self):
        real_read, real_stream = representations.read_regular, representations.stream_regular
        real_compress, real_object = zlib.compress, zlib.compressobj
        objects, packs = str(self.state / "objects" / "sha256"), str(self.state / "packs")

        def note(path):
            if str(path).startswith((objects, packs)):
                self.reads.append(os.path.basename(str(path)))

        def read(path, *args, **kwargs):
            note(path)
            return real_read(path, *args, **kwargs)

        def stream(path, *args, **kwargs):
            note(path)
            return real_stream(path, *args, **kwargs)

        def compress(*args, **kwargs):
            self.compressed += 1
            return real_compress(*args, **kwargs)

        def compressobj(*args, **kwargs):
            self.compressed += 1
            return real_object(*args, **kwargs)

        self.patches = [mock.patch.object(representations, "read_regular", read),
                        mock.patch.object(representations, "stream_regular", stream),
                        mock.patch("zlib.compress", compress),
                        mock.patch("zlib.compressobj", compressobj)]
        for patch in self.patches:
            patch.start()
        return self

    def __exit__(self, *exc):
        for patch in reversed(self.patches):
            patch.stop()


class Accounting(MaintenanceFixture):
    def setUp(self):
        super().setUp()
        tree = self.base / "budget reports"
        tree.mkdir()
        (tree / "a.json").write_text('{"a": 1}\n' * 50)
        (tree / "b.json").write_text('{"b": 2}\n' * 70)
        self.second_case()
        self.cli("done", *self.here(), "--gate", "test/integration", "--directory", str(tree),
                 "--message", "first case only: reviewed", "--request-id", "tree")
        ledger, root = self.ledger()
        self.root = root
        self.manifests = {str(read_capture_metadata(root, parse_id(a.capture, "capture")).object)
                          .split(":", 1)[1] for a in load_attachments(root)
                          if self.kind(a.capture) == "directory"}
        self.assertEqual(len(self.manifests), 1)

    def kind(self, capture):
        return read_capture_metadata(self.root, parse_id(capture, "capture")).kind

    def configure(self, limit, template=BUDGET):
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().split("[retention]")[0]
                          + template.format(limit=limit))

    def payload_reads(self, sentinels, allowed=()):
        return [name for name in sentinels.reads
                if name not in self.manifests and name not in allowed]

    def verified_total(self):
        """The stored bytes counted the old way: every unique object read and verified."""
        unique = {}
        for attachment in load_attachments(self.root):
            try:
                objects = handle(self.root, parse_id(attachment.capture, "capture")).objects
            except Exception:
                continue
            for item in objects:
                data = representations.read_object(self.root, item)
                if data is None:
                    continue
                where = representations.representation(self.root, item)
                unique[str(item)] = (len(data) if where == "loose"
                                     else len(zlib.compress(data, 9)))
        return sum(unique.values())

    def test_below_and_at_budget_plans_read_and_compress_nothing(self):
        self.configure(10**12)
        for days in (1, 10):  # Also once packing is due by age.
            with self.subTest(days=days), Sentinels(self.state) as seen:
                result, _ = self.plan(days)
            self.assertEqual(result["budget"]["before"], "below")
            self.assertEqual((self.payload_reads(seen), seen.compressed), ([], 0))
        self.assertTrue(result["pack"])  # Age-driven packing is still listed.
        stored = result["budget"]["stored_bytes"]
        # Exactly at the budget, with nothing due by age: nothing read or compressed.
        self.configure(stored)
        with Sentinels(self.state) as seen:
            at, _ = self.plan(1)
        self.assertEqual((at["budget"]["before"], at["budget"]["status"]), ("at", "met"))
        self.assertEqual((self.payload_reads(seen), seen.compressed), ([], 0))
        # At the budget with packing due by age, compression could grow it (28.04):
        # the plan estimates rather than claim a bound it cannot show.
        with Sentinels(self.state) as seen:
            at, _ = self.plan(10)
        self.assertEqual(at["budget"]["before"], "at")
        self.assertGreater(seen.compressed, 0)
        self.assertEqual(at["budget"]["status"],
                         "met" if at["budget"]["after_plan_bytes"] <= stored else "shortfall")
        # One byte less is over: only then are packing savings estimated.
        self.configure(result["budget"]["stored_bytes"] - 1)
        with Sentinels(self.state) as seen:
            over, _ = self.plan(10)
        self.assertEqual(over["budget"]["before"], "over")
        self.assertGreater(seen.compressed, 0)

    def test_the_accounted_total_matches_verified_reading(self):
        self.configure(10**12)
        # The same bytes captured twice share one object, counted once.
        for request in ("dup-1", "dup-2"):
            self.cli("done", *self.here(), "--gate", "test/unit", "--message",
                     "duplicated evidence", "--request-id", request)
        result, _ = self.plan(1)
        self.assertEqual(result["budget"]["stored_bytes"], self.verified_total())
        # After budget-driven packing the total mixes loose and packed objects.
        self.configure(1)
        over, path = self.plan(10)
        self.assertTrue(over["pack"])
        self.apply(path)
        self.configure(10**12)
        mixed, _ = self.plan(10)
        where = {representations.representation(self.root, parse_digest(o))
                 for o in over["pack"]}
        self.assertIn("packed", where)
        self.assertEqual(mixed["budget"]["stored_bytes"], self.verified_total())

    def test_over_budget_planning_still_estimates_packing(self):
        self.configure(1)
        with Sentinels(self.state) as seen:
            result, _ = self.plan(10)
        self.assertEqual(result["budget"]["before"], "over")
        self.assertGreater(seen.compressed, 0)
        self.assertTrue(result["pack"])

    def test_automatic_maintenance_after_many_small_writes(self):
        self.configure(10**12, AUTOMATIC)
        before = {p.name for p in (self.state / "objects" / "sha256").iterdir()}
        with Sentinels(self.state) as seen:
            for index in range(8):
                self.cli("done", *self.here(), "--gate", "test/unit", "--message",
                         f"small write {index}", "--request-id", f"small-{index}")
        old = [name for name in self.payload_reads(seen) if name in before]
        self.assertEqual((old, seen.compressed), ([], 0))
        self.assertEqual(self.cli("maintenance", "runs")["result"]["runs"], [])

    def test_a_damaged_manifest_or_missing_object(self):
        self.configure(10**12)
        intact, _ = self.plan(1)
        [manifest] = self.manifests
        path = self.state / "objects" / "sha256" / manifest
        os.chmod(path, 0o600)
        path.write_bytes(b"x" * os.lstat(path).st_size)  # Same size, wrong bytes.
        damaged, _ = self.plan(1)
        # The damaged record's own object is still counted; its files, which
        # only the manifest names, are no longer known, exactly as before 27.02.
        self.assertEqual(damaged["budget"]["before"], "below")
        self.assertLessEqual(damaged["budget"]["stored_bytes"],
                             intact["budget"]["stored_bytes"])
        size = os.lstat(path).st_size
        path.unlink()
        missing, _ = self.plan(1)
        self.assertEqual(missing["budget"]["stored_bytes"],
                         damaged["budget"]["stored_bytes"] - size)

if __name__ == "__main__":
    unittest.main()
