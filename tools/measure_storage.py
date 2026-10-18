#!/usr/bin/env python3
"""Measure storage, projection and query work for ordinary commands (18.02).

Builds real state roots (a Git repository, one case with HISTORY recorded
results, and CASES-1 further unselected cases), then runs single ordinary
commands in-process with a cold projection cache, as a fresh CLI process would.
It counts file opens by state-root directory, bytes read, writes and directory
entries listed, and records peak traced memory and wall-clock time. The JSON
report includes the interpreter, platform and Git version. Timings are
environment-dependent observations; the work counts are the comparable part.

    python3 -B tools/measure_storage.py --shape 1x5 --shape 1x200 --shape 120x5
"""
from __future__ import annotations

import argparse
from collections import Counter
import contextlib
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

COMMANDS = ("done", "check", "status", "evidence", "history", "cases", "done-replay")


class Counting:
    """Counts storage file operations by state-root directory."""

    def __init__(self):
        from ledgislate.storage import files
        self.files, self.counts, self.state = files, Counter(), None
        self.real = (files.FileOps.open, files.FileOps.read, files.FileOps.write, os.listdir)

    def category(self, path) -> str:
        try:
            parts = Path(path).resolve().relative_to(self.state).parts
        except (ValueError, OSError, TypeError):
            return "outside"
        if not parts:
            return "root"
        return parts[0] if len(parts) > 1 else ("tmp" if parts[0].startswith(".tmp") else parts[0])

    def install(self):
        real_open, real_read, real_write, real_listdir = self.real

        def opened(path, flags, mode=0o777, *args, **kwargs):
            self.counts["open:" + self.category(path)] += 1
            return real_open(path, flags, mode, *args, **kwargs)

        def read(descriptor, size):
            data = real_read(descriptor, size)
            self.counts["bytes_read"] += len(data)
            return data

        def write(descriptor, data):
            self.counts["writes"] += 1
            return real_write(descriptor, data)

        def listdir(path="."):
            names = real_listdir(path)
            self.counts["listed:" + self.category(path)] += len(names)
            return names

        self.files.FileOps.open, self.files.FileOps.read = staticmethod(opened), staticmethod(read)
        self.files.FileOps.write = staticmethod(write)
        os.listdir = listdir

    def uninstall(self):
        (self.files.FileOps.open, self.files.FileOps.read, self.files.FileOps.write,
         os.listdir) = (staticmethod(self.real[0]), staticmethod(self.real[1]),
                        staticmethod(self.real[2]), self.real[3])


def run(state: Path, *argv) -> dict:
    from ledgislate.wiring import main
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        status = main([*argv, "--json"] if argv[0] == "init" else
                      [*argv, "--state-root", str(state), "--json"])
    if status not in (0, 1):
        raise RuntimeError(f"{argv[:3]} failed: {out.getvalue()[-300:]}")
    return json.loads(out.getvalue() or "{}")


def build(base: Path, cases: int, history: int) -> tuple[Path, tuple[str, str]]:
    from test_cli_workspace import GATES, POLICY
    state, repo = base / "state", base / "repo"
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "m", "GIT_AUTHOR_EMAIL": "m@example.invalid",
           "GIT_COMMITTER_NAME": "m", "GIT_COMMITTER_EMAIL": "m@example.invalid"}
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)
    for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(name)
    subprocess.run(["git", "add", "."], cwd=repo, check=True, env=env)
    run(state, "init", "--state-root", str(state))
    (state / "GATES.md").write_text(GATES)
    (state / "ledgislate.toml").write_text(POLICY)
    here = ("--repository", str(repo))
    for index in range(1, cases):
        run(state, "begin", *here, "--profile", "commit", "--no-select",
            "--request-id", f"other-{index}")
    run(state, "begin", *here, "--profile", "commit", "--request-id", "measured")
    for index in range(history):
        run(state, "done", *here, "--gate", "review/diff", "--message", f"result {index}",
            "--request-id", f"history-{index}")
    return state, here


def measure(cases: int, history: int) -> dict:
    from ledgislate.storage import cases as stored
    base = Path(tempfile.mkdtemp(prefix="ledgislate measure ")).resolve()
    state, here = build(base, cases, history)
    counter = Counting()
    counter.state = state.resolve()
    argv = {"done": ("done", *here, "--gate", "test/unit", "--message", "measured",
                     "--request-id", "measured-done"),
            "check": ("check", *here), "status": ("status", *here),
            "evidence": ("evidence", *here), "history": ("history", *here),
            "cases": ("cases",),
            "done-replay": ("done", *here, "--gate", "test/unit", "--message", "measured",
                            "--request-id", "measured-done")}
    rows = {}
    counter.install()
    try:
        for name in COMMANDS:
            stored._DECODED.clear()  # A fresh process starts with a cold cache.
            counter.counts.clear()
            tracemalloc.start()
            start = time.perf_counter()
            run(state, *argv[name])
            elapsed = time.perf_counter() - start
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            rows[name] = {"milliseconds": round(elapsed * 1000, 1),
                          "peak_kib": peak // 1024, **dict(sorted(counter.counts.items()))}
    finally:
        counter.uninstall()
    return {"cases": cases, "history": history, "commands": rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shape", action="append", default=[],
                        help="CASESxHISTORY, for example 1x200 (repeatable)")
    args = parser.parse_args()
    shapes = [tuple(int(part) for part in shape.split("x")) for shape in
              (args.shape or ["1x5", "1x60", "1x200", "30x5", "120x5"])]
    git = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip()
    report = {"schema": 1, "environment": {"python": sys.version.split()[0],
                                           "platform": platform.platform(), "git": git,
                                           "cpu_count": os.cpu_count()},
              "note": "work counts are comparable across runs; timings are observations",
              "shapes": [measure(cases, history) for cases, history in shapes]}
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
