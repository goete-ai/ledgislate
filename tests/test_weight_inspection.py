"""Weights remain visible for frozen obligations without runtime gate rows."""

from dataclasses import fields
import unittest

from test_gate_weights import WeightFixture, gate, profile, source
from ledgislate.api import v1 as api
from ledgislate.domain.errors import InvalidRequest
from test_storage_files import listing


class MissingRuntimeWeights(WeightFixture):
    def test_policy_added_obligation_reports_authored_weight_without_inventing_runtime(self):
        case_id = self.new_case()
        self.record_claim(case_id)
        before = self.case(case_id).qualification
        self.refresh(case_id,
            gate("check", inputs={"mode": "candidate"})
            + gate("later", weight={"duration_ms": 190})
            + profile(("check", "later")))
        after = self.case(case_id).qualification
        self.assertEqual(after.results, before.results)
        self.assertEqual([gate.id for gate in after.gates], ["check"])
        state = listing(self.root.path)

        status = self.status(case_id)
        self.assertFalse(status["ready"])
        self.assertEqual(status["missing_runtime"], ["later"])
        rows = {row["gate"]: row for row in status["gates"]}
        row = rows["later"]
        self.assertEqual((row["runtime_present"], row["epoch"], row["revision"],
                          row["selected"], row["ready"]), (False, None, None, None, False))
        self.assertEqual((row["weight"]["source"], row["weight"]["duration_ms"]),
                         ("authored", 190))
        self.assertEqual(self.status(case_id, "--gate", "later")["gates"], [row])

        qualification = api.Ledger.open(str(self.root.path)).qualification(str(case_id))
        snapshot = qualification.snapshot()
        missing = snapshot.gate("later")
        self.assertEqual((missing.runtime_present, missing.epoch, missing.revision,
                          missing.weight.source, missing.weight.duration_ms),
                         (False, None, None, "authored", 190))
        self.assertEqual(qualification.weight("later"), missing.weight)
        self.assertFalse(snapshot.ready)
        self.assertTrue(snapshot.gate("check").ready)
        with self.assertRaisesRegex(InvalidRequest, "no runtime row"):
            snapshot.expected(("later",))
        self.assertIn("check", snapshot.expected(("check",))["gates"])
        self.assertEqual(listing(self.root.path), state)

    def test_missing_runtime_without_authored_weight_stays_unknown(self):
        case_id = self.new_case(authored=source(), rows=())
        status = self.status(case_id, "--gate", "check")
        row = status["gates"][0]
        self.assertFalse(row["runtime_present"])
        self.assertEqual((row["weight"]["source"], row["weight"]["duration_ms"]),
                         ("unknown", None))
        snapshot = api.Ledger.open(str(self.root.path)).qualification(str(case_id)).snapshot()
        self.assertEqual(snapshot.gate("check").weight.source, "unknown")
        self.assertFalse(snapshot.ready)

    def test_previous_public_gate_constructor_gets_a_detached_unknown_default(self):
        case_id = self.new_case()
        current = api.Ledger.open(str(self.root.path)).qualification(str(case_id)).snapshot().gate("check")
        original = {field.name: getattr(current, field.name) for field in fields(current)
                    if field.name not in ("weight", "runtime_present")}
        first, second = api.GateSnapshot(**original), api.GateSnapshot(**original)
        self.assertEqual((first.weight.source, first.weight.duration_ms), ("unknown", None))
        self.assertIsNot(first.weight, second.weight)
        object.__setattr__(first.weight, "duration_ms", 99)
        self.assertIsNone(second.weight.duration_ms)


if __name__ == "__main__":
    unittest.main()
