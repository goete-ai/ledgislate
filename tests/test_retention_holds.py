"""Task 16.02: live references, retention holds and a generation-bound proposal.

Real captures in real cases: a finalized commit case (aged from its recorded
`finalized_at`), a younger open case sharing evidence bytes, an abandoned
case without a closure time, staging leases, explicit pins, a pinned
derivative, a prepared action, a directory whose member is shared, and a
deep synthetic derivation graph with a cycle. `retention holds` is
read-only and names its generation and policy snapshot.
"""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import CaseBook, close_case
from ledgislate.domain.holds import Attachment, Lease, propose
from ledgislate.domain.identity import TypedID, parse_id
from ledgislate.domain.retention import DAY, parse_retention
from ledgislate.storage.inspection import record_derivation
from ledgislate.wiring import FileLedger
from test_git_commit_wrapper import WrapperFixture
from test_storage_files import listing

RETENTION = """
[retention]
clock = "utc"
[[retention.stages]]
after_days = 7
operation = "lossless-pack"
[[retention.stages]]
after_days = 180
operation = "delete-payloads"
"""


class HoldsFixture(WrapperFixture):
    def setUp(self):
        super().setUp()
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().split("[retention]")[0] + RETENTION)

    def ledger(self):
        ledger = FileLedger()
        return ledger, ledger.admit_root(str(self.state))

    def holds(self, at):
        return self.cli("retention", "holds", "--at", str(at))["result"]

    def captures_of(self, case_id):
        case = self.stored_case(case_id)
        return {item.capture for row in case.evidence for item in row.evidence}

    def stored_case(self, case_id):
        ledger, root = self.ledger()
        return ledger.load_cases(root).get(parse_id(case_id, "qualification"))

    def row_for(self, result, capture):
        return next(r for r in result["objects"] if capture in r["attachments"])

    def finalize_first(self):
        """The first case: evidence recorded, then a wrapped commit finalizes it."""
        self.cli("done", *self.here(), "--gate", "review/diff", "--message",
                 "first case only: reviewed", "--request-id", "first-message")
        result = self.wrapper("-m", "first")[0]["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        record = self.stored().actions[0]
        return int(dict(record.receipt)["finalized_at"])


class SharedAndOpen(HoldsFixture):
    def test_shared_evidence_is_held_by_a_younger_open_case(self):
        first = self.case
        finalized_at = self.finalize_first()
        first_captures = self.captures_of(first)
        # A second case records the very same log bytes: one shared blob.
        (self.repo_path / "src/app.py").write_text("second change\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.case = second = self.cli("begin", *self.here(), "--profile", "commit",
                                      "--request-id", "begin-2")["result"]["qualification"]
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "second-unit")
        later = finalized_at + 200 * DAY
        before = listing(self.state)
        result = self.holds(later)
        self.assertEqual(listing(self.state), before)  # Read-only.
        ledger, root = self.ledger()
        self.assertEqual(result["generation"], ledger.retention_inputs(root)[1])
        self.assertEqual(result["policy"], parse_retention(
            {"retention": {"stages": [{"after_days": 7, "operation": "lossless-pack"},
                                      {"after_days": 180, "operation": "delete-payloads"}]}}
        ).digest)
        shared_capture = next(iter(self.captures_of(second)))
        shared = self.row_for(result, shared_capture)
        self.assertGreater(len(shared["attachments"]), 1)  # Several captures, one object.
        self.assertEqual(sorted(shared["cases"]), sorted([first, second]))
        self.assertFalse(shared["collectible"])
        self.assertIn(f"open_case:{second}", shared["holds"])
        # The first case's own message evidence aged out with nothing else holding it.
        message = next(c for c in first_captures
                       if self.row_for(result, c)["cases"] == [first])
        own = self.row_for(result, message)
        self.assertEqual((own["due"], own["collectible"]), ("payload-deletion", True))
        self.assertIn(own["object"], result["collectible"])
        # Earlier, inside the policy's first stage, nothing is collectible.
        early = self.holds(finalized_at + 10 * DAY)
        self.assertEqual(early["collectible"], [])
        self.assertEqual(self.row_for(early, message)["due"], "lossless")

    def test_prepared_actions_staging_leases_and_pins_hold(self):
        finalized_at = self.finalize_first()
        first_captures = sorted(self.captures_of(self.case))
        message = first_captures[0]
        ledger, root = self.ledger()
        # A staging lease on closed-case evidence holds it until it expires.
        token = ledger.pin(root, "lease-test", (message,), finalized_at + 300 * DAY)
        held = self.row_for(self.holds(finalized_at + 200 * DAY), message)
        self.assertEqual(held["collectible"], False)
        self.assertTrue(any(h.startswith("staging_lease:") for h in held["holds"]))
        expired = self.row_for(self.holds(finalized_at + 301 * DAY), message)
        self.assertTrue(expired["collectible"])
        ledger.unpin(root, token)
        # An explicit pin holds with its reason; unpinning releases it.
        self.cli("retention", "pin", "--capture", message, "--reason", "audit 2026")
        pinned = self.row_for(self.holds(finalized_at + 200 * DAY), message)
        self.assertEqual((pinned["collectible"], pinned["holds"]), (False, ["pin:audit 2026"]))
        self.cli("retention", "unpin", "--capture", message)
        self.assertTrue(self.row_for(self.holds(finalized_at + 200 * DAY), message)["collectible"])
        # A prepared action in an open case holds its selected evidence.
        (self.repo_path / "src/app.py").write_text("third change\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.case = self.cli("begin", *self.here(), "--profile", "commit",
                             "--request-id", "begin-3")["result"]["qualification"]
        for gate in ("review/diff", "test/integration", "test/unit"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok " + gate,
                     "--request-id", "third-" + gate)
        self.cli("action", "prepare", *self.here(), "--action", "held-action", "--commit-args",
                 json.dumps(["-m", "third"]), "--request-id", "prepare-third")
        prepared = [r for r in self.holds(finalized_at + 200 * DAY)["objects"]
                    if self.case in r["cases"]]
        self.assertTrue(prepared and all("prepared_action" in " ".join(r["holds"])
                                         or f"open_case:{self.case}" in r["holds"]
                                         for r in prepared))
        self.assertTrue(any("prepared_action" in h for r in prepared for h in r["holds"]))

    def test_abandoned_case_without_a_closure_time_is_held(self):
        self.cli("done", *self.here(), "--gate", "review/diff", "--message",
                 "abandoned evidence", "--request-id", "abandoned")
        ledger, root = self.ledger()
        case_id = parse_id(self.case, "qualification")
        revision = ledger.load_cases(root).get(case_id).qualification.revision
        from ledgislate.cli.commands import operation_for
        from ledgislate.domain.identity import canonical_json
        ledger.transact(root, operation_for("abandon"), canonical_json({"abandon": self.case}),
                        lambda book: close_case(book, case_id, reason="superseded",
                                                expected_revision=revision))
        rows = [r for r in self.holds(10**10)["objects"] if self.case in r["cases"]]
        self.assertTrue(rows)
        for row in rows:
            self.assertFalse(row["collectible"])
            self.assertTrue(any(h.startswith("closure_time_unknown") for h in row["holds"]))


