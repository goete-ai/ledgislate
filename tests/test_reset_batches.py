"""Resets composed with results in one batch, and the anti-laundering rules."""

import contextlib
import io
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.domain.identity import TypedID
from ledgislate.storage.cases import transact as storage_transact
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture

GATES3 = ("review/diff", "test/integration", "test/unit")


class ResetBatches(RecordingFixture):
    def setUp(self):
        super().setUp()
        for gate in GATES3:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", f"pass-{gate}")
        self.ledger = api.Ledger.open(str(self.state))
        self.fresh = self.base / "fresh.txt"
        self.fresh.write_text("rerun: 12 passed\n")

    def snapshot(self):
        return self.ledger.qualification(self.case).snapshot()

    def batch(self, request_id):
        return self.ledger.batch(request_id=request_id,
                                 expected={self.case: self.snapshot().revision})

    def old_capture(self, gate="test/unit"):
        result = next(r for r in self.snapshot().results if r.gate == gate)
        return result.evidence[0]

    def test_valid_multi_gate_reset_with_fresh_results(self):
        batch = self.batch("multi")
        batch.reset(qualification=self.case, gates=["test/unit", "test/integration"],
                    reason="new runner", expected_epochs={"test/unit": 0,
                                                          "test/integration": 0})
        for gate in ("test/unit", "test/integration"):
            batch.record(qualification=self.case, gate=gate, outcome="passed",
                         files=[str(self.fresh)])
        preview = batch.preview()
        self.assertEqual(preview.effects[0].facts,
                         (("test/unit", "0->1"), ("test/integration", "0->1")))
        self.assertEqual([dict(e.facts)["epoch"] for e in preview.effects[1:]], ["1", "1"])
        self.assertTrue(preview.readiness[0].ready)
        receipt = batch.apply(expected_preview=preview.fingerprint)
        snapshot = self.snapshot()
        self.assertEqual((snapshot.gate("test/unit").epoch, snapshot.ready), (1, True))
        self.assertEqual(sum(r.current for r in snapshot.results if r.epoch == 1), 2)
        self.assertEqual(receipt.effects, preview.effects)

    def test_a_reset_cannot_relabel_the_old_run(self):
        old = self.old_capture()
        relabel = self.batch("relabel")
        relabel.reset(qualification=self.case, gates=["test/unit"], reason="flaky")
        relabel.record(qualification=self.case, gate="test/unit", outcome="passed",
                       evidence=[old])
        revision = self.snapshot().revision
        with self.assertRaisesRegex(api.Conflict, "cannot relabel"):
            relabel.preview()
        with self.assertRaisesRegex(api.Conflict, "cannot relabel"):
            relabel.apply()
        self.assertEqual(self.snapshot().revision, revision)
        imported = self.batch("import")
        imported.reset(qualification=self.case, gates=["test/unit"], reason="flaky")
        imported.record(qualification=self.case, gate="test/unit", outcome="passed",
                        files=[str(self.fresh)], imported_run="run-before-reset",
                        imported_epoch=0)
        with self.assertRaisesRegex(api.Conflict, "claims epoch 0"):
            imported.apply()
        # Without a reset in the same request, re-attaching evidence is ordinary.
        again = self.batch("reattach")
        again.record(qualification=self.case, gate="test/unit", outcome="passed",
                     evidence=[old])
        self.assertEqual(again.apply().state, "published")

    def test_pre_reset_ticket_cannot_clear_the_new_epoch(self):
        ticket = self.cli("attempt", "start", *self.here(), "--gate", "test/unit",
                          "--request-id", "t")["result"]["ticket"]
        same = self.batch("same-batch")
        same.reset(qualification=self.case, gates=["test/unit"], reason="flaky")
        same.finish(qualification=self.case, ticket=ticket, outcome="passed",
                    files=[str(self.fresh)])
        with self.assertRaisesRegex(api.Conflict, "issued for epoch 0"):
            same.apply()
        # A reset published earlier by someone else has the same effect.
        self.batch("other-reset").reset(qualification=self.case, gates=["test/unit"],
                                        reason="someone else").apply()
        late = self.batch("late")
        late.finish(qualification=self.case, ticket=ticket, outcome="passed",
                    files=[str(self.fresh)])
        with self.assertRaisesRegex(api.Conflict, "issued for epoch 0"):
            late.apply()
        fresh = self.cli("attempt", "start", *self.here(), "--gate", "test/unit",
                         "--request-id", "t2")["result"]["ticket"]
        current = self.batch("fresh-ticket")
        current.finish(qualification=self.case, ticket=fresh, outcome="passed",
                       files=[str(self.fresh)])
        self.assertEqual(dict(current.apply().effects[0].facts)["epoch"], "1")
        self.assertTrue(self.snapshot().ready)

    def test_mixed_invalid_batch_publishes_nothing(self):
        mixed = self.batch("mixed")
        mixed.reset(qualification=self.case, gates=list(GATES3), reason="all")
        mixed.record(qualification=self.case, gate="test/unit", outcome="passed",
                     files=[str(self.fresh)])
        mixed.finish(qualification=self.case, ticket=str(TypedID("ticket", "f" * 32)), outcome="passed")
        before = self.snapshot()
        with self.assertRaises(api.InvalidRequest):
            mixed.apply()
        after = self.snapshot()
        self.assertEqual((after.revision, [g.epoch for g in after.gates]),
                         (before.revision, [0, 0, 0]))

    def test_cancellation_and_request_recovery(self):
        def build():
            batch = self.batch("recover")
            batch.reset(qualification=self.case, gates=["test/unit"], reason="requalify")
            batch.record(qualification=self.case, gate="test/unit", outcome="passed",
                         messages=["rerun note"])
            return batch

        batch = build()
        revision = self.snapshot().revision

        class Cancelled(FileLedger):
            def transact(self, *arguments, **options):
                raise KeyboardInterrupt  # The script is cancelled before publication.

        class Crashing(FileLedger):
            def transact(self, root, operation, request, change, **options):
                class Stop(Exception):
                    pass

                def stop(point):
                    if point.startswith("transaction:"):
                        raise Stop(point)
                with contextlib.suppress(Stop):
                    storage_transact(root, operation, request, change, checkpoint=stop, **options)
                raise SystemExit("crashed after the intent was durable")

        for engine, error in ((Cancelled(), KeyboardInterrupt), (Crashing(), SystemExit)):
            with self.subTest(engine=type(engine).__name__):
                object.__setattr__(self.ledger, "_engine", engine)
                with self.assertRaises(error):
                    batch.apply()
                object.__setattr__(self.ledger, "_engine", FileLedger())
                self.assertEqual(self.snapshot().revision, revision)
        # Retrying the identical request resumes the pending publication once.
        receipt = batch.apply()
        self.assertIn(receipt.state, ("published", "replayed"))
        snapshot = self.snapshot()
        self.assertEqual((snapshot.gate("test/unit").epoch, snapshot.ready), (1, True))
        again = batch.apply()
        self.assertEqual((again.state, again.effects), ("replayed", receipt.effects))
        self.assertEqual(len([r for r in snapshot.results if r.gate == "test/unit"]), 2)


if __name__ == "__main__":
    unittest.main()
