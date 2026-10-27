"""Task 17.02: read-only diagnosis, explicit recovery and projection rebuild.

Through the public CLI on real state roots: diagnosis lists every condition
with its recognized repair or the decision it needs and never changes a
byte; interrupted transactions are recovered only from recognized states
(ambiguous ones are refused untouched); interrupted packs and orphan staging
are recovered explicitly; a stale projection map is rebuilt from the
records; a lost projection is never guessed back but restored only by an
explicit, recorded decision that later integrity checks acknowledge; an
altered policy revision refuses every repair; and an ambiguous Git action is
left for its own explicit diagnosis. Earlier receipts stay byte-identical and
still replay.
"""

import json
import os
from pathlib import Path
import shutil
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import CaseBook
from ledgislate.cli.commands import operation_for
from ledgislate.domain.identity import TypedID, canonical_json, digest_bytes, parse_id
from ledgislate.domain.records import Envelope
from ledgislate.storage.cases import transact
from ledgislate.storage.evidence import read_capture_metadata
from ledgislate.storage.publication import Batch, publish, read_root
from ledgislate.storage.representations import pack_objects
from ledgislate.storage.snapshots import snapshot
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture
from test_storage_files import listing


class Crash(Exception):
    pass


class RepairFixture(RecordingFixture):
    def setUp(self):
        super().setUp()
        for gate in ("review/diff", "test/integration", "test/unit"):
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", "pass-" + gate)

    def ledger(self):
        ledger = FileLedger()
        return ledger, ledger.admit_root(str(self.state))

    def diagnose(self, *options, expect=1):
        return self.cli("diagnose", *options, expect=expect)["result"]

    def kinds(self, report):
        return {f["kind"] for f in report["findings"]}

    def finding(self, report, kind):
        return next(f for f in report["findings"] if f["kind"] == kind)

    def transactions(self):
        return {p.name: p.read_bytes() for p in (self.state / "transactions").iterdir()}

    def current_projection(self):
        ledger, root = self.ledger()
        return next(p for p in snapshot(root, history=False, verify_objects=False).projections
                    if p.qualification == self.case)

    def crash_publication(self, point, select=False):
        """A selection change interrupted at a publication checkpoint."""
        ledger, root = self.ledger()
        current = ledger.load_cases(root)
        selected = self.selected if select else ()

        def checkpoint(name):
            if name == point:
                raise Crash(name)

        self.selected = getattr(self, "selected", current.selected) or current.selected
        with self.assertRaises(Crash):
            transact(root, operation_for(f"interrupted-{point}-{select}"),
                     canonical_json({"interrupted": point, "select": select}),
                     lambda book: CaseBook(book.cases, selected),
                     checkpoint=checkpoint)


class Diagnosis(RepairFixture):
    def test_a_clean_store_needs_nothing_and_diagnosis_writes_nothing(self):
        before = listing(self.state)
        report = self.diagnose("--payloads", expect=0)
        self.assertEqual((report["attention"], report["findings"]), (False, []))
        self.assertIn("read-only", report["note"])
        self.assertTrue(report["integrity_scope"]["complete"])
        self.assertEqual(listing(self.state), before)

    def test_every_condition_is_listed_with_its_repair_or_decision_and_nothing_changes(self):
        staged = self.cli("stage", "--message", "never used", "--ttl", "1")["result"][
            "staged"][0]["capture"]
        time.sleep(1.1)  # Its staging lease expires.
        ledger, root = self.ledger()
        unit = read_capture_metadata(root, parse_id(staged, "capture")).object
        with self.assertRaises(Crash):
            pack_objects(root, [unit], pack="interrupted", checkpoint=lambda name: (
                (_ for _ in ()).throw(Crash(name)) if name == "after:locators" else None))
        self.crash_publication("root:before:file-sync")
        before = listing(self.state)
        report = self.diagnose("--grace", "0")
        self.assertEqual(listing(self.state), before)  # Read-only, whatever it finds.
        self.assertTrue({"interrupted_publication", "interrupted_pack",
                         "orphan_staging"} <= self.kinds(report))
        publication = self.finding(report, "interrupted_publication")
        self.assertTrue(publication["recognized"])
        self.assertIn("roll_forward", publication["detail"])
        self.assertEqual(publication["repair"], "ledgislate recover")
        self.assertEqual(self.finding(report, "orphan_staging")["subject"], staged)
        # Any other publication is blocked until explicit recovery runs.
        blocked = self.cli("done", *self.here(), "--gate", "test/unit", "--message", "x",
                           "--request-id", "blocked", expect=3)["error"]
        self.assertEqual(blocked["code"], "pending_recovery")


