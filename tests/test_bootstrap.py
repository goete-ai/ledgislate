"""Task 00.01's real-process source and installed bootstrap regressions.

By default probe ROOT/src with this interpreter. To rerun the same cases against
an isolated installation, set LEDGISLATE_TEST_PYTHON to its interpreter and set
LEDGISLATE_TEST_SOURCE to the empty string. Installed mode also tests the sibling
console script. Every application process starts outside the checkout.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROBE = Path(__file__).with_name("bootstrap_probe.py")
PYTHON = os.environ.get("LEDGISLATE_TEST_PYTHON", sys.executable)
SOURCE = os.environ.get("LEDGISLATE_TEST_SOURCE", str(ROOT / "src"))
CAPABILITIES = ["help", "version", "capabilities"]
# The installed entry points add the ledger commands through the composition root.
LEDGER_COMMANDS = ["init", "begin", "select", "cases", "run", "import-report", "result",
                   "commit-modes", "attempt", "record", "done", "check",
                   "refresh", "reset", "impact", "rules", "status", "history",
                   "evidence", "action", "completion", "apply", "request",
                   "stage", "policy", "git", "close", "link", "hooks", "rewrite", "retention",
                   "maintenance", "verify", "diagnose", "recover", "rebuild",
                   "export", "import", "backup", "restore", "rebind", "migrate-cases", "accept-loss"]
ENTRY_CAPABILITIES = CAPABILITIES + LEDGER_COMMANDS
ENVELOPE = {"schema", "command", "ok", "outcome", "result", "error", "publication"}


class Bootstrap(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="ledgislate-bootstrap-")
        self.addCleanup(self.directory.cleanup)
        self.cwd = Path(self.directory.name)
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith("PYTHON")}
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"
        self.env["PYTHONNOUSERSITE"] = "1"

    def run_process(self, command):
        return subprocess.run(command, cwd=self.cwd, env=self.env,
                              capture_output=True, text=True, timeout=30)

    def entry_points(self):
        if SOURCE:
            # -I excludes cwd/PYTHONPATH; only this explicit source path is added.
            yield "module", [PYTHON, "-I", "-B", "-c",
                "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));"
                "runpy.run_module('ledgislate',run_name='__main__')", SOURCE]
        else:
            yield "module", [PYTHON, "-I", "-B", "-m", "ledgislate"]
            yield "console", [str(Path(PYTHON).absolute().with_name("ledgislate"))]

    def probe(self, action, argv=()):
        completed = self.run_process([
            PYTHON, "-I", "-B", str(PROBE), json.dumps({
                "source": SOURCE, "action": action, "argv": list(argv),
            }),
        ])
        self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
        self.assertEqual(completed.stderr, "")
        return json.loads(completed.stdout)

    def assert_success_envelope(self, text, command, result):
        envelope = json.loads(text)
        self.assertEqual(set(envelope), ENVELOPE)
        self.assertEqual(envelope["schema"], 1)
        self.assertEqual(envelope["command"], command)
        self.assertIs(envelope["ok"], True)
        self.assertEqual((envelope["outcome"], envelope["publication"]), ("succeeded", None))
        self.assertEqual(envelope["result"], result)
        self.assertIsNone(envelope["error"])

    def test_public_api_values_and_typed_errors(self):
        result = self.probe("api")
        self.assertEqual(result["version"], "0.1.2")
        self.assertEqual(result["capabilities"], CAPABILITIES)
        self.assertEqual(result["attempts"], [])
        self.assertEqual(result["stdout"], "")
        self.assertEqual(result["stderr"], "")

    def test_all_module_imports_are_silent_and_guarded(self):
        result = self.probe("imports")
        self.assertTrue(set((
            "ledgislate", "ledgislate.__main__", "ledgislate.domain",
            "ledgislate.services", "ledgislate.storage", "ledgislate.adapters",
            "ledgislate.adapters.git", "ledgislate.adapters.files",
            "ledgislate.execution", "ledgislate.api", "ledgislate.api.v1",
            "ledgislate.cli",
        )).issubset(result["modules"]), result["modules"])
        self.assertEqual(result["stdout"], "")
        self.assertEqual(result["stderr"], "")
        self.assertEqual(result["attempts"], [])

    def test_sentinels_have_independent_positive_controls(self):
        controls = {
            "write": "filesystem write", "mkdir": "filesystem write",
            "read": "workspace read", "stat": "workspace discovery",
            "listdir": "workspace discovery", "cwd": "workspace discovery",
            "network": "network", "process": "process",
            "import": "external import", "dynamic_import": "external import",
            "exec": "external code",
        }
        for action, expected in controls.items():
            with self.subTest(control=action):
                result = self.probe("control:" + action)
                self.assertEqual(result["blocked"], expected)
                self.assertEqual(result["attempts"], [expected])
        self.assertEqual(list(self.cwd.iterdir()), [])

    def test_help_and_version_work_without_a_workspace(self):
        for kind, entry in self.entry_points():
            for argv in ([], ["--help"], ["-h"], ["help"]):
                with self.subTest(entry=kind, argv=argv):
                    result = self.run_process([*entry, *argv])
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, "")
                    self.assertIn("usage:", result.stdout.lower())
                    self.assertIn("capabilities", result.stdout)
            for argv in (["--version"], ["version"]):
                with self.subTest(entry=kind, argv=argv):
                    result = self.run_process([*entry, *argv])
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, "")
                    self.assertEqual(result.stdout, "ledgislate 0.1.2\n")
        self.assertEqual(list(self.cwd.iterdir()), [])

    def test_capabilities_advertise_only_available_operations(self):
        for kind, entry in self.entry_points():
            with self.subTest(entry=kind):
                result = self.run_process([*entry, "capabilities"])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.stdout,
                                 "ledgislate 0.1.2\nCapabilities: "
                                 + ", ".join(ENTRY_CAPABILITIES) + "\n")

    def test_machine_outputs_match_the_public_api(self):
        expected = {
            "version": {"version": "0.1.2"},
            "capabilities": {"version": "0.1.2", "capabilities": ENTRY_CAPABILITIES},
        }
        for kind, entry in self.entry_points():
            for command, value in expected.items():
                cases = [["--json", command], [command, "--json"]]
                if command == "version":
                    cases.extend([["--version", "--json"], ["--json", "--version"]])
                for argv in cases:
                    with self.subTest(entry=kind, argv=argv):
                        result = self.run_process([*entry, *argv])
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stderr, "")
                        self.assert_success_envelope(result.stdout, command, value)

    def test_unsupported_commands_do_not_report_success(self):
        for kind, entry in self.entry_points():
            for command in ("unknown", "defragment", "vacuum", "run-unknown", "merge"):
                cases = ([command], [command, "--help"], ["--help", command],
                         [command, "--version"], ["--version", command])
                for argv in cases:
                    with self.subTest(entry=kind, argv=argv):
                        result = self.run_process([*entry, *argv])
                        self.assertEqual(result.returncode, 2, result)
                        self.assertEqual(result.stdout, "")
                        self.assertIn("unsupported", result.stderr.lower())
            result = self.run_process([*entry, "--json", "defragment"])
            self.assertEqual(result.returncode, 2, result)
            self.assertEqual(result.stdout, "")
            envelope = json.loads(result.stderr)
            self.assertEqual(set(envelope), ENVELOPE)
            self.assertEqual(envelope["outcome"], "failed")
            self.assertEqual(envelope["schema"], 1)
            self.assertEqual(envelope["command"], "defragment")
            self.assertIs(envelope["ok"], False)
            self.assertIsNone(envelope["result"])
            self.assertEqual(envelope["error"]["code"], "unsupported_capability")
            self.assertTrue(envelope["error"]["message"])

    def test_ledger_commands_need_explicit_arguments_and_write_nothing(self):
        for kind, entry in self.entry_points():
            for argv in (["init"], ["init", "--help"], ["--help", "init"], ["init", "--version"],
                         ["--version", "init"], ["begin"], ["cases"], ["run"],
                         ["run", "--help"], ["--help", "run"], ["run", "--version"],
                         ["--version", "run"], ["import-report"], ["result"],
                         ["result", "evaluate"], ["result", "select"], ["attempt", "show"]):
                with self.subTest(entry=kind, argv=argv):
                    environment = {k: v for k, v in self.env.items()
                                   if k != "LEDGISLATE_STATE_ROOT"}
                    result = subprocess.run([*entry, *argv], cwd=self.cwd, env=environment,
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 2, result)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("invalid_request", result.stderr)
        self.assertEqual(list(self.cwd.iterdir()), [])

    def test_invalid_arguments_do_not_hide_behind_help_or_version(self):
        cases = (["--unknown"], ["version", "extra"], ["capabilities", "extra"],
                 ["--version", "capabilities"], ["help", "status"],
                 ["--json", "help"], ["--json", "--help"])
        for kind, entry in self.entry_points():
            for argv in cases:
                with self.subTest(entry=kind, argv=argv):
                    result = self.run_process([*entry, *argv])
                    self.assertEqual(result.returncode, 2, result)
                    self.assertEqual(result.stdout, "")
                    self.assertTrue(result.stderr)
                    if "--json" in argv:
                        error = json.loads(result.stderr)
                        self.assertIs(error["ok"], False)
                        self.assertIsNone(error["result"])
                        self.assertEqual(error["error"]["code"], "invalid_request")

    def test_flags_require_exact_spelling(self):
        for kind, entry in self.entry_points():
            for flag in ("--ver", "--j", "--hel", "-hv", "--help=true", "--version=1",
                         "--json=true", "--VERSION", "--capabilities"):
                with self.subTest(entry=kind, flag=flag):
                    result = self.run_process([*entry, flag])
                    self.assertEqual(result.returncode, 2, result)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("invalid_request", result.stderr)

    def test_separator_preserves_literal_command_arguments(self):
        for kind, entry in self.entry_points():
            for command in ("version", "capabilities"):
                with self.subTest(entry=kind, command=command):
                    ordinary = self.run_process([*entry, command])
                    separated = self.run_process([*entry, "--", command])
                    self.assertEqual(separated.returncode, 0, separated.stderr)
                    self.assertEqual(separated.stdout, ordinary.stdout)
                    self.assertEqual(separated.stderr, "")
            for literal in ("--version", "--help", "--json"):
                with self.subTest(entry=kind, literal=literal):
                    result = self.run_process([*entry, "--", literal])
                    self.assertEqual(result.returncode, 2, result)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("unsupported_capability", result.stderr)
                    self.assertFalse(result.stderr.startswith("{"))
            with self.subTest(entry=kind, json_before_separator=True):
                result = self.run_process([*entry, "--json", "--", "version"])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assert_success_envelope(result.stdout, "version", {"version": "0.1.2"})
            with self.subTest(entry=kind, json_after_separator=True):
                result = self.run_process([*entry, "version", "--", "--json"])
                self.assertEqual(result.returncode, 2, result)
                self.assertEqual(result.stdout, "")
                self.assertIn("invalid_request", result.stderr)
                self.assertFalse(result.stderr.startswith("{"))

    def test_cli_main_returns_codes_without_exiting(self):
        for argv, expected_code in ((["version"], 0), (["--help"], 0),
                                    (["status"], 2), (["--unknown"], 2)):
            with self.subTest(argv=argv):
                result = self.probe("main", argv)
                self.assertEqual(result["exit_code"], expected_code)
                self.assertEqual(result["attempts"], [])

    def test_module_help_version_and_capabilities_are_guarded(self):
        for argv in (["--help"], ["help"], ["--version"], ["version"],
                     ["capabilities"], ["--json", "version"],
                     ["capabilities", "--json"]):
            with self.subTest(argv=argv):
                result = self.probe("module", argv)
                self.assertEqual(result["exit_code"], 0)
                self.assertEqual(result["stderr"], "")
                self.assertTrue(result["stdout"])
                self.assertEqual(result["attempts"], [])
        self.assertEqual(list(self.cwd.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
