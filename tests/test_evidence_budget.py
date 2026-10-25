"""Aggregate evidence size budget driving the retention stages (25.01)."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.holds import Attachment, budget_steps
from ledgislate.domain.identity import parse_id
from ledgislate.domain.retention import DAY, RetentionPolicy, Stage, parse_retention
from ledgislate.storage.inspection import inspect
from test_retention_maintenance import MaintenanceFixture

STAGES = (Stage(7, "lossless-pack"), Stage(30, "retain-declared-derivatives"),
          Stage(180, "delete-payloads"))


def policy(limit, stages=STAGES, extra=()):
    return RetentionPolicy((("default", stages),) + tuple(extra), max_bytes=limit)


def row(name, age, *, holds=(), classes=("default",), cases=("case-1",), uncertain=False):
    return {"object": name, "attachments": [f"cap-{name}"], "cases": list(cases),
            "holds": list(holds), "classes": list(classes), "age_seconds": age,
            "uncertain": uncertain, "reason": "nothing_due", "derivatives": [],
            "collectible": False, "due": "original"}


def loose(stored, packed):
    return {"representation": "loose", "stored": stored, "packed": packed}


def plan(rows, storage, limit, *, attachments=None, planned=None, retention=None):
    attachments = attachments or tuple(Attachment(f"cap-{r['object']}", (r["object"],))
                                       for r in rows)
    return budget_steps({"objects": rows}, attachments, storage, retention or policy(limit),
                        planned or {"delete": [], "pack": [], "derive": []})


class Planner(unittest.TestCase):
    def test_below_at_and_without_a_budget(self):
        rows = [row("a", 10 * DAY)]
        storage = {"a": loose(100, 40)}
        for limit, before in ((101, "below"), (100, "at")):
            with self.subTest(limit=limit):
                result = plan(rows, storage, limit)
                self.assertEqual((result["budget"]["before"], result["budget"]["status"],
                                  result["pack"], result["delete"]), (before, "met", [], []))
        self.assertIsNone(budget_steps({"objects": rows}, (), storage, policy(None),
                                       {"delete": [], "pack": [], "derive": []}))

    def test_packing_first_then_deletion_oldest_first(self):
        rows = [row("young", 1 * DAY), row("old", 50 * DAY), row("older", 90 * DAY)]
        storage = {"young": loose(100, 90), "old": loose(100, 90), "older": loose(100, 90)}
        # Packing the two oldest saves 20 bytes: enough for a 280-byte budget,
        # so the youngest is left as it is.
        packed = plan(rows, storage, 280)
        self.assertEqual((packed["pack"], packed["delete"], packed["budget"]["status"]),
                         (["older", "old"], [], "met"))
        # A tighter budget then deletes whole captures, oldest first, listing
        # the derivatives their class declares.
        deleted = plan(rows, storage, 150)
        self.assertEqual(deleted["delete"], ["cap-older", "cap-old"])
        self.assertEqual(deleted["derive"], ["older", "old"])
        self.assertEqual(deleted["budget"]["after_plan_bytes"], 90)
        # Only the operations every referencing class configures are used.
        packing_only = plan(rows, storage, 150, retention=policy(150, (Stage(7, "lossless-pack"),)))
        self.assertEqual((packing_only["delete"], packing_only["budget"]["status"]),
                         ([], "shortfall"))
        self.assertIn("no class referencing it configures delete-payloads",
                      packing_only["budget"]["remaining"][0]["reason"])

    def test_held_evidence_is_packed_but_never_deleted(self):
        rows = [row("held", 400 * DAY, holds=["open_case:q2"]), row("pinned", 300 * DAY,
                                                                   holds=["pin:audit"]),
                row("free", 10 * DAY), row("unknown", None, holds=["open_case:q3"]),
                row("skewed", 20 * DAY, uncertain=True)]
        storage = {name: loose(100, 100) for name in ("held", "pinned", "free", "unknown",
                                                     "skewed")}
        result = plan(rows, storage, 1)
        self.assertEqual(result["delete"], ["cap-free"])
        budget = result["budget"]
        self.assertEqual((budget["status"], budget["shortfall_bytes"]), ("shortfall", 399))
        reasons = {r["object"]: r["reason"] for r in budget["remaining"]}
        self.assertEqual(reasons["held"], "held: open_case:q2")
        self.assertEqual(reasons["pinned"], "held: pin:audit")
        self.assertEqual(reasons["unknown"], "held: open_case:q3")
        self.assertEqual(reasons["skewed"], "nothing_due")

    def test_shared_objects_are_freed_only_with_their_last_capture(self):
        rows = [dict(row("shared", 200 * DAY), attachments=["cap-a", "cap-b"])]
        storage = {"shared": loose(100, 100)}
        both = (Attachment("cap-a", ("shared",)), Attachment("cap-b", ("shared",)))
        result = plan(rows, storage, 50, attachments=both)
        self.assertEqual((result["delete"], result["budget"]["after_plan_bytes"]),
                         (["cap-a", "cap-b"], 0))
        # One attachment held by a pin keeps the shared bytes stored.
        held = [dict(rows[0], holds=["pin:keep"])]
        kept = plan(held, storage, 50, attachments=both)
        self.assertEqual((kept["delete"], kept["budget"]["status"]), ([], "shortfall"))

    def test_age_driven_steps_count_first(self):
        rows = [row("aged", 200 * DAY), row("fresh", 1 * DAY)]
        storage = {"aged": loose(100, 100), "fresh": loose(100, 100)}
        result = plan(rows, storage, 100, planned={"delete": ["cap-aged"], "pack": [],
                                                    "derive": []})
        self.assertEqual(result["budget"]["after_age_stages_bytes"], 100)
        self.assertEqual((result["pack"], result["delete"], result["budget"]["status"]),
                         ([], [], "met"))

    def test_the_budget_is_part_of_the_policy_snapshot(self):
        base = {"retention": {"stages": [{"after_days": 7, "operation": "lossless-pack"}]}}
        plain = parse_retention(base)
        budgeted = parse_retention({"retention": dict(base["retention"], max_bytes=1000)})
        self.assertEqual(plain, RetentionPolicy((("default", (Stage(7, "lossless-pack"),)),)))
        self.assertNotEqual(plain.digest, budgeted.digest)
        self.assertNotEqual(budgeted.digest, parse_retention(
            {"retention": dict(base["retention"], max_bytes=2000)}).digest)
        for bad in (0, -1, "1000", 1.5, True):
            with self.subTest(bad=bad), self.assertRaises(InvalidRequest):
                parse_retention({"retention": dict(base["retention"], max_bytes=bad)})


BUDGET = """
[retention]
clock = "utc"
age_origin = "closed-use"
max_bytes = {limit}

