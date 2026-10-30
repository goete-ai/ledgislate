"""32.05: startup format admission through source and installed public boundaries.

LEDGISLATE_INSTALLED_PYTHON selects an isolated installed distribution; otherwise
children use this checkout's source. No test imports a runtime storage helper.
"""

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Compatibility(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-pinning-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.state = self.base / "state"
        self.source = self.base / "source"
        self.source.mkdir()
        (self.source / "file.txt").write_text("input\n")
        installed = os.environ.get("LEDGISLATE_INSTALLED_PYTHON")
        self.python = [installed, "-I", "-B"] if installed else [sys.executable, "-B"]
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("LEDGISLATE_")}
        self.env.pop("PYTHONPATH", None)
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"
        if not installed:
            self.env["PYTHONPATH"] = str(ROOT / "src")
        self.run_cli("init", "--source-root", str(self.source), expect=0)

    def run_cli(self, *argv, expect):
        completed = subprocess.run([*self.python, "-m", "ledgislate", *argv,
                                    "--state-root", str(self.state), "--json"],
                                   cwd=self.base, env=self.env, capture_output=True,
                                   text=True, timeout=30)
        self.assertEqual(completed.returncode, expect, (argv, completed.stdout, completed.stderr))
        self.assertNotIn("Traceback", completed.stderr)
        return json.loads(completed.stdout or completed.stderr)

    def contents(self):
        found = {}
        for path in [self.base, *sorted(self.base.rglob("*"))]:
            info = path.lstat()
            found[str(path.relative_to(self.base))] = (
                info.st_mode, info.st_ino, info.st_mtime_ns,
                path.read_bytes() if stat.S_ISREG(info.st_mode) else None)
        return found

    def test_newer_root_refuses_read_and_write_commands_without_side_effects(self):
        (self.state / "format.json").write_text('{"schema":1,"storage":999}')
        before = self.contents()
        for argv in [("status",), ("verify", "--progress"), ("diagnose",), ("recover",),
                     ("migrate-cases", "--request-id", "future"),
                     ("record", "--gate", "review", "--outcome", "passed",
                      "--message", "never captured"),
                     ("backup", "--output", str(self.base / "backup"))]:
            with self.subTest(argv=argv):
                report = self.run_cli(*argv, expect=2)
                self.assertFalse(report["ok"])
                self.assertEqual(report["error"]["code"], "unsupported_capability")
                self.assertIn("storage format 999", report["error"]["message"])
                self.assertIn("supports up to 2", report["error"]["message"])
                self.assertEqual(self.contents(), before)

    def test_public_api_refuses_a_newer_root_before_opening_cases(self):
        (self.state / "format.json").write_text('{"schema":1,"storage":999}')
        before = self.contents()
        script = '''
import json, sys
from ledgislate.api.v1 import Ledger, UnsupportedCapability
try:
    Ledger.open(sys.argv[1])
except UnsupportedCapability as error:
    print(json.dumps({"code": error.code, "message": str(error)}))
else:
    raise AssertionError("a newer root was admitted")
'''
        result = subprocess.run([*self.python, "-c", script, str(self.state)], cwd=self.base,
                                env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["code"], "unsupported_capability")
        self.assertIn("storage format 999", report["message"])
        self.assertIn("supports up to 2", report["message"])
        self.assertEqual(self.contents(), before)

    def test_supported_and_legacy_markers_remain_read_only(self):
        for version in (None, 1, 2):
            with self.subTest(version=version):
                marker = self.state / "format.json"
                if version is None:
                    marker.unlink(missing_ok=True)
                else:
                    marker.write_text(json.dumps({"schema": 1, "storage": version},
                                                 separators=(",", ":")))
                before = self.contents()
                self.assertTrue(self.run_cli("verify", expect=0)["result"]["ok"])
                self.assertEqual(self.contents(), before)


if __name__ == "__main__":
    unittest.main()
