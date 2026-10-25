"""Development runs and historical imports in reclaimable cases (27.06)."""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import parse_id
from ledgislate.domain.retention import DAY
from ledgislate.wiring import FileLedger, main
from test_git_commit_wrapper import RUNTIME
from test_retention_gate import killed_at

GATES = """# Run evidence

## Profile run — Retain one development run's evidence

<!-- profile: {"id":"run","action":"evidence.retain","gates":["run/summary","run/captures"]} -->

- [ ] **run/summary — Summarize the run**

<!-- gate: {"id":"run/summary","required":true,"inputs":{"mode":"candidate"},"evidence":{"accept":["message","file"]},"retention":"summary"} -->

What ran and its outcome.

- [ ] **run/captures — Keep the bulky output**

<!-- gate: {"id":"run/captures","required":false,"inputs":{"mode":"candidate"},"evidence":{"accept":["file","directory"]},"retention":"bulky"} -->

Reports and traces.
"""
CONFIG = """schema = 1
[retention]
clock = "utc"
age_origin = "closed-use"
max_bytes = {limit}
[retention.classes.summary]
stages = [{{after_days = 30, operation = "lossless-pack"}}]
[retention.classes.bulky]
stages = [{{after_days = 7, operation = "lossless-pack"}},
          {{after_days = 60, operation = "delete-payloads"}}]
[retention.classes.failing]
stages = [{{after_days = 30, operation = "lossless-pack"}},
          {{after_days = 365, operation = "delete-payloads"}}]
"""


