"""Shared process helpers for sequence gates: real executables, real repositories."""

import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap

ROOT = Path(__file__).resolve().parents[1]

from test_candidate_discovery import GitFixture  # noqa: E402
from test_cli_recording import WAIVABLE  # noqa: E402
from test_cli_workspace import POLICY  # noqa: E402

GATES3 = ("review/diff", "test/integration", "test/unit")
# Runs one command with a ledger that dies (os._exit) before or after its transaction.
DYING = textwrap.dedent("""
    import os, sys
    sys.path.insert(0, sys.argv[1])
    from ledgislate.cli import main
    from ledgislate.wiring import FileLedger
    when = sys.argv[2]

    class Dying(FileLedger):
        def transact(self, *arguments, **options):
            if when == "before":
                os._exit(137)
            book = super().transact(*arguments, **options)
            os._exit(137)

    sys.exit(main(sys.argv[3:], ledger=Dying()))
""")


class Processes(GitFixture):
    def setUp(self):
        super().setUp()
        self.outside = self.base / "elsewhere"
        self.outside.mkdir()
        self.state = self.base / "state"
        self.environment = {k: v for k, v in os.environ.items()
                            if k not in ("LEDGISLATE_STATE_ROOT", "VISUAL", "EDITOR")}
        self.environment["PYTHONPATH"] = str(ROOT / "src")
        self.run_cli("init", expect=0)
        (self.state / "GATES.md").write_text(WAIVABLE)
        (self.state / "ledgislate.toml").write_text(POLICY)

    def run_cli(self, *argv, expect=None, data=None, stdout=None):
        command = [sys.executable, "-B", "-m", "ledgislate", *argv, "--state-root",
                   str(self.state), "--json"]
        result = subprocess.run(command, input=data, capture_output=stdout is None,
                                stdout=stdout, stderr=subprocess.PIPE if stdout else None,
                                timeout=120, cwd=self.outside, env=self.environment)
        if expect is not None:
            self.assertEqual(result.returncode, expect, (argv, result.stdout, result.stderr))
        self.assertNotIn(b"Traceback", result.stderr or b"")
        if stdout is not None:
            return result.returncode, json.loads(result.stderr) if result.stderr else None
        stream = result.stdout if result.returncode in (0, 1) else result.stderr
        return json.loads(stream)

    def die(self, when, *argv):
        result = subprocess.run([sys.executable, "-B", "-c", DYING, str(ROOT / "src"), when,
                                 *argv, "--state-root", str(self.state), "--json"],
                                capture_output=True, timeout=120, cwd=self.outside,
                                env=self.environment)
        self.assertEqual((result.returncode, result.stdout), (137, b""), result.stderr)

    def closed_stdout(self, *argv):
        reader, writer = os.pipe()
        os.close(reader)
        try:
            return self.run_cli(*argv, stdout=writer)
        finally:
            os.close(writer)

    def pass_all(self, *where, prefix="pass", evidence=None):
        for gate in GATES3:
            self.run_cli("done", *where, "--gate", gate, "--file", str(evidence or self.log),
                         "--request-id", f"{prefix}-{gate}", expect=0)
