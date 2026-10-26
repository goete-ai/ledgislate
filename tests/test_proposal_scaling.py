"""Retention proposals and budget checks in linear time (30.01)."""

from pathlib import Path
import random
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import CaseBook
from ledgislate.domain.holds import Attachment, Lease, proposal_objects, propose
from ledgislate.domain.retention import DAY
from ledgislate.storage import cases as stored_cases
from test_evidence_budget import BUDGET, policy
from test_retention_maintenance import MaintenanceFixture


class Counted(tuple):
    """Attachments that count how often they are walked."""

    walks = 0

    def __iter__(self):
        type(self).walks += 1
        return super().__iter__()


def store(seed: int, count: int) -> tuple[Attachment, ...]:
    """Captures sharing objects, with derivatives of derivatives and dangling originals."""
    rng = random.Random(seed)
    names = [f"cap_{i:032x}" for i in range(count)]
    found = []
    for index, name in enumerate(names):
        objects = {f"sha256:{rng.randrange(count * 2):064x}"
                   for _ in range(rng.randrange(1, 4))}
        derived = None
        if index and rng.random() < 0.3:
            derived = rng.choice(names[:index] + ["cap_" + "f" * 32])  # Sometimes unknown.
        found.append(Attachment(name, tuple(sorted(objects)), derived))
    return tuple(found)


class Proposal(unittest.TestCase):
    def test_attachments_are_walked_a_constant_number_of_times(self):
        walks = []
        for count in (100, 1000, 5000):
            attachments = Counted(store(count, count))
            Counted.walks = 0
            result = propose(CaseBook(), "gen", attachments, (), {}, policy(None), now=DAY)
            self.assertEqual(len(result["objects"]),
                             len(proposal_objects(tuple(attachments))))
            walks.append(Counted.walks)
        # Before 30.01 the derivatives of each object walked them all again.
        self.assertEqual(walks, [walks[0]] * 3)
        self.assertLessEqual(walks[0], 3)

    def test_derivatives_match_a_brute_force_join(self):
        for seed in range(25):
            attachments = store(seed, 300)
            leases = (Lease("tok", DAY * 2, (attachments[0].capture,)),)
            pins = {attachments[-1].capture: "keep"}
            with self.subTest(seed=seed):
                result = propose(CaseBook(), "gen", attachments, leases, pins,
                                 policy(None), now=DAY)
                for row in result["objects"]:
                    expected = sorted(a.capture for a in attachments
                                      if a.derived_from in row["attachments"])
                    self.assertEqual(row["derivatives"], expected)
                # Rows are exactly the objects the budget check counts.
                self.assertEqual([r["object"] for r in result["objects"]],
                                 proposal_objects(attachments))


class BudgetCheck(MaintenanceFixture):
    def configure(self, limit):
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().split("[retention]")[0] + BUDGET.format(limit=limit))

    def stored_bytes(self):
        return self.cli("status", *self.here())["result"]["budget"]["stored_bytes"]

    def test_the_check_equals_the_plan_and_loads_no_cases(self):
        self.second_case()
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "shared-log")  # Shares an object with the first case.
        self.configure(10**12)
        self.assertEqual(self.stored_bytes(), self.plan(1)[0]["budget"]["stored_bytes"])
        # After packing and payload deletion the representations differ, and agree again.
        self.configure(1)
        result, path = self.plan(400)
        self.assertTrue(result["pack"] or result["delete"])
        self.apply(path)
        self.configure(10**12)
        self.assertEqual(self.stored_bytes(), self.plan(400)[0]["budget"]["stored_bytes"])
        # The check itself loads no case: only capture records and object sizes.
        from ledgislate.cli.maintenance import budget_check
        ledger, root = self.ledger()
        with mock.patch.object(stored_cases, "load_cases_snapshot",
                               side_effect=AssertionError("cases loaded")), \
                mock.patch("ledgislate.cli.maintenance.propose",
                           side_effect=AssertionError("proposal built")):
            checked = budget_check(ledger, root)
        self.assertEqual(checked["stored_bytes"], self.plan(400)[0]["budget"]["stored_bytes"])


if __name__ == "__main__":
    unittest.main()
