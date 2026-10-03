"""Public harness checks using real fresh workers and independently authored cases."""
from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.checks.errors import ProtocolError
from tools.checks.runner import run_suite


class IsolatedRunnerChecks(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ledgislate-runner-regression-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "source"
        (self.root / "tests").mkdir(parents=True)
        artifacts = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
        self.outputs = Path(artifacts) / self.id() if artifacts else Path(self.temporary.name) / "attempts"
        self.outputs.mkdir(parents=True)

    def module(self, body, name="test_sample"):
        (self.root / "tests" / (name + ".py")).write_text(body, encoding="utf-8")
        return name

    def passing(self):
        return self.module("import unittest\nclass Example(unittest.TestCase):\n"
                           "    def test_pass(self): self.assertEqual(2 + 2, 4)\n")

    def run_row(self, module, name="row", **options):
        return run_suite(self.root, ("tests",), (module,), self.outputs / name, **options)

    def test_complete_row_retains_inputs_and_exact_execution(self):
        module = self.passing()
        expected = ("test_sample.Example.test_pass",)
        report = self.run_row(module, expected_ids=expected)
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["tests"]["discovered_ids"], list(expected))
        self.assertEqual(report["tests"]["outcomes"], {expected[0]: "passed"})
        self.assertEqual(report["tests"]["origins"][expected[0]]["path"], "tests/test_sample.py")
        self.assertTrue(report["inputs_unchanged"])
        self.assertTrue(report["tracker_unchanged"])
        self.assertFalse(Path(report["workspace"]["root"]).exists(), "temporary worker tree leaked")
        identity = report["inputs"]["tests/test_sample.py"]
        retained = self.outputs / "row/inputs/objects" / (identity["sha256"] + ".input")
        self.assertEqual(retained.read_bytes(), (self.root / "tests/test_sample.py").read_bytes())
        self.assertTrue((self.outputs / "row/events.jsonl").is_file())
        self.assertTrue((self.outputs / "row/process/stdout.bin").is_file())
        self.assertTrue((self.outputs / "row/process/stderr.bin").is_file())

    def test_no_cases_cannot_pass(self):
        report = self.run_row(self.module("# This module deliberately has no tests.\n"))
        self.assertFalse(report["passed"])
        self.assertEqual(report["tests"]["discovered_ids"], [])

    def test_empty_module_request_has_explicit_zero_test_journal(self):
        self.passing()
        report = run_suite(self.root, ("tests",), (), self.outputs / "empty-selection")
        self.assertFalse(report["passed"])
        self.assertEqual(report["tests"]["discovered_ids"], [])
        self.assertIsNotNone(report["tests"]["header"])
        self.assertIn("zero discovered tests", report["tests"]["protocol_errors"])

    def test_independent_inventory_detects_missing_and_duplicate_cases(self):
        module = self.passing()
        expected = "test_sample.Example.test_pass"
        missing = "test_sample.Example.test_required_but_absent"
        report = self.run_row(module, expected_ids=(expected, missing))
        self.assertFalse(report["passed"])
        self.assertIn(missing, report["tests"]["missing_ids"])
        duplicate = self.run_row(module, "duplicates", expected_ids=(expected, expected))
        self.assertFalse(duplicate["passed"])
        self.assertTrue(duplicate["tests"]["protocol_errors"])

    def test_actual_nonzero_failure_and_skip_are_not_success(self):
        for name, statement, expected in (("failure", "self.fail('intentional assertion failure')", "failed"),
                                          ("skip", "self.skipTest('unavailable required test')", "skipped")):
            with self.subTest(name=name):
                module = self.module("import unittest\nclass Example(unittest.TestCase):\n"
                                     f"    def test_case(self): {statement}\n")
                report = self.run_row(module, name)
                self.assertFalse(report["passed"])
                self.assertEqual(report["tests"]["outcomes"], {"test_sample.Example.test_case": expected})
                self.assertNotEqual(report["process"]["returncode"], 0)

    def test_missing_prerequisite_is_unavailable_with_retained_inputs(self):
        report = self.run_row(self.passing(), prerequisites=("ledgislate-deliberately-missing-prerequisite-0003",))
        self.assertFalse(report["passed"])
        self.assertEqual(report["status"], "unavailable")
        self.assertIn("required executable unavailable", report["unavailable_reason"])
        self.assertTrue((self.outputs / "row/inputs/manifest.json").is_file())
        self.assertEqual(report["tests"]["started_ids"], [])

    def test_sigkill_preserves_discovery_and_unfinished_case(self):
        module = self.module("import os, signal, unittest\nclass Example(unittest.TestCase):\n"
                             "    def test_killed(self): os.kill(os.getpid(), signal.SIGKILL)\n")
        report = self.run_row(module)
        self.assertFalse(report["passed"])
        self.assertEqual(report["status"], "interrupted")
        self.assertEqual(report["process"]["signal"], signal.SIGKILL)
        self.assertEqual(report["tests"]["discovered_ids"], ["test_sample.Example.test_killed"])
        self.assertEqual(report["tests"]["started_ids"], ["test_sample.Example.test_killed"])
        self.assertEqual(report["tests"]["outcomes"], {})
        events = (self.outputs / "row/events.jsonl").read_text()
        self.assertIn('"event": "start"', events)
        self.assertNotIn('"event": "finished"', events)

    def test_timeout_is_interrupted_and_worker_is_reaped(self):
        module = self.module("import os, unittest\nclass Example(unittest.TestCase):\n"
                             "    def test_blocked(self):\n"
                             "        read_fd, write_fd = os.pipe()\n"
                             "        os.read(read_fd, 1)\n")
        report = self.run_row(module, timeout=2.0)
        self.assertFalse(report["passed"])
        self.assertTrue(report["process"]["timed_out"])
        self.assertEqual(report["status"], "interrupted")
        self.assertFalse(Path(report["workspace"]["root"]).exists())

    def test_completed_worker_cannot_hide_a_leaked_registered_helper(self):
        module = self.module(
            "from pathlib import Path\nimport sys, unittest\n"
            "from tools.checks.process import ManagedProcess\n"
            "class Example(unittest.TestCase):\n"
            "    def test_leaks(self):\n"
            "        ManagedProcess((sys.executable,'-I','-S','-B','-c',"
            "'import os; r,w=os.pipe(); os.read(r,1)'),cwd=Path.cwd(),"
            "output_dir=Path.cwd().parent/'leaked-helper')\n")
        report = self.run_row(module)
        self.assertFalse(report["passed"])
        self.assertEqual(report["tests"]["outcomes"], {"test_sample.Example.test_leaks": "passed"})
        self.assertIn("registered subprocesses active", report["controller_error"])
        self.assertTrue(report["process_cleanup"])

    def test_worker_input_mutation_cannot_pass_despite_passing_assertion(self):
        module = self.module("from pathlib import Path\nimport unittest\nclass Example(unittest.TestCase):\n"
                             "    def test_mutates(self):\n"
                             "        Path(__file__).with_name('unexpected.py').write_text('# changed input')\n")
        before = (self.root / "tests/test_sample.py").read_bytes()
        report = self.run_row(module)
        self.assertFalse(report["passed"])
        self.assertEqual(report["tests"]["outcomes"], {"test_sample.Example.test_mutates": "passed"})
        self.assertFalse(report["workspace_inputs"]["unchanged"])
        self.assertTrue(report["source_inputs"]["unchanged"])
        self.assertEqual((self.root / "tests/test_sample.py").read_bytes(), before)
        self.assertFalse((self.root / "tests/unexpected.py").exists())

    def test_original_source_drift_is_detected(self):
        original = self.root / "tests/addition.py"
        module = self.module("from pathlib import Path\nimport unittest\nclass Example(unittest.TestCase):\n"
                             f"    def test_drift(self): Path({str(original)!r}).write_text('# deliberate fixture drift')\n")
        report = self.run_row(module)
        self.assertFalse(report["passed"])
        self.assertFalse(report["source_inputs"]["unchanged"])
        self.assertTrue(report["workspace_inputs"]["unchanged"])

    def test_tracker_byte_guard_detects_writes_outside_declared_inputs(self):
        # These are disposable sentinel bytes, never the implementation tracker.
        sentinel = self.root / "TASKS.md"
        sentinel.write_bytes(b"tracker sentinel\n")
        module = self.module("from pathlib import Path\nimport unittest\nclass Example(unittest.TestCase):\n"
                             f"    def test_drift(self): Path({str(sentinel)!r}).write_text('changed fixture sentinel')\n")
        report = self.run_row(module)
        self.assertFalse(report["passed"])
        self.assertFalse(report["tracker_unchanged"])
        self.assertTrue(report["source_inputs"]["unchanged"])

    def test_report_never_overwrites_previous_attempt(self):
        module = self.passing()
        report = self.run_row(module)
        self.assertTrue(report["passed"])
        path = self.outputs / "row/report.json"
        before = path.read_bytes()
        with self.assertRaises(FileExistsError):
            self.run_row(module)
        self.assertEqual(path.read_bytes(), before)

    def test_invalid_or_unavailable_inputs_never_create_a_pass(self):
        self.passing()
        report = run_suite(self.root, ("missing",), ("test_sample",), self.outputs / "missing-input")
        self.assertFalse(report["passed"])
        self.assertEqual(report["status"], "error")
        self.assertIn("FileNotFoundError", report["controller_error"])
        with self.assertRaises(ProtocolError):
            run_suite(self.root, ("tests",), ("test_sample",), self.root / "tests/inside-inputs")

    def test_actual_production_domain_behavior_runs_through_harness(self):
        import shutil
        shutil.copytree(ROOT / "src", self.root / "src")
        module = self.module(
            "import unittest\n"
            "from ledgislate.domain.contracts import Candidate,Gate,Projection,Qualification,Result,evaluate,record,reset\n"
            "class Domain(unittest.TestCase):\n"
            "    def test_late_result(self):\n"
            "        p=Projection((('source','A'),))\n"
            "        q=Qualification('q',Candidate('c','whole-A'),'policy',(Gate('unit',0,p),))\n"
            "        r=Result('r','unit','c',0,'passed',p)\n"
            "        q=record(q,r)\n"
            "        self.assertTrue(evaluate(q).ready)\n"
            "        q=reset(q,('unit',),reason='manual reset',expected_revision=1)\n"
            "        late=Result('late','unit','c',0,'passed',p)\n"
            "        q=record(q,late)\n"
            "        self.assertFalse(evaluate(q).ready)\n"
            "        self.assertEqual(q.results[-1].epoch,0)\n")
        report = run_suite(self.root, ("tests", "src"), (module,), self.outputs / "domain")
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["tests"]["outcomes"], {"test_sample.Domain.test_late_result": "passed"})


if __name__ == "__main__":
    unittest.main()