class RunFixture(unittest.TestCase):
    """A state root with the run profile, classes and budget; no tests of its own."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="ledgislate runs "))
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.state = self.base / "state"
        self.cli("init", expect=0)
        (self.state / "GATES.md").write_text(GATES)
        self.configure(10**9)
        self.files = {}

    def configure(self, limit):
        (self.state / "ledgislate.toml").write_text(CONFIG.format(limit=limit))

    def cli(self, *argv, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(self.state), "--json"])
        self.assertEqual(status, expect, (argv, out.getvalue(), err.getvalue()))
        value = json.loads(out.getvalue() or err.getvalue())
        return value["result"] if value.get("result") is not None else value.get("error")

    def write(self, name, text):
        path = self.base / name
        path.write_text(text)
        return str(path)

    def identity(self, name, facts):
        folder = Path(tempfile.mkdtemp(prefix="identity ", dir=self.base))
        (folder / "identity.json").write_text(json.dumps(facts, sort_keys=True))
        return ("--path", str(folder), "--include", "identity.json")

    def begin(self, context, name=None, run="1", **facts):
        return self.cli("begin", "--profile", "run", "--context", context,
                        *self.identity(name or context, facts or {"run": f"{context}:{run}"}),
                        "--request-id", f"{context}:{run}:begin")["qualification"]

    def record(self, case, gate, outcome, *evidence, request, expect=0):
        return self.cli("record", "--qualification", case, "--gate", gate, "--outcome", outcome,
                        *evidence, "--request-id", request, expect=expect)

    def close(self, case, *extra, request=None, expect=0):
        return self.cli("close", "--qualification", case, "--reason", "run complete", *extra,
                        "--request-id", request or f"{case}:close", expect=expect)

    def plan(self, at):
        result = self.cli("maintenance", "plan", "--at", str(at))
        path = self.base / f"plan-{at}.json"
        path.write_text(json.dumps(result))
        return result, path

    def holds(self, at):
        return {c: row for row in self.cli("retention", "holds", "--at", str(at))["objects"]
                for c in row["attachments"]}

    def availability(self, capture):
        """Availability as inspection reports it (any case citing the capture)."""
        engine = FileLedger()
        return engine.inspect_evidence(engine.admit_root(str(self.state)),
                                       (capture,))[capture]["availability"]

    def staged(self):
        return sorted(p.name for p in (self.state / "staging").glob("*.json"))

    def run_case(self, context="none:task-01", outcome="passed", run="1"):
        case = self.begin(context, run=run)
        summary = self.record(case, "run/summary", outcome, "--message", f"make check: {outcome}",
                              request=f"{context}:{run}:summary")["evidence"]
        trace = self.record(case, "run/captures", outcome, "--file",
                            self.write(f"trace {context} {run}.json",
                                       '{"trace": ' + "1," * 3000 + "1}"),
                            request=f"{context}:{run}:trace")["evidence"]
        return case, summary, trace


class RunEvidence(RunFixture):
    def test_a_run_is_recorded_closed_and_ages_by_gate_class(self):
        case, summary, trace = self.run_case()
        closed = self.close(case)
        self.assertEqual((closed["state"], closed["unresolved"]), ("abandoned", []))
        at = closed["closed_at"]
        rows = self.holds(at + DAY)
        self.assertEqual((rows[summary[0]]["classes"], rows[trace[0]]["classes"]),
                         (["summary"], ["bulky"]))
        self.assertEqual((rows[summary[0]]["holds"], rows[trace[0]]["age_seconds"]), ([], DAY))
        plan, path = self.plan(at + 61 * DAY)
        self.assertEqual(plan["delete"], trace)
        self.assertIn(rows[summary[0]]["object"], plan["pack"])
        self.cli("maintenance", "apply", "--plan", str(path))
        self.assertEqual((self.availability(trace[0]), self.availability(summary[0])),
                         ("deleted_by_policy", "owned_original"))
        # The same close replays; a second close of the closed case conflicts.
        self.assertEqual(self.close(case)["closed_at"], at)
        self.assertEqual(self.close(case, request="again", expect=2)["code"], "conflict")
        history = self.cli("history", "--qualification", case, "--kind", "closure")["events"]
        self.assertEqual(dict(map(tuple, history[0]["facts"]))["closed_at"], str(at))

    def test_a_historical_import_is_imported_and_reclaimable(self):
        case = self.begin("none:import-01", original="ci-777 at 0a1b2c")
        captured = self.record(case, "run/summary", "not_run", "--file",
                               self.write("old report.json", '{"historical": true}'),
                               "--import-run", "ci-777", "--import-candidate", "0a1b2c",
                               "--actor", "importer", request="import-01")["evidence"]
        events = self.cli("history", "--qualification", case, "--kind", "result")["events"]
        self.assertEqual(dict(map(tuple, events[0]["facts"]))["provenance"], "imported_report")
        at = self.close(case)["closed_at"]
        self.assertEqual(self.holds(at)[captured[0]]["classes"], ["failing"])
        self.assertEqual(self.plan(at + 300 * DAY)[0]["delete"], [])
        plan, path = self.plan(at + 366 * DAY)
        self.assertEqual(plan["delete"], captured)
        self.cli("maintenance", "apply", "--plan", str(path))
        self.assertEqual(self.availability(captured[0]), "deleted_by_policy")

    def test_active_pinned_and_shared_evidence_stay_protected(self):
        shared = self.write("shared.json", '{"shared": "' + "x" * 2000 + '"}')
        imported = self.begin("none:import-02")
        unique = self.record(imported, "run/captures", "passed", "--file",
                             self.write("unique.json", "u" * 3000), request="i2-unique")["evidence"]
        common = self.record(imported, "run/captures", "passed", "--file", shared,
                             request="i2-shared")["evidence"]
        pinned = self.record(imported, "run/summary", "passed", "--message", "p" * 2000,
                             request="i2-pinned")["evidence"]
        self.cli("retention", "pin", "--capture", pinned[0], "--reason", "baseline")
        at = self.close(imported)["closed_at"]
        active = self.begin("none:task-02")  # Open: holds its evidence, shared bytes too.
        live = self.record(active, "run/captures", "passed", "--file", shared,
                           request="t2-shared")["evidence"]
        self.configure(1)
        plan, path = self.plan(at + 400 * DAY)
        self.assertEqual(plan["delete"], unique)
        budget = plan["budget"]
        self.assertEqual(budget["status"], "shortfall")
        reasons = " ".join(r["reason"] for r in budget["remaining"])
        self.assertIn(f"open_case:{active}", reasons)
        self.assertIn("pin:baseline", reasons)
        self.cli("maintenance", "apply", "--plan", str(path))
        self.assertEqual([self.availability(c) for c in unique + common + pinned + live],
                         ["deleted_by_policy", "owned_original", "owned_original",
                          "owned_original"])

    def test_unresolved_failures_hold_until_a_passing_successor(self):
        first, summary, _ = self.run_case("none:task-03", outcome="failed")
        closed = self.close(first)
        self.assertEqual(closed["unresolved"], ["run/summary"])
        far = closed["closed_at"] + 400 * DAY
        self.assertEqual(self.holds(far)[summary[0]]["holds"], [f"unresolved_failure:{first}"])
        second, _, _ = self.run_case("none:task-03", run="2")
        self.close(second)
        self.assertEqual(self.holds(far)[summary[0]]["holds"], [])
        # Or the failure is accepted explicitly, by name.
        third, other, _ = self.run_case("none:task-04", outcome="failed")
        self.assertIn("run/captures", self.close(third, "--accept-failure", "run/captures",
                                                 request="bad", expect=2)["message"])
        accepted = self.close(third, "--accept-failure", "run/summary")
        self.assertEqual((accepted["unresolved"], accepted["failure_accepted"]),
                         ([], ["run/summary"]))
        self.assertEqual(self.holds(far)[other[0]]["holds"], [])

    def test_retries_reuse_their_captures(self):
        case = self.begin("none:task-05")
        report = self.write("report.json", '{"n": 1}')
        first = self.record(case, "run/captures", "passed", "--file", report, request="r5")
        before = self.staged()
        again = self.record(case, "run/captures", "passed", "--file", report, request="r5")
        self.assertEqual((again["evidence"], again["result"]), (first["evidence"], first["result"]))
        self.assertEqual(self.staged(), before)
        Path(report).write_text('{"n": 2}')
        refused = self.record(case, "run/captures", "passed", "--file", report, request="r5",
                              expect=2)
        self.assertEqual(refused["code"], "conflict")
        self.assertEqual(self.staged(), before)
        staged = [r["capture"] for r in self.cli("stage", "--file", report, "--request-id",
                                                  "s5")["staged"]]
        self.assertEqual([r["capture"] for r in self.cli("stage", "--file", report,
                                                          "--request-id", "s5")["staged"]],
                         staged)

    def test_process_death_during_an_import_then_retry(self):
        case = self.begin("none:import-06")
        report = self.write("history.json", '{"historical": 6}')
        argv = ["record", "--qualification", case, "--gate", "run/summary", "--outcome",
                "not_run", "--file", report, "--import-run", "ci-6", "--request-id", "import-06",
                "--state-root", str(self.state), "--json"]
        died = subprocess.run([sys.executable, "-B", "-c",
                               killed_at("ledgislate.cli.commands", "record_result"), *argv],
                              capture_output=True, text=True, timeout=120,
                              env={**os.environ, "PYTHONPATH": RUNTIME})
        self.assertEqual(died.returncode, 9, died.stderr)
        staged = self.staged()  # The capture was kept; nothing was published.
        self.assertEqual(self.cli("status", "--qualification", case)["gates"][1]["outcome"],
                         None)
        retried = self.record(case, "run/summary", "not_run", "--file", report,
                              "--import-run", "ci-6", request="import-06")
        self.assertEqual(self.staged(), staged)
        self.assertEqual(retried["evidence"], [p[:-5] for p in staged
                                               if p[:-5] in retried["evidence"]])
        engine = FileLedger()
        stored = engine.load_cases(engine.admit_root(str(self.state))).get(
            parse_id(case, "qualification"))
        self.assertEqual(len(stored.qualification.results), 1)

    def test_a_retention_class_change_is_presentation_only(self):
        case, _, _ = self.run_case("none:task-07")
        (self.state / "GATES.md").write_text(GATES.replace('"retention":"bulky"',
                                                           '"retention":"summary"'))
        dry = self.cli("policy", "refresh", "--qualification", case, "--reason", "keep traces",
                       "--dry-run")
        self.assertEqual(dry["change"]["kind"], "presentation")
        self.cli("policy", "refresh", "--qualification", case, "--reason", "keep traces",
                 "--expect-revision", str(dry["expected_revision"]), "--expect-policy",
                 dry["expected_policy"], "--request-id", "refresh-07")
        gates = {g["gate"]: g["applicability"]
                 for g in self.cli("status", "--qualification", case)["gates"]}
        self.assertEqual(gates, {"run/summary": "current", "run/captures": "current"})

    def test_the_python_api_closes_a_case(self):
        from ledgislate.api.v1 import Ledger
        case, _, _ = self.run_case("none:task-08")
        handle = Ledger.open(str(self.state)).qualification(case)
        receipt = json.loads(handle.close(reason="api run complete", request_id="api-close").json)
        self.assertEqual((receipt["state"], receipt["reason"]), ("abandoned", "api run complete"))
        again = json.loads(handle.close(reason="api run complete", request_id="api-close").json)
        self.assertEqual(again["closed_at"], receipt["closed_at"])


if __name__ == "__main__":
    unittest.main()
