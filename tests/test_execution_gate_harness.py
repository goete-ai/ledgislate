"""G10.1 accounting controls are independent of the runtime report validator."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.checks.reporting import summarize
from tools.execution_checks import (EXCLUDE, FAMILIES, SINGLES, accounting_controls,
                                    public_expected_ids, require_modules, require_source, source_modules)


def journal():
    ident = "__main__.Workflows.test_positive"
    values = [
        {"event": "header"},
        {"event": "discovery", "ids": [ident], "origins": {ident: {
            "module": "__main__", "path": "execution_workflows_worker.py", "kind": "source"}}},
        {"event": "start", "id": ident},
        {"event": "outcome", "id": ident, "outcome": "passed", "details": []},
        {"event": "finished", "tests_run": 1, "successful": True},
    ]
    return [{"schema": 1, "seq": seq, **row} for seq, row in enumerate(values)], (ident,)


class ExecutionGateAccounting(unittest.TestCase):
    def test_complete_journal_and_each_required_negative_control(self):
        events, expected = journal()
        self.assertTrue(summarize(events, returncode=0, expected_ids=expected)["passed"])
        controls = accounting_controls(events, expected)
        self.assertEqual([row["name"] for row in controls], ["missing-required-case",
            "duplicate-discovery", "required-skip", "missing-footer", "nonzero-exit", "input-drift"])
        self.assertTrue(all(row["detected"] and row["reasons"] for row in controls))
        self.assertTrue(summarize(events, returncode=0, expected_ids=expected)["passed"])
        with self.assertRaisesRegex(ValueError, "positive journal"):
            accounting_controls(events[:-1], expected)

    def test_authored_public_inventory_is_nonempty_and_refuses_ambiguous_discovery(self):
        actual = public_expected_ids(ROOT / "tests/execution_workflows_worker.py")
        self.assertIn("__main__.Workflows.test_declared_environment_binds_public_begin_run_and_refresh", actual)
        self.assertIn("__main__.Workflows.test_partial_staging_materializes_original_bytes_without_checkout_changes", actual)
        self.assertEqual(len(actual), len(set(actual)))
        with tempfile.TemporaryDirectory() as directory:
            worker = Path(directory) / "worker.py"
            for text in ("class Workflows(unittest.TestCase):\n    pass\n",
                         "class Workflows(OtherBase):\n    def test_one(self): pass\n",
                         "class Workflows(unittest.TestCase):\n    def test_one(self): pass\n"
                         "    def test_one(self): pass\n",
                         "def load_tests(*args): pass\nclass Workflows(unittest.TestCase):\n"
                         "    def test_one(self): pass\n"):
                worker.write_text(text)
                with self.subTest(text=text), self.assertRaises(ValueError):
                    public_expected_ids(worker)

    def test_controller_failure_cannot_hide_behind_passing_case_accounting(self):
        modules = ("one",)
        summary = {"passed": True, "discovered_ids": ["one.Tests.test_required"]}
        report = {"passed": True, "status": "passed", "tests": summary}
        require_source(report, modules)
        with self.assertRaisesRegex(ValueError, "controller did not pass.*cleanup"):
            require_source({**report, "passed": False, "controller_error": "cleanup failed"}, modules)
        with self.assertRaises(ValueError):
            require_source({"tests": summary}, modules)
        with self.assertRaises(ValueError):
            require_source({**report, "tests": {**summary, "passed": False}}, modules)

    def test_module_population_is_scoped_and_omissions_are_nonpassing(self):
        modules = source_modules(ROOT)
        self.assertTrue(set(SINGLES) <= set(modules))
        self.assertTrue(all(any(m.startswith(f) for m in modules) for f in FAMILIES))
        self.assertFalse(set(modules) & EXCLUDE)
        self.assertNotIn("test_scripting_installed", modules)
        summary = {"passed": True, "discovered_ids": [m + ".Tests.test_one" for m in modules]}
        require_modules(summary, modules)
        with self.assertRaisesRegex(ValueError, "missing modules"):
            require_modules({**summary, "discovered_ids": summary["discovered_ids"][1:]}, modules)
        with self.assertRaises(ValueError):
            require_modules({**summary, "passed": False}, modules)
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ValueError):
            source_modules(Path(directory))


if __name__ == "__main__":
    unittest.main()
