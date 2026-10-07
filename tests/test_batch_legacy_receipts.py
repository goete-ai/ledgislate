"""Exact replay of real pre-09.04 publications that lack a batch receipt.

The fixture uses the shared domain change and ordinary transaction publisher
without a receipt callback, as the pre-09.04 service did. It does not remove
records from a published transaction or manufacture a receipt on disk.
"""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.domain.identity import canonical_json, parse_id
from ledgislate.domain.records import decode_envelope
from ledgislate.services import batches
from ledgislate.storage.evidence import read_capture
from ledgislate.storage.files import admit_root
from ledgislate.storage.inspection import inspect, record_policy_deletion, withdraw
from ledgislate.storage.publication import read_root
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture


class LegacyReceipts(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.ledger = api.Ledger.open(str(self.state))
        self.root = admit_root(self.state)

    def snapshot(self):
        return self.ledger.qualification(self.case).snapshot()

    def batch(self, request_id):
        # Integer revisions are the public pre-09.04 request shape.
        return self.ledger.batch(request_id=request_id,
                                 expected={self.case: self.snapshot().revision})

    def publish_legacy(self, batch):
        """Execute the old publication path and retain its actual first response."""
        request = batches.parse_request(json.dumps(batch.request()).encode())
        engine = FileLedger()
        batches._check_references(engine, self.root, request)
        resolved = batches._resolve(engine, self.root, request, capture=True)
        effects = []
        change = batches.change_for(request, effects, resolved)
        seen = {}

        def checked(book):
            result = change(book)
            seen["fingerprint"] = batches.fingerprint(request, effects)
            return result

        engine.transact(self.root, batches.operation_id(request), batches.body(request),
                        checked)
        publication = engine.publications[-1]
        self.assertEqual(publication["state"], "published")
        pointer = read_root(self.root)
        transaction = next(path for path in (self.state / "transactions").glob("*.json")
                           if path.name.endswith(f"-{pointer.operation}.json"))
        envelope = decode_envelope(transaction.read_bytes(), pointer.transaction)
        self.assertEqual(envelope.operation, batches.operation_id(request))
        self.assertFalse(any(record.kind == "batch_receipt" for record in envelope.records),
                         "the fixture must publish a real receiptless transaction")
        return api.Receipt(request.request_id, publication["state"], publication["generation"],
                           publication["sequence"], seen["fingerprint"], tuple(effects))

    def assert_replay(self, batch, original):
        head = read_root(self.root)
        transactions = {path.name: path.read_bytes()
                        for path in (self.state / "transactions").glob("*.json")}
        replay = batch.apply()
        self.assertEqual((replay.request_id, replay.state, replay.generation, replay.sequence),
                         (original.request_id, "replayed", original.generation,
                          original.sequence))
        self.assertEqual(replay.effects, original.effects)
        self.assertEqual(replay.fingerprint, original.fingerprint)
        self.assertEqual(replay.bindings, (), "a legacy publication did not record bindings")
        self.assertEqual(read_root(self.root), head)
        self.assertEqual({path.name: path.read_bytes()
                          for path in (self.state / "transactions").glob("*.json")},
                         transactions, "replaying a legacy request must not publish again")

    def test_reset_replay_keeps_request_target_order(self):
        gates = tuple(gate.id for gate in self.snapshot().gates)
        targets = tuple(reversed(gates))
        self.assertNotEqual(targets, gates)
        batch = self.batch("legacy-reversed-reset").reset(
            qualification=self.case, gates=targets, reason="requalify every exact gate")
        original = self.publish_legacy(batch)
        self.assertEqual(original.effects[0].facts, tuple((gate, "0->1") for gate in targets))
        # A subsequent reset also ensures replay retains the original epochs.
        self.batch("later-reset").reset(qualification=self.case, gates=targets,
                                       reason="another requested reset").apply()
        self.assertTrue(all(gate.epoch == 2 for gate in self.snapshot().gates))
        self.assert_replay(batch, original)

    def test_withdrawn_evidence_keeps_the_original_legacy_receipt(self):
        evidence = self.ledger.capture_message("the original run's report")
        batch = self.batch("legacy-withdrawal").record(
            qualification=self.case, gate="test/unit", outcome="passed", evidence=[evidence])
        original = self.publish_legacy(batch)
        capture = parse_id(evidence.capture, "capture")
        withdraw(self.root, capture, "the original run must no longer qualify this gate")
        self.assertEqual(inspect(self.root, capture).availability, "withdrawn")
        self.assertFalse(self.snapshot().gate("test/unit").ready)
        self.assert_replay(batch, original)

    def test_policy_deleted_payload_keeps_the_original_legacy_receipt(self):
        evidence = self.ledger.capture_message("a report whose bytes may expire")
        batch = self.batch("legacy-retention").record(
            qualification=self.case, gate="test/unit", outcome="passed", evidence=[evidence])
        original = self.publish_legacy(batch)
        capture = parse_id(evidence.capture, "capture")
        record = read_capture(self.root, capture)
        metadata = self.state / "staging" / f"{capture}.json"
        retained = metadata.read_bytes()
        # This is the established retention fixture: a real tombstone and
        # removal of only the payload. Capture metadata and history survive.
        record_policy_deletion(self.root, capture, "short-lived-test-reports")
        (self.state / "objects" / "sha256" / record.object.hex).unlink()
        self.assertEqual(inspect(self.root, capture).availability, "deleted_by_policy")
        self.assertEqual(metadata.read_bytes(), retained)
        self.assertFalse(self.snapshot().gate("test/unit").ready)
        self.assert_replay(batch, original)
        new_request = self.batch("new-use-of-deleted-evidence").record(
            qualification=self.case, gate="test/unit", outcome="passed", evidence=[evidence])
        head = read_root(self.root)
        with self.assertRaisesRegex(api.InvalidRequest, "deleted_by_policy"):
            new_request.apply()
        with self.assertRaises(api.LedgislateError):
            read_capture(self.root, capture)
        self.assertEqual(read_root(self.root), head)

    def test_legacy_replay_still_refuses_corrupt_capture_metadata(self):
        evidence = self.ledger.capture_message("an originally valid report")
        batch = self.batch("legacy-corrupt-metadata").record(
            qualification=self.case, gate="test/unit", outcome="passed", evidence=[evidence])
        original = self.publish_legacy(batch)
        capture = parse_id(evidence.capture, "capture")
        record = read_capture(self.root, capture)
        metadata = self.state / "staging" / f"{capture}.json"
        value = json.loads(metadata.read_bytes())
        record_policy_deletion(self.root, capture, "short-lived-test-reports")
        (self.state / "objects" / "sha256" / record.object.hex).unlink()
        head = read_root(self.root)
        cases = (
            b"{not canonical JSON",
            canonical_json({**value, "id": "cap_" + "0" * 32}),
            canonical_json({**value, "object": "sha256:not-a-digest"}),
            canonical_json({**value, "schema": 999}),
            canonical_json({**value, "schema": True}),
            canonical_json({**value, "kind": "unknown"}),
            canonical_json({**value, "size": True}),
            canonical_json({**value, "size": -1}),
            canonical_json({**value, "facts": [["encoding", 1]]}),
            canonical_json({**value, "facts": ["encoding"]}),
        )
        for data in cases:
            with self.subTest(metadata=data):
                metadata.write_bytes(data)
                with self.assertRaises(api.LedgislateError):
                    batch.apply()
                self.assertEqual(read_root(self.root), head)
        self.assertEqual(original.state, "published")


if __name__ == "__main__":
    unittest.main()
