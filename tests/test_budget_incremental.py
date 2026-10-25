"""Incremental budget reclamation planning that stops once the shortfall is covered (27.03)."""

import json
import random
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.holds import Attachment, budget_steps, pack_bound
from ledgislate.domain.identity import parse_digest
from ledgislate.domain.retention import DAY, RetentionPolicy, Stage
from ledgislate.storage import representations
from test_budget_accounting import Sentinels
from test_evidence_budget import BUDGET, STAGES
from test_git_commit_wrapper import RUNTIME
from test_retention_gate import killed_at
from test_retention_maintenance import MaintenanceFixture

CLASSES = {"default": STAGES, "packing": (Stage(7, "lossless-pack"),),
           "keep": (Stage(7, "lossless-pack"), Stage(30, "retain-declared-derivatives"))}


def store(seed: int, count: int):
    """A random store: rows, attachments sharing objects, sizes and age-driven steps."""
    rng = random.Random(seed)
    rows, storage, packed = [], {}, {}
    for index in range(count):
        name = f"o{index:05d}"
        holds = ["open_case:q"] if rng.random() < 0.15 else []
        age = None if rng.random() < 0.05 else rng.randrange(0, 400) * DAY
        rows.append({"object": name, "attachments": [], "cases": ["case-1"], "holds": holds,
                     "classes": [rng.choice(sorted(CLASSES))], "age_seconds": age,
                     "uncertain": rng.random() < 0.03, "reason": "nothing_due",
                     "derivatives": [], "collectible": False, "due": "original"})
        stored = rng.randrange(10, 5000)
        if rng.random() < 0.2:
            storage[name] = {"representation": "packed", "stored": stored, "packed": stored}
        else:
            storage[name] = {"representation": "loose", "stored": stored}
            packed[name] = max(1, stored // rng.randrange(1, 8))
    names = [r["object"] for r in rows]
    attachments = []
    for index in range(count):
        objects = {names[index]} | ({rng.choice(names)} if rng.random() < 0.1 else set())
        attachments.append(Attachment(f"cap-{index:05d}", tuple(sorted(objects))))
    planned = {"delete": [a.capture for a in attachments if rng.random() < 0.05],
               "pack": sorted(n for n in names if storage[n]["representation"] == "loose"
                              and rng.random() < 0.3),
               "derive": []}
    return rows, tuple(attachments), storage, packed, planned


def run(rows, attachments, storage, packed, planned, limit, *, eager):
    """Plan with every packing saving known up front (eager), or estimated on demand."""
    calls = []
    policy = RetentionPolicy(tuple(sorted(CLASSES.items())), max_bytes=limit)
    if eager:
        known = {o: dict(s, packed=packed[o]) if o in packed else s for o, s in storage.items()}
        return budget_steps({"objects": rows}, attachments, known, policy, planned), calls

    def estimate(item):
        calls.append(item)
        return packed[item]

    return budget_steps({"objects": rows}, attachments, storage, policy, planned,
                        estimate=estimate), calls


class Planner(unittest.TestCase):
    def test_the_same_steps_as_knowing_every_saving(self):
        for seed in range(40):
            rows, attachments, storage, packed, planned = store(seed, 300)
            total = sum(s["stored"] for s in storage.values())
            for fraction in (1.1, 0.99, 0.9, 0.7, 0.4, 0.1, 0.0):
                limit = max(1, int(total * fraction))
                with self.subTest(seed=seed, fraction=fraction):
                    full, _ = run(rows, attachments, storage, packed, planned, limit, eager=True)
                    lazy, calls = run(rows, attachments, storage, packed, planned, limit,
                                      eager=False)
                    for key in ("pack", "delete", "derive"):
                        self.assertEqual(lazy[key], full[key], key)
                    for key in ("status", "before", "stored_bytes"):
                        self.assertEqual(lazy["budget"][key], full["budget"][key], key)
                    if full["budget"]["status"] == "shortfall":
                        self.assertEqual(lazy["budget"]["shortfall_bytes"],
                                         full["budget"]["shortfall_bytes"])
                        self.assertEqual(lazy["budget"]["remaining"],
                                         full["budget"]["remaining"])
                    self.assertEqual(len(calls), len(set(calls)))  # Never twice.
                    if lazy["budget"]["before"] != "over":
                        self.assertEqual(calls, [])

    def test_a_small_shortfall_examines_only_what_it_needs(self):
        count = 5000
        rows = [{"object": f"o{i:05d}", "attachments": [], "cases": ["case-1"], "holds": [],
                 "classes": ["default"], "age_seconds": (count - i) * DAY, "uncertain": False,
                 "reason": "nothing_due", "derivatives": [], "collectible": False,
                 "due": "original"} for i in range(count)]
        storage = {r["object"]: {"representation": "loose", "stored": 1000} for r in rows}
        packed = {name: 100 for name in storage}
        attachments = tuple(Attachment(f"cap-{r['object']}", (r["object"],)) for r in rows)
        nothing = {"delete": [], "pack": [], "derive": []}
        # 2,500 bytes over: three packs of the oldest objects cover it.
        result, calls = run(rows, attachments, storage, packed, nothing,
                            count * 1000 - 2500, eager=False)
        self.assertEqual((result["pack"], result["delete"], result["budget"]["status"]),
                         (["o00000", "o00001", "o00002"], [], "met"))
        self.assertEqual(calls, ["o00000", "o00001", "o00002"])
        # When everything is due by age anyway, unestimated packs count at zlib's
        # worst case (28.04), so only as many are estimated as that bound needs.
        due = dict(nothing, pack=sorted(storage))
        result, calls = run(rows, attachments, storage, packed, due, count * 1000 - 2500,
                            eager=False)
        self.assertEqual((result["pack"], result["budget"]["status"]), ([], "met"))
        bound = pack_bound(1000)  # 1013 bytes for each unestimated object.
        needed = -(-(count * bound - (count * 1000 - 2500)) // (bound - 100))
        self.assertEqual(len(calls), needed)
        self.assertLess(needed, count // 50)
        self.assertEqual(result["budget"]["after_age_stages_bytes"],
                         needed * 100 + (count - needed) * bound)
        self.assertLessEqual(result["budget"]["after_age_stages_bytes"], count * 1000 - 2500)

    def test_an_unreachable_budget_estimates_only_eligible_objects(self):
        rows, attachments, storage, packed, _ = store(7, 200)
        held = [dict(r, holds=["pin:audit"], classes=["packing"]) for r in rows]
        nothing = {"delete": [], "pack": [], "derive": []}
        result, calls = run(held, attachments, storage, packed, nothing, 1, eager=False)
        self.assertEqual((result["delete"], result["budget"]["status"]), ([], "shortfall"))
        loose = {o for o, s in storage.items() if s["representation"] == "loose"}
        self.assertEqual(set(calls), loose)  # Held evidence may only be packed.
        self.assertTrue(all("pin:audit" in r["reason"] for r in result["budget"]["remaining"]))

    def test_shared_objects_are_counted_once_and_freed_last(self):
        rows = [{"object": name, "attachments": [], "cases": ["case-1"], "holds": [],
                 "classes": ["default"], "age_seconds": age * DAY, "uncertain": False,
                 "reason": "nothing_due", "derivatives": [], "collectible": False,
                 "due": "original"} for name, age in (("shared", 300), ("a", 200), ("b", 100))]
        storage = {n: {"representation": "packed", "stored": 100, "packed": 100}
                   for n in ("shared", "a", "b")}
        attachments = (Attachment("cap-a", ("a", "shared")), Attachment("cap-b", ("b", "shared")))
        nothing = {"delete": [], "pack": [], "derive": []}
        first, _ = run(rows, attachments, storage, {}, nothing, 250, eager=False)
        # Deleting cap-a frees only "a": the shared object still has cap-b.
        self.assertEqual((first["delete"], first["budget"]["after_plan_bytes"]),
                         (["cap-a"], 200))
        both, _ = run(rows, attachments, storage, {}, nothing, 50, eager=False)
        self.assertEqual((both["delete"], both["budget"]["after_plan_bytes"]),
                         (["cap-a", "cap-b"], 0))


class Store(MaintenanceFixture):
    MESSAGES = 20

    def finalize_first(self):
        messages = [arg for index in range(self.MESSAGES)
                    for arg in ("--message", f"old evidence {index}: " + "x" * 4000)]
        self.cli("done", *self.here(), "--gate", "test/unit", *messages, "--request-id", "many")
        return super().finalize_first()

    def configure(self, limit):
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().split("[retention]")[0] + BUDGET.format(limit=limit))

    def stored_total(self):
        self.configure(10**12)
        return self.plan(1)[0]["budget"]["stored_bytes"]

    def test_a_small_shortfall_reads_only_the_candidates_it_needs(self):
        stored = self.stored_total()
        for days in (1, 10):  # Budget packing, then packing already due by age.
            with self.subTest(days=days):
                self.configure(stored - 100)
                with Sentinels(self.state) as seen:
                    result, _ = self.plan(days)
                self.assertEqual((result["budget"]["status"], result["delete"]), ("met", []))
                self.assertEqual(seen.compressed, 1)
                self.assertLessEqual(len(seen.reads), 2)  # One payload, and a manifest at most.
        result, path = self.plan(1)
        applied = self.apply(path)["result"]
        self.assertEqual(len(applied["packed"]), 1)
        self.configure(stored - 100)
        self.assertEqual(self.plan(1)[0]["budget"]["before"], "below")
        self.reachable()

    def test_a_writer_between_plan_and_apply(self):
        self.second_case()
        self.configure(1)
        result, path = self.plan(200)
        self.assertIn(self.message, result["delete"])
        # Another writer pins planned evidence and records new evidence meanwhile.
        self.cli("retention", "pin", "--capture", self.message, "--reason", "keep")
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "meanwhile",
                 "--request-id", "meanwhile")
        applied = self.apply(path)["result"]
        self.assertNotIn(self.message, applied["deleted"])
        self.assertIn({"step": "delete", "subject": self.message, "reason": "held: pin:keep"},
                      applied["dropped"])
        self.assertTrue(applied["deleted"])
        self.assertEqual(self.availability(self.message), "owned_original")
        self.reachable()

    def test_process_death_mid_apply_resumes_without_duplicates(self):
        self.configure(1)
        result, path = self.plan(200)
        self.assertTrue(result["delete"])
        # Dies after tombstones and loose removals, before packs and the receipt.
        died = subprocess.run(
            [sys.executable, "-B", "-c", killed_at("ledgislate.storage.deletion",
                                                   "drop_packed"),
             "maintenance", "apply", "--plan", str(path), "--request-id", "budget",
             "--state-root", str(self.state), "--json"],
            capture_output=True, text=True, timeout=120, env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(died.returncode, 9, died.stderr)
        self.assertEqual(len(self.intents()), 1)
        first = self.cli("maintenance", "apply", "--plan", str(path), "--request-id",
                         "budget")["result"]
        again = self.cli("maintenance", "apply", "--plan", str(path), "--request-id",
                         "budget")["result"]
        # A replay of the same receipt, not a second application.
        self.assertEqual((first["publication"]["state"], again["publication"]["state"]),
                         ("published", "replayed"))
        self.assertEqual({k: v for k, v in again.items() if k != "publication"},
                         {k: v for k, v in first.items() if k != "publication"})
        self.assertEqual(self.intents(), [])
        self.assertEqual(sorted(first["deleted"]), sorted(result["delete"]))
        for capture in first["deleted"]:
            self.assertEqual(self.availability(capture), "deleted_by_policy")
        receipts = [p for p in (self.state / "transactions").iterdir()
                    if "budget" in p.read_text()]
        self.assertEqual(len(receipts), 1)
        self.reachable()


if __name__ == "__main__":
    unittest.main()
