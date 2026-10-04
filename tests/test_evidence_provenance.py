"""Evidence origins: assertions, imports and executions kept apart."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.catalogue import EvidencePolicy
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.provenance import (ExecutionReceipt, Origin, admissible, import_report,
                                          issue_execution_receipt, origin_from_request,
                                          with_verification)

EXECUTION_ONLY = EvidencePolicy(("execution",))
MESSAGES = EvidencePolicy(("message",))
ANY = EvidencePolicy()


def executed(candidate="cand-1", epoch=2):
    receipt = issue_execution_receipt("run-7", candidate, epoch, (("exit", "0"),))
    return Origin("captured_execution", claimed_run="run-7", claimed_candidate=candidate,
                  claimed_epoch=epoch, execution=receipt)


class Origins(unittest.TestCase):
    def test_requests_cannot_claim_directly_observed_execution(self):
        with self.assertRaisesRegex(InvalidRequest, "cannot label evidence as directly observed"):
            origin_from_request({"kind": "captured_execution", "run": "run-7"})
        for kind in ("derived", "verified_execution", "manual"):
            with self.assertRaises(InvalidRequest):
                origin_from_request({"kind": kind})
        with self.assertRaises(InvalidRequest):
            origin_from_request({"kind": "imported_report", "execution": {"run": "x"}})
        value = origin_from_request({"kind": "imported_report", "run": "ci-41",
                                     "candidate": "cand-1", "epoch": 2, "actor": "agent"})
        self.assertEqual((value.kind, value.claimed_run, value.actor, value.execution),
                         ("imported_report", "ci-41", "agent", None))

    def test_forged_execution_tags_are_refused(self):
        with self.assertRaisesRegex(InvalidRequest, "runner-issued execution receipt"):
            Origin("captured_execution", claimed_run="run-7", claimed_candidate="c",
                   claimed_epoch=0)
        with self.assertRaisesRegex(InvalidRequest, "issued only by the runner"):
            ExecutionReceipt("run-7", "c", 0, (), object())
        with self.assertRaises(InvalidRequest):
            Origin("captured_execution", execution={"run_id": "run-7"})
        genuine = executed()
        with self.assertRaisesRegex(InvalidRequest, "issued only by the runner"):
            replace(genuine.execution, _issuer=None)
        with self.assertRaisesRegex(InvalidRequest, "claims must equal its receipt"):
            replace(genuine, claimed_candidate="cand-2")
        with self.assertRaisesRegex(InvalidRequest, "only captured execution"):
            Origin("imported_report", execution=genuine.execution)
        with self.assertRaises(FrozenInstanceError):
            genuine.kind = "imported_report"

    def test_verification_annotates_without_changing_the_origin(self):
        imported = origin_from_request({"kind": "imported_report", "run": "r", "candidate": "c",
                                        "epoch": 0})
        verified = with_verification(imported, (("signature", "valid"),))
        self.assertEqual((verified.kind, verified.verification),
                         ("imported_report", (("signature", "valid"),)))
        self.assertEqual(admissible(EXECUTION_ONLY, "file", verified, candidate_id="c",
                                    epoch=0)[0], False)
        with self.assertRaises(InvalidRequest):
            with_verification(verified, (("again", "x"),))

    def test_derived_origin_names_its_sources(self):
        self.assertEqual(Origin("derived", derived_from=("cap_a",)).derived_from, ("cap_a",))
        for arguments in ({"kind": "derived"}, {"kind": "manual_assertion",
                                                 "derived_from": ("cap_a",)},
                          {"kind": "derived", "derived_from": ("",)}):
            with self.assertRaises(InvalidRequest):
                Origin(**arguments)

    def test_malformed_values(self):
        for arguments in ({"kind": "rumour"}, {"kind": "manual_assertion", "actor": " "},
                          {"kind": "manual_assertion", "claimed_epoch": -1},
                          {"kind": "manual_assertion", "claimed_epoch": True},
                          {"kind": "manual_assertion", "verification": (("a",),)}):
            with self.assertRaises(InvalidRequest):
                Origin(**arguments)


class Imports(unittest.TestCase):
    def test_report_identity_is_preserved_and_contradictions_refused(self):
        declared = origin_from_request({"kind": "imported_report", "attached_at": "2026-10-03",
                                        "actor": "agent"})
        merged = import_report((("run", "ci-41"), ("candidate", "cand-1"), ("epoch", "2")),
                               declared)
        self.assertEqual((merged.claimed_run, merged.claimed_candidate, merged.claimed_epoch,
                          merged.attached_at, merged.actor),
                         ("ci-41", "cand-1", 2, "2026-10-03", "agent"))
        contradicting = origin_from_request({"kind": "imported_report", "candidate": "cand-9"})
        with self.assertRaisesRegex(InvalidRequest, "contradicts the report"):
            import_report((("candidate", "cand-1"),), contradicting)
        with self.assertRaisesRegex(InvalidRequest, "contradicts the report"):
            import_report((("epoch", "3"),), origin_from_request(
                {"kind": "imported_report", "epoch": 2}))
        with self.assertRaises(InvalidRequest):
            import_report((("epoch", "two"),), declared)
        with self.assertRaises(InvalidRequest):
            import_report((), origin_from_request({"kind": "manual_assertion"}))
        caller_only = import_report((), origin_from_request(
            {"kind": "imported_report", "candidate": "cand-1", "epoch": 2}))
        self.assertEqual((caller_only.claimed_candidate, caller_only.claimed_epoch), ("cand-1", 2))

    def test_old_report_attached_today_does_not_become_current(self):
        old = import_report((("run", "ci-3"), ("candidate", "cand-1"), ("epoch", "0")),
                            origin_from_request({"kind": "imported_report",
                                                 "attached_at": "2026-10-03T12:00:00Z"}))
        self.assertEqual(admissible(ANY, "file", old, candidate_id="cand-1", epoch=1),
                         (False, "the report belongs to a different candidate or epoch"))
        self.assertEqual(admissible(ANY, "file", old, candidate_id="cand-1", epoch=0), (True, ""))

    def test_missing_candidate_ids_cannot_satisfy_a_gate(self):
        anonymous = import_report((("run", "ci-3"),), origin_from_request(
            {"kind": "imported_report"}))
        self.assertEqual(admissible(ANY, "file", anonymous, candidate_id="c", epoch=0),
                         (False, "the report does not identify its candidate and epoch"))


class Admission(unittest.TestCase):
    def test_manual_messages_are_allowed_only_where_policy_permits(self):
        manual = origin_from_request({"kind": "manual_assertion", "actor": "agent"})
        self.assertEqual(admissible(ANY, "message", manual, candidate_id="c", epoch=0),
                         (True, ""))
        self.assertTrue(admissible(MESSAGES, "message", manual, candidate_id="c", epoch=0)[0])
        ok, reason = admissible(EXECUTION_ONLY, "message", manual, candidate_id="c", epoch=0)
        self.assertEqual((ok, reason), (False, "gate accepts execution; manual_assertion "
                                               "message evidence does not satisfy it"))
        self.assertFalse(admissible(MESSAGES, "file", manual, candidate_id="c", epoch=0)[0])

    def test_execution_only_gates_need_a_matching_captured_execution(self):
        self.assertEqual(admissible(EXECUTION_ONLY, "file", executed(), candidate_id="cand-1",
                                    epoch=2), (True, ""))
        self.assertFalse(admissible(EXECUTION_ONLY, "file", executed(), candidate_id="cand-2",
                                    epoch=2)[0])
        self.assertFalse(admissible(EXECUTION_ONLY, "file", executed(epoch=1),
                                    candidate_id="cand-1", epoch=2)[0])
        report = origin_from_request({"kind": "imported_report", "run": "run-7",
                                      "candidate": "cand-1", "epoch": 2})
        self.assertFalse(admissible(EXECUTION_ONLY, "file", report, candidate_id="cand-1",
                                    epoch=2)[0])

    def test_invalid_admission_requests(self):
        with self.assertRaises(InvalidRequest):
            admissible(("execution",), "file", executed(), candidate_id="c", epoch=0)
        with self.assertRaises(InvalidRequest):
            admissible(ANY, "execution", executed(), candidate_id="c", epoch=0)


if __name__ == "__main__":
    unittest.main()
