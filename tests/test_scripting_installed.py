"""Acceptance launchers for scripting against an installed distribution.

Run with ``LEDGISLATE_INSTALLED_PYTHON=/absolute/venv/bin/python python -B -m
unittest discover -s tests -p test_scripting_installed.py -v``. An absent installed
interpreter is an actionable failure, never a successful source-only substitute.
The workers, examples and semantic-equivalence tests are copied outside the
checkout and run with Python's isolated mode. The equivalence worker verifies
the complete installed runtime against the tested source before exercising the
direct service, public Python API and JSON CLI paths.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ("import_results.py", "make_reset_batch.py", "select_reports.py",
            "make_reset_batch.mjs")
EQUIVALENCE_FILES = (
    "tests/scripting_equivalence.py",
    "tests/scripting_equivalence_worker.py",
    "tests/test_scripting_equivalence.py",
    "tests/test_scripting_equivalence_faults.py",
)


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


class InstalledSemanticEquivalence(unittest.TestCase):
    def test_reference_replay_and_faults_outside_checkout(self):
        configured = os.environ.get("LEDGISLATE_INSTALLED_PYTHON")
        self.assertTrue(configured, "Set LEDGISLATE_INSTALLED_PYTHON to the absolute Python "
                        "executable of a non-editable installed ledgislate distribution.")
        python = Path(configured)
        self.assertTrue(python.is_absolute() and python.is_file(),
                        f"Installed interpreter does not exist: {configured}")
        with tempfile.TemporaryDirectory(prefix="ledgislate installed equivalence ") as temp:
            work = Path(temp)
            suite = work / "suite"
            for name in EQUIVALENCE_FILES:
                original = ROOT / name
                copied = suite / name
                copied.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(original, copied)
                self.assertEqual(hashlib.sha256(original.read_bytes()).digest(),
                                 hashlib.sha256(copied.read_bytes()).digest())
            runtime_manifest = {
                path.relative_to(ROOT / "src").as_posix(): {
                    "size": path.stat().st_size,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
                for path in sorted((ROOT / "src/ledgislate").rglob("*.py"))
            }
            self.assertTrue(runtime_manifest, "No source runtime was captured for equivalence")
            manifest = work / "runtime-manifest.json"
            manifest.write_text(json.dumps(runtime_manifest, sort_keys=True) + "\n",
                                encoding="utf-8")
            environment = {key: value for key, value in os.environ.items()
                           if key in ("PATH", "SYSTEMROOT", "WINDIR", "TMPDIR", "TEMP",
                                      "TMP", "LANG", "LC_ALL", "TZ")}
            environment["PATH"] = str(python.parent) + os.pathsep + environment.get("PATH", "")
            environment["HOME"] = str(work / "empty home")
            Path(environment["HOME"]).mkdir()
            command_log = os.environ.get("LEDGISLATE_EQUIVALENCE_COMMAND_LOG")
            if command_log:
                log_path = Path(command_log).resolve()
                log_path.parent.mkdir(parents=True, exist_ok=True)
                environment["LEDGISLATE_EQUIVALENCE_COMMAND_LOG"] = str(log_path)
            arguments = [str(python), "-I", "-B",
                         str(suite / "tests/scripting_equivalence_worker.py"),
                         "--runtime-manifest", str(manifest),
                         "--forbidden-root", str(ROOT)]
            result = subprocess.run(arguments, cwd=work, env=environment,
                                    capture_output=True, text=True, timeout=300)
            # Preserve actual installed module identities and each executed row.
            print(json.dumps({"installed_equivalence_launch": {
                "argv": arguments, "cwd": str(work), "exit_status": result.returncode,
            }}, sort_keys=True))
            print(result.stdout, end="")
            print(result.stderr, end="")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
