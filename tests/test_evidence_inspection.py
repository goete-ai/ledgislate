"""Evidence inspection, withdrawal and derivation on a real store."""

from dataclasses import replace
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.actions import ObservationOrder, OutcomeClaim, finalize_action, \
    observe_action, prepare_action
from ledgislate.domain.contracts import evaluate
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import new_id
from ledgislate.domain.withdrawal import annotate, withdraw_results
from ledgislate.storage.evidence import capture_directory, capture_message
from ledgislate.storage.files import create_root
from ledgislate.storage.inspection import (inspect, record_derivation, record_policy_deletion,
                                           withdraw)
from ledgislate.storage.references import add_reference
from test_domain_actions import FixtureVerifier, descriptor, qualified, verified
from test_storage_files import listing


def cid(number):
    return new_id("capture", number.to_bytes(16, "big"))


class Inspecting(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-inspection-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = create_root(self.base / "state")

    def state(self, number):
        found = inspect(self.root, cid(number))
        return found.ownership, found.availability

    def test_corruption_deletion_missing_external_and_withdrawal_are_distinct(self):
        corrupt = capture_message(self.root, cid(1), "corrupt me")
        (self.root.path / "objects" / "sha256" / corrupt.object.hex).write_bytes(b"x")
        missing = capture_message(self.root, cid(2), "lose me")
        (self.root.path / "objects" / "sha256" / missing.object.hex).unlink()
        deleted = capture_message(self.root, cid(3), "retention deletes me")
        (self.root.path / "objects" / "sha256" / deleted.object.hex).unlink()
        record_policy_deletion(self.root, cid(3), "logs-30-days")
        report = self.base / "external.xml"
        report.write_bytes(b"x")
        add_reference(self.root, cid(4), str(report))
        report.unlink()
        capture_message(self.root, cid(5), "withdraw me")
        withdraw(self.root, cid(5), "the run used the wrong fixtures")
        capture_message(self.root, cid(6), "intact")
        self.assertEqual([self.state(n) for n in range(1, 7)], [
            ("owned", "corrupt"), ("owned", "missing"), ("owned", "deleted_by_policy"),
            ("external", "external_missing"), ("owned", "withdrawn"),
            ("owned", "owned_original")])
        self.assertEqual(inspect(self.root, cid(5)).withdrawal, "the run used the wrong fixtures")

    def test_altered_directory_manifest_or_member_is_corrupt(self):
        folder = self.base / "reports"
        folder.mkdir()
        (folder / "a.xml").write_bytes(b"<a/>")
        record = capture_directory(self.root, cid(1), folder)
        self.assertEqual(self.state(1), ("owned", "owned_original"))
        member = [name for name in os.listdir(self.root.path / "objects" / "sha256")
                  if name != record.object.hex][0]
        (self.root.path / "objects" / "sha256" / member).write_bytes(b"<a result='x'/>")
        self.assertEqual(self.state(1), ("owned", "corrupt"))
        (self.root.path / "objects" / "sha256" / record.object.hex).write_bytes(b"{}")
        self.assertEqual(self.state(1), ("owned", "corrupt"))

    def test_inspection_is_read_only(self):
        capture_message(self.root, cid(1), "evidence")
        withdraw(self.root, cid(1), "reason")
        before = listing(self.root.path)
        for folder, _, _ in os.walk(self.root.path, topdown=False):
            os.chmod(folder, 0o500)
        self.addCleanup(lambda: [os.chmod(f, 0o700) for f, _, _ in os.walk(self.root.path)])
        self.assertEqual(self.state(1), ("owned", "withdrawn"))
        self.assertEqual(listing(self.root.path), before)

    def test_summary_is_never_presented_as_the_original(self):
        original = capture_message(self.root, cid(1), "full log " * 1000)
        capture_message(self.root, cid(2), "summary: passed")
        record_derivation(self.root, cid(2), cid(1), transformation="summarize", lossy=True)
        self.assertEqual(inspect(self.root, cid(1)).derivatives, (str(cid(2)),))
        summary = inspect(self.root, cid(2))
        self.assertEqual((summary.derived_from, summary.availability),
                         (str(cid(1)), "owned_original"))
        (self.root.path / "objects" / "sha256" / original.object.hex).unlink()
        record_policy_deletion(self.root, cid(1), "large-logs")
        gone = inspect(self.root, cid(1))
        self.assertEqual((gone.availability, gone.derivatives),
                         ("derivative_only", (str(cid(2)),)))
        self.assertNotEqual(gone.capture, str(cid(2)))
        with self.assertRaisesRegex(Conflict, "already recorded"):
            record_derivation(self.root, cid(2), cid(1), transformation="again", lossy=True)
        for arguments in ((cid(2), cid(2)), (cid(9), cid(1))):
            with self.assertRaises(Exception):
                record_derivation(self.root, *arguments, transformation="x", lossy=False)
        with self.assertRaises(InvalidRequest):
            record_derivation(self.root, cid(3), cid(1), transformation="x", lossy="yes")

    def test_withdrawal_is_permanent_and_needs_a_reason(self):
        capture_message(self.root, cid(1), "x")
        with self.assertRaisesRegex(InvalidRequest, "reason"):
            withdraw(self.root, cid(1), " ")
        withdraw(self.root, cid(1), "first")
        with self.assertRaisesRegex(Conflict, "already recorded"):
            withdraw(self.root, cid(1), "second")
        with self.assertRaises(InvalidRequest):
            withdraw(self.root, cid(9), "unknown evidence")


class Consumers(unittest.TestCase):
    def test_withdrawal_invalidates_current_consumers_in_every_qualification(self):
        first = qualified()
        second = replace(qualified(), id="qualification-2")
        self.assertTrue(evaluate(first).ready and evaluate(second).ready)
        withdrawn = [withdraw_results(value, ("result-1", "unrelated"),
                                      expected_revision=value.revision)
                     for value in (first, second)]
        for value in withdrawn:
            self.assertEqual(evaluate(value).gates[0].applicability, "withdrawn")
            self.assertFalse(evaluate(value).ready)
            self.assertEqual(value.results, first.results)
        self.assertIs(withdraw_results(withdrawn[0], ("result-1",),
                                       expected_revision=withdrawn[0].revision), withdrawn[0])
        with self.assertRaises(Conflict):
            withdraw_results(first, ("result-1",), expected_revision=0)
        with self.assertRaises(InvalidRequest):
            withdraw_results(first, (), expected_revision=first.revision)

    def test_historical_action_receipt_is_annotated_not_rewritten(self):
        value = qualified()
        prepared = prepare_action(value, "action-1", descriptor())
        receipt = finalize_action(observe_action(
            prepared, OutcomeClaim("artifact-observed"), value,
            verifier=FixtureVerifier(verified(prepared)),
            order=ObservationOrder(value.id, value.revision)))
        later = withdraw_results(value, ("result-1",), expected_revision=value.revision)
        notes = annotate(receipt, {"result-1": (str(cid(1)), "wrong fixtures")})
        self.assertEqual([(n.attachment, n.result_id, n.reason) for n in notes],
                         [(str(cid(1)), "result-1", "wrong fixtures")])
        self.assertEqual(receipt.observation.prepared.qualification, value)
        self.assertEqual(receipt.state, "finalized")
        self.assertNotEqual(later, value)
        self.assertEqual(annotate(receipt, {}), ())
        with self.assertRaises(InvalidRequest):
            annotate(value, {})


if __name__ == "__main__":
    unittest.main()
