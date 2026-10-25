"""Whole-request validation with evidence acquired outside the publication lock."""

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.cli import main as cli_main
from ledgislate.domain.identity import parse_id
from ledgislate.storage.inspection import withdraw
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture

GATES3 = ("review/diff", "test/integration", "test/unit")


def sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


class Validation(RecordingFixture):
    def setUp(self):
        super().setUp()
        for gate in GATES3:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", f"pass-{gate}")
        self.other = self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                              "--request-id", "second")["result"]["qualification"]
        self.ledger = api.Ledger.open(str(self.state))
        self.report = self.base / "report.txt"
        self.report.write_text("all 40 passed\n")

    def revision(self, case=None):
        return self.ledger.qualification(case or self.case).snapshot().revision

    def requalify(self, request_id="req", files=(), **extra):
        batch = self.ledger.batch(request_id=request_id, expected={self.case: self.revision()})
        batch.reset(qualification=self.case, gates=["test/unit"], reason="runner fixed")
        batch.record(qualification=self.case, gate="test/unit", outcome="passed",
                     files=files or [str(self.report)], **extra)
        return batch

    def test_complete_effect_preview_writes_nothing(self):
        before = sorted(p.name for p in (self.state / "objects" / "sha256").iterdir())
        preview = self.requalify().preview()
        self.assertEqual([e.operation for e in preview.effects], ["reset", "record"])
        record = dict(preview.effects[1].facts)
        self.assertEqual((record["gate"], record["epoch"], record["evidence"]),
                         ("test/unit", "1", sha(self.report.read_bytes())))
        self.assertEqual(preview.readiness, (api.Readiness(self.case, True, ()),))
        self.assertEqual(sorted(p.name for p in (self.state / "objects" / "sha256").iterdir()),
                         before)
        partial = self.ledger.batch(request_id="partial", expected={self.case: self.revision()})
        partial.reset(qualification=self.case, gates=["test/unit"], reason="only reset")
        self.assertEqual(partial.preview().readiness,
                         (api.Readiness(self.case, False, ("test/unit",)),))

    def test_changed_file_bytes_conflict_with_the_reviewed_preview(self):
        batch = self.requalify()
        preview = batch.preview()
        self.report.write_text("all 40 passed (edited after review)\n")
        revision = self.revision()
        with self.assertRaisesRegex(api.Conflict, "changed inputs"):
            batch.apply(expected_preview=preview.fingerprint)
        self.assertEqual(self.revision(), revision)
        batch = self.requalify("req-2")
        receipt = batch.apply()
        self.assertEqual(dict(receipt.effects[1].facts)["evidence"],
                         sha(self.report.read_bytes()))
        replay = batch.apply()  # The identical request: the original receipt, replayed.
        self.assertEqual((replay.state, replay.fingerprint, replay.effects),
                         ("replayed", receipt.fingerprint, receipt.effects))
        # A rebuilt batch binds the new revision: same ID, different body.
        with self.assertRaises(api.Conflict):
            self.requalify("req-2").apply()

    def test_tenth_invalid_operation_leaves_nothing_cleared(self):
        batch = self.ledger.batch(request_id="ten", expected={self.case: self.revision()})
        for number in range(9):
            if number % 3 == 0:
                batch.reset(qualification=self.case, gates=["test/unit"],
                            reason=f"round {number}")
            else:
                batch.record(qualification=self.case, gate="test/unit", outcome="passed",
                             messages=[f"note {number}"])
        batch.reset(qualification=self.case, gates=["test/unit"], reason="stale epoch",
                    expected_epochs={"test/unit": 0})
        revision = self.revision()
        with self.assertRaises(api.Conflict):
            batch.preview()
        with self.assertRaises(api.Conflict):
            batch.apply()
        snapshot = self.ledger.qualification(self.case).snapshot()
        self.assertEqual((snapshot.revision, snapshot.gate("test/unit").epoch), (revision, 0))
        self.assertEqual(len([r for r in snapshot.results if r.gate == "test/unit"]), 1)

    def test_inputs_are_acquired_without_holding_the_lock(self):
        state, case, other = str(self.state), self.case, self.other

        def competing(target):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                status = cli_main(["record", "--qualification", target, "--gate",
                                   "test/integration", "--outcome", "failed", "--state-root",
                                   state, "--json"], ledger=FileLedger())
            return status

        statuses = []

        class Slow(FileLedger):
            def capture_evidence(self, root, kind, value, max_bytes=None):
                # Another writer publishes while this request is still acquiring input.
                statuses.append(competing(self.target))
                return super().capture_evidence(root, kind, value, max_bytes)

        for target, expect in ((other, "published"), (case, "conflict")):
            with self.subTest(competing_on=target == case):
                slow = Slow()
                slow.target = target
                ledger = api.Ledger.open(state)
                object.__setattr__(ledger, "_engine", slow)
                object.__setattr__(ledger, "_root", slow.admit_root(state))
                batch = ledger.batch(request_id=f"slow-{expect}",
                                     expected={case: self.revision()})
                batch.record(qualification=case, gate="test/unit", outcome="passed",
                             files=[str(self.report)])
                if expect == "published":
                    self.assertEqual(batch.apply().state, "published")
                else:
                    with self.assertRaises(api.Conflict):
                        batch.apply()
        self.assertEqual(statuses, [0, 0])  # Neither competing writer was blocked.

    def test_unusable_referenced_evidence_rejects_the_whole_request(self):
        staged = self.ledger.stage(files=[str(self.report)])
        ledger = FileLedger()
        withdraw(ledger.admit_root(str(self.state)), parse_id(staged[0].capture, "capture"),
                 "contains a secret")
        batch = self.ledger.batch(request_id="w", expected={self.case: self.revision()})
        batch.record(qualification=self.case, gate="test/unit", outcome="passed",
                     evidence=staged)
        with self.assertRaisesRegex(api.InvalidRequest, "withdrawn"):
            batch.preview()
        with self.assertRaisesRegex(api.InvalidRequest, "withdrawn"):
            batch.apply()

    def test_explicit_stage_pins_captures_for_later_requests(self):
        staged = self.cli("stage", "--file", str(self.report), "--message", "context",
                          "--ttl", "60")["result"]
        self.assertEqual([s["kind"] for s in staged["staged"]], ["file", "message"])
        self.assertEqual(staged["staged"][0]["object"], sha(self.report.read_bytes()))
        hold = json.loads((self.state / "holds" / f"{staged['pin']}.json").read_text())
        self.assertEqual(sorted(a for a, _ in hold["attachments"]),
                         sorted(s["capture"] for s in staged["staged"]))
        request = {"schema": 1, "request_id": "uses-staged",
                   "expected": {self.case: self.revision()},
                   "operations": [{"op": "record", "qualification": self.case,
                                   "gate": "test/unit", "outcome": "passed",
                                   "evidence": [{"capture": staged["staged"][0]["capture"],
                                                 "kind": "file"}]}]}
        path = self.base / "request.json"
        path.write_text(json.dumps(request))
        applied = self.cli("apply", "--request", str(path))["result"]
        self.assertEqual(applied["effects"][0]["facts"][-1],
                         ["evidence", sha(self.report.read_bytes())])
        self.assertEqual(self.cli("stage", expect=2)["error"]["code"], "invalid_request")

    def test_preview_is_not_a_reservation(self):
        first = self.requalify("first")
        reviewed = first.preview()
        self.requalify("second").apply()  # Someone else applies in between.
        with self.assertRaises(api.Conflict):
            first.apply(expected_preview=reviewed.fingerprint)


if __name__ == "__main__":
    unittest.main()
