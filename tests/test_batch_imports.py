"""Explicit report candidate claims through the public API and JSON protocol."""

import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.domain.identity import canonical_json, parse_id
from ledgislate.services import batches
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture


class ImportRequestShape(unittest.TestCase):
    def request(self):
        return {"schema": 1, "request_id": "legacy-import",
                "expected": {"qual_" + "1" * 32: 7},
                "operations": [{"op": "record", "qualification": "qual_" + "1" * 32,
                                "gate": "test/unit", "outcome": "failed",
                                "actor": "script", "evidence": [],
                                "import": {"run": "external-run-1", "epoch": 2}}]}

    def parse(self, request):
        return batches.parse_request(json.dumps(request).encode("utf-8"))

    def test_omitted_candidate_keeps_the_legacy_canonical_body(self):
        request = self.request()
        parsed = self.parse(request)
        self.assertEqual(batches.to_json(parsed), request)
        self.assertEqual(batches.body(parsed), canonical_json(request))
        self.assertNotIn("candidate", batches.to_json(parsed)["operations"][0]["import"])

    def test_explicit_candidate_is_part_of_the_request_body(self):
        request = self.request()
        old = batches.body(self.parse(request))
        request["operations"][0]["import"]["candidate"] = "original-candidate"
        parsed = self.parse(request)
        self.assertEqual(batches.to_json(parsed), request)
        self.assertEqual(batches.body(parsed), canonical_json(request))
        self.assertNotEqual(batches.body(parsed), old)

    def test_explicit_candidate_must_be_known_text(self):
        for candidate in (None, False, 0, [], {}, "", " ", "\ud800"):
            with self.subTest(candidate=repr(candidate)):
                request = self.request()
                request["operations"][0]["import"]["candidate"] = candidate
                with self.assertRaises(api.InvalidRequest):
                    self.parse(request)

    def test_provenance_cannot_be_promoted_by_request_fields(self):
        for at_import, field in ((False, "provenance"), (False, "origin"),
                                 (True, "kind"), (True, "execution")):
            with self.subTest(at_import=at_import, field=field):
                request = self.request()
                row = request["operations"][0]
                target = row["import"] if at_import else row
                target[field] = "captured_execution"
                with self.assertRaisesRegex(api.InvalidRequest, "unknown field"):
                    self.parse(request)


