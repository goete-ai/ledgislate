"""Source public workflows; the same standalone worker is also run after install."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from platform_support import requires_execution_capture


@requires_execution_capture
class ExecutionPublicBoundary(unittest.TestCase):
    def test_source_workflows_outside_checkout(self):
        with tempfile.TemporaryDirectory(prefix="execution outside ") as directory:
            worker = Path(directory) / "execution_workflows_worker.py"
            worker.write_bytes((ROOT / "tests" / worker.name).read_bytes())
            result = subprocess.run([sys.executable, "-I", "-B", str(worker), str(ROOT / "src")],
                cwd=directory, env={"PATH": os.environ["PATH"], "HOME": directory,
                                    "LC_ALL": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1",
                                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0"},
                capture_output=True, text=True, timeout=240)
            print(result.stdout, end="")
            print(result.stderr, end="")
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
