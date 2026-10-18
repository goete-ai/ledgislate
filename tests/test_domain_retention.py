"""Task 16.01: retention policy classes, ordered stages and an injected UTC clock.

Pure evaluation over explicit policy snapshots and reference facts: exact
threshold boundaries in UTC seconds, clock rollback and skew, open, reopened
and successor cases, pins, class conflicts, policy revisions and strict
configuration. Nothing here reads a clock or deletes anything.
"""

from datetime import datetime, timezone
from pathlib import Path
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.coverage import parse_input_policy
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.retention import (DAY, Reference, RetentionPolicy, Stage, evaluate,
                                         parse_retention)

EXAMPLE = {"schema": 1, "retention": {
    "clock": "utc", "age_origin": "closed-use",
    "stages": [{"after_days": 7, "operation": "lossless-pack"},
               {"after_days": 30, "operation": "retain-declared-derivatives"},
               {"after_days": 180, "operation": "delete-payloads"}],
    "classes": {"failing": {"stages": [{"after_days": 30, "operation": "lossless-pack"},
                                       {"after_days": 365, "operation": "delete-payloads"}]},
                "release": {"stages": [{"after_days": 90, "operation": "lossless-pack"}]}}}}
CLOSED = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())


def closed(case="qual_a", cls="default", at=CLOSED, used=None, holds=()):
    return Reference(case, False, cls, at, used, holds)


class Policy(unittest.TestCase):
    def setUp(self):
        self.policy = parse_retention(EXAMPLE)

    def due(self, *refs, now, **options):
        return evaluate(self.policy, tuple(refs), now=now, **options)

    def test_threshold_boundaries_are_exact_utc_seconds(self):
        cases = [(7 * DAY - 1, "original"), (7 * DAY, "lossless"),
                 (30 * DAY - 1, "lossless"), (30 * DAY, "lossy-derivative"),
                 (180 * DAY - 1, "lossy-derivative"), (180 * DAY, "payload-deletion")]
        for offset, kind in cases:
            with self.subTest(offset=offset):
                result = self.due(closed(), now=CLOSED + offset)
                self.assertEqual((result["due"], result["age_seconds"]), (kind, offset))
                self.assertEqual(result["advance"], kind != "original")
        self.assertIn("unaffected", self.due(closed(), now=CLOSED)["validity"])

    def test_age_runs_from_the_latest_closure_or_use_of_any_reference(self):
        old = closed("qual_old", at=CLOSED)
        young = closed("qual_new", at=CLOSED + 100 * DAY)  # A successor case's own use.
        later_use = closed("qual_old", at=CLOSED, used=CLOSED + 170 * DAY)
        self.assertEqual(self.due(old, now=CLOSED + 180 * DAY)["due"], "payload-deletion")
        self.assertEqual(self.due(old, young, now=CLOSED + 180 * DAY)["due"], "lossy-derivative")
        self.assertEqual(self.due(later_use, now=CLOSED + 180 * DAY)["due"], "lossless")

    def test_open_reopened_cases_and_pins_hold_evidence(self):
        reopened = Reference("qual_a", True, "default")
        held = self.due(closed("qual_b"), reopened, now=CLOSED + 400 * DAY)
        self.assertEqual((held["due"], held["reason"]), ("lossless", "held"))
        self.assertIn("open_case:qual_a", held["holds"])
        pinned = self.due(closed(), now=CLOSED + 400 * DAY, pins=("audit",))
        self.assertEqual((pinned["due"], pinned["holds"]), ("lossless", ["pin:audit"]))
        selected = self.due(closed(holds=("current_selection",)), now=CLOSED + 400 * DAY)
        self.assertEqual(selected["due"], "lossless")
        only_open = self.due(reopened, now=CLOSED + 400 * DAY)
        self.assertEqual((only_open["due"], only_open["age_seconds"]), ("original", None))

    def test_clock_rollback_and_skew_are_conservative(self):
        future = closed(at=CLOSED + 10)
        behind = self.due(future, now=CLOSED)
        self.assertEqual((behind["uncertain"], behind["due"], behind["advance"]),
                         (True, "original", False))
        self.assertEqual(behind["reason"], "clock_behind_recorded_time")
        # Within a declared skew the age is simply zero, never negative.
        tolerant = RetentionPolicy(self.policy.classes, skew_seconds=60)
        result = evaluate(tolerant, (future,), now=CLOSED)
        self.assertEqual((result["uncertain"], result["age_seconds"]), (False, 0))
        # A clock that moved back keeps an already-advanced object where it is.
        kept = self.due(future, now=CLOSED, current="lossless")
        self.assertEqual((kept["due"], kept["advance"]), ("lossless", False))

    def test_class_conflicts_take_the_least_lossy_due_stage(self):
        refs = (closed("qual_pass"), closed("qual_fail", cls="failing"))
        result = self.due(*refs, now=CLOSED + 200 * DAY)
        self.assertEqual(result["classes"]["default"]["kind"], "payload-deletion")
        self.assertEqual(result["classes"]["failing"]["kind"], "lossless")
        self.assertEqual((result["due"], result["class_conflict"]), ("lossless", True))
        release = self.due(closed(cls="release"), closed("qual_b"), now=CLOSED + 60 * DAY)
        self.assertEqual(release["due"], "original")  # Release keeps originals for 90 days.
        undefined = self.due(closed(cls="benchmark"), now=CLOSED + 999 * DAY)
        self.assertEqual((undefined["due"], undefined["classes"]["benchmark"]["defined"]),
                         ("original", False))

    def test_policy_revisions_change_proposals_never_history(self):
        first = self.policy
        revised = parse_retention({"retention": {"stages": [
            {"after_days": 7, "operation": "lossless-pack"},
            {"after_days": 400, "operation": "delete-payloads"}]}})
        self.assertNotEqual(first.digest, revised.digest)
        at = CLOSED + 200 * DAY
        before = evaluate(first, (closed(),), now=at)
        after = evaluate(revised, (closed(),), now=at, current="lossy-derivative")
        self.assertEqual((before["policy"], before["due"]), (first.digest, "payload-deletion"))
        # A longer schedule cannot restore what an earlier stage already removed.
        self.assertEqual((after["policy"], after["due"], after["advance"]),
                         (revised.digest, "lossy-derivative", False))
        self.assertIn("nothing is restored", after["reason"])


