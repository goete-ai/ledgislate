"""A public capture handle cannot relabel evidence to bypass a gate policy."""

import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.domain.identity import TypedID
from ledgislate.storage.evidence import capture_stream
from ledgislate.storage.files import admit_root
from test_cli_recording import RecordingFixture, WAIVABLE


class EvidenceKinds(RecordingFixture):
    def setUp(self):
        super().setUp()
        (self.state / "GATES.md").write_text(WAIVABLE.replace(
            '"accept":["message","file","directory","execution"]',
            '"accept":["file"]'))
        self.restricted = self.cli(
            "begin", *self.here(), "--profile", "commit", "--no-select",
            "--request-id", "file-policy")["result"]["qualification"]
        self.ledger = api.Ledger.open(str(self.state))
        self.message = self.ledger.stage(messages=["A caller assertion, not a file."])[0]

    def snapshot(self, case=None):
        return self.ledger.qualification(case or self.restricted).snapshot()

    def inventory(self):
        return {path.relative_to(self.state).as_posix(): path.read_bytes()
                for path in self.state.rglob("*") if path.is_file()}

    def forged(self, request_id):
        # The first operations are independently valid. The final operation
        # changes the kind of the same capture used earlier in this request;
        # descriptor caching must not skip that per-use check. Failure leaves
        # both cases unchanged, including the reset's epoch and history.
        snapshot = self.snapshot()
        return self.ledger.batch(
            request_id=request_id, expected={self.restricted: snapshot.revision,
                                             self.case: self.snapshot(self.case).revision}
        ).record(qualification=self.case, gate="test/integration", outcome="passed",
                 evidence=[self.message]
        ).reset(qualification=self.restricted, gates=["test/integration"],
                reason="A valid operation before the invalid evidence"
        ).record(qualification=self.restricted, gate="test/unit", outcome="passed",
                 evidence=[api.EvidenceHandle(self.message.capture, "file",
                                              self.message.availability)])

    def api_rejects(self, preview):
        proposal = self.forged(f"api-forged-{preview}")
        before, files = self.snapshot(), self.inventory()
        with self.assertRaisesRegex(api.InvalidRequest, "evidence kind.*message.*file"):
            proposal.preview() if preview else proposal.apply()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.inventory(), files)

    def test_api_preview_rejects_message_labeled_as_file(self):
        self.api_rejects(True)

    def test_api_apply_rejects_message_labeled_as_file_atomically(self):
        self.api_rejects(False)

    def json_rejects(self, preview):
        proposal = self.forged(f"json-forged-{preview}")
        request = self.base / "request.json"
        request.write_text(json.dumps(proposal.request()), encoding="utf-8")
        before, files = self.snapshot(), self.inventory()
        result = self.cli("apply", "--request", str(request),
                          *(["--preview"] if preview else []), expect=2)
        self.assertEqual(result["error"]["code"], "invalid_request")
        self.assertRegex(result["error"]["message"], "evidence kind.*message.*file")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.inventory(), files)

    def test_json_preview_rejects_message_labeled_as_file(self):
        self.json_rejects(True)

    def test_json_apply_rejects_message_labeled_as_file_atomically(self):
        self.json_rejects(False)

    def test_finish_cannot_relabel_a_capture_even_for_a_failed_result(self):
        started = self.cli("attempt", "start", "--qualification", self.restricted,
                           "--gate", "test/unit", "--request-id", "start")["result"]
        proposal = self.ledger.batch(request_id="forged-finish", expected={
            self.restricted: self.snapshot().revision}).finish(
                qualification=self.restricted, ticket=started["ticket"], outcome="failed",
                evidence=[api.EvidenceHandle(self.message.capture, "directory",
                                             self.message.availability)])
        before, files = self.snapshot(), self.inventory()
        for method in (proposal.preview, proposal.apply):
            with self.subTest(method=method.__name__):
                with self.assertRaisesRegex(api.InvalidRequest,
                                            "evidence kind.*message.*directory"):
                    method()
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.inventory(), files)

    def test_real_file_keeps_preview_and_receipt_identity(self):
        captured = self.ledger.stage(files=[self.log])[0]
        before = self.snapshot()
        proposal = self.ledger.batch(request_id="real-file", expected={
            self.restricted: before.revision}).record(
                qualification=self.restricted, gate="test/unit", outcome="passed",
                evidence=[captured])
        preview = proposal.preview()
        receipt = proposal.apply(expected_preview=preview.fingerprint)
        self.assertEqual(receipt.effects, preview.effects)
        self.assertTrue(self.snapshot().gate("test/unit").ready)
        self.assertEqual(self.snapshot().results[-1].evidence, (captured,))
        replay = proposal.apply()
        self.assertEqual((replay.state, replay.generation, replay.sequence, replay.effects),
                         ("replayed", receipt.generation, receipt.sequence, receipt.effects))

    def test_stdin_capture_retains_its_supported_public_message_kind(self):
        # Stored stdin captures are exposed as messages by the existing capture
        # inspection boundary. Their legacy handles must remain usable.
        capture = TypedID("capture", "f" * 32)
        capture_stream(admit_root(str(self.state)), capture, io.BytesIO(b"12 passed\n").read,
                       text=True)
        before = self.snapshot(self.case)
        proposal = self.ledger.batch(request_id="stdin-message", expected={
            self.case: before.revision}).record(
                qualification=self.case, gate="test/unit", outcome="passed",
                evidence=[api.EvidenceHandle(str(capture), "message", "owned_original")])
        preview = proposal.preview()
        receipt = proposal.apply(expected_preview=preview.fingerprint)
        self.assertEqual(receipt.effects, preview.effects)
        self.assertTrue(self.snapshot(self.case).gate("test/unit").ready)
        self.assertEqual(self.snapshot(self.case).results[-1].evidence[0].kind, "message")

    def test_directory_capture_retains_its_public_kind_and_receipt(self):
        staged = self.cli("stage", "--directory", str(self.reports))["result"]["staged"][0]
        captured = api.EvidenceHandle(staged["capture"], staged["kind"], staged["availability"])
        self.assertEqual(captured.kind, "directory")
        before = self.snapshot(self.case)
        proposal = self.ledger.batch(request_id="real-directory", expected={
            self.case: before.revision}).record(
                qualification=self.case, gate="test/unit", outcome="passed",
                evidence=[captured])
        preview = proposal.preview()
        receipt = proposal.apply(expected_preview=preview.fingerprint)
        self.assertEqual(receipt.effects, preview.effects)
        self.assertEqual(self.snapshot(self.case).results[-1].evidence, (captured,))
        self.assertTrue(self.snapshot(self.case).gate("test/unit").ready)
        self.assertEqual(proposal.apply().fingerprint, receipt.fingerprint)


if __name__ == "__main__":
    unittest.main()
