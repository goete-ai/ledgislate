"""32.06 process barriers/faults around real maintenance and capture commands."""

import fcntl
import os
from pathlib import Path
import signal
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.storage import deletion, files
from ledgislate.wiring import FileLedger, main
from tools.checks.process import CheckpointClient


def run():
    mode, state, target, *argv = sys.argv[1:]
    state = Path(state)
    if mode == "kill":
        def guarded(self, root):
            def checkpoint(point):
                if point == target:
                    os.kill(os.getpid(), signal.SIGKILL)
            return files.collection_guard(root, exclusive=True, checkpoint=checkpoint)

        FileLedger.collection_guard = guarded
        return main(argv)
    with CheckpointClient.from_environment(timeout=90) as client:
        if mode == "maintenance":
            original = deletion._object_path
            stopped = False

            def before_unlink(root, digest):
                nonlocal stopped
                if not stopped and str(digest) == target:
                    stopped = True
                    client.checkpoint("before-unlink")
                return original(root, digest)

            deletion._object_path = before_unlink
        else:
            original = files.FileOps.flock
            stopped = False

            def flock(fd, operation):
                nonlocal stopped
                info = os.fstat(fd)
                folder = os.stat(state / "objects")
                directory = (info.st_dev, info.st_ino) == (folder.st_dev, folder.st_ino)
                if directory and operation & fcntl.LOCK_SH:
                    if mode == "legacy-capture":
                        return  # Model the file-only protocol of pre-32.03 clients.
                    if not stopped:
                        stopped = True
                        client.checkpoint("capture-waiting")
                return original(fd, operation)

            files.FileOps.flock = staticmethod(flock)
            if mode == "legacy-capture":
                capture = FileLedger.capture_evidence

                def captured(self, *args, **kwargs):
                    result = capture(self, *args, **kwargs)
                    client.checkpoint("captured")
                    return result

                FileLedger.capture_evidence = captured
        return main(argv)


if __name__ == "__main__":
    raise SystemExit(run())
