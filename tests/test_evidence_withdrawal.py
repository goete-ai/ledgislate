"""Explicit evidence withdrawal through the CLI and the API (23.01), on a real state root."""

import contextlib
import io
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.domain.cases import close_case
from ledgislate.domain.identity import TypedID, canonical_json, parse_id
from ledgislate.wiring import FileLedger, main
from test_cli_recording import RecordingFixture

HOSTILE = "leaked token \x1b[2J\x1b]0;owned\x07‮gnp.exe next"


class Withdrawal(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.api = api.Ledger.open(str(self.state))
        self.engine = FileLedger()
        self.root = self.engine.admit_root(str(self.state))

    def revision(self, case=None):
        return self.api.qualification(case or self.case).snapshot().revision

    def shared(self, case=None, gates=("test/unit", "test/integration"), request="shared"):
        """One staged capture recorded as the evidence of several passing results."""
        case = case or self.case
        handle = self.api.stage(messages=["unit and integration: 40 passed"])[0]
        batch = self.api.batch(request_id=f"{request}-{case}", expected={case: self.revision(case)})
        for gate in gates:
            batch.record(qualification=case, gate=gate, outcome="passed", evidence=(handle,))
        batch.apply()
        return handle

    def ready_case(self):
        handle = self.shared()
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "reviewed",
                 "--request-id", "review")
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])
        return handle.capture

    def withdraw(self, capture, *argv, reason="wrong fixtures", expect=0):
        return self.cli("evidence", "withdraw", "--capture", capture, "--reason", reason,
                        *argv, expect=expect)

    def human(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(self.state)])
        self.assertEqual(status, 0, (argv, out.getvalue(), err.getvalue()))
        return out.getvalue()

    def test_cli_preview_then_apply_with_the_exact_preview(self):
        capture = self.ready_case()
        before = self.revision()
        preview = self.withdraw(capture, "--dry-run")["result"]
        self.assertEqual((preview["applied"], preview["availability"], preview["not_ready"],
                          preview["expected_revisions"]),
                         (False, "owned_original", [self.case], {self.case: before}))
        [row] = preview["cases"]
        self.assertEqual((row["treatment"], row["ready_before"], row["ready_after"],
                          row["newly_not_ready"], len(row["results"])),
                         ("withdrawn", True, False, ["test/integration", "test/unit"], 2))
        self.assertEqual(sorted(s["gate"] for s in row["lost_selections"]),
                         ["test/integration", "test/unit"])
        # A preview writes nothing.
        self.assertEqual((self.revision(), self.engine.withdrawals(self.root)), (before, {}))
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])

        refused = self.withdraw(capture, "--request-id", "w", expect=2)
        self.assertEqual(refused["error"]["code"], "invalid_request")
        applied = self.withdraw(capture, "--expect-preview", preview["fingerprint"],
                                "--request-id", "w")
        self.assertEqual(applied["publication"]["state"], "published")
        self.assertEqual((applied["result"]["applied"], applied["result"]["fingerprint"],
                          applied["result"]["cases"], applied["result"]["request_id"]),
                         (True, preview["fingerprint"], preview["cases"], "w"))
        self.assertEqual(self.revision(), before + 1)

        # The existing readiness evaluation stops counting both results.
        check = {g["gate"]: g for g in self.cli("check", *self.here(), expect=1)["result"]["gates"]}
        self.assertEqual({g: (row["applicability"], row["ready"]) for g, row in check.items()},
                         {"test/unit": ("withdrawn", False), "test/integration": ("withdrawn", False),
                          "review/diff": ("current", True)})
        status = {g["gate"]: g["why"] for g in self.cli("status", *self.here())["result"]["gates"]}
        self.assertEqual(status["test/unit"], ["the selected result's evidence was withdrawn"])

        # Nothing is deleted: the bytes and the record remain, with the reason.
        self.assertTrue(self.engine.evidence_object(self.root, capture).startswith("sha256:"))
        evidence = [e for e in self.cli("evidence", *self.here())["result"]["evidence"]
                    if e["capture"] == capture]
        self.assertEqual({(e["availability"], e["withdrawal"], e["clearance"]) for e in evidence},
                         {("withdrawn", "wrong fixtures", "historical")})
        events = self.cli("history", *self.here())["result"]["events"]
        withdrawn = [e for e in events if e["kind"] == "evidence_withdrawal"]
        self.assertEqual(sorted(dict(map(tuple, e["facts"]))["gate"] for e in withdrawn),
                         ["test/integration", "test/unit"])
        self.assertTrue(all(e["subject"] == capture and ["reason", "wrong fixtures"] in e["facts"]
                            for e in withdrawn))
        self.assertEqual(len([e for e in events if e["kind"] == "withdrawal"]), 2)
        results = [e for e in events if e["kind"] == "result" and e["subject"] in row["results"]]
        self.assertEqual({e["clearance"] for e in results}, {"historical"})

    def test_exact_retry_replays_and_conflicting_reuse_is_refused(self):
        capture = self.ready_case()
        fingerprint = self.withdraw(capture, "--dry-run")["result"]["fingerprint"]
        first = self.withdraw(capture, "--expect-preview", fingerprint, "--request-id", "w")
        sequence = first["publication"]["sequence"]
        # The same request again, even with a now different preview, is a replay.
        again = self.withdraw(capture, "--expect-preview", fingerprint, "--request-id", "w")
        self.assertEqual((again["publication"]["state"], again["publication"]["sequence"]),
                         ("replayed", sequence))
        self.assertEqual(again["result"], first["result"])
        # Reusing the request ID for another reason conflicts; so does a second withdrawal.
        self.assertEqual(self.withdraw(capture, "--expect-preview", fingerprint, "--request-id",
                                       "w", reason="other", expect=2)["error"]["code"], "conflict")
        self.assertEqual(self.withdraw(capture, "--dry-run", expect=2)["error"]["code"],
                         "conflict")
        self.assertEqual(self.withdraw(capture, "--expect-revision", f"{self.case}=1",
                                       "--request-id", "w2", expect=2)["error"]["code"],
                         "conflict")
        self.assertEqual(self.engine.withdrawals(self.root),
                         {capture: {"reason": "wrong fixtures", "request": "w"}})
        self.assertEqual(self.revision(), first["result"]["cases"][0]["revision"] + 1)

    def test_stale_preview_or_revisions_conflict_and_write_nothing(self):
        handle = self.shared()
        preview = self.withdraw(handle.capture, "--dry-run")["result"]
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "reviewed",
                 "--request-id", "review")  # The case changed after the review.
        for argv in (("--expect-preview", preview["fingerprint"]),
                     ("--expect-revision", f"{self.case}={preview['expected_revisions'][self.case]}")):
            with self.subTest(argv=argv):
                error = self.withdraw(handle.capture, *argv, "--request-id", "stale", expect=2)
                self.assertEqual(error["error"]["code"], "conflict")
                self.assertIsNone(error["publication"])
        self.assertEqual(self.engine.withdrawals(self.root), {})
        current = self.withdraw(handle.capture, "--dry-run")["result"]
        self.assertEqual(current["not_ready"], [self.case])  # Now it was ready.
        applied = self.withdraw(handle.capture, "--expect-revision",
                                f"{self.case}={self.revision()}", "--request-id", "fresh")
        self.assertEqual(applied["result"]["fingerprint"], current["fingerprint"])

    def test_api_preview_apply_replay_and_history(self):
        capture = self.ready_case()
        preview = self.api.preview_withdrawal(capture, reason="the runner was misconfigured")
        self.assertIsInstance(preview, api.WithdrawalPreview)
        self.assertEqual((preview.not_ready, preview.expected), ((self.case,),
                                                                 ((self.case, self.revision()),)))
        with self.assertRaises(api.InvalidRequest):
            self.api.withdraw(capture, reason="the runner was misconfigured", request_id="api")
        receipt = self.api.withdraw(capture, reason="the runner was misconfigured",
                                    request_id="api", expected=dict(preview.expected))
        self.assertIsInstance(receipt, api.WithdrawalReceipt)
        self.assertEqual((receipt.state, receipt.fingerprint, receipt.cases, receipt.not_ready),
                         ("published", preview.fingerprint, preview.cases, (self.case,)))
        replay = self.api.withdraw(capture, reason="the runner was misconfigured",
                                   request_id="api", expected=dict(preview.expected))
        self.assertEqual((replay.state, replay.sequence, replay.cases),
                         ("replayed", receipt.sequence, receipt.cases))
        with self.assertRaises(api.Conflict):
            self.api.withdraw(capture, reason="something else", request_id="api",
                              expected=dict(preview.expected))
        snapshot = self.api.qualification(self.case).snapshot()
        self.assertFalse(snapshot.ready)
        self.assertEqual(snapshot.gate("test/unit").applicability, "withdrawn")
        events = [e for e in self.api.qualification(self.case).history()
                  if e.kind == "evidence_withdrawal"]
        self.assertEqual({dict(e.facts)["reason"] for e in events},
                         {"the runner was misconfigured"})
        self.assertEqual({h.availability for h in self.api.qualification(self.case).evidence()
                          if h.capture == capture}, {"withdrawn"})

    def test_shared_capture_across_cases_and_results(self):
        other = self.cli("begin", "--repository", str(self.repo_path), "--profile", "commit",
                         "--no-select", "--request-id", "begin-2")["result"]["qualification"]
        handle = self.shared()
        batch = self.api.batch(request_id="other", expected={other: self.revision(other)})
        batch.record(qualification=other, gate="test/unit", outcome="passed", evidence=(handle,))
        batch.apply()
        unrelated = self.api.stage(messages=["review notes"])[0]
        preview = self.api.preview_withdrawal(handle.capture, reason="shared fixture was wrong")
        rows = {row.qualification: row for row in preview.cases}
        self.assertEqual(set(rows), {self.case, other})
        self.assertEqual((len(rows[self.case].results), len(rows[other].results)), (2, 1))
        self.assertEqual(rows[other].newly_not_ready, ("test/unit",))
        self.assertEqual(preview.not_ready, ())  # Neither case was ready.
        self.api.withdraw(handle.capture, reason="shared fixture was wrong", request_id="both",
                          expected_preview=preview.fingerprint)
        for case in (self.case, other):
            self.assertEqual(self.api.qualification(case).snapshot().gate("test/unit")
                             .applicability, "withdrawn")
        # Unrelated evidence is untouched.
        self.assertEqual(self.engine.inspect_evidence(self.root, (unrelated.capture,))
                         [unrelated.capture]["availability"], "owned_original")

    def test_withdrawn_capture_cannot_be_attached_again(self):
        handle = self.api.stage(messages=["context"])[0]
        preview = self.api.preview_withdrawal(handle.capture, reason="unrelated run")
        self.assertEqual((preview.cases, preview.expected), ((), ()))
        self.api.withdraw(handle.capture, reason="unrelated run", request_id="early",
                          expected={})
        revision = self.revision()
        batch = self.api.batch(request_id="attach", expected={self.case: revision})
        batch.record(qualification=self.case, gate="test/unit", outcome="passed",
                     evidence=(handle,))
        with self.assertRaisesRegex(api.InvalidRequest, "withdrawn"):
            batch.preview()
        with self.assertRaisesRegex(api.InvalidRequest, "withdrawn"):
            batch.apply()
        request = self.base / "attach.json"
        request.write_text(canonical_json(batch.request()).decode())
        error = self.cli("apply", "--request", str(request), expect=2)["error"]
        self.assertEqual(error["code"], "invalid_request")
        self.assertIn("withdrawn", error["message"])
        self.assertEqual((self.revision(), self.api.qualification(self.case).snapshot().results),
                         (revision, ()))

    def test_finalized_case_keeps_receipts_and_reports_historical_use(self):
        capture = self.ready_case()
        case_id = parse_id(self.case, "qualification")
        revision = self.engine.load_cases(self.root).get(case_id).qualification.revision
        self.engine.transact(self.root, TypedID("operation", "a" * 32), canonical_json(
            {"close": self.case}), lambda book: close_case(
            book, case_id, action_id="commit:deadbeef", expected_revision=revision))
        before = self.engine.load_cases(self.root).get(case_id)
        uses = self.cli("action", "uses", "--action", "commit:deadbeef")["result"]
        preview = self.withdraw(capture, "--dry-run")["result"]
        [row] = preview["cases"]
        self.assertEqual((row["treatment"], row["state"], row["ready_before"],
                          row["newly_not_ready"], preview["expected_revisions"]),
                         ("historical", "closed_finalized", None, [], {}))
        self.assertEqual(sorted(u["result"] for u in row["historical_uses"]), row["results"])
        self.assertEqual({u["action"] for u in row["historical_uses"]}, {"commit:deadbeef"})
        applied = self.withdraw(capture, "--expect-preview", preview["fingerprint"],
                                "--request-id", "late")["result"]
        self.assertEqual(applied["cases"], preview["cases"])
        # The finalized case, its receipts and its action uses are exactly as they were.
        self.assertEqual(self.engine.load_cases(self.root).get(case_id), before)
        self.assertEqual(self.cli("action", "uses", "--action", "commit:deadbeef")["result"],
                         uses)
        events = self.cli("history", "--qualification", self.case)["result"]["events"]
        self.assertEqual({e["subject"] for e in events if e["kind"] == "evidence_withdrawal"},
                         {capture})
        self.assertFalse([e for e in events if e["kind"] == "withdrawal"])

    def test_reason_is_kept_exactly_and_escaped_on_output(self):
        capture = self.ready_case()
        fingerprint = self.withdraw(capture, "--dry-run", reason=HOSTILE)["result"]["fingerprint"]
        self.human("evidence", "withdraw", "--capture", capture, "--reason", HOSTILE,
                   "--expect-preview", fingerprint, "--request-id", "hostile")
        self.assertEqual(self.engine.withdrawals(self.root)[capture]["reason"], HOSTILE)
        for argv in (("evidence", "--repository", str(self.repo_path)),
                     ("history", "--repository", str(self.repo_path))):
            with self.subTest(command=argv[0]):
                text = self.human(*argv)
                self.assertIn("leaked token", text)
                self.assertFalse(set(text) & set("\x1b\x07‮ "))
                self.assertIn("\\u{202e}gnp.exe\\u{2028}next", text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main(["evidence", "--repository", str(self.repo_path), "--state-root",
                  str(self.state), "--json"])
        self.assertTrue(out.getvalue().isascii())

    def test_interrupted_publication_is_completed_by_the_exact_retry(self):
        capture = self.ready_case()
        preview = self.withdraw(capture, "--dry-run")["result"]
        # The record of request "w" was written; its publication never happened.
        self.assertTrue(self.engine.withdraw_evidence(self.root, capture, "wrong fixtures", "w"))
        self.assertEqual(self.withdraw(capture, "--expect-preview", preview["fingerprint"],
                                       "--request-id", "other", expect=2)["error"]["code"],
                         "conflict")
        done = self.withdraw(capture, "--expect-preview", preview["fingerprint"],
                             "--request-id", "w")
        self.assertEqual((done["publication"]["state"], done["result"]["cases"]),
                         ("published", preview["cases"]))
        self.assertEqual(self.revision(), preview["expected_revisions"][self.case] + 1)

    def test_invalid_requests(self):
        capture = self.api.stage(messages=["x"])[0].capture
        unknown = "capture:" + "0" * 32
        cases = [
            (("--capture", unknown, "--reason", "r", "--dry-run"), "invalid_request"),
            (("--capture", "nonsense", "--reason", "r", "--dry-run"), "invalid_request"),
            (("--capture", capture, "--reason", "  ", "--dry-run"), "invalid_request"),
            (("--capture", capture, "--reason", "r", "--dry-run", "--expect-preview", "f"),
             "invalid_request"),
            (("--capture", capture, "--reason", "r", "--expect-revision", "nonsense"),
             "invalid_request"),
            (("--capture", capture, "--reason", "r"), "invalid_request"),
        ]
        for argv, code in cases:
            with self.subTest(argv=argv):
                self.assertEqual(self.cli("evidence", "withdraw", *argv, expect=2)["error"]
                                 ["code"], code)
        self.assertEqual(self.engine.withdrawals(self.root), {})


if __name__ == "__main__":
    unittest.main()
