"""Imported input claims stay binding when a gate permits no attachments."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture, WAIVABLE


class ImportsWithoutAttachments(RecordingFixture):
    def setUp(self):
        super().setUp()
        (self.state / "GATES.md").write_text(WAIVABLE.replace(
            ',"evidence":{"accept":["message","file","directory","execution"]}', ""))
        self.case = self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                             "--request-id", "optional-evidence")["result"]["qualification"]
        self.ledger = api.Ledger.open(str(self.state))

    def snapshot(self):
        return self.ledger.qualification(self.case).snapshot()

    def proposal(self, request_id, candidate, *, outcome="passed"):
        snapshot = self.snapshot()
        options = {"qualification": self.case, "gate": "test/unit", "outcome": outcome,
                   "imported_run": "original-external-run", "imported_epoch": 0}
        if candidate is not None:
            options["imported_candidate"] = (snapshot.candidate.id if candidate is True
                                              else candidate)
        return self.ledger.batch(request_id=request_id,
                                 expected={self.case: snapshot.revision}).record(**options)

    def origin(self):
        engine = FileLedger()
        return engine.load_cases(engine.admit_root(str(self.state))).get(
            parse_id(self.case, "qualification")).evidence[-1].origin

    def test_api_refuses_unknown_and_foreign_candidates_without_attachments(self):
        for candidate in (None, "foreign-candidate"):
            for preview in (True, False):
                with self.subTest(candidate=candidate, preview=preview):
                    proposal = self.proposal(f"api-{candidate}-{preview}", candidate)
                    before = self.snapshot()
                    with self.assertRaisesRegex(api.InvalidRequest, "report.*candidate"):
                        proposal.preview() if preview else proposal.apply()
                    self.assertEqual(self.snapshot(), before)

    def test_json_refuses_unknown_and_foreign_candidates_without_attachments(self):
        for candidate in (None, "foreign-candidate"):
            for preview in (True, False):
                with self.subTest(candidate=candidate, preview=preview):
                    proposal = self.proposal(f"json-{candidate}-{preview}", candidate)
                    request = self.base / "request.json"
                    request.write_text(json.dumps(proposal.request()), encoding="utf-8")
                    before = self.snapshot()
                    result = self.cli("apply", "--request", str(request),
                                      *(["--preview"] if preview else []), expect=2)
                    self.assertEqual(result["error"]["code"], "invalid_request")
                    self.assertRegex(result["error"]["message"], "report.*candidate")
                    self.assertEqual(self.snapshot(), before)

    def test_ordinary_command_uses_the_same_input_admission(self):
        for candidate in (None, "foreign-candidate"):
            with self.subTest(candidate=candidate):
                before = self.snapshot()
                result = self.cli(
                    "record", "--qualification", self.case, "--gate", "test/unit",
                    "--outcome", "passed", "--import-run", "original-external-run",
                    "--import-epoch", "0", "--request-id", f"ordinary-{candidate}",
                    *(["--import-candidate", candidate] if candidate else []), expect=2)
                self.assertEqual(result["error"]["code"], "invalid_request")
                self.assertRegex(result["error"]["message"], "report.*candidate")
                self.assertEqual(self.snapshot(), before)

    def test_bound_import_preserves_optional_attachment_and_replay_contract(self):
        proposal = self.proposal("matching-import", True)
        request = self.base / "request.json"
        request.write_text(json.dumps(proposal.request()), encoding="utf-8")
        preview = proposal.preview()
        receipt = proposal.apply(expected_preview=preview.fingerprint)
        after = self.snapshot()
        self.assertTrue(after.gate("test/unit").ready)
        self.assertEqual(after.results[-1].evidence, ())
        self.assertEqual(after.results[-1].provenance, "imported_report")
        self.assertEqual((self.origin().claimed_run, self.origin().claimed_candidate,
                          self.origin().claimed_epoch),
                         ("original-external-run", after.candidate.id, 0))
        replay = self.cli("apply", "--request", str(request))["publication"]
        self.assertEqual((replay["state"], replay["generation"], replay["sequence"]),
                         ("replayed", receipt.generation, receipt.sequence))
        self.assertEqual(self.snapshot(), after)

    def test_failed_imports_keep_unknown_or_foreign_claims_for_history(self):
        for candidate in (None, "foreign-candidate"):
            with self.subTest(candidate=candidate):
                proposal = self.proposal(f"failed-{candidate}", candidate, outcome="failed")
                preview = proposal.preview()
                receipt = proposal.apply(expected_preview=preview.fingerprint)
                after = self.snapshot()
                self.assertFalse(after.gate("test/unit").ready)
                self.assertEqual(after.results[-1].outcome, "failed")
                self.assertEqual(after.results[-1].evidence, ())
                self.assertEqual(self.origin().claimed_candidate, candidate)
                self.assertEqual(self.origin().kind, "imported_report")
                self.assertEqual(proposal.apply().generation, receipt.generation)


if __name__ == "__main__":
    unittest.main()
