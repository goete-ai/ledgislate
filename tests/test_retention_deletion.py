"""Task 16.05: payload deletion with tombstones and minimal retained receipts.

Through the public CLI with real captures: a deleted payload is
`deleted_by_policy` (never corrupt or passed anew), its text is absent from
every file and every pack member of the state root, shared blobs survive
while a live attachment stores them, derivation references and history stay,
missing or half-deleted payloads recover to a clean deletion, and metadata is
purged only explicitly and only when nothing names it.
"""

import json
from pathlib import Path
import sys
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import parse_id
from ledgislate.storage.evidence import read_capture_metadata
from ledgislate.storage.inspection import inspect, record_policy_deletion
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture

CANARY = b"CANARY-7f3e9b2d-do-not-retain"


class DeletionFixture(RecordingFixture):
    def ledger(self):
        ledger = FileLedger()
        return ledger, ledger.admit_root(str(self.state))

    def gate_capture(self, gate):
        ledger, root = self.ledger()
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        selected = {g.id: g.selected for g in case.qualification.gates}[gate]
        return next(r for r in case.evidence if r.result_id == selected).evidence[0].capture

    def availability(self, capture):
        ledger, root = self.ledger()
        return inspect(root, parse_id(capture, "capture")).availability

    def delete(self, *captures, request="delete", policy="logs-180-days"):
        return self.cli("retention", "delete", *[a for c in captures for a in ("--capture", c)],
                        "--policy", policy, "--request-id", request)["result"]

    def assert_text_absent(self, needle=CANARY):
        """Every file, and every zlib member of every pack, is free of the text."""
        for path in self.state.rglob("*"):
            if not path.is_file():
                continue
            data = path.read_bytes()
            self.assertNotIn(needle, data, str(path))
            if path.suffix == ".pack":
                rest = data
                while rest:
                    try:
                        inflater = zlib.decompressobj()
                        self.assertNotIn(needle, inflater.decompress(rest), str(path))
                        rest = inflater.unused_data
                    except zlib.error:
                        break


class Deleting(DeletionFixture):
    def test_deleted_message_is_reported_deleted_and_its_text_is_gone(self):
        self.cli("done", *self.here(), "--gate", "review/diff", "--message",
                 "reviewed; token " + CANARY.decode(), "--request-id", "canary")
        capture = self.gate_capture("review/diff")
        self.assertIn(CANARY, b"".join(p.read_bytes() for p in self.state.rglob("*")
                                       if p.is_file()))
        result = self.delete(capture)
        self.assertEqual((result["captures"], result["policy"]), ([capture], "logs-180-days"))
        self.assertEqual(self.availability(capture), "deleted_by_policy")
        gate = next(g for g in self.cli("check", *self.here(), expect=1)["result"]["gates"]
                    if g["gate"] == "review/diff")
        self.assertFalse(gate["ready"])  # Not passed anew, and not "corrupt".
        self.assert_text_absent()
        # The minimal receipt: identity, digest and size stay; the body does not.
        ledger, root = self.ledger()
        record = read_capture_metadata(root, parse_id(capture, "capture"))
        self.assertEqual(record.kind, "message")
        self.assertNotIn(CANARY, json.dumps(result).encode())

    def test_packed_member_deletion_rewrites_the_pack(self):
        self.cli("done", *self.here(), "--gate", "review/diff", "--message",
                 "packed " + CANARY.decode(), "--request-id", "canary")
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "unit")
        secret, other = self.gate_capture("review/diff"), self.gate_capture("test/unit")
        ledger, root = self.ledger()
        objects = [str(read_capture_metadata(root, parse_id(c, "capture")).object)
                   for c in (secret, other)]
        self.cli("retention", "pack", *[a for o in objects for a in ("--object", o)],
                 "--request-id", "pack")
        self.delete(secret)
        self.assertEqual(self.availability(secret), "deleted_by_policy")
        self.assertEqual(self.availability(other), "owned_original")  # Still exact.
        self.assert_text_absent()

    def test_shared_blobs_survive_until_every_attachment_is_deleted(self):
        for gate in ("test/unit", "test/integration"):  # The same file bytes twice.
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", "shared-" + gate)
        first, second = self.gate_capture("test/unit"), self.gate_capture("test/integration")
        ledger, root = self.ledger()
        shared = read_capture_metadata(root, parse_id(first, "capture")).object
        self.assertEqual(shared, read_capture_metadata(root, parse_id(second, "capture")).object)
        one = self.delete(first, request="delete-first")
        self.assertEqual((one["reclaimed"], one["kept_shared"]), ([], [str(shared)]))
        self.assertEqual((self.availability(first), self.availability(second)),
                         ("deleted_by_policy", "owned_original"))
        two = self.delete(second, request="delete-second")
        self.assertEqual(two["reclaimed"], [str(shared)])
        self.assertEqual(self.availability(second), "deleted_by_policy")
        self.assertFalse((self.state / "objects" / "sha256" / shared.hex).exists())

    def test_derivation_references_and_history_are_retained(self):
        report = self.base / "junit.xml"
        report.write_bytes(b"<testsuite name='u' tests='1' failures='0' errors='0' "
                           b"skipped='0'><testcase classname='a' name='" + CANARY + b"'/>"
                           b"</testsuite>")
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(report),
                 "--request-id", "report")
        self.cli("reset", *self.here(), "--gate", "test/integration", "--reason",
                 "runner was wrong", "--request-id", "reset-integration")
        capture = self.gate_capture("test/unit")
        derived = self.cli("retention", "derive", "--capture", capture, "--transformation",
                           "log-excerpts.v1", "--config", json.dumps({"patterns": ["testsuite"]})
                           )["result"]["derivative"]
        ledger, root = self.ledger()
        before = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        self.delete(capture)
        self.assertEqual(self.availability(capture), "derivative_only")
        self.assertEqual(inspect(root, parse_id(capture, "capture")).derivatives, (derived,))
        after = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        # Reset epochs, results, evidence rows and actions are untouched.
        self.assertEqual(after.qualification.gates, before.qualification.gates)
        self.assertEqual({g.id: g.epoch for g in after.qualification.gates}["test/integration"],
                         1)
        self.assertEqual((after.qualification.results, after.evidence, after.actions),
                         (before.qualification.results, before.evidence, before.actions))
        # The original request identity still replays instead of recording anew.
        again = self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(report),
                         "--request-id", "report")
        self.assertEqual(again["publication"]["state"], "replayed")
        self.assertEqual(self.cli("reset", *self.here(), "--gate", "test/integration",
                                  "--reason", "runner was wrong",
                                  "--request-id", "reset-integration")["publication"]["state"],
                         "replayed")


