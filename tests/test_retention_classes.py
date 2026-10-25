"""Every retention class a capture carries is kept and applied least lossy first (28.03)."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.retention import DAY
from test_run_evidence import GATES, RunFixture

# A third gate with no declared class records under `default`, which deletes.
DEFAULT_GATE = """
- [ ] **run/other — Other evidence**

<!-- gate: {"id":"run/other","required":false,"inputs":{"mode":"candidate"},"evidence":{"accept":["file","message"]}} -->

Anything else.
"""
CONFIG = """schema = 1
[retention]
clock = "utc"
age_origin = "closed-use"
max_bytes = {limit}
[[retention.stages]]
after_days = 1
operation = "delete-payloads"
[retention.classes.summary]
stages = [{{after_days = 30, operation = "lossless-pack"}}]
[retention.classes.bulky]
stages = [{{after_days = 7, operation = "lossless-pack"}},
          {{after_days = 60, operation = "delete-payloads"}}]
[retention.classes.failing]
stages = [{{after_days = 30, operation = "lossless-pack"}},
          {{after_days = 365, operation = "delete-payloads"}}]
"""


class Classes(RunFixture):
    def setUp(self):
        super().setUp()
        (self.state / "GATES.md").write_text(
            GATES.replace('"gates":["run/summary","run/captures"]',
                          '"gates":["run/summary","run/captures","run/other"]') + DEFAULT_GATE)
        self.configure(10**9)

    def configure(self, limit):
        (self.state / "ledgislate.toml").write_text(CONFIG.format(limit=limit))

    def staged(self, name, text):
        return self.cli("stage", "--file", self.write(name, text), "--request-id",
                        f"stage-{name}")["staged"][0]["capture"]

    def cite(self, case, capture, *gates, outcomes=None, request):
        """Record one capture, unchanged, as the evidence of several gates' results."""
        revision = self.cli("status", "--qualification", case)["revision"]
        operations = [{"op": "record", "qualification": case, "gate": gate,
                       "outcome": (outcomes or {}).get(gate, "passed"),
                       "evidence": [{"capture": capture, "kind": "file"}]} for gate in gates]
        path = self.base / f"{request}.json"
        path.write_text(json.dumps({"schema": 1, "request_id": request,
                                    "expected": {case: revision}, "operations": operations}))
        self.cli("apply", "--request", str(path))

    def classes(self, capture, at):
        return self.holds(at)[capture]["classes"]

    def test_a_capture_cited_by_a_non_deleting_and_a_deleting_gate_in_one_case(self):
        case = self.begin("none:task-shared")
        capture = self.staged("shared.json", '{"shared": true}')
        self.cite(case, capture, "run/summary", "run/other", request="shared")
        at = self.close(case)["closed_at"]
        far = at + 400 * DAY
        self.assertEqual(self.classes(capture, far), ["default", "summary"])
        plan, path = self.plan(far)
        self.assertNotIn(capture, plan["delete"])  # `summary` never deletes.
        self.cli("maintenance", "apply", "--plan", str(path))
        self.assertEqual(self.availability(capture), "owned_original")
        # With only the deleting gate it would have gone.
        alone = self.begin("none:task-alone")
        lone = self.staged("alone.json", '{"alone": true}')
        self.cite(alone, lone, "run/other", request="alone")
        self.close(alone)
        self.assertIn(lone, self.plan(far)[0]["delete"])

    def test_the_same_capture_cited_in_two_cases(self):
        capture = self.staged("across.json", '{"across": true}')
        first = self.begin("none:task-first")
        self.cite(first, capture, "run/summary", request="first")
        second = self.begin("none:task-second")
        self.cite(second, capture, "run/other", request="second")
        at = max(self.close(first)["closed_at"], self.close(second)["closed_at"])
        far = at + 400 * DAY
        self.assertEqual(self.classes(capture, far), ["default", "summary"])
        self.assertNotIn(capture, self.plan(far)[0]["delete"])

    def test_a_failing_and_a_passing_citation(self):
        case = self.begin("none:task-mixed")
        capture = self.staged("mixed.json", '{"mixed": true}')
        self.cite(case, capture, "run/captures", "run/other",
                  outcomes={"run/other": "failed"}, request="mixed")
        at = self.close(case)["closed_at"]
        self.assertEqual(self.classes(capture, at), ["bulky", "failing"])
        # At 100 days `bulky` would delete; `failing` only packs until 365 days.
        plan, _ = self.plan(at + 100 * DAY)
        self.assertNotIn(capture, plan["delete"])
        self.assertIn(capture, self.plan(at + 366 * DAY)[0]["delete"])

    def test_a_budget_cannot_override_the_least_lossy_class(self):
        case = self.begin("none:task-budget")
        capture = self.staged("budget.json", '{"budget": true}' + " " * 4000)
        self.cite(case, capture, "run/summary", "run/other", request="budget")
        at = self.close(case)["closed_at"]
        self.configure(1)
        plan, path = self.plan(at + 400 * DAY)
        self.assertNotIn(capture, plan["delete"])
        self.assertEqual(plan["budget"]["status"], "shortfall")
        self.cli("maintenance", "apply", "--plan", str(path))
        self.assertEqual(self.availability(capture), "owned_original")


if __name__ == "__main__":
    unittest.main()
