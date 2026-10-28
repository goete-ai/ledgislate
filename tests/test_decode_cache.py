"""The decoded-projection cache is bounded by bytes (31.04).

It used to hold up to 4,096 entries of any size, every superseded version of a
case included, and cleared wholesale when full. Now:

- entries are evicted least recently used first, one at a time, until the
  total fits the budget, and an entry larger than the budget is not kept;
- a new version of a case drops that case's earlier versions;
- a long-lived process that reads many versions of many cases keeps its cache
  under the budget, where the old cache grew with every version;
- a hit is still used only while the file's identity matches, and every result
  equals an uncached decode.
"""

import gc
from pathlib import Path
import sys
import tracemalloc
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import parse_id
from ledgislate.storage import cases as stored
from ledgislate.storage.cases import DecodeCache
from ledgislate.storage.files import admit_root
from ledgislate.storage.publication import _manifest, read_root
from test_storage_performance import PerformanceFixture


class Unbounded(DecodeCache):
    """The pre-31.04 behaviour for comparison: every version kept, no byte bound."""

    def put(self, key, name, entry, size):
        self._entries[key] = (name, size, entry)
        self.size += size


class Bounds(unittest.TestCase):
    def test_least_recently_used_entries_go_one_at_a_time(self):
        cache = DecodeCache(100)
        for name in "abcd":
            cache.put(f"key-{name}", name, (name,), 30)
        self.assertEqual(len(cache), 3)  # "a" went alone; nothing was cleared wholesale.
        self.assertIsNone(cache.get("key-a"))
        cache.get("key-b")  # Now the most recently used.
        cache.put("key-e", "e", ("e",), 30)
        self.assertEqual([cache.get(k) for k in ("key-b", "key-c", "key-d", "key-e")],
                         [("b",), None, ("d",), ("e",)])
        self.assertLessEqual(cache.size, 100)

    def test_a_new_version_drops_the_old_and_oversized_entries_are_not_kept(self):
        cache = DecodeCache(100)
        cache.put("v1", "case", ("one",), 40)
        cache.put("v2", "case", ("two",), 40)
        self.assertEqual((cache.get("v1"), cache.get("v2"), cache.size), (None, ("two",), 40))
        cache.put("huge", "other", ("huge",), 101)
        self.assertEqual((cache.get("huge"), cache.size), (None, 40))
        cache.clear()
        self.assertEqual((len(cache), cache.size), (0, 0))


class LongLived(PerformanceFixture):
    """Many versions of several cases read in one process."""

    def setUp(self):
        super().setUp()
        self.root = admit_root(self.state)
        self.cases = [self.case] + [f"qual_{digit * 32}" for digit in "cde"]
        for name in self.cases[1:]:
            self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                     "--qualification", name, "--request-id", f"begin-{name}")
        stored._DECODED.clear()
        self.written = 0

    def read_versions(self, count):
        """Write `count` results, reading every case back after each, as a server would."""
        for _ in range(count):
            self.history(1, start=self.written)
            self.written += 1
            book = stored.load_cases(self.root)
            yield [book.get(parse_id(name, "qualification")) for name in self.cases]

    def test_the_cache_stays_under_its_budget_over_many_versions(self):
        budget = 64 << 10
        with mock.patch.object(stored, "_DECODED", DecodeCache(budget)):
            for _ in self.read_versions(30):
                self.assertLessEqual(stored._DECODED.size, budget)
            # At most one version of each case: earlier ones were dropped, and
            # the budget evicted least recently used cases one at a time.
            kept = [entry[0] for entry in stored._DECODED._entries.values()]
            self.assertEqual(len(kept), len(set(kept)))
            self.assertLessEqual(len(kept), len(self.cases))

    def test_retained_memory_does_not_grow_with_versions(self):
        def retained(cache):
            with mock.patch.object(stored, "_DECODED", cache):
                gc.collect()
                tracemalloc.start()
                for _ in self.read_versions(25):
                    pass
                gc.collect()
                current = tracemalloc.get_traced_memory()[0]
                tracemalloc.stop()
            return current, len(cache)

        bounded, kept = retained(DecodeCache(stored.DECODED_BUDGET))
        unbounded, kept_before = retained(Unbounded(stored.DECODED_BUDGET))
        self.assertEqual(kept, len(self.cases))
        self.assertGreaterEqual(kept_before, 25)  # Every version, as before 31.04.
        self.assertLess(bounded, unbounded)

    def test_hits_revalidate_file_identity_and_equal_an_uncached_decode(self):
        self.history(3)
        case_id = parse_id(self.case, "qualification")
        first = stored.load_cases(self.root).get(case_id)
        self.assertEqual(len(stored._DECODED), 1)  # Only the case asked for.
        with mock.patch.object(stored, "parse_canonical", side_effect=AssertionError("reread")):
            self.assertEqual(stored.load_cases(self.root).get(case_id), first)  # A hit.
        # Rewrite the file in place with the same bytes: its identity changes.
        manifest = _manifest(self.root, read_root(self.root), stored._OS)
        path = self.state / "projections" / (manifest["projections"][self.case]
                                             .split(":", 1)[1] + ".json")
        data = path.read_bytes()
        path.chmod(0o600)
        path.unlink()
        path.write_bytes(data)
        reads = []
        real = stored.read_regular
        with mock.patch.object(stored, "read_regular",
                               lambda p, **k: reads.append(p) or real(p, **k)):
            self.assertEqual(stored.load_cases(self.root).get(case_id), first)
        self.assertIn(path, reads)  # Read and verified again, not served from memory.
        stored._DECODED.clear()
        self.assertEqual(stored.load_cases(self.root).get(case_id), first)


if __name__ == "__main__":
    unittest.main()
