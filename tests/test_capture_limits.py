"""Configurable capture size limits through the CLI and API (27.01)."""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import InvalidRequest
from ledgislate.services.capture_limits import BUILT_IN, DEFAULT, capture_limit
from ledgislate.storage.lifetimes import reclaim
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture
from test_cli_workspace import POLICY
from test_git_commit_wrapper import RUNTIME
from test_storage_files import listing

GiB = 1 << 30


class Resolution(unittest.TestCase):
    def test_precedence_and_ceilings(self):
        self.assertEqual(capture_limit(None), (DEFAULT, "default"))
        self.assertEqual(capture_limit({"evidence": {"max_capture_bytes": 5}}), (5, "workspace"))
        self.assertEqual(capture_limit({"evidence": {"max_capture_bytes": 5}}, 7),
                         (7, "explicit"))
        self.assertEqual(capture_limit(None, 2 * GiB), (2 * GiB, "explicit"))
        for config, explicit, message in (
                ({"evidence": {"capture_ceiling": 50}}, 51, "exceeds the user ceiling 50"),
                ({"evidence": {"capture_ceiling": 50, "max_capture_bytes": 60}}, None,
                 "exceeds the user ceiling 50"),
                ({"evidence": {"capture_ceiling": BUILT_IN + 1}}, None, "exceeds"),
                (None, BUILT_IN + 1, "exceeds the user ceiling"),
                ({"evidence": {"max_bytes": 1}}, None, "unknown workspace setting"),
                ({"evidence": {"max_capture_bytes": "1"}}, None, "must be int"),
                ({"evidence": {"max_capture_bytes": 0}}, None, "positive"),
                (None, 0, "positive"), ({"evidence": 3}, None, "is a table")):
            with self.subTest(config=config, explicit=explicit):
                with self.assertRaisesRegex(InvalidRequest, message):
                    capture_limit(config, explicit)


