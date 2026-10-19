"""G19.1: the release-acceptance sequence, as one story through the public boundary.

One repository and one state root carry every promised local behaviour, in
order. Each step is a real `ledgislate` process (the installed build when the
gate runs from a wheel) or a script that imports only `ledgislate.api.v1`:

1. qualification and invalidation: message, file and directory evidence; an
   integration-only edit retains unit (impact, then refresh); a reset whose
   late result stays historical; requalification to ready;
2. scripting: a whole batch through the public Python API and the JSON CLI
   agrees on its preview fingerprint and replays exactly;
3. Git and lineage: a wrapped commit finalized once; hooks installed; an
   amend prepared, made by plain Git, finalized by `post-commit`, with
   lineage recorded and the original receipt unchanged;
4. evidence and maintenance: `maintenance apply` deletes payloads of the
   finalized cases, history keeps every result, `verify --payloads` passes,
   and a backup restored to a new root verifies too.

Every step's outcome is retained as JSON in `LEDGISLATE_TRACE_DIR` when set.
The members' modules (19.01-19.05) run beside this one.
"""

import json
import os
from pathlib import Path
import sys
import textwrap
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_end_to_end_workflows import DAY, GATES, WorkflowFixture

TRACE_DIR = os.environ.get("LEDGISLATE_TRACE_DIR")