class Graphs(HoldsFixture):
    def test_pinned_derivative_and_shared_directory_member(self):
        finalized_at = self.finalize_first()
        message = sorted(self.captures_of(self.case))[0]
        ledger, root = self.ledger()
        # A derivative of the message, pinned: it is held; the original is not.
        derivative = self.cli("stage", "--message", "summary: reviewed")["result"]["staged"][0][
            "capture"]
        record_derivation(root, parse_id(derivative, "capture"), parse_id(message, "capture"),
                          transformation="summarize", lossy=True)
        self.cli("retention", "pin", "--capture", derivative, "--reason", "keep the summary")
        result = self.holds(finalized_at + 200 * DAY)
        original = self.row_for(result, message)
        self.assertEqual(original["derivatives"], [derivative])
        self.assertTrue(original["collectible"])  # A derivative never holds its original.
        pinned = self.row_for(result, derivative)
        self.assertFalse(pinned["collectible"])
        self.assertIn("pin:keep the summary", pinned["holds"])
        # A directory member shared with an open case's file evidence stays held,
        # while the closed case's directory manifest itself is collectible.
        reports = self.base / "closed reports"
        reports.mkdir()
        (reports / "unit.log").write_bytes(self.log.read_bytes())
        (reports / "extra.txt").write_text("only in the directory\n")
        (self.repo_path / "src/app.py").write_text("directory case\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.case = self.cli("begin", *self.here(), "--profile", "commit",
                             "--request-id", "begin-dir")["result"]["qualification"]
        directory_case = self.case
        self.cli("done", *self.here(), "--gate", "review/diff", "--directory", str(reports),
                 "--request-id", "dir-evidence")
        for gate in ("test/integration", "test/unit"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok",
                     "--request-id", "dir-" + gate)
        self.assertEqual(self.wrapper("-m", "directory case", request="dir-commit")[0][
            "result"]["ledger_outcome"], "finalized")
        closed_at = int(dict(self.stored().actions[0].receipt)["finalized_at"])
        (self.repo_path / "src/app.py").write_text("open case\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.case = self.cli("begin", *self.here(), "--profile", "commit",
                             "--request-id", "begin-open")["result"]["qualification"]
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "open-unit")
        later = self.holds(closed_at + 200 * DAY)
        # The directory capture is the one whose objects are a manifest plus members.
        directory_capture = next(c for c in self.captures_of(directory_case)
                                 if len([r for r in later["objects"]
                                         if c in r["attachments"]]) > 1)
        rows = [r for r in later["objects"] if directory_capture in r["attachments"]]
        member = next(r for r in rows if self.case in r["cases"])  # unit.log, shared.
        self.assertFalse(member["collectible"])
        self.assertTrue(any(r["collectible"] for r in rows if r is not member))

    def test_deep_and_cyclic_graphs_are_traversed_to_a_fixed_point(self):
        depth = 500
        chain = tuple(Attachment(f"cap_{i:032x}", (f"sha256:{i:064x}",),
                                 f"cap_{i - 1:032x}" if i else f"cap_{depth - 1:032x}")
                      for i in range(depth))  # A derivation cycle through 500 captures.
        shared = Attachment("cap_" + "f" * 32, chain[0].objects)
        result = propose(CaseBook(), "gen_test", chain + (shared,),
                         (Lease("tok", 10, (shared.capture,)),), {}, None, now=5)
        self.assertEqual(len(result["objects"]), depth)
        first = next(r for r in result["objects"] if r["object"] == chain[0].objects[0])
        self.assertEqual(first["attachments"], sorted([chain[0].capture, shared.capture]))
        self.assertIn("staging_lease:tok", first["holds"])
        self.assertEqual(result["collectible"], [])  # No policy: nothing is collectible.
        unknown = propose(CaseBook(), "gen_test", (), (), {"cap_" + "a" * 32: "x"},
                          None, now=5)
        self.assertEqual(unknown["unknown_captures"], ["cap_" + "a" * 32])


if __name__ == "__main__":
    unittest.main()
