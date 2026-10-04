"""CLI status, history, evidence and action-use views over a real state root."""

import contextlib
import io
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli import escape
from ledgislate.cli.commands import _path_text, why
from ledgislate.domain.cases import close_case
from ledgislate.domain.identity import TypedID, canonical_json, parse_id
from ledgislate.storage.inspection import record_policy_deletion, withdraw
from ledgislate.wiring import FileLedger, main
from test_cli_recording import RecordingFixture

GATES3 = ("review/diff", "test/integration", "test/unit")
HOSTILE = "\x1b[2J\x1b]0;owned\x07\u009b31m\u202egnp.exe\u2028next"


class Inspection(RecordingFixture):
    def ledger(self):
        ledger = FileLedger()
        return ledger, ledger.admit_root(str(self.state))

    def human(self, *argv, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(self.state)])
        self.assertEqual(status, expect, (argv, out.getvalue(), err.getvalue()))
        return out.getvalue(), err.getvalue()

    def status(self, *argv):
        return self.cli("status", *self.here(), *argv)["result"]

    def test_why_not_ready_and_filters(self):
        result = self.status()
        self.assertEqual((result["ready"], result["total"], result["matched"]), (False, 3, 3))
        self.assertEqual({g["gate"]: g["why"] for g in result["gates"]},
                         {g: ["no result is recorded for the current epoch"] for g in GATES3})
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "ok",
                 "--request-id", "u")
        self.cli("record", *self.here(), "--gate", "test/integration", "--outcome", "failed",
                 "--message", "2 failed", "--request-id", "i")
        result = self.status("--not-ready")
        self.assertEqual((result["total"], result["matched"], result["displayed"]), (3, 2, 2))
        rows = {g["gate"]: g for g in result["gates"]}
        self.assertEqual(rows["test/integration"]["why"],
                         ["the selected result's outcome is failed"])
        self.assertIsNone(rows["test/integration"]["clearing"])
        unit = self.status("--gate", "test/unit")
        self.assertEqual((unit["matched"], unit["gates"][0]["ready"], unit["gates"][0]["why"]),
                         (1, True, []))
        self.assertEqual(unit["gates"][0]["clearing"], unit["gates"][0]["selected"])
        self.assertEqual(self.cli("status", *self.here(), "--gate", "lint", expect=2)
                         ["error"]["code"], "invalid_request")
        self.assertEqual(why("requires:test/unit"), "it requires test/unit, which is not ready")
        self.assertEqual(why("satisfied_by:not_applicable"),
                         "satisfied by a not-applicable decision, not a result")
        self.assertEqual(why("future_code"), "future_code")

    def test_history_after_reset_shows_old_pass_as_historical(self):
        done = self.cli("done", *self.here(), "--gate", "test/unit", "--message", "ok",
                        "--request-id", "u")["result"]
        rows = self.cli("history", *self.here(), "--kind", "result")["result"]["events"]
        self.assertEqual([(r["subject"], r["clearance"]) for r in rows],
                         [(done["result"], "current")])
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "flaky runner",
                 "--request-id", "r")
        view = self.cli("history", *self.here(), "--gate", "test/unit")["result"]
        self.assertFalse(view["ready"])
        results = [r for r in view["events"] if r["kind"] == "result"]
        self.assertEqual([(r["subject"], r["clearance"]) for r in results],
                         [(done["result"], "historical")])
        self.assertIn(["outcome", "passed"], results[0]["facts"])
        resets = self.cli("history", *self.here(), "--kind", "reset")["result"]["events"]
        self.assertIn(["reason", "flaky runner"], resets[0]["facts"])
        unit = self.status("--gate", "test/unit")["gates"][0]
        self.assertEqual((unit["applicability"], unit["clearing"], unit["selected"]),
                         ("missing", None, None))
        evidence = self.cli("evidence", *self.here())["result"]["evidence"]
        self.assertEqual([(e["result"], e["clearance"]) for e in evidence],
                         [(done["result"], "historical")])

    def test_pagination_counts_and_independence_from_readiness(self):
        for number in range(57):
            self.cli("record", *self.here(), "--gate", "test/unit", "--outcome", "failed",
                     "--request-id", f"f{number}")
        for gate in GATES3:
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok",
                     "--request-id", f"p-{gate}")
        full = self.cli("history", *self.here(), "--kind", "result")["result"]
        self.assertEqual((full["matched"], full["displayed"], full["limit"]), (60, 50, 50))
        last = self.cli("history", *self.here(), "--kind", "result", "--offset", "50")["result"]
        self.assertEqual(last["displayed"], 10)
        self.assertEqual(sum(r["clearance"] == "current" for r in last["events"]), 3)
        one = self.cli("history", *self.here(), "--limit", "1")["result"]
        self.assertEqual((one["displayed"], one["total"] == full["total"], one["ready"]),
                         (1, True, True))
        past = self.cli("history", *self.here(), "--offset", "100000")["result"]
        self.assertEqual((past["displayed"], past["events"], past["ready"]), (0, [], True))
        empty = self.cli("history", *self.here(), "--kind", "waiver")["result"]
        self.assertEqual((empty["matched"], empty["events"]), (0, []))
        for argv in (("--limit", "0"), ("--limit", "1001"), ("--offset", "-1"),
                     ("--limit", "ten")):
            with self.subTest(argv=argv):
                self.assertEqual(self.cli("history", *self.here(), *argv, expect=2)
                                 ["error"]["code"], "invalid_request")
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])

    def test_evidence_states_withdrawn_deleted_missing_and_corrupt(self):
        captures = {}
        for gate in GATES3:
            captures[gate] = self.cli("done", *self.here(), "--gate", gate, "--file",
                                      str(self.log), "--request-id", gate)["result"]["evidence"][0]
        ledger, root = self.ledger()
        withdraw(root, parse_id(captures["test/unit"], "capture"), "secret in log")
        object_path = next((self.state / "objects" / "sha256").iterdir())
        rows = {e["gate"]: e for e in self.cli("evidence", *self.here())["result"]["evidence"]}
        self.assertEqual((rows["test/unit"]["availability"], rows["test/unit"]["withdrawal"],
                          rows["test/unit"]["clearance"]),
                         ("withdrawn", "secret in log", "historical"))
        self.assertEqual(rows["review/diff"]["availability"], "owned_original")
        # The three file captures share one stored object; damage and remove it.
        object_path.write_bytes(b"altered")
        rows = {e["gate"]: e["availability"]
                for e in self.cli("evidence", *self.here())["result"]["evidence"]}
        self.assertEqual(rows, {"test/unit": "withdrawn", "test/integration": "corrupt",
                                "review/diff": "corrupt"})
        record_policy_deletion(root, parse_id(captures["review/diff"], "capture"), "short-lived")
        object_path.unlink()
        view = self.cli("evidence", *self.here(), "--availability", "deleted_by_policy")["result"]
        self.assertEqual((view["total"], view["matched"]), (3, 1))
        self.assertEqual(view["evidence"][0]["gate"], "review/diff")
        staging = self.state / "staging" / f"{captures['test/integration']}.json"
        staging.write_bytes(b"{not canonical")
        rows = {e["gate"]: e for e in self.cli("evidence", *self.here())["result"]["evidence"]}
        self.assertIn(rows["test/integration"]["availability"], ("corrupt", "missing"))
        self.assertTrue(rows["test/integration"]["detail"])
        status = self.status()
        self.assertFalse(status["ready"])
        self.assertEqual({g["gate"]: g["clearing"] for g in status["gates"]},
                         dict.fromkeys(GATES3))

    def test_directory_content_with_hostile_names(self):
        (self.reports / "esc\x1b[31m.txt").write_text("x")
        (self.reports / "sub").mkdir()
        (self.reports / "sub" / "ok.txt").write_text("ok")
        capture = self.cli("done", *self.here(), "--gate", "test/unit", "--directory",
                           str(self.reports), "--request-id", "d")["result"]["evidence"][0]
        view = self.cli("evidence", *self.here(), "--capture", capture, "--limit", "2")["result"]
        content = view["content"]
        self.assertEqual((content["available"], content["kind"], content["total"],
                          content["displayed"]), (True, "directory", 3, 2))
        self.assertEqual(content["entries"][0], {"path": "esc\x1b[31m.txt",
                                                 "path_hex": b"esc\x1b[31m.txt".hex(),
                                                 "kind": "file", "size": 1})
        out, _ = self.human("evidence", *self.here(), "--capture", capture)
        self.assertNotIn("\x1b", out)
        self.assertIn("esc\\u001b[31m.txt", out)
        self.assertEqual(_path_text(b"bad\xff\xfename"), "bad\\xff\\xfename")
        message = self.cli("done", *self.here(), "--gate", "review/diff", "--message", "ok",
                           "--request-id", "m")["result"]["evidence"][0]
        self.assertEqual(self.cli("evidence", *self.here(), "--capture", message)["result"]
                         ["content"]["entries"], [])
        self.assertEqual(self.cli("evidence", *self.here(), "--capture", "capture_" + "0" * 32,
                                  expect=2)["error"]["code"], "invalid_request")

    def test_control_content_cannot_reach_the_terminal(self):
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", HOSTILE,
                 "--request-id", "u")
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", HOSTILE,
                 "--request-id", "r")
        for argv in (("history",), ("status",), ("evidence",)):
            with self.subTest(argv=argv):
                out, _ = self.human(*argv, *self.here())
                self.assertTrue(out.isascii() or all(c.isprintable() or c in " \n" for c in out))
                for raw in ("\x1b", "\x07", "\u009b", "\u202e", "\u2028", "\ud800"):
                    self.assertNotIn(raw, out)
        out, _ = self.human("history", *self.here(), "--kind", "reset")
        self.assertIn("\\u001b[2J", out)
        _, err = self.human("action", "uses", "--action", "x", "--bogus" + HOSTILE, expect=2)
        self.assertNotIn("\x1b", err)
        _, err = self.human("status", *self.here(), "--gate", "bad\udcff\u202e", expect=2)
        self.assertNotIn("\u202e", err)
        self.assertNotIn("\udcff", err)
        self.assertEqual(escape("a\u009bb\u00a0c d\ud800"), "a\\u{009b}b\\u{00a0}c d\\u{d800}")

    def test_exact_action_use_lookup(self):
        for gate in GATES3:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", gate)
        ledger, root = self.ledger()
        case_id = parse_id(self.case, "qualification")
        revision = ledger.load_cases(root).get(case_id).qualification.revision
        ledger.transact(root, TypedID("operation", "a" * 32), canonical_json(
            {"close": self.case}), lambda book: close_case(
            book, case_id, action_id="commit:deadbeef", expected_revision=revision))
        found = self.cli("action", "uses", "--action", "commit:deadbeef")["result"]
        self.assertEqual((found["matched"], found["uses"][0]["qualification"],
                          found["uses"][0]["state"]), (1, self.case, "closed_finalized"))
        rows = found["uses"][0]["results"]
        self.assertEqual(sorted(r["gate"] for r in rows), list(GATES3))
        self.assertTrue(all(r["recorded"] and r["outcome"] == "passed" and len(r["evidence"]) == 1
                            for r in rows))
        for near in ("commit:dead", "commit:deadbeef ", "COMMIT:DEADBEEF", "commit:*"):
            with self.subTest(action=near):
                self.assertEqual(self.cli("action", "uses", "--action", near)["result"]
                                 ["matched"], 0)
        self.assertEqual(self.cli("action", "uses", "--action", " ", expect=2)["error"]["code"],
                         "invalid_request")
        self.assertEqual(self.cli("action", "list", expect=2)["error"]["code"],
                         "invalid_request")

    def test_corrupt_case_records_are_an_integrity_failure(self):
        records = [p for p in (self.state / "projections").rglob("*") if p.is_file()]
        self.assertTrue(records)
        for path in records:
            os.chmod(path, 0o600)
            path.write_bytes(b"\xff\xfe garbage")
        for command in ("status", "history", "evidence"):
            with self.subTest(command=command):
                error = self.cli(command, "--qualification", self.case, expect=3)["error"]
                self.assertEqual(error["code"], "integrity_failure")


if __name__ == "__main__":
    unittest.main()