class Configuration(unittest.TestCase):
    def test_example_configuration_and_strict_validation(self):
        example = tomllib.loads((ROOT / "examples/ledgislate.toml").read_text())
        policy = parse_retention(example)
        self.assertEqual([s.kind for s in policy.stages("default")],
                         ["lossless", "lossy-derivative", "payload-deletion"])
        self.assertIsNone(parse_retention({"schema": 1}))
        bad = {
            "unknown operation": [{"after_days": 7, "operation": "summarize-with-model"}],
            "compression after loss": [{"after_days": 7, "operation": "retain-declared-derivatives"},
                                       {"after_days": 30, "operation": "lossless-pack"}],
            "equal thresholds": [{"after_days": 7, "operation": "lossless-pack"},
                                 {"after_days": 7, "operation": "delete-payloads"}],
            "extra key": [{"after_days": 7, "operation": "lossless-pack", "kind": "lossless"}],
            "negative age": [{"after_days": -1, "operation": "lossless-pack"}],
        }
        for label, stages in bad.items():
            with self.subTest(label):
                with self.assertRaises(InvalidRequest):
                    parse_retention({"retention": {"stages": stages}})
        for retention in ({"clock": "local"}, {"age_origin": "created"}, {"unknown": 1},
                          {"classes": {"default": {"stages": []}}},
                          {"classes": {"Release": {"stages": []}}}):
            with self.subTest(retention):
                with self.assertRaises(InvalidRequest):
                    parse_retention({"retention": retention})
        # Invalid retention makes the whole configuration invalid, not permissive.
        with self.assertRaises(InvalidRequest):
            parse_input_policy({"schema": 1, "retention": {"stages": bad["unknown operation"]}})

    def test_stage_kinds_are_fixed_by_operation(self):
        self.assertEqual(Stage(1, "lossless-pack").kind, "lossless")
        self.assertEqual(Stage(1, "retain-declared-derivatives").kind, "lossy-derivative")
        with self.assertRaises(InvalidRequest):
            RetentionPolicy((("default", (Stage(30, "delete-payloads"),
                                          Stage(60, "retain-declared-derivatives"))),))


if __name__ == "__main__":
    unittest.main()