class Recovery(DeletionFixture):
    def test_missing_bytes_and_a_half_finished_deletion_end_cleanly(self):
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "unit")
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "half done",
                 "--request-id", "half")
        lost, half = self.gate_capture("test/unit"), self.gate_capture("review/diff")
        ledger, root = self.ledger()
        lost_object = read_capture_metadata(root, parse_id(lost, "capture")).object
        (self.state / "objects" / "sha256" / lost_object.hex).unlink()
        self.assertEqual(self.availability(lost), "missing")
        # A crash after the tombstone, before reclamation: deleted, never usable.
        record_policy_deletion(root, parse_id(half, "capture"), "logs-180-days")
        found = inspect(root, parse_id(half, "capture"))
        self.assertEqual(found.availability, "deleted_by_policy")
        self.assertIn("awaiting reclamation", found.detail)
        result = self.delete(lost, half)
        self.assertEqual((sorted(result["captures"])), sorted([lost, half]))
        self.assertEqual((self.availability(lost), self.availability(half)),
                         ("deleted_by_policy", "deleted_by_policy"))
        half_object = read_capture_metadata(root, parse_id(half, "capture")).object
        self.assertFalse((self.state / "objects" / "sha256" / half_object.hex).exists())
        # Repeating the exact request replays and changes nothing.
        self.assertEqual(self.delete(lost, half)["publication"]["state"], "replayed")

    def test_metadata_purge_is_explicit_and_refused_for_named_captures(self):
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "named",
                 "--request-id", "named")
        named = self.gate_capture("review/diff")
        staged = self.cli("stage", "--message", "orphan " + CANARY.decode())["result"][
            "staged"][0]["capture"]
        self.delete(named, staged)
        self.assertIn("--confirm-history-loss", self.cli(
            "retention", "purge-metadata", "--capture", staged, expect=2)["error"]["message"])
        refused = self.cli("retention", "purge-metadata", "--capture", named,
                           "--confirm-history-loss", expect=2)["error"]
        self.assertIn("referenced by recorded history", refused["message"])
        purged = self.cli("retention", "purge-metadata", "--capture", staged,
                          "--confirm-history-loss")["result"]
        self.assertIn("staging", purged["removed"])
        self.assertTrue(any("replay or recover" in item for item in purged["lost"]))
        self.assertFalse((self.state / "staging" / f"{staged}.json").exists())
        self.assertTrue((self.state / "staging" / f"{named}.json").exists())


if __name__ == "__main__":
    unittest.main()
