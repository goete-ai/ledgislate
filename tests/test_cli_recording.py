"""CLI attempts, recording, readiness checks and refresh in real repositories."""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.satisfaction import Decision, decide
from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger, main
from test_cli_workspace import GATES, POLICY
from test_candidate_discovery import GitFixture

WAIVABLE = GATES.replace('"id":"review/diff","required":true',
                         '"id":"review/diff","required":true,"satisfaction":["waiver"]')


class RecordingFixture(GitFixture):
    """A state root, policy and an open case; no tests of its own."""

    def setUp(self):
        super().setUp()
        self.state = self.base / "state"
        self.repo_path = self.repo()
        for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (self.repo_path / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo_path / name).write_text(name)
        self.git(self.repo_path, "add", ".")
        self.cli("init", "--state-root", str(self.state))
        (self.state / "GATES.md").write_text(WAIVABLE)
        (self.state / "ledgislate.toml").write_text(POLICY)
        self.case = self.cli("begin", "--repository", str(self.repo_path), "--profile", "commit",
                             "--request-id", "begin")["result"]["qualification"]
        self.log = self.base / "unit.log"
        self.log.write_text("12 passed\n")
        self.reports = self.base / "reports"
        self.reports.mkdir()
        (self.reports / "junit.xml").write_text("<testsuite/>")

    def cli(self, *argv, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(self.state), "--json"]
                          if argv[0] != "init" else [*argv, "--json"])
        self.assertEqual(status, expect, (argv, out.getvalue(), err.getvalue()))
        return json.loads(out.getvalue() if out.getvalue() else err.getvalue())

    def here(self):
        return ("--repository", str(self.repo_path))

    def check(self, expect):
        return {g["gate"]: (g["satisfied_by"], g["applicability"])
                for g in self.cli("check", *self.here(), expect=expect)["result"]["gates"]}



class Recording(RecordingFixture):
    def test_complete_workflow_with_all_three_evidence_types(self):
        self.assertEqual(self.check(1), {g: ("unsatisfied", "missing") for g in
                                         ("review/diff", "test/integration", "test/unit")})
        done = self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                        "--request-id", "u")["result"]
        self.assertEqual((done["outcome"], done["selected"], len(done["evidence"])),
                         ("passed", True, 1))
        start = self.cli("attempt", "start", *self.here(), "--gate", "test/integration",
                         "--environment", "python=3.14", "--request-id", "s")["result"]
        self.cli("attempt", "finish", *self.here(), "--ticket", start["ticket"], "--outcome",
                 "passed", "--directory", str(self.reports), "--request-id", "f")
        self.cli("done", "--qualification", self.case, "--gate", "review/diff", "--message",
                 "Reviewed the staged diff.", "--request-id", "r")
        result = self.cli("check", *self.here())["result"]
        self.assertTrue(result["ready"])
        self.assertEqual(self.check(0), {g: ("passed", "current") for g in
                                         ("review/diff", "test/integration", "test/unit")})

    def test_failures_are_not_ready_and_malformed_input_is_distinct(self):
        self.cli("record", *self.here(), "--gate", "test/unit", "--outcome", "failed", "--file",
                 str(self.log), "--request-id", "u")
        result = self.cli("check", *self.here(), expect=1)["result"]
        unit = next(g for g in result["gates"] if g["gate"] == "test/unit")
        self.assertEqual((result["ready"], unit["outcome"]), (False, "failed"))
        self.assertIn("outcome:failed", unit["reasons"])
        for argv in (("record", *self.here(), "--gate", "test/unit", "--outcome", "great"),
                     ("done", *self.here(), "--gate", "lint", "--message", "x"),
                     ("done", *self.here(), "--gate", "test/unit", "--file", "relative.log"),
                     ("check",), ("attempt", "pause"),
                     ("check", "--qualification", "qual_" + "0" * 32)):
            with self.subTest(argv=argv):
                error = self.cli(*argv, expect=2)["error"]
                self.assertEqual(error["code"], "invalid_request")

    def test_refresh_makes_results_stale_or_unknown_without_rerunning(self):
        for gate in ("test/unit", "test/integration", "review/diff"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok",
                     "--request-id", gate)
        (self.repo_path / "test" / "integration" / "t.py").write_text("changed")
        self.git(self.repo_path, "add", ".")
        self.cli("refresh", *self.here(), "--request-id", "r1")
        states = self.check(1)
        self.assertEqual((states["test/unit"], states["test/integration"][1]),
                         (("passed", "current"), "stale"))
        cases = FileLedger().load_cases(FileLedger().admit_root(str(self.state)))
        self.assertEqual(len(cases.get(parse_id(self.case, "qualification")).qualification
                             .results), 3)  # Refresh recorded no new results.
        (self.repo_path / "new-config.ini").write_text("x")
        self.git(self.repo_path, "add", ".")
        refreshed = self.cli("refresh", *self.here(), "--request-id", "r2")["result"]
        self.assertEqual(refreshed["unknown_inputs"], ["new-config.ini"])
        self.assertEqual(self.check(1)["test/unit"][1], "unknown")

    def test_incompatible_candidate_evidence_is_refused(self):
        error = self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                         "--import-run", "ci-7", "--import-candidate", "cand_other",
                         "--import-epoch", "0", "--request-id", "i", expect=2)["error"]
        self.assertIn("different candidate or epoch", error["message"])
        self.assertEqual(self.check(1)["test/unit"], ("unsatisfied", "missing"))

    def test_policy_dispositions_are_reported_as_themselves(self):
        ledger = FileLedger()
        root = ledger.admit_root(str(self.state))
        case_id = parse_id(self.case, "qualification")
        policy_id = ledger.load_cases(root).get(case_id).qualification.policy_id
        ledger.transact(root, ledger.new_id("operation"), b'{"waive":1}', lambda book: decide(
            book, case_id, Decision("w", "waiver", "review/diff", 0, policy_id, "later", "agent")))
        for gate in ("test/unit", "test/integration"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok", "--request-id", gate)
        states = self.check(0)
        self.assertEqual(states["review/diff"], ("waived", "missing"))

    def test_exact_retries_return_the_original_result(self):
        first = self.cli("done", *self.here(), "--gate", "test/unit", "--message", "ok",
                         "--request-id", "same")["result"]
        again = self.cli("done", *self.here(), "--gate", "test/unit", "--message", "ok",
                         "--request-id", "same")["result"]
        self.assertEqual(first["result"], again["result"])
        cases = FileLedger().load_cases(FileLedger().admit_root(str(self.state)))
        self.assertEqual(len(cases.get(parse_id(self.case, "qualification")).qualification
                             .results), 1)


if __name__ == "__main__":
    unittest.main()
