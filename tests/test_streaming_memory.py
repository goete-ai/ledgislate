"""Bounded working memory for capture, packing, verification, export and backup (27.04)."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import parse_digest, parse_id
from ledgislate.storage import representations
from ledgislate.storage.evidence import read_capture_metadata
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture
from test_git_commit_wrapper import RUNTIME

MiB = 1 << 20
SIZE = 160 * MiB    # Far larger than the 1 MiB buffer.
BOUND = 48 * MiB    # Peak resident memory above an idle interpreter.
SHOW = bool(os.environ.get("LEDGISLATE_SHOW_MEMORY"))  # Read before fixtures change it.

# Run one operation in a fresh interpreter and report its peak resident memory.
PROBE = r"""
import json, resource, sys
sys.argv = sys.argv[1:]
op, state, *rest = sys.argv
from ledgislate.domain.identity import parse_digest, parse_id
from ledgislate.storage import representations
from ledgislate.storage.evidence import read_capture
from ledgislate.storage.integrity import verify
from ledgislate.wiring import FileLedger, main
import contextlib, io
root = FileLedger().admit_root(state)
out = io.StringIO()
if op == "idle":
    pass
elif op == "cli":
    with contextlib.redirect_stdout(out):
        status = main(rest + ["--state-root", state, "--json"])
    assert status == 0, out.getvalue()
elif op == "estimate":
    print(representations.packed_size(root, parse_digest(rest[0])), file=sys.stderr)
elif op == "verify-object":
    representations.verify_object(root, parse_digest(rest[0]))
elif op == "read-capture":
    read_capture(root, parse_id(rest[0], "capture"))
elif op == "pack":
    representations.pack_objects(root, [parse_digest(rest[0])], pack="streaming")
elif op == "integrity":
    assert verify(root, payloads=True)["ok"]
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps({"peak": peak if sys.platform == "darwin" else peak * 1024}))
"""


class BoundedMemory(RecordingFixture):
    def setUp(self):
        super().setUp()
        if shutil.disk_usage(self.base).free < 8 * SIZE:
            self.skipTest("needs free space for several copies of a large object")
        self.big = self.base / "large report.bin"
        block = os.urandom(MiB)  # Incompressible within zlib's 32 KiB window.
        with open(self.big, "wb") as handle:
            for _ in range(SIZE // MiB):
                handle.write(block)
        self.engine = FileLedger()

    def probe(self, op, *args):
        done = subprocess.run([sys.executable, "-B", "-c", PROBE, op, str(self.state), *args],
                              capture_output=True, text=True, timeout=900,
                              env={**os.environ, "PYTHONPATH": RUNTIME})
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        return json.loads(done.stdout.strip().splitlines()[-1])["peak"]

    def bounded(self, label, peak, idle):
        if SHOW:
            print(f"{label}: {(peak - idle) / MiB:.1f} MiB above idle", file=sys.stderr)
        with self.subTest(op=label):
            self.assertLess(peak - idle, BOUND,
                            f"{label} used {(peak - idle) // MiB} MiB above an idle "
                            f"interpreter for a {SIZE // MiB} MiB object")

    def test_large_objects_stay_within_a_fixed_buffer(self):
        idle = self.probe("idle")
        self.bounded("capture", self.probe("cli", "done", *self.here(), "--gate",
                                           "review/diff", "--file", str(self.big),
                                           "--request-id", "big"), idle)
        self.big.unlink()  # Every later read comes from the store.
        root = self.engine.admit_root(str(self.state))
        capture = next(p.name[:-5] for p in (self.state / "staging").glob("*.json"))
        digest = str(read_capture_metadata(root, parse_id(capture, "capture")).object)
        self.bounded("estimate", self.probe("estimate", digest), idle)
        self.bounded("verify loose", self.probe("verify-object", digest), idle)
        self.bounded("pack", self.probe("pack", digest), idle)
        self.assertEqual(representations.representation(root, parse_digest(digest)), "packed")
        self.bounded("verify packed", self.probe("verify-object", digest), idle)
        self.bounded("read capture", self.probe("read-capture", capture), idle)
        self.bounded("integrity", self.probe("integrity"), idle)
        archive = self.base / "export.tar"
        self.bounded("export", self.probe("cli", "export", "--all", "--output", str(archive)),
                     idle)
        self.assertGreater(archive.stat().st_size, SIZE)
        archive.unlink()
        backup = self.base / "backup"
        self.bounded("backup", self.probe("cli", "backup", "--output", str(backup)), idle)
        self.assertEqual(os.lstat(backup / "objects" / "sha256" / digest.split(":")[1]).st_size,
                         SIZE)


if __name__ == "__main__":
    unittest.main()
