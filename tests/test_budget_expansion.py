"""Budget plans are true upper bounds even when compression expands data (28.04)."""

import json
import os
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.holds import Attachment, budget_steps, pack_bound
from ledgislate.domain.retention import DAY, RetentionPolicy, Stage
from test_budget_incremental import CLASSES, run, store
from test_evidence_budget import BUDGET
from test_retention_maintenance import MaintenanceFixture

NOTHING = {"delete": [], "pack": [], "derive": []}


def rows_of(names, held=False):
    return [{"object": name, "attachments": [], "cases": ["case-1"],
             "holds": ["pin:keep"] if held else [], "classes": ["default"],
             "age_seconds": (len(names) - index) * DAY, "uncertain": False,
             "reason": "nothing_due", "derivatives": [], "collectible": False, "due": "original"}
            for index, name in enumerate(names)]


def plan(rows, storage, packed, planned, limit):
    calls = []

    def estimate(item):
        calls.append(item)
        return packed[item]

    attachments = tuple(Attachment(f"cap-{r['object']}", (r["object"],)) for r in rows)
    policy = RetentionPolicy((("default", (Stage(7, "lossless-pack"),)),), max_bytes=limit)
    return budget_steps({"objects": rows}, attachments, storage, policy, planned,
                        estimate=estimate), calls


class Planner(unittest.TestCase):
    def test_the_reviewed_expansion_is_reported_honestly(self):
        """Two 100-byte objects that pack to 12 and 108 bytes against a 112-byte budget."""
        rows = rows_of(["a", "b"], held=True)
        storage = {n: {"representation": "loose", "stored": 100} for n in ("a", "b")}
        packed = {"a": 12, "b": 108}
        result, calls = plan(rows, storage, packed, dict(NOTHING, pack=["a", "b"]), 112)
        budget = result["budget"]
        self.assertEqual((budget["after_age_stages_bytes"], budget["after_plan_bytes"]),
                         (120, 120))
        self.assertEqual((budget["status"], budget["shortfall_bytes"]), ("shortfall", 8))
        self.assertEqual(sorted(calls), ["a", "b"])
        # Unestimated, each counts at zlib's worst case, never at its stored size.
        self.assertEqual(pack_bound(100), 113)

    def test_an_expanding_object_is_never_a_budget_pack(self):
        rows = rows_of(["incompressible", "text"])
        storage = {n: {"representation": "loose", "stored": 1000}
                   for n in ("incompressible", "text")}
        packed = {"incompressible": 1013, "text": 90}
        result, _ = plan(rows, storage, packed, NOTHING, 1500)
        self.assertEqual((result["pack"], result["budget"]["status"]), (["text"], "met"))
        self.assertEqual(result["budget"]["after_plan_bytes"], 1090)

    def test_bounds_shrink_only_as_far_as_the_budget_needs(self):
        names = [f"o{i:03d}" for i in range(200)]
        rows = rows_of(names)
        storage = {n: {"representation": "loose", "stored": 1000} for n in names}
        packed = {n: 500 for n in names}
        due = dict(NOTHING, pack=list(names))
        # Within the stored size, but only after a few estimates replace their bounds.
        result, calls = plan(rows, storage, packed, due, 200 * 1000)
        needed = -(-(200 * pack_bound(1000) - 200 * 1000) // (pack_bound(1000) - 500))
        self.assertEqual((len(calls), result["budget"]["status"]), (needed, "met"))
        self.assertEqual(calls, names[:needed])  # Oldest first.
        # A generous budget estimates nothing at all.
        _, none = plan(rows, storage, packed, due, 200 * pack_bound(1000))
        self.assertEqual(none, [])

    def test_the_same_steps_as_knowing_every_saving_with_expansion(self):
        for seed in range(30):
            rows, attachments, storage, packed, planned = store(seed, 200)
            rng = random.Random(seed)
            for name in list(packed):  # Some objects grow when compressed.
                if rng.random() < 0.3:
                    packed[name] = min(pack_bound(storage[name]["stored"]),
                                       storage[name]["stored"] + rng.randrange(1, 40))
            total = sum(s["stored"] for s in storage.values())
            for fraction in (1.2, 1.0, 0.9, 0.5, 0.1):
                limit = max(1, int(total * fraction))
                with self.subTest(seed=seed, fraction=fraction):
                    full, _ = run(rows, attachments, storage, packed, planned, limit, eager=True)
                    lazy, _ = run(rows, attachments, storage, packed, planned, limit,
                                  eager=False)
                    for key in ("pack", "delete", "derive"):
                        self.assertEqual(lazy[key], full[key], key)
                    self.assertEqual(lazy["budget"]["status"], full["budget"]["status"])
                    # The lazy figure is an upper bound of the exact one.
                    self.assertGreaterEqual(lazy["budget"]["after_plan_bytes"],
                                            full["budget"]["after_plan_bytes"])
                    if lazy["budget"]["status"] == "met":
                        self.assertLessEqual(lazy["budget"]["after_plan_bytes"], limit)


class Store(MaintenanceFixture):
    def finalize_first(self):
        # One compressible and one incompressible report in the first case.
        (self.base / "text.json").write_text('{"line": "repeated"}\n' * 400)
        (self.base / "noise.bin").write_bytes(os.urandom(6000))
        self.cli("done", *self.here(), "--gate", "test/unit", "--file",
                 str(self.base / "text.json"), "--file", str(self.base / "noise.bin"),
                 "--request-id", "reports")
        return super().finalize_first()

    def configure(self, limit):
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().split("[retention]")[0] + BUDGET.format(limit=limit))

    def test_apply_reports_what_the_store_holds_afterwards(self):
        self.configure(10**12)
        stored = self.plan(10)[0]["budget"]["stored_bytes"]
        self.configure(stored)  # At budget, with packing due by age.
        result, path = self.plan(10)
        self.assertTrue(result["pack"])
        applied = self.apply(path)["result"]
        after = applied["stored_bytes_after"]
        self.assertLessEqual(after, result["budget"]["after_plan_bytes"])
        if result["budget"]["status"] == "met":
            self.assertLessEqual(after, stored)
        self.configure(10**12)
        self.assertEqual(self.plan(10)[0]["budget"]["stored_bytes"], after)
        self.reachable()


if __name__ == "__main__":
    unittest.main()
