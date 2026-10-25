"""An interrupted capture never blocks its exact retry (29.01)."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import TypedID
from ledgislate.storage import evidence
from ledgislate.storage.execution import ExecutionOutput
from ledgislate.storage.lifetimes import reclaim
from ledgislate.wiring import FileLedger
import test_capture_limits
from test_cli_recording import RecordingFixture
from test_git_commit_wrapper import RUNTIME

# Dies as a capture is about to publish its streamed bytes: the temporary is
# complete on disk, and nothing references it.
KILLED_PUBLISHING = """import os, sys
from pathlib import Path
from ledgislate.storage import files
real = files._OS.link
def link(source, target, *args, **kwargs):
    if Path(source).name.startswith(".tmp-cap_"):
        os._exit(9)
    return real(source, target, *args, **kwargs)
files.FileOps.link = staticmethod(link)
from ledgislate.wiring import main
sys.exit(main(sys.argv[1:]))
"""


class Retry(RecordingFixture):
    # CommandLine's helpers, without re-running its tests.
    _helpers = test_capture_limits.CommandLine
    staged, temporaries, kind, piped = (_helpers.staged, _helpers.temporaries,
                                        _helpers.kind, _helpers.piped)

    def killed(self, *argv):
        died = subprocess.run(
            [sys.executable, "-B", "-c", KILLED_PUBLISHING, *argv, "--state-root",
             str(self.state), "--json"], capture_output=True, text=True, timeout=120,
            env={**os.environ, "PYTHONPATH": RUNTIME})
        self.assertEqual(died.returncode, 9, died.stderr)

    def captures(self, result):
        return [item["capture"] if isinstance(item, dict) else item
                for item in result["result"]["evidence"]]

    def test_a_capture_killed_before_publishing_retries_at_once(self):
        tree = self.base / "tree"
        (tree / "nested").mkdir(parents=True)
        (tree / "nested" / "a.txt").write_text("a\n" * 100)
        (tree / "b.txt").write_text("b\n" * 100)
        for label, evidence_args in (
                ("message", ("--message", "the reviewed diff")),
                ("file", ("--file", str(self.log))),
                ("directory", ("--directory", str(tree)))):
            with self.subTest(kind=label):
                request = f"killed-{label}"
                argv = ("done", *self.here(), "--gate", "test/unit", *evidence_args,
                        "--request-id", request)
                before = self.staged()
                self.killed(*argv)
                self.assertEqual(self.staged(), before)
                self.assertTrue(self.temporaries())  # The killed attempt's leftover.
                # Retried at once, before any reclamation, with the same request ID.
                again = self.cli(*argv)
                [capture] = self.captures(again)
                self.assertEqual(self.kind(capture), label)
                self.assertEqual(len(self.staged()), len(before) + 1)
                # A further retry replays the same evidence.
                self.assertEqual(self.captures(self.cli(*argv)), [capture])
                self.assertEqual(len(self.staged()), len(before) + 1)

    def test_a_capture_killed_mid_stream_retries_at_once(self):
        reader, writer = os.pipe()
        process = subprocess.Popen(
            [sys.executable, "-B", "-m", "ledgislate", "done", *self.here(), "--gate",
             "review/diff", "--message", "-", "--request-id", "streamed", "--state-root",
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
        leftover = self.temporaries()
        again = self.piped("done", *self.here(), "--gate", "review/diff", "--message", "-",
                           "--request-id", "streamed", data=b"complete")
        self.assertEqual(self.kind(again["result"]["evidence"][0]), "stdin")
        self.assertEqual(self.temporaries(), leftover)  # Only the dead attempt's.

    def test_different_bytes_under_a_captured_request_still_conflict(self):
        first = self.base / "first.log"
        first.write_text("first\n")
        # The first attempt captured and published; a retry with other bytes conflicts.
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(first),
                 "--request-id", "bound")
        first.write_text("other\n")
        error = self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(first),
                         "--request-id", "bound", expect=2)["error"]
        self.assertEqual(error["code"], "conflict")
        self.assertIn("holds other evidence", error["message"])


class Sweep(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.base)
        self.engine = FileLedger()
        state = self.base / "state"
        from ledgislate.storage.files import create_root
        create_root(state)
        self.root = self.engine.admit_root(str(state))
        self.folder = self.root.path / "objects" / "sha256"
        evidence._staging(self.root, evidence._OS)

    def names(self):
        return sorted(p.name for p in self.folder.glob(".tmp-*"))

    def age(self, path, seconds=7200):
        old = time.time() - seconds
        os.utime(path, (old, old))

    def dead(self, stem):
        """A temporary whose attempt died: written, closed and so unlocked."""
        path, descriptor = evidence.open_temporary(self.folder, stem, evidence._OS)
        os.write(descriptor, b"partial")
        os.close(descriptor)
        self.age(path)
        return path

    def test_leftovers_of_both_kinds_are_swept_but_live_ones_never(self):
        capture = self.dead("cap_" + "1" * 32)
        output = self.dead("execution-" + "2" * 32 + "-stdout")
        # A live capture whose input has been silent for longer than the grace period.
        live, held = evidence.open_temporary(self.folder, "cap_" + "3" * 32, evidence._OS)
        self.age(live)
        # A live process output that has been silent as long.
        stream = ExecutionOutput(self.root, TypedID("capture", "4" * 32), "stdout",
                                 limit=1024, facts=())
        self.addCleanup(stream.close)
        stream.feed(b"started\n")
        self.age(stream._temporary)
        # A young leftover is kept by the grace period alone.
        young = self.dead("cap_" + "5" * 32)
        os.utime(young, None)
        self.assertEqual(len(self.names()), 5)
        swept = reclaim(self.root, now=time.time(), grace=3600)
        self.assertEqual(sorted(swept.stale_temporaries), sorted([capture.name, output.name]))
        self.assertEqual(self.names(), sorted([live.name, stream._temporary.name, young.name]))
        # Once published, the silent process output is evidence as usual.
        result = stream.finish(eof=True, interrupted=False)
        self.assertTrue(result.complete)
        os.close(held)  # The capture's process ends without publishing.
        self.assertEqual(sorted(reclaim(self.root, now=time.time(), grace=3600)
                                .stale_temporaries), [live.name])

    def test_each_attempt_has_its_own_temporary(self):
        stem = "cap_" + "6" * 32
        first, a = evidence.open_temporary(self.folder, stem, evidence._OS)
        second, b = evidence.open_temporary(self.folder, stem, evidence._OS)
        os.close(a)
        os.close(b)
        self.assertNotEqual(first, second)
        self.assertTrue(first.name.startswith(f".tmp-{stem}-"))

    def test_a_concurrent_attempt_of_the_same_request(self):
        capture = "cap_" + "7" * 32
        self.engine.capture_evidence(self.root, "message", "same bytes", capture=capture)
        real = evidence.read_capture_metadata
        calls = []

        def racing(root, wanted, **kwargs):
            # The first look misses the record another attempt is publishing.
            calls.append(wanted)
            return None if len(calls) == 1 else real(root, wanted, **kwargs)

        with mock.patch.object(evidence, "read_capture_metadata", racing):
            ref = self.engine.capture_evidence(self.root, "message", "same bytes",
                                               capture=capture)
            self.assertEqual(ref.capture, capture)
            with self.assertRaisesRegex(Exception, "holds other evidence"):
                calls.clear()
                self.engine.capture_evidence(self.root, "message", "other bytes",
                                             capture=capture)


if __name__ == "__main__":
    unittest.main()