class CommandLine(RecordingFixture):
    def configure(self, table: str):
        (self.state / "ledgislate.toml").write_text(POLICY + "\n[evidence]\n" + table)

    def staged(self):
        return sorted(p.name for p in (self.state / "staging").glob("*.json"))

    def temporaries(self):
        return sorted(p.name for p in (self.state / "objects" / "sha256").glob(".tmp-*"))

    def refused(self, *argv, data=None):
        before = self.staged()
        error = self.cli(*argv, expect=2)["error"] if data is None else self.piped(
            *argv, data=data, expect=2)["error"]
        self.assertEqual(error["code"], "invalid_request")
        self.assertEqual((self.staged(), self.temporaries()), (before, []))
        return error["message"]

    def piped(self, *argv, data: bytes, expect=0):
        done = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", *argv, "--state-root", str(self.state),
             "--json"], input=data, capture_output=True, timeout=120,
            env={**os.environ, "PYTHONPATH": RUNTIME})
        self.assertEqual(done.returncode, expect, done.stderr[-500:])
        return json.loads(done.stdout or done.stderr)

    def kind(self, capture: str) -> str:
        return json.loads((self.state / "staging" / f"{capture}.json").read_text())["kind"]

    def done(self, *evidence, request, expect=0):
        return self.cli("done", *self.here(), "--gate", "review/diff", *evidence,
                        "--request-id", request, expect=expect)

    def test_file_limit_from_the_option_and_the_configuration(self):
        report = self.base / "report.json"
        report.write_bytes(b"x" * 101)
        message = self.refused("done", *self.here(), "--gate", "review/diff", "--file",
                               str(report), "--max-bytes", "100", "--request-id", "small")
        self.assertIn("file evidence exceeds the 100-byte limit", message)
        self.assertIn("limit 100 bytes from --max-bytes", message)
        self.done("--file", str(report), "--max-bytes", "101", request="exact")
        self.configure("max_capture_bytes = 50\n")
        message = self.refused("record", *self.here(), "--gate", "test/unit", "--outcome",
                               "passed", "--file", str(report), "--request-id", "configured")
        self.assertIn("from [evidence] max_capture_bytes", message)
        self.assertEqual(self.cli("status", *self.here())["result"]["capture_limit"],
                         {"bytes": 50, "source": "workspace"})
        # A command may still name its own limit, under the operator's ceiling.
        self.cli("record", *self.here(), "--gate", "test/unit", "--outcome", "passed",
                 "--file", str(report), "--max-bytes", "200", "--request-id", "raised")
        self.configure("max_capture_bytes = 50\ncapture_ceiling = 150\n")
        message = self.refused("record", *self.here(), "--gate", "test/unit", "--outcome",
                               "passed", "--file", str(report), "--max-bytes", "200",
                               "--request-id", "ceiling")
        self.assertIn("exceeds the user ceiling 150", message)

    def test_directory_limit_is_the_aggregate_of_its_files(self):
        tree = self.base / "tree"
        tree.mkdir()
        for name in ("a.json", "b.json"):
            (tree / name).write_bytes(b"y" * 6)
        message = self.refused("done", *self.here(), "--gate", "review/diff", "--directory",
                               str(tree), "--max-bytes", "10", "--request-id", "tree")
        self.assertIn("directory evidence exceeds the 10-byte aggregate limit", message)
        result = self.done("--directory", str(tree), "--max-bytes", "12", request="fits")
        self.assertEqual(self.kind(result["result"]["evidence"][0]), "directory")

    def test_standard_input_streams_under_the_limit(self):
        message = self.refused("done", *self.here(), "--gate", "review/diff", "--message", "-",
                               "--max-bytes", "1024", "--request-id", "big",
                               data=b"z" * 1025)
        self.assertIn("exceeds the 1024-byte limit", message)
        accepted = self.piped("done", *self.here(), "--gate", "review/diff", "--message", "-",
                              "--max-bytes", "1024", "--request-id", "ok", data=b"z" * 1024)
        self.assertEqual(self.kind(accepted["result"]["evidence"][0]), "stdin")
        # Larger than the old 64 MiB in-memory standard-input buffer.
        large = (64 << 20) + 1
        piped = self.piped("stage", "--message", "-", data=b"w" * large)
        [staged] = piped["result"]["staged"]
        self.assertEqual((staged["kind"], self.kind(staged["capture"])), ("message", "stdin"))

    def test_the_api_takes_the_same_limit(self):
        from ledgislate.api.v1 import Ledger
        report = self.base / "api.json"
        report.write_bytes(b"q" * 64)
        ledger = Ledger.open(str(self.state))
        with self.assertRaisesRegex(InvalidRequest, "limit 63 bytes from --max-bytes"):
            ledger.capture_file(str(report), max_bytes=63)
        self.assertEqual(ledger.capture_file(str(report), max_bytes=64).availability,
                         "owned_original")
        self.configure("max_capture_bytes = 10\n")
        with self.assertRaisesRegex(InvalidRequest, "from \\[evidence\\] max_capture_bytes"):
            ledger.capture_message("more than ten bytes")

    def test_an_interrupted_capture_never_becomes_evidence(self):
        reader, writer = os.pipe()
        process = subprocess.Popen(
            [sys.executable, "-B", "-m", "ledgislate", "done", *self.here(), "--gate",
             "review/diff", "--message", "-", "--request-id", "killed", "--state-root",
             str(self.state), "--json"], stdin=reader, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env={**os.environ, "PYTHONPATH": RUNTIME})
        os.close(reader)
        try:
            os.write(writer, b"partial " * 4096)
            deadline = time.monotonic() + 60
            while not self.temporaries() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(self.temporaries(), "the capture never started streaming")
            process.send_signal(signal.SIGKILL)
            process.wait(timeout=30)
        finally:
            os.close(writer)
            process.stdout.close()
            process.stderr.close()
        self.assertEqual(self.staged(), [])
        gates = {g["gate"]: g["satisfied_by"]
                 for g in self.cli("status", *self.here())["result"]["gates"]}
        self.assertEqual(gates["review/diff"], "unsatisfied")
        engine = FileLedger()
        root = engine.admit_root(str(self.state))
        kept = reclaim(root, now=time.time(), grace=3600)
        self.assertEqual((kept.stale_temporaries, len(self.temporaries())), ((), 1))
        swept = reclaim(root, now=time.time() + 7200, grace=3600)
        self.assertEqual(len(swept.stale_temporaries), 1)
        self.assertEqual(self.temporaries(), [])
        # The same request then captures normally.
        again = self.piped("done", *self.here(), "--gate", "review/diff", "--message", "-",
                           "--request-id", "killed", data=b"complete")
        self.assertEqual(self.kind(again["result"]["evidence"][0]), "stdin")

    def test_a_capture_larger_than_one_gibibyte(self):
        if shutil.disk_usage(self.base).free < 4 * GiB:
            self.skipTest("needs 4 GiB free to store a capture larger than 1 GiB")
        big = self.base / "big.json"
        with open(big, "wb") as handle:
            handle.truncate(GiB + 1)  # Sparse: reads as zeros without using the space.
        message = self.refused("done", *self.here(), "--gate", "review/diff", "--file",
                               str(big), "--request-id", "default")
        self.assertIn(f"exceeds the {GiB}-byte limit", message)
        self.assertIn("from the built-in default", message)
        try:
            result = self.done("--file", str(big), "--max-bytes", str(2 * GiB), request="big")
            capture = result["result"]["evidence"][0]
            record = json.loads((self.state / "staging" / f"{capture}.json").read_text())
            self.assertEqual(record["size"], GiB + 1)
        finally:
            big.unlink()


if __name__ == "__main__":
    unittest.main()