class Recovery(RepairFixture):
    def test_interrupted_transactions_roll_forward_or_are_abandoned(self):
        ledger, root = self.ledger()
        self.selected = ledger.load_cases(root).selected
        for point, state, select in (("root:before:file-sync", "roll_forward", False),
                                     ("transaction:before:file-sync", "abandon", True)):
            with self.subTest(point):
                self.crash_publication(point, select)
                found = self.cli("recover")["result"]
                self.assertEqual(found["publication"]["state"], state)
                self.assertEqual(self.diagnose(expect=0)["findings"], [])
                self.assertTrue(self.cli("verify", "--payloads")["result"]["ok"])
        # The rolled-forward deselection is published; the abandoned reselection is not.
        ledger, root = self.ledger()
        self.assertEqual(ledger.load_cases(root).selected, ())

    def test_an_ambiguous_state_is_refused_untouched(self):
        self.crash_publication("root:before:file-sync")
        pending = self.state / "pending"
        first = next(pending.iterdir())
        shutil.copy(first, pending / ("op_" + "f" * 32 + ".json"))  # A second intent.
        before = listing(self.state)
        refused = self.cli("recover", expect=2)["error"]
        self.assertIn("ambiguous", refused["message"])
        self.assertIn("will not choose", refused["message"])
        self.assertEqual(listing(self.state), before)
        finding = self.finding(self.diagnose(), "interrupted_publication")
        self.assertFalse(finding["recognized"])
        self.assertIn("manually", finding["decision_required"])

    def test_packs_and_orphan_staging_are_recovered_only_explicitly(self):
        staged = self.cli("stage", "--message", "abandoned", "--ttl", "1")["result"][
            "staged"][0]["capture"]
        time.sleep(1.1)  # Its staging lease expires.
        ledger, root = self.ledger()
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        evidence = {i.capture for row in case.evidence for i in row.evidence}
        unit = read_capture_metadata(root, parse_id(next(iter(evidence)), "capture")).object
        with self.assertRaises(Crash):
            pack_objects(root, [unit], pack="interrupted", checkpoint=lambda name: (
                (_ for _ in ()).throw(Crash(name)) if name == "after:locators" else None))
        plain = self.cli("recover")["result"]  # Staging is not touched without the flag.
        self.assertEqual((plain["packs"]["finished"], plain["staging"]), (["interrupted"], None))
        self.assertTrue((self.state / "staging" / f"{staged}.json").exists())
        reclaimed = self.cli("recover", "--reclaim-staging", "--grace", "0")["result"]
        self.assertEqual(reclaimed["staging"]["abandoned_captures"], [staged])
        for capture in evidence:  # Recorded evidence is never staging.
            self.assertTrue((self.state / "staging" / f"{capture}.json").exists())
        self.assertEqual(self.diagnose("--grace", "0", expect=0)["findings"], [])
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])