[[retention.stages]]
after_days = 7
operation = "lossless-pack"

[[retention.stages]]
after_days = 180
operation = "delete-payloads"
"""


class Store(MaintenanceFixture):
    def budget(self, limit):
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().split("[retention]")[0] + BUDGET.format(limit=limit))

    def test_budget_reports_and_applies_with_the_ordinary_records(self):
        self.budget(10**9)
        early, _ = self.plan(1)  # No age stage is due yet.
        self.assertEqual((early["budget"]["before"], early["budget"]["status"],
                          early["pack"], early["delete"]), ("below", "met", [], []))
        stored = early["budget"]["stored_bytes"]
        self.assertGreater(stored, 0)
        self.budget(stored)
        self.assertEqual(self.plan(1)[0]["budget"]["before"], "at")
        self.budget(1)
        over, path = self.plan(1)
        self.assertEqual(over["budget"]["before"], "over")
        self.assertIn(self.message, over["delete"])
        # These short messages would not shrink packed, so no budget pack is
        # proposed for them (28.04); deletion meets the budget instead.
        self.assertEqual(over["pack"], [])
        applied = self.apply(path)["result"]
        self.assertEqual(applied["budget"], over["budget"])
        self.assertIn(self.message, applied["deleted"])
        self.assertEqual(self.availability(self.message), "deleted_by_policy")
        ledger, root = self.ledger()
        tombstone = json.loads((self.state / "tombstones" / f"{self.message}.json").read_text())
        self.assertEqual(tombstone["policy"], f"retention-policy:{over['policy']}")
        self.reachable()

    def test_open_cases_hold_and_the_shortfall_names_them(self):
        (self.repo_path / "src/app.py").write_text("second change\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.case = second = self.cli("begin", *self.here(), "--profile", "commit",
                                      "--request-id", "begin-2")["result"]["qualification"]
        self.cli("done", *self.here(), "--gate", "review/diff", "--message",
                 "second case: open and held", "--request-id", "second-review")
        held = next(c for c in self.captures_of(second))
        self.budget(1)
        result, path = self.plan(1)
        budget = result["budget"]
        self.assertEqual(budget["status"], "shortfall")
        self.assertNotIn(held, result["delete"])
        self.assertTrue(any(f"open_case:{second}" in r["reason"] for r in budget["remaining"]))
        self.apply(path)
        self.assertEqual(self.availability(held), "owned_original")

    def test_apply_revalidates_holds_and_policy(self):
        self.budget(1)
        result, path = self.plan(1)
        self.assertIn(self.message, result["delete"])
        self.cli("retention", "pin", "--capture", self.message, "--reason", "legal hold")
        applied = self.apply(path)["result"]
        self.assertNotIn(self.message, applied["deleted"])
        self.assertIn({"step": "delete", "subject": self.message,
                       "reason": "held: pin:legal hold"}, applied["dropped"])
        self.assertEqual(self.availability(self.message), "owned_original")
        # A changed budget is a new policy snapshot: an older plan is refused.
        self.cli("retention", "unpin", "--capture", self.message)
        _, stale = self.plan(1)
        self.budget(2)
        self.assertEqual(self.apply(stale, expect=2)["error"]["code"], "conflict")


if __name__ == "__main__":
    unittest.main()