class AcceptanceSequence(WorkflowFixture):
    def record(self, step, value):
        self.steps.append({"step": step, **value})

    def here(self):
        return ("--repository", str(self.repo))

    def gates_of(self, *argv, expect=(0, 1)):
        return self.gates(self.cli("check", *argv, expect=expect)["result"])

    def test_the_whole_sequence(self):
        self.steps = []
        self.init()
        here = self.here()
        case = self.cli("begin", *here, "--profile", "commit",
                        "--request-id", "begin")["result"]["qualification"]

        # 1. Qualification, invalidation and reset.
        evidence = {"test/unit": ("--file", str(self.examples / "example-evidence/unit.json")),
                    "test/integration": ("--directory",
                                         str(self.examples / "example-evidence/integration")),
                    "review/diff": ("--message", "Reviewed the exact staged diff")}
        for gate, option in evidence.items():
            self.cli("done", *here, "--gate", gate, *option, "--request-id", f"first-{gate}")
        self.assertEqual(set(self.gates_of(*here, expect=0).values()), {("passed", "current")})
        (self.repo / "test/integration/test_sync.py").write_text("integration only\n")
        self.git(self.repo, "add", "test/integration/test_sync.py")
        impact = {g["gate"]: g["decision"]
                  for g in self.cli("impact", *here)["result"]["gates"]}
        self.assertEqual(impact["test/unit"], "retained")
        self.cli("refresh", *here, "--request-id", "refresh")
        after = self.gates_of(*here, expect=1)
        self.assertEqual((after["test/unit"], after["test/integration"][1]),
                         (("passed", "current"), "stale"))
        ticket = self.cli("attempt", "start", *here, "--gate", "test/unit",
                          "--request-id", "old-run")["result"]["ticket"]
        self.cli("reset", *here, "--gate", "test/unit", "--reason", "runner was wrong",
                 "--request-id", "reset")
        self.cli("attempt", "finish", *here, "--ticket", ticket, "--outcome", "passed",
                 "--message", "late", "--request-id", "late")
        self.assertEqual(self.gates_of(*here, expect=1)["test/unit"], ("unsatisfied", "missing"))
        self.record("qualify-invalidate-reset", {"impact": impact, "case": case})

        # 2. Scripting: the public API and the JSON CLI are one request.
        request = self.work / "request.json"
        request.write_text(json.dumps(self.script(textwrap.dedent(f'''
            import json, sys
            from ledgislate.api import v1
            ledger = v1.Ledger.open(sys.argv[1])
            q = ledger.qualification({case!r})
            batch = ledger.batch(request_id="requalify",
                                 expected={{q.snapshot().id: q.snapshot().revision}})
            for gate in {list(GATES)!r}:
                if q.snapshot().gate(gate).applicability != "current":
                    batch.record(qualification={case!r}, gate=gate, outcome="passed",
                                 messages=["requalified " + gate])
            print(json.dumps(batch.request()))
        '''), str(self.state))))
        preview = self.cli("apply", "--request", str(request), "--preview")["result"]
        applied = self.cli("apply", "--request", str(request), "--expected-preview",
                           preview["fingerprint"])["result"]
        replay = self.script(textwrap.dedent('''
            import json, sys
            from ledgislate.api import v1
            ledger = v1.Ledger.open(sys.argv[1])
            body = json.loads(open(sys.argv[2]).read())
            batch = ledger.batch(request_id=body["request_id"], expected=body["expected"])
            for op in body["operations"]:
                batch.record(qualification=op["qualification"], gate=op["gate"],
                             outcome=op["outcome"],
                             messages=[e["message"] for e in op["evidence"]])
            receipt = batch.apply()
            print(json.dumps({"state": receipt.state, "fingerprint": receipt.fingerprint}))
        '''), str(self.state), str(request))
        self.assertEqual((applied["state"], replay["state"]), ("published", "replayed"))
        self.assertEqual(replay["fingerprint"], preview["fingerprint"])
        self.assertEqual(set(self.gates_of(*here, expect=0).values()), {("passed", "current")})
        self.record("scripting", {"fingerprint": preview["fingerprint"]})

        # 3. Git and lineage.
        committed = self.cli("git", "commit", *here, "--request-id", "commit", "--", "-m",
                             "Implement the change")["result"]
        self.assertEqual(committed["ledger_outcome"], "finalized")
        original = self.cli("history", "--qualification", case)["result"]["events"]
        self.cli("hooks", "install", *here, "--scope", "common", "--hook", "pre-commit",
                 "--hook", "post-commit", "--hook", "post-rewrite")
        amend = self.cli("begin", *here, "--profile", "commit", "--commit-args",
                         json.dumps(["--amend", "-m", "Implement the change, reworded"]),
                         "--request-id", "begin-amend")["result"]["qualification"]
        for gate in GATES:
            self.cli("done", "--qualification", amend, "--gate", gate, "--message",
                     "amend reviewed", "--request-id", f"amend-{gate}")
        self.cli("action", "prepare", "--qualification", amend, *here, "--action", "reword",
                 "--commit-args", json.dumps(["--amend", "-m", "Implement the change, reworded"]),
                 "--request-id", "prepare-reword")
        import subprocess
        plain = subprocess.run(
            ["git", "commit", "--amend", "-m", "Implement the change, reworded"], cwd=self.repo,
            env={**self.env, "LEDGISLATE_QUALIFICATION": amend, "LEDGISLATE_ACTION": "reword"},
            capture_output=True, text=True, timeout=120)
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertIn("recorded for action reword: finalized", plain.stderr)
        lineage = self.cli("rewrite", "lineage", *here, "--commit",
                           committed["commit"])["result"]
        self.assertIn(committed["commit"], json.dumps(lineage))
        self.assertEqual(self.cli("history", "--qualification", case)["result"]["events"],
                         original)  # The original receipt is unchanged by the rewrite.
        self.record("git-lineage", {"commit": committed["commit"]})

        # 4. Evidence and maintenance.
        later = str(int(time.time()) + 200 * DAY)
        plan = self.cli("maintenance", "plan", "--at", later)["result"]
        self.assertTrue(plan["delete"])
        path = self.work / "plan.json"
        path.write_text(json.dumps(plan))
        applied = self.cli("maintenance", "apply", "--plan", str(path))["result"]
        history = self.cli("history", "--qualification", case)["result"]["events"]
        strip = lambda rows: [{k: v for k, v in e.items() if k != "clearance"}  # noqa: E731
                              for e in rows]
        self.assertEqual(strip(history), strip(original))
        self.assertIn("deleted_by_policy", {e["availability"] for e in self.cli(
            "evidence", "--qualification", case)["result"]["evidence"]})
        self.assertTrue(self.cli("verify", "--payloads")["result"]["ok"])
        backup = self.base / "backup"
        self.cli("backup", "--output", str(backup))
        restored = self.base / "restored"
        self.cli("restore", "--backup", str(backup), state=restored)
        self.assertTrue(self.cli("verify", "--payloads", state=restored)["result"]["ok"])
        self.record("evidence-maintenance", {"deleted": applied["deleted"]})

        if TRACE_DIR:
            Path(TRACE_DIR).mkdir(parents=True, exist_ok=True)
            (Path(TRACE_DIR) / "acceptance-sequence.json").write_text(
                json.dumps(self.steps, indent=1))


if __name__ == "__main__":
    unittest.main()