class Rebuild(RepairFixture):
    def test_a_stale_projection_map_is_rebuilt_from_the_records(self):
        ledger, root = self.ledger()
        history = [r.fields["projection"] for e in self._envelopes()
                   for r in e.records if r.kind == "qualification"]
        head = read_root(root)
        operation = operation_for("stale-writer")
        # A writer drops the case from the current generation without recording it.
        publish(root, Batch(Envelope(head.sequence + 1, operation, digest_bytes(b"stale"),
                                     TypedID("generation", operation.value), head.generation,
                                     head.transaction, ()), ((self.case, None),)))
        self.assertEqual(self.cli("check", *self.here(), expect=2)["error"]["code"],
                         "invalid_request")
        finding = self.finding(self.diagnose(), "stale_projection_map")
        self.assertEqual(finding["repair"], "ledgislate rebuild")
        preview = self.cli("rebuild", "--dry-run")["result"]
        self.assertEqual((preview["republished"], preview["changed"]), ([self.case], True))
        receipts = self.transactions()
        rebuilt = self.cli("rebuild", "--request-id", "rebuild-1")["result"]
        self.assertEqual(rebuilt["republished"], [self.case])
        self.assertEqual(self.current_projection().digest.hex, history[-1].split(":")[1])
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])
        # History is appended to, never rewritten; the exact request replays.
        self.assertTrue(all(self.transactions()[name] == data for name, data in receipts.items()))
        self.assertTrue(self.cli("rebuild", "--request-id", "rebuild-1")["result"]["replayed"])
        self.assertEqual(self.diagnose(expect=0)["findings"], [])

    def _envelopes(self):
        from ledgislate.storage.snapshots import transactions
        ledger, root = self.ledger()
        return transactions(root)

    def test_a_lost_projection_needs_a_visible_recorded_decision(self):
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "rerun",
                 "--request-id", "reset")
        lost = self.current_projection().digest
        receipts = self.transactions()
        os.unlink(self.state / "projections" / f"{lost.hex}.json")
        finding = self.finding(self.diagnose(), "integrity_missing")
        self.assertFalse(finding["recognized"])
        self.assertIn("--restore-earlier", finding["decision_required"])
        before = listing(self.state)
        refused = self.cli("rebuild", expect=3)["error"]
        self.assertIn("cannot be reconstructed from records", refused["message"])
        loss = self.cli("rebuild", "--restore-earlier", self.case, expect=2)["error"]
        self.assertIn("--accept-loss", loss["message"])
        self.assertEqual(listing(self.state), before)  # Refusals change nothing.
        restored = self.cli("rebuild", "--restore-earlier", self.case, "--accept-loss",
                            "--request-id", "restore")["result"]
        self.assertEqual(restored["lost"], {self.case: [str(lost)]})
        # The restored case is the last intact one: before the reset.
        ledger, root = self.ledger()
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        self.assertEqual({g.id: g.epoch for g in case.qualification.gates}["test/unit"], 0)
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])
        # The decision is recorded; integrity acknowledges the loss, it does not hide it.
        report = self.cli("verify", "--payloads")["result"]
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["acknowledged_losses"],
                         [{"case": self.case, "projection": str(lost)}])
        self.assertTrue(all(self.transactions()[name] == data for name, data in receipts.items()))
        replay = self.cli("done", *self.here(), "--gate", "review/diff", "--file",
                          str(self.log), "--request-id", "pass-review/diff")
        self.assertEqual(replay["publication"]["state"], "replayed")

    def test_an_altered_policy_refuses_every_repair(self):
        ledger, root = self.ledger()
        head = read_root(root)
        operation = operation_for("policy-revision")
        publish(root, Batch(Envelope(head.sequence + 1, operation, digest_bytes(b"policy"),
                                     TypedID("generation", operation.value), head.generation,
                                     head.transaction, ()),
                            policies=(canonical_json({"schema": 1, "policy": "rev"}),)))
        policy = next((self.state / "policy").iterdir())
        policy.write_bytes(policy.read_bytes().replace(b"rev", b"REV"))
        os.unlink(self.state / "projections" / f"{self.current_projection().digest.hex}.json")
        finding = next(f for f in self.diagnose()["findings"]
                       if f["kind"] == "integrity_corrupt" and f["subject"].startswith("policy"))
        self.assertFalse(finding["recognized"])
        before = listing(self.state)
        for argv in (("rebuild",), ("rebuild", "--restore-earlier", self.case, "--accept-loss"),
                     ("rebuild", "--dry-run")):
            with self.subTest(argv):
                refused = self.cli(*argv, expect=3)["error"]
                self.assertIn("unrecognized corruption", refused["message"])
                self.assertIn("policy", refused["message"])
        self.assertEqual(listing(self.state), before)


class Actions(RepairFixture):
    def test_an_ambiguous_git_action_is_left_for_its_own_diagnosis(self):
        self.cli("action", "prepare", *self.here(), "--action", "maybe-committed",
                 "--commit-args", json.dumps(["-m", "outside"]), "--request-id", "prepare")
        # Git moves outside the ledger: whether the action happened is unknown here.
        self.git(self.repo_path, "commit", "-q", "-m", "outside")
        report = self.diagnose()
        finding = self.finding(report, "unsettled_action")
        self.assertFalse(finding["recognized"])
        self.assertIn("action diagnose", finding["decision_required"])
        self.assertIn("never guesses", finding["decision_required"])
        receipts = self.transactions()
        recovered = self.cli("recover")["result"]
        self.assertEqual(recovered["publication"]["state"], "clean")
        self.assertIn("external actions", recovered["not_touched"])
        self.assertEqual(self.transactions(), receipts)  # Nothing was published.
        ledger, root = self.ledger()
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        self.assertEqual(([p.state for p in case.preparations], case.actions), (["active"], ()))
        self.assertIn("unsettled_action", self.kinds(self.diagnose()))


if __name__ == "__main__":
    unittest.main()
