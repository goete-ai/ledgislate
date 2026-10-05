"""G07.1 integration: manual resets and stale-result barriers through real processes."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests")]

from gate_processes import GATES3, Processes


class ResetGate(Processes):
    def setUp(self):
        super().setUp()
        self.log = self.base / "unit.log"
        self.log.write_text("12 passed\n")
        self.repo_path = self.repo()
        for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (self.repo_path / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo_path / name).write_text(name)
        self.git(self.repo_path, "add", ".")
        self.here = ("--repository", str(self.repo_path))
        self.case = self.run_cli("begin", *self.here, "--profile", "commit", "--request-id",
                                 "b", expect=0)["result"]["qualification"]
        self.pass_all(*self.here)

    def gates(self, expect=None):
        status = self.run_cli("status", *self.here, expect=expect)["result"]
        return {g["gate"]: (g["epoch"], g["applicability"], g["ready"]) for g in status["gates"]}

    def test_cli_and_bulk_resets_with_late_results(self):
        # Some: one gate, previewed then applied; history keeps the old pass.
        dry = self.run_cli("reset", *self.here, "--gate", "test/unit", "--reason", "flaky",
                           "--dry-run", expect=0)["result"]
        self.assertEqual(dry["targets"], [{"gate": "test/unit", "old_epoch": 0, "new_epoch": 1}])
        self.assertEqual(self.gates()["test/unit"], (0, "current", True))
        self.run_cli("reset", *self.here, "--gate", "test/unit", "--reason", "flaky",
                     "--expect-revision", str(dry["expected_revision"]), "--expect-policy",
                     dry["expected_policy"], "--request-id", "r1", expect=0)
        gates = self.gates()
        self.assertEqual((gates["test/unit"], gates["test/integration"]),
                         ((1, "missing", False), (0, "current", True)))
        history = self.run_cli("history", *self.here, "--gate", "test/unit", "--kind",
                               "result", expect=0)["result"]["events"]
        self.assertEqual([e["clearance"] for e in history], ["historical"])

        # A ticket started before an all-gate reset can only produce a late result.
        ticket = self.run_cli("attempt", "start", *self.here, "--gate", "test/integration",
                              "--request-id", "t", expect=0)["result"]["ticket"]
        dry = self.run_cli("reset", *self.here, "--all", "--reason", "new runner",
                           "--dry-run", expect=0)["result"]
        self.assertEqual({t["gate"]: (t["old_epoch"], t["new_epoch"]) for t in dry["targets"]},
                         {"review/diff": (0, 1), "test/integration": (0, 1),
                          "test/unit": (1, 2)})
        self.run_cli("reset", *self.here, "--all", "--reason", "new runner",
                     "--expect-revision", str(dry["expected_revision"]), "--expect-policy",
                     dry["expected_policy"], "--request-id", "r-all", expect=0)
        late = self.run_cli("attempt", "finish", *self.here, "--ticket", ticket, "--outcome",
                            "passed", "--file", str(self.log), "--request-id", "late",
                            expect=0)["result"]
        # The late pass is recorded for its own epoch, never selected for the new one.
        self.assertEqual((late["epoch"], late["selected"]), (0, False))
        self.assertEqual(self.gates()["test/integration"], (1, "missing", False))
        recorded = self.run_cli("history", *self.here, "--gate", "test/integration", "--kind",
                                "result", expect=0)["result"]["events"]
        self.assertEqual([e["clearance"] for e in recorded], ["historical", "historical"])

        # Bulk: the JSON protocol resets and requalifies exactly, atomically.
        snapshot = self.run_cli("status", *self.here, expect=0)["result"]
        staged = self.run_cli("stage", "--file", str(self.log), expect=0)["result"]["staged"]
        request = {"schema": 1, "request_id": "bulk",
                   "expected": {self.case: snapshot["revision"]},
                   "operations": [
                       {"op": "reset", "qualification": self.case, "gates": ["review/diff"],
                        "reason": "fresh review", "expected_epochs": {"review/diff": 1}}]
                   + [{"op": "record", "qualification": self.case, "gate": gate,
                       "outcome": "passed",
                       "evidence": [{"capture": staged[0]["capture"], "kind": "file"}]}
                      for gate in GATES3]}
        path = self.base / "bulk.json"
        path.write_text(json.dumps(request))
        preview = self.run_cli("apply", "--request", str(path), "--preview", expect=0)["result"]
        self.assertEqual(preview["effects"][0]["facts"], [["review/diff", "1->2"]])
        self.assertEqual(preview["readiness"][0]["ready"], True)
        applied = self.run_cli("apply", "--request", str(path), "--expected-preview",
                               preview["fingerprint"], expect=0)["result"]
        self.assertEqual(applied["state"], "published")
        self.assertEqual(self.gates(), {"review/diff": (2, "current", True),
                                        "test/integration": (1, "current", True),
                                        "test/unit": (2, "current", True)})
        self.assertEqual(self.run_cli("apply", "--request", str(path), expect=0)["result"]
                         ["state"], "replayed")

    def test_input_staleness_is_not_a_reset(self):
        (self.repo_path / "test" / "integration" / "t.py").write_text("edited")
        self.git(self.repo_path, "add", ".")
        impact = {g["gate"]: g for g in self.run_cli("impact", *self.here, expect=0)
                  ["result"]["gates"]}
        self.assertEqual((impact["test/unit"]["decision"], impact["test/integration"]["decision"]),
                         ("retained", "stale"))
        self.run_cli("refresh", *self.here, "--request-id", "rf", expect=0)
        gates = self.gates()
        # Staleness keeps every epoch; only an explicit reset advances one.
        self.assertEqual((gates["test/integration"], gates["test/unit"]),
                         ((0, "stale", False), (0, "current", True)))
        resets = self.run_cli("history", *self.here, "--kind", "reset", expect=0)["result"]
        self.assertEqual(resets["matched"], 0)

    def test_competing_action_observation(self):
        self.run_cli("action", "prepare", *self.here, "--action", "c-1", "--request-id", "p",
                     expect=0)
        self.git(self.repo_path, "commit", "--quiet", "-m", "the action")
        commit = self.git(self.repo_path, "rev-parse", "HEAD")
        self.run_cli("reset", *self.here, "--gate", "test/unit", "--reason", "competing",
                     "--request-id", "r", expect=0)
        observed = self.run_cli("action", "observe", *self.here, "--action", "c-1",
                                "--commit", commit, expect=0)["result"]
        self.assertEqual(observed["state"], "observed-unqualified")
        self.assertIn("reset", observed["reasons"])
        self.assertEqual(self.run_cli("action", "finalize", *self.here, "--action", "c-1",
                                      expect=2)["error"]["code"], "not_ready")
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), commit)


if __name__ == "__main__":
    unittest.main()
