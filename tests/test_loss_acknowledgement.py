"""32.07: exact loss receipts at the public CLI, including interchange."""

import json
from unittest import mock
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli.commands import operation_for
from ledgislate.domain.cases import close_case
from ledgislate.domain.identity import canonical_json, parse_id
from ledgislate.storage.cases import transact
from ledgislate.storage.evidence import read_capture_metadata
from ledgislate.storage.publication import _manifest, read_root
from ledgislate.storage.files import _OS, admit_root
from ledgislate.storage.snapshots import transactions
from test_storage_repair import RepairFixture
from test_storage_files import listing


class LossAcknowledgement(RepairFixture):
    def setUp(self):
        super().setUp()
        self.ledger_instance, self.root = self.ledger()
        book = self.ledger_instance.load_cases(self.root)
        case = book.get(parse_id(self.case, "qualification"))
        selected = next(g.selected for g in case.qualification.gates if g.id == "test/unit")
        evidence = next(r for r in case.evidence if r.result_id == selected)
        self.payload = read_capture_metadata(self.root, parse_id(
            evidence.evidence[0].capture, "capture")).object
        transact(self.root, operation_for("fixture-close"), canonical_json({"close": self.case}),
                 lambda b: close_case(b, case.id, action_id="fixture-finalized-action",
                                      expected_revision=case.qualification.revision))
        self.open_case = self.cli("begin", *self.here(), "--profile", "commit",
                                  "--request-id", "survivor")["result"]["qualification"]
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "surviving evidence",
                 "--request-id", "surviving-evidence")

    def verify(self, expect=0):
        return self.cli("verify", "--payloads", expect=expect)["result"]

    def remove_case(self):
        digests = set()
        for path in (self.state / "generations").glob("*.json"):
            digest = json.loads(path.read_bytes())["projections"].get(self.case)
            if digest:
                digests.add(digest)
        for text in digests:
            (self.state / "projections" / f"{text.split(':')[1]}.json").unlink()
        return digests

    def remove_payload(self):
        (self.state / "objects" / "sha256" / self.payload.hex).unlink()

    def remove_prefix(self):
        for envelope in transactions(self.root)[:2]:
            (self.state / "generations" / f"{envelope.generation}.json").unlink()
            for path in (self.state / "transactions").glob(f"*-{envelope.operation}.json"):
                path.unlink()

    def preview(self, expect=0):
        return self.cli("accept-loss", "--dry-run", expect=expect)["result"]

    def accept(self, *options, expect=0):
        return self.cli("accept-loss", "--confirm-history-loss", "--request-id", "accept",
                        *options, expect=expect)

    def test_clean_root_has_no_loss_and_requires_confirmation(self):
        self.verify()
        before = listing(self.state)
        self.assertFalse(self.preview()["changed"])
        self.assertEqual(listing(self.state), before)
        self.cli("accept-loss", expect=2)
        self.accept(expect=2)
        self.assertEqual(listing(self.state), before)

    def test_missing_payload_receipt_and_a_later_loss(self):
        self.remove_payload()
        self.assertTrue(self.verify(1)["problems"])
        self.assertTrue(self.diagnose()["attention"])
        before = listing(self.state)
        preview = self.preview()
        self.assertEqual(listing(self.state), before)
        self.assertIn(str(self.payload), preview["receipt"]["payloads"])
        self.accept("--plan-digest", preview["plan_digest"])
        report = self.verify()
        self.assertEqual(report["declared_absent"][str(self.payload)], "acknowledged_loss")
        self.assertTrue(report["loss_acknowledgements"])
        self.assertFalse(self.diagnose(expect=0)["attention"])
        other = next(p for p in (self.state / "objects" / "sha256").iterdir()
                     if p.name != self.payload.hex)
        other.unlink()
        self.assertTrue(self.verify(1)["problems"])

    def test_lost_case_keeps_context_state_digests_and_current_open_case(self):
        book = self.ledger_instance.load_cases(self.root)
        survivor = book.get(parse_id(self.open_case, "qualification"))
        selections = book.selected
        digests = self.remove_case()
        before = listing(self.state)
        preview = self.preview()
        self.assertEqual(listing(self.state), before)
        row = preview["receipt"]["cases"][self.case]
        self.assertEqual(set(row["projections"]), digests)
        self.assertEqual(row["state"], "closed_finalized")
        self.assertTrue(row["context"])
        self.accept()
        report = self.verify()
        self.assertEqual({r["projection"] for r in report["acknowledged_losses"]}, digests)
        book = self.ledger_instance.load_cases(self.root)
        self.assertEqual(book.selected, selections)
        self.assertEqual(book.get(parse_id(self.open_case, "qualification")), survivor)
        self.assertFalse(book.has(parse_id(self.case, "qualification")))
        from ledgislate.storage.capture_index import current_facts
        self.assertNotIn(self.case, current_facts(self.root))
        self.assertNotIn(self.case, book.source.index().entries)
        self.assertFalse(self.diagnose(expect=0)["attention"])

    def test_surviving_capture_metadata_stays_named_after_its_case_is_lost(self):
        self.remove_case()
        made = self.accept()["result"]["receipt"]
        self.assertTrue(made["retained_captures"])
        # Force staging-age eligibility without sleeping. These records are now
        # named by the loss receipt, not newly orphaned by the case removal.
        self.assertFalse(self.diagnose("--grace", "0", expect=0)["attention"])
        capture = made["retained_captures"][0]
        (self.state / "staging" / f"{capture}.json").unlink()
        self.assertTrue(any(p["subject"] == "capture" and p["name"] == capture
                            for p in self.verify(1)["problems"]))

    def test_lost_history_prefix_has_an_exact_boundary(self):
        self.remove_prefix()
        before = self.verify(1)
        self.assertTrue(before["problems"])
        preview = self.preview()
        self.assertEqual(preview["receipt"]["history"]["start"]["sequence"], 3)
        self.accept("--plan-digest", preview["plan_digest"])
        after = self.verify()
        self.assertEqual(after["scope"]["history"], "acknowledged suffix")
        self.assertEqual(after["verifiable_history_start"]["sequence"], 3)
        self.assertFalse(self.diagnose(expect=0)["attention"])
        start = after["verifiable_history_start"]
        (self.state / "generations" / f"{start['generation']}.json").unlink()
        self.assertTrue(self.verify(1)["problems"])

    def test_all_three_losses_one_receipt_exact_retry_and_immutable_history(self):
        self.remove_case()
        self.remove_payload()
        self.remove_prefix()
        before = {p.relative_to(self.state).as_posix(): p.read_bytes()
                  for p in self.state.rglob("*") if p.is_file()}
        preview = self.preview()
        first = self.accept("--plan-digest", preview["plan_digest"])["result"]
        self.assertFalse(first["replayed"])
        self.assertEqual(first["receipt"], preview["receipt"])
        self.verify()
        published = {p.relative_to(self.state).as_posix(): p.read_bytes()
                     for p in self.state.rglob("*") if p.is_file()}
        replay = self.accept("--plan-digest", preview["plan_digest"])["result"]
        self.assertTrue(replay["replayed"])
        self.assertEqual(first["receipt"], replay["receipt"])
        self.assertEqual({p.relative_to(self.state).as_posix(): p.read_bytes()
                          for p in self.state.rglob("*") if p.is_file()}, published)
        # Existing immutable files survive byte-for-byte. Root and derived request
        # marker may advance; no existing evidence or history is rewritten.
        for name, value in before.items():
            if name not in ("root.json", "request-index/through.json"):
                self.assertEqual(published[name], value, name)
        self.accept(expect=2)  # Same request ID, different request body.

    def test_changed_loss_set_or_head_since_preview_conflicts(self):
        self.remove_payload()
        preview = self.preview()
        self.remove_case()
        before = listing(self.state)
        self.accept("--plan-digest", preview["plan_digest"], expect=2)
        self.assertEqual(listing(self.state), before)

    def test_open_case_payload_is_acknowledged_but_stays_unavailable(self):
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "shared-open-payload")
        book = self.ledger_instance.load_cases(self.root)
        case_id = parse_id(self.open_case, "qualification")
        before_case, selections = book.get(case_id), book.selected
        selected = next(g.selected for g in before_case.qualification.gates if g.id == "test/unit")
        capture = next(r.evidence[0].capture for r in before_case.evidence if r.result_id == selected)
        self.remove_payload()
        before = listing(self.state)
        unavailable = self.ledger_instance.evidence_status(self.root, (capture,))
        self.assertEqual(unavailable[capture], "missing")
        readiness = self.cli("check", *self.here(), expect=1)["result"]
        preview = self.preview()
        self.assertEqual(preview["refusals"], [])
        self.assertIn(f"needed by capture {capture}", preview["receipt"]["payloads"][str(self.payload)])
        self.assertEqual(listing(self.state), before)
        self.accept("--plan-digest", preview["plan_digest"])
        report = self.verify()
        self.assertEqual(report["declared_absent"][str(self.payload)], "acknowledged_loss")
        self.assertFalse(self.diagnose(expect=0)["attention"])
        after = self.ledger_instance.load_cases(self.root)
        self.assertEqual(after.get(case_id), before_case)
        self.assertEqual(after.selected, selections)
        self.assertEqual(self.ledger_instance.evidence_status(self.root, (capture,)), unavailable)
        current = self.cli("check", *self.here(), expect=1)["result"]
        self.assertEqual((current["ready"], current["gates"]), (readiness["ready"], readiness["gates"]))

    def test_open_projection_or_unknown_lost_case_state_is_refused(self):
        projection = _manifest(self.root, read_root(self.root), _OS)["projections"][self.open_case]
        (self.state / "projections" / f"{projection.split(':')[1]}.json").unlink()
        self.preview(1)
        self.accept(expect=3)

    def test_unknown_finished_state_and_surviving_earlier_version_are_refused(self):
        current = _manifest(self.root, read_root(self.root), _OS)["projections"][self.case]
        (self.state / "projections" / f"{current.split(':')[1]}.json").unlink()
        preview = self.preview(1)
        self.assertTrue(any("earlier projection survives" in r["detail"]
                            for r in preview["refusals"]))
        self.remove_case_remaining()
        (self.state / "case-indexes" / f"{read_root(self.root).generation}.json").unlink()
        self.assertTrue(any("last known finished state" in r["detail"]
                            for r in self.preview(1)["refusals"]))

    def remove_case_remaining(self):
        for path in (self.state / "generations").glob("*.json"):
            text = json.loads(path.read_bytes())["projections"].get(self.case)
            if text:
                (self.state / "projections" / f"{text.split(':')[1]}.json").unlink(missing_ok=True)

    def test_altered_projection_and_alteration_after_acknowledgement_are_problems(self):
        current = _manifest(self.root, read_root(self.root), _OS)["projections"][self.case]
        path = self.state / "projections" / f"{current.split(':')[1]}.json"
        path.write_bytes(b"altered")
        self.assertTrue(any(r["kind"] == "corrupt" for r in self.preview(1)["refusals"]))
        self.remove_case_remaining()
        self.accept()
        path.write_bytes(b"returned, but altered")
        self.assertTrue(any(r["kind"] == "corrupt" for r in self.verify(1)["problems"]))

    def test_later_reference_to_an_acknowledged_payload_is_not_waived(self):
        self.remove_payload()
        self.accept()
        from ledgislate.domain.records import Envelope, Record, RecordRef
        from ledgislate.storage.publication import Batch, publish
        from ledgislate.domain.identity import TypedID, digest_bytes
        head = read_root(self.root)
        operation = operation_for("later-reference")
        # Publish the new reference while the original bytes are restored, then
        # remove them again. The old capture is acknowledged; the new record is not.
        (self.state / "objects" / "sha256" / self.payload.hex).write_bytes(self.log.read_bytes())
        envelope = Envelope(head.sequence + 1, operation, digest_bytes(b"{}"),
                            TypedID("generation", operation.value), head.generation,
                            head.transaction, (Record("result", "later-result", {},
                                (RecordRef("object", str(self.payload), self.payload),)),))
        publish(self.root, Batch(envelope))
        self.remove_payload()
        self.assertTrue(any("later-result" in p["detail"] for p in self.verify(1)["problems"]))

    def test_publication_interruption_recovers_only_its_exact_request(self):
        self.remove_payload()
        from ledgislate.storage import losses, recovery
        class Crash(Exception):
            pass
        original = recovery.publish_locked
        def interrupted(root, batch, **options):
            def checkpoint(point):
                if point == "root:before:file-sync":
                    raise Crash(point)
            options["checkpoint"] = checkpoint
            return original(root, batch, **options)
        operation = operation_for("interrupted-loss")
        with mock.patch.object(recovery, "publish_locked", interrupted):
            with self.assertRaises(Crash):
                losses.accept(self.root, operation, confirm=True)
        self.assertEqual(recovery.diagnose(self.root).state, "roll_forward")
        retried = losses.accept(self.root, operation, confirm=True)
        self.assertTrue(retried["replayed"])
        self.verify()

    def test_second_acknowledgement_keeps_both_original_and_later_needs(self):
        self.remove_payload()
        self.accept()
        from ledgislate.domain.records import Envelope, Record, RecordRef
        from ledgislate.storage.publication import Batch, publish
        from ledgislate.domain.identity import TypedID, digest_bytes
        head = read_root(self.root)
        operation = operation_for("second-ack-reference")
        (self.state / "objects" / "sha256" / self.payload.hex).write_bytes(self.log.read_bytes())
        publish(self.root, Batch(Envelope(head.sequence + 1, operation, digest_bytes(b"{}"),
                TypedID("generation", operation.value), head.generation, head.transaction,
                (Record("result", "new-historical-result", {},
                        (RecordRef("object", str(self.payload), self.payload),)),))))
        self.remove_payload()
        self.verify(1)
        self.cli("accept-loss", "--confirm-history-loss", "--request-id", "second-ack")
        report = self.verify()
        needs = report["loss_acknowledgements"][-1]["payloads"][str(self.payload)]
        self.assertTrue(any("capture" in need for need in needs))
        self.assertTrue(any("new-historical-result" in need for need in needs))

    def test_a_later_lost_prefix_carries_forward_the_earlier_loss_receipt(self):
        self.remove_payload()
        receipt = self.accept()["result"]["receipt"]
        old_ack = read_root(self.root)
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "later review",
                 "--request-id", "later-review")
        (self.state / "generations" / f"{old_ack.generation}.json").unlink()
        self.verify(1)
        new = self.cli("accept-loss", "--confirm-history-loss", "--request-id", "later-loss")["result"]
        self.verify()
        self.assertEqual(new["receipt"]["payloads"], receipt["payloads"])
        self.assertEqual(new["receipt"]["history"]["start"]["sequence"], old_ack.sequence + 1)
        self.assertFalse(self.diagnose(expect=0)["attention"])
        self.cli("rebuild", "--dry-run")

    def test_altered_payload_is_refused_even_if_other_files_are_missing(self):
        self.remove_case()
        (self.state / "objects" / "sha256" / self.payload.hex).write_bytes(b"altered")
        before = listing(self.state)
        self.assertTrue(any(p["kind"] == "corrupt" for p in self.preview(1)["refusals"]))
        self.accept(expect=3)
        self.assertEqual(listing(self.state), before)

    def test_altered_transaction_in_the_lost_prefix_is_refused(self):
        first = transactions(self.root)[0]
        (self.state / "generations" / f"{first.generation}.json").unlink()
        transaction = next((self.state / "transactions").glob(f"*-{first.operation}.json"))
        transaction.write_bytes(transaction.read_bytes() + b" ")
        before = listing(self.state)
        self.assertTrue(any(r["kind"] == "corrupt" and r["subject"] == "transaction"
                            for r in self.preview(1)["refusals"]))
        self.accept(expect=3)
        self.assertEqual(listing(self.state), before)

    def test_altered_head_manifest_returns_dry_run_refusals(self):
        head = read_root(self.root)
        path = self.state / "generations" / f"{head.generation}.json"
        path.write_bytes(path.read_bytes() + b" ")
        before = listing(self.state)
        preview = self.preview(1)
        self.assertIsNone(preview["receipt"])
        self.assertTrue(any(r["kind"] == "corrupt" and r["subject"] == "manifest"
                            for r in preview["refusals"]))
        self.accept(expect=3)
        self.assertEqual(listing(self.state), before)

    def test_malformed_cached_case_facts_cannot_authorize_loss(self):
        self.remove_case()
        path = self.state / "case-indexes" / f"{read_root(self.root).generation}.json"
        index = json.loads(path.read_bytes())
        index["cases"][self.case] = []
        path.write_bytes(canonical_json(index))
        before = listing(self.state)
        self.assertTrue(self.preview(1)["refusals"])
        self.accept(expect=3)
        self.assertEqual(listing(self.state), before)

    def test_acceptance_waits_for_capture_writers_before_checking_losses(self):
        from ledgislate.storage import files, losses
        from ledgislate.domain.errors import Conflict
        guard = files.collection_guard
        self.remove_payload()
        before = listing(self.state)
        # Independent real flock descriptors: a capture holds the guard shared.
        # A shared accept-loss guard would incorrectly publish while it can
        # still restore an absent object. Use a zero wait to test the conflict.
        with guard(self.root):
            with mock.patch.object(files, "collection_guard", lambda root, **options:
                                   guard(root, timeout=0, **options)):
                with self.assertRaises(Conflict):
                    losses.accept(self.root, operation_for("capture-overlap"), confirm=True)
        self.assertEqual(listing(self.state), before)
        self.accept()
        self.verify()

    def close_current(self):
        book = self.ledger_instance.load_cases(self.root)
        case = book.get(parse_id(self.open_case, "qualification"))
        transact(self.root, operation_for("fixture-close-current"), canonical_json({"close": self.open_case}),
                 lambda b: close_case(b, case.id, action_id="fixture-directory-action",
                                      expected_revision=case.qualification.revision))

    def directory_loss(self, *, manifest, keep_open=False):
        self.cli("done", *self.here(), "--gate", "test/integration", "--directory", str(self.reports),
                 "--request-id", "closed-directory")
        book = self.ledger_instance.load_cases(self.root)
        case = book.get(parse_id(self.open_case, "qualification"))
        selected = next(g.selected for g in case.qualification.gates if g.id == "test/integration")
        capture = next(r.evidence[0].capture for r in case.evidence if r.result_id == selected)
        record = read_capture_metadata(self.root, parse_id(capture, "capture"))
        from ledgislate.storage.evidence import directory_manifest
        from ledgislate.domain.identity import parse_digest
        child = parse_digest(next(e[3] for e in directory_manifest(self.root, record)["entries"]
                                  if e[1] == "file"))
        if not keep_open:
            self.close_current()
            self.cli("begin", *self.here(), "--profile", "commit", "--request-id", "directory-survivor")
        digest = record.object if manifest else child
        (self.state / "objects" / "sha256" / digest.hex).unlink()
        availability = self.ledger_instance.evidence_status(self.root, (capture,))[capture]
        self.assertNotIn(availability, ("owned_original", "external_available"))
        self.verify(1)
        self.accept()
        self.assertIn(str(digest), self.verify()["declared_absent"])
        self.assertFalse(self.diagnose(expect=0)["attention"])
        if keep_open:
            current = self.ledger_instance.load_cases(self.root).get(case.id)
            self.assertEqual(current, case)
            self.assertEqual(self.ledger_instance.evidence_status(self.root, (capture,))[capture], availability)
        backup = self.base / "directory-backup"
        self.cli("backup", "--output", str(backup))
        from test_storage_backups import BackupFixture
        target = self.base / "directory-restored"
        BackupFixture.at(self, target, "restore", "--backup", str(backup))
        self.assertTrue(BackupFixture.at(self, target, "verify", "--payloads")["result"]["ok"])

    def test_missing_directory_manifest_round_trip(self):
        self.directory_loss(manifest=True)

    def test_missing_directory_member_round_trip(self):
        self.directory_loss(manifest=False)

    def test_open_case_directory_manifest_loss_stays_unavailable(self):
        self.directory_loss(manifest=True, keep_open=True)

    def test_open_case_directory_member_loss_stays_unavailable(self):
        self.directory_loss(manifest=False, keep_open=True)

    def test_an_all_lost_case_root_can_export_its_audit_receipt(self):
        self.close_current()
        self.remove_case()
        self.case = self.open_case
        self.remove_case()
        receipt = self.accept()["result"]["receipt"]
        self.verify()
        archive = self.base / "all-lost.tar"
        self.cli("export", "--all", "--output", str(archive))
        from ledgislate.storage.portable import read_archive
        manifest, _ = read_archive(archive.read_bytes())
        self.assertEqual(manifest["cases"], {})
        self.assertEqual(manifest["source_loss_acknowledgements"], [receipt])

    def test_backup_restore_and_export_keep_acknowledgement(self):
        self.remove_case()
        self.remove_payload()
        self.remove_prefix()
        accepted = self.accept()["result"]["receipt"]
        backup = self.base / "backup"
        self.cli("backup", "--output", str(backup))
        from test_storage_backups import BackupFixture
        from ledgislate.storage.integrity import verify
        destination = self.base / "restored"
        BackupFixture.at(self, destination, "restore", "--backup", str(backup))
        restored = admit_root(destination)
        report = verify(restored, payloads=True)
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["loss_acknowledgements"], [accepted])
        archive = self.base / "acknowledged.tar"
        self.cli("export", "--all", "--output", str(archive))
        from ledgislate.storage.portable import read_archive
        manifest, _ = read_archive(archive.read_bytes())
        self.assertEqual(manifest["source_loss_acknowledgements"], [accepted])
        target = self.base / "imported"
        BackupFixture.at(self, target, "init")
        BackupFixture.at(self, target, "import", "--archive", str(archive), "--request-id", "import")
        imported = next(r.fields for e in transactions(admit_root(target)) for r in e.records
                        if r.kind == "batch_receipt" and r.fields.get("workflow") == "records.import")
        self.assertEqual(imported["source_loss_acknowledgements"], [accepted])
        self.assertTrue(verify(admit_root(target), payloads=True)["ok"])
        second_archive = self.base / "export-again.tar"
        BackupFixture.at(self, target, "export", "--all", "--output", str(second_archive))
        forwarded, _ = read_archive(second_archive.read_bytes())
        self.assertEqual(forwarded["source_loss_acknowledgements"], [accepted])


if __name__ == "__main__":
    unittest.main()
