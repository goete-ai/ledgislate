"""Acceptance launcher for the exact examples against an installed distribution.

Run with ``LEDGISLATE_INSTALLED_PYTHON=/absolute/venv/bin/python python -B -m
unittest discover -s tests -p test_scripting_installed.py -v``. An absent installed
interpreter is an actionable failure, never a successful source-only substitute.
The worker and all four examples are copied outside the checkout and run with
Python's isolated mode; its only product import is the public API.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ("import_results.py", "make_reset_batch.py", "select_reports.py",
            "make_reset_batch.mjs")


class InstalledExamples(unittest.TestCase):
    def test_exact_examples_outside_checkout(self):
        configured = os.environ.get("LEDGISLATE_INSTALLED_PYTHON")
        self.assertTrue(configured, "Set LEDGISLATE_INSTALLED_PYTHON to the absolute Python "
                        "executable of a non-editable installed ledgislate distribution.")
        python = Path(configured)
        self.assertTrue(python.is_absolute() and python.is_file(),
                        f"Installed interpreter does not exist: {configured}")
        self.assertIsNotNone(shutil.which("node"),
                             "Node.js is required to execute the language-neutral example.")
        with tempfile.TemporaryDirectory(prefix="ledgislate installed examples ") as temp:
            work = Path(temp)
            examples = work / "examples"
            examples.mkdir()
            for name in EXAMPLES:
                original = ROOT / "examples" / name
                copied = examples / name
                shutil.copy2(original, copied)
                self.assertEqual(hashlib.sha256(original.read_bytes()).digest(),
                                 hashlib.sha256(copied.read_bytes()).digest())
            worker = work / "scripting_examples_worker.py"
            shutil.copy2(ROOT / "tests/scripting_examples_worker.py", worker)
            environment = {key: value for key, value in os.environ.items()
                           if key in ("PATH", "SYSTEMROOT", "WINDIR", "TMPDIR", "TEMP",
                                      "TMP", "LANG", "LC_ALL", "TZ")}
            environment["PATH"] = str(python.parent) + os.pathsep + environment.get("PATH", "")
            environment["HOME"] = str(work / "empty home")
            Path(environment["HOME"]).mkdir()
            arguments = [str(python), "-I", "-B", str(worker), "--examples", str(examples),
                         "--forbidden-root", str(ROOT)]
            command_log = os.environ.get("LEDGISLATE_EXAMPLE_COMMAND_LOG")
            if command_log:
                log_path = Path(command_log).resolve()
                log_path.parent.mkdir(parents=True, exist_ok=True)
                arguments += ["--command-log", str(log_path)]
            result = subprocess.run(
                arguments, cwd=work, env=environment,
                capture_output=True, text=True, timeout=240)
            # Keep exact scenario names and counts in the parent acceptance log.
            print(result.stdout, end="")
            print(result.stderr, end="")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
