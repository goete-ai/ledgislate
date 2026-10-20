"""The public ledger API: detached values, read-only queries and atomic batches."""

from dataclasses import FrozenInstanceError, fields, is_dataclass
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from test_cli_recording import RecordingFixture

INSTALLED = os.environ.get("LEDGISLATE_INSTALLED_PYTHON")
GATES3 = ("review/diff", "test/integration", "test/unit")
SCRIPT = textwrap.dedent("""
    import json, sys
    if sys.argv[1]:
        sys.path.insert(0, sys.argv[1])
    from ledgislate.api.v1 import Conflict, Ledger

    ledger = Ledger.open(sys.argv[2])
    [case] = ledger.cases()
    snapshot = ledger.qualification(case.id).snapshot()
    unit = snapshot.gate("test/unit")
    note = ledger.capture_message("rerun after fixing the runner")
    batch = ledger.batch(request_id="script-1", expected={snapshot.id: snapshot.revision})
    batch.reset(qualification=snapshot.id, gates=["test/unit"], reason="runner fixed",
                expected_epochs={"test/unit": unit.epoch})
    batch.record(qualification=snapshot.id, gate="test/unit", outcome="passed",
                 evidence=[note])
    preview = batch.preview()
    receipt = batch.apply(expected_preview=preview.fingerprint)
    again = ledger.batch(request_id="script-1", expected={snapshot.id: snapshot.revision})
    again.reset(qualification=snapshot.id, gates=["test/unit"], reason="runner fixed",
                expected_epochs={"test/unit": unit.epoch})
    again.record(qualification=snapshot.id, gate="test/unit", outcome="passed",
                 evidence=[note])
    replay = again.apply()
    after = ledger.qualification(case.id).snapshot()
    print(json.dumps({"module": Ledger.__module__, "ready_before": snapshot.ready,
                      "receipt": [receipt.state, receipt.fingerprint == preview.fingerprint,
                                  [e.operation for e in receipt.effects]],
                      "replay": [replay.state, replay.fingerprint == receipt.fingerprint,
                                 replay.effects == receipt.effects],
                      "unit": [after.gate("test/unit").epoch, after.gate("test/unit").ready],
                      "ready_after": after.ready}))
""")


