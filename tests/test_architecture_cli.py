"""Exercise the architecture tool as an actual command, including failed rows."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from tools.checks.isolation import TemporaryWorkspace
from tools.checks.process import run_process

ROOT = Path(__file__).resolve().parents[1]


class ArchitectureCommand(unittest.TestCase):
    def run_command(self, root, *args):
        with TemporaryWorkspace(ROOT) as workspace:
            artifacts = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
            output = Path(artifacts) / self.id() if artifacts else workspace.state / "command"
            if artifacts:
                workspace.env["LEDGISLATE_CHECK_ARTIFACTS"] = str(Path(artifacts) / "cli-child" / self.id())
            result = run_process((sys.executable, "-I", "-S", "-B", str(ROOT / "tools/check_architecture.py"),
                                  "--root", str(root), *args), cwd=workspace.workspace,
                                 env=workspace.env, output_dir=output, timeout=30)
            return result, Path(result.stdout).read_text(), Path(result.stderr).read_text()

    def test_all_checks_run_through_public_command(self):
        result, stdout, stderr = self.run_command(ROOT)
        self.assertEqual(result.returncode, 0, stdout + stderr)
        report = json.loads(stdout)
        self.assertTrue(report["ok"])
        self.assertEqual(set(report["checks"]), {"imports", "links", "requirements", "reports"})
        self.assertTrue(all(row["ok"] for row in report["checks"].values()))
        self.assertEqual(stderr, "")

    def test_forbidden_real_source_edge_causes_nonzero_command(self):
        with tempfile.TemporaryDirectory(prefix="ledgislate-edge-control-") as temporary:
            root = Path(temporary)
            shutil.copytree(ROOT / "src", root / "src", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copyfile(ROOT / "pyproject.toml", root / "pyproject.toml")
            path = root / "src/ledgislate/domain/runtime.py"
            with path.open("a", encoding="utf-8") as stream:
                stream.write("\nfrom ledgislate import cli\n")
            artifacts = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
            if artifacts:
                evidence = Path(artifacts) / (self.id() + "-inputs")
                shutil.copytree(root, evidence)
            result, stdout, stderr = self.run_command(root, "--check", "imports")
            self.assertEqual(result.returncode, 1, stdout + stderr)
            report = json.loads(stdout)
            self.assertFalse(report["ok"])
            self.assertFalse(report["checks"]["imports"]["ok"])
            self.assertIn("cli", stdout)

    def test_missing_root_fails_without_claiming_a_pass(self):
        result, stdout, stderr = self.run_command(ROOT / "absent-architecture-check-root")
        self.assertEqual(result.returncode, 1, stdout + stderr)
        self.assertFalse(json.loads(stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