class ImportBatches(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.ledger = api.Ledger.open(str(self.state))

    def snapshot(self):
        return self.ledger.qualification(self.case).snapshot()

    def proposal(self, request_id="import", *, candidate=True, outcome="passed"):
        snapshot = self.snapshot()
        arguments = {"qualification": self.case, "gate": "test/unit", "outcome": outcome,
                     "files": [str(self.log)], "actor": "report-import-example",
                     "imported_run": "external-run-1", "imported_epoch":
                     snapshot.gate("test/unit").epoch}
        if candidate is not None:
            arguments["imported_candidate"] = snapshot.candidate.id if candidate is True else candidate
        return self.ledger.batch(request_id=request_id,
                                 expected={self.case: snapshot.expected(["test/unit"])}).record(
                                     **arguments)

    def origin(self):
        engine = FileLedger()
        case = engine.load_cases(engine.admit_root(str(self.state))).get(
            parse_id(self.case, "qualification"))
        return case.evidence[-1].origin

    def test_api_preserves_report_identity_without_execution_provenance(self):
        before = self.snapshot()
        proposal = self.proposal()
        wire = proposal.request()["operations"][0]["import"]
        self.assertEqual(wire, {"run": "external-run-1", "epoch": 0,
                                "candidate": before.candidate.id})
        preview = proposal.preview()
        self.assertEqual(self.snapshot(), before, "preview must not publish a result")
        receipt = proposal.apply(expected_preview=preview.fingerprint)
        self.assertEqual(receipt.state, "published")
        self.assertTrue(self.snapshot().gate("test/unit").ready)
        self.assertEqual(self.snapshot().results[-1].provenance, "imported_report")
        origin = self.origin()
        self.assertEqual((origin.kind, origin.claimed_run, origin.claimed_candidate,
                          origin.claimed_epoch, origin.execution),
                         ("imported_report", "external-run-1", before.candidate.id, 0, None))
        replay = proposal.apply(expected_preview=preview.fingerprint)
        self.assertEqual((replay.state, replay.generation, replay.sequence, replay.effects),
                         ("replayed", receipt.generation, receipt.sequence, receipt.effects))

    def test_json_import_uses_the_same_publication_and_claims(self):
        before = self.snapshot()
        proposal = self.proposal("json-import")
        request_path = self.base / "import.json"
        request_path.write_text(json.dumps(proposal.request()), encoding="utf-8")
        preview = self.cli("apply", "--request", str(request_path), "--preview")["result"]
        self.assertEqual(self.snapshot(), before)
        receipt = self.cli("apply", "--request", str(request_path), "--expected-preview",
                           preview["fingerprint"])
        self.assertTrue(receipt["result"]["applied"])
        self.assertEqual(self.origin().claimed_candidate, before.candidate.id)
        self.assertEqual(self.origin().kind, "imported_report")
        replay = proposal.apply(expected_preview=preview["fingerprint"])
        self.assertEqual((replay.state, replay.generation, replay.sequence),
                         ("replayed", receipt["publication"]["generation"],
                          receipt["publication"]["sequence"]))

    def test_unknown_or_mismatched_candidate_cannot_justify_a_pass(self):
        before = self.snapshot()
        for candidate, reason in ((None, "does not identify its candidate"),
                                  ("different-candidate", "different candidate or epoch")):
            with self.subTest(candidate=candidate):
                proposal = self.proposal("candidate-" + str(candidate), candidate=candidate)
                with self.assertRaisesRegex(api.InvalidRequest, reason):
                    proposal.preview()
                with self.assertRaisesRegex(api.InvalidRequest, reason):
                    proposal.apply()
                self.assertEqual(self.snapshot(), before)

    def test_unknown_candidate_legacy_failure_replays_without_relabeling(self):
        proposal = self.proposal("legacy-failure", candidate=None, outcome="failed")
        request = proposal.request()
        self.assertNotIn("candidate", request["operations"][0]["import"])
        original_body = canonical_json(request)
        first = proposal.apply()
        self.assertIsNone(self.origin().claimed_candidate)
        self.assertEqual(self.origin().kind, "imported_report")
        self.assertFalse(self.snapshot().gate("test/unit").ready)
        self.assertEqual(batches.body(batches.parse_request(original_body)), original_body)
        request_path = self.base / "legacy-import.json"
        request_path.write_bytes(original_body)
        replay = self.cli("apply", "--request", str(request_path))
        self.assertEqual((replay["publication"]["state"], replay["publication"]["generation"],
                          replay["publication"]["sequence"]),
                         ("replayed", first.generation, first.sequence))
        self.assertEqual(len(self.snapshot().results), 1)
        self.assertIsNone(self.origin().claimed_candidate)

    def test_added_or_changed_candidate_is_not_the_same_request(self):
        proposal = self.proposal("same-request", candidate=None, outcome="failed")
        original = proposal.request()
        proposal.apply()
        for candidate in (self.snapshot().candidate.id, "different-candidate"):
            with self.subTest(candidate=candidate):
                changed = copy.deepcopy(original)
                changed["operations"][0]["import"]["candidate"] = candidate
                request_path = self.base / "changed-import.json"
                request_path.write_text(json.dumps(changed), encoding="utf-8")
                error = self.cli("apply", "--request", str(request_path), expect=2)
                self.assertEqual(error["error"]["code"], "conflict")
        self.assertEqual(len(self.snapshot().results), 1)
        self.assertIsNone(self.origin().claimed_candidate)

    def test_mixed_valid_and_mismatched_import_is_atomic(self):
        before = self.snapshot()
        proposal = self.ledger.batch(request_id="mixed-import", expected={self.case:
            before.expected(["test/unit", "test/integration"])})
        for gate, candidate in (("test/unit", before.candidate.id),
                                ("test/integration", "other-candidate")):
            proposal.record(qualification=self.case, gate=gate, outcome="passed",
                            files=[str(self.log)], imported_run="external-run-1",
                            imported_epoch=0, imported_candidate=candidate)
        with self.assertRaisesRegex(api.InvalidRequest, "different candidate or epoch"):
            proposal.preview()
        with self.assertRaisesRegex(api.InvalidRequest, "different candidate or epoch"):
            proposal.apply()
        self.assertEqual(self.snapshot(), before)

    def test_reset_after_preview_cannot_clear_the_new_epoch(self):
        before = self.snapshot()
        proposal = self.proposal("import-before-reset")
        preview = proposal.preview()
        self.ledger.batch(request_id="racing-reset", expected={self.case:
            before.expected(["test/unit"])}).reset(
                qualification=self.case, gates=["test/unit"], reason="runner repair").apply()
        reset = self.snapshot()
        self.assertEqual(reset.gate("test/unit").epoch, 1)
        with self.assertRaises(api.Conflict):
            proposal.apply(expected_preview=preview.fingerprint)
        self.assertEqual(self.snapshot(), reset)
        self.assertIsNone(self.snapshot().gate("test/unit").selected)

    def test_report_epoch_is_checked_even_with_a_fresh_expected_snapshot(self):
        before = self.snapshot()
        self.ledger.batch(request_id="reset-first", expected={self.case: before.revision}).reset(
            qualification=self.case, gates=["test/unit"], reason="new epoch").apply()
        reset = self.snapshot()
        proposal = self.ledger.batch(request_id="stale-report", expected={self.case:
            reset.expected(["test/unit"])}).record(
                qualification=self.case, gate="test/unit", outcome="passed", files=[str(self.log)],
                imported_run="old-run", imported_candidate=before.candidate.id, imported_epoch=0)
        with self.assertRaisesRegex(api.Conflict, "claims epoch 0"):
            proposal.preview()
        with self.assertRaisesRegex(api.Conflict, "claims epoch 0"):
            proposal.apply()
        self.assertEqual(self.snapshot(), reset)


if __name__ == "__main__":
    unittest.main()
