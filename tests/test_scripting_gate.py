"""G09.1: whole-request workflows through both installed public interfaces.

Set ``LEDGISLATE_INSTALLED_PYTHON`` to a non-editable installed interpreter.
The client is copied outside the checkout, run in isolated mode, and verifies
every installed runtime source file against this checkout before using it.
An unavailable installation is an explicit failure, never a source-only pass.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "tests/scripting_gate_worker.py"


def identity(path):
    data = path.read_bytes()
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


class ScriptingGate(unittest.TestCase):
    def run_interface(self, interface):
        configured = os.environ.get("LEDGISLATE_INSTALLED_PYTHON")
        self.assertTrue(configured, "Set LEDGISLATE_INSTALLED_PYTHON to the absolute Python "
                        "executable of a non-editable installed ledgislate distribution.")
        python = Path(configured)
        self.assertTrue(python.is_absolute() and python.is_file(),
                        f"Installed interpreter does not exist: {configured}")
        tree = ast.parse(WORKER.read_text(encoding="utf-8"))
        imports = [node.module or "" for node in ast.walk(tree)
                   if isinstance(node, ast.ImportFrom)]
        imports += [alias.name for node in ast.walk(tree)
                    if isinstance(node, ast.Import) for alias in node.names]
        self.assertTrue(all(not name.startswith("ledgislate")
                            or name == "ledgislate.api.v1" for name in imports), imports)
        with tempfile.TemporaryDirectory(prefix="ledgislate installed scripting gate ") as temp:
            work = Path(temp)
            worker = work / WORKER.name
            shutil.copy2(WORKER, worker)
            self.assertEqual(identity(WORKER), identity(worker))
            runtime = {path.relative_to(ROOT / "src").as_posix(): identity(path)
                       for path in sorted((ROOT / "src/ledgislate").rglob("*.py"))}
            self.assertTrue(runtime, "No source runtime was captured for qualification")
            manifest = work / "runtime-manifest.json"
            manifest.write_text(json.dumps(runtime, sort_keys=True) + "\n", encoding="utf-8")
            environment = {key: value for key, value in os.environ.items()
                           if key in ("PATH", "SYSTEMROOT", "WINDIR", "TMPDIR", "TEMP",
                                      "TMP", "LANG", "LC_ALL", "TZ")}
            environment["PATH"] = str(python.parent) + os.pathsep + environment.get("PATH", "")
            environment["HOME"] = str(work / "empty home")
            Path(environment["HOME"]).mkdir()
            argv = [str(python), "-I", "-B", str(worker), "--interface", interface,
                    "--runtime-manifest", str(manifest), "--forbidden-root", str(ROOT)]
            command_log = os.environ.get("LEDGISLATE_SCRIPTING_GATE_COMMAND_LOG")
            if command_log:
                log = Path(command_log).resolve()
                log.parent.mkdir(parents=True, exist_ok=True)
                argv += ["--command-log", str(log)]
            result = subprocess.run(argv, cwd=work, env=environment,
                                    capture_output=True, text=True, timeout=300)
            print(json.dumps({"scripting_gate_launch": {
                "interface": interface, "argv": argv, "cwd": str(work),
                "exit_status": result.returncode, "worker": identity(worker),
                "runtime_manifest": identity(manifest),
            }}, sort_keys=True), flush=True)
            print(result.stdout, end="")
            print(result.stderr, end="")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_installed_python_whole_requests(self):
        self.run_interface("python")

    def test_installed_json_whole_requests(self):
        self.run_interface("json")


if __name__ == "__main__":
    unittest.main()
