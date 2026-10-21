"""CLI reset previews and application, impact explanations and rule tests."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import parse_id
from ledgislate.domain.resets import apply_reset, preview_reset
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture

GATES3 = ("review/diff", "test/integration", "test/unit")


class Analysis(RecordingFixture):
    def passed_all(self):
        for gate in GATES3:
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok", "--request-id", gate)

    def book(self):
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(self.state)))

    def test_unit_integration_example_through_impact_and_check(self):
        self.passed_all()
        (self.repo_path / "test" / "integration" / "t.py").write_text("changed")
        self.git(self.repo_path, "add", ".")
        rows = {r["gate"]: r for r in self.cli("impact", *self.here())["result"]["gates"]}
        self.assertEqual(rows["test/unit"]["decision"], "retained")
        self.assertIn("none of its declared inputs changed", rows["test/unit"]["explanation"])
        self.assertEqual(rows["test/integration"]["changed_inputs"],
                         ["path:test/integration/t.py"])
        self.assertEqual(len(self.book().get(parse_id(self.case, "qualification")).candidates), 1)

    def test_reset_explanations_distinguish_reset_from_changed_inputs(self):
        self.passed_all()
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "wrong image",
                 "--request-id", "x1")
        (self.repo_path / "test" / "integration" / "t.py").write_text("changed")
        self.git(self.repo_path, "add", ".")
        self.cli("refresh", *self.here(), "--request-id", "r1")
        states = self.check(1)
        self.assertEqual(states["test/unit"], ("unsatisfied", "missing"))
        self.assertEqual(states["test/integration"][1], "stale")
        self.assertEqual(states["review/diff"][1], "stale")

    def test_dry_run_and_all_gate_reset_with_expected_revisions(self):
        self.passed_all()
        preview = self.cli("reset", *self.here(), "--all", "--reason", "requalify",
                           "--dry-run")["result"]
        self.assertFalse(preview["applied"])
        self.assertEqual([t["gate"] for t in preview["targets"]], list(GATES3))
        self.assertEqual(self.check(0)["test/unit"], ("passed", "current"))  # Nothing changed.
        applied = self.cli("reset", *self.here(), "--all", "--reason", "requalify",
                           "--expect-revision", str(preview["expected_revision"]),
                           "--expect-policy", preview["expected_policy"],
                           "--request-id", "all-1")["result"]
        self.assertTrue(applied["applied"])
        epochs = {g.id: g.epoch for g in self.book().get(
            parse_id(self.case, "qualification")).qualification.gates}
        self.assertEqual(epochs, {g: 1 for g in GATES3})
        again = self.cli("reset", *self.here(), "--all", "--reason", "requalify",
                         "--expect-revision", str(preview["expected_revision"]),
                         "--expect-policy", preview["expected_policy"],
                         "--request-id", "all-1")["result"]
        self.assertEqual(again["request_id"], "all-1")
        epochs = {g.id: g.epoch for g in self.book().get(
            parse_id(self.case, "qualification")).qualification.gates}
        self.assertEqual(epochs, {g: 1 for g in GATES3})

    def test_stale_all_preview_conflicts_instead_of_including_new_work(self):
        preview = self.cli("reset", *self.here(), "--all", "--reason", "r", "--dry-run")["result"]
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "ok",
                 "--request-id", "late")
        error = self.cli("reset", *self.here(), "--all", "--reason", "r", "--expect-revision",
                         str(preview["expected_revision"]), "--expect-policy",
                         preview["expected_policy"], "--request-id", "stale", expect=2)["error"]
        self.assertEqual(error["code"], "conflict")
        self.assertIn("preview again", error["message"])
        self.assertEqual(self.check(1)["test/unit"], ("passed", "current"))

    def test_pending_gate_reset_and_invalid_requests(self):
        result = self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "fresh",
                          "--request-id", "p1")["result"]
        self.assertEqual(result["targets"], [{"gate": "test/unit", "old_epoch": 0, "new_epoch": 1}])
        for argv in (("--reason", "x"), ("--all", "--gate", "test/unit", "--reason", "x"),
                     ("--gate", "lint", "--reason", "x"), ("--gate", "test/unit"),
                     ("--gate", "test/unit", "--reason", "x", "--expect-revision", "1")):
            with self.subTest(argv=argv):
                self.assertEqual(self.cli("reset", *self.here(), *argv, expect=2)["error"]["code"],
                                 "invalid_request")

    def test_cli_and_api_reset_semantics_agree(self):
        self.passed_all()
        case_id = parse_id(self.case, "qualification")
        before = self.book()
        expected = apply_reset(before, case_id, preview_reset(
            before, case_id, ("test/integration",), reason="api"), reason="api", request_id="api")
        self.cli("reset", *self.here(), "--gate", "test/integration", "--reason", "api",
                 "--request-id", "api")
        actual = self.book().get(case_id)
        self.assertEqual(actual.qualification, expected.get(case_id).qualification)

    def test_rule_tests(self):
        cases = self.base / "rules.json"
        same = {"src/app.py": {"identity": "sha1:" + "a" * 40},
                "test/unit/t.py": {"identity": "sha1:" + "b" * 40},
                "test/integration/t.py": {"identity": "sha1:" + "c" * 40}}
        edited = dict(same, **{"test/integration/t.py": {"identity": "sha1:" + "d" * 40}})
        document = {"gates": {"unit": {"sets": ["source", "shared", "unit"]},
                              "integration": {"sets": ["source", "shared", "integration"]}},
                    "cases": [{"name": "integration edit", "before": same, "after": edited,
                               "expected": {"unit": "unaffected", "integration": "affected"}}]}
        cases.write_text(json.dumps(document))
        self.assertEqual(self.cli("rules", "test", "--cases", str(cases))["result"],
                         {"cases": 1, "failed": [], "exclusions": []})
        document["cases"][0]["expected"]["unit"] = "affected"
        cases.write_text(json.dumps(document))
        failed = self.cli("rules", "test", "--cases", str(cases), expect=1)["result"]["failed"]
        self.assertEqual(failed, [{"case": "integration edit",
                                   "mismatches": ["unit: expected affected, got unaffected"]}])
        cases.write_text("not json")
        self.assertEqual(self.cli("rules", "test", "--cases", str(cases), expect=2)
                         ["error"]["code"], "invalid_request")



if __name__ == "__main__":
    unittest.main()