def tree_digest(path: Path) -> dict:
    return {str(p.relative_to(path)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(path.rglob("*")) if p.is_file()}


class PublicApi(RecordingFixture):
    def setUp(self):
        super().setUp()
        for gate in GATES3:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", f"pass-{gate}")
        self.ledger = api.Ledger.open(str(self.state))

    def assert_detached(self, value, path="value"):
        """Every nested value is immutable and refuses ordinary assignment."""
        if value is None or type(value) in (str, int, bool):
            return
        if type(value) is tuple:
            for index, item in enumerate(value):
                self.assert_detached(item, f"{path}[{index}]")
            return
        self.assertTrue(is_dataclass(value), f"{path} is a {type(value).__name__}")
        self.assertIn(type(value).__name__, api.__all__, f"{path} type is not exported")
        self.assertFalse(hasattr(value, "__dict__"), path)
        for field in fields(value):
            with self.assertRaises(FrozenInstanceError, msg=f"{path}.{field.name}"):
                setattr(value, field.name, "edited")
            self.assert_detached(getattr(value, field.name), f"{path}.{field.name}")

    def test_withdrawal_preview_and_receipt_are_detached(self):
        capture = self.ledger.qualification(self.case).evidence()[0].capture
        preview = self.ledger.preview_withdrawal(capture, reason="wrong fixtures")
        self.assert_detached(preview)
        receipt = self.ledger.withdraw(capture, reason="wrong fixtures", request_id="detached",
                                       expected_preview=preview.fingerprint)
        self.assert_detached(receipt)
        self.assertEqual((receipt.cases, receipt.not_ready), (preview.cases, (self.case,)))

    def test_script_outside_the_checkout(self):
        script = self.base / "user script.py"
        script.write_text(SCRIPT)
        runs = [("source", sys.executable, str(ROOT / "src"))]
        if INSTALLED:
            runs.append(("installed", INSTALLED, ""))
        for kind, python, source in runs:
            with self.subTest(kind=kind):
                if kind == "installed":
                    self.tearDown_state()
                result = subprocess.run([python, "-I", "-B", str(script), source,
                                         str(self.state)], capture_output=True, text=True,
                                        timeout=120, cwd=self.base)
                self.assertEqual(result.returncode, 0, result.stderr)
                facts = json.loads(result.stdout)
                self.assertEqual(facts, {
                    "module": "ledgislate.api.v1.ledger", "ready_before": True,
                    "receipt": ["published", True, ["reset", "record"]],
                    "replay": ["replayed", True, True], "unit": [1, True],
                    "ready_after": True})

    def tearDown_state(self):
        """A fresh state root for the installed run, so its request is new."""
        import shutil
        shutil.rmtree(self.state)
        self.cli("init", "--state-root", str(self.state))
        self.setUp_case()

    def setUp_case(self):
        from test_cli_recording import WAIVABLE
        from test_cli_workspace import POLICY
        (self.state / "GATES.md").write_text(WAIVABLE)
        (self.state / "ledgislate.toml").write_text(POLICY)
        self.cli("begin", *self.here(), "--profile", "commit", "--request-id", "begin")
        for gate in GATES3:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", f"pass-{gate}")

    def test_every_returned_value_is_detached(self):
        q = self.ledger.qualification(self.case)
        snapshot = q.snapshot()
        values = [self.ledger.cases(), snapshot, q.history(), q.evidence(),
                  self.ledger.capture_message("note")]
        batch = self.ledger.batch(request_id="d1", expected={self.case: snapshot.revision}) \
            .reset(qualification=self.case, gates=["test/unit"], reason="x")
        values.append(batch.preview())
        values.append(batch.apply())
        for index, value in enumerate(values):
            with self.subTest(index=index):
                self.assert_detached(value)
        # Even bypassing frozen assignment damages only the caller's copy.
        object.__setattr__(snapshot, "gates", ())
        self.assertEqual(len(q.snapshot().gates), 3)
        with self.assertRaises(AttributeError):
            self.ledger.state_root = "/elsewhere"
        with self.assertRaises(AttributeError):
            q.id = "other"

    def test_reads_and_previews_write_nothing(self):
        before = tree_digest(self.state)
        q = self.ledger.qualification(self.case)
        snapshot = q.snapshot()
        self.assertTrue(snapshot.ready)
        self.assertEqual([c.current for c in self.ledger.cases()], [True])
        q.history()
        q.evidence()
        self.ledger.cases(context=snapshot.context, archived=True)
        preview = self.ledger.batch(request_id="p", expected={self.case: snapshot.revision}) \
            .reset(qualification=self.case, gates=list(GATES3), reason="preview only") \
            .preview()
        self.assertEqual([e.operation for e in preview.effects], ["reset"])
        self.assertEqual(tree_digest(self.state), before)
        self.assertEqual([c.current for c in self.ledger.cases()], [True])

    def test_snapshot_reports_current_and_historical_results(self):
        old = self.ledger.qualification(self.case).snapshot()
        self.ledger.batch(request_id="r", expected={self.case: old.revision}).reset(
            qualification=self.case, gates=["test/unit"], reason="flaky").apply()
        now = self.ledger.qualification(self.case).snapshot()
        unit_results = [r for r in now.results if r.gate == "test/unit"]
        self.assertEqual([(r.outcome, r.current) for r in unit_results], [("passed", False)])
        self.assertEqual((now.gate("test/unit").applicability, now.ready), ("missing", False))
        self.assertTrue(all(r.current for r in old.results))
        self.assertEqual(now.revision, old.revision + 1)
        self.assertEqual(now.candidate, old.candidate)
        self.assertEqual({e.kind for e in now.results[0].evidence}, {"file"})

    def test_batches_are_atomic_and_checked(self):
        q = self.ledger.qualification(self.case)
        snapshot = q.snapshot()
        broken = self.ledger.batch(request_id="b1", expected={self.case: snapshot.revision})
        broken.reset(qualification=self.case, gates=["test/unit"], reason="first")
        broken.record(qualification=self.case, gate="no/such/gate", outcome="passed")
        with self.assertRaises(api.InvalidRequest):
            broken.apply()
        self.assertEqual(q.snapshot().revision, snapshot.revision)
        stale = self.ledger.batch(request_id="b2", expected={self.case: snapshot.revision - 1})
        stale.reset(qualification=self.case, gates=["test/unit"], reason="stale")
        with self.assertRaises(api.Conflict):
            stale.apply()
        revision = snapshot.revision
        epochs = self.ledger.batch(request_id="b3", expected={self.case: revision})
        epochs.reset(qualification=self.case, gates=["test/unit"], reason="x",
                     expected_epochs={"test/unit": 9})
        with self.assertRaises(api.Conflict):
            epochs.preview()
        unnamed = self.ledger.batch(request_id="b5").reset(
            qualification=self.case, gates=["test/unit"], reason="unbound")
        with self.assertRaises(api.InvalidRequest):  # Every touched case must be named.
            unnamed.preview()
        reviewed = self.ledger.batch(request_id="b4", expected={self.case: revision}).reset(
            qualification=self.case, gates=["test/unit"], reason="reviewed")
        preview = reviewed.preview()
        self.ledger.batch(request_id="concurrent", expected={self.case: revision}).reset(
            qualification=self.case, gates=["test/unit"], reason="someone else").apply()
        with self.assertRaises(api.Conflict):  # The case moved on: revision mismatch.
            reviewed.apply(expected_preview=preview.fingerprint)
        current = q.snapshot().revision
        rebuilt = self.ledger.batch(request_id="b4", expected={self.case: current}).reset(
            qualification=self.case, gates=["test/unit"], reason="reviewed")
        with self.assertRaises(api.Conflict):  # Its effects (1->2) are not what was reviewed.
            rebuilt.apply(expected_preview=preview.fingerprint)
        self.assertEqual(q.snapshot().gate("test/unit").epoch, 1)
        receipt = rebuilt.apply()
        self.assertEqual((receipt.state, receipt.effects[0].facts), ("published",
                                                                     (("test/unit", "1->2"),)))
        changed = self.ledger.batch(request_id="b4", expected={self.case: current}).reset(
            qualification=self.case, gates=["test/unit"], reason="different")
        with self.assertRaises(api.Conflict):  # Same request ID, different body.
            changed.apply()
        for call in (lambda: self.ledger.batch(request_id=" "),
                     lambda: self.ledger.batch(request_id="e").preview(),
                     lambda: self.ledger.batch(request_id="e").record(
                         qualification=self.case, gate="test/unit", outcome="maybe"),
                     lambda: api.Ledger.open("relative/state"),
                     lambda: api.Ledger(),
                     lambda: self.ledger.qualification("qual_" + "0" * 32)):
            with self.assertRaises(api.InvalidRequest):
                call()


if __name__ == "__main__":
    unittest.main()
